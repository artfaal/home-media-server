import asyncio
import base64
import logging
import re
from contextlib import AsyncExitStack, asynccontextmanager, suppress
from io import BytesIO
from pathlib import Path
from secrets import token_hex
from time import monotonic
from urllib.parse import parse_qs

from aiogram import Dispatcher, F
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import BotCommand, BotCommandScopeChat, InlineKeyboardButton, InlineKeyboardMarkup, Message

from .deletion import TorrentIdentity, delete_torrent
from .progress import (
    BACK_TO_QUEUE_LABEL, DOWNLOAD_STATUSES, PROGRESS_LABEL, REFRESH_LABEL, TELEGRAM_FAILURES, ProgressPanel,
)
from .state import LABEL_PREFIX
from .storage import VolumeUnavailable, checked_directory, volume_for
from .transmission import RpcRejected, RpcUnavailable


LOG = logging.getLogger(__name__)
UNCERTAIN = 'Transmission не подтвердил действие. Повторите попытку.'
ADD_UNKNOWN = 'Пока неизвестно, добавилась ли раздача в Transmission.'
STATUS = (
    'На паузе', 'В очереди на проверку', 'Проверяется', 'В очереди на загрузку',
    'Загружается', 'В очереди на раздачу', 'Раздаётся',
)
TORRENT_LIMIT = 20 * 1024 * 1024
PAGE_SIZE = 8
CONFIRMATION_TTL = 300
CONFIRMATION_LIMIT = 32
QUEUE_CONTEXT = r'[0-9]{1,8}(?::d)?'
MAGNET_LINK = re.compile(r'(?<!\w)magnet:\?(?:(?![,;]magnet:\?)[^\s<>"\x60\u200b])+', re.IGNORECASE)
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


def display_line(text, limit):
    return ''.join(char if char.isprintable() else ' ' for char in text[:limit])


def card_link(torrent):
    return ('Открыть раздачу', f't:{torrent["hash_string"]}:0')


async def edit_message(message, text, buttons, *, force=False):
    if force or message.text != text or message.reply_markup != buttons:
        try:
            await message.edit_text(text, reply_markup=buttons)
        except TelegramBadRequest as exc:
            if 'message is not modified' not in exc.message.lower():
                raise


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

    def folder_buttons(self, request_id):
        folders = [(name, f'add:{request_id}:{key}') for key, (name, _) in self.destinations.items()]
        return keyboard(folders[:2], folders[2:])

    def add_problem(self, request_id, text):
        request = self.state.request(request_id)
        destination = request['destination']
        if destination is None:
            return text, self.folder_buttons(request_id)
        check = [('Проверить добавление', f'check:{request_id}')]
        if request['torrent_hash'] is not None:
            return text, keyboard(check)
        name, _ = self.destinations[destination]
        return f'{text}\nПапка первой попытки: {name}', keyboard(
            check, [('Повторить добавление', f'retry:{request_id}')],
        )

    async def add(self, request_id, destination, bot, *, retry=False):
        async with self.mutations:
            request = self.state.request(request_id)
            if request is None:
                return 'Заявка не найдена. Пришлите файл или magnet-ссылку ещё раз.', None
            try:
                return await self.resolve_add(request, destination, bot, retry=retry)
            except VolumeUnavailable as exc:
                advice = 'Выберите другую папку.' if request['destination'] is None else ADD_UNKNOWN
                text = f'Том или папка недоступны.\n{exc}\n{advice}'
            except TELEGRAM_FAILURES:
                text = 'Telegram не передал файл. Повторите попытку.'
            except (RpcRejected, RpcUnavailable):
                request = self.state.request(request_id)
                if request['torrent_hash'] is not None:
                    text = 'Не удалось прочитать раздачу в Transmission.'
                elif request['destination'] is not None:
                    text = ADD_UNKNOWN
                else:
                    text = 'Transmission сейчас недоступен. Добавление ещё не отправлено.'
            return self.add_problem(request_id, text)

    async def resolve_add(self, request, destination, bot, *, retry):
        request_id = request['id']
        if request['torrent_hash'] is not None:
            torrent = await self.rpc.torrent(request['torrent_hash'])
            if torrent is None:
                return 'Раздачи уже нет в очереди. Пришлите файл или ссылку ещё раз.', None
            return self.add_result(torrent, added=request['added'])

        label = LABEL_PREFIX + request_id
        if request['destination'] is not None:
            match = next((torrent for torrent in await self.rpc.torrents() if label in torrent['labels']), None)
            if match is not None:
                self.state.confirm(request_id, match['hash_string'], added=True)
                return self.add_result(match, added=True)
            if not retry:
                return self.add_problem(request_id, ADD_UNKNOWN)
            destination = request['destination']
        if destination is None:
            return self.add_problem(request_id, 'Добавление ещё не отправлено. Выберите папку.')

        _, directory = self.destinations[destination]
        if request['kind'] == 'file':
            downloaded = await bot.download(request['source'], destination=BytesIO(), timeout=20)
            source = {'metainfo': base64.b64encode(downloaded.getvalue()).decode('ascii')}
        else:
            source = {'filename': request['source']}

        async with self.checked_write(directory, unfinished=True):
            self.state.submitted(request_id, destination)
            try:
                result = await self.rpc.call('torrent_add', **source, download_dir=directory, labels=[label])
            except RpcRejected:
                return self.add_problem(request_id, 'Transmission отклонил раздачу. Проверьте файл или ссылку.')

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

    def add_result(self, torrent, added):
        prefix = 'Добавлено' if added else 'Уже в очереди'
        directory = torrent['download_dir']
        folder = next((name for name, path in self.destinations.values() if Path(path) == Path(directory)), None)
        name = torrent_name(torrent)
        summary = f'{prefix} · {folder}\n{name}' if folder else f'{prefix}\n{name}\nПапка: {directory}'
        return summary, keyboard(
            [card_link(torrent), (PROGRESS_LABEL, 'progress:open')],
        )

    async def change(self, torrent_hash, start):
        async with self.mutations:
            torrent = await self.rpc.torrent(torrent_hash)
            if torrent is None:
                return None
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
            return torrent

    async def delete(self, identity):
        async with self.mutations:
            return await delete_torrent(self.rpc, self.config.volumes.values(), identity)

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
                    reply_markup=keyboard([card_link(torrent)]),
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
    confirmations = {}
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

    async def queue(context):
        page_text, _, filter_key = context.partition(':')
        suffix = ':d' if filter_key else ''
        try:
            entries = await manager.rpc.torrents()
        except (RpcRejected, RpcUnavailable):
            return 'Очередь Transmission сейчас недоступна.', keyboard(
                [('Проверить снова', f'q:{context}')],
            )
        torrents = sorted(
            (torrent for torrent in entries
             if not filter_key or torrent['status'] in DOWNLOAD_STATUSES),
            key=lambda item: (item['added_date'], item['id']),
            reverse=True,
        )
        pages = max(1, (len(torrents) + PAGE_SIZE - 1) // PAGE_SIZE)
        page = min(int(page_text), pages - 1)
        context = f'{page}{suffix}'
        rows = []
        for torrent in torrents[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]:
            title = torrent_name(torrent)[:38]
            if torrent['status'] in DOWNLOAD_STATUSES:
                title += f' · {torrent["percent_done"]:.0%}'
            rows.append([(title, f't:{torrent["hash_string"]}:{context}')])

        nav = []
        if page > 0:
            nav.append(('←', f'q:{page - 1}{suffix}'))
        nav.append((REFRESH_LABEL, f'q:{context}'))
        if page + 1 < pages:
            nav.append(('→', f'q:{page + 1}{suffix}'))
        rows.extend([[('Все', 'q:0'), ('Загрузки', 'q:0:d')], nav, [(PROGRESS_LABEL, f'progress:open:{context}')]])
        if not torrents:
            title = 'Сейчас нет активных загрузок.' if filter_key else 'Очередь пуста.'
        else:
            name = 'Загрузки' if filter_key else 'Очередь'
            title = f'{name}: {len(torrents)} · {page + 1}/{pages}'
        return title, keyboard(*rows)

    @dispatcher.message(Command(START.command))
    async def start(message):
        await message.answer(
            'Пришлите .torrent или magnet-ссылку и выберите папку.',
            reply_markup=keyboard([('Очередь', 'q:0')]),
        )

    @dispatcher.message(Command(QUEUE.command))
    async def show_queue(message):
        text, buttons = await queue('0')
        await message.answer(text, reply_markup=buttons)

    @dispatcher.message(Command(PROGRESS.command))
    async def show_progress(message, bot):
        await progress.open(bot, message.chat.id)

    @dispatcher.callback_query(F.data.regexp(rf'progress:(?:open|stop|refresh)(?::{QUEUE_CONTEXT})?$'))
    async def progress_action(callback, bot):
        action, _, context = callback.data.removeprefix('progress:').partition(':')
        if action == 'stop':
            stopped = await progress.stop(callback.message.message_id, mark_stopped=True)
            await callback.answer('Обновления остановлены' if stopped else 'Панель уже не обновляется')
            markup = callback.message.reply_markup
            if not stopped and markup is not None and any(
                button.callback_data == callback.data for row in markup.inline_keyboard for button in row
            ):
                with suppress(*TELEGRAM_FAILURES):
                    await progress.refresh(callback.message, context or '0')
            return
        await callback.answer()
        if action == 'open':
            await progress.open(bot, callback.message.chat.id, context or '0')
        else:
            await progress.refresh(callback.message, context or '0')

    async def offer(message, kind, source, name):
        request_id = manager.state.draft(message.message_id, kind, source)
        name = ' '.join(name.split())[:300]
        title = f'{name}\nКуда сохранить раздачу?' if name else 'Куда сохранить раздачу?'
        await message.reply(title, reply_markup=manager.folder_buttons(request_id))

    async def offer_magnet(message):
        text = (message.text or message.caption or '').strip()
        links = []
        for match in MAGNET_LINK.finditer(text):
            token = match.group()
            if token != text:
                token = token.rstrip('.,;!?…')
                closing = token[-1:]
                opening = {')': '(', ']': '[', '}': '{', '»': '«', '”': '“', '’': '‘'}.get(closing)
                if opening and token.count(closing) > token.count(opening):
                    token = token[:-1]
            link = 'magnet:' + token[len('magnet:'):]
            if link not in links:
                links.append(link)
        if not links:
            return False
        if len(links) > 1:
            await message.answer('Нашёл несколько magnet-ссылок. Пришлите нужную отдельно.')
        else:
            link = links[0]
            name = parse_qs(link.partition('?')[2]).get('dn', [''])[0]
            await offer(message, 'magnet', link, name)
        return True

    @dispatcher.message(F.document)
    async def document(message):
        file = message.document
        if not (file.file_name or '').lower().endswith('.torrent'):
            if not await offer_magnet(message):
                await message.answer('Пришлите файл с расширением .torrent или magnet-ссылку.')
            return
        if file.file_size is not None and file.file_size > TORRENT_LIMIT:
            if not await offer_magnet(message):
                await message.answer('Файл больше 20 МБ. Пришлите magnet-ссылку.')
            return
        await offer(message, 'file', file.file_id, file.file_name[:-len('.torrent')])

    @dispatcher.message(F.text | F.caption)
    async def magnet(message):
        if not await offer_magnet(message):
            await message.answer('Пришлите .torrent или magnet-ссылку. Очередь открывается через /queue.')

    @dispatcher.callback_query(F.data.regexp(
        r'(?:add:[a-f0-9]{32}:(?:stuff|cold)-(?:movies|series)|(?:check|retry):[a-f0-9]{32})$',
    ))
    async def add(callback, bot):
        await callback.answer()
        action, _, add_context = callback.data.partition(':')
        request_id, _, destination = add_context.partition(':')
        request = manager.state.request(request_id)
        target = None
        if request is not None and request['torrent_hash'] is None:
            if action == 'add' and request['destination'] is None:
                target = destination
            elif action == 'retry':
                target = request['destination']
        if target in manager.destinations:
            folder, _ = manager.destinations[target]
            with suppress(*TELEGRAM_FAILURES):
                await asyncio.wait_for(edit_message(callback.message, f'Добавляю в {folder}…', None), 3)
        text, buttons = await manager.add(request_id, destination or None, bot, retry=action == 'retry')
        await edit_message(callback.message, text, buttons, force=target in manager.destinations)

    @dispatcher.callback_query(F.data.regexp(rf'q:{QUEUE_CONTEXT}$'))
    async def queue_page(callback):
        confirmations.pop(callback.message.message_id, None)
        text, buttons = await queue(callback.data.removeprefix('q:'))
        await progress.stop(callback.message.message_id)
        await edit_message(callback.message, text, buttons)
        await callback.answer()

    async def show_card(callback, torrent, context):
        text = (
            f'{torrent_name(torrent)}\n{status(torrent)} · {torrent["percent_done"]:.0%}\n'
            f'Папка: {torrent["download_dir"]}'
        )
        if torrent['error']:
            detail = torrent['error_string'] or f'код {torrent["error"]}'
            text += f'\nОшибка: {detail[:500]}'
        torrent_hash = torrent['hash_string']
        action = ('⏸️ Пауза', f'pause:{torrent_hash}:{context}') if torrent['status'] != 0 else (
            '▶️ Продолжить', f'resume:{torrent_hash}:{context}')
        delete = ('🗑️ Удалить', f'delete:{torrent_hash}:{context}')
        await edit_message(callback.message, text, keyboard([action, delete], [(BACK_TO_QUEUE_LABEL, f'q:{context}')]))

    @dispatcher.callback_query(F.data.regexp(rf'(?:t|pause|resume):[a-f0-9]{{40}}(?::{QUEUE_CONTEXT})?$'))
    async def card(callback):
        confirmations.pop(callback.message.message_id, None)
        action, _, torrent_context = callback.data.partition(':')
        torrent_hash, _, context = torrent_context.partition(':')
        try:
            if action == 't':
                torrent = await manager.rpc.torrent(torrent_hash)
            else:
                torrent = await manager.change(torrent_hash, start=(action == 'resume'))
        except VolumeUnavailable as exc:
            text = f'Том или папка недоступны.\n{exc}'
        except (RpcRejected, RpcUnavailable):
            text = 'Transmission сейчас недоступен.' if action == 't' else UNCERTAIN
        else:
            if torrent is not None:
                await show_card(callback, torrent, context or '0')
                await callback.answer()
                return
            text = 'Раздачи уже нет в очереди.'
        await callback.answer(text[:200], show_alert=True)

    @dispatcher.callback_query(F.data.regexp(rf'^delete:[a-f0-9]{{40}}:{QUEUE_CONTEXT}\Z'))
    async def offer_deletion(callback):
        message = callback.message
        confirmations.pop(message.message_id, None)
        torrent_hash, _, context = callback.data.removeprefix('delete:').partition(':')
        try:
            entries = await manager.rpc.file_torrents(torrent_hash)
        except (RpcRejected, RpcUnavailable):
            await callback.answer('Transmission сейчас недоступен.', show_alert=True)
            return
        if not entries:
            await callback.answer('Раздачи уже нет в очереди.', show_alert=True)
            return

        identity = TorrentIdentity.from_torrent(entries[0])
        nonce = token_hex(8)
        if len(confirmations) >= CONFIRMATION_LIMIT:
            confirmations.pop(next(iter(confirmations)))
        confirmations[message.message_id] = (nonce, monotonic() + CONFIRMATION_TTL, identity, context)
        await edit_message(message, (
            f'Удалить раздачу «{display_line(identity.name, 300)}»?\n'
            f'Папка: {display_line(identity.directory, 1200)}\n'
            'Файлы раздачи будут перемещены в Корзину macOS.'
        ), keyboard([('Удалить раздачу и файлы', f'trash:{nonce}')], [('Отмена', f'cancel-trash:{nonce}')]))
        await callback.answer()

    @dispatcher.callback_query(F.data.regexp(r'^(?:trash|cancel-trash):[a-f0-9]{16}\Z'))
    async def confirm_deletion(callback):
        message = callback.message
        action, _, nonce = callback.data.partition(':')
        pending = confirmations.get(message.message_id)
        markup = message.reply_markup
        button_present = markup is not None and any(
            button.callback_data == callback.data for row in markup.inline_keyboard for button in row
        )
        if pending is None or pending[0] != nonce or not button_present:
            await callback.answer('Подтверждение уже недействительно.', show_alert=True)
            return
        _, expires, identity, context = confirmations.pop(message.message_id)
        if expires <= monotonic():
            await callback.answer('Подтверждение истекло. Откройте карточку заново.', show_alert=True)
            await edit_message(message, 'Подтверждение истекло.', keyboard(
                [('Открыть раздачу', f't:{identity.torrent_hash}:{context}')], [(BACK_TO_QUEUE_LABEL, f'q:{context}')],
            ))
            return

        with suppress(*TELEGRAM_FAILURES):
            await callback.answer()
        back = [(BACK_TO_QUEUE_LABEL, f'q:{context}')]
        if action == 'cancel-trash':
            try:
                torrent = await manager.rpc.torrent(identity.torrent_hash)
            except (RpcRejected, RpcUnavailable):
                torrent = None
            if torrent is not None:
                await show_card(callback, torrent, context)
                return
            text = 'Удаление отменено.'
        else:
            with suppress(*TELEGRAM_FAILURES):
                await asyncio.wait_for(edit_message(message, 'Проверяю раздачу и файлы…', None), 3)
            text = await manager.delete(identity)
        await edit_message(message, text, keyboard(back), force=True)

    return dispatcher
