from app.services.social_discovery_service import (
	_platform_for,
	_normalize_artist_name,
	_select_exact_artist,
	_social_urls,
)


def test_platform_recognizes_supported_social_urls():
	assert _platform_for("https://vk.com/artist") == "vk"
	assert _platform_for("https://t.me/artist") == "telegram"
	assert _platform_for("https://www.instagram.com/artist/") == "instagram"
	assert _platform_for("https://x.com/artist") == "x"
	assert _platform_for("https://notinstagram.com/artist") is None
	assert _platform_for("not a url") is None


def test_artist_names_normalize_case_accents_and_cyrillic_yo():
	assert _normalize_artist_name("Beyoncé") == _normalize_artist_name("Beyonce")
	assert _normalize_artist_name("Ёлка") == _normalize_artist_name("елка")


def test_musicbrainz_artist_match_requires_one_exact_name():
	artists = [
		{"id": "artist-1", "name": "Nikolay Baskov"},
		{"id": "artist-2", "name": "Nikolay Baskov Tribute"},
	]

	assert _select_exact_artist(artists, "nikolay baskov") == artists[0]
	assert _select_exact_artist(artists, "Baskov") is None
	assert _select_exact_artist(
		[artists[0], {"id": "artist-3", "name": "Nikolay Baskov"}],
		"Nikolay Baskov",
	) is None


def test_musicbrainz_relations_are_filtered_to_social_platforms():
	artist = {
		"relations": [
			{"url": {"resource": "https://www.instagram.com/artist/"}},
			{"url": {"resource": "https://artist.example.com"}},
			{"url": {"resource": "not a url"}},
		]
	}

	assert _social_urls(artist) == {
		"https://www.instagram.com/artist/": "instagram",
	}
