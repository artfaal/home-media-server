import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID


@dataclass(frozen=True)
class Volume:
    mount: Path
    uuid: UUID
    movies: Path
    series: Path


@dataclass(frozen=True)
class Config:
    token: str
    owner_id: int
    state_path: Path
    rpc_url: str
    rpc_username: str | None
    rpc_password: str | None
    volumes: dict[str, Volume]
    poll_interval: int = 30


def absolute_path(value):
    if not isinstance(value, str):
        raise ValueError
    path = Path(value)
    if not path.is_absolute() or '..' in path.parts:
        raise ValueError
    return path


def load_config(path):
    with open(path, 'rb') as file:
        try:
            raw = tomllib.load(file)
        except tomllib.TOMLDecodeError:
            raise ValueError('Проверьте синтаксис TOML-конфига') from None

    owner_id = raw.get('telegram_owner_id')
    if type(owner_id) is not int or not 0 < owner_id < 2**52:
        raise ValueError('telegram_owner_id должен быть положительным целым Telegram ID')

    token = raw.get('telegram_token')
    if not isinstance(token, str) or not token.strip():
        raise ValueError('Укажите telegram_token')

    try:
        state_path = absolute_path(raw['state_path'])
        interval = raw.get('poll_interval', 30)
        if type(interval) is not int or interval <= 0:
            raise ValueError
    except (KeyError, ValueError):
        raise ValueError('Проверьте абсолютный state_path и положительный poll_interval') from None

    try:
        rpc = raw['transmission']
        url = urlsplit(rpc['url'])
        username = rpc.get('username')
        password = rpc.get('password')
        if (
            url.scheme not in ('http', 'https') or not url.hostname or not url.path
            or url.username is not None or url.fragment or url.query
            or (username is None) != (password is None)
            or (username is not None and (
                not isinstance(username, str) or not isinstance(password, str) or ':' in username
            ))
        ):
            raise ValueError
        url.port  # Validate port before constructing the client.
    except (KeyError, TypeError, AttributeError, ValueError):
        raise ValueError('Проверьте transmission.url и пару username/password') from None

    volumes = {}
    for key in ('stuff', 'cold'):
        try:
            entry = raw['volumes'][key]
            mount = absolute_path(entry['mount'])
            movies = absolute_path(entry['movies'])
            series = absolute_path(entry['series'])
            if mount in (Path('/'), movies, series) or movies == series:
                raise ValueError
            movies.relative_to(mount)
            series.relative_to(mount)
            volumes[key] = Volume(mount, UUID(entry['uuid']), movies, series)
        except (KeyError, TypeError, AttributeError, ValueError):
            raise ValueError(f'Проверьте mount, uuid, movies и series в volumes.{key}') from None

    stuff, cold = volumes.values()
    if (
        stuff.uuid == cold.uuid
        or stuff.mount.is_relative_to(cold.mount)
        or cold.mount.is_relative_to(stuff.mount)
    ):
        raise ValueError('Stuff и COLD должны указывать на разные тома')

    return Config(token, owner_id, state_path, rpc['url'], username, password, volumes, interval)
