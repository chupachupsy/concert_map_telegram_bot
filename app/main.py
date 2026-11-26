import asyncio

from aiohttp import web
from aiogram import Bot, Dispatcher
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.exceptions import TelegramNetworkError

from app.config import (
    BOT_TOKEN,
    SOCIAL_CHECK_INTERVAL_SECONDS,
    TELEGRAM_GROUP_SERVICE_HOST,
    TELEGRAM_GROUP_SERVICE_PORT,
    TELEGRAM_GROUP_SERVICE_TOKEN,
    TELEGRAM_PROXY,
)
from app.bot.handlers.start import router as start_router
from app.database.database import engine
from app.database.social_schema import ensure_social_schema
from app.services.group_http_service import create_group_http_app
from app.services.social_discovery_service import (
    sync_backend_artist_socials_on_startup,
)
from app.services.social_monitor_service import social_monitor_loop


async def main():
    session = AiohttpSession(proxy=TELEGRAM_PROXY)
    bot = Bot(token=BOT_TOKEN, session=session)
    dp = Dispatcher()

    dp.include_router(start_router)
    await ensure_social_schema(engine)
    await sync_backend_artist_socials_on_startup()
    monitor_task = asyncio.create_task(
        social_monitor_loop(bot, SOCIAL_CHECK_INTERVAL_SECONDS)
    )
    group_service_runner = None
    try:
        if TELEGRAM_GROUP_SERVICE_TOKEN:
            group_service_runner = web.AppRunner(create_group_http_app(bot))
            await group_service_runner.setup()
            group_service_site = web.TCPSite(
                group_service_runner,
                TELEGRAM_GROUP_SERVICE_HOST,
                TELEGRAM_GROUP_SERVICE_PORT,
            )
            await group_service_site.start()

        print("Bot started!")
        while True:
            try:
                await dp.start_polling(bot)
                break
            except TelegramNetworkError as error:
                print(f"Telegram недоступен, повтор через 10 секунд: {error}")
                await asyncio.sleep(10)
    finally:
        monitor_task.cancel()
        if group_service_runner is not None:
            await group_service_runner.cleanup()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())