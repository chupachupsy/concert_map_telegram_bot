import asyncio

from aiogram import Bot, Dispatcher

from app.config import BOT_TOKEN
from app.bot.handlers.start import router as start_router


async def main():
    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher()

    dp.include_router(start_router)

    print("Bot started!")

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())