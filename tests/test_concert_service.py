import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

from app.services.concert_service import get_concert, list_concerts, save_group_chat_id


def test_list_concerts_reads_backend_events_and_group_chat():
	row = {
		"id": 7,
		"title": "Live",
		"artist_name": "Artist",
		"date": datetime(2026, 10, 2, tzinfo=timezone.utc),
		"venue": "Hall",
		"group_chat_id": -123,
	}
	result = MagicMock()
	result.mappings.return_value.all.return_value = [row]
	session = AsyncMock()
	session.execute.return_value = result

	concerts = asyncio.run(list_concerts(session))

	assert concerts[0].id == 7
	assert concerts[0].group_chat_id == -123
	query = str(session.execute.await_args.args[0])
	assert "FROM events e" in query
	assert "g.event_id = e.id" in query


def test_get_concert_maps_backend_event_columns():
	row = {
		"id": 7,
		"title": "Live",
		"artist_name": None,
		"date": datetime(2026, 10, 2, tzinfo=timezone.utc),
		"venue": None,
		"group_chat_id": None,
	}
	result = MagicMock()
	result.mappings.return_value.one_or_none.return_value = row
	session = AsyncMock()
	session.execute.return_value = result

	concert = asyncio.run(get_concert(session, 7))

	assert concert is not None
	assert concert.artist_name is None
	assert concert.venue is None
	assert "e.starts_at AS date" in str(session.execute.await_args.args[0])


def test_save_group_chat_inserts_into_backend_groups():
	session = AsyncMock()

	asyncio.run(save_group_chat_id(session, 7, -123, "https://t.me/+invite"))

	query = str(session.execute.await_args.args[0])
	assert "INSERT INTO groups (event_id, telegram_chat_id, telegram_invite_url" in query
	assert session.execute.await_args.args[1] == {
		"concert_id": 7,
		"group_chat_id": -123,
		"invite_url": "https://t.me/+invite",
	}
	session.commit.assert_awaited_once()