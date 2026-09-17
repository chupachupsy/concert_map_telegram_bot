import os

from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
TELEGRAM_API_ID = os.getenv("TELEGRAM_API_ID")
TELEGRAM_API_HASH = os.getenv("TELEGRAM_API_HASH")
TELEGRAM_USER_SESSION = os.getenv("TELEGRAM_USER_SESSION", "telegram_user")
BOT_USERNAME = os.getenv("BOT_USERNAME", "").lstrip("@")
TELEGRAM_PROXY = os.getenv("TELEGRAM_PROXY") or None
YANDEX_API_KEY = os.getenv("YANDEX_API_KEY") or None
YANDEX_FOLDER_ID = os.getenv("YANDEX_FOLDER_ID") or None
SOCIAL_CHECK_INTERVAL_SECONDS = int(
    os.getenv("SOCIAL_CHECK_INTERVAL_SECONDS", "900")
)

if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN is not set")

if not TELEGRAM_API_ID or not TELEGRAM_API_HASH:
    raise ValueError("TELEGRAM_API_ID and TELEGRAM_API_HASH must be set")

if not BOT_USERNAME:
    raise ValueError("BOT_USERNAME is not set")

if SOCIAL_CHECK_INTERVAL_SECONDS < 60:
    raise ValueError("SOCIAL_CHECK_INTERVAL_SECONDS must be at least 60")