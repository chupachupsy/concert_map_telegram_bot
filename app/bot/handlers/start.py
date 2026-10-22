import logging

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.enums import ChatMemberStatus
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from app.database.database import SessionLocal
from app.services.concert_service import get_concert, list_concerts, save_group_chat_id
from app.services.social_discovery_service import discover_artist_socials
from app.services.social_source_service import (
    add_social_source,
    delete_social_source,
    list_social_sources,
)
from app.services.telegram_group_service import create_concert_group

router = Router()
logger = logging.getLogger(__name__)


@router.message(Command("find_socials"))
async def find_socials_handler(message: Message):
    if not message.text:
        return
    parts = message.text.split()
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("Использование: /find_socials ID_КОНЦЕРТА")
        return

    concert_id = int(parts[1])
    async with SessionLocal() as session:
        concert = await get_concert(session, concert_id)
    if concert is None:
        await message.answer("Концерт не найден.")
        return

    try:
        found = await discover_artist_socials(concert_id, concert.artist_name)
    except Exception:
        logger.exception(
            "MusicBrainz social discovery failed for concert_id=%s",
            concert_id,
        )
        await message.answer("Не удалось выполнить поиск в MusicBrainz. Попробуйте позже.")
        return

    if found:
        await message.answer(
            f"MusicBrainz: найдено ссылок на соцсети: {found}. "
            "Проверьте их командой /list_socials."
        )
    else:
        await message.answer(
            "В MusicBrainz не нашлось ссылок для точного совпадения артиста. "
            "Проверьте имя артиста или добавьте ссылку вручную командой /add_social."
        )


@router.message(Command("add_social"))
async def add_social_handler(message: Message):
    if not message.text:
        return
    parts = message.text.split()
    if len(parts) < 4 or len(parts) > 5:
        await message.answer(
            "Использование:\n"
            "/add_social ID платформа ссылка_на_профиль [ссылка_на_RSS]"
        )
        return

    if not parts[1].isdigit():
        await message.answer("ID концерта должен быть числом.")
        return
    concert_id = int(parts[1])
    async with SessionLocal() as session:
        concert = await get_concert(session, concert_id)
    if concert is None:
        await message.answer("Концерт не найден.")
        return

    saved = await add_social_source(
        concert_id,
        parts[2].lower(),
        parts[3],
        parts[4] if len(parts) == 5 else None,
    )
    if not saved:
        await message.answer(
            "Не удалось сохранить соцсеть: проверьте платформу и ссылку на профиль. "
            "Пример: /add_social 1 youtube https://www.youtube.com/@artist"
        )
        return
    await message.answer("Соцсеть сохранена. Если указан RSS, бот начнёт мониторинг.")


@router.message(Command("delete_social"))
async def delete_social_handler(message: Message):
    if not message.text:
        return
    parts = message.text.split()
    if len(parts) != 4:
        await message.answer(
            "Использование:\n"
            "/delete_social ID_КОНЦЕРТА платформа ссылка_на_профиль"
        )
        return

    if not parts[1].isdigit():
        await message.answer("ID концерта должен быть числом.")
        return

    deleted = await delete_social_source(
        int(parts[1]),
        parts[2].lower(),
        parts[3],
    )
    if not deleted:
        await message.answer("Такой источник не найден или URL не соответствует платформе.")
        return

    await message.answer("Источник удалён из списка соцсетей концерта.")


@router.message(Command("list_socials"))
async def list_socials_handler(message: Message):
    if not message.text:
        return
    parts = message.text.split()
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("Использование: /list_socials ID_КОНЦЕРТА")
        return

    sources = await list_social_sources(int(parts[1]))
    if not sources:
        await message.answer("Для этого концерта соцсети не добавлены.")
        return
    lines = [
        f"{source['platform']} ({source['status']}): {source['profile_url']}\n"
        f"RSS: {source['feed_url'] or 'не указан'}\n"
        f"Последняя проверка: {source['last_checked_at'] or 'ещё не выполнялась'}"
        for source in sources
    ]
    await message.answer("\n\n".join(lines))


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

        chat_id, invite_url, invite_error = await create_concert_group(
            concert,
            enable_creator_admin=True,
        )
        async with SessionLocal() as session:
            await save_group_chat_id(session, concert_id, chat_id, invite_url)
    except Exception as error:
        await callback.message.answer(f"Не удалось создать группу: {error}")
        return

    if invite_error:
        await callback.message.answer(
            f"Группа создана: {invite_url}\n"
            f"ID: {chat_id}.\n{invite_error}"
        )
        return

    await callback.message.answer(
        f"Группа «{concert.group_title}» создана, бот добавлен.\n"
        "Чтобы получить права администратора, вступите в группу и нажмите кнопку ниже.\n"
        f"Ссылка: {invite_url}\nID: {chat_id}",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="Открыть группу", url=invite_url)],
                [
                    InlineKeyboardButton(
                        text="Я вступил — выдать права администратора",
                        callback_data=(
                            f"promote_creator:{chat_id}:{callback.from_user.id}"
                        ),
                    )
                ],
            ]
        ),
    )


@router.callback_query(F.data.startswith("promote_creator:"))
async def promote_creator_handler(callback: CallbackQuery):
    _, group_chat_id_text, creator_id_text = callback.data.split(":", maxsplit=2)
    group_chat_id = int(group_chat_id_text)
    creator_id = int(creator_id_text)
    if callback.from_user.id != creator_id:
        await callback.answer(
            "Эта кнопка доступна только пользователю, создавшему группу.",
            show_alert=True,
        )
        return
    await callback.answer()

    try:
        group = await callback.bot.get_chat(chat_id=group_chat_id)
        member = await callback.bot.get_chat_member(
            chat_id=group_chat_id,
            user_id=creator_id,
        )
        if member.status in {ChatMemberStatus.LEFT, ChatMemberStatus.KICKED} or (
            member.status == ChatMemberStatus.RESTRICTED
            and not member.is_member
        ):
            await callback.message.answer(
                "Сначала вступите в группу, затем нажмите кнопку ещё раз.",
                reply_markup=(
                    InlineKeyboardMarkup(
                        inline_keyboard=[
                            [
                                InlineKeyboardButton(
                                    text="Открыть группу",
                                    url=f"https://t.me/{group.username}",
                                )
                            ]
                        ]
                    )
                    if group.username
                    else None
                ),
            )
            return

        if member.status in {
            ChatMemberStatus.CREATOR,
            ChatMemberStatus.ADMINISTRATOR,
        }:
            await callback.message.answer("Вы уже администратор этой группы.")
            return

        promoted = await callback.bot.promote_chat_member(
            chat_id=group_chat_id,
            user_id=creator_id,
            can_manage_chat=True,
            can_change_info=True,
            can_delete_messages=True,
            can_invite_users=True,
            can_restrict_members=True,
            can_pin_messages=True,
            can_manage_video_chats=True,
            can_manage_topics=True,
        )
        if not promoted:
            raise RuntimeError("Telegram did not confirm the admin promotion")
    except (TelegramBadRequest, RuntimeError):
        logger.exception(
            "Failed promoting group creator: group_chat_id=%s user_id=%s",
            group_chat_id,
            creator_id,
        )
        await callback.message.answer(
            "Не удалось выдать права администратора. "
            "Убедитесь, что вы вступили в группу, и попробуйте ещё раз."
        )
        return

    await callback.message.answer(
        f"Вы назначены администратором группы «{group.title}»."
    )