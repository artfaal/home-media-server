# Home Media Server

Микросервисная система управления домашним медиа-сервером с поддержкой Telegram Bot и Transmission.

## Архитектура

Система состоит из 3 микросервисов:

1. **Telegram Bot Controller** (`services/telegram-bot/`) - Главный интерфейс управления
   - FastAPI + aiogram для Telegram Bot
   - Работает в Docker контейнере
   - Порт: 8000

2. **Torrent Manager** (`services/torrent-manager/`) - Управление торрентами
   - FastAPI + Transmission RPC API
   - Работает в Docker контейнере
   - Порт: 8001

3. **Storage Monitor** (`services/storage-monitor/`) - Мониторинг дисков
   - FastAPI + системные команды (df, du)
   - Работает нативно на хосте (не в Docker)
   - Порт: 8005

### Особенности архитектуры

- **Конфигурация**: Единая система конфигурации через `.env` файлы (`shared/config.py`)
- **Межсервисное взаимодействие**: HTTP API через `shared/utils.HttpClient`
- **Общие модели**: Pydantic модели в `shared/models.py`
- **Storage Tiers**: 3-уровневая система хранения (HOT/WARM/COLD)
- **Гибкие пути**: Настраиваемые пути для каждого типа контента (movies/series)

## Быстрый старт

### 1. Первоначальная настройка

```bash
git clone <repository>
cd home-media-server

# Автоматическая настройка (создание .env, установка зависимостей)
make setup
```

### 2. Настройка переменных окружения

Отредактируйте созданный `.env` файл:

```bash
# Токен Telegram бота
TELEGRAM_BOT_TOKEN=your_bot_token_here

# Настройки Transmission
TRANSMISSION_HOST=southnet.local
TRANSMISSION_USERNAME=admin
TRANSMISSION_PASSWORD=your_password

# URL для Storage Monitor (если запускается на другом хосте)
STORAGE_MONITOR_URL=http://192.168.2.100:8005

# Пути к хранилищам
HOT_STORAGE_SERIES=/Users/southnet-mac-server/Downloads/series
HOT_STORAGE_MOVIES=/Users/southnet-mac-server/Downloads/movies
WARM_STORAGE_SERIES=/Volumes/stuff/series/
WARM_STORAGE_MOVIES=/Volumes/stuff/movies/
COLD_STORAGE_SERIES=/Volumes/cold/series/
COLD_STORAGE_MOVIES=/Volumes/cold/movies/
```

### 3. Запуск всех сервисов

```bash
# Запустить все сервисы (Storage Monitor + Docker)
make start
```

### 4. Проверка статуса

```bash
# Статус всех сервисов
make status

# Логи всех сервисов
make logs
```

## Управление сервисами через Makefile

### Основные команды

```bash
make start          # 🚀 Запустить все сервисы
make stop           # 🛑 Остановить все сервисы
make restart        # 🔄 Перезапустить все сервисы
make status         # 📊 Показать статус всех сервисов
make logs           # 📋 Показать логи
make help           # ❓ Показать все доступные команды
```

### Управление Docker сервисами

```bash
make docker-start   # Запустить Docker сервисы (telegram-bot, torrent-manager)
make docker-stop    # Остановить Docker сервисы
make docker-restart # Перезапустить Docker сервисы
make docker-logs    # Логи Docker сервисов
make docker-status  # Статус Docker сервисов
```

### Управление Storage Monitor

```bash
make storage-start    # Запустить Storage Monitor в фоне
make storage-stop     # Остановить Storage Monitor
make storage-restart  # Перезапустить Storage Monitor
make storage-status   # Статус Storage Monitor
make storage-logs     # Логи Storage Monitor
make storage-install  # Установить зависимости Python
```

### Полезные команды

```bash
make setup         # Первоначальная настройка проекта
make clean         # Очистить все и остановить сервисы
make check-env     # Проверить конфигурацию
make debug         # Запустить Storage Monitor в режиме отладки
make build         # Пересобрать Docker образы
```

### Примеры использования

```bash
# Полная настройка с нуля
make setup
# Отредактировать .env файл
make start

# Перезапуск только Docker сервисов
make docker-restart

# Просмотр логов Storage Monitor
make storage-logs

# Отладка Storage Monitor
make storage-stop
make debug
```

## Использование

### Telegram Bot

Отправьте `/start` боту для начала работы. Основные функции:

- **Добавление торрентов**: Отправьте .torrent файл или magnet ссылку
- **Выбор хранилища**: Используйте inline кнопки для выбора HOT/WARM/COLD
- **Мониторинг дисков**: 💾 Хранилища → 📊 Использование дисков
- **Просмотр директорий**: 💾 Хранилища → 📁 Просмотр директорий
- **Управление торрентами**: Пауза, запуск, удаление, перемещение
- **Уведомления**: Получайте уведомления о статусе загрузок

### API Endpoints

Каждый сервис предоставляет REST API:

- Torrent Manager: `http://localhost:8001`
- Storage Monitor: `http://localhost:8005`

Health check: `GET /health` для каждого сервиса.

## Хранилища

### Hot Storage (SSD)
- Быстрый доступ
- Новые загрузки
- Активно просматриваемый контент

### Warm Storage (NVMe)
- Средняя скорость
- Часто используемый контент
- Промежуточное хранилище

### Cold Storage (HDD)
- Архивное хранилище
- Редко используемый контент
- Большие объемы

## Автоматизация

### Storage Monitor
- Мониторинг свободного места
- Предупреждения о заполнении дисков
- Статистика использования

## Разработка

### Структура проекта

```
home-media-server/
├── docker-compose.yml
├── .env
├── services/
│   ├── telegram-bot/
│   ├── torrent-manager/
│   └── storage-monitor/
├── shared/
│   ├── config.py
│   ├── models.py
│   ├── utils.py
│   └── constants.py
└── storage/
```

### Сборка отдельного сервиса

```bash
cd services/telegram-bot
docker build -t media-telegram-bot .
```

### Логи

```bash
# Все сервисы
docker-compose logs -f

# Конкретный сервис
docker-compose logs -f telegram-bot
```

## Устранение неполадок

### Проблемы с подключением к Transmission

1. Проверьте доступность: `curl http://southnet-mac-server:9091`
2. Убедитесь в правильности настроек в `.env` файле
3. Проверьте сетевые настройки Docker

### Проблемы с хранилищами

1. Убедитесь что пути существуют на хосте
2. Проверьте права доступа к директориям
3. Проверьте монтирование в Docker: `docker-compose exec telegram-bot ls -la /hot-storage`

## Мониторинг

### Health Checks

```bash
curl http://localhost:8001/health  # Torrent Manager
curl http://localhost:8005/health  # Storage Monitor
```

### Метрики

Каждый сервис логирует в stdout. Для централизованного мониторинга можно использовать:
- ELK Stack
- Prometheus + Grafana
- Fluentd

## Безопасность

- Все токены хранятся в переменных окружения
- Контейнеры запускаются от непривилегированного пользователя
- Конфигурация монтируется в read-only режиме
- Регулярные health checks
