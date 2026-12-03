import logging
import shlex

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
    clear_unreachable_group,
    get_owned_group,
    release_first_group_admin_claim,
    update_owned_group,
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

def _is_group_chat(message: Message) -> bool:
    return message.chat.type in {"group", "supergroup"}


async def _owned_group_for_message(message: Message) -> dict | None:
    if not _is_group_chat(message) or message.from_user is None:
        await message.answer("Команда доступна владельцу только внутри его группы.")
        return None

    group = await get_owned_group(message.chat.id, message.from_user.id)
    if group is None:
        await message.answer(
            "Управлять настройками может только участник, которого бот назначил "
            "владельцем этой группы."
        )
        return None

    try:
        member = await message.bot.get_chat_member(
            chat_id=message.chat.id,
            user_id=message.from_user.id,
        )
    except TelegramAPIError:
        logger.exception(
            "Failed checking group owner status: chat_id=%s user_id=%s",
            message.chat.id,
            message.from_user.id,
        )
        await message.answer("Не удалось проверить права в Telegram-группе.")
        return None

    if member.status not in {
        ChatMemberStatus.ADMINISTRATOR,
        ChatMemberStatus.CREATOR,
    }:
        await message.answer("Для этой команды нужны права владельца группы.")
        return None
    return group


async def _source_command_context(
	message: Message,
	parts: list[str],
	*,
	private_parts: int,
	group_parts: int,
	usage: str,
) -> tuple[int, list[str]] | None:
    if message.chat.type == "private":
        if message.from_user is None or message.from_user.id not in TELEGRAM_ADMIN_IDS:
            await message.answer("Команда доступна администраторам или владельцу группы.")
            return None
        if len(parts) != private_parts or not parts[1].isdigit():
            await message.answer(usage)
            return None
        return int(parts[1]), parts[2:]

    group = await _owned_group_for_message(message)
    if group is None:
        return None
    if len(parts) != group_parts:
        await message.answer(usage)
        return None
    return group["event_id"], parts[1:]


def _parse_group_settings(parts: list[str]) -> tuple[dict[str, object], str | None]:
    changes: dict[str, object] = {}
    title = None
    for part in parts:
        key, separator, value = part.partition("=")
        if not separator or not value:
            raise ValueError("Каждый параметр должен быть задан в формате имя=значение.")
        if key in changes or key == "title" and title is not None:
            raise ValueError(f"Параметр {key} указан больше одного раза.")
        if key == "title":
            if len(value) > 128:
                raise ValueError("Название Telegram-группы должно быть не длиннее 128 символов.")
            title = value
        elif key == "departure_city":
            changes[key] = None if value.lower() in {"none", "null"} else value
        elif key == "average_age":
            changes[key] = None if value.lower() in {"none", "null"} else value
        elif key == "shared_accommodation":
            boolean_values = {
                "true": True,
                "yes": True,
                "1": True,
                "on": True,
                "false": False,
                "no": False,
                "0": False,
                "off": False,
            }
            parsed = boolean_values.get(value.lower())
            if parsed is None:
                raise ValueError("shared_accommodation должен быть true или false.")
            changes[key] = parsed
        elif key == "max_people_count":
            if value.lower() in {"none", "null"}:
                changes[key] = None
            else:
                try:
                    max_people_count = int(value)
                except ValueError as error:
                    raise ValueError(
                        "max_people_count должен быть положительным числом или none."
                    ) from error
                if max_people_count < 1 or max_people_count > 2147483647:
                    raise ValueError("max_people_count должен быть в диапазоне от 1 до 2147483647.")
                changes[key] = max_people_count
        else:
            raise ValueError(f"Неизвестный параметр: {key}.")
    return changes, title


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
    context = await _source_command_context(
        message,
        parts,
        private_parts=2,
        group_parts=1,
        usage=(
            "Использование в личном чате: /find_socials ID_КОНЦЕРТА; "
            "в группе: /find_socials"
        ),
    )
    if context is None:
        return

    concert_id, _ = context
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
	if message.chat.type == "private":
		if message.from_user is None or message.from_user.id not in TELEGRAM_ADMIN_IDS:
			await message.answer("Команда доступна администраторам или владельцу группы.")
			return
		if len(parts) not in {4, 5} or not parts[1].isdigit():
			await message.answer(
				"Использование в личном чате: /add_social ID платформа ссылка_на_профиль [ссылка_на_RSS]\n"
				"В группе: /add_social платформа ссылка_на_профиль [ссылка_на_RSS]"
			)
			return
		concert_id = int(parts[1])
		source_parts = parts[2:]
	else:
		group = await _owned_group_for_message(message)
		if group is None:
			return
		if len(parts) not in {3, 4}:
			await message.answer(
				"Использование: /add_social платформа ссылка_на_профиль [ссылка_на_RSS]"
			)
			return
		concert_id = group["event_id"]
		source_parts = parts[1:]

	async with SessionLocal() as session:
		concert = await get_concert(session, concert_id)
	if concert is None:
		await message.answer("Событие не найдено.")
		return

	saved = await add_social_source(
		concert_id,
		source_parts[0].lower(),
		source_parts[1],
		source_parts[2] if len(source_parts) == 3 else None,
	)
	if not saved:
		await message.answer(
			"Не удалось сохранить соцсеть: проверьте платформу и ссылку на профиль."
		)
		return
	await message.answer("Соцсеть сохранена. Если указан RSS, бот начнёт мониторинг.")


@router.message(Command("delete_social"))
async def delete_social_handler(message: Message):
	if not message.text:
		return
	context = await _source_command_context(
		message,
		message.text.split(),
		private_parts=4,
		group_parts=3,
		usage=(
			"Использование в личном чате: /delete_social ID_КОНЦЕРТА платформа ссылка_на_профиль\n"
			"В группе: /delete_social платформа ссылка_на_профиль"
		),
	)
	if context is None:
		return
	event_id, source_parts = context

	deleted = await delete_social_source(
		event_id,
		source_parts[0].lower(),
		source_parts[1],
	)
	if not deleted:
		await message.answer("Такой источник не найден или URL не соответствует платформе.")
		return

	await message.answer("Источник удалён из списка соцсетей события.")


@router.message(Command("list_socials"))
async def list_socials_handler(message: Message):
	if not message.text:
		return
	context = await _source_command_context(
		message,
		message.text.split(),
		private_parts=2,
		group_parts=1,
		usage=(
			"Использование в личном чате: /list_socials ID_КОНЦЕРТА; "
			"в группе: /list_socials"
		),
	)
	if context is None:
		return
	event_id, _ = context

	sources = await list_social_sources(event_id)
	if not sources:
		await message.answer("Для этого события соцсети не добавлены.")
		return
	lines = [
		f"{source['platform']} ({source['status']}): {source['profile_url']}\n"
		f"RSS: {source['feed_url'] or 'не указан'}\n"
		f"Последняя проверка: {source['last_checked_at'] or 'ещё не выполнялась'}"
		for source in sources
	]
	await message.answer("\n\n".join(lines))


@router.message(Command("group_settings"))
async def group_settings_handler(message: Message):
    group = await _owned_group_for_message(message)
    if group is None:
        return
    try:
        chat = await message.bot.get_chat(message.chat.id)
    except TelegramAPIError:
        logger.exception("Failed loading Telegram group title: chat_id=%s", message.chat.id)
        await message.answer("Не удалось загрузить параметры группы.")
        return

    await message.answer(
        "Параметры группы:\n"
        f"Название: {chat.title or 'не задано'}\n"
        f"Город отправления: {group['departure_city'] or 'не задан'}\n"
        f"Совместное проживание: {'да' if group['shared_accommodation'] else 'нет'}\n"
        f"Возраст: {group['average_age'] or 'не задан'}\n"
        f"Лимит участников: {group['max_people_count'] or 'без лимита'}\n\n"
        "Изменить: /set_group departure_city=\"Минск\" "
        "shared_accommodation=true average_age=\"20-30\" "
        "max_people_count=12 title=\"Название группы\".\n"
        "Для очистки текстового параметра или лимита используйте none."
    )


@router.message(Command("set_group"))
async def set_group_handler(message: Message):
    if not message.text:
        return
    group = await _owned_group_for_message(message)
    if group is None:
        return

    try:
        parts = shlex.split(message.text.partition(" ")[2])
        changes, title = _parse_group_settings(parts)
    except ValueError as error:
        await message.answer(
            f"{error}\nПример: /set_group departure_city=\"Минск\" "
            "shared_accommodation=false average_age=none "
            "max_people_count=12 title=\"Название группы\""
        )
        return
    if not changes and title is None:
        await message.answer("Укажите хотя бы один параметр для изменения.")
        return
    max_people_count = changes.get("max_people_count")
    if (
        isinstance(max_people_count, int)
        and max_people_count < group["current_people_count"]
    ):
        await message.answer(
            "Лимит участников не может быть меньше текущего числа участников "
            f"({group['current_people_count']})."
        )
        return
    if message.from_user is None:
        return

    updated = await update_owned_group(
        message.chat.id,
        message.from_user.id,
        changes,
    ) if changes else True
    if not updated:
        await message.answer("Группа больше не привязана к этому Telegram-чату.")
        return

    if title is not None:
        try:
            await message.bot.set_chat_title(chat_id=message.chat.id, title=title)
        except TelegramAPIError:
            logger.exception(
                "Updated ConcertMap group settings but Telegram title change failed: "
                "chat_id=%s user_id=%s",
                message.chat.id,
                message.from_user.id,
            )
            await message.answer(
                "Параметры группы сохранены, но не удалось изменить название "
                "Telegram-группы. Проверьте права бота."
            )
            return

    await message.answer("Параметры группы обновлены.")


@router.message(CommandStart())
async def start_handler(message: Message):
    await message.answer(
        "Группу для концерта можно создать на сайте: выберите мероприятие "
        "и задайте параметры группы. После создания владелец может изменить их "
        "командой /set_group."
    )


@router.my_chat_member()
async def bot_group_membership_changed_handler(event: ChatMemberUpdated):
    if event.chat.type != "supergroup":
        return
    member = event.new_chat_member
    if not member.user.is_bot:
        return
    if member.status not in {ChatMemberStatus.LEFT, ChatMemberStatus.KICKED} and not (
        member.status == ChatMemberStatus.RESTRICTED and not member.is_member
    ):
        return

    group_ids = await clear_unreachable_group(event.chat.id)
    if group_ids:
        logger.info(
            "Cleared unreachable Telegram group metadata after bot removal: "
            "chat_id=%s group_ids=%s",
            event.chat.id,
            group_ids,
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