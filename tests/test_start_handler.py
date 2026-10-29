import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from aiogram.enums import ChatMemberStatus

import app.bot.handlers.start as start_handler
from app.services.concert_service import Concert


def _concerts(count):
	return [
		Concert(
			id=concert_id,
			title=f"Concert {concert_id}",
			artist_name=None,
			date=None,
			venue=None,
			group_chat_id=None,
		)
		for concert_id in range(1, count + 1)
	]


def test_concert_picker_limits_buttons_and_adds_page_navigation():
	concerts = _concerts(20)

	first_page = start_handler._concert_page_keyboard(concerts, 0)
	second_page = start_handler._concert_page_keyboard(concerts, 1)
	last_page = start_handler._concert_page_keyboard(concerts, 2)

	assert len(first_page.inline_keyboard) == start_handler.CONCERTS_PER_PAGE + 1
	assert first_page.inline_keyboard[-1][0].callback_data == "concert_page:1"
	assert len(second_page.inline_keyboard) == start_handler.CONCERTS_PER_PAGE + 1
	assert second_page.inline_keyboard[-1][0].callback_data == "concert_page:0"
	assert second_page.inline_keyboard[-1][1].callback_data == "concert_page:2"
	assert len(last_page.inline_keyboard) == 5
	assert last_page.inline_keyboard[-1][0].callback_data == "concert_page:1"


def test_concert_picker_shows_previous_page_button():
	keyboard = start_handler._concert_page_keyboard(_concerts(20), 1)

	assert keyboard.inline_keyboard[-1][0].callback_data == "concert_page:0"


def _join_event(
	*,
	user_id=55,
	chat_type="supergroup",
	old_status=ChatMemberStatus.LEFT,
	new_status=ChatMemberStatus.MEMBER,
	is_bot=False,
):
	return SimpleNamespace(
		chat=SimpleNamespace(
			id=-100123,
			type=chat_type,
			username="concertmap_event_1",
		),
		old_chat_member=SimpleNamespace(status=old_status, is_member=False),
		new_chat_member=SimpleNamespace(
			status=new_status,
			user=SimpleNamespace(id=user_id, is_bot=is_bot),
		),
		bot=SimpleNamespace(
			promote_chat_member=AsyncMock(return_value=True),
			send_message=AsyncMock(),
		),
	)


def test_first_group_member_is_promoted(monkeypatch):
	event = _join_event()
	claim = AsyncMock(return_value=7)
	release = AsyncMock()
	leave_creator = AsyncMock()
	monkeypatch.setattr(start_handler, "claim_first_group_admin", claim)
	monkeypatch.setattr(start_handler, "release_first_group_admin_claim", release)
	monkeypatch.setattr(
		start_handler,
		"leave_concert_group_as_creator",
		leave_creator,
	)

	asyncio.run(start_handler.first_group_member_handler(event))

	claim.assert_awaited_once_with(-100123, 55)
	leave_creator.assert_awaited_once_with("concertmap_event_1")
	event.bot.promote_chat_member.assert_awaited_once()
	assert event.bot.promote_chat_member.await_args.kwargs == {
		"chat_id": -100123,
		"user_id": 55,
		"can_manage_chat": True,
		"can_change_info": True,
		"can_delete_messages": True,
		"can_invite_users": True,
		"can_restrict_members": True,
		"can_promote_members": False,
		"can_pin_messages": True,
		"can_manage_video_chats": True,
	}
	release.assert_not_awaited()


def test_later_members_are_not_promoted(monkeypatch):
	event = _join_event()
	claim = AsyncMock(return_value=None)
	leave_creator = AsyncMock()
	monkeypatch.setattr(start_handler, "claim_first_group_admin", claim)
	monkeypatch.setattr(
		start_handler,
		"leave_concert_group_as_creator",
		leave_creator,
	)

	asyncio.run(start_handler.first_group_member_handler(event))

	event.bot.promote_chat_member.assert_not_awaited()
	leave_creator.assert_not_awaited()


def test_bot_does_not_promote_non_joins_or_bot_members(monkeypatch):
	claim = AsyncMock(return_value=7)
	leave_creator = AsyncMock()
	monkeypatch.setattr(start_handler, "claim_first_group_admin", claim)
	monkeypatch.setattr(
		start_handler,
		"leave_concert_group_as_creator",
		leave_creator,
	)
	for event in (
		_join_event(chat_type="group"),
		_join_event(is_bot=True),
		_join_event(old_status=ChatMemberStatus.MEMBER),
		_join_event(new_status=ChatMemberStatus.LEFT),
	):
		asyncio.run(start_handler.first_group_member_handler(event))
		event.bot.promote_chat_member.assert_not_awaited()

	claim.assert_not_awaited()
	leave_creator.assert_not_awaited()


def test_failed_promotion_releases_first_member_claim(monkeypatch):
	event = _join_event()
	event.bot.promote_chat_member.return_value = False
	claim = AsyncMock(return_value=7)
	release = AsyncMock()
	leave_creator = AsyncMock()
	monkeypatch.setattr(start_handler, "claim_first_group_admin", claim)
	monkeypatch.setattr(start_handler, "release_first_group_admin_claim", release)
	monkeypatch.setattr(
		start_handler,
		"leave_concert_group_as_creator",
		leave_creator,
	)

	asyncio.run(start_handler.first_group_member_handler(event))

	release.assert_awaited_once_with(7, 55)
	leave_creator.assert_not_awaited()
	event.bot.send_message.assert_awaited_once()
	assert event.bot.send_message.await_args.kwargs["chat_id"] == -100123
