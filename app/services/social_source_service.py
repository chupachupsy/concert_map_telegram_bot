from sqlalchemy import text

from app.database.database import SessionLocal
from app.services.social_discovery_service import _canonicalize_social_url, _platform_for


def _normalize_platform(platform: str) -> str:
	platform_key = platform.lower().strip()
	platform_aliases = {"twitter": "x"}
	return platform_aliases.get(platform_key, platform_key)


async def add_social_source(
	event_id: int,
	platform: str,
	profile_url: str,
	feed_url: str | None,
) -> bool:
	platform_key = _normalize_platform(platform)
	canonical_profile_url = _canonicalize_social_url(profile_url)
	if not canonical_profile_url:
		return False
	platform_from_url = _platform_for(canonical_profile_url)
	if platform_from_url is None or platform_from_url != platform_key:
		return False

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
				"platform": platform_key,
				"profile_url": canonical_profile_url,
				"feed_url": feed_url,
			},
		)
		await session.commit()
		return result.scalar_one_or_none() is not None


async def delete_social_source(
	event_id: int,
	platform: str,
	profile_url: str,
) -> bool:
	platform_key = _normalize_platform(platform)
	canonical_profile_url = _canonicalize_social_url(profile_url)
	if not canonical_profile_url:
		return False

	async with SessionLocal() as session:
		result = await session.execute(
			text(
				"""
				DELETE FROM artist_social_sources
				WHERE event_id = :event_id
				  AND platform = :platform
				  AND profile_url = :profile_url
				RETURNING id
				"""
			),
			{
				"event_id": event_id,
				"platform": platform_key,
				"profile_url": canonical_profile_url,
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
		sources = [dict(row) for row in result.mappings().all()]
		for source in sources:
			source["status"] = "активен" if source.get("is_active") else "неактивен"
		return sources