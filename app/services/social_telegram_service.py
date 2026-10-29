import logging
import re
from urllib.parse import urlparse

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from sqlalchemy import text
from telethon import TelegramClient
from telethon.tl.types import Message as TelegramMessage

from app.database.database import SessionLocal
from app.services.telegram_client_service import (
	create_telegram_client,
	telegram_session_lock,
)


logger = logging.getLogger(__name__)
_PUBLIC_CHANNEL_USERNAME = re.compile(r"^[A-Za-z0-9_]{5,32}$")


def _channel_username(profile_url: str) -> str | None:
	parsed = urlparse(profile_url)
	if parsed.scheme not in {"http", "https"}:
		return None
	if parsed.hostname not in {"t.me", "www.t.me", "telegram.me", "www.telegram.me"}:
		return None
	path_parts = [part for part in parsed.path.split("/") if part]
	if len(path_parts) != 1:
		return None
	username = path_parts[0]
	if username.lower() in {"s", "c", "joinchat", "addstickers", "share"}:
		return None
	if not _PUBLIC_CHANNEL_USERNAME.fullmatch(username):
		return None
	return username


async def _get_telegram_sources() -> list[dict]:
	async with SessionLocal() as session:
		result = await session.execute(
			text(
				"""
				SELECT s.id AS source_id, s.profile_url,
					g.telegram_chat_id AS group_chat_id
				FROM artist_social_sources s
				JOIN events e ON e.id = s.event_id
				JOIN LATERAL (
					SELECT telegram_chat_id FROM groups
					WHERE event_id = e.id AND telegram_chat_id IS NOT NULL
					ORDER BY id DESC LIMIT 1
				) g ON TRUE
				WHERE s.is_active AND s.platform = 'telegram'
				ORDER BY s.id
				"""
			)
		)
		return [dict(row) for row in result.mappings().all()]


async def _reserve_message(source_id: int, message: TelegramMessage) -> bool:
	post_url = None
	message_text = message.message or "Telegram channel post"
	async with SessionLocal() as session:
		source = (
			await session.execute(
				text(
					"""
					SELECT profile_url
					FROM artist_social_sources
					WHERE id = :source_id AND is_active
					"""
				),
				{"source_id": source_id},
			)
		).scalar_one_or_none()
		if source is None:
			return False
		username = _channel_username(source)
		if username:
			post_url = f"https://t.me/{username}/{message.id}"
		else:
			logger.warning(
				"Skipping Telegram post from non-public source: source_id=%s",
				source_id,
			)
			return False

		inserted = await session.execute(
			text(
				"""
				INSERT INTO social_posts
				(source_id, external_id, title, url, published_at)
				VALUES (:source_id, :external_id, :title, :url, :published_at)
				ON CONFLICT (source_id, external_id) DO NOTHING
				RETURNING id
				"""
			),
			{
				"source_id": source_id,
				"external_id": str(message.id),
				"title": message_text[:1000],
				"url": post_url,
				"published_at": message.date,
			},
		)
		await session.commit()
		return inserted.scalar_one_or_none() is not None


async def _forget_failed_forward(source_id: int, message_id: int) -> None:
	async with SessionLocal() as session:
		await session.execute(
			text(
				"DELETE FROM social_posts "
				"WHERE source_id = :source_id AND external_id = :external_id"
			),
			{"source_id": source_id, "external_id": str(message_id)},
		)
		await session.commit()


async def _advance_cursor(source_id: int, message_id: int) -> None:
	async with SessionLocal() as session:
		await session.execute(
			text(
				"""
				UPDATE artist_social_sources
				SET telegram_last_message_id = GREATEST(
					COALESCE(telegram_last_message_id, 0), :message_id
				), last_checked_at = NOW()
				WHERE id = :source_id
				"""
			),
			{"source_id": source_id, "message_id": message_id},
		)
		await session.commit()


async def _forward_message(
	bot: Bot,
	destination_chat_id: int,
	source_username: str,
	source_id: int,
	message: TelegramMessage,
) -> None:
	if not await _reserve_message(source_id, message):
		return
	try:
		await bot.forward_message(
			chat_id=destination_chat_id,
			from_chat_id=f"@{source_username}",
			message_id=message.id,
		)
	except TelegramAPIError as error:
		logger.warning(
			"Bot API could not forward Telegram post; sending its text and source "
			"link instead: source_id=%s message_id=%s error=%s",
			source_id,
			message.id,
			error,
		)
		post_url = f"https://t.me/{source_username}/{message.id}"
		post_text = (message.message or "").strip()
		if post_text:
			post_text = post_text[:3500]
			text_to_send = f"{post_text}\n\nОригинал: {post_url}"
		else:
			text_to_send = f"Новая публикация в Telegram:\n{post_url}"
		try:
			await bot.send_message(
				chat_id=destination_chat_id,
				text=text_to_send,
			)
		except Exception:
			await _forget_failed_forward(source_id, message.id)
			raise
	except Exception:
		await _forget_failed_forward(source_id, message.id)
		raise


async def _initialize_cursor(
	client: TelegramClient,
	source_id: int,
	peer: object,
) -> int:
	async with SessionLocal() as session:
		cursor = await session.scalar(
			text(
				"""
				SELECT telegram_last_message_id
				FROM artist_social_sources
				WHERE id = :source_id
				"""
			),
			{"source_id": source_id},
		)
	if cursor is not None:
		return cursor

	latest = await client.get_messages(peer, limit=1)
	latest_id = latest[0].id if latest else 0
	await _advance_cursor(source_id, latest_id)
	logger.info(
		"Initialized Telegram source cursor without replaying history: "
		"source_id=%s message_id=%s",
		source_id,
		latest_id,
	)
	return latest_id


async def _process_source(client: TelegramClient, bot: Bot, source: dict) -> None:
	username = _channel_username(source["profile_url"])
	if not username:
		logger.warning(
			"Skipping unsupported Telegram source URL: source_id=%s",
			source["source_id"],
		)
		return

	try:
		peer = await client.get_entity(username)
		cursor = await _initialize_cursor(client, source["source_id"], peer)
		messages = await client.get_messages(peer, min_id=cursor, limit=100)
		for message in reversed(messages):
			try:
				await _forward_message(
					bot,
					source["group_chat_id"],
					username,
					source["source_id"],
					message,
				)
			except Exception:
				logger.exception(
					"Failed forwarding Telegram post: source_id=%s message_id=%s",
					source["source_id"],
					message.id,
				)
				break
			await _advance_cursor(source["source_id"], message.id)
	except Exception:
		logger.exception(
			"Failed checking Telegram channel: source_id=%s url=%s",
			source["source_id"],
			source["profile_url"],
		)
		return


async def check_telegram_sources(bot: Bot) -> None:
	sources = await _get_telegram_sources()
	if not sources:
		return
	async with telegram_session_lock:
		client = create_telegram_client()
		await client.connect()
		try:
			if not await client.is_user_authorized():
				raise RuntimeError(
					"Telegram user session is not authorized; "
					"authorize it before monitoring Telegram sources."
				)
			for source in sources:
				await _process_source(client, bot, source)
		finally:
			await client.disconnect()
