import asyncio
from datetime import timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

import app.services.social_monitor_service as social_monitor_service


def test_feed_posts_have_nonempty_title_and_utc_published_at():
	posts = social_monitor_service._parse_feed(
		b"""<?xml version="1.0"?>
		<rss version="2.0">
		  <channel>
		    <title>Artist</title>
		    <item>
		      <guid>post-1</guid>
		      <title></title>
		      <link>https://example.com/post-1</link>
		      <pubDate>Thu, 26 Nov 2026 12:00:00 GMT</pubDate>
		    </item>
		  </channel>
		</rss>"""
	)

	assert len(posts) == 1
	assert posts[0].title == "Новая публикация"
	assert posts[0].published_at is not None
	assert posts[0].published_at.tzinfo == timezone.utc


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
					"event_id": 7,
					"platform": "instagram",
					"feed_url": "https://feeds.example/artist.xml",
					"group_chat_id": -100123,
				}
			]

		def scalar_one_or_none(self):
			return 42

	session = SimpleNamespace(
		execute=AsyncMock(side_effect=[FakeResult(), FakeResult()]),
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
	reserve_post = AsyncMock(return_value=19)
	monkeypatch.setattr(
		social_monitor_service,
		"reserve_social_post",
		reserve_post,
	)
	mark_notified = AsyncMock()
	monkeypatch.setattr(
		social_monitor_service,
		"mark_social_post_notified",
		mark_notified,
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
	reserve_post.assert_awaited_once_with(
		source_id=3,
		event_id=7,
		external_id="instagram-post-42",
		title="New photo",
		url="https://www.instagram.com/p/example/",
		published_at=None,
	)
	mark_notified.assert_awaited_once_with(19)
	bot.send_message.assert_awaited_once_with(
		chat_id=-100123,
		text=(
			"Новая публикация (instagram):\n"
			"https://www.instagram.com/p/example/"
		),
		disable_web_page_preview=True,
	)


def test_failed_instagram_delivery_keeps_news_pending_for_retry(monkeypatch):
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
					"event_id": 7,
					"platform": "instagram",
					"feed_url": "https://feeds.example/artist.xml",
					"group_chat_id": -100123,
				}
			]

		def scalar_one_or_none(self):
			return 42

	session = SimpleNamespace(
		execute=AsyncMock(side_effect=[FakeResult(), FakeResult()]),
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
		"reserve_social_post",
		AsyncMock(return_value=19),
	)
	mark_notified = AsyncMock()
	monkeypatch.setattr(
		social_monitor_service,
		"mark_social_post_notified",
		mark_notified,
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
	with pytest.raises(RuntimeError, match="Telegram down"):
		asyncio.run(social_monitor_service.check_social_sources(bot))

	mark_notified.assert_not_awaited()


def test_duplicate_social_post_is_not_notified_again(monkeypatch):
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
					"event_id": 7,
					"platform": "instagram",
					"feed_url": "https://feeds.example/artist.xml",
					"group_chat_id": -100123,
				}
			]

	session = SimpleNamespace(
		execute=AsyncMock(side_effect=[FakeResult(), FakeResult()]),
		commit=AsyncMock(),
	)
	bot = SimpleNamespace(send_message=AsyncMock())
	monkeypatch.setattr(
		social_monitor_service,
		"SessionLocal",
		lambda: DummySessionManager(session),
	)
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
		"reserve_social_post",
		AsyncMock(return_value=None),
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

	bot.send_message.assert_not_awaited()
