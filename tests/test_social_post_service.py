import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock

import app.services.social_post_service as social_post_service


def test_social_post_reservation_writes_canonical_news_row(monkeypatch):
    class FakeResult:
        def scalar_one_or_none(self):
            return 19

    class DummySession:
        def __init__(self):
            self.execute = AsyncMock(return_value=FakeResult())
            self.commit = AsyncMock()

        async def __aenter__(self):
            return self

        async def __aexit__(self, _exc_type, _exc, _tb):
            return False

    session = DummySession()
    monkeypatch.setattr(
        social_post_service,
        "SessionLocal",
        lambda: session,
    )
    published_at = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)

    reserved = asyncio.run(
        social_post_service.reserve_social_post(
            source_id=5,
            event_id=7,
            external_id="post-19",
            title="New announcement",
            url="https://t.me/artist/19",
            published_at=published_at,
        )
    )

    assert reserved == 19
    sql_statement = str(session.execute.await_args.args[0])
    assert "INSERT INTO news" in sql_statement
    assert "source_url" in sql_statement
    assert "external_id" in sql_statement
    assert session.execute.await_args.args[1] == {
        "source_id": 5,
        "event_id": 7,
        "external_id": "post-19",
        "title": "New announcement",
        "url": "https://t.me/artist/19",
        "published_at": published_at,
    }
    session.commit.assert_awaited_once()


def test_pending_news_is_returned_for_notification_retry(monkeypatch):
    class FakeResult:
        def __init__(self, news_id):
            self.news_id = news_id

        def scalar_one_or_none(self):
            return self.news_id

    class DummySession:
        def __init__(self):
            self.execute = AsyncMock(
                side_effect=[FakeResult(None), FakeResult(19)]
            )
            self.commit = AsyncMock()

        async def __aenter__(self):
            return self

        async def __aexit__(self, _exc_type, _exc, _tb):
            return False

    session = DummySession()
    monkeypatch.setattr(
        social_post_service,
        "SessionLocal",
        lambda: session,
    )

    news_id = asyncio.run(
        social_post_service.reserve_social_post(
            source_id=5,
            event_id=7,
            external_id="post-19",
            title="New announcement",
            url="https://t.me/artist/19",
            published_at=None,
        )
    )

    assert news_id == 19
    assert "notification_sent_at IS NULL" in str(
        session.execute.await_args_list[1].args[0]
    )
    session.commit.assert_awaited_once()
