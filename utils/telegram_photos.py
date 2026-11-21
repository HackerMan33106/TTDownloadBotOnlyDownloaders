"""Prepare downloaded images for Telegram's stricter photo decoder."""
import asyncio
import math
import tempfile
from pathlib import Path

from aiogram.types import FSInputFile, InputMediaPhoto
from PIL import Image, ImageOps


def prepare_photo(source, target):
    """Write a baseline RGB JPEG without source ICC/EXIF metadata.

    Keep within Telegram's photo limits (10 MB, dimensions sum <= 10000,
    aspect ratio <= 20). The downloaded original is never overwritten.
    """
    with Image.open(source) as image:
        if image.width * image.height > 40_000_000:
            raise ValueError('Изображение слишком большое для обработки')
        image = ImageOps.exif_transpose(image)
        image.thumbnail((2560, 2560), Image.Resampling.LANCZOS)
        if image.mode in ('RGBA', 'LA') or 'transparency' in image.info:
            rgba = image.convert('RGBA')
            rgb = Image.new('RGB', rgba.size, 'white')
            rgb.paste(rgba, mask=rgba.getchannel('A'))
        else:
            rgb = image.convert('RGB')
        width, height = rgb.size
        padded = (max(width, math.ceil(height / 20)), max(height, math.ceil(width / 20)))
        if padded != rgb.size:
            rgb = ImageOps.pad(rgb, padded, color='white', method=Image.Resampling.LANCZOS)
        # At 2560 px a baseline quality-90 JPEG comfortably stays below 10 MB.
        rgb.save(target, format='JPEG', quality=90, progressive=False,
                 optimize=False, exif=b'', icc_profile=None)
    if Path(target).stat().st_size > 10 * 1024 * 1024:
        raise ValueError('Подготовленное изображение превышает лимит Telegram')


async def send_photos(bot, chat_id, media):
    """Return messages for a photo or album; never send a one-item media group."""
    if not 1 <= len(media) <= 10:
        raise ValueError('В одной отправке должно быть от 1 до 10 фотографий')
    with tempfile.TemporaryDirectory(prefix='telegram_photos_') as temporary:
        prepared = []
        for index, item in enumerate(media):
            if not isinstance(item, InputMediaPhoto):
                raise TypeError('Ожидалась фотография')
            if isinstance(item.media, FSInputFile):
                target = Path(temporary) / f'{index:02d}.jpg'
                await asyncio.to_thread(prepare_photo, item.media.path, target)
                item = item.model_copy(update={'media': FSInputFile(target)})
            prepared.append(item)
        if len(prepared) == 1:
            item = prepared[0]
            message = await bot.send_photo(
                chat_id=chat_id, photo=item.media, caption=item.caption,
                parse_mode=item.parse_mode, caption_entities=item.caption_entities,
                has_spoiler=item.has_spoiler, show_caption_above_media=item.show_caption_above_media,
            )
            return [message]
        return await bot.send_media_group(chat_id=chat_id, media=prepared)


def is_photo_processing_error(error):
    from aiogram.exceptions import TelegramBadRequest
    return isinstance(error, TelegramBadRequest) and any(marker in str(error).upper() for marker in (
        'IMAGE_PROCESS_FAILED', 'PHOTO_INVALID_DIMENSIONS', 'PHOTO_EXT_INVALID',
    ))
