"""Middleware для бота"""
from typing import Callable, Dict, Any, Awaitable, Optional
from aiogram import BaseMiddleware
from aiogram.types import Message, CallbackQuery


class AuthMiddleware(BaseMiddleware):
    """Middleware для авторизации пользователей"""
    
    def __init__(self, allowed_user_id: Optional[int] = None):
        super().__init__()
        self.allowed_user_id = allowed_user_id
    
    async def __call__(
        self,
        handler: Callable[[Message, Dict[str, Any]], Awaitable[Any]],
        event: Message | CallbackQuery,
        data: Dict[str, Any]
    ) -> Any:
        user_id = event.from_user.id
        
        # Если пользователь не установлен, устанавливаем первого пользователя
        if self.allowed_user_id is None:
            self.allowed_user_id = user_id
            # Здесь можно обновить конфиг с user_id
        
        # Проверяем авторизацию
        if self.allowed_user_id and user_id != self.allowed_user_id:
            if isinstance(event, Message):
                await event.answer("❌ У вас нет доступа к этому боту")
            return
        
        return await handler(event, data)