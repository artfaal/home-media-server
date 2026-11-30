import asyncio
import os
import stat
import subprocess
import unicodedata
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

from .storage import VolumeUnavailable, checked_directory, on_volume
from .transmission import RpcRejected, RpcUnavailable


POLL_DELAYS = (0, 0.15, 0.35, 0.75)
CHANGED = 'Раздача изменилась. Откройте карточку и подтвердите удаление заново.'
AMBIGUOUS = 'Путь к файлам раздачи неоднозначен.'
RESUME_UNAVAILABLE = 'Не удалось проверить сохранённые пути Transmission.'
INCOMPLETE_DIRECTORY = 'В Transmission используется отдельная папка незавершённых загрузок.'


class DeletionBlocked(Exception):
    pass


@dataclass(frozen=True)
class TorrentIdentity:
    id: int
    torrent_hash: str
    added_date: int
    name: str
    directory: str
    files: tuple[str, ...]

    @classmethod
    def from_torrent(cls, torrent):
        return cls(torrent['id'], torrent['hash_string'], torrent['added_date'], torrent['name'],
                   torrent['download_dir'], tuple(file['name'] for file in torrent['files']))


def require_torrent(entries, identity, *, stopped=False):
    torrent = next((entry for entry in entries if entry['hash_string'] == identity.torrent_hash), None)
    if torrent is None or TorrentIdentity.from_torrent(torrent) != identity:
        raise DeletionBlocked(CHANGED)
    if stopped and torrent['status'] != 0:
        raise DeletionBlocked('Transmission не подтвердил паузу раздачи.')
    return torrent


def absolute_directory(directory):
    path = Path(directory)
    if path.anchor != '/' or '..' in path.parts or '\0' in directory:
        raise DeletionBlocked(AMBIGUOUS)
    return path


def plain_stat(path, *, directory=False):
    """Check lexical ancestors and the leaf without following symlinks."""
    try:
        for parent in reversed(path.parents):
            if not stat.S_ISDIR(parent.lstat().st_mode):
                raise DeletionBlocked(AMBIGUOUS)
        info = path.lstat()
    except FileNotFoundError:
        return None
    mode_check = stat.S_ISDIR if directory else stat.S_ISREG
    if not mode_check(info.st_mode):
        raise DeletionBlocked(AMBIGUOUS)
    return info


def check_resume_directories(config_dir, entries, *, allow_missing=None):
    directory = absolute_directory(config_dir) / 'Resume'
    missing = False
    try:
        if plain_stat(directory, directory=True) is None:
            raise DeletionBlocked(RESUME_UNAVAILABLE)
        for entry in entries:
            torrent_hash = entry['hash_string']
            path = directory / f'{torrent_hash}.resume'
            try:
                descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            except FileNotFoundError:
                if torrent_hash != allow_missing:
                    raise
                missing = True
                continue
            with os.fdopen(descriptor, 'rb') as file:
                if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
                    raise DeletionBlocked(RESUME_UNAVAILABLE)
                data = file.read()
            # Transmission bencodes the path under a 14-byte key. A byte scan may also reject a value containing it.
            if b'14:incomplete-dir' in data or b'14:incomplete_dir' in data:
                raise DeletionBlocked(INCOMPLETE_DIRECTORY)
            if not data.startswith(b'd') or not data.endswith(b'e') or b'11:destination' not in data:
                raise DeletionBlocked(RESUME_UNAVAILABLE)
    except OSError as exc:
        raise DeletionBlocked(RESUME_UNAVAILABLE) from exc
    return missing


def file_pairs(torrent):
    root = absolute_directory(torrent['download_dir'])
    for file in torrent['files']:
        name = file['name']
        if '\0' in name or any(part in ('', '.', '..') for part in name.split('/')):
            raise DeletionBlocked(AMBIGUOUS)
        yield (root / name, root / (name + '.part')), file['bytes_completed']


def path_key(path):
    return unicodedata.normalize('NFD', str(path)).casefold()


def check_root(root, opened):
    current = plain_stat(root, directory=True)
    if current is None or not os.path.samestat(current, opened):
        raise DeletionBlocked('Том или папка раздачи изменились.')


def existing_file(pair, device):
    found = []
    for path in pair:
        info = plain_stat(path)
        if info is not None:
            if info.st_dev != device:
                raise DeletionBlocked(AMBIGUOUS)
            found.append((path, (info.st_dev, info.st_ino), info.st_size))
    if len(found) > 1:
        raise DeletionBlocked('Найдены оба варианта имени файла, с .part и без него.')
    return found[0] if found else None


def plan_files(root, opened, target, entries):
    check_root(root, opened)
    reserved = set()
    inodes = set()
    plan = {}
    for pair, completed in file_pairs(target):
        keys = {path_key(path) for path in pair}
        if keys & reserved:
            raise DeletionBlocked(AMBIGUOUS)
        reserved.update(keys)
        selected = existing_file(pair, opened.st_dev)
        if selected is None:
            if completed > 0:
                raise DeletionBlocked('Transmission сообщает о скачанных данных, но файл не найден.')
        else:
            if selected[0] == pair[0] and selected[2] > 0 and completed == 0:
                raise DeletionBlocked('Файл есть на диске, но Transmission не подтверждает ни одного скачанного байта.')
            if selected[1] in inodes:
                raise DeletionBlocked(AMBIGUOUS)
            inodes.add(selected[1])
        plan[pair] = selected

    for torrent in entries:
        if torrent['id'] == target['id']:
            continue
        for pair, _ in file_pairs(torrent):
            for path in pair:
                if path_key(path) in reserved or path_key(path.resolve()) in reserved:
                    raise DeletionBlocked('Путь к файлу совпадает с другой раздачей.')
                try:
                    info = path.stat()
                except FileNotFoundError:
                    continue
                if (info.st_dev, info.st_ino) in inodes:
                    raise DeletionBlocked('Этот файл также используется другой раздачей.')
    return plan


def trash_file(path):
    subprocess.run(
        ['/usr/bin/trash', '-s', str(path)], check=True, timeout=15,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def move_file(root, opened, pair, selected):
    check_root(root, opened)
    if existing_file(pair, opened.st_dev) != selected:
        raise DeletionBlocked('Файл изменился перед перемещением в Корзину.')
    try:
        trash_file(selected[0])
        check_root(root, opened)
        if plain_stat(selected[0]) is not None:
            raise DeletionBlocked('Файл остался на месте после вызова Корзины.')
    except (DeletionBlocked, OSError, subprocess.SubprocessError) as exc:
        raise DeletionBlocked('Последнее перемещение в Корзину не подтверждено.') from exc


def check_sources_absent(root, opened, pairs):
    check_root(root, opened)
    if any(existing_file(pair, opened.st_dev) is not None for pair in pairs):
        raise DeletionBlocked('После перемещения в папке раздачи остались файлы.')


async def deletion_plan(rpc, entries, target, root, opened, *, allow_missing=None):
    config_dir, incomplete_enabled = await rpc.deletion_config()
    if incomplete_enabled:
        raise DeletionBlocked(INCOMPLETE_DIRECTORY)
    missing = await asyncio.to_thread(check_resume_directories, config_dir, entries, allow_missing=allow_missing)
    plan = await asyncio.to_thread(plan_files, root, opened, target, entries)
    return plan, missing


async def delete_torrent(rpc, volumes, identity):
    torrent_hash = identity.torrent_hash
    moved = 0
    stopped = False
    try:
        entries = await rpc.file_torrents()
        torrent = require_torrent(entries, identity)
        stopped = torrent['status'] == 0
        root = absolute_directory(identity.directory)
        volume = next((volume for volume in volumes if on_volume(root, volume.mount)), None)
        if volume is None:
            raise DeletionBlocked('Папка раздачи находится за пределами томов Stuff и COLD.')
        initial = await asyncio.to_thread(plain_stat, root, directory=True)
        if initial is None:
            raise DeletionBlocked('Том или папка раздачи недоступны.')

        async with checked_directory(volume, root) as opened:
            if not os.path.samestat(initial, opened):
                raise DeletionBlocked('Том или папка раздачи изменились.')
            plan, resume_missing = await deletion_plan(rpc, entries, torrent, root, opened, allow_missing=torrent_hash)
            if not stopped or resume_missing:
                require_torrent(await rpc.file_torrents(torrent_hash), identity)
                with suppress(RpcRejected, RpcUnavailable):
                    await rpc.call('torrent_stop', ids=[torrent_hash])
                for delay in POLL_DELAYS:
                    await asyncio.sleep(delay)
                    torrent = require_torrent(await rpc.file_torrents(torrent_hash), identity)
                    if torrent['status'] == 0:
                        stopped = True
                        break
                else:
                    raise DeletionBlocked('Transmission не подтвердил паузу раздачи.')
                entries = await rpc.file_torrents()
                torrent = require_torrent(entries, identity, stopped=True)
                plan, _ = await deletion_plan(rpc, entries, torrent, root, opened)

            current_entries = await rpc.file_torrents()
            current = require_torrent(current_entries, identity, stopped=True)
            if (
                {TorrentIdentity.from_torrent(entry) for entry in current_entries}
                != {TorrentIdentity.from_torrent(entry) for entry in entries}
                or current['files'] != torrent['files']
            ):
                raise DeletionBlocked('Очередь или файлы изменились во время проверки. Подтвердите удаление заново.')
            for pair, selected in plan.items():
                if selected is not None:
                    await asyncio.to_thread(move_file, root, opened, pair, selected)
                    moved += 1
            await asyncio.to_thread(check_sources_absent, root, opened, plan)
            require_torrent(await rpc.file_torrents(torrent_hash), identity, stopped=True)

            with suppress(RpcRejected, RpcUnavailable):
                await rpc.call('torrent_remove', ids=[torrent_hash], delete_local_data=False)
            for delay in POLL_DELAYS:
                await asyncio.sleep(delay)
                with suppress(RpcRejected, RpcUnavailable):
                    if not await rpc.file_torrents(torrent_hash):
                        return f'Раздача удалена из Transmission.\nФайлов в Корзине: {moved}.'
            return f'Файлов в Корзине: {moved}.\nTransmission не подтвердил снятие раздачи из очереди.'
    except DeletionBlocked as exc:
        reason = str(exc)
    except VolumeUnavailable:
        reason = 'Том или папка раздачи недоступны.'
    except (OSError, RuntimeError, ValueError):
        reason = 'Не удалось проверить пути к файлам или переместить их в Корзину.'
    except (RpcRejected, RpcUnavailable):
        reason = 'Transmission не подтвердил состояние раздачи.'
    paused = '\nРаздача была остановлена.' if stopped else ''
    return f'{reason}\nПодтверждено в Корзине файлов: {moved}.{paused}'
