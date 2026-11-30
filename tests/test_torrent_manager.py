import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.methods import EditMessageText
from aiogram.types import Update

from torrent_manager.app import Manager, create_dispatcher
from torrent_manager.state import LABEL_PREFIX, State


OWNER = 1234
OTHER = 2345


class RecordingSession(BaseSession):
    def __init__(self):
        super().__init__()
        self.sent = []

    async def close(self):
        pass

    async def make_request(self, bot, method, timeout=None):
        self.sent.append(method)
        return True

    async def stream_content(self, *args, **kwargs):
        raise AssertionError('unexpected Telegram file download')
        yield


def user(user_id):
    return {'id': user_id, 'is_bot': False, 'first_name': 'Test'}


def message(chat_id, chat_type, author, text=None):
    return {
        'message_id': 10, 'date': 1780000000,
        'chat': {'id': chat_id, 'type': chat_type}, 'from': user(author), 'text': text,
    }


class OwnerAccessTest(unittest.IsolatedAsyncioTestCase):
    async def test_only_owner_private_chat_can_read_or_act(self):
        manager = SimpleNamespace(
            config=SimpleNamespace(owner_id=OWNER),
            rpc=SimpleNamespace(torrents=AsyncMock(return_value=[])),
            state=SimpleNamespace(draft=Mock()),
            add=AsyncMock(),
            change=AsyncMock(),
        )
        session = RecordingSession()
        bot = Bot('123456:token-used-only-by-recording-session', session=session)
        dispatcher = create_dispatcher(manager)
        self.addAsyncCleanup(bot.session.close)

        async def feed(**event):
            await dispatcher.feed_update(bot, Update.model_validate({'update_id': 1, **event}))

        for chat_id, chat_type, author in (
            (OTHER, 'private', OTHER),
            (-123456, 'group', OWNER),
        ):
            with self.subTest(chat_type=chat_type):
                await feed(message=message(chat_id, chat_type, author, '/queue'))
                await feed(message=message(chat_id, chat_type, author, 'magnet:?xt=example'))
                for data in ('add:' + 'a' * 32 + ':stuff-movies', 'resume:' + 'a' * 40):
                    await feed(callback_query={
                        'id': 'callback', 'from': user(author), 'chat_instance': 'test',
                        'message': message(chat_id, chat_type, bot.id, 'Бот'), 'data': data,
                    })

        self.assertEqual(session.sent, [])
        manager.rpc.torrents.assert_not_awaited()
        manager.state.draft.assert_not_called()
        manager.add.assert_not_awaited()
        manager.change.assert_not_awaited()

        await feed(message=message(OWNER, 'private', OWNER, '/queue'))
        manager.rpc.torrents.assert_awaited_once_with()
        self.assertEqual([method.text for method in session.sent], ['Очередь пуста.'])


class QueueOrderTest(unittest.IsolatedAsyncioTestCase):
    async def test_latest_added_torrents_come_first_across_pages(self):
        torrents = [
            {'id': ident, 'added_date': date, 'hash_string': f'{ident:040x}', 'name': f'Раздача {ident}',
             'status': 6, 'percent_done': 1}
            for ident, date in enumerate((1, 2, 3, 4, 5, 6, 0, 10, 10), start=1)
        ]
        manager = SimpleNamespace(
            config=SimpleNamespace(owner_id=OWNER),
            rpc=SimpleNamespace(torrents=AsyncMock(return_value=torrents)),
        )
        session = RecordingSession()
        bot = Bot('123456:token-used-only-by-recording-session', session=session)
        self.addAsyncCleanup(bot.session.close)
        dispatcher = create_dispatcher(manager)
        await dispatcher.feed_update(bot, Update.model_validate({
            'update_id': 1, 'message': message(OWNER, 'private', OWNER, '/queue'),
        }))
        first_page, = session.sent
        rows = first_page.reply_markup.inline_keyboard
        self.assertEqual([row[0].text for row in rows if row[0].text.startswith('Раздача ')], [
            'Раздача 9', 'Раздача 8', 'Раздача 6', 'Раздача 5',
            'Раздача 4', 'Раздача 3', 'Раздача 2', 'Раздача 1',
        ])
        next_page = next(button for row in rows for button in row if button.text == '→')
        await dispatcher.feed_update(bot, Update.model_validate({
            'update_id': 2,
            'callback_query': {
                'id': 'next-page', 'from': user(OWNER), 'chat_instance': 'test',
                'message': message(OWNER, 'private', bot.id, first_page.text),
                'data': next_page.callback_data,
            },
        }))
        second_page, = (method for method in session.sent if isinstance(method, EditMessageText))
        self.assertEqual([
            row[0].text for row in second_page.reply_markup.inline_keyboard if row[0].text.startswith('Раздача ')
        ], ['Раздача 7'])


class PendingAddTest(unittest.IsolatedAsyncioTestCase):
    async def test_check_only_reads_after_the_add_response_is_lost(self):
        state = State(':memory:')
        self.addCleanup(state.close)
        request = state.draft(1, 'magnet', 'magnet:?xt=fixture')
        state.submitted(request, 'stuff-movies')
        rpc = SimpleNamespace(torrents=AsyncMock(return_value=[]), call=AsyncMock())
        config = SimpleNamespace(volumes={
            'stuff': SimpleNamespace(movies='/stuff/movies', series='/stuff/series'),
            'cold': SimpleNamespace(movies='/cold/movies', series='/cold/series'),
        })
        manager = Manager(config, rpc, state)

        pending, buttons = await manager.add(request, None, bot=None)
        self.assertIn('неизвестно', pending)
        self.assertIn('Повторить добавление', {b.text for row in buttons.inline_keyboard for b in row})
        self.assertIsNone(state.request(request)['torrent_hash'])

        rpc.torrents.return_value = [{
            'labels': [LABEL_PREFIX + request], 'hash_string': 'a' * 40, 'name': 'Раздача',
            'download_dir': '/stuff/movies',
        }]
        confirmed, buttons = await manager.add(request, None, bot=None)
        self.assertIn('Добавлено · Фильмы · Stuff', confirmed)
        self.assertIn('Открыть раздачу', {b.text for row in buttons.inline_keyboard for b in row})
        self.assertEqual(state.request(request)['torrent_hash'], 'a' * 40)
        rpc.call.assert_not_awaited()
