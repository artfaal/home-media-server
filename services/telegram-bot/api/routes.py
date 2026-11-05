"""API routes для Telegram Bot"""
import logging
from typing import Dict, Any

from fastapi import APIRouter, HTTPException, Request
from aiogram import Bot

from shared.models import NotificationData, ApiResponse
from shared.config import get_config


logger = logging.getLogger("telegram-bot.api")
router = APIRouter()

# Глобальная переменная для бота (будет установлена при инициализации)
bot_instance: Bot = None
# Хранилище последнего активного пользователя
last_active_user_id: int = None


def set_bot_instance(bot: Bot):
    """Установить экземпляр бота для API"""
    global bot_instance
    bot_instance = bot


def get_bot() -> Bot:
    """Получить экземпляр бота"""
    if bot_instance is None:
        raise HTTPException(status_code=500, detail="Bot instance not initialized")
    return bot_instance


def set_last_active_user(user_id: int):
    """Установить последнего активного пользователя"""
    global last_active_user_id
    last_active_user_id = user_id


def get_last_active_user() -> int:
    """Получить ID последнего активного пользователя"""
    return last_active_user_id


@router.post("/notify")
async def receive_notification(notification: NotificationData):
    """Получить уведомление от других сервисов"""
    try:
        bot = get_bot()
        config = get_config()
        
        # Получаем ID пользователя из конфигурации или последнего активного пользователя
        user_id = config.telegram.user_id or get_last_active_user()
        if not user_id:
            logger.error("User ID не настроен в конфигурации и нет активных пользователей")
            raise HTTPException(status_code=400, detail="No active user found")
        
        # Отправляем уведомление пользователю
        await bot.send_message(
            chat_id=user_id,
            text=f"{notification.title}\n\n{notification.message}",
            parse_mode="HTML"
        )
        
        logger.info(f"Уведомление отправлено пользователю {user_id}: {notification.type}")
        
        return ApiResponse(
            success=True,
            message="Уведомление отправлено"
        )
        
    except Exception as e:
        logger.error(f"Ошибка отправки уведомления: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/health")
async def health_check():
    """Проверка здоровья API"""
    return {"status": "healthy", "service": "telegram-bot-api"}


@router.get("/status")
async def get_status():
    """Получить статус бота"""
    try:
        bot = get_bot()
        config = get_config()
        
        # Проверяем статус бота
        bot_info = await bot.get_me()
        
        return ApiResponse(
            success=True,
            message="Статус получен",
            data={
                "bot_username": bot_info.username,
                "bot_id": bot_info.id,
                "configured_user_id": config.telegram.user_id,
                "bot_running": True
            }
        )
        
    except Exception as e:
        logger.error(f"Ошибка получения статуса: {e}")
        raise HTTPException(status_code=500, detail=str(e))