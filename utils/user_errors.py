"""Public error messages are fixed text; exception details stay in the logs."""
from contextvars import ContextVar
from functools import wraps
import asyncio


_failure = ContextVar('download_failure', default=None)

MESSAGES = {
    'duration': '❌ Видео длиннее 15 минут. Выберите ролик длительностью до 15 минут включительно. Ограничение действует и при скачивании только аудио.',
    'duration_unknown': '❌ Сайт не сообщил длительность ролика, поэтому бот не может безопасно начать скачивание. Попробуйте другую ссылку.',
    'duration_live': '❌ Прямые трансляции и ещё не начавшиеся ролики не скачиваются. Отправьте ссылку на завершённый ролик.',
    'country': '❌ Автор ограничил доступ к этому ролику по странам. Бот не может скачать его из своего региона.',
    'auth': '❌ Сайт требует подтверждения входа или возраста. Попробуйте позже; если ошибка повторяется, сообщите владельцу бота.',
    'unavailable': '❌ Материал удалён, закрыт или недоступен по этой ссылке. Проверьте, открывается ли он у вас.',
    'format': '❌ Сайт не предоставил доступный формат видео. Попробуйте позже; если ошибка повторяется, сообщите владельцу бота.',
    'forbidden': '❌ Сайт отклонил скачивание файла. Повторите позже; если ошибка сохраняется, сообщите владельцу бота.',
    'rate': '❌ Слишком много запросов: сайт или Telegram временно ограничил обращения. Подождите немного и повторите.',
    'network': '❌ Не удалось дождаться ответа сайта или Telegram. Попробуйте ещё раз через несколько минут.',
    'size': '❌ Файл превышает допустимый размер. Выберите более короткий ролик или скачайте только аудио.',
    'storage': '❌ Сейчас боту не хватает места для обработки файла. Попробуйте позже или сообщите владельцу бота.',
    'permissions': '❌ У бота нет прав для отправки этого материала в чат. Попросите администратора проверить разрешения бота.',
    'photo': '❌ Telegram отклонил фотографии даже после подготовки. Попробуйте отправить ссылку ещё раз; если ошибка повторяется, сообщите владельцу бота.',
    'upload': '❌ Файл скачан, но Telegram не принял его. Попробуйте повторить отправку позже или выбрать другой ролик.',
    'download': '❌ Не удалось получить файл с сайта. Проверьте доступность ссылки и повторите позже; если ошибка сохраняется, сообщите владельцу бота.',
    'processing': '❌ Не удалось подготовить файл для отправки. Попробуйте другой материал; если ошибка повторяется, сообщите владельцу бота.',
    'playlist': '❌ Не удалось получить список роликов. Проверьте, что плейлист открыт по ссылке, и повторите позже.',
}


def classify_error(error) -> str | None:
    text = str(error).lower()
    if 'media_duration_limit' in text:
        return 'duration'
    if 'media_duration_unknown' in text:
        return 'duration_unknown'
    if 'media_duration_live' in text:
        return 'duration_live'
    if any(s in text for s in ('not available in your country', 'available in your country', 'geo-restricted', 'geo restricted')):
        return 'country'
    if any(s in text for s in ('sign in', 'log in', 'login required', 'cookies are no longer valid', 'confirm your age', 'age-restricted', 'authentication required', 'not a bot')):
        return 'auth'
    if any(s in text for s in ('private video', 'video unavailable', 'video is unavailable', 'has been removed', 'has been deleted', 'playlist does not exist', 'http error 404', 'not found')):
        return 'unavailable'
    if 'requested format' in text or 'no video formats' in text:
        return 'format'
    if any(s in text for s in ('429', 'too many requests', 'flood control', 'retry after')):
        return 'rate'
    if any(s in text for s in ('not enough rights', 'chat_write_forbidden', 'bot was blocked', 'bot was kicked', 'have no rights', 'forbidden: bot', 'not allowed to send', 'chat_send_')):
        return 'permissions'
    if any(s in text for s in ('image_process_failed', 'photo_invalid', 'photo_ext_invalid', 'cannot identify image', 'decompressionbomb')):
        return 'photo'
    if any(s in text for s in ('file is too big', 'file too large', 'max-filesize', 'larger than max', 'request entity too large', '413')):
        return 'size'
    if 'no space left' in text or 'disk full' in text:
        return 'storage'
    if isinstance(error, (TimeoutError, asyncio.TimeoutError)) or any(s in text for s in ('timed out', 'timeout', 'connection reset', 'connection refused', 'network is unreachable', 'name resolution', 'clientconnectorerror', 'server disconnected')):
        return 'network'
    if '403' in text or 'forbidden' in text:
        return 'forbidden'
    return None


def record_download_error(error):
    """A task-local mutable box also follows asyncio.to_thread into workers."""
    box = _failure.get()
    if box is not None:
        code = classify_error(error)
        if code:
            box[0] = code


def download_error_code():
    box = _failure.get()
    return box[0] if box is not None else None


def user_error(error=None, *, stage='download') -> str:
    code = classify_error(error) if error is not None else None
    if code is None and error is not None and type(error).__name__.startswith('Telegram'):
        code = 'upload'
    box = _failure.get()
    if code is None and error is None and box is not None:
        code = box[0]
    return MESSAGES.get(code or stage, MESSAGES['processing'])


def with_error_context(handler):
    @wraps(handler)
    async def wrapped(*args, **kwargs):
        token = _failure.set([None])
        try:
            return await handler(*args, **kwargs)
        finally:
            _failure.reset(token)
    return wrapped
