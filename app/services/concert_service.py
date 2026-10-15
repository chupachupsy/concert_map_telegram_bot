from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True)
class Concert:
	id: int
	title: str
	artist_name: str | None
	date: date | datetime | None
	venue: str | None
	group_chat_id: int | None

	@property
	def group_title(self) -> str:
		artist_name = self.artist_name.strip() if self.artist_name else ""
		title = f"{artist_name} — {self.title.strip()}" if artist_name else self.title.strip()
		if self.date:
			title = f"{title} — {self.date:%d.%m.%Y}"
		return title[:128].rstrip()


async def list_concerts(session: AsyncSession) -> list[Concert]:
	result = await session.execute(
		text(
			"SELECT e.id, e.title, e.artist_name, e.starts_at AS date, "
			"e.place_name AS venue, "
			"(SELECT g.telegram_chat_id FROM groups g "
			"WHERE g.event_id = e.id AND g.telegram_chat_id IS NOT NULL "
			"ORDER BY g.id DESC LIMIT 1) AS group_chat_id "
			"FROM events e ORDER BY e.starts_at NULLS LAST, e.id"
		)
	)
	return [Concert(**row) for row in result.mappings().all()]


async def get_concert(session: AsyncSession, concert_id: int) -> Concert | None:
	result = await session.execute(
		text(
			"SELECT e.id, e.title, e.artist_name, e.starts_at AS date, "
			"e.place_name AS venue, "
			"(SELECT g.telegram_chat_id FROM groups g "
			"WHERE g.event_id = e.id AND g.telegram_chat_id IS NOT NULL "
			"ORDER BY g.id DESC LIMIT 1) AS group_chat_id "
			"FROM events e WHERE e.id = :concert_id"
		),
		{"concert_id": concert_id},
	)
	row = result.mappings().one_or_none()
	return Concert(**row) if row else None


async def save_group_chat_id(
	session: AsyncSession,
	concert_id: int,
	group_chat_id: int,
	invite_url: str,
) -> None:
	await session.execute(
		text(
			"INSERT INTO groups (event_id, telegram_chat_id, telegram_invite_url, "
			"shared_accommodation, current_people_count) "
			"VALUES (:concert_id, :group_chat_id, :invite_url, FALSE, 0)"
		),
		{
			"concert_id": concert_id,
			"group_chat_id": group_chat_id,
			"invite_url": invite_url,
		},
	)
	await session.commit()
