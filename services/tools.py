import logging
import os
import re
from datetime import datetime
from functools import partial
from urllib.parse import parse_qs, urlparse

from yt_dlp import YoutubeDL

logger = logging.getLogger(__name__)

# Стандартный лимит Telegram Bot API на отправку файла ботом.
MAX_TELEGRAM_FILE_SIZE = 50 * 1024 * 1024

RESOLUTION_PATTERN = r'\b\d+x\d+\b'
VIDEO_ID_PATTERN = re.compile(r'[a-zA-Z0-9_-]{11}$')
DOWNLOADS_DIR = 'downloads'
VIDEO_EXT = 'mp4'


class NoMatchingFormatError(Exception):
    """Не нашлось видео- или аудиоформата под запрошенное разрешение."""


def is_valid_youtube_url(url: str) -> bool:
    """Проверяет, что строка — валидная ссылка на видео/Shorts YouTube.

    Разбирает URL через urllib, а не хрупким регэкспом: реальные ссылки,
    скопированные из приложения или браузера, почти всегда содержат
    дополнительные параметры (&t=, &si=, &list= и т.д.), и порядок
    параметров не гарантирован.
    """
    if not url:
        return False
    try:
        parsed = urlparse(url)
    except ValueError:
        return False

    if parsed.scheme not in ('http', 'https'):
        return False

    host = (parsed.hostname or '').lower()
    path = parsed.path

    if host == 'youtu.be':
        return bool(VIDEO_ID_PATTERN.fullmatch(path.lstrip('/')))

    if host in ('youtube.com', 'www.youtube.com', 'm.youtube.com'):
        if path == '/watch':
            values = parse_qs(parsed.query).get('v')
            return bool(values) and bool(VIDEO_ID_PATTERN.fullmatch(values[0]))
        if path.startswith('/embed/'):
            return bool(VIDEO_ID_PATTERN.fullmatch(path[len('/embed/'):]))
        if path.startswith('/shorts/'):
            return bool(VIDEO_ID_PATTERN.fullmatch(path[len('/shorts/'):]))

    return False


def extract_unique_resolutions(formats):
    """Собирает уникальные горизонтальные/вертикальные разрешения из списка форматов yt-dlp.

    Не полагается на порядок форматов (в отличие от прежней реализации) —
    просто фильтрует всё, что похоже на "ШИРИНАxВЫСОТА", поэтому не может
    упасть с NameError на видео без подходящих форматов.
    """
    h_resolutions = set()
    v_resolutions = set()
    for fmt in formats or []:
        resolution = fmt.get('resolution') or ''
        if re.match(RESOLUTION_PATTERN, resolution):
            h, v = resolution.split('x')
            h_resolutions.add(h)
            v_resolutions.add(v)
    return sorted(h_resolutions, key=int), sorted(v_resolutions, key=int)


def get_video_info(url: str):
    """Возвращает краткую информацию о видео или None, если не удалось получить."""
    ydl_opts = {
        'quiet': True,
        'no_warnings': True,
    }
    try:
        with YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception:
        logger.exception('Не удалось получить информацию о видео: %s', url)
        return None

    if not info:
        return None

    uniq_h_resolutions, uniq_v_resolutions = extract_unique_resolutions(info.get('formats'))

    duration = info.get('duration') or 0
    upload_date_raw = info.get('upload_date')
    if upload_date_raw:
        try:
            upload_date = datetime.strptime(upload_date_raw, '%Y%m%d').strftime('%d.%m.%Y')
        except ValueError:
            upload_date = 'неизвестно'
    else:
        upload_date = 'неизвестно'

    return {
        'uniq_h_resolutions': uniq_h_resolutions,
        'uniq_v_resolutions': uniq_v_resolutions,
        'title': info.get('title') or 'Без названия',
        'duration': f'{duration // 60}:{duration % 60:02d}',
        'upload_date': upload_date,
        'view_count': info.get('view_count'),
        'like_count': info.get('like_count'),
        'thumbnail': info.get('thumbnail'),
        'is_short': '/shorts/' in url,
    }


def format_selector(ctx, resolution=None, is_short=None):
    formats = ctx.get('formats') or []
    index = -1 if is_short else 0
    best_videos = [
        fmt for fmt in formats
        if (fmt.get('resolution') or '').split('x')[index] == str(resolution)
        and (not is_short or fmt.get('video_ext') == VIDEO_EXT)
    ]
    if not best_videos:
        raise NoMatchingFormatError(f'Не найден видеоформат для разрешения {resolution}')
    best_video = best_videos[-1]

    audio_ext = {'mp4': 'm4a', 'webm': 'webm'}.get(best_video['ext'], best_video['ext'])
    best_audio = next(
        (f for f in formats if f.get('acodec') != 'none' and f.get('vcodec') == 'none' and f.get('ext') == audio_ext),
        None,
    )
    if best_audio is None:
        raise NoMatchingFormatError('Не найдена аудиодорожка для этого видео')

    yield {
        'format_id': f'{best_video["format_id"]}+{best_audio["format_id"]}',
        'ext': best_video['ext'],
        'requested_formats': [best_video, best_audio],
        'protocol': f'{best_video["protocol"]}+{best_audio["protocol"]}',
    }


def download_video(url: str, resolution, is_short: bool, chat_id) -> str:
    """Скачивает видео в указанном разрешении и возвращает путь к файлу.

    Имя файла строится по id видео, а не по его названию — заголовки
    YouTube могут содержать символы, недопустимые в именах файлов, и быть
    очень длинными.
    """
    os.makedirs(DOWNLOADS_DIR, exist_ok=True)
    format_selector_chosen = partial(format_selector, resolution=resolution, is_short=is_short)
    output_template = os.path.join(DOWNLOADS_DIR, f'{chat_id}_%(id)s_{resolution}p.%(ext)s')
    ydl_opts = {
        'outtmpl': output_template,
        'format': format_selector_chosen,
        'quiet': True,
        'no_warnings': True,
    }

    with YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        return ydl.prepare_filename(info)


def cleanup_download_artifacts(file_path: str) -> None:
    """Удаляет скачанный файл и любые оставшиеся временные файлы yt-dlp (.part и т.п.)

    Вызывается всегда — и после успешной отправки, и после ошибки — чтобы
    downloads/ не заполнял диск.
    """
    if not file_path:
        return
    directory = os.path.dirname(file_path) or '.'
    prefix = os.path.basename(file_path).rsplit('.', 1)[0]
    try:
        names = os.listdir(directory)
    except OSError:
        logger.exception('Не удалось прочитать каталог %s для очистки', directory)
        return

    for name in names:
        if not name.startswith(prefix):
            continue
        full_path = os.path.join(directory, name)
        try:
            os.remove(full_path)
            logger.info('Удалён файл %s', full_path)
        except OSError:
            logger.exception('Не удалось удалить файл %s', full_path)
