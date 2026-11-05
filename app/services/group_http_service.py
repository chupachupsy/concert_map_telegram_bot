import hmac
import logging
from datetime import datetime

from aiohttp import web
from pydantic import BaseModel, Field, ValidationError

from app.config import TELEGRAM_GROUP_SERVICE_TOKEN
from app.services.concert_service import Concert
from app.services.telegram_group_service import create_concert_group


logger = logging.getLogger(__name__)


class CreateTelegramGroupRequest(BaseModel):
	group_id: int = Field(gt=0)
	event_id: int = Field(gt=0)
	title: str = Field(min_length=1, max_length=500)
	artist_name: str | None = Field(default=None, max_length=500)
	starts_at: datetime | None = None
	place_name: str | None = Field(default=None, max_length=500)


async def create_group(request: web.Request) -> web.Response:
	expected_token = TELEGRAM_GROUP_SERVICE_TOKEN
	provided_token = request.headers.get("X-Internal-Token", "")
	if not expected_token or not hmac.compare_digest(
		provided_token.encode("utf-8"),
		expected_token.encode("utf-8"),
	):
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


def create_group_http_app() -> web.Application:
	app = web.Application(client_max_size=16 * 1024)
	app.router.add_post("/internal/groups", create_group)
	return app
