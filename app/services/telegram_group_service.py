import asyncio

from telethon import TelegramClient, functions

from app.config import (
    BOT_USERNAME,
    TELEGRAM_API_HASH,
    TELEGRAM_API_ID,
    TELEGRAM_USER_SESSION,
)
from app.services.concert_service import Concert


_group_creation_lock = asyncio.Lock()


async def create_concert_group(concert: Concert) -> tuple[int, str]:
    async with _group_creation_lock:
        client = TelegramClient(
            TELEGRAM_USER_SESSION,
            int(TELEGRAM_API_ID),
            TELEGRAM_API_HASH,
        )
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

            return chat.id, invite_error or ""
        finally:
            await client.disconnect()