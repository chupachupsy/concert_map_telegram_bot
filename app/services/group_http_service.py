import hmac
import logging
from datetime import datetime

from aiohttp import web
from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import text

from app.config import TELEGRAM_GROUP_SERVICE_TOKEN
from app.database.database import SessionLocal
from app.services.concert_service import Concert
from app.services.telegram_group_service import create_concert_group


logger = logging.getLogger(__name__)
TELEGRAM_BOT_APP_KEY = web.AppKey("telegram_bot", Bot)


class CreateTelegramGroupRequest(BaseModel):
	group_id: int = Field(gt=0)
	event_id: int = Field(gt=0)
	title: str = Field(min_length=1, max_length=500)
	artist_name: str | None = Field(default=None, max_length=500)
	starts_at: datetime | None = None
	place_name: str | None = Field(default=None, max_length=500)


async def create_group(request: web.Request) -> web.Response:
	if not _authorized(request):
		return web.json_response({"detail": "Unauthorized"}, status=401)

	try:
		data = CreateTelegramGroupRequest.model_validate(await request.json())
	except (ValueError, ValidationError) as error:
		return web.json_response({"detail": str(error)}, status=400)

	concert = Concert(
		id=data.event_id,
		title=data.title,
		artist_name=data.artist_name,
		date=data.starts_at,
		venue=data.place_name,
		group_chat_id=None,
	)
	try:
		chat_id, invite_url, invite_error = await create_concert_group(
			concert,
			group_id=data.group_id,
			enable_creator_admin=True,
		)
	except Exception:
		logger.exception("Failed creating Telegram group for event %s", data.event_id)
		return web.json_response(
			{"detail": "Telegram group creation failed"},
			status=502,
		)

	if invite_error:
		logger.warning(
			"Created Telegram group for event %s but could not add the bot: %s",
			data.event_id,
			invite_error,
		)
	return web.json_response({"telegram_chat_id": chat_id, "invite_url": invite_url})


def _authorized(request: web.Request) -> bool:
	expected_token = TELEGRAM_GROUP_SERVICE_TOKEN
	provided_token = request.headers.get("X-Internal-Token", "")
	return bool(
		expected_token
		and hmac.compare_digest(
			provided_token.encode("utf-8"),
			expected_token.encode("utf-8"),
		)
	)


async def get_group_info(request: web.Request) -> web.Response:
	if not _authorized(request):
		return web.json_response({"detail": "Unauthorized"}, status=401)

	group_id = int(request.match_info["group_id"])
	async with SessionLocal() as session:
		result = await session.execute(
			text(
				"""
				SELECT id, event_id, telegram_chat_id, telegram_invite_url
				FROM groups
				WHERE id = :group_id
				"""
			),
			{"group_id": group_id},
		)
		group = result.mappings().one_or_none()

	if group is None:
		return web.json_response({"detail": "Group not found"}, status=404)
	if group["telegram_chat_id"] is None:
		return web.json_response(
			{"detail": "Telegram group is not configured"},
			status=409,
		)

	bot = request.app[TELEGRAM_BOT_APP_KEY]
	try:
		chat = await bot.get_chat(group["telegram_chat_id"])
		member_count = await bot.get_chat_member_count(
			chat_id=group["telegram_chat_id"],
		)
	except TelegramAPIError:
		logger.exception(
			"Failed loading Telegram group info for group_id=%s",
			group_id,
		)
		return web.json_response(
			{"detail": "Could not load Telegram group information"},
			status=502,
		)

	return web.json_response(
		{
			"group_id": group["id"],
			"event_id": group["event_id"],
			"title": chat.title,
			"username": chat.username,
			"invite_url": group["telegram_invite_url"],
			"member_count": member_count,
		}
	)


def create_group_http_app(bot: Bot) -> web.Application:
	app = web.Application(client_max_size=16 * 1024)
	app[TELEGRAM_BOT_APP_KEY] = bot
	app.router.add_post("/internal/groups", create_group)
	app.router.add_get(
		"/internal/groups/{group_id:\\d+}",
		get_group_info,
	)
	return app
