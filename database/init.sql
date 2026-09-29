CREATE TABLE IF NOT EXISTS concerts (
    id BIGSERIAL PRIMARY KEY,
    title VARCHAR(255) NOT NULL,
    artist_name VARCHAR(255) NOT NULL,
    date TIMESTAMPTZ,
    venue VARCHAR(255),
    description TEXT,
    group_chat_id BIGINT,
    group_created_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

UPDATE concerts
SET group_chat_id = -group_chat_id
WHERE group_chat_id > 0;

CREATE INDEX IF NOT EXISTS concerts_date_idx ON concerts (date);

CREATE TABLE IF NOT EXISTS artist_social_sources (
    id BIGSERIAL PRIMARY KEY,
    concert_id BIGINT NOT NULL REFERENCES concerts (id) ON DELETE CASCADE,
    platform VARCHAR(32) NOT NULL,
    profile_url TEXT NOT NULL,
    feed_url TEXT,
    telegram_last_message_id BIGINT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    last_checked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (concert_id, profile_url)
);

CREATE INDEX IF NOT EXISTS artist_social_sources_concert_idx
    ON artist_social_sources (concert_id, is_active);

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