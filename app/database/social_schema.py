from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine


async def ensure_social_schema(engine: AsyncEngine) -> None:
	statements = (
		"ALTER TABLE groups ADD COLUMN IF NOT EXISTS telegram_chat_id BIGINT",
		"ALTER TABLE groups ADD COLUMN IF NOT EXISTS telegram_admin_claimed_by BIGINT",
		"""
		CREATE TABLE IF NOT EXISTS artist_social_sources (
			id BIGSERIAL PRIMARY KEY,
			event_id BIGINT NOT NULL REFERENCES events (id) ON DELETE CASCADE,
			platform VARCHAR(32) NOT NULL,
			profile_url TEXT NOT NULL,
			feed_url TEXT,
			is_active BOOLEAN NOT NULL DEFAULT TRUE,
			last_checked_at TIMESTAMPTZ,
			created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
			UNIQUE (event_id, profile_url)
		)
		""",
		"""
		DO $$
		DECLARE
			constraint_record RECORD;
		BEGIN
			IF EXISTS (
				SELECT 1 FROM information_schema.columns
				WHERE table_schema = current_schema()
				  AND table_name = 'artist_social_sources'
				  AND column_name = 'concert_id'
			) AND NOT EXISTS (
				SELECT 1 FROM information_schema.columns
				WHERE table_schema = current_schema()
				  AND table_name = 'artist_social_sources'
				  AND column_name = 'event_id'
			) THEN
				ALTER TABLE artist_social_sources RENAME COLUMN concert_id TO event_id;
			END IF;

			FOR constraint_record IN
				SELECT conname FROM pg_constraint
				WHERE conrelid = 'artist_social_sources'::regclass
				  AND contype = 'f'
				  AND confrelid = to_regclass('concerts')
			LOOP
				EXECUTE format(
					'ALTER TABLE artist_social_sources DROP CONSTRAINT %I',
					constraint_record.conname
				);
			END LOOP;

			IF NOT EXISTS (
				SELECT 1 FROM pg_constraint
				WHERE conrelid = 'artist_social_sources'::regclass
				  AND contype = 'f'
				  AND confrelid = to_regclass('events')
			) THEN
				ALTER TABLE artist_social_sources
				ADD CONSTRAINT artist_social_sources_event_id_fkey
				FOREIGN KEY (event_id) REFERENCES events (id) ON DELETE CASCADE;
			END IF;
		END $$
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
		CREATE TABLE IF NOT EXISTS social_sync_state (
			key TEXT PRIMARY KEY,
			last_event_id BIGINT NOT NULL DEFAULT 0,
			updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
		)
		""",
		"""
		ALTER TABLE artist_social_sources
		ADD COLUMN IF NOT EXISTS telegram_last_message_id BIGINT
		""",
		"DROP INDEX IF EXISTS artist_social_sources_concert_idx",
		"""
		CREATE INDEX IF NOT EXISTS artist_social_sources_event_idx
		ON artist_social_sources (event_id, is_active)
		""",
	)

	async with engine.begin() as connection:
		for statement in statements:
			await connection.execute(text(statement))