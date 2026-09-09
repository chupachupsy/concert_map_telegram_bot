from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True)
class Concert:
	id: int
	title: str
	date: date | datetime | None
	venue: str | None

	@property
	def group_title(self) -> str:
		return f"{self.title} - {self.date:%d.%m.%Y}" if self.date else self.title


async def list_concerts(session: AsyncSession) -> list[Concert]:
	result = await session.execute(
		text(
			"SELECT id, title, date, venue "
			"FROM concerts ORDER BY date NULLS LAST, id"
		)
	)
	return [Concert(**row) for row in result.mappings().all()]


async def get_concert(session: AsyncSession, concert_id: int) -> Concert | None:
	result = await session.execute(
		text(
			"SELECT id, title, date, venue "
			"FROM concerts WHERE id = :concert_id"
		),
		{"concert_id": concert_id},
	)
	row = result.mappings().one_or_none()
	return Concert(**row) if row else None
