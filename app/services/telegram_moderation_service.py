from typing import Any

from aiohttp import ClientSession, ClientTimeout

from app.config import (
	BACKEND_URL,
	TELEGRAM_ADMIN_IDS,
	TELEGRAM_MODERATION_TOKEN,
)


_TIMEOUT = ClientTimeout(total=15)


class TelegramModerationError(RuntimeError):
	pass


def _request_headers() -> dict[str, str]:
	if not TELEGRAM_MODERATION_TOKEN:
		raise TelegramModerationError(
			"Telegram moderation is not configured in the bot"
		)
	return {"X-Telegram-Moderation-Token": TELEGRAM_MODERATION_TOKEN}


def _require_admin(telegram_user_id: int) -> None:
	if telegram_user_id not in TELEGRAM_ADMIN_IDS:
		raise PermissionError("Telegram administrator is not allowed")


async def list_pending_submissions(telegram_user_id: int) -> list[dict[str, Any]]:
	_require_admin(telegram_user_id)
	headers = _request_headers()
	async with ClientSession(timeout=_TIMEOUT) as http:
		async with http.get(
			f"{BACKEND_URL}/api/internal/telegram/event-submissions",
			params={"telegram_user_id": telegram_user_id},
			headers=headers,
		) as response:
			if response.status >= 400:
				detail = (await response.text())[:500]
				raise TelegramModerationError(
					f"Backend rejected the moderation request "
					f"(HTTP {response.status}): {detail}"
				)
			data = await response.json()
	if not isinstance(data, list):
		raise TelegramModerationError("Backend returned an invalid submissions list")
	return data


async def review_submission(
	telegram_user_id: int,
	submission_id: int,
	action: str,
) -> dict[str, Any]:
	_require_admin(telegram_user_id)
	if action not in {"approve", "reject"}:
		raise ValueError("Unsupported event submission action")
	headers = _request_headers()
	async with ClientSession(timeout=_TIMEOUT) as http:
		async with http.post(
			f"{BACKEND_URL}/api/internal/telegram/event-submissions/"
			f"{submission_id}/review",
			headers=headers,
			json={
				"telegram_user_id": telegram_user_id,
				"action": action,
				"rejection_reason": (
					"Отклонено администратором в Telegram"
					if action == "reject"
					else None
				),
			},
		) as response:
			if response.status >= 400:
				detail = (await response.text())[:500]
				raise TelegramModerationError(
					f"Backend rejected the moderation request "
					f"(HTTP {response.status}): {detail}"
				)
			data = await response.json()
	if not isinstance(data, dict):
		raise TelegramModerationError("Backend returned an invalid review result")
	return data
