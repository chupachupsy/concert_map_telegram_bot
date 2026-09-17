from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine


async def ensure_social_schema(engine: AsyncEngine) -> None:
	statements = (
		"""
		CREATE TABLE IF NOT EXISTS artist_social_sources (
			id BIGSERIAL PRIMARY KEY,
			concert_id BIGINT NOT NULL REFERENCES concerts (id) ON DELETE CASCADE,
			platform VARCHAR(32) NOT NULL,
			profile_url TEXT NOT NULL,
			feed_url TEXT,
			is_active BOOLEAN NOT NULL DEFAULT TRUE,
			last_checked_at TIMESTAMPTZ,
			created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
			UNIQUE (concert_id, profile_url)
		)
		""",
		"""
		CREATE TABLE IF NOT EXISTS social_posts (
			id BIGSERIAL PRIMARY KEY,
			source_id BIGINT NOT NULL REFERENCES artist_social_sources (id) ON DELETE CASCADE,
			external_id TEXT NOT NULL,
			title TEXT NOT NULL,
			url TEXT NOT NULL,
			published_at TIMESTAMPTZ,
			posted_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
			UNIQUE (source_id, external_id)
		)
		""",
		"""
		CREATE INDEX IF NOT EXISTS artist_social_sources_concert_idx
		ON artist_social_sources (concert_id, is_active)
		""",
	)

	async with engine.begin() as connection:
		for statement in statements:
			await connection.execute(text(statement))