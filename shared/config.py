"""Общая система конфигурации для всех сервисов"""
import os
from typing import Optional
from pydantic import BaseModel, Field


class TelegramConfig(BaseModel):
    token: str
    user_id: Optional[int] = None


class TransmissionConfig(BaseModel):
    host: str = "southnet.local"
    port: int = 9091
    username: Optional[str] = None
    password: Optional[str] = None


class StorageLocationConfig(BaseModel):
    series: str
    movies: str
    other: Optional[str] = None


class StorageConfig(BaseModel):
    hot: StorageLocationConfig
    warm: StorageLocationConfig
    cold: StorageLocationConfig


class StorageMonitorConfig(BaseModel):
    check_interval: int = 3600
    warning_threshold: int = 90
    critical_threshold: int = 95
    url: str = "http://192.168.2.100:8005"


class ServicesConfig(BaseModel):
    storage_monitor: StorageMonitorConfig = StorageMonitorConfig()


class Config(BaseModel):
    telegram: TelegramConfig
    transmission: TransmissionConfig
    storage: StorageConfig
    services: ServicesConfig = ServicesConfig()


def load_config_from_env() -> Config:
    """Загрузить конфигурацию из переменных окружения"""

    # Telegram Configuration
    telegram_config = TelegramConfig(
        token=os.getenv("TELEGRAM_BOT_TOKEN", ""),
        user_id=int(os.getenv("TELEGRAM_USER_ID", "0")) if os.getenv("TELEGRAM_USER_ID") else None
    )

    # Transmission Configuration
    transmission_config = TransmissionConfig(
        host=os.getenv("TRANSMISSION_HOST", "southnet.local"),
        port=int(os.getenv("TRANSMISSION_PORT", "9091")),
        username=os.getenv("TRANSMISSION_USERNAME"),
        password=os.getenv("TRANSMISSION_PASSWORD")
    )

    # Storage Configuration
    hot_storage = StorageLocationConfig(
        series=os.getenv("HOT_STORAGE_SERIES", "/Users/southnet-mac-server/Downloads/series"),
        movies=os.getenv("HOT_STORAGE_MOVIES", "/Users/southnet-mac-server/Downloads/movies"),
        other=os.getenv("HOT_STORAGE_OTHER", "/Users/southnet-mac-server/Downloads/other")
    )

    warm_storage = StorageLocationConfig(
        series=os.getenv("WARM_STORAGE_SERIES", "/Volumes/stuff/series/"),
        movies=os.getenv("WARM_STORAGE_MOVIES", "/Volumes/stuff/movies/"),
        other=None
    )

    cold_storage = StorageLocationConfig(
        series=os.getenv("COLD_STORAGE_SERIES", "/Volumes/cold/series/"),
        movies=os.getenv("COLD_STORAGE_MOVIES", "/Volumes/cold/movies/"),
        other=None
    )

    storage_config = StorageConfig(
        hot=hot_storage,
        warm=warm_storage,
        cold=cold_storage
    )

    # Services Configuration
    storage_monitor_config = StorageMonitorConfig(
        check_interval=int(os.getenv("STORAGE_MONITOR_CHECK_INTERVAL", "3600")),
        warning_threshold=int(os.getenv("STORAGE_MONITOR_WARNING_THRESHOLD", "90")),
        critical_threshold=int(os.getenv("STORAGE_MONITOR_CRITICAL_THRESHOLD", "95")),
        url=os.getenv("STORAGE_MONITOR_URL", "http://192.168.2.100:8005")
    )

    services_config = ServicesConfig(
        storage_monitor=storage_monitor_config
    )

    return Config(
        telegram=telegram_config,
        transmission=transmission_config,
        storage=storage_config,
        services=services_config
    )


# Глобальная переменная для кэширования конфигурации
_config_cache: Optional[Config] = None


def get_config() -> Config:
    """Получить закэшированную конфигурацию"""
    global _config_cache
    if _config_cache is None:
        _config_cache = load_config_from_env()
    return _config_cache


def reload_config() -> Config:
    """Перезагрузить конфигурацию"""
    global _config_cache
    _config_cache = None
    return get_config()