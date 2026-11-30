import asyncio
from itertools import count
from pathlib import Path

import aiohttp


FIELDS = (
    'hash_string', 'name', 'download_dir', 'status', 'labels', 'error', 'error_string',
    'metadata_percent_complete', 'percent_done', 'left_until_done', 'added_date', 'id',
    'rate_download', 'eta', 'size_when_done',
)
SESSION_HEADER = 'X-Transmission-Session-Id'


class RpcUnavailable(Exception):
    pass


class RpcRejected(Exception):
    pass


class Transmission:
    def __init__(self, config, session):
        self.url = config.rpc_url
        self.session = session
        self.headers = {}
        if config.rpc_username is not None:
            self.headers['Authorization'] = aiohttp.encode_basic_auth(
                config.rpc_username, config.rpc_password, encoding='utf-8',
            )
        self.session_id = None
        self.request_ids = count(1)

    async def call(self, method, **params):
        request_id = next(self.request_ids)
        payload = {'jsonrpc': '2.0', 'method': method, 'params': params, 'id': request_id}
        try:
            for _ in range(2):
                headers = self.headers.copy()
                if self.session_id is not None:
                    headers[SESSION_HEADER] = self.session_id
                async with self.session.post(
                    self.url, json=payload, headers=headers,
                    timeout=aiohttp.ClientTimeout(total=8), allow_redirects=False,
                ) as response:
                    if response.status == 409 and SESSION_HEADER in response.headers:
                        self.session_id = response.headers[SESSION_HEADER]
                        continue
                    if response.status != 200:
                        raise RpcUnavailable
                    body = await response.json()
                    if (
                        not isinstance(body, dict) or body.get('jsonrpc') != '2.0'
                        or body.get('id') != request_id
                    ):
                        raise RpcUnavailable
                    if isinstance(body.get('error'), dict):
                        raise RpcRejected
                    if not isinstance(body.get('result'), dict):
                        raise RpcUnavailable
                    return body['result']
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as exc:
            raise RpcUnavailable from exc
        raise RpcUnavailable

    async def torrents(self, torrent_hash=None):
        params = {'ids': [torrent_hash]} if torrent_hash is not None else {}
        result = await self.call('torrent_get', fields=FIELDS, **params)
        torrents = result.get('torrents')
        if not isinstance(torrents, list) or any(
            not isinstance(torrent, dict) or not all(field in torrent for field in FIELDS)
            for torrent in torrents
        ):
            raise RpcUnavailable
        return torrents

    async def torrent(self, torrent_hash):
        return next((torrent for torrent in await self.torrents(torrent_hash)
                     if torrent['hash_string'] == torrent_hash), None)

    async def incomplete_directory(self):
        settings = await self.call('session_get', fields=['incomplete_dir_enabled', 'incomplete_dir'])
        enabled = settings.get('incomplete_dir_enabled')
        if enabled is False:
            return None
        directory = settings.get('incomplete_dir')
        if enabled is not True or not isinstance(directory, str) or not Path(directory).is_absolute():
            raise RpcUnavailable
        return directory
