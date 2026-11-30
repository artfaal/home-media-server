import asyncio
from contextlib import suppress
from html import escape
from math import inf, nextafter

from aiohttp import ClientError
from aiogram.exceptions import ClientDecodeError, TelegramAPIError, TelegramBadRequest, TelegramRetryAfter
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from .transmission import RpcRejected, RpcUnavailable


UPDATE_INTERVAL = 10
EDIT_TIMEOUT = 8
MAX_VISIBLE = 16
DOWNLOAD_STATUSES = (3, 4)
TELEGRAM_FAILURES = (TelegramAPIError, ClientDecodeError, ClientError, TimeoutError)
PROGRESS_LABEL = '📊 Прогресс'
REFRESH_LABEL = '🔄 Обновить'
BACK_TO_QUEUE_LABEL = '← К очереди'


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


def transfer_size(torrent):
    total, left = torrent.get('size_when_done'), torrent.get('left_until_done')
    if torrent['metadata_percent_complete'] != 1 or type(total) is not int or type(left) is not int:
        return ''
    if not 0 <= left <= total or total == 0:
        return ''
    for divisor, unit in ((10**9, 'ГБ'), (10**6, 'МБ'), (10**3, 'КБ'), (1, 'Б')):
        if total >= divisor:
            complete = (total - left) / divisor
            return f' · {complete:.1f} из {total / divisor:.1f} {unit}'.replace('.', ',')


def render_progress(torrents):
    active = sorted(
        (torrent for torrent in torrents if torrent['status'] in DOWNLOAD_STATUSES),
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
            icon, detail = '⏳', 'В очереди'
        elif torrent['metadata_percent_complete'] < 1:
            icon, detail = '🧲', 'Получает метаданные'
        elif rate <= 0:
            icon, detail = '⏳', 'Ожидает данных'
        else:
            icon = '⬇️'
            detail = speed_label(rate)
            if torrent['eta'] >= 0:
                detail += ' · ~' + eta_label(torrent['eta'])
        parts.append(f'{icon} {name}\n<code>{bar}</code>{transfer_size(torrent)}\n{detail}')
    remaining = len(active) - MAX_VISIBLE
    if remaining > 0:
        parts.append(f'Ещё активных загрузок: {remaining} · /queue')
    return '\n\n'.join(parts), True


def panel_view(text, active, context):
    if active:
        action = InlineKeyboardButton(text='⏹️ Остановить обновления', callback_data=f'progress:stop:{context}')
    else:
        text += '\n\nАвтообновление выключено.'
        action = InlineKeyboardButton(text=REFRESH_LABEL, callback_data=f'progress:refresh:{context}')
    buttons = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=BACK_TO_QUEUE_LABEL, callback_data=f'q:{context}'), action,
    ]])
    return text, buttons


class ProgressPanel:
    def __init__(self, rpc):
        self.rpc = rpc
        self.current = None
        self.task = None
        self.editing = asyncio.Lock()

    async def snapshot(self):
        try:
            torrents = await self.rpc.torrents()
        except (RpcRejected, RpcUnavailable):
            return 'Transmission временно недоступен.', True
        return render_progress(torrents)

    async def open(self, bot, chat_id, context='0'):
        await self.close()
        text, active = await self.snapshot()
        body, buttons = panel_view(text, active, context)
        message = await bot.send_message(chat_id, body, parse_mode='HTML', reply_markup=buttons)
        if active:
            self.current = (message, context, text)
            self.task = asyncio.create_task(self.watch(message, context, text))

    @staticmethod
    async def edit(message, text, active, context):
        body, buttons = panel_view(text, active, context)
        try:
            await asyncio.wait_for(
                message.edit_text(body, parse_mode='HTML', reply_markup=buttons), EDIT_TIMEOUT,
            )
        except TelegramBadRequest as exc:
            if 'message is not modified' not in exc.message.lower():
                raise

    async def refresh(self, message, context):
        text, _ = await self.snapshot()
        await self.edit(message, text, False, context)

    async def watch(self, message, context, last_text):
        delay = UPDATE_INTERVAL
        try:
            while True:
                await asyncio.sleep(delay)
                delay = UPDATE_INTERVAL
                text, active = await self.snapshot()
                if text != last_text:
                    try:
                        async with self.editing:
                            await self.edit(message, text, active, context)
                            self.current = (message, context, text)
                    except TelegramRetryAfter as exc:
                        delay = max(delay, exc.retry_after)
                        continue
                    except TelegramBadRequest:
                        return
                    except TELEGRAM_FAILURES:
                        continue
                    last_text = text
                if not active:
                    return
        finally:
            self.current = None
            self.task = None

    async def stop(self, message_id, *, mark_stopped=False):
        if self.current is None or self.current[0].message_id != message_id:
            return False
        # Wait for an in-flight Telegram edit before cancelling the watcher.
        async with self.editing:
            if self.current is None or self.current[0].message_id != message_id:
                return False
            message, context, text = self.current
            task = self.task
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
            self.current = None
            self.task = None
            if mark_stopped:
                with suppress(*TELEGRAM_FAILURES):
                    await self.edit(message, text, False, context)
            return True

    async def close(self):
        if self.current is not None:
            await self.stop(self.current[0].message_id, mark_stopped=True)
