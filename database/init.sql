ALTER TABLE groups ADD COLUMN IF NOT EXISTS telegram_chat_id BIGINT;
ALTER TABLE groups ADD COLUMN IF NOT EXISTS telegram_admin_claimed_by BIGINT;

CREATE TABLE IF NOT EXISTS artist_social_sources (
    id BIGSERIAL PRIMARY KEY,
    event_id BIGINT NOT NULL REFERENCES events (id) ON DELETE CASCADE,
    platform VARCHAR(32) NOT NULL,
    profile_url TEXT NOT NULL,
    feed_url TEXT,
    telegram_last_message_id BIGINT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    last_checked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (event_id, profile_url)
);

CREATE TABLE IF NOT EXISTS social_sync_state (
    key TEXT PRIMARY KEY,
    last_event_id BIGINT NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS artist_social_sources_event_idx
    ON artist_social_sources (event_id, is_active);

CREATE TABLE IF NOT EXISTS social_posts (
    id BIGSERIAL PRIMARY KEY,
    source_id BIGINT NOT NULL REFERENCES artist_social_sources (id) ON DELETE CASCADE,
    external_id TEXT NOT NULL,
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    published_at TIMESTAMPTZ,
    posted_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (source_id, external_id)
);