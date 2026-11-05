# Техническое задание: Домашний медиа-сервер

## Общие требования

### Архитектура
- Микросервисная архитектура на Docker контейнерах
- Сборка для платформ: linux/amd64, linux/arm64, darwin/amd64, darwin/arm64
- Развертывание через docker-compose
- Python 3.12
- Логирование в stdout для каждого сервиса
- Общение между контейнерами через Docker network
- Один общий конфигурационный файл

### Telegram Bot
- Токен: $TOKEN
- Работа только с одним пользователем (без авторизации)
- Управление через личные сообщения

### Transmission
- Подключение к существующему сервису: `http://southnet-mac-server:9091`
- Управление только торрентами (не сервисом)
- Поддержка .torrent файлов и ссылок

## Структура хранилищ

### Hot Storage (внутренний SSD)
- Сериалы: `/Users/southnet-mac-server/Downloads/series`
- Фильмы: `/Users/southnet-mac-server/Downloads/movies`
- Остальное: `/Users/southnet-mac-server/Downloads/other`

### Warm Storage (внешний NVMe)
- Сериалы: `/Volumes/stuff/series/`
- Фильмы: `/Volumes/stuff/movies/`

### Cold Storage (HDD 6TB)
- Сериалы: `/Volumes/cold/series/`
- Фильмы: `/Volumes/cold/movies/`

## Микросервисы

### 1. Telegram Bot Controller (`telegram-bot`)
**Функции:**
- Главный контроллер системы
- Обработка команд пользователя
- Интерфейс для управления всеми сервисами
- Отправка уведомлений

**Команды:**
- Загрузка торрентов (файл/ссылка)
- Выбор хранилища через inline кнопки
- Управление торрентами
- Перемещение между хранилищами
- Мониторинг статуса

### 2. Torrent Manager (`torrent-manager`)
**Функции:**
- Управление Transmission API
- Добавление/удаление торрентов
- Определение типа контента (фильм/сериал)
- Предложение подходящего хранилища
- Мониторинг прогресса загрузки
- Перемещение между хранилищами

**API endpoints:**
- `POST /add-torrent` - добавить торрент
- `GET /torrents` - список торрентов
- `POST /move-torrent` - переместить торрент
- `DELETE /torrent/{id}` - удалить торрент

### 3. Storage Monitor (`storage-monitor`)
**Функции:**
- Мониторинг свободного места на всех дисках
- Уведомления при критически низком месте
- Статистика использования хранилищ

## Конфигурация

### Общий конфигурационный файл (`config.yaml`)
```yaml
telegram:
  token: "YOUR_TELEGRAM_BOT_TOKEN"
  user_id: null  # ID пользователя (получается автоматически)

transmission:
  host: "southnet-mac-server"
  port: 9091
  username: null
  password: null

plex:
  host: "localhost"
  port: 32400
  token: ""  # Plex token

storage:
  hot:
    series: "/Users/southnet-mac-server/Downloads/series"
    movies: "/Users/southnet-mac-server/Downloads/movies"
    other: "/Users/southnet-mac-server/Downloads/other"
  warm:
    series: "/Volumes/stuff/series/"
    movies: "/Volumes/stuff/movies/"
  cold:
    series: "/Volumes/cold/series/"
    movies: "/Volumes/cold/movies/"

services:
  plex_monitor:
    check_interval: 300  # 5 минут
    wait_after_download: 10  # 10 секунд

  cleanup_manager:
    suggest_move_after: 86400  # 24 часа
    auto_move_after: 604800    # 7 дней

  converter:
    keep_original: false
    quality_preset: "high"
    max_file_size_gb: 10

  storage_monitor:
    check_interval: 3600  # 1 час
    warning_threshold: 90  # %
    critical_threshold: 95  # %
```

## Docker Compose структура

```yaml
version: '3.8'

services:
  telegram-bot:
    build: ./services/telegram-bot
    volumes:
      - ./config.yaml:/app/config.yaml
      - ./storage:/storage
    depends_on:
      - torrent-manager
      - plex-monitor
      - media-converter
      - cleanup-manager
      - storage-monitor

  torrent-manager:
    build: ./services/torrent-manager
    volumes:
      - ./config.yaml:/app/config.yaml
      - ./storage:/storage
    ports:
      - "8001:8000"

  plex-monitor:
    build: ./services/plex-monitor
    volumes:
      - ./config.yaml:/app/config.yaml
      - ./storage:/storage
    ports:
      - "8002:8000"

  media-converter:
    build: ./services/media-converter
    volumes:
      - ./config.yaml:/app/config.yaml
      - ./storage:/storage
    ports:
      - "8003:8000"

  cleanup-manager:
    build: ./services/cleanup-manager
    volumes:
      - ./config.yaml:/app/config.yaml
      - ./storage:/storage
    ports:
      - "8004:8000"

  storage-monitor:
    build: ./services/storage-monitor
    volumes:
      - ./config.yaml:/app/config.yaml
      - ./storage:/storage
    ports:
      - "8005:8000"

networks:
  default:
    driver: bridge
```

## Технические требования

### Зависимости
- Python 3.12
- aiogram (Telegram Bot API)
- transmission-rpc (Transmission API)
- plexapi (Plex API)
- ffmpeg (конвертация видео)
- FastAPI (для API между сервисами)
- PyYAML (конфигурация)
- psutil (мониторинг дисков)

### Структура проекта
```
home-media-server/
├── docker-compose.yml
├── config.yaml
├── services/
│   ├── telegram-bot/
│   ├── torrent-manager/
│   ├── plex-monitor/
│   ├── media-converter/
│   ├── cleanup-manager/
│   └── storage-monitor/
├── shared/
│   ├── config.py
│   ├── utils.py
│   └── models.py
└── storage/
    ├── hot/
    ├── warm/
    └── cold/
```

## Этапы разработки

1. **Настройка окружения и базовой структуры**
2. **Telegram Bot Controller** (базовый функционал)
3. **Torrent Manager** (управление торрентами)
4. **Plex Monitor** (мониторинг библиотеки)
5. **Media Converter** (конвертация файлов)
6. **Cleanup Manager** (управление просмотренным контентом)
7. **Storage Monitor** (мониторинг дисков)
8. **Интеграция и тестирование**

## Критерии готовности

Каждый сервис должен быть:
- Самодостаточным
- Функциональным
- Готовым к продакшену
- Легко масштабируемым
- Минимально зависимым от других сервисов
