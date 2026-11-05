"""Главный модуль Telegram Bot Controller"""
import asyncio
import logging
import sys
from pathlib import Path
from contextlib import asynccontextmanager

sys.path.append(str(Path(__file__).parent.parent.parent))

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from shared.config import get_config
from shared.utils import setup_logging
from shared.constants import SERVICE_PORTS
from bot.handlers import setup_handlers
from bot.middleware import AuthMiddleware
from api.routes import router as api_router, set_bot_instance


# Глобальные переменные
bot: Bot = None
dp: Dispatcher = None
polling_task: asyncio.Task = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Управление жизненным циклом приложения"""
    global bot, dp, polling_task
    
    logger = app.state.logger
    logger.info("Запуск Telegram Bot Controller...")
    
    try:
        config = get_config()
        
        logger.info(f"Токен Telegram: {'***' if config.telegram.token else 'ПУСТОЙ'}")
        logger.info(f"Длина токена: {len(config.telegram.token) if config.telegram.token else 0}")
        
        # Создание бота и диспетчера
        bot = Bot(
            token=config.telegram.token,
            default=DefaultBotProperties(parse_mode=ParseMode.HTML)
        )
        
        dp = Dispatcher()
        
        # Настройка middleware
        dp.message.middleware(AuthMiddleware(config.telegram.user_id))
        dp.callback_query.middleware(AuthMiddleware(config.telegram.user_id))
        
        # Настройка handlers
        setup_handlers(dp)
        
        # Настройка API
        set_bot_instance(bot)
        
        # Запуск polling в фоновой задаче
        polling_task = asyncio.create_task(dp.start_polling(bot))
        
        logger.info("Бот запущен и готов к работе")
        
        yield
        
    except Exception as e:
        logger.error(f"Ошибка запуска бота: {e}")
        raise
    finally:
        logger.info("Остановка Telegram Bot Controller...")
        
        if polling_task:
            polling_task.cancel()
            try:
                await polling_task
            except asyncio.CancelledError:
                pass
                
        if bot:
            await bot.session.close()


def create_app() -> FastAPI:
    """Создание FastAPI приложения"""
    logger = setup_logging("telegram-bot")
    
    app = FastAPI(
        title="Telegram Bot Controller",
        description="API для управления Telegram ботом и получения уведомлений",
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
    
    # Добавляем logger в состояние приложения
    app.state.logger = logger
    
    # Подключение API маршрутов
    app.include_router(api_router, prefix="/api/v1")
    
    return app


app = create_app()


if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=SERVICE_PORTS["TELEGRAM_BOT"],
        reload=False,
        log_level="info"
    )