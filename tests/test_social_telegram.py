from app.services.social_telegram_service import _channel_username


def test_channel_username_accepts_public_channel_profile_urls():
	assert _channel_username("https://t.me/b2band") == "b2band"
	assert _channel_username("http://telegram.me/Artist_Official/") == "Artist_Official"


def test_channel_username_rejects_private_or_non_profile_links():
	assert _channel_username("https://t.me/+privateinvite") is None
	assert _channel_username("https://t.me/s/b2band") is None
	assert _channel_username("https://t.me/b2band/4149") is None
	assert _channel_username("https://example.com/b2band") is None
