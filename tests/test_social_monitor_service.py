import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

import app.services.social_monitor_service as social_monitor_service


def test_instagram_feed_post_url_is_sent_to_linked_telegram_group(monkeypatch):
	class DummySessionManager:
		def __init__(self, session):
			self.session = session

		async def __aenter__(self):
			return self.session

		async def __aexit__(self, _exc_type, _exc, _tb):
			_ = (_exc_type, _exc, _tb)
			return False

	class FakeResult:
		def mappings(self):
			return self

		def all(self):
			return [
				{
					"id": 3,
					"platform": "instagram",
					"feed_url": "https://feeds.example/artist.xml",
					"group_chat_id": -100123,
				}
			]

		def scalar_one_or_none(self):
			return 42

	session = SimpleNamespace(
		execute=AsyncMock(side_effect=[FakeResult(), FakeResult(), FakeResult()]),
		commit=AsyncMock(),
	)
	bot = SimpleNamespace(send_message=AsyncMock())
	monkeypatch.setattr(social_monitor_service, "SessionLocal", lambda: DummySessionManager(session))
	monkeypatch.setattr(
		social_monitor_service,
		"sync_backend_artist_socials",
		AsyncMock(),
	)
	telegram_sources_check = AsyncMock()
	monkeypatch.setattr(
		social_monitor_service,
		"check_telegram_sources",
		telegram_sources_check,
	)
	monkeypatch.setattr(
		social_monitor_service,
		"_load_feed",
		AsyncMock(
			return_value=[
				social_monitor_service.SocialPost(
					external_id="instagram-post-42",
					title="New photo",
					url="https://www.instagram.com/p/example/",
					published_at=None,
				)
			]
		),
	)

	asyncio.run(social_monitor_service.check_social_sources(bot))

	telegram_sources_check.assert_awaited_once_with(bot)
	bot.send_message.assert_awaited_once_with(
		chat_id=-100123,
		text=(
			"Новая публикация (instagram):\n"
			"https://www.instagram.com/p/example/"
		),
		disable_web_page_preview=True,
	)


def test_failed_instagram_delivery_removes_post_reservation(monkeypatch):
	class DummySessionManager:
		def __init__(self, session):
			self.session = session

		async def __aenter__(self):
			return self.session

		async def __aexit__(self, _exc_type, _exc, _tb):
			return False

	class FakeResult:
		def mappings(self):
			return self

		def all(self):
			return [
				{
					"id": 3,
					"platform": "instagram",
					"feed_url": "https://feeds.example/artist.xml",
					"group_chat_id": -100123,
				}
			]

		def scalar_one_or_none(self):
			return 42

	session = SimpleNamespace(
		execute=AsyncMock(side_effect=[FakeResult(), FakeResult(), FakeResult()]),
		commit=AsyncMock(),
	)
	bot = SimpleNamespace(send_message=AsyncMock(side_effect=RuntimeError("Telegram down")))
	monkeypatch.setattr(social_monitor_service, "SessionLocal", lambda: DummySessionManager(session))
	monkeypatch.setattr(
		social_monitor_service,
		"sync_backend_artist_socials",
		AsyncMock(),
	)
	monkeypatch.setattr(
		social_monitor_service,
		"check_telegram_sources",
		AsyncMock(),
	)
	monkeypatch.setattr(
		social_monitor_service,
		"_load_feed",
		AsyncMock(
			return_value=[
				social_monitor_service.SocialPost(
					external_id="instagram-post-42",
					title="New photo",
					url="https://www.instagram.com/p/example/",
					published_at=None,
				)
			]
		),
	)
	forget_post = AsyncMock()
	monkeypatch.setattr(social_monitor_service, "_forget_failed_post", forget_post)

	with pytest.raises(RuntimeError, match="Telegram down"):
		asyncio.run(social_monitor_service.check_social_sources(bot))

	forget_post.assert_awaited_once_with(3, "instagram-post-42")
