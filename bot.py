import asyncio
import logging
from logging.handlers import RotatingFileHandler

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage

from config_data.config import load_config
from handlers import other_handlers, user_handlers
from keyboards.commands_menu import set_commands_menu

logger = logging.getLogger(__name__)


def setup_logging() -> None:
    formatter = logging.Formatter(
        "%(asctime)s - %(module)s - %(levelname)s - %(funcName)s:%(lineno)d - %(message)s",
        datefmt="%H:%M:%S",
    )

    # Ротация: не даём botlog.log расти бесконечно (5 МБ x 3 бэкапа).
    file_handler = RotatingFileHandler(
        "botlog.log", maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)

    # Дублируем в stdout — при запуске через systemd (yt_any_bot.service) это
    # видно через journalctl без необходимости лезть в файл руками.
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)

    logging.basicConfig(level=logging.INFO, handlers=[file_handler, console_handler])


async def main() -> None:
    setup_logging()
    logger.info("Starting bot")

    config = load_config()
    bot = Bot(token=config.tg_bot.token)
    dp = Dispatcher(storage=MemoryStorage())

    dp.include_router(user_handlers.router)
    dp.include_router(other_handlers.router)

    try:
        await bot.delete_webhook(drop_pending_updates=True)
        await set_commands_menu(bot)
        logger.info("Bot started")
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("Bot stopped")
