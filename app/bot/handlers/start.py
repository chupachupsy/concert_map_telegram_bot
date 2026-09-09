from aiogram import F, Router
from aiogram.filters import CommandStart
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.database.database import SessionLocal
from app.services.concert_service import get_concert, list_concerts
from app.services.telegram_group_service import create_concert_group

router = Router()


@router.message(CommandStart())
async def start_handler(message: Message):
    async with SessionLocal() as session:
        concerts = await list_concerts(session)

    if not concerts:
        await message.answer("В базе пока нет концертов.")
        return

    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=concert.group_title,
                    callback_data=f"create_group:{concert.id}",
                )
            ]
            for concert in concerts
        ]
    )
    await message.answer(
        "Привет!\n"
        "Выберите концерт, для которого создать группу:",
        reply_markup=keyboard,
    )


@router.callback_query(F.data.startswith("create_group:"))
async def create_group_handler(callback: CallbackQuery):
    await callback.answer()
    concert_id = int(callback.data.split(":", maxsplit=1)[1])

    try:
        async with SessionLocal() as session:
            concert = await get_concert(session, concert_id)
        if concert is None:
            await callback.message.answer("Концерт не найден в базе данных.")
            return

        chat_id, invite_error = await create_concert_group(concert)
    except Exception as error:
        await callback.message.answer(f"Не удалось создать группу: {error}")
        return

    if invite_error:
        await callback.message.answer(
            f"Группа создана (ID: {chat_id}), но добавить бота не удалось:\n{invite_error}"
        )
        return

    await callback.message.answer(
        f"Группа «{concert.group_title}» создана, бот добавлен.\nID: {chat_id}"
    )