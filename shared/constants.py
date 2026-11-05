"""Константы для всех сервисов"""

# API endpoints - динамически загружаются из конфигурации
def get_api_endpoints():
    """Получить endpoints из конфигурации"""
    from shared.config import get_config
    config = get_config()

    return {
        "TORRENT_MANAGER": "http://torrent-manager:8000",
        "TELEGRAM_BOT": "http://telegram-bot:8000",
        "STORAGE_MONITOR": config.services.storage_monitor.url
    }

# Для обратной совместимости
API_ENDPOINTS = {
    "TORRENT_MANAGER": "http://torrent-manager:8000",
    "TELEGRAM_BOT": "http://telegram-bot:8000",
    "STORAGE_MONITOR": "http://192.168.2.100:8005"  # Fallback
}

# Порты сервисов
SERVICE_PORTS = {
    "TELEGRAM_BOT": 8000,
    "TORRENT_MANAGER": 8001,
    "STORAGE_MONITOR": 8005
}

# Расширения файлов
VIDEO_EXTENSIONS = {
    '.mp4', '.mkv', '.avi', '.mov', '.wmv', '.flv',
    '.webm', '.m4v', '.mpg', '.mpeg', '.3gp', '.f4v'
}

AUDIO_EXTENSIONS = {
    '.mp3', '.flac', '.wav', '.aac', '.ogg', '.m4a',
    '.wma', '.opus', '.ac3', '.eac3', '.dts'
}

SUBTITLE_EXTENSIONS = {
    '.srt', '.vtt', '.ass', '.ssa', '.sub', '.idx'
}

# Кодеки для конвертации
AUDIO_CODECS = {
    'EAC3': 'eac-3',
    'AC3': 'ac-3',
    'AAC': 'aac',
    'MP3': 'mp3',
    'FLAC': 'flac'
}

VIDEO_CODECS = {
    'H264': 'h264',
    'H265': 'hevc',
    'VP9': 'vp9',
    'AV1': 'av01'
}

# Качество конвертации
QUALITY_PRESETS = {
    'low': {
        'video_bitrate': '2M',
        'audio_bitrate': '128k',
        'crf': 28
    },
    'medium': {
        'video_bitrate': '4M',
        'audio_bitrate': '192k',
        'crf': 23
    },
    'high': {
        'video_bitrate': '8M',
        'audio_bitrate': '320k',
        'crf': 18
    },
    'ultra': {
        'video_bitrate': '16M',
        'audio_bitrate': '512k',
        'crf': 15
    }
}

# Размеры файлов
FILE_SIZE_LIMITS = {
    'MAX_TORRENT_FILE': 50 * 1024 * 1024,  # 50MB
    'MAX_VIDEO_SIZE': 50 * 1024 * 1024 * 1024,  # 50GB
    'MIN_VIDEO_SIZE': 100 * 1024 * 1024,  # 100MB
}

# Таймауты
TIMEOUTS = {
    'HTTP_REQUEST': 30,
    'TORRENT_OPERATION': 300,  # 5 минут
    'CONVERSION': 3600,  # 1 час
    'SERVICE_STARTUP': 60
}

# Сообщения Telegram
TELEGRAM_MESSAGES = {
    'WELCOME': "🏠 Добро пожаловать в домашний медиа-сервер!",
    'TORRENT_ADDED': "✅ Торрент добавлен: {name}",
    'TORRENT_COMPLETED': "🎉 Загрузка завершена: {name}",
    'TORRENT_ERROR': "❌ Ошибка с торрентом: {name}\n{error}",
    'STORAGE_WARNING': "⚠️ Место на диске {storage} заканчивается: {used}%",
    'STORAGE_CRITICAL': "🚨 Критически мало места на {storage}: {used}%",
}

# Регулярные выражения для определения контента
CONTENT_PATTERNS = {
    'SERIES': [
        r'[Ss]\d{1,2}[Ee]\d{1,2}',  # S01E01
        r'[Ss]eason\s*\d{1,2}',     # Season 1
        r'\d{1,2}x\d{1,2}',         # 1x01
        r'[Ee]pisode\s*\d{1,2}',    # Episode 1
    ],
    'MOVIE': [
        r'\b(19|20)\d{2}\b',        # Год
        r'\bBluRay\b',              # BluRay
        r'\bDVD\b',                 # DVD
        r'\b(720p|1080p|4K|2160p)\b',  # Качество
    ]
}

# Конфигурация по умолчанию
DEFAULT_CONFIG = {
    'services': {
        'storage_monitor': {
            'check_interval': 3600,
            'warning_threshold': 90,
            'critical_threshold': 95
        }
    }
}