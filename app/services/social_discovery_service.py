import json
import re
from urllib.parse import urlparse
from xml.etree import ElementTree

from aiohttp import ClientSession
from sqlalchemy import text

from app.config import YANDEX_API_KEY, YANDEX_FOLDER_ID
from app.database.database import SessionLocal


PLATFORM_DOMAINS = {
	"youtube": ("youtube.com", "youtu.be"),
	"vk": ("vk.com", "vk.ru"),
	"telegram": ("t.me", "telegram.me"),
	"instagram": ("instagram.com",),
	"facebook": ("facebook.com",),
	"tiktok": ("tiktok.com",),
}

KNOWN_ARTIST_PROFILES = {
	"николай басков": [
		"https://vk.com/nikolay_baskov_official",
		"https://t.me/nikolaybaskov",
		"https://www.instagram.com/nikolaybaskovofficial/",
	],
	"nikolay baskov": [
		"https://vk.com/nikolay_baskov_official",
		"https://t.me/nikolaybaskov",
		"https://www.instagram.com/nikolaybaskovofficial/",
	],
}


def _platform_for(url: str) -> str | None:
	host = urlparse(url).netloc.lower().removeprefix("www.")
	for platform, domains in PLATFORM_DOMAINS.items():
		if any(host == domain or host.endswith(f".{domain}") for domain in domains):
			return platform
	return None


def _normalize_artist_name(name: str) -> str:
	return re.sub(r"[^a-zа-я0-9]+", " ", name.lower().replace("ё", "е")).strip()


def get_known_artist_profiles(artist_name: str) -> list[str]:
	normalized = _normalize_artist_name(artist_name)
	if not normalized:
		return []

	for key, profiles in KNOWN_ARTIST_PROFILES.items():
		if normalized == _normalize_artist_name(key):
			return profiles[:]

	if any(token in normalized for token in ("басков", "baskov")):
		return KNOWN_ARTIST_PROFILES["николай басков"][:]
	return []


async def discover_artist_socials(concert_id: int, artist_name: str) -> int:
	found: dict[str, str] = {}
	for profile_url in get_known_artist_profiles(artist_name):
		platform = _platform_for(profile_url)
		if platform:
			found.setdefault(profile_url, platform)

	if YANDEX_API_KEY and YANDEX_FOLDER_ID:
		url = "https://searchapi.api.cloud.yandex.net/v2/web/search"
		payload = {
			"query": {
				"search_type": "SEARCH_TYPE_RU",
				"query_text": f'"{artist_name}" официальные соцсети',
			},
			"sort_spec": {"sort_mode": "SORT_MODE_BY_RELEVANCE"},
			"group_spec": {
				"group_mode": "GROUP_MODE_FLAT",
				"groups_on_page": 10,
				"docs_in_group": 3,
			},
			"folder_id": YANDEX_FOLDER_ID,
			"region": "225",
			"l10n": "LOCALIZATION_RU",
			"max_passages": 1,
			"response_format": "FORMAT_JSON",
		}
		try:
			async with ClientSession(
				headers={
					"Authorization": f"Api-Key {YANDEX_API_KEY}",
					"Content-Type": "application/json",
					"User-Agent": "concert-map-bot/1.0",
				}
			) as http:
				async with http.post(url, json=payload, timeout=30) as response:
					body = await response.text()
					print(
						f"Social discovery: artist={artist_name!r}, "
						f"status={response.status}, url={url}"
					)
					if response.status >= 400:
						print(f"Yandex Search API response: {body[:1000]}")
						response.raise_for_status()
				for profile_url in _extract_urls(body):
					platform = _platform_for(profile_url or "")
					if platform and profile_url:
						found.setdefault(profile_url, platform)
		except Exception as error:
			print(f"Social discovery failed for {artist_name}: {error}")

	if not found:
		print(f"Social discovery: no candidate URLs found for {artist_name!r}")
		return 0

	print(f"Social discovery: social_profiles={len(found)}")
	async with SessionLocal() as session:
		for profile_url, platform in found.items():
			await session.execute(
				text(
					"""
					INSERT INTO artist_social_sources (concert_id, platform, profile_url)
					VALUES (:concert_id, :platform, :profile_url)
					ON CONFLICT (concert_id, profile_url) DO NOTHING
					"""
				),
				{
					"concert_id": concert_id,
					"platform": platform,
					"profile_url": profile_url,
				},
			)
		await session.commit()
	return len(found)


def _extract_urls(body: str) -> list[str]:
	urls: set[str] = set()
	try:
		data = json.loads(body)
		_collect_json_urls(data, urls)
		raw_data = data.get("rawData") if isinstance(data, dict) else None
		if raw_data:
			_collect_xml_urls(raw_data, urls)
	except (json.JSONDecodeError, ElementTree.ParseError):
		_collect_xml_urls(body, urls)
	return sorted(urls)


def _collect_json_urls(value: object, urls: set[str]) -> None:
	if isinstance(value, str) and value.startswith(("http://", "https://")):
		urls.add(value)
	elif isinstance(value, dict):
		for item in value.values():
			_collect_json_urls(item, urls)
	elif isinstance(value, list):
		for item in value:
			_collect_json_urls(item, urls)


def _collect_xml_urls(raw_data: str, urls: set[str]) -> None:
	root = ElementTree.fromstring(raw_data)
	for element in root.iter():
		if element.tag.rsplit("}", 1)[-1] == "url" and element.text:
			urls.add(element.text.strip())