import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from aiogram.enums import ChatMemberStatus

import app.bot.handlers.start as start_handler


def _join_event(
	*,
	user_id=55,
	chat_type="supergroup",
	old_status=ChatMemberStatus.LEFT,
	new_status=ChatMemberStatus.MEMBER,
	is_bot=False,
):
	return SimpleNamespace(
		chat=SimpleNamespace(id=-100123, type=chat_type),
		old_chat_member=SimpleNamespace(status=old_status, is_member=False),
		new_chat_member=SimpleNamespace(
			status=new_status,
			user=SimpleNamespace(id=user_id, is_bot=is_bot),
		),
		bot=SimpleNamespace(promote_chat_member=AsyncMock(return_value=True)),
	)


def test_first_group_member_is_promoted(monkeypatch):
	event = _join_event()
	claim = AsyncMock(return_value=7)
	release = AsyncMock()
	monkeypatch.setattr(start_handler, "claim_first_group_admin", claim)
	monkeypatch.setattr(start_handler, "release_first_group_admin_claim", release)

	asyncio.run(start_handler.first_group_member_handler(event))

	claim.assert_awaited_once_with(-100123, 55)
	event.bot.promote_chat_member.assert_awaited_once()
	assert event.bot.promote_chat_member.await_args.kwargs == {
		"chat_id": -100123,
		"user_id": 55,
		"can_manage_chat": True,
		"can_change_info": True,
		"can_delete_messages": True,
		"can_invite_users": True,
		"can_restrict_members": True,
		"can_pin_messages": True,
		"can_manage_video_chats": True,
		"can_manage_topics": True,
	}
	release.assert_not_awaited()


def test_later_members_are_not_promoted(monkeypatch):
	event = _join_event()
	claim = AsyncMock(return_value=None)
	monkeypatch.setattr(start_handler, "claim_first_group_admin", claim)

	asyncio.run(start_handler.first_group_member_handler(event))

	event.bot.promote_chat_member.assert_not_awaited()


def test_bot_does_not_promote_non_joins_or_bot_members(monkeypatch):
	claim = AsyncMock(return_value=7)
	monkeypatch.setattr(start_handler, "claim_first_group_admin", claim)
	for event in (
		_join_event(chat_type="group"),
		_join_event(is_bot=True),
		_join_event(old_status=ChatMemberStatus.MEMBER),
		_join_event(new_status=ChatMemberStatus.LEFT),
	):
		asyncio.run(start_handler.first_group_member_handler(event))
		event.bot.promote_chat_member.assert_not_awaited()

	claim.assert_not_awaited()


def test_failed_promotion_releases_first_member_claim(monkeypatch):
	event = _join_event()
	event.bot.promote_chat_member.return_value = False
	claim = AsyncMock(return_value=7)
	release = AsyncMock()
	monkeypatch.setattr(start_handler, "claim_first_group_admin", claim)
	monkeypatch.setattr(start_handler, "release_first_group_admin_claim", release)

	asyncio.run(start_handler.first_group_member_handler(event))

	release.assert_awaited_once_with(7, 55)
