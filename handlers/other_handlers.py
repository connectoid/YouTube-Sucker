import logging

from aiogram import Router
from aiogram.types import Message

logger = logging.getLogger(__name__)
router: Router = Router()

FALLBACK_TEXT = (
    'Не понимаю это сообщение. Отправьте ссылку на видео в формате '
    'https://youtube.com/.. или https://youtu.be/.., либо выполните команду /start.'
)


@router.message()
async def process_unhandled_message(message: Message):
    """Ловит всё, что не подошло ни одному хендлеру user_handlers (например, стикеры, фото и т.п.),
    чтобы пользователь не оставался без ответа."""
    await message.answer(text=FALLBACK_TEXT)
