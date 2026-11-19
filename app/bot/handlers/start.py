import logging

from aiogram import Router
from aiogram.filters import Command, CommandStart
from aiogram import F
from aiogram.enums import ChatMemberStatus
from aiogram.exceptions import TelegramAPIError
from aiogram.types import (
    CallbackQuery,
    ChatMemberUpdated,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from app.config import TELEGRAM_ADMIN_IDS
from app.database.database import SessionLocal
from app.services.concert_service import get_concert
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
    leave_concert_group_as_creator,
)
from app.services.telegram_moderation_service import (
    list_pending_submissions,
    review_submission,
)

router = Router()
logger = logging.getLogger(__name__)


def _submission_keyboard(submission_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Добавить",
                    callback_data=f"event_submission:approve:{submission_id}",
                ),
                InlineKeyboardButton(
                    text="Отклонить",
                    callback_data=f"event_submission:reject:{submission_id}",
                ),
            ]
        ]
    )


def _format_submission(submission: dict) -> str:
    fields = (
        f"Заявка #{submission['id']}: {submission['title']}",
        f"Дата: {submission.get('starts_at') or 'не указана'}",
        f"Место: {submission.get('venue_name') or 'не указано'}",
        f"Город: {submission.get('city') or 'не указан'}",
        f"Исполнитель: {submission.get('artist_name') or 'не указан'}",
        f"Автор: {submission.get('user_name') or 'не указан'}",
    )
    website_url = submission.get("website_url")
    if website_url:
        fields += (f"Ссылка: {website_url}",)
    return "\n".join(fields)


@router.message(Command("pending_events"))
async def pending_events_handler(message: Message):
    if not message.from_user or message.from_user.id not in TELEGRAM_ADMIN_IDS:
        await message.answer("Команда доступна только администраторам.")
        return

    try:
        submissions = await list_pending_submissions(message.from_user.id)
    except Exception:
        logger.exception(
            "Failed loading pending event submissions for Telegram admin %s",
            message.from_user.id,
        )
        await message.answer("Не удалось загрузить заявки. Проверьте связь с backend.")
        return

    if not submissions:
        await message.answer("Новых заявок на события нет.")
        return

    for submission in submissions:
        await message.answer(
            _format_submission(submission),
            reply_markup=_submission_keyboard(submission["id"]),
        )


@router.callback_query(F.data.startswith("event_submission:"))
async def review_submission_callback(callback: CallbackQuery):
    if callback.from_user.id not in TELEGRAM_ADMIN_IDS:
        await callback.answer("Действие доступно только администраторам.", show_alert=True)
        return

    parts = (callback.data or "").split(":")
    if len(parts) != 3 or parts[1] not in {"approve", "reject"} or not parts[2].isdigit():
        await callback.answer("Некорректная команда.", show_alert=True)
        return

    action = parts[1]
    submission_id = int(parts[2])
    try:
        await review_submission(callback.from_user.id, submission_id, action)
    except Exception:
        logger.exception(
            "Failed reviewing event submission %s by Telegram admin %s",
            submission_id,
            callback.from_user.id,
        )
        await callback.answer(
            "Не удалось обработать заявку. Возможно, она уже рассмотрена.",
            show_alert=True,
        )
        return

    await callback.answer(
        "Событие добавлено." if action == "approve" else "Заявка отклонена."
    )
    if callback.message is not None:
        try:
            await callback.message.edit_reply_markup(reply_markup=None)
        except TelegramAPIError:
            logger.exception(
                "Failed removing reviewed event submission buttons: submission_id=%s",
                submission_id,
            )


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
    await message.answer(
        "Группу для концерта можно создать на сайте: выберите мероприятие "
        "и задайте параметры группы."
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