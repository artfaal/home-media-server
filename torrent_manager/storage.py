import asyncio
import os
import plistlib
import subprocess
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID


class VolumeUnavailable(Exception):
    pass


def on_volume(path, mount):
    # macOS volumes can use a case-insensitive filesystem.
    path_parts = tuple(part.casefold() for part in path.parts)
    mount_parts = tuple(part.casefold() for part in mount.parts)
    return path_parts[:len(mount_parts)] == mount_parts


def volume_for(directory, volumes):
    path = Path(directory)
    lexical = Path(os.path.normpath(path))
    for volume in volumes:
        if on_volume(lexical, volume.mount):
            return volume
    resolved = path.resolve()
    return next((volume for volume in volumes if on_volume(resolved, volume.mount)), None)


def verify_volume(volume, directory, descriptor):
    resolved = directory.resolve(strict=True)
    mount = volume.mount.resolve(strict=True)
    if mount != volume.mount:
        raise ValueError
    mounted = mount.stat()
    if not any(os.path.samestat(parent.stat(), mounted) for parent in (resolved, *resolved.parents)):
        raise ValueError
    opened = os.fstat(descriptor)
    device = mounted.st_dev
    if (
        opened.st_dev != device or mount.parent.stat().st_dev == device
        or not os.access(resolved, os.W_OK | os.X_OK)
    ):
        raise ValueError
    result = subprocess.run(
        ['/usr/sbin/diskutil', 'info', '-plist', str(mount)],
        capture_output=True, check=True, timeout=5,
    )
    info = plistlib.loads(result.stdout)
    current = directory.stat()
    if (
        not os.path.samestat(Path(info['MountPoint']).stat(), mounted)
        or UUID(info['VolumeUUID']) != volume.uuid
        or (current.st_dev, current.st_ino) != (opened.st_dev, opened.st_ino)
    ):
        raise ValueError


@asynccontextmanager
async def checked_directory(volume, directory):
    descriptor = None
    directory = Path(directory)
    try:
        try:
            descriptor = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
            await asyncio.to_thread(verify_volume, volume, directory, descriptor)
        except (OSError, RuntimeError, ValueError, KeyError, AttributeError, subprocess.SubprocessError) as exc:
            raise VolumeUnavailable(str(directory)) from exc
        # Hold the directory open through the RPC write, so normal unmount cannot race it.
        yield os.fstat(descriptor)
    finally:
        if descriptor is not None:
            os.close(descriptor)
