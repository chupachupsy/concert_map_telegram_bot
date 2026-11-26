import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

from aiogram.exceptions import TelegramAPIError

from app.services.social_telegram_service import _channel_username
import app.services.social_telegram_service as social_telegram_service


def test_channel_username_accepts_public_channel_profile_urls():
	assert _channel_username("https://t.me/b2band") == "b2band"
	assert _channel_username("http://telegram.me/Artist_Official/") == "Artist_Official"


def test_channel_username_rejects_private_or_non_profile_links():
	assert _channel_username("https://t.me/+privateinvite") is None
	assert _channel_username("https://t.me/s/b2band") is None
	assert _channel_username("https://t.me/b2band/4149") is None
	assert _channel_username("https://example.com/b2band") is None


def test_telegram_post_uses_bot_forward_and_falls_back_to_text_and_link(monkeypatch):
	bot = SimpleNamespace(
		forward_message=AsyncMock(
			side_effect=TelegramAPIError(
				method=SimpleNamespace(),
				message="bot is not a member of the source channel",
			)
		),
		send_message=AsyncMock(),
	)
	reserve = AsyncMock(return_value=23)
	monkeypatch.setattr(social_telegram_service, "_reserve_message", reserve)
	mark_notified = AsyncMock()
	monkeypatch.setattr(
		social_telegram_service,
		"mark_social_post_notified",
		mark_notified,
	)
	message = SimpleNamespace(id=123, message="New album announced")

	asyncio.run(
		social_telegram_service._forward_message(
			bot,
			-100456,
			"artist",
			9,
			message,
		)
	)

	bot.forward_message.assert_awaited_once_with(
		chat_id=-100456,
		from_chat_id="@artist",
		message_id=123,
	)
	bot.send_message.assert_awaited_once_with(
		chat_id=-100456,
		text="New album announced\n\nОригинал: https://t.me/artist/123",
	)
	mark_notified.assert_awaited_once_with(23)


def test_telegram_post_reservation_uses_shared_news_writer(monkeypatch):
	class FakeResult:
		def mappings(self):
			return self

		def one_or_none(self):
			return {
				"profile_url": "https://t.me/artist",
				"event_id": 7,
			}

	class DummySessionManager:
		async def __aenter__(self):
			return self

		async def __aexit__(self, _exc_type, _exc, _tb):
			return False

		async def execute(self, *_args, **_kwargs):
			return FakeResult()

	reserve = AsyncMock(return_value=23)
	monkeypatch.setattr(
		social_telegram_service,
		"SessionLocal",
		DummySessionManager,
	)
	monkeypatch.setattr(
		social_telegram_service,
		"reserve_social_post",
		reserve,
	)
	published_at = datetime(2026, 11, 26, 12, tzinfo=timezone.utc)
	message = SimpleNamespace(
		id=456,
		message="Concert announcement",
		date=published_at,
	)

	result = asyncio.run(social_telegram_service._reserve_message(9, message))

	assert result == 23
	reserve.assert_awaited_once_with(
		source_id=9,
		event_id=7,
		external_id="456",
		title="Concert announcement",
		url="https://t.me/artist/456",
		published_at=published_at,
	)


def test_telegram_post_without_active_source_is_not_reserved(monkeypatch):
	class FakeResult:
		def mappings(self):
			return self

		def one_or_none(self):
			return None

	class DummySessionManager:
		async def __aenter__(self):
			return self

		async def __aexit__(self, _exc_type, _exc, _tb):
			return False

		async def execute(self, *_args, **_kwargs):
			return FakeResult()

	reserve = AsyncMock()
	monkeypatch.setattr(
		social_telegram_service,
		"SessionLocal",
		DummySessionManager,
	)
	monkeypatch.setattr(
		social_telegram_service,
		"reserve_social_post",
		reserve,
	)

	result = asyncio.run(
		social_telegram_service._reserve_message(
			9,
			SimpleNamespace(id=456, message="Announcement", date=None),
		)
	)

	assert result is None
	reserve.assert_not_awaited()
