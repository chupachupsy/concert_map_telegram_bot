import asyncio
import json
from datetime import datetime, timezone
from types import SimpleNamespace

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
