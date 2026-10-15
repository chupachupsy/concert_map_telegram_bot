import asyncio
import logging
import re
import time
import unicodedata
from urllib.parse import urlparse

from aiohttp import ClientError, ClientSession
from sqlalchemy import text

from app.database.database import SessionLocal


logger = logging.getLogger(__name__)
MUSICBRAINZ_API = "https://musicbrainz.org/ws/2"
MUSICBRAINZ_USER_AGENT = "concert-map-telegram-bot/0.1.0"
PLATFORM_DOMAINS = {
	"youtube": ("youtube.com", "youtu.be"),
	"vk": ("vk.com", "vk.ru"),
	"telegram": ("t.me", "telegram.me"),
	"instagram": ("instagram.com",),
	"facebook": ("facebook.com",),
	"tiktok": ("tiktok.com",),
	"x": ("x.com", "twitter.com"),
	"soundcloud": ("soundcloud.com",),
	"bandcamp": ("bandcamp.com",),
}
_musicbrainz_request_lock = asyncio.Lock()
_last_musicbrainz_request = 0.0


def _platform_for(url: str) -> str | None:
	host = urlparse(url).hostname
	if not host:
		return None
	host = host.lower().removeprefix("www.")
	for platform, domains in PLATFORM_DOMAINS.items():
		if any(host == domain or host.endswith(f".{domain}") for domain in domains):
			return platform
	return None


def _normalize_artist_name(name: str) -> str:
	normalized = unicodedata.normalize("NFKD", name.casefold().replace("ё", "е"))
	without_marks = "".join(char for char in normalized if not unicodedata.combining(char))
	return re.sub(r"[^a-zа-я0-9]+", " ", without_marks).strip()


def _select_exact_artist(artists: list[dict], artist_name: str) -> dict | None:
	normalized_name = _normalize_artist_name(artist_name)
	if not normalized_name:
		return None
	matches = [
		artist
		for artist in artists
		if _normalize_artist_name(str(artist.get("name", ""))) == normalized_name
	]
	if len(matches) != 1:
		return None
	return matches[0]


def _canonicalize_social_url(url: str) -> str | None:
	if not isinstance(url, str):
		return None
	candidate = url.strip()
	if not candidate:
		return None
	parsed = urlparse(candidate)
	if not parsed.scheme or not parsed.netloc:
		return None
	host = parsed.hostname.lower() if parsed.hostname else ""
	if not host:
		return None
	host = host.removeprefix("www.")
	path = parsed.path.rstrip("/") if parsed.path and parsed.path != "/" else ""
	return f"{parsed.scheme.lower()}://{host}{path}"


def _social_urls(artist: dict) -> dict[str, str]:
	found = {}
	for relation in artist.get("relations", []):
		resource = _canonicalize_social_url(relation.get("url", {}).get("resource"))
		if not resource:
			continue
		platform = _platform_for(resource)
		if platform:
			found.setdefault(resource, platform)
	return found


async def _musicbrainz_get(http: ClientSession, path: str, params: dict) -> dict:
	global _last_musicbrainz_request
	async with _musicbrainz_request_lock:
		delay = 1 - (time.monotonic() - _last_musicbrainz_request)
		if delay > 0:
			await asyncio.sleep(delay)
		_last_musicbrainz_request = time.monotonic()
		async with http.get(
			f"{MUSICBRAINZ_API}/{path}",
			params=params,
			timeout=30,
		) as response:
			response.raise_for_status()
			return await response.json()


async def discover_artist_socials(event_id: int, artist_name: str | None) -> int:
	if not artist_name:
		return 0

	headers = {"User-Agent": MUSICBRAINZ_USER_AGENT}
	async with ClientSession(headers=headers) as http:
		search_results = await _musicbrainz_get(
			http,
			"artist/",
			{"query": f'artist:"{artist_name}"', "fmt": "json", "limit": "10"},
		)

		artist = _select_exact_artist(search_results.get("artists", []), artist_name)
		if artist is None:
			return 0

		artist_id = artist.get("id")
		if not artist_id:
			raise ValueError("MusicBrainz returned a matching artist without an ID")

		artist_details = await _musicbrainz_get(
			http,
			f"artist/{artist_id}",
			{"inc": "url-rels", "fmt": "json"},
		)

	found = _social_urls(artist_details)
	if not found:
		return 0

	async with SessionLocal() as session:
		for profile_url, platform in found.items():
			await session.execute(
				text(
					"""
					INSERT INTO artist_social_sources (event_id, platform, profile_url)
					VALUES (:event_id, :platform, :profile_url)
					ON CONFLICT (event_id, profile_url) DO NOTHING
					"""
				),
				{
					"event_id": event_id,
					"platform": platform,
					"profile_url": profile_url,
				},
			)
		await session.commit()
	return len(found)


async def sync_backend_artist_socials() -> int:
	async with SessionLocal() as session:
		cursor = await session.scalar(
			text(
				"""
				SELECT last_event_id
				FROM social_sync_state
				WHERE key = 'artist_socials'
				"""
			)
		)
		last_event_id = int(cursor) if cursor is not None else 0

		result = await session.execute(
			text(
				"""
				SELECT id, artist_name
				FROM events
				WHERE id > :last_event_id
				  AND artist_name IS NOT NULL
				  AND TRIM(artist_name) <> ''
				ORDER BY id
				"""
			),
			{"last_event_id": last_event_id},
		)
		events = result.mappings().all()

		if not events:
			return 0

		total = 0
		for event in events:
			total += await discover_artist_socials(event["id"], event["artist_name"])

		new_cursor = max(event["id"] for event in events)
		await session.execute(
			text(
				"""
				INSERT INTO social_sync_state (key, last_event_id)
				VALUES ('artist_socials', :last_event_id)
				ON CONFLICT (key) DO UPDATE
				SET last_event_id = EXCLUDED.last_event_id,
				    updated_at = NOW()
				"""
			),
			{"last_event_id": new_cursor},
		)
		await session.commit()
		return total


async def sync_backend_artist_socials_on_startup() -> int:
	try:
		return await sync_backend_artist_socials()
	except ClientError:
		logger.exception(
			"MusicBrainz is unavailable during startup; artist social discovery "
			"will be retried the next time the bot starts"
		)
		return 0
