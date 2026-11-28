"""Reject unsuitable media while extracting metadata, before downloading bytes."""
import math
from utils.user_errors import record_download_error

MAX_MEDIA_DURATION = 15 * 60
IMAGE_EXTENSIONS = frozenset(('jpg', 'jpeg', 'png', 'webp', 'gif', 'bmp', 'avif', 'heic'))
# Photo fallbacks must never become an alternative video downloader.
GALLERY_IMAGE_FILTER = "extension in ('jpg', 'jpeg', 'png', 'webp', 'gif', 'bmp', 'avif', 'heic')"
GALLERY_SLIDESHOW_FILTER = "extension in ('jpg', 'jpeg', 'png', 'webp', 'gif', 'bmp', 'avif', 'heic', 'mp3', 'm4a', 'aac', 'ogg')"


class MediaDurationError(Exception):
    pass


def reject_media(code):
    record_download_error(code)
    raise MediaDurationError(code)


def check_media_duration(info, *, incomplete=False):
    """Incomplete playlist entries may omit duration; the final video may not."""
    if info.get('_type') in ('playlist', 'multi_video', 'url', 'url_transparent'):
        return None
    if info.get('is_live') or info.get('live_status') in ('is_live', 'is_upcoming'):
        reject_media('media_duration_live')
    duration = info.get('duration')
    try:
        seconds = float(duration) if duration is not None and not isinstance(duration, bool) else None
    except (TypeError, ValueError, OverflowError):
        seconds = None
    if seconds is not None and math.isfinite(seconds) and seconds > 0:
        if seconds > MAX_MEDIA_DURATION:
            reject_media('media_duration_limit')
        return None
    if incomplete or str(info.get('ext', '')).lower() in IMAGE_EXTENSIONS:
        return None
    reject_media('media_duration_unknown')


def limited_ytdlp_options(options):
    result = dict(options)
    if result.get('skip_download'):
        return result
    previous_filter = result.get('match_filter')

    def match_filter(info, *, incomplete=False):
        check_media_duration(info, incomplete=incomplete)
        if previous_filter:
            return previous_filter(info, incomplete=incomplete)
        return None

    result.update(match_filter=match_filter, noplaylist=True, ignoreerrors=False)
    return result
