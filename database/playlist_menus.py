"""Playlist menus survive restarts in the existing application database."""
import json
import secrets
import time
import aiosqlite
from config.settings import DB_PATH

MENU_TTL = 24 * 60 * 60


async def _connect():
    conn = await aiosqlite.connect(DB_PATH)
    try:
        await conn.execute('''CREATE TABLE IF NOT EXISTS youtube_playlist_menus (
            token TEXT PRIMARY KEY, owner_id INTEGER NOT NULL, chat_id INTEGER NOT NULL,
            message_id INTEGER NOT NULL, expires REAL NOT NULL, state TEXT NOT NULL
        )''')
        return conn
    except BaseException:
        await conn.close()
        raise


async def create_menu(owner_id, chat_id, message_id, state):
    token = secrets.token_hex(8)
    conn = await _connect()
    try:
        await conn.execute('DELETE FROM youtube_playlist_menus WHERE expires < ?', (time.time(),))
        await conn.execute('INSERT INTO youtube_playlist_menus VALUES (?, ?, ?, ?, ?, ?)',
                           (token, owner_id, chat_id, message_id, time.time() + MENU_TTL, json.dumps(state, ensure_ascii=False)))
        await conn.commit()
        return token
    finally:
        await conn.close()


async def get_menu(token):
    conn = await _connect()
    try:
        async with conn.execute('SELECT owner_id, chat_id, message_id, state FROM youtube_playlist_menus WHERE token = ? AND expires > ?',
                                (token, time.time())) as cursor:
            row = await cursor.fetchone()
        if not row:
            return None
        return {'owner_id': row[0], 'chat_id': row[1], 'message_id': row[2], 'state': json.loads(row[3])}
    finally:
        await conn.close()


async def save_menu(token, state):
    conn = await _connect()
    try:
        await conn.execute('UPDATE youtube_playlist_menus SET state = ? WHERE token = ?',
                           (json.dumps(state, ensure_ascii=False), token))
        await conn.commit()
    finally:
        await conn.close()


async def delete_menu(token):
    conn = await _connect()
    try:
        await conn.execute('DELETE FROM youtube_playlist_menus WHERE token = ?', (token,))
        await conn.commit()
    finally:
        await conn.close()
