import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from aiogram.enums import ChatMemberStatus

import app.bot.handlers.start as start_handler


def test_start_directs_group_creation_to_the_website():
	message = SimpleNamespace(answer=AsyncMock())

	asyncio.run(start_handler.start_handler(message))

	message.answer.assert_awaited_once()
	assert "на сайте" in message.answer.await_args.args[0]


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
			username="concertmap_group_7",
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
	leave_creator.assert_awaited_once_with("concertmap_group_7")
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


def test_group_settings_parser_accepts_existing_group_fields():
	changes, title = start_handler._parse_group_settings(
		[
			"departure_city=New York",
			"shared_accommodation=true",
			"average_age=25-34",
			"max_people_count=12",
			"title=Concert group",
		]
	)

	assert changes == {
		"departure_city": "New York",
		"shared_accommodation": True,
		"average_age": "25-34",
		"max_people_count": 12,
	}
	assert title == "Concert group"


def test_group_settings_parser_rejects_unknown_and_invalid_values():
	for parts in (["role=admin"], ["max_people_count=0"], ["shared_accommodation=maybe"]):
		try:
			start_handler._parse_group_settings(parts)
		except ValueError:
			pass
		else:
			raise AssertionError(f"Expected invalid settings to be rejected: {parts}")


def test_group_owner_can_update_group_fields_and_telegram_title(monkeypatch):
	message = SimpleNamespace(
		text=(
			'/set_group departure_city="New York" shared_accommodation=true '
			'average_age="25-34" max_people_count=12 title="Concert group"'
		),
		chat=SimpleNamespace(type="supergroup", id=-100123),
		from_user=SimpleNamespace(id=55),
		answer=AsyncMock(),
		bot=SimpleNamespace(
			get_chat_member=AsyncMock(
				return_value=SimpleNamespace(status=ChatMemberStatus.ADMINISTRATOR)
			),
			set_chat_title=AsyncMock(),
		),
	)
	group = {
		"id": 7,
		"event_id": 8,
		"departure_city": None,
		"shared_accommodation": False,
		"average_age": None,
		"max_people_count": None,
		"current_people_count": 3,
	}
	get_owned = AsyncMock(return_value=group)
	update = AsyncMock(return_value=True)
	monkeypatch.setattr(start_handler, "get_owned_group", get_owned)
	monkeypatch.setattr(start_handler, "update_owned_group", update)

	asyncio.run(start_handler.set_group_handler(message))

	get_owned.assert_awaited_once_with(-100123, 55)
	update.assert_awaited_once_with(
		-100123,
		55,
		{
			"departure_city": "New York",
			"shared_accommodation": True,
			"average_age": "25-34",
			"max_people_count": 12,
		},
	)
	message.bot.set_chat_title.assert_awaited_once_with(
		chat_id=-100123,
		title="Concert group",
	)
	assert "обновлены" in message.answer.await_args.args[0]


def test_group_owner_cannot_set_limit_below_current_member_count(monkeypatch):
	message = SimpleNamespace(
		text="/set_group max_people_count=2",
		chat=SimpleNamespace(type="supergroup", id=-100123),
		from_user=SimpleNamespace(id=55),
		answer=AsyncMock(),
		bot=SimpleNamespace(
			get_chat_member=AsyncMock(
				return_value=SimpleNamespace(status=ChatMemberStatus.ADMINISTRATOR)
			)
		),
	)
	group = {
		"id": 7,
		"event_id": 8,
		"departure_city": None,
		"shared_accommodation": False,
		"average_age": None,
		"max_people_count": None,
		"current_people_count": 3,
	}
	monkeypatch.setattr(start_handler, "get_owned_group", AsyncMock(return_value=group))
	update = AsyncMock(return_value=True)
	monkeypatch.setattr(start_handler, "update_owned_group", update)

	asyncio.run(start_handler.set_group_handler(message))

	update.assert_not_awaited()
	assert "меньше текущего" in message.answer.await_args.args[0]


def test_group_owner_can_add_source_for_associated_event(monkeypatch):
	class DummySession:
		async def __aenter__(self):
			return self

		async def __aexit__(self, _exc_type, _exc, _tb):
			return False

	message = SimpleNamespace(
		text="/add_social instagram https://instagram.com/artist https://feeds.example/artist.xml",
		chat=SimpleNamespace(type="supergroup", id=-100123),
		from_user=SimpleNamespace(id=55),
		answer=AsyncMock(),
		bot=SimpleNamespace(
			get_chat_member=AsyncMock(
				return_value=SimpleNamespace(status=ChatMemberStatus.ADMINISTRATOR)
			)
		),
	)
	group = {
		"id": 7,
		"event_id": 8,
		"departure_city": None,
		"shared_accommodation": False,
		"average_age": None,
		"max_people_count": None,
		"current_people_count": 1,
	}
	monkeypatch.setattr(start_handler, "get_owned_group", AsyncMock(return_value=group))
	monkeypatch.setattr(start_handler, "SessionLocal", DummySession)
	monkeypatch.setattr(
		start_handler,
		"get_concert",
		AsyncMock(return_value=SimpleNamespace(id=8, artist_name="Artist")),
	)
	add_source = AsyncMock(return_value=True)
	monkeypatch.setattr(start_handler, "add_social_source", add_source)

	asyncio.run(start_handler.add_social_handler(message))

	add_source.assert_awaited_once_with(
		8,
		"instagram",
		"https://instagram.com/artist",
		"https://feeds.example/artist.xml",
	)
	assert "Соцсеть сохранена" in message.answer.await_args.args[0]


def test_bot_removal_clears_telegram_group_reference(monkeypatch):
	event = SimpleNamespace(
		chat=SimpleNamespace(type="supergroup", id=-100123),
		new_chat_member=SimpleNamespace(
			status=ChatMemberStatus.LEFT,
			is_member=False,
			user=SimpleNamespace(is_bot=True),
		),
	)
	clear = AsyncMock(return_value=[7])
	monkeypatch.setattr(start_handler, "clear_unreachable_group", clear)

	asyncio.run(start_handler.bot_group_membership_changed_handler(event))

	clear.assert_awaited_once_with(-100123)


def test_bot_removal_handler_ignores_other_members(monkeypatch):
	event = SimpleNamespace(
		chat=SimpleNamespace(type="supergroup", id=-100123),
		new_chat_member=SimpleNamespace(
			status=ChatMemberStatus.LEFT,
			is_member=False,
			user=SimpleNamespace(is_bot=False),
		),
	)
	clear = AsyncMock()
	monkeypatch.setattr(start_handler, "clear_unreachable_group", clear)

	asyncio.run(start_handler.bot_group_membership_changed_handler(event))

	clear.assert_not_awaited()
