import asyncio
from contextlib import suppress
from html import escape
from math import inf, nextafter

from aiohttp import ClientError
from aiogram.exceptions import ClientDecodeError, TelegramAPIError, TelegramBadRequest, TelegramRetryAfter
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from .transmission import RpcRejected, RpcUnavailable


UPDATE_INTERVAL = 10
MAX_VISIBLE = 16
STOP_KEYBOARD = InlineKeyboardMarkup(inline_keyboard=[[
    InlineKeyboardButton(text='Остановить обновления', callback_data='progress:stop'),
]])
TELEGRAM_FAILURES = (TelegramAPIError, ClientDecodeError, ClientError, TimeoutError)


def progress_bar(fraction):
    fraction = max(0, min(fraction, 1))
    full, partial = divmod(int(nextafter(fraction * 80, inf)), 8)
    middle = '▏▎▍▌▋▊▉'[partial - 1] if partial else ''
    percent = int(nextafter(fraction * 100, inf))
    return '█' * full + middle + '░' * (10 - full - len(middle)) + f' {percent}%'


def speed_label(rate):
    if rate >= 1_000_000:
        return f'{rate / 1_000_000:.1f} МБ/с'.replace('.', ',')
    if rate >= 1000:
        return f'{rate / 1000:.0f} КБ/с'
    return f'{rate} Б/с'


def eta_label(seconds):
    hours, rest = divmod(seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    if hours:
        return f'{hours} ч {minutes} мин'
    if minutes:
        return f'{minutes} мин {seconds} с'
    return f'{seconds} с'


def render_progress(torrents):
    active = sorted(
        (torrent for torrent in torrents if torrent['status'] in (3, 4)),
        key=lambda torrent: (torrent['added_date'], torrent['id']),
        reverse=True,
    )
    if not active:
        return 'Сейчас нет активных загрузок.', False

    total_rate = sum(torrent['rate_download'] for torrent in active)
    parts = [f'<b>Активные загрузки · {len(active)}</b>\n↓ {speed_label(total_rate)}']
    for torrent in active[:MAX_VISIBLE]:
        name = escape(' '.join(torrent['name'].split())[:86])
        bar = progress_bar(torrent['percent_done'])
        rate = torrent['rate_download']
        if torrent['status'] == 3:
            detail = 'В очереди'
        elif torrent['metadata_percent_complete'] < 1:
            detail = 'Получает метаданные'
        elif rate <= 0:
            detail = 'Ожидает данных'
        else:
            detail = speed_label(rate)
            if torrent['eta'] >= 0:
                detail += ' · ~' + eta_label(torrent['eta'])
        parts.append(f'{name}\n<code>{bar}</code>\n{detail}')
    remaining = len(active) - MAX_VISIBLE
    if remaining > 0:
        parts.append(f'Ещё активных загрузок: {remaining} · /queue')
    return '\n\n'.join(parts), True


class ProgressPanel:
    def __init__(self, rpc):
        self.rpc = rpc
        self.message = None
        self.task = None

    async def snapshot(self):
        try:
            torrents = await self.rpc.torrents()
        except (RpcRejected, RpcUnavailable):
            return 'Transmission временно недоступен. Попробую обновить позже.', True
        return render_progress(torrents)

    async def open(self, bot, chat_id):
        previous = self.message
        await self.close()
        if previous is not None:
            with suppress(*TELEGRAM_FAILURES):
                await previous.edit_reply_markup(reply_markup=None)
        text, active = await self.snapshot()
        message = await bot.send_message(
            chat_id, text, parse_mode='HTML', reply_markup=STOP_KEYBOARD if active else None,
        )
        if active:
            self.message = message
            self.task = asyncio.create_task(self.watch(message, text))

    async def watch(self, message, last_text):
        delay = UPDATE_INTERVAL
        try:
            while True:
                await asyncio.sleep(delay)
                delay = UPDATE_INTERVAL
                text, active = await self.snapshot()
                if text != last_text:
                    try:
                        await message.edit_text(
                            text, parse_mode='HTML', reply_markup=STOP_KEYBOARD if active else None,
                        )
                    except TelegramRetryAfter as exc:
                        delay = max(delay, exc.retry_after)
                        continue
                    except TelegramBadRequest as exc:
                        if 'message is not modified' not in exc.message.lower():
                            return
                    except TELEGRAM_FAILURES:
                        continue
                    last_text = text
                if not active:
                    return
        finally:
            self.message = None

    async def stop(self, message_id):
        if self.message is None or self.message.message_id != message_id:
            return False
        message = self.message
        await self.close()
        with suppress(*TELEGRAM_FAILURES):
            await message.edit_reply_markup(reply_markup=None)
        return True

    async def close(self):
        if self.task is not None:
            self.task.cancel()
            with suppress(asyncio.CancelledError):
                await self.task
            self.task = None
        self.message = None
