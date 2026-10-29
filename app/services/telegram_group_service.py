import asyncio

from telethon import functions, types, utils

from app.config import BOT_USERNAME
from app.services.concert_service import Concert
from app.services.telegram_client_service import create_telegram_client, telegram_session_lock


_group_creation_lock = asyncio.Lock()


def _bot_api_chat_id(chat_id: int) -> int:
    return utils.get_peer_id(types.PeerChannel(chat_id))


async def create_concert_group(
    concert: Concert,
    enable_creator_admin: bool = False,
) -> tuple[int, str, str]:
    async with _group_creation_lock:
        async with telegram_session_lock:
            client = create_telegram_client()
            await client.connect()
            try:
                if not await client.is_user_authorized():
                    raise RuntimeError(
                        "Пользовательский Telegram-аккаунт не авторизован. "
                        "Сначала запустите авторизацию Telethon."
                    )

                result = await client(
                    functions.channels.CreateChannelRequest(
                        title=concert.group_title,
                        about="",
                        megagroup=True,
                        broadcast=False,
                        forum=True,
                    )
                )
                chats = getattr(result, "chats", None)
                if chats is None:
                    chats = getattr(result.updates, "chats", None)
                if not chats:
                    raise RuntimeError("Telegram не вернул созданную группу")
                chat = chats[0]
                create_forum_topic = getattr(
                    functions.channels,
                    "CreateForumTopicRequest",
                    None,
                )
                if create_forum_topic is not None:
                    topic_request = create_forum_topic(
                        channel=chat,
                        title="#general",
                    )
                else:
                    topic_request = functions.messages.CreateForumTopicRequest(
                        peer=chat,
                        title="#general",
                    )
                await client(topic_request)
                username = f"concertmap_event_{concert.id}"
                await client(
                    functions.channels.UpdateUsernameRequest(
                        channel=chat,
                        username=username,
                    )
                )
                invite_error = None
                try:
                    await client(
                        functions.channels.InviteToChannelRequest(
                            channel=chat,
                            users=[BOT_USERNAME],
                        )
                    )
                except Exception as error:
                    invite_error = f"Не удалось добавить бота в группу: {error}"

                if enable_creator_admin and invite_error is None:
                    try:
                        await client(
                            functions.channels.EditAdminRequest(
                                channel=chat,
                                user_id=BOT_USERNAME,
                                admin_rights=types.ChatAdminRights(
                                    change_info=True,
                                    delete_messages=True,
                                    ban_users=True,
                                    invite_users=True,
                                    pin_messages=True,
                                    add_admins=True,
                                    manage_call=True,
                                    other=True,
                                ),
                                rank="Admin",
                            )
                        )
                    except Exception as error:
                        invite_error = (
                            "Не удалось подготовить бота для выдачи прав "
                            f"администратора: {error}"
                        )

                invite_url = f"https://t.me/{username}"

                return _bot_api_chat_id(chat.id), invite_url, invite_error or ""
            finally:
                await client.disconnect()


async def leave_concert_group_as_creator(username: str) -> None:
    async with telegram_session_lock:
        client = create_telegram_client()
        await client.connect()
        try:
            if not await client.is_user_authorized():
                raise RuntimeError(
                    "Пользовательский Telegram-аккаунт не авторизован."
                )
            channel = await client.get_input_entity(username)
            await client(functions.channels.LeaveChannelRequest(channel=channel))
        finally:
            await client.disconnect()