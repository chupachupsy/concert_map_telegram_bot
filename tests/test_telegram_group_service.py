import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

from telethon import functions

from app.services.concert_service import Concert
import app.services.telegram_group_service as telegram_group_service
from app.services.telegram_group_service import _bot_api_chat_id


def test_supergroup_id_is_converted_for_bot_api():
	assert _bot_api_chat_id(12345) == -1000000012345


def test_concert_group_title_includes_artist_and_date():
	concert = Concert(
		id=1,
		title="Summer show",
		artist_name="The Artist",
		date=None,
		venue="Arena",
		group_chat_id=None,
	)
	assert concert.group_title == "The Artist — Summer show"


def test_create_concert_group_creates_public_supergroup(monkeypatch):
	class FakeClient:
		def __init__(self):
			self.requests = []

		async def connect(self):
			pass

		async def is_user_authorized(self):
			return True

		async def disconnect(self):
			pass

		async def __call__(self, request):
			self.requests.append(request)
			if isinstance(request, functions.channels.CreateChannelRequest):
				return SimpleNamespace(chats=[SimpleNamespace(id=12345)])
			return SimpleNamespace()

	client = FakeClient()
	monkeypatch.setattr(telegram_group_service, "create_telegram_client", lambda: client)
	monkeypatch.setattr(telegram_group_service, "telegram_session_lock", asyncio.Lock())
	concert = Concert(
		id=1,
		title="Summer show",
		artist_name="The Artist",
		date=datetime(2026, 10, 16, tzinfo=timezone.utc),
		venue="Arena",
		group_chat_id=None,
	)

	result = asyncio.run(
		telegram_group_service.create_concert_group(
			concert,
			enable_creator_admin=True,
		)
	)

	assert result == (-1000000012345, "https://t.me/concertmap_event_1", "")
	create_request = next(
		request
		for request in client.requests
		if isinstance(request, functions.channels.CreateChannelRequest)
	)
	assert create_request.title == "The Artist — Summer show — 16.10.2026"
	assert create_request.megagroup is True
	assert create_request.forum is True
	topic_request_types = [functions.messages.CreateForumTopicRequest]
	channel_topic_request = getattr(
		functions.channels,
		"CreateForumTopicRequest",
		None,
	)
	if channel_topic_request is not None:
		topic_request_types.append(channel_topic_request)
	topic_request = next(
		request
		for request in client.requests
		if isinstance(request, tuple(topic_request_types))
	)
	assert topic_request.title == "#general"
	username_request = next(
		request
		for request in client.requests
		if isinstance(request, functions.channels.UpdateUsernameRequest)
	)
	assert username_request.username == "concertmap_event_1"
	assert any(
		isinstance(request, functions.channels.InviteToChannelRequest)
		for request in client.requests
	)
	admin_request = next(
		request
		for request in client.requests
		if isinstance(request, functions.channels.EditAdminRequest)
	)
	assert admin_request.admin_rights.add_admins is True
	assert admin_request.admin_rights.change_info is True
	assert admin_request.admin_rights.delete_messages is True
	assert admin_request.admin_rights.ban_users is True
	assert admin_request.admin_rights.invite_users is True
	assert admin_request.admin_rights.pin_messages is True
	assert admin_request.admin_rights.manage_call is True
	assert admin_request.admin_rights.other is True
	assert len(admin_request.rank) <= 16


def test_creator_leaves_group_by_username(monkeypatch):
	class FakeClient:
		def __init__(self):
			self.requests = []
			self.disconnected = False

		async def connect(self):
			pass

		async def is_user_authorized(self):
			return True

		async def get_input_entity(self, username):
			assert username == "concertmap_event_1"
			return SimpleNamespace(channel_id=12345)

		async def __call__(self, request):
			self.requests.append(request)

		async def disconnect(self):
			self.disconnected = True

	client = FakeClient()
	monkeypatch.setattr(telegram_group_service, "create_telegram_client", lambda: client)
	monkeypatch.setattr(telegram_group_service, "telegram_session_lock", asyncio.Lock())

	asyncio.run(
		telegram_group_service.leave_concert_group_as_creator("concertmap_event_1")
	)

	assert len(client.requests) == 1
	assert isinstance(client.requests[0], functions.channels.LeaveChannelRequest)
	assert client.disconnected is True
