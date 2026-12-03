from sqlalchemy import text

from app.database.database import SessionLocal


async def get_owned_group(chat_id: int, user_id: int) -> dict | None:
	async with SessionLocal() as session:
		result = await session.execute(
			text(
				"""
				SELECT id, event_id, departure_city, shared_accommodation,
					average_age, max_people_count, current_people_count
				FROM groups
				WHERE telegram_chat_id = :chat_id
				  AND telegram_admin_claimed_by = :user_id
				ORDER BY id DESC
				LIMIT 1
				"""
			),
			{"chat_id": chat_id, "user_id": user_id},
		)
		group = result.mappings().one_or_none()
		return dict(group) if group is not None else None


async def update_owned_group(
	chat_id: int,
	user_id: int,
	changes: dict[str, object],
) -> bool:
	columns = {
		"departure_city",
		"shared_accommodation",
		"average_age",
		"max_people_count",
	}
	if not changes or not changes.keys() <= columns:
		return False

	assignments = ", ".join(f"{column} = :{column}" for column in changes)
	params = {
		**changes,
		"chat_id": chat_id,
		"user_id": user_id,
	}
	async with SessionLocal() as session:
		result = await session.execute(
			text(
				f"""
				WITH target_group AS (
					SELECT id
					FROM groups
					WHERE telegram_chat_id = :chat_id
					  AND telegram_admin_claimed_by = :user_id
					ORDER BY id DESC
					LIMIT 1
				)
				UPDATE groups AS group_record
				SET {assignments}
				FROM target_group
				WHERE group_record.id = target_group.id
				RETURNING group_record.id
				"""
			),
			params,
		)
		updated = result.scalar_one_or_none() is not None
		await session.commit()
		return updated


async def clear_unreachable_group(chat_id: int) -> list[int]:
	async with SessionLocal() as session:
		result = await session.execute(
			text(
				"""
				UPDATE groups
				SET telegram_chat_id = NULL,
					telegram_invite_url = NULL,
					telegram_admin_claimed_by = NULL
				WHERE telegram_chat_id = :chat_id
				RETURNING id
				"""
			),
			{"chat_id": chat_id},
		)
		group_ids = list(result.scalars().all())
		await session.commit()
		return group_ids


async def claim_first_group_admin(chat_id: int, user_id: int) -> int | None:
	async with SessionLocal() as session:
		result = await session.execute(
			text(
				"""
				WITH target_group AS (
					SELECT id
					FROM groups
					WHERE telegram_chat_id = :chat_id
					  AND telegram_admin_claimed_by IS NULL
					ORDER BY id DESC
					LIMIT 1
					FOR UPDATE
				)
				UPDATE groups AS group_record
				SET telegram_admin_claimed_by = :user_id
				FROM target_group
				WHERE group_record.id = target_group.id
				RETURNING group_record.id
				"""
			),
			{"chat_id": chat_id, "user_id": user_id},
		)
		group_id = result.scalar_one_or_none()
		await session.commit()
		return group_id


async def release_first_group_admin_claim(group_id: int, user_id: int) -> None:
	async with SessionLocal() as session:
		await session.execute(
			text(
				"""
				UPDATE groups
				SET telegram_admin_claimed_by = NULL
				WHERE id = :group_id AND telegram_admin_claimed_by = :user_id
				"""
			),
			{"group_id": group_id, "user_id": user_id},
		)
		await session.commit()
