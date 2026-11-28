"""
Загрузчик для YouTube и YouTube Music
"""
from utils.media_limits import limited_ytdlp_options, MediaDurationError

import os
from typing import Optional, Dict, Any, Callable
from pathlib import Path
import yt_dlp

from .base import BaseDownloader, MAX_DOWNLOAD_SIZE, YTDLP_REMOTE_COMPONENTS
from services.youtube_session import get_youtube_cookies_path, refresh_youtube_session, is_youtube_auth_error
from config.settings import logger
from utils.youtube import youtube_playlist_url
from utils.user_errors import record_download_error
from urllib.parse import urlsplit


class _YouTubeLog:
    """Do not lose expired-cookie warnings behind a later format error."""
    def __init__(self):
        self.auth_warning = False

    def debug(self, message):
        if 'larger than max' in str(message).lower():
            record_download_error(message)

    def warning(self, message):
        if is_youtube_auth_error(message):
            if not self.auth_warning:
                logger.warning('YouTube: загрузчик сообщил, что авторизация cookies недействительна')
            self.auth_warning = True
        else:
            logger.warning('YouTube: %s', message)

    def error(self, message):
        # The DownloadError is logged by the downloader with its context.
        pass


class YouTubeDownloader(BaseDownloader):
    """Загрузчик для YouTube/YouTube Music"""
    
    def can_handle(self, url: str) -> bool:
        try:
            return urlsplit(url).netloc.lower() in ('youtube.com', 'youtu.be', 'music.youtube.com', 'www.youtube.com', 'm.youtube.com')
        except ValueError:
            return False
    
    def get_supported_domains(self) -> list[str]:
        return ['youtube.com', 'youtu.be', 'music.youtube.com']
    
    async def download(self, url: str, output_dir: str, progress_hook: Callable = None) -> Optional[Dict[str, Any]]:
        cookies_copy = None
        diagnostic = None
        try:
            if youtube_playlist_url(url) or urlsplit(url).path.rstrip('/') == '/playlist':
                # A pure playlist ignores noplaylist in yt-dlp. Only the picker may handle it.
                raise ValueError('Playlist selection required')
            output_template = os.path.join(output_dir, '%(title)s.%(ext)s')

            opts = {
                'format': 'bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080][ext=mp4]/best',
                'merge_output_format': 'mp4',
                'outtmpl': output_template,
                'noplaylist': True,
                'max_filesize': MAX_DOWNLOAD_SIZE,
                'quiet': True,
                'no_warnings': False,
                'remote_components': YTDLP_REMOTE_COMPONENTS,
                'socket_timeout': 20,
                'retries': 2,
                'extractor_retries': 1,
            }
            if progress_hook:
                opts['progress_hooks'] = [progress_hook]

            logger.info(f"YouTube: Загрузка {url}")
            for attempt in range(2):
                diagnostic = _YouTubeLog()
                opts['logger'] = diagnostic
                cookies_copy = get_youtube_cookies_path()
                opts.pop('cookiefile', None)
                if cookies_copy:
                    opts['cookiefile'] = cookies_copy
                try:
                    with yt_dlp.YoutubeDL(limited_ytdlp_options(opts)) as ydl:
                        ydl.download([url])
                    break
                except MediaDurationError as error:
                    record_download_error(error)
                    logger.warning('Media rejected before download: %s', error)
                    return None
                except yt_dlp.utils.DownloadError as error:
                    record_download_error(error)
                    auth_failure = is_youtube_auth_error(error) or (
                        diagnostic.auth_warning and 'requested format is not available' in str(error).lower()
                    )
                    if attempt or not auth_failure or not refresh_youtube_session():
                        raise
                    logger.info('YouTube: сессия обновлена в браузере, повторяю загрузку')
                finally:
                    if cookies_copy and os.path.exists(cookies_copy):
                        os.remove(cookies_copy)
                    cookies_copy = None

            files = list(Path(output_dir).glob('*.mp4'))
            if not files:
                return None

            file_path = str(files[0])
            return {
                'file_path': file_path,
                'title': Path(file_path).stem,
                'thumbnail': None,
                'duration': None
            }
        except MediaDurationError as error:
            record_download_error(error)
            logger.warning('Media rejected before download: %s', error)
            return None
        except Exception as e:
            if diagnostic and diagnostic.auth_warning and 'requested format is not available' in str(e).lower():
                record_download_error('Sign in required')
            else:
                record_download_error(e)
            logger.error(f"YouTube download error: {e}")
            return None
        finally:
            if cookies_copy and os.path.exists(cookies_copy):
                os.remove(cookies_copy)
