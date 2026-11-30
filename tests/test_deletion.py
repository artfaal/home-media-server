import unittest
from contextlib import asynccontextmanager
from copy import deepcopy
from pathlib import Path
from subprocess import TimeoutExpired
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from torrent_manager.app import Manager
from torrent_manager.deletion import TorrentIdentity
from torrent_manager.transmission import RpcUnavailable


class FakeTransmission:
    def __init__(self, config_dir):
        self.config_dir = config_dir
        self.entries = {}
        self.writes = []
        self.lose_remove_response = False

    async def file_torrents(self, torrent_hash=None):
        return deepcopy([
            entry for key, entry in self.entries.items() if torrent_hash in (None, key)
        ])

    async def deletion_config(self):
        return str(self.config_dir), False

    async def call(self, method, *, ids, **params):
        self.writes.append((method, ids, params))
        torrent_hash, = ids
        if method == 'torrent_stop':
            self.entries[torrent_hash]['status'] = 0
        elif method == 'torrent_remove' and params == {'delete_local_data': False}:
            del self.entries[torrent_hash]
            if self.lose_remove_response:
                raise RpcUnavailable
        else:
            raise AssertionError(f'Unexpected write: {method} {params}')


class DeletionTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = self.enterContext(TemporaryDirectory())
        directory = Path(tmp).resolve()
        self.root = directory / 'Stuff'
        self.root.mkdir()
        self.trash = directory / 'Trash'
        self.trash.mkdir()
        self.rpc = FakeTransmission(directory)
        (directory / 'Resume').mkdir()
        self.manager = Manager(SimpleNamespace(volumes={
            'stuff': SimpleNamespace(mount=self.root, movies=self.root, series=self.root),
            'cold': SimpleNamespace(mount=directory / 'COLD', movies=directory, series=directory),
        }), self.rpc, state=None)

        @asynccontextmanager
        async def checked_directory(volume, root):
            yield root.stat()

        self.enterContext(patch('torrent_manager.deletion.checked_directory', checked_directory))
        self.move = self.enterContext(patch('torrent_manager.deletion.trash_file', side_effect=self.move_to_trash))

    def add_torrent(self, ident, files, *, status=0):
        torrent_hash = f'{ident:040x}'
        torrent = {
            'id': ident, 'hash_string': torrent_hash, 'added_date': 10, 'status': status,
            'name': 'Test', 'download_dir': str(self.root),
            'files': [{'name': name, 'bytes_completed': completed} for name, completed in files],
        }
        self.rpc.entries[torrent_hash] = torrent
        resume = self.rpc.config_dir / 'Resume' / f'{torrent_hash}.resume'
        resume.write_bytes(b'd11:destination0:e')
        return TorrentIdentity.from_torrent(torrent)

    def put(self, name):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'data')
        return path

    def move_to_trash(self, path):
        path.rename(self.trash / path.name)

    async def test_partial_file_moves_and_lost_remove_response_is_verified_by_read(self):
        target = self.add_torrent(1, [('Folder/video.mkv', 0)], status=4)
        partial = self.put('Folder/video.mkv.part')
        neighbor = self.put('Folder/neighbor.mkv')
        self.rpc.lose_remove_response = True

        result = await self.manager.delete(target)

        self.assertIn('Раздача удалена из Transmission', result)
        self.assertFalse(partial.exists())
        self.assertTrue((self.trash / partial.name).is_file())
        self.assertTrue(neighbor.is_file())
        self.assertEqual(self.rpc.writes, [
            ('torrent_stop', [target.torrent_hash], {}),
            ('torrent_remove', [target.torrent_hash], {'delete_local_data': False}),
        ])

    async def test_ambiguous_or_shared_paths_are_rejected_before_any_write(self):
        target = self.add_torrent(1, [('video.mkv', 4)], status=4)
        final = self.put('video.mkv')
        partial = self.put('video.mkv.part')
        self.assertIn('оба варианта', await self.manager.delete(target))

        partial.rename(self.root / 'unrelated.part')
        self.add_torrent(2, [('VIDEO.MKV.PART', 0)])
        self.assertIn('другой раздач', await self.manager.delete(target))

        self.move.assert_not_called()
        self.assertEqual(self.rpc.writes, [])
        self.assertTrue(final.is_file())

    async def test_torrent_added_during_volume_check_blocks_file_removal(self):
        target = self.add_torrent(1, [('video.mkv', 4)])
        video = self.put('video.mkv')

        @asynccontextmanager
        async def checked_directory(volume, root):
            self.add_torrent(2, [('video.mkv', 4)])
            yield root.stat()

        with patch('torrent_manager.deletion.checked_directory', checked_directory):
            result = await self.manager.delete(target)

        self.assertIn('Очередь или файлы изменились', result)
        self.move.assert_not_called()
        self.assertEqual(self.rpc.writes, [])
        self.assertTrue(video.is_file())

    async def test_trash_timeout_reports_confirmed_count_and_keeps_torrent_stopped(self):
        target = self.add_torrent(1, [('first.mkv', 4), ('second.mkv', 4)], status=4)
        first, second = self.put('first.mkv'), self.put('second.mkv')

        def timeout_after_second_move(path):
            self.move_to_trash(path)
            if path == second:
                raise TimeoutExpired('trash', 15)

        self.move.side_effect = timeout_after_second_move
        result = await self.manager.delete(target)

        self.assertIn('Подтверждено в Корзине файлов: 1', result)
        self.assertIn('Последнее перемещение в Корзину не подтверждено', result)
        self.assertFalse(first.exists())
        self.assertEqual(self.rpc.entries[target.torrent_hash]['status'], 0)
        self.assertEqual(self.rpc.writes, [('torrent_stop', [target.torrent_hash], {})])
