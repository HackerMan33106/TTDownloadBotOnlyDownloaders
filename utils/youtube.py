"""Распознавание и нормализация ссылок YouTube Shorts."""
import re
from urllib.parse import urlsplit, parse_qs


def youtube_playlist_url(url: str) -> str | None:
    """Only a standalone playlist; a watch URL with v and list stays a video."""
    try:
        parsed = urlsplit(url)
        if parsed.scheme.lower() not in ('http', 'https') or parsed.netloc.lower() not in (
            'youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com',
        ):
            return None
        query = parse_qs(parsed.query)
        if parsed.path.rstrip('/') not in ('/playlist', '/watch') or query.get('v'):
            return None
        playlist_id = query.get('list', [''])[0]
        if not re.fullmatch(r'[A-Za-z0-9_-]{2,150}', playlist_id):
            return None
        return f'https://www.youtube.com/playlist?list={playlist_id}'
    except ValueError:
        return None


def extract_youtube_playlist_urls(text: str) -> list[str]:
    urls = (youtube_playlist_url(match.group(0).rstrip('.,);!'))
            for match in re.finditer(r'https?://[^\s<>"\x27]+', text or '', re.I))
    return list(dict.fromkeys(url for url in urls if url))


_SHORTS_PATH = re.compile(r"/shorts/([A-Za-z0-9_-]{11})/?$")
_SHORTS_URL = re.compile(
    r"https?://(?:www\.|m\.)?youtube\.com/shorts/[A-Za-z0-9_-]{11}"
    r"/?(?:\?[^\s<>\"']*)?(?:\#[^\s<>\"']*)?"
    r"(?![A-Za-z0-9_/-])",
    re.IGNORECASE,
)


def clean_youtube_shorts_url(url: str) -> str | None:
    """Возвращает каноническую ссылку без трекинга, только для Shorts."""
    try:
        parsed = urlsplit(url)
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https") or parsed.netloc.lower() not in (
        "youtube.com", "www.youtube.com", "m.youtube.com",
    ):
        return None
    match = _SHORTS_PATH.fullmatch(parsed.path)
    if not match:
        return None
    return f"https://www.youtube.com/shorts/{match.group(1)}"


def extract_youtube_shorts_urls(text: str) -> list[str]:
    """Извлекает Shorts из текста, сохраняя порядок и убирая повторы."""
    urls = (clean_youtube_shorts_url(match.group(0)) for match in _SHORTS_URL.finditer(text or ""))
    return list(dict.fromkeys(url for url in urls if url))
