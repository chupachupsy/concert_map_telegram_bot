from unittest.mock import AsyncMock, MagicMock, patch

from app.services.social_discovery_service import (
	_platform_for,
	_normalize_artist_name,
	_select_exact_artist,
	_social_urls,
	sync_backend_artist_socials,
	sync_backend_artist_socials_on_startup,
)
from app.services.social_source_service import add_social_source, delete_social_source


def test_platform_recognizes_supported_social_urls():
	assert _platform_for("https://vk.com/artist") == "vk"
	assert _platform_for("https://t.me/artist") == "telegram"
	assert _platform_for("https://www.instagram.com/artist/") == "instagram"
	assert _platform_for("https://x.com/artist") == "x"
	assert _platform_for("https://notinstagram.com/artist") is None
	assert _platform_for("not a url") is None


def test_artist_names_normalize_case_accents_and_cyrillic_yo():
	assert _normalize_artist_name("Beyoncé") == _normalize_artist_name("Beyonce")
	assert _normalize_artist_name("Ёлка") == _normalize_artist_name("елка")


def test_musicbrainz_artist_match_requires_one_exact_name():
	artists = [
		{"id": "artist-1", "name": "Nikolay Baskov"},
		{"id": "artist-2", "name": "Nikolay Baskov Tribute"},
	]

	assert _select_exact_artist(artists, "nikolay baskov") == artists[0]
	assert _select_exact_artist(artists, "Baskov") is None
	assert _select_exact_artist(
		[artists[0], {"id": "artist-3", "name": "Nikolay Baskov"}],
		"Nikolay Baskov",
	) is None


def test_musicbrainz_relations_are_filtered_to_social_platforms():
	artist = {
		"relations": [
			{"url": {"resource": "https://www.instagram.com/artist/"}},
			{"url": {"resource": "https://instagram.com/artist"}},
			{"url": {"resource": "https://artist.example.com"}},
			{"url": {"resource": "not a url"}},
		]
	}

	assert _social_urls(artist) == {
		"https://instagram.com/artist": "instagram",
	}


def test_add_social_source_rejects_platform_mismatch():
	class DummySessionManager:
		def __init__(self, session):
			self.session = session

		async def __aenter__(self):
			return self.session

		async def __aexit__(self, exc_type, exc, tb):
			return False

	session = AsyncMock()
	with patch("app.services.social_source_service.SessionLocal", return_value=DummySessionManager(session)):
		result = __import__("asyncio").run(
			add_social_source(1, "youtube", "https://instagram.com/artist", None)
		)

	assert result is False
	session.execute.assert_not_called()


def test_sync_backend_artist_socials_reads_only_new_events_since_cursor():
	class DummySessionManager:
		def __init__(self, session):
			self.session = session

		async def __aenter__(self):
			return self.session

		async def __aexit__(self, exc_type, exc, tb):
			return False

	cursor_result = MagicMock()
	cursor_result.scalar_one_or_none.return_value = 10
	new_events_result = MagicMock()
	new_events_result.mappings.return_value.all.return_value = [
		{"id": 11, "artist_name": "Artist One"},
		{"id": 12, "artist_name": "Artist Two"},
	]
	session = AsyncMock()
	session.scalar.return_value = 10
	session.execute.side_effect = [
		new_events_result,
		MagicMock(),
	]

	with patch("app.services.social_discovery_service.SessionLocal", return_value=DummySessionManager(session)), patch(
		"app.services.social_discovery_service.discover_artist_socials",
		side_effect=[2, 1],
	) as discover:
		count = __import__("asyncio").run(sync_backend_artist_socials())

	assert count == 3
	assert discover.await_args_list[0].args == (11, "Artist One")
	assert discover.await_args_list[1].args == (12, "Artist Two")
	assert "id > :last_event_id" in str(session.execute.await_args_list[0].args[0])
	assert session.commit.await_count == 1


def test_startup_social_sync_does_not_fail_when_musicbrainz_is_unavailable():
	from aiohttp import ClientResponseError

	with patch(
		"app.services.social_discovery_service.sync_backend_artist_socials",
		side_effect=ClientResponseError(
			request_info=MagicMock(),
			history=(),
			status=503,
			message="Service Temporarily Unavailable",
		),
	):
		count = __import__("asyncio").run(sync_backend_artist_socials_on_startup())

	assert count == 0


def test_delete_social_source_removes_matching_profile():
	class DummySessionManager:
		def __init__(self, session):
			self.session = session

		async def __aenter__(self):
			return self.session

		async def __aexit__(self, exc_type, exc, tb):
			return False

	session = AsyncMock()
	result = MagicMock()
	result.rowcount = 1
	session.execute.return_value = result
	with patch("app.services.social_source_service.SessionLocal", return_value=DummySessionManager(session)):
		deleted = __import__("asyncio").run(
			delete_social_source(1, "instagram", "https://instagram.com/artist")
		)

	assert deleted is True
	assert "DELETE FROM artist_social_sources" in str(session.execute.await_args.args[0])
	assert session.commit.await_count == 1
