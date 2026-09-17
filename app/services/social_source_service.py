from sqlalchemy import text

from app.database.database import SessionLocal


async def add_social_source(
	concert_id: int,
	platform: str,
	profile_url: str,
	feed_url: str | None,
) -> bool:
	async with SessionLocal() as session:
		result = await session.execute(
			text(
				"""
				INSERT INTO artist_social_sources
				(concert_id, platform, profile_url, feed_url)
				VALUES (:concert_id, :platform, :profile_url, :feed_url)
				ON CONFLICT (concert_id, profile_url) DO UPDATE
				SET platform = EXCLUDED.platform,
					feed_url = EXCLUDED.feed_url,
					is_active = TRUE
				RETURNING id
				"""
			),
			{
				"concert_id": concert_id,
				"platform": platform,
				"profile_url": profile_url,
				"feed_url": feed_url,
			},
		)
		await session.commit()
		return result.scalar_one_or_none() is not None


async def list_social_sources(concert_id: int) -> list[dict]:
	async with SessionLocal() as session:
		result = await session.execute(
			text(
				"""
				SELECT platform, profile_url, feed_url, is_active, last_checked_at
				FROM artist_social_sources
				WHERE concert_id = :concert_id
				ORDER BY id
				"""
			),
			{"concert_id": concert_id},
		)
		return [dict(row) for row in result.mappings().all()]