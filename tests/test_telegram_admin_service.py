import asyncio
from unittest.mock import AsyncMock

import app.services.telegram_admin_service as telegram_admin_service


class DummySession:
	def __init__(self, result):
		self.execute = AsyncMock(return_value=result)
		self.commit = AsyncMock()

	async def __aenter__(self):
		return self

	async def __aexit__(self, _exc_type, _exc, _tb):
		return False


class ScalarResult:
	def __init__(self, value):
		self.value = value

	def scalar_one_or_none(self):
		return self.value


class ScalarListResult:
	def scalars(self):
		return self

	def all(self):
		return [7, 8]


def test_owned_group_lookup_is_scoped_to_claimed_admin(monkeypatch):
	group = {
		"id": 7,
		"event_id": 11,
		"departure_city": "Minsk",
		"shared_accommodation": False,
		"average_age": None,
		"max_people_count": 12,
		"current_people_count": 2,
	}

	class MappingResult:
		def mappings(self):
			return self

		def one_or_none(self):
			return group

	session = DummySession(MappingResult())
	monkeypatch.setattr(telegram_admin_service, "SessionLocal", lambda: session)

	result = asyncio.run(telegram_admin_service.get_owned_group(-100123, 55))

	assert result == group
	assert "telegram_admin_claimed_by = :user_id" in str(
		session.execute.await_args.args[0]
	)
	assert session.execute.await_args.args[1] == {
		"chat_id": -100123,
		"user_id": 55,
	}


def test_group_settings_update_only_accepts_known_database_fields(monkeypatch):
	session = DummySession(ScalarResult(7))
	monkeypatch.setattr(telegram_admin_service, "SessionLocal", lambda: session)

	updated = asyncio.run(
		telegram_admin_service.update_owned_group(
			-100123,
			55,
			{"departure_city": "Minsk", "shared_accommodation": True},
		)
	)

	assert updated
	statement = str(session.execute.await_args.args[0])
	assert "departure_city = :departure_city" in statement
	assert "shared_accommodation = :shared_accommodation" in statement
	assert session.execute.await_args.args[1] == {
		"departure_city": "Minsk",
		"shared_accommodation": True,
		"chat_id": -100123,
		"user_id": 55,
	}
	session.commit.assert_awaited_once()


def test_unknown_group_setting_is_rejected_without_database_access(monkeypatch):
	session = DummySession(ScalarResult(7))
	monkeypatch.setattr(telegram_admin_service, "SessionLocal", lambda: session)

	updated = asyncio.run(
		telegram_admin_service.update_owned_group(
			-100123,
			55,
			{"telegram_chat_id": -100456},
		)
	)

	assert not updated
	session.execute.assert_not_awaited()


def test_removed_group_clears_telegram_metadata_without_deleting_group(monkeypatch):
	session = DummySession(ScalarListResult())
	monkeypatch.setattr(telegram_admin_service, "SessionLocal", lambda: session)

	group_ids = asyncio.run(telegram_admin_service.clear_unreachable_group(-100123))

	assert group_ids == [7, 8]
	statement = str(session.execute.await_args.args[0])
	assert "telegram_chat_id = NULL" in statement
	assert "telegram_invite_url = NULL" in statement
	assert "telegram_admin_claimed_by = NULL" in statement
	assert "DELETE FROM groups" not in statement
	session.commit.assert_awaited_once()
