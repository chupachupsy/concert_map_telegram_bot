from sqlalchemy import text

from app.database.database import SessionLocal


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
