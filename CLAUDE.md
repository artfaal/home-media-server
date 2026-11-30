# Home Media Server

- Текущий Torrent Manager — пакет `torrent_manager/`. Точка входа `python -m torrent_manager --config <path>`. Установка, конфигурация и локальная проверка описаны в [README.md](README.md).
- [Спецификация бота](docs/specs/2026-11-30-torrent-manager-bot.md) определяет сценарии приёмки. Для них используйте отдельную очередь Transmission, отдельные тома и управляемый тестовый вход Telegram. Запуск на Forge описан в [следующей волне](docs/specs/2026-11-30-torrent-manager-forge.md).
- `services/`, `shared/` и команды запуска в `Makefile` относятся к архивной версии. Архитектура той версии сохранена в `git show 9f17060:CLAUDE.md`.
