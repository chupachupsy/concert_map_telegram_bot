import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import app.bot.handlers.start as start_handler


def test_admin_can_list_pending_event_submissions(monkeypatch):
	message = SimpleNamespace(
		from_user=SimpleNamespace(id=77),
		answer=AsyncMock(),
	)
	monkeypatch.setattr(start_handler, "TELEGRAM_ADMIN_IDS", frozenset({77}))
	list_pending = AsyncMock(
		return_value=[
			{
				"id": 12,
				"title": "Concert",
				"starts_at": "2027-01-01T19:00:00",
				"venue_name": "Hall",
				"city": "Minsk",
				"artist_name": "Artist",
				"user_name": "User",
				"website_url": "https://example.com",
			}
		]
	)
	monkeypatch.setattr(start_handler, "list_pending_submissions", list_pending)

	asyncio.run(start_handler.pending_events_handler(message))

	list_pending.assert_awaited_once_with(77)
	message.answer.assert_awaited_once()
	assert "Заявка #12: Concert" in message.answer.await_args.args[0]
	assert message.answer.await_args.kwargs["reply_markup"].inline_keyboard


def test_only_configured_telegram_admin_can_review_submission(monkeypatch):
	callback = SimpleNamespace(
		from_user=SimpleNamespace(id=77),
		data="event_submission:approve:12",
		answer=AsyncMock(),
		message=SimpleNamespace(edit_reply_markup=AsyncMock()),
	)
	monkeypatch.setattr(start_handler, "TELEGRAM_ADMIN_IDS", frozenset({77}))
	review = AsyncMock(return_value={"status": "approved"})
	monkeypatch.setattr(start_handler, "review_submission", review)

	asyncio.run(start_handler.review_submission_callback(callback))

	review.assert_awaited_once_with(77, 12, "approve")
	callback.answer.assert_awaited_once_with("Событие добавлено.")
	callback.message.edit_reply_markup.assert_awaited_once_with(reply_markup=None)


def test_unconfigured_telegram_user_cannot_review_submission(monkeypatch):
	callback = SimpleNamespace(
		from_user=SimpleNamespace(id=77),
		data="event_submission:approve:12",
		answer=AsyncMock(),
		message=None,
	)
	monkeypatch.setattr(start_handler, "TELEGRAM_ADMIN_IDS", frozenset({88}))
	review = AsyncMock()
	monkeypatch.setattr(start_handler, "review_submission", review)

	asyncio.run(start_handler.review_submission_callback(callback))

	review.assert_not_awaited()
	callback.answer.assert_awaited_once_with(
		"Действие доступно только администраторам.", show_alert=True
	)
