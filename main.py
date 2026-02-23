import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties

from app.config import cfg
from app.db import db_init
from app.handlers import get_root_router
from app.openrouter import openrouter_init, openrouter_close

logging.basicConfig(level=logging.INFO)


async def main() -> None:
    await db_init(cfg.DB_PATH)
    await openrouter_init()

    bot = Bot(
        token=cfg.TELEGRAM_BOT_TOKEN,
        default=DefaultBotProperties(parse_mode="Markdown"),
    )
    dp = Dispatcher()
    dp.include_router(get_root_router())

    try:
        await dp.start_polling(bot)
    finally:
        await openrouter_close()


if __name__ == "__main__":
    asyncio.run(main())