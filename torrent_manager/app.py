import asyncio
import base64
import logging
import re
from contextlib import AsyncExitStack, asynccontextmanager
from io import BytesIO
from pathlib import Path

from aiogram import Dispatcher, F
from aiogram.enums import ChatType
from aiogram.filters import Command
from aiogram.types import BotCommand, BotCommandScopeChat, InlineKeyboardButton, InlineKeyboardMarkup, Message

from .progress import ProgressPanel, TELEGRAM_FAILURES
from .state import LABEL_PREFIX
from .storage import VolumeUnavailable, checked_directory, volume_for
from .transmission import RpcRejected, RpcUnavailable


LOG = logging.getLogger(__name__)
UNCERTAIN = 'Transmission не подтвердил действие. Повторите попытку.'
STATUS = (
    'На паузе', 'В очереди на проверку', 'Проверяется', 'В очереди на загрузку',
    'Загружается', 'В очереди на раздачу', 'Раздаётся',
)
TORRENT_LIMIT = 20 * 1024 * 1024
PAGE_SIZE = 8
START = BotCommand(command='start', description='Открыть главное меню')
QUEUE = BotCommand(command='queue', description='Показать очередь раздач')
PROGRESS = BotCommand(command='progress', description='Показать прогресс загрузок')


def keyboard(*rows):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=name, callback_data=data) for name, data in row]
        for row in rows
    ])


def status(torrent):
    value = torrent['status']
    return STATUS[value] if 0 <= value < len(STATUS) else f'Статус {value}'


def torrent_name(torrent):
    return torrent['name'][:300]


def download_complete(torrent):
    return (
        torrent['metadata_percent_complete'] == 1
        and torrent['percent_done'] == 1
        and torrent['left_until_done'] == 0
    )


class Manager:
    def __init__(self, config, rpc, state):
        self.config = config
        self.rpc = rpc
        self.state = state
        self.mutations = asyncio.Lock()
        self.destinations = {}
        for volume_key, name in (('stuff', 'Stuff'), ('cold', 'COLD')):
            volume = config.volumes[volume_key]
            self.destinations[f'{volume_key}-movies'] = (f'Фильмы · {name}', str(volume.movies))
            self.destinations[f'{volume_key}-series'] = (f'Сериалы · {name}', str(volume.series))

    @asynccontextmanager
    async def checked_write(self, directory, *, unfinished):
        incomplete = await self.rpc.incomplete_directory() if unfinished else None
        async with AsyncExitStack() as checked:
            for path in dict.fromkeys((directory, incomplete)):
                if path is None:
                    continue
                if not Path(path).is_absolute():
                    raise RpcUnavailable
                try:
                    volume = volume_for(path, self.config.volumes.values())
                except (OSError, RuntimeError) as exc:
                    raise VolumeUnavailable(path) from exc
                if volume is not None:
                    await checked.enter_async_context(checked_directory(volume, path))
            yield

    async def add(self, request_id, destination, bot):
        async with self.mutations:
            request = self.state.request(request_id)
            if request is None:
                return 'Заявка не найдена. Пришлите файл или magnet-ссылку ещё раз.'
            if request['torrent_hash'] is not None:
                torrent = await self.rpc.torrent(request['torrent_hash'])
                if torrent is None:
                    return 'Раздачи уже нет в очереди. Пришлите файл или ссылку ещё раз.'
                return self.add_result(torrent, added=False)

            label = LABEL_PREFIX + request_id
            if request['destination'] is not None:
                match = next((torrent for torrent in await self.rpc.torrents() if label in torrent['labels']), None)
                if match is not None:
                    self.state.confirm(request_id, match['hash_string'], added=True)
                    return self.add_result(match, added=True)
                if request['destination'] != destination:
                    name = self.destinations[request['destination']][0]
                    return f'Первую попытку Transmission не подтвердил. Для повтора нажмите «{name}».'

            _, directory = self.destinations[destination]
            if request['kind'] == 'file':
                try:
                    downloaded = await bot.download(request['source'], destination=BytesIO(), timeout=20)
                except TELEGRAM_FAILURES:
                    return 'Telegram не передал файл. Повторите попытку.'
                source = {'metainfo': base64.b64encode(downloaded.getvalue()).decode('ascii')}
            else:
                source = {'filename': request['source']}

            async with self.checked_write(directory, unfinished=True):
                self.state.submitted(request_id, destination)
                try:
                    result = await self.rpc.call('torrent_add', **source, download_dir=directory, labels=[label])
                except RpcRejected:
                    return 'Transmission отклонил раздачу. Проверьте файл или ссылку.'

            added = 'torrent_added' in result
            entry = result.get('torrent_added') if added else result.get('torrent_duplicate')
            if not isinstance(entry, dict) or not entry.get('hash_string'):
                raise RpcUnavailable
            torrent_hash = entry['hash_string']
            if added:
                self.state.confirm(request_id, torrent_hash, added=True)
            torrent = await self.rpc.torrent(torrent_hash)
            if torrent is None:
                raise RpcUnavailable
            if not added:
                added = label in torrent['labels']
                self.state.confirm(request_id, torrent_hash, added=added)
            return self.add_result(torrent, added)

    @staticmethod
    def add_result(torrent, added):
        prefix = 'Добавлено' if added else 'Уже в очереди'
        return f'{prefix}\n{torrent_name(torrent)}\nПапка: {torrent["download_dir"]}'

    async def change(self, torrent_hash, start):
        async with self.mutations:
            torrent = await self.rpc.torrent(torrent_hash)
            if torrent is None:
                return 'Раздачи уже нет в очереди.'
            if start != (torrent['status'] != 0):
                if start:
                    async with self.checked_write(torrent['download_dir'], unfinished=not download_complete(torrent)):
                        await self.rpc.call('torrent_start', ids=[torrent_hash])
                else:
                    await self.rpc.call('torrent_stop', ids=[torrent_hash])

                # Transmission may apply the command after acknowledging the RPC.
                for delay in (0, 0.15, 0.35, 0.75):
                    await asyncio.sleep(delay)
                    torrent = await self.rpc.torrent(torrent_hash)
                    if torrent is None:
                        raise RpcUnavailable
                    if start == (torrent['status'] != 0):
                        break
                else:
                    raise RpcUnavailable
            return f'{status(torrent)}\n{torrent_name(torrent)}\nПапка: {torrent["download_dir"]}'

    async def notifications(self, bot):
        tracking = self.state.tracking()
        if not tracking:
            return
        for torrent in await self.rpc.torrents():
            tracked = next((tracking[label] for label in torrent['labels'] if label in tracking), None)
            if tracked is None:
                continue
            request_id = tracked['id']
            if tracked['torrent_hash'] is None:
                self.state.confirm(request_id, torrent['hash_string'], added=True)
            elif torrent['hash_string'] != tracked['torrent_hash']:
                continue

            events = []
            if torrent['error']:
                detail = torrent['error_string'] or f'код {torrent["error"]}'
                events.append((f'error:{torrent["error"]}:{detail}', f'Ошибка: {detail[:500]}'))
            if download_complete(torrent):
                events.append(('done', 'Готово'))

            for event, prefix in events:
                if self.state.was_delivered(request_id, event):
                    continue
                await bot.send_message(
                    self.config.owner_id,
                    f'{prefix}\n{torrent_name(torrent)}\nПапка: {torrent["download_dir"]}',
                )
                self.state.delivered(request_id, event)

    async def monitor(self, bot, stop):
        while not stop.is_set():
            try:
                await self.notifications(bot)
            except (RpcRejected, RpcUnavailable):
                LOG.warning('Не удалось опросить Transmission')
            except TELEGRAM_FAILURES:
                LOG.warning('Telegram не подтвердил доставку уведомления')
            try:
                await asyncio.wait_for(stop.wait(), self.config.poll_interval)
            except TimeoutError:
                pass


def create_dispatcher(manager):
    dispatcher = Dispatcher(disable_fsm=True)
    progress = ProgressPanel(manager.rpc)
    dispatcher.shutdown.register(progress.close)

    @dispatcher.startup.register
    async def register_commands(bot):
        try:
            await bot.set_my_commands(
                [START, QUEUE, PROGRESS], scope=BotCommandScopeChat(chat_id=manager.config.owner_id),
            )
        except TELEGRAM_FAILURES:
            LOG.warning('Не удалось обновить меню команд Telegram')

    def is_owner(event):
        message = event if isinstance(event, Message) else event.message
        return (
            isinstance(message, Message)
            and message.chat.type == ChatType.PRIVATE
            and message.chat.id == manager.config.owner_id
            and event.from_user is not None
            and event.from_user.id == manager.config.owner_id
        )

    dispatcher.message.filter(is_owner)
    dispatcher.callback_query.filter(is_owner)

    async def queue(page):
        torrents = sorted(
            await manager.rpc.torrents(),
            key=lambda item: (item['added_date'], item['id']),
            reverse=True,
        )
        if not torrents:
            return 'Очередь пуста.', keyboard([('Прогресс', 'progress:open'), ('Обновить', 'q:0')])
        pages = (len(torrents) + PAGE_SIZE - 1) // PAGE_SIZE
        page = min(page, pages - 1)
        rows = []
        for torrent in torrents[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]:
            rows.append([(torrent_name(torrent)[:38], f't:{torrent["hash_string"]}:{page}')])

        nav = []
        if page > 0:
            nav.append(('←', f'q:{page - 1}'))
        nav.append(('Обновить', f'q:{page}'))
        if page + 1 < pages:
            nav.append(('→', f'q:{page + 1}'))
        rows.extend([nav, [('Прогресс', 'progress:open')]])
        return f'Очередь: {len(torrents)} · {page + 1}/{pages}', keyboard(*rows)

    @dispatcher.message(Command(START.command))
    async def start(message):
        await message.answer(
            'Пришлите .torrent или magnet-ссылку и выберите папку.',
            reply_markup=keyboard([('Очередь', 'q:0')]),
        )

    @dispatcher.message(Command(QUEUE.command))
    async def show_queue(message):
        try:
            text, buttons = await queue(0)
        except (RpcRejected, RpcUnavailable):
            await message.answer('Очередь Transmission сейчас недоступна.')
        else:
            await message.answer(text, reply_markup=buttons)

    @dispatcher.message(Command(PROGRESS.command))
    async def show_progress(message, bot):
        await progress.open(bot, message.chat.id)

    @dispatcher.callback_query(F.data == 'progress:open')
    async def open_progress(callback, bot):
        await callback.answer()
        await progress.open(bot, callback.message.chat.id)

    @dispatcher.callback_query(F.data == 'progress:stop')
    async def stop_progress(callback):
        stopped = await progress.stop(callback.message.message_id)
        await callback.answer('Обновления остановлены' if stopped else 'Панель уже не обновляется')

    async def offer(message, kind, source):
        request_id = manager.state.draft(message.message_id, kind, source)
        rows = [[(name, f'add:{request_id}:{key}')] for key, (name, _) in manager.destinations.items()]
        await message.reply('Куда сохранить раздачу?', reply_markup=keyboard(*rows))

    @dispatcher.message(F.document)
    async def document(message):
        file = message.document
        if not (file.file_name or '').lower().endswith('.torrent'):
            await message.answer('Пришлите файл с расширением .torrent.')
            return
        if file.file_size is not None and file.file_size > TORRENT_LIMIT:
            await message.answer('Telegram позволяет боту скачать файл размером до 20 МБ.')
            return
        await offer(message, 'file', file.file_id)

    @dispatcher.message(F.text)
    async def magnet(message):
        text = message.text.strip()
        if re.fullmatch(r'magnet:\?\S+', text):
            await offer(message, 'magnet', text)
        else:
            await message.answer('Пришлите .torrent или magnet-ссылку. Очередь открывается через /queue.')

    @dispatcher.callback_query(F.data.regexp(r'add:[a-f0-9]{32}:(?:stuff|cold)-(?:movies|series)$'))
    async def add(callback, bot):
        await callback.answer()
        _, request_id, destination = callback.data.split(':')
        try:
            text = await manager.add(request_id, destination, bot)
        except VolumeUnavailable as exc:
            text = f'Том или папка недоступны.\n{exc}'
        except (RpcRejected, RpcUnavailable):
            text = UNCERTAIN
        await callback.message.answer(text)

    @dispatcher.callback_query(F.data.regexp(r'q:[0-9]{1,8}$'))
    async def queue_page(callback):
        try:
            text, buttons = await queue(int(callback.data.split(':')[1]))
        except (RpcRejected, RpcUnavailable):
            await callback.answer('Очередь Transmission сейчас недоступна.', show_alert=True)
            return
        if callback.message.text != text or callback.message.reply_markup != buttons:
            await callback.message.edit_text(text, reply_markup=buttons)
        await callback.answer()

    @dispatcher.callback_query(F.data.regexp(r't:[a-f0-9]{40}:[0-9]{1,8}$'))
    async def card(callback):
        _, torrent_hash, page = callback.data.split(':')
        try:
            torrent = await manager.rpc.torrent(torrent_hash)
        except (RpcRejected, RpcUnavailable):
            await callback.answer('Transmission сейчас недоступен.', show_alert=True)
            return
        if torrent is None:
            await callback.answer('Раздачи уже нет в очереди.', show_alert=True)
            return

        text = (
            f'{torrent_name(torrent)}\n{status(torrent)} · {torrent["percent_done"]:.0%}\n'
            f'Папка: {torrent["download_dir"]}'
        )
        if torrent['error']:
            detail = torrent['error_string'] or f'код {torrent["error"]}'
            text += f'\nОшибка: {detail[:500]}'
        action = ('Пауза', f'pause:{torrent_hash}') if torrent['status'] != 0 else (
            'Продолжить', f'resume:{torrent_hash}'
        )
        await callback.message.edit_text(text, reply_markup=keyboard([action], [('К очереди', f'q:{page}')]))
        await callback.answer()

    @dispatcher.callback_query(F.data.regexp(r'(?:pause|resume):[a-f0-9]{40}$'))
    async def change(callback):
        await callback.answer()
        action, torrent_hash = callback.data.split(':')
        try:
            text = await manager.change(torrent_hash, start=(action == 'resume'))
        except VolumeUnavailable as exc:
            text = f'Том или папка недоступны.\n{exc}'
        except (RpcRejected, RpcUnavailable):
            text = UNCERTAIN
        await callback.message.answer(
            text, reply_markup=keyboard([('Открыть раздачу', f't:{torrent_hash}:0')]),
        )

    return dispatcher
