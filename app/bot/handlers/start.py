import logging

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.enums import ChatMemberStatus
from aiogram.exceptions import TelegramAPIError
from aiogram.types import (
    CallbackQuery,
    ChatMemberUpdated,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from app.database.database import SessionLocal
from app.services.concert_service import (
    Concert,
    get_concert,
    list_concerts,
    save_group_chat_id,
)
from app.services.social_discovery_service import discover_artist_socials
from app.services.social_source_service import (
    add_social_source,
    delete_social_source,
    list_social_sources,
)
from app.services.telegram_admin_service import (
    claim_first_group_admin,
    release_first_group_admin_claim,
)
from app.services.telegram_group_service import (
    create_concert_group,
    leave_concert_group_as_creator,
)

router = Router()
logger = logging.getLogger(__name__)
CONCERTS_PER_PAGE = 8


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

    await message.answer(
        _concert_page_text(0, len(concerts)),
        reply_markup=_concert_page_keyboard(concerts, 0),
    )


def _concert_page_text(page: int, concert_count: int) -> str:
    page_count = (concert_count + CONCERTS_PER_PAGE - 1) // CONCERTS_PER_PAGE
    return (
        "Привет!\n"
        "Выберите концерт, для которого создать группу:\n"
        f"Страница {page + 1} из {page_count}"
    )


def _concert_page_keyboard(
    concerts: list[Concert],
    page: int,
) -> InlineKeyboardMarkup:
    start = page * CONCERTS_PER_PAGE
    page_concerts = concerts[start : start + CONCERTS_PER_PAGE]
    rows = [
        [
            InlineKeyboardButton(
                text=concert.group_title,
                callback_data=f"create_group:{concert.id}",
            )
        ]
        for concert in page_concerts
    ]

    navigation = []
    if page > 0:
        navigation.append(
            InlineKeyboardButton(
                text="◀️ Назад",
                callback_data=f"concert_page:{page - 1}",
            )
        )
    if start + CONCERTS_PER_PAGE < len(concerts):
        navigation.append(
            InlineKeyboardButton(
                text="Дальше ▶️",
                callback_data=f"concert_page:{page + 1}",
            )
        )
    if navigation:
        rows.append(navigation)
    return InlineKeyboardMarkup(inline_keyboard=rows)


@router.callback_query(F.data.startswith("concert_page:"))
async def concert_page_handler(callback: CallbackQuery):
    page = int(callback.data.split(":", maxsplit=1)[1])
    async with SessionLocal() as session:
        concerts = await list_concerts(session)

    if not concerts:
        await callback.answer("Концертов больше нет.", show_alert=True)
        return
    last_page = (len(concerts) - 1) // CONCERTS_PER_PAGE
    page = min(max(page, 0), last_page)
    await callback.message.edit_text(
        _concert_page_text(page, len(concerts)),
        reply_markup=_concert_page_keyboard(concerts, page),
    )
    await callback.answer()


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
        "Первый участник, вступивший в группу, автоматически получит права администратора.\n"
        f"Ссылка: {invite_url}\nID: {chat_id}",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="Открыть группу", url=invite_url)],
            ]
        ),
    )


@router.chat_member()
async def first_group_member_handler(event: ChatMemberUpdated):
    if event.chat.type != "supergroup":
        return
    member = event.new_chat_member
    if member.user.is_bot or member.status != ChatMemberStatus.MEMBER:
        return

    previous = event.old_chat_member
    if previous.status in {
        ChatMemberStatus.MEMBER,
        ChatMemberStatus.ADMINISTRATOR,
        ChatMemberStatus.CREATOR,
    } or (
        previous.status == ChatMemberStatus.RESTRICTED and previous.is_member
    ):
        return

    group_id = await claim_first_group_admin(event.chat.id, member.user.id)
    if group_id is None:
        return

    try:
        promoted = await event.bot.promote_chat_member(
            chat_id=event.chat.id,
            user_id=member.user.id,
            can_manage_chat=True,
            can_change_info=True,
            can_delete_messages=True,
            can_invite_users=True,
            can_restrict_members=True,
            can_promote_members=False,
            can_pin_messages=True,
            can_manage_video_chats=True,
        )
        if not promoted:
            raise RuntimeError("Telegram did not confirm the admin promotion")
    except (TelegramAPIError, RuntimeError):
        await release_first_group_admin_claim(group_id, member.user.id)
        logger.exception(
            "Failed promoting first group member: group_chat_id=%s user_id=%s",
            event.chat.id,
            member.user.id,
        )
        try:
            await event.bot.send_message(
                chat_id=event.chat.id,
                text=(
                    "Не удалось автоматически назначить первого участника "
                    "администратором. Владелец группы должен выдать боту "
                    "права на управление чатом и добавление администраторов. "
                    "После этого выйдите из группы и вступите снова."
                ),
            )
        except TelegramAPIError:
            logger.exception(
                "Failed notifying group about admin promotion failure: "
                "group_chat_id=%s",
                event.chat.id,
            )
        return

    username = event.chat.username
    if not username:
        logger.error(
            "Cannot leave group as creator because it has no public username: "
            "group_chat_id=%s",
            event.chat.id,
        )
        await event.bot.send_message(
            chat_id=event.chat.id,
            text=(
                "Первый участник назначен администратором, но аккаунт-создатель "
                "не смог автоматически выйти: у группы не найден публичный username."
            ),
        )
        return

    try:
        await leave_concert_group_as_creator(username)
    except Exception:
        logger.exception(
            "Failed leaving group as creator after promoting first member: "
            "group_chat_id=%s user_id=%s",
            event.chat.id,
            member.user.id,
        )
        try:
            await event.bot.send_message(
                chat_id=event.chat.id,
                text=(
                    "Первый участник назначен администратором, но аккаунт-создатель "
                    "не смог автоматически выйти. Для передачи владельца выйдите "
                    "из группы вручную."
                ),
            )
        except TelegramAPIError:
            logger.exception(
                "Failed notifying group about creator leave failure: "
                "group_chat_id=%s",
                event.chat.id,
            )
        return

    logger.info(
        "Promoted first group member and left as creator: "
        "group_chat_id=%s user_id=%s",
        event.chat.id,
        member.user.id,
    )