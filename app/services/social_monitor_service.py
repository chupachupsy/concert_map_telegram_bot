import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timezone

import feedparser
from aiogram import Bot
from aiohttp import ClientSession
from sqlalchemy import text

from app.database.database import SessionLocal
from app.services.social_discovery_service import sync_backend_artist_socials
from app.services.social_post_service import (
	mark_social_post_notified,
	reserve_social_post,
)
from app.services.social_telegram_service import check_telegram_sources

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SocialPost:
	external_id: str
	title: str
	url: str
	published_at: datetime | None


def _parse_feed(content: bytes) -> list[SocialPost]:
	feed = feedparser.parse(content)
	posts = []
	for entry in feed.entries:
		url = entry.get("link")
		if not url:
			continue
		external_id = entry.get("id") or url
		published_at = None
		if entry.get("published_parsed"):
			published_at = datetime(
				*entry.published_parsed[:6],
				tzinfo=timezone.utc,
			)
		posts.append(
			SocialPost(
				external_id=external_id,
				title=entry.get("title") or "Новая публикация",
				url=url,
				published_at=published_at,
			)
		)
	return posts


async def _load_feed(session: ClientSession, feed_url: str) -> list[SocialPost]:
	async with session.get(feed_url, timeout=30) as response:
		response.raise_for_status()
		return _parse_feed(await response.read())


async def check_social_sources(bot: Bot) -> None:
	await sync_backend_artist_socials()
	await check_telegram_sources(bot)
	async with SessionLocal() as session:
		result = await session.execute(
			text(
				"""
				SELECT s.id, s.event_id, s.platform, s.feed_url,
					g.telegram_chat_id AS group_chat_id
				FROM artist_social_sources s
				JOIN events e ON e.id = s.event_id
				JOIN LATERAL (
					SELECT telegram_chat_id FROM groups
					WHERE event_id = e.id AND telegram_chat_id IS NOT NULL
					ORDER BY id DESC LIMIT 1
				) g ON TRUE
				WHERE s.is_active AND s.feed_url IS NOT NULL
				  AND s.platform <> 'telegram'
				"""
			)
		)
		sources = result.mappings().all()
	logger.info("Social monitor: feed_sources=%s", len(sources))

	async with ClientSession(headers={"User-Agent": "concert-map-bot/1.0"}) as http:
		for source in sources:
			try:
				posts = await _load_feed(http, source["feed_url"])
			except Exception as error:
				logger.warning(
					"Social feed check failed (source_id=%s url=%s): %s",
					source["id"],
					source["feed_url"],
					error,
				)
				continue

			async with SessionLocal() as session:
				await session.execute(
					text(
						"UPDATE artist_social_sources SET last_checked_at = NOW() "
						"WHERE id = :source_id"
					),
					{"source_id": source["id"]},
				)
				await session.commit()

			for post in reversed(posts):
				news_id = await reserve_social_post(
					source_id=source["id"],
					event_id=source["event_id"],
					external_id=post.external_id,
					title=post.title[:1000],
					url=post.url,
					published_at=post.published_at,
				)
				if news_id is None:
					continue

				await bot.send_message(
					chat_id=source["group_chat_id"],
					text=f"Новая публикация ({source['platform']}):\n{post.url}",
					disable_web_page_preview=True,
				)
				await mark_social_post_notified(news_id)


async def social_monitor_loop(bot: Bot, interval_seconds: int) -> None:
	while True:
		try:
			await check_social_sources(bot)
		except Exception as error:
			logger.exception("Social monitor failed: %s", error)
		await asyncio.sleep(interval_seconds)