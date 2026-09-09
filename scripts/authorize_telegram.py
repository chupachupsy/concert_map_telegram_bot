import asyncio
import os

from dotenv import load_dotenv
from telethon import TelegramClient


async def main() -> None:
    load_dotenv()
    client = TelegramClient(
        os.environ["TELEGRAM_USER_SESSION"],
        int(os.environ["TELEGRAM_API_ID"]),
        os.environ["TELEGRAM_API_HASH"],
    )
    await client.start()
    print("Telegram user session authorized")
    await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())