import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from torrent_manager.progress import ProgressPanel, render_progress


def torrent(fraction, **fields):
    return {
        'id': 1, 'added_date': 100, 'name': 'Архив <2026>', 'status': 4,
        'percent_done': fraction, 'metadata_percent_complete': 1,
        'rate_download': 4_200_000, 'eta': 62, **fields,
    }


class ProgressTest(unittest.IsolatedAsyncioTestCase):
    def test_progress_has_sub_blocks_and_only_shows_active_downloads(self):
        text, active = render_progress([
            torrent(.85),
            torrent(.58, name='Вторая раздача'),
            torrent(1, name='Сидирование', status=6),
            torrent(0, name='Следующий', status=3, rate_download=0, eta=-1),
            torrent(.1, name='Без данных', rate_download=0, eta=-1),
        ])
        self.assertTrue(active)
        self.assertIn('⬇️ Архив &lt;2026&gt;\n<code>████████▌░ 85%</code>\n4,2 МБ/с · ~1 мин 2 с', text)
        self.assertIn('<code>█████▊░░░░ 58%</code>', text)
        self.assertIn('⏳ Следующий\n<code>░░░░░░░░░░ 0%</code>\nВ очереди', text)
        self.assertIn('⏳ Без данных\n<code>█░░░░░░░░░ 10%</code>\nОжидает данных', text)
        self.assertNotIn('Сидирование', text)

    def test_shows_bytes_for_known_selection_after_metadata(self):
        known = torrent(.38, size_when_done=8_400_000_000, left_until_done=5_200_000_000)
        unknown = torrent(0, metadata_percent_complete=0, size_when_done=0, left_until_done=0)
        text, _ = render_progress([known, unknown])
        self.assertIn('38%</code> · 3,2 из 8,4 ГБ', text)
        self.assertIn('🧲 Архив &lt;2026&gt;\n<code>░░░░░░░░░░ 0%</code>\nПолучает метаданные', text)

    async def test_updates_same_message_and_finishes_without_active_downloads(self):
        edits = asyncio.Queue()

        async def edit_text(text, **options):
            await edits.put((text, options['reply_markup']))

        message = SimpleNamespace(message_id=12, edit_text=edit_text)
        bot = SimpleNamespace(send_message=AsyncMock(return_value=message))
        rpc = SimpleNamespace(torrents=AsyncMock(return_value=[torrent(.85)]))
        panel = ProgressPanel(rpc)
        self.addAsyncCleanup(panel.close)

        with patch('torrent_manager.progress.UPDATE_INTERVAL', .01):
            await panel.open(bot, 10)
            self.assertIn('████████▌░ 85%', bot.send_message.await_args.args[1])
            rpc.torrents.return_value = [torrent(.9)]
            content, buttons = await asyncio.wait_for(edits.get(), 1)
            self.assertIn('█████████░ 90%', content)
            self.assertEqual(
                {button.text for row in buttons.inline_keyboard for button in row},
                {'← К очереди', '⏹️ Остановить обновления'},
            )

            rpc.torrents.return_value = []
            content, buttons = await asyncio.wait_for(edits.get(), 1)
            self.assertIn('Сейчас нет активных загрузок.', content)
            self.assertEqual(
                {button.text for row in buttons.inline_keyboard for button in row},
                {'← К очереди', '🔄 Обновить'},
            )
            bot.send_message.assert_awaited_once()
