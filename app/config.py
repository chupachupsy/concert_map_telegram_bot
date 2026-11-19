import os

from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
TELEGRAM_API_ID = os.getenv("TELEGRAM_API_ID")
TELEGRAM_API_HASH = os.getenv("TELEGRAM_API_HASH")
TELEGRAM_USER_SESSION = os.getenv("TELEGRAM_USER_SESSION", "telegram_user")
BOT_USERNAME = os.getenv("BOT_USERNAME", "").lstrip("@")
BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000").rstrip("/")
TELEGRAM_MODERATION_TOKEN = os.getenv("TELEGRAM_MODERATION_TOKEN") or None
_telegram_admin_ids = os.getenv("TELEGRAM_ADMIN_IDS", "")
try:
	TELEGRAM_ADMIN_IDS = frozenset(
		int(value.strip())
		for value in _telegram_admin_ids.split(",")
		if value.strip()
	)
except ValueError as error:
	raise ValueError("TELEGRAM_ADMIN_IDS must be comma-separated integer IDs") from error
if any(user_id <= 0 for user_id in TELEGRAM_ADMIN_IDS):
	raise ValueError("TELEGRAM_ADMIN_IDS must contain positive IDs")
TELEGRAM_PROXY = os.getenv("TELEGRAM_PROXY") or None
TELEGRAM_GROUP_SERVICE_TOKEN = os.getenv("TELEGRAM_GROUP_SERVICE_TOKEN") or None
TELEGRAM_GROUP_SERVICE_HOST = os.getenv("TELEGRAM_GROUP_SERVICE_HOST", "127.0.0.1")
TELEGRAM_GROUP_SERVICE_PORT = int(os.getenv("TELEGRAM_GROUP_SERVICE_PORT", "8100"))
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