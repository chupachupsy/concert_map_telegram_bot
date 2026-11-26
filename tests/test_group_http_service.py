import asyncio
import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

from aiohttp import web
import app.services.group_http_service as group_http_service


def test_internal_endpoint_requires_token(monkeypatch):
    called = False

    async def create_group(concert, *, group_id, enable_creator_admin=False):
        nonlocal called
        called = True
        assert group_id == 8
        return -123, "https://t.me/+invite", ""

    async def json_body():
        return {"group_id": 8, "event_id": 1, "title": "Concert"}

    monkeypatch.setattr(group_http_service, "TELEGRAM_GROUP_SERVICE_TOKEN", "secret")
    monkeypatch.setattr(group_http_service, "create_concert_group", create_group)
    request = SimpleNamespace(headers={}, json=json_body)

    response = asyncio.run(group_http_service.create_group(request))

    assert response.status == 401
    assert not called


def test_internal_endpoint_creates_group_with_event_artist_and_invite(monkeypatch):
    captured = {}

    async def create_group(concert, *, group_id, enable_creator_admin=False):
        captured["concert"] = concert
        captured["group_id"] = group_id
        captured["enable_creator_admin"] = enable_creator_admin
        return -123, "https://t.me/+invite", ""

    async def json_body():
        return {
            "group_id": 17,
            "event_id": 7,
            "title": "Summer show",
            "artist_name": "The Artist",
            "starts_at": "2026-10-16T00:00:00+00:00",
            "place_name": "Arena",
        }

    monkeypatch.setattr(group_http_service, "TELEGRAM_GROUP_SERVICE_TOKEN", "secret")
    monkeypatch.setattr(group_http_service, "create_concert_group", create_group)
    request = SimpleNamespace(
        headers={"X-Internal-Token": "secret"},
        json=json_body,
    )

    response = asyncio.run(group_http_service.create_group(request))

    assert response.status == 200
    assert json.loads(response.text) == {
        "telegram_chat_id": -123,
        "invite_url": "https://t.me/+invite",
    }
    concert = captured["concert"]
    assert captured["group_id"] == 17
    assert captured["enable_creator_admin"] is True
    assert (concert.id, concert.title, concert.artist_name, concert.venue) == (
        7,
        "Summer show",
        "The Artist",
        "Arena",
    )
    assert concert.date == datetime(2026, 10, 16, tzinfo=timezone.utc)


def test_internal_group_info_returns_live_telegram_member_count(monkeypatch):
    class FakeResult:
        def mappings(self):
            return self

        def one_or_none(self):
            return {
                "id": 17,
                "event_id": 7,
                "telegram_chat_id": -123,
                "telegram_invite_url": "https://t.me/+invite",
            }

    class DummySessionManager:
        async def __aenter__(self):
            return self

        async def __aexit__(self, _exc_type, _exc, _tb):
            return False

        async def execute(self, *_args, **_kwargs):
            return FakeResult()

    bot = SimpleNamespace(
        get_chat=AsyncMock(
            return_value=SimpleNamespace(title="Concert group", username="concert")
        ),
        get_chat_member_count=AsyncMock(return_value=24),
    )
    app = web.Application()
    app[group_http_service.TELEGRAM_BOT_APP_KEY] = bot
    request = SimpleNamespace(
        headers={"X-Internal-Token": "secret"},
        app=app,
        match_info={"group_id": "17"},
    )
    monkeypatch.setattr(group_http_service, "TELEGRAM_GROUP_SERVICE_TOKEN", "secret")
    monkeypatch.setattr(
        group_http_service,
        "SessionLocal",
        lambda: DummySessionManager(),
    )

    response = asyncio.run(group_http_service.get_group_info(request))

    assert response.status == 200
    assert json.loads(response.text) == {
        "group_id": 17,
        "event_id": 7,
        "title": "Concert group",
        "username": "concert",
        "invite_url": "https://t.me/+invite",
        "member_count": 24,
    }
    bot.get_chat.assert_awaited_once_with(-123)
    bot.get_chat_member_count.assert_awaited_once_with(chat_id=-123)
