import asyncio

from aiogram import Bot, Dispatcher
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.exceptions import TelegramNetworkError

from app.config import BOT_TOKEN, SOCIAL_CHECK_INTERVAL_SECONDS, TELEGRAM_PROXY
from app.bot.handlers.start import router as start_router
from app.database.database import engine
from app.database.social_schema import ensure_social_schema
from app.services.social_discovery_service import sync_backend_artist_socials
from app.services.social_monitor_service import social_monitor_loop


async def main():
    session = AiohttpSession(proxy=TELEGRAM_PROXY)
    bot = Bot(token=BOT_TOKEN, session=session)
    dp = Dispatcher()

    dp.include_router(start_router)
    await ensure_social_schema(engine)
    await sync_backend_artist_socials()
    monitor_task = asyncio.create_task(
        social_monitor_loop(bot, SOCIAL_CHECK_INTERVAL_SECONDS)
    )

    print("Bot started!")

    try:
        while True:
            try:
                await dp.start_polling(bot)
                break
            except TelegramNetworkError as error:
                print(f"Telegram недоступен, повтор через 10 секунд: {error}")
                await asyncio.sleep(10)
    finally:
        monitor_task.cancel()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())