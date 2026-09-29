import asyncio

from telethon import TelegramClient

from app.config import TELEGRAM_API_HASH, TELEGRAM_API_ID, TELEGRAM_USER_SESSION


telegram_session_lock = asyncio.Lock()


def create_telegram_client() -> TelegramClient:
	return TelegramClient(
		TELEGRAM_USER_SESSION,
		int(TELEGRAM_API_ID),
		TELEGRAM_API_HASH,
	)
