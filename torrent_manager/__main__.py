import argparse
import asyncio
import logging
import os
import sqlite3

import aiohttp
from aiogram import Bot
from aiogram.utils.token import TokenValidationError

from .app import TELEGRAM_FAILURES, Manager, create_dispatcher
from .config import load_config
from .state import State
from .transmission import Transmission


async def run(config, bot):
    state = State(config.state_path)
    try:
        async with bot.session, aiohttp.ClientSession() as session:
            manager = Manager(config, Transmission(config, session), state)
            dispatcher = create_dispatcher(manager)
            stop = asyncio.Event()
            monitor = asyncio.create_task(manager.monitor(bot, stop))
            try:
                await dispatcher.start_polling(bot, close_bot_session=False, handle_as_tasks=False)
            finally:
                stop.set()
                await monitor
    finally:
        state.close()


def main():
    parser = argparse.ArgumentParser(prog='python -m torrent_manager')
    parser.add_argument('--config', required=True)
    args = parser.parse_args()
    try:
        config = load_config(args.config)
        bot = Bot(config.token)
    except TokenValidationError:
        parser.error('Проверьте telegram_token')
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    os.umask(0o077)
    try:
        asyncio.run(run(config, bot))
    except KeyboardInterrupt:
        pass
    except sqlite3.Error:
        parser.exit(1, 'Не удалось открыть или обновить базу состояния. Проверьте state_path и права.\n')
    except TELEGRAM_FAILURES:
        parser.exit(1, 'Telegram не подтвердил запуск бота. Проверьте токен и доступность API.\n')


if __name__ == '__main__':
    main()
