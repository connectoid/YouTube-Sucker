import asyncio
import logging
import os

from aiogram import F, Router
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.filters.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import default_state
from aiogram.types import CallbackQuery, FSInputFile, Message, ReplyKeyboardRemove

from keyboards.resolutions_kb import create_resolutions_keyboard
from services.tools import (
    MAX_TELEGRAM_FILE_SIZE,
    NoMatchingFormatError,
    cleanup_download_artifacts,
    download_video,
    get_video_info,
    is_valid_youtube_url,
)

logger = logging.getLogger(__name__)
router = Router()

GREETING_TEXT = (
    'Это старая нестабильная версия бота, рекомендуем перейти на новую, стабильную, расширенную '
    'версию: https://t.me/tubedrop_bot\n'
    'This is an old, unstable version of the bot. We recommend switching to the new, stable, '
    'extended version: https://t.me/tubedrop_bot\n\n'
    'Отправьте ссылку на видео в формате https://youtube.com/.. или https://youtu.be/..'
)
INVALID_URL_TEXT = (
    'Неправильная ссылка, отправьте корректную ссылку на видео '
    'в формате https://youtube.com/.. или https://youtu.be/..'
)
NO_VIDEO_INFO_TEXT = (
    'Не удалось получить данные о видео, отправьте корректную ссылку '
    'на видео в формате https://youtube.com/.. или https://youtu.be/..'
)
NO_RESOLUTIONS_TEXT = 'Для этого видео не нашлось доступных для скачивания разрешений.'
DOWNLOAD_ERROR_TEXT = 'Произошла ошибка при загрузке или отправке видео. Попробуйте другое видео или разрешение.'
FILE_TOO_LARGE_TEXT = (
    'Файл получился больше 50 МБ — Telegram не позволяет ботам отправлять такие файлы. '
    'Попробуйте выбрать меньшее разрешение.'
)
NOTHING_TO_CANCEL_TEXT = 'Отменять нечего.\n'
CANCELLED_TEXT = 'Вы отменили загрузку видео\n\n'
CHOOSE_RESOLUTION_TEXT = (
    'Для загрузки видео выберите разрешение '
    '(или выполните команду /cancel для отмены загрузки видео):'
)


class FSMVideo(StatesGroup):
    download_video = State()


@router.message(CommandStart())
async def process_start_command(message: Message):
    await message.answer(text=GREETING_TEXT, reply_markup=ReplyKeyboardRemove())


@router.message(Command(commands='cancel'), StateFilter(default_state))
async def process_cancel_command(message: Message):
    await message.answer(text=NOTHING_TO_CANCEL_TEXT, reply_markup=ReplyKeyboardRemove())


@router.message(Command(commands='cancel'), StateFilter(FSMVideo.download_video))
async def process_cancel_command_state(message: Message, state: FSMContext):
    await message.answer(text=CANCELLED_TEXT, reply_markup=ReplyKeyboardRemove())
    await state.clear()


@router.message(F.text, StateFilter(default_state))
async def process_get_url_command(message: Message, state: FSMContext):
    url = message.text

    if not is_valid_youtube_url(url):
        await message.answer(text=INVALID_URL_TEXT, reply_markup=ReplyKeyboardRemove())
        return

    try:
        # yt-dlp синхронный и делает сетевые запросы — уводим его в отдельный
        # поток, чтобы не блокировать event loop и остальных пользователей бота.
        video_info = await asyncio.to_thread(get_video_info, url)
    except Exception:
        logger.exception('Необработанная ошибка при получении информации о видео: %s', url)
        video_info = None

    if not video_info:
        await message.answer(text=NO_VIDEO_INFO_TEXT, reply_markup=ReplyKeyboardRemove())
        return

    is_short = video_info['is_short']
    resolutions = video_info['uniq_v_resolutions'] if is_short else video_info['uniq_h_resolutions']
    if not resolutions:
        await message.answer(text=NO_RESOLUTIONS_TEXT, reply_markup=ReplyKeyboardRemove())
        return

    resolutions = sorted(resolutions, key=int)
    resolution_buttons = [f'{resolution}p' for resolution in resolutions]
    resolution_word = 'вертикальное' if is_short else 'горизонтальное'

    message_text = (
        f"{video_info['title']}\n"
        f"Длительность: {video_info['duration']}\n"
        f"Просмотры: {video_info['view_count']}\n"
        f"Лайки: {video_info['like_count']}\n"
        f"Дата загрузки: {video_info['upload_date']}\n\n"
        f"Для загрузки видео выберите {resolution_word} разрешение "
        f"(или выполните команду /cancel для отмены загрузки видео):"
    )
    keyboard = create_resolutions_keyboard(*resolution_buttons)

    await state.update_data(url=url, is_short=is_short)

    try:
        if video_info.get('thumbnail'):
            await message.answer_photo(photo=video_info['thumbnail'], caption=message_text, reply_markup=keyboard)
        else:
            await message.answer(text=message_text, reply_markup=keyboard)
    except Exception:
        # Например, недоступна превьюшка — не критично, отправляем текстом.
        logger.exception('Не удалось отправить превью для %s, отправляю текстом', url)
        await message.answer(text=message_text, reply_markup=keyboard)

    await state.set_state(FSMVideo.download_video)


@router.callback_query(F.data, StateFilter(FSMVideo.download_video))
async def process_download_video(callback: CallbackQuery, state: FSMContext):
    await callback.answer()

    resolution = callback.data[:-1]
    video_data = await state.get_data()
    url = video_data.get('url')
    is_short = video_data.get('is_short')

    if not url:
        await callback.message.answer(text=DOWNLOAD_ERROR_TEXT, reply_markup=ReplyKeyboardRemove())
        await state.clear()
        return

    output_file_path = None
    try:
        output_file_path = await asyncio.to_thread(
            download_video, url, resolution, is_short, callback.from_user.id
        )

        file_size = os.path.getsize(output_file_path)
        if file_size > MAX_TELEGRAM_FILE_SIZE:
            await callback.message.answer(text=FILE_TOO_LARGE_TEXT, reply_markup=ReplyKeyboardRemove())
        else:
            input_file = FSInputFile(output_file_path)
            await callback.message.answer_video(
                video=input_file,
                caption=f'Видео скачано в разрешении {resolution}p',
                reply_markup=ReplyKeyboardRemove(),
            )
    except NoMatchingFormatError:
        logger.exception('Не нашёлся формат %sp для %s', resolution, url)
        await callback.message.answer(text=DOWNLOAD_ERROR_TEXT, reply_markup=ReplyKeyboardRemove())
    except Exception:
        logger.exception('Ошибка при загрузке/отправке видео %s (%sp)', url, resolution)
        await callback.message.answer(text=DOWNLOAD_ERROR_TEXT, reply_markup=ReplyKeyboardRemove())
    finally:
        # Файл всегда удаляется — и при успехе, и при ошибке, — чтобы downloads/
        # не разрастался и не заполнил диск.
        await asyncio.to_thread(cleanup_download_artifacts, output_file_path)
        await state.clear()


@router.message(F.text, StateFilter(FSMVideo.download_video))
async def process_unexpected_message(message: Message):
    await message.answer(text=CHOOSE_RESOLUTION_TEXT)
