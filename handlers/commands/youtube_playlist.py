"""YouTube playlist picker: explicit selection, bounded batches, signed buttons."""
import asyncio
import html
import weakref
from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from config.settings import logger
from database.playlist_menus import create_menu, get_menu, save_menu, delete_menu
from services.youtube_playlist import read_playlist, MAX_PLAYLIST_ITEMS
from utils.crypto import secure_callback
from utils.user_errors import user_error
from utils.youtube import extract_youtube_playlist_urls

router = Router(name='youtube_playlist')
PAGE_SIZE = 10
MAX_SELECTION = 5
_locks = weakref.WeakValueDictionary()
_loading = set()
_metadata_slots = asyncio.Semaphore(2)


def menu_lock(token):
    lock = _locks.get(token)
    if lock is None:
        lock = asyncio.Lock()
        _locks[token] = lock
    return lock


def render_menu(token, state, note=''):
    entries = state['entries']
    pages = max(1, (len(entries) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(max(state['page'], 0), pages - 1)
    state['page'] = page
    selected = set(state['selected'])
    callbacks = state.setdefault('callbacks', {})

    def button(text, action):
        # Reuse durable tokens; pagination must not grow the callback table on every click.
        if action not in callbacks:
            callbacks[action] = secure_callback(f'ytpl:{token}:{action}')
        return InlineKeyboardButton(text=text, callback_data=callbacks[action])

    rows = []
    for index in range(page * PAGE_SIZE, min((page + 1) * PAGE_SIZE, len(entries))):
        entry = entries[index]
        mark = '✅' if index in selected else '▫️'
        rows.append([button(f"{mark} {entry['number']}. {entry['title'][:55]}", f'toggle:{index}')])
    nav = []
    if page:
        nav += [button('«', 'page:0'), button('‹', f'page:{page - 1}')]
    nav.append(button(f'📄 {page + 1}/{pages}', 'noop'))
    if page < pages - 1:
        nav += [button('›', f'page:{page + 1}'), button('»', f'page:{pages - 1}')]
    rows.append(nav)
    if selected:
        rows.append([button(f'📹 Скачать видео ({len(selected)})', 'download:video'),
                     button(f'🎵 Только аудио ({len(selected)})', 'download:audio')])
        rows.append([button('Снять выбор', 'clear')])
    rows.append([button('✖️ Закрыть', 'close')])
    text = (f"📋 <b>{html.escape(state['title'])}</b>\n"
            f"Роликов в списке: {len(entries)}. Страница {page + 1} из {pages}.\n"
            f"Отметьте до {MAX_SELECTION} роликов и нажмите «Скачать». Выбрано: {len(selected)}.\n"
            'Меню доступно автору запроса в течение 24 часов.')
    if state.get('truncated'):
        text += f'\nПоказаны первые {MAX_PLAYLIST_ITEMS} позиций. Для остальных отправьте ссылку на отдельный ролик.'
    if note:
        text += '\n\n' + note
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


async def edit_menu(message, token, state, note=''):
    text, keyboard = render_menu(token, state, note)
    await save_menu(token, state)
    try:
        await message.edit_text(text, reply_markup=keyboard, parse_mode='HTML')
    except TelegramBadRequest as error:
        if 'message is not modified' not in str(error).lower():
            raise


async def open_playlist(message: Message, url: str, status_msg=None):
    if not message.from_user:
        return False
    key = (message.chat.id, message.from_user.id)
    if key in _loading:
        await message.answer('⏳ Список предыдущего плейлиста ещё загружается. Подождите немного.')
        return False
    _loading.add(key)
    try:
        status = status_msg or await message.answer('⏳ Получаю список роликов плейлиста…')
        try:
            async with _metadata_slots:
                state = await asyncio.to_thread(read_playlist, url)
            token = await create_menu(message.from_user.id, status.chat.id, status.message_id, state)
            await edit_menu(status, token, state)
            return True
        except Exception as error:
            logger.exception('YouTube playlist menu could not be opened')
            await status.edit_text(user_error(error, stage='playlist'))
            return False
    finally:
        _loading.discard(key)


@router.message(F.text & ~F.text.startswith('/') & F.text.func(lambda text: bool(extract_youtube_playlist_urls(text))))
async def playlist_message(message: Message):
    # One menu per message; opening metadata is bounded as well as downloading.
    urls = extract_youtube_playlist_urls(message.text)
    await open_playlist(message, urls[0])
    if len(urls) > 1:
        await message.answer('Открыт первый плейлист. Остальные отправьте отдельными сообщениями.')


@router.callback_query(F.data.startswith('ytpl:'))
async def playlist_callback(callback: CallbackQuery):
    if not isinstance(callback.message, Message):
        await callback.answer('Это меню больше недоступно. Отправьте ссылку заново.', show_alert=True)
        return
    parts = callback.data.split(':', 3)
    if len(parts) < 3:
        await callback.answer('Кнопка недействительна.', show_alert=True)
        return
    token, action = parts[1:3]
    argument = parts[3] if len(parts) == 4 else ''
    lock = menu_lock(token)
    if lock.locked():
        await callback.answer('⏳ Предыдущее действие ещё выполняется.')
        return
    async with lock:
        try:
            menu = await get_menu(token)
            if not menu or menu['chat_id'] != callback.message.chat.id or menu['message_id'] != callback.message.message_id:
                await callback.answer('Меню устарело. Отправьте ссылку на плейлист заново.', show_alert=True)
                return
            if menu['owner_id'] != callback.from_user.id:
                await callback.answer('Это выбор другого пользователя. Отправьте свою ссылку на плейлист.', show_alert=True)
                return
            state = menu['state']
            if action == 'noop':
                await callback.answer('Перелистывайте список стрелками.')
                return
            if action == 'close':
                await callback.answer()
                await callback.message.edit_text('Выбор закрыт. Чтобы открыть список снова, отправьте ссылку на плейлист.')
                await delete_menu(token)
                return
            if action == 'page' and argument.isdecimal():
                state['page'] = int(argument)
            elif action == 'toggle' and argument.isdecimal() and 0 <= int(argument) < len(state['entries']):
                index = int(argument)
                if index in state['selected']:
                    state['selected'].remove(index)
                elif len(state['selected']) < MAX_SELECTION:
                    state['selected'].append(index)
                else:
                    await callback.answer(f'Выберите не больше {MAX_SELECTION} роликов за раз.', show_alert=True)
                    return
            elif action == 'clear':
                state['selected'] = []
            elif action == 'download' and argument in ('video', 'audio'):
                if not state['selected']:
                    await callback.answer('Сначала отметьте ролики в списке.')
                    return
                await callback.answer('Скачиваю выбранные ролики.')
                await download_selected(callback, token, state, argument == 'audio')
                return
            else:
                await callback.answer('Кнопка недействительна.', show_alert=True)
                return
            await callback.answer()
            await edit_menu(callback.message, token, state)
        except Exception as error:
            logger.exception('YouTube playlist action failed')
            await callback.message.answer(user_error(error, stage='processing'))


async def download_selected(callback, token, state, only_audio):
    from .download_video import process_single_url
    # Preserve the real requester's identity, rather than the menu bot's identity.
    request = callback.message.model_copy(update={'from_user': callback.from_user}).as_(callback.bot)
    selected = sorted(state['selected'])[:MAX_SELECTION]
    successes = 0
    try:
        await callback.message.edit_text('⏳ Скачиваю выбранные ролики по очереди…', reply_markup=None)
        for position, index in enumerate(selected, 1):
            entry = state['entries'][index]
            url = f"https://www.youtube.com/watch?v={entry['id']}"
            try:
                ok = await process_single_url(request, url, only_audio=only_audio,
                                              url_index=position, total_urls=len(selected))
            except Exception as error:
                logger.exception('Selected YouTube video failed')
                await request.answer(f"Ролик №{entry['number']}: {user_error(error)}")
                ok = False
            if ok:
                successes += 1
                state['selected'].remove(index)
                # Persist after each success; a restart never automatically repeats the batch.
                await save_menu(token, state)
    finally:
        await save_menu(token, state)
        await edit_menu(callback.message, token, state,
                        f'Готово: {successes} из {len(selected)}. Неудачные ролики оставлены выбранными.')
