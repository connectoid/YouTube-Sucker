"""Юнит-тесты для чистых функций services/tools.py.

yt-dlp может быть не установлен в окружении, где гоняются тесты (например,
в CI без тяжёлых зависимостей) — поэтому перед импортом models.tools
подставляем в sys.modules лёгкую заглушку вместо реального пакета yt_dlp.
Сама функция YoutubeDL в тестах ниже не используется.
"""
import sys
import types
import unittest


def _install_yt_dlp_stub() -> None:
    if 'yt_dlp' in sys.modules:
        return

    stub = types.ModuleType('yt_dlp')

    class _StubYoutubeDL:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc_info):
            return False

    stub.YoutubeDL = _StubYoutubeDL
    sys.modules['yt_dlp'] = stub


_install_yt_dlp_stub()

from services.tools import extract_unique_resolutions, is_valid_youtube_url  # noqa: E402


class IsValidYoutubeUrlTests(unittest.TestCase):
    def test_accepts_plain_watch_url(self):
        # Самая частая форма ссылки — раньше именно она ошибочно отклонялась.
        self.assertTrue(is_valid_youtube_url('https://www.youtube.com/watch?v=dQw4w9WgXcQ'))

    def test_accepts_watch_url_without_www(self):
        self.assertTrue(is_valid_youtube_url('https://youtube.com/watch?v=dQw4w9WgXcQ'))

    def test_accepts_watch_url_with_extra_params(self):
        self.assertTrue(is_valid_youtube_url('https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=10s'))
        self.assertTrue(is_valid_youtube_url('https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PL123'))

    def test_accepts_mobile_url(self):
        self.assertTrue(is_valid_youtube_url('https://m.youtube.com/watch?v=dQw4w9WgXcQ'))

    def test_accepts_short_url(self):
        self.assertTrue(is_valid_youtube_url('https://youtu.be/dQw4w9WgXcQ'))
        self.assertTrue(is_valid_youtube_url('https://youtu.be/dQw4w9WgXcQ?t=5'))

    def test_accepts_shorts_url(self):
        self.assertTrue(is_valid_youtube_url('https://www.youtube.com/shorts/dQw4w9WgXcQ'))

    def test_accepts_embed_url(self):
        self.assertTrue(is_valid_youtube_url('https://www.youtube.com/embed/dQw4w9WgXcQ'))

    def test_rejects_playlist_without_video_id(self):
        self.assertFalse(is_valid_youtube_url('https://www.youtube.com/playlist?list=PL123'))

    def test_rejects_unrelated_url(self):
        self.assertFalse(is_valid_youtube_url('https://example.com'))

    def test_rejects_empty_and_garbage(self):
        self.assertFalse(is_valid_youtube_url(''))
        self.assertFalse(is_valid_youtube_url('not a url'))


class ExtractUniqueResolutionsTests(unittest.TestCase):
    def test_collects_unique_resolutions_regardless_of_order(self):
        formats = [
            {'resolution': 'audio only'},
            {'resolution': '640x360'},
            {'resolution': '1280x720'},
            {'resolution': '640x360'},
            {'resolution': 'audio only'},
            {'resolution': '1920x1080'},
        ]
        h_res, v_res = extract_unique_resolutions(formats)
        self.assertEqual(h_res, ['640', '1280', '1920'])
        self.assertEqual(v_res, ['360', '720', '1080'])

    def test_returns_empty_lists_when_no_formats_match(self):
        h_res, v_res = extract_unique_resolutions([{'resolution': 'audio only'}])
        self.assertEqual(h_res, [])
        self.assertEqual(v_res, [])

    def test_handles_empty_formats_list(self):
        h_res, v_res = extract_unique_resolutions([])
        self.assertEqual(h_res, [])
        self.assertEqual(v_res, [])


if __name__ == '__main__':
    unittest.main()
