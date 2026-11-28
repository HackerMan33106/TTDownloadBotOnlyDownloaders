"""
Загрузчик для Rutube
"""
from utils.media_limits import limited_ytdlp_options, MediaDurationError

from utils.user_errors import record_download_error
import os
from typing import Optional, Dict, Any, Callable
from pathlib import Path
import yt_dlp

from .base import BaseDownloader, MAX_DOWNLOAD_SIZE
from config.settings import logger


class RutubeDownloader(BaseDownloader):
    """Загрузчик для Rutube"""
    
    def can_handle(self, url: str) -> bool:
        domains = ['rutube.ru', 'www.rutube.ru']
        return any(domain in url.lower() for domain in domains)
    
    def get_supported_domains(self) -> list[str]:
        return ['rutube.ru']
    
    async def download(self, url: str, output_dir: str, progress_hook: Callable = None) -> Optional[Dict[str, Any]]:
        try:
            output_template = os.path.join(output_dir, '%(title)s.%(ext)s')
            opts = {
                'format': 'best',
                'outtmpl': output_template,
                'max_filesize': MAX_DOWNLOAD_SIZE,
                'quiet': True,
                'no_warnings': True,
            }
            if progress_hook:
                opts['progress_hooks'] = [progress_hook]
            
            logger.info(f"Rutube: Загрузка {url}")
            with yt_dlp.YoutubeDL(limited_ytdlp_options(opts)) as ydl:
                ydl.download([url])
            
            files = list(Path(output_dir).glob('*'))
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
            record_download_error(e)
            logger.error(f"Rutube download error: {e}")
            return None
