from sqlalchemy import text

from app.database.database import SessionLocal


async def add_social_source(
	event_id: int,
	platform: str,
	profile_url: str,
	feed_url: str | None,
) -> bool:
	async with SessionLocal() as session:
		result = await session.execute(
			text(
				"""
				INSERT INTO artist_social_sources
				(event_id, platform, profile_url, feed_url)
				VALUES (:event_id, :platform, :profile_url, :feed_url)
				ON CONFLICT (event_id, profile_url) DO UPDATE
				SET platform = EXCLUDED.platform,
					feed_url = EXCLUDED.feed_url,
					is_active = TRUE
				RETURNING id
				"""
			),
			{
				"event_id": event_id,
				"platform": platform,
				"profile_url": profile_url,
				"feed_url": feed_url,
			},
		)
		await session.commit()
		return result.scalar_one_or_none() is not None


async def list_social_sources(event_id: int) -> list[dict]:
	async with SessionLocal() as session:
		result = await session.execute(
			text(
				"""
				SELECT platform, profile_url, feed_url, is_active, last_checked_at
				FROM artist_social_sources
				WHERE event_id = :event_id
				ORDER BY id
				"""
			),
			{"event_id": event_id},
		)
		return [dict(row) for row in result.mappings().all()]