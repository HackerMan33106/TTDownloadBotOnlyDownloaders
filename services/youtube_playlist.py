"""Bounded metadata extraction. Opening a menu never downloads media."""
import os
import re
import yt_dlp
from services.youtube_session import get_youtube_cookies_path
from services.downloaders.youtube import _YouTubeLog
from utils.youtube import youtube_playlist_url

MAX_PLAYLIST_ITEMS = 200


def read_playlist(url):
    canonical = youtube_playlist_url(url)
    if not canonical:
        raise ValueError('Invalid playlist URL')
    cookie_copy = None
    try:
        options = {
            'extract_flat': True, 'skip_download': True, 'quiet': True,
            'logger': _YouTubeLog(), 'noplaylist': False,
            'playlistend': MAX_PLAYLIST_ITEMS + 1,
            'socket_timeout': 15, 'retries': 1, 'extractor_retries': 1,
            'cachedir': False,
        }
        cookie_copy = get_youtube_cookies_path()
        if cookie_copy:
            options['cookiefile'] = cookie_copy
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(canonical, download=False)
        if not info or info.get('_type') not in ('playlist', 'multi_video'):
            raise ValueError('Playlist metadata unavailable')
        entries = []
        truncated = False
        for index, entry in enumerate(info.get('entries') or []):
            if index >= MAX_PLAYLIST_ITEMS:
                truncated = True
                break
            if not entry or not re.fullmatch(r'[A-Za-z0-9_-]{11}', entry.get('id') or ''):
                continue
            entries.append({'id': entry['id'], 'title': str(entry.get('title') or 'Без названия')[:180],
                            'number': index + 1})
        if not entries:
            raise ValueError('Playlist has no accessible entries')
        return {'title': str(info.get('title') or 'YouTube')[:180], 'entries': entries,
                'truncated': truncated, 'url': canonical, 'selected': [], 'page': 0}
    finally:
        if cookie_copy and os.path.exists(cookie_copy):
            os.remove(cookie_copy)
