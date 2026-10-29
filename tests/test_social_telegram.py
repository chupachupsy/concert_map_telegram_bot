import asyncio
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
	reserve = AsyncMock(return_value=True)
	forget = AsyncMock()
	monkeypatch.setattr(social_telegram_service, "_reserve_message", reserve)
	monkeypatch.setattr(social_telegram_service, "_forget_failed_forward", forget)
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
	forget.assert_not_awaited()
