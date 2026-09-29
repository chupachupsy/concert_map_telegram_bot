from app.services.telegram_group_service import _bot_api_chat_id


def test_basic_group_id_is_converted_for_bot_api():
	assert _bot_api_chat_id(12345) == -12345
	assert _bot_api_chat_id(-12345) == -12345
