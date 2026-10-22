import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

from aiogram.enums import ChatMemberStatus

import app.bot.handlers.start as start_handler
from app.services.concert_service import Concert


class DummySessionManager:
	async def __aenter__(self):
		return object()

	async def __aexit__(self, _exc_type, _exc, _tb):
		_ = (_exc_type, _exc, _tb)
		return False


def _concert(group_chat_id=None):
	return Concert(
		id=7,
		title="Summer show",
		artist_name="The Artist",
		date=datetime(2026, 10, 16, tzinfo=timezone.utc),
		venue="Arena",
		group_chat_id=group_chat_id,
	)


def test_group_creator_gets_join_and_admin_confirmation_buttons(monkeypatch):
	concert = _concert()
	create_group = AsyncMock(
		return_value=(-100123, "https://t.me/concertmap_event_7", "")
	)
	message = SimpleNamespace(answer=AsyncMock())
	callback = SimpleNamespace(
		answer=AsyncMock(),
		data="create_group:7",
		from_user=SimpleNamespace(id=55),
		message=message,
	)
	monkeypatch.setattr(start_handler, "SessionLocal", DummySessionManager)
	monkeypatch.setattr(
		start_handler,
		"get_concert",
		AsyncMock(return_value=concert),
	)
	monkeypatch.setattr(start_handler, "create_concert_group", create_group)
	monkeypatch.setattr(start_handler, "save_group_chat_id", AsyncMock())

	asyncio.run(start_handler.create_group_handler(callback))

	assert create_group.await_args.kwargs["enable_creator_admin"] is True
	keyboard = message.answer.await_args.kwargs["reply_markup"]
	assert keyboard.inline_keyboard[0][0].url == "https://t.me/concertmap_event_7"
	assert keyboard.inline_keyboard[1][0].callback_data == "promote_creator:-100123:55"


def test_creator_is_promoted_after_joining_the_group():
	bot = SimpleNamespace(
		get_chat=AsyncMock(
			return_value=SimpleNamespace(title="The Artist — Summer show", username="concertmap_event_7")
		),
		get_chat_member=AsyncMock(
			return_value=SimpleNamespace(status=ChatMemberStatus.MEMBER)
		),
		promote_chat_member=AsyncMock(return_value=True),
	)
	message = SimpleNamespace(answer=AsyncMock())
	callback = SimpleNamespace(
		answer=AsyncMock(),
		data="promote_creator:-100123:55",
		from_user=SimpleNamespace(id=55),
		message=message,
		bot=bot,
	)

	asyncio.run(start_handler.promote_creator_handler(callback))

	bot.get_chat.assert_awaited_once_with(chat_id=-100123)
	bot.get_chat_member.assert_awaited_once_with(chat_id=-100123, user_id=55)
	bot.promote_chat_member.assert_awaited_once()
	assert bot.promote_chat_member.await_args.kwargs["user_id"] == 55
	assert "назначены администратором" in message.answer.await_args.args[0]


def test_creator_must_join_before_admin_promotion():
	bot = SimpleNamespace(
		get_chat=AsyncMock(
			return_value=SimpleNamespace(title="The Artist — Summer show", username="concertmap_event_7")
		),
		get_chat_member=AsyncMock(
			return_value=SimpleNamespace(status=ChatMemberStatus.LEFT)
		),
		promote_chat_member=AsyncMock(),
	)
	message = SimpleNamespace(answer=AsyncMock())
	callback = SimpleNamespace(
		answer=AsyncMock(),
		data="promote_creator:-100123:55",
		from_user=SimpleNamespace(id=55),
		message=message,
		bot=bot,
	)

	asyncio.run(start_handler.promote_creator_handler(callback))

	bot.get_chat.assert_awaited_once_with(chat_id=-100123)
	bot.promote_chat_member.assert_not_awaited()
	assert "Сначала вступите в группу" in message.answer.await_args.args[0]
