"""Audio fallback shares the same metadata guard as ordinary downloads."""
import os
from urllib.parse import urlsplit
import yt_dlp
from utils.media_limits import limited_ytdlp_options
from services.downloaders.base import get_readonly_cookies_path
from services.youtube_session import get_youtube_cookies_path


def download_audio_fallback(url, output_template):
    host = urlsplit(url).hostname or ''
    youtube = host in ('youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com', 'youtu.be')
    cookie_copy = get_youtube_cookies_path() if youtube else get_readonly_cookies_path()
    try:
        options = limited_ytdlp_options({
            'format': 'bestaudio', 'outtmpl': output_template, 'quiet': True,
            'socket_timeout': 20, 'retries': 1, 'extractor_retries': 1,
            'postprocessors': [{'key': 'FFmpegExtractAudio', 'preferredcodec': 'mp3'}],
        })
        if cookie_copy:
            options['cookiefile'] = cookie_copy
        with yt_dlp.YoutubeDL(options) as ydl:
            ydl.download([url])
    finally:
        if cookie_copy and os.path.exists(cookie_copy):
            os.remove(cookie_copy)
