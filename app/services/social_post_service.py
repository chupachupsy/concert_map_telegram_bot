from datetime import datetime

from sqlalchemy import text

from app.database.database import SessionLocal


async def reserve_social_post(
    *,
    source_id: int,
    event_id: int,
    external_id: str,
    title: str,
    url: str,
    published_at: datetime | None,
) -> int | None:
    async with SessionLocal() as session:
        params = {
            "source_id": source_id,
            "event_id": event_id,
            "external_id": external_id,
            "title": title,
            "url": url,
            "published_at": published_at,
        }
        inserted = await session.execute(
            text(
                """
                INSERT INTO news (
                    event_id, title, url, platform, published_at,
                    source_url, external_id
                )
                SELECT
                    social_source.event_id, :title, :url, social_source.platform,
                    :published_at, social_source.profile_url, :external_id
                FROM artist_social_sources AS social_source
                WHERE social_source.id = :source_id
                  AND social_source.event_id = :event_id
                ON CONFLICT (event_id, source_url, external_id) DO NOTHING
                RETURNING id
                """
            ),
            params,
        )
        news_id = inserted.scalar_one_or_none()
        if news_id is None:
            pending = await session.execute(
                text(
                    """
                    SELECT id
                    FROM news
                    WHERE event_id = :event_id
                      AND source_url = (
                          SELECT profile_url
                          FROM artist_social_sources
                          WHERE id = :source_id
                      )
                      AND external_id = :external_id
                      AND notification_sent_at IS NULL
                    FOR UPDATE
                    """
                ),
                params,
            )
            news_id = pending.scalar_one_or_none()
        await session.commit()
        return news_id


async def mark_social_post_notified(news_id: int) -> None:
    async with SessionLocal() as session:
        await session.execute(
            text(
                """
                UPDATE news
                SET notification_sent_at = NOW()
                WHERE id = :news_id AND notification_sent_at IS NULL
                """
            ),
            {"news_id": news_id},
        )
        await session.commit()
