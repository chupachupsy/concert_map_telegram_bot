from app.services.social_discovery_service import _platform_for, get_known_artist_profiles


def test_platform_recognizes_common_social_urls():
    assert _platform_for("https://vk.com/nikolay_baskov_official") == "vk"
    assert _platform_for("https://t.me/nikolaybaskov") == "telegram"
    assert _platform_for("https://www.instagram.com/nikolaybaskovofficial/") == "instagram"


def test_known_artist_profiles_include_baskov_candidates():
    profiles = get_known_artist_profiles("Николай Басков")
    assert "https://vk.com/nikolay_baskov_official" in profiles
    assert "https://t.me/nikolaybaskov" in profiles
    assert "https://www.instagram.com/nikolaybaskovofficial/" in profiles
