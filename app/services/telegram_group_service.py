import asyncio

from telethon import functions

from app.config import BOT_USERNAME
from app.services.concert_service import Concert
from app.services.telegram_client_service import create_telegram_client, telegram_session_lock


_group_creation_lock = asyncio.Lock()


def _bot_api_chat_id(chat_id: int) -> int:
    return -abs(chat_id)


async def create_concert_group(concert: Concert) -> tuple[int, str]:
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
                    functions.messages.CreateChatRequest(
                        users=[],
                        title=concert.group_title,
                    )
                )
                chats = getattr(result, "chats", None)
                if chats is None:
                    chats = getattr(result.updates, "chats", None)
                if not chats:
                    raise RuntimeError("Telegram не вернул созданную группу")
                chat = chats[0]
                invite_error = None
                try:
                    await client(
                        functions.messages.AddChatUserRequest(
                            chat_id=chat.id,
                            user_id=BOT_USERNAME,
                            fwd_limit=0,
                        )
                    )
                except Exception as error:
                    invite_error = str(error)

                return _bot_api_chat_id(chat.id), invite_error or ""
            finally:
                await client.disconnect()