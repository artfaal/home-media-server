"""Главный модуль Torrent Manager"""
import asyncio
import logging
import sys
from pathlib import Path
from contextlib import asynccontextmanager

sys.path.append(str(Path(__file__).parent.parent.parent))

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from shared.config import get_config
from shared.utils import setup_logging
from api.routes import setup_routes
from services.transmission_client import TransmissionService
from services.torrent_service import TorrentService
from services.notification_service import NotificationService
from services.torrent_monitor import TorrentMonitor


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Управление жизненным циклом приложения"""
    logger = app.state.logger
    logger.info("Запуск сервисов Torrent Manager...")
    
    try:
        # Проверяем подключение к Transmission
        await app.state.transmission_service.connect()
        logger.info("Подключение к Transmission установлено")
        
        # Запускаем мониторинг торрентов
        await app.state.torrent_monitor.start_monitoring(interval=30)
        logger.info("Мониторинг торрентов запущен")
        
        yield
        
    except Exception as e:
        logger.error(f"Ошибка при запуске сервисов: {e}")
        raise
    finally:
        logger.info("Остановка Torrent Manager...")
        
        # Останавливаем мониторинг
        await app.state.torrent_monitor.stop_monitoring()
        
        # Отключаемся от Transmission
        await app.state.transmission_service.disconnect()


def create_app() -> FastAPI:
    """Создание FastAPI приложения"""
    config = get_config()
    logger = setup_logging("torrent-manager")
    
    logger.info("Инициализация Torrent Manager...")
    
    app = FastAPI(
        title="Torrent Manager",
        description="Сервис управления торрентами через Transmission",
        version="1.0.0",
        lifespan=lifespan
    )
    
    # CORS middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    
    # Инициализация сервисов
    transmission_service = TransmissionService(config.transmission)
    torrent_service = TorrentService(transmission_service, config)
    notification_service = NotificationService()
    torrent_monitor = TorrentMonitor(transmission_service, notification_service)
    
    # Добавляем сервисы в состояние приложения
    app.state.transmission_service = transmission_service
    app.state.torrent_service = torrent_service
    app.state.notification_service = notification_service
    app.state.torrent_monitor = torrent_monitor
    app.state.config = config
    app.state.logger = logger
    
    # Настройка маршрутов
    setup_routes(app)
    
    logger.info("Torrent Manager готов к работе")
    return app


app = create_app()


if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=False,
        log_level="info"
    )