"""Сервис уведомлений"""
import logging
import asyncio
from typing import Dict, Set, Optional
from datetime import datetime

import aiohttp
from shared.models import NotificationData, NotificationType, TorrentStatus
from shared.constants import API_ENDPOINTS


class NotificationService:
    """Сервис для отправки уведомлений в Telegram Bot"""
    
    def __init__(self):
        self.logger = logging.getLogger("torrent-manager.notifications")
        self.telegram_bot_url = API_ENDPOINTS["TELEGRAM_BOT"]
        
    async def send_notification(self, notification: NotificationData) -> bool:
        """Отправить уведомление в Telegram Bot"""
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    f"{self.telegram_bot_url}/api/v1/notify",
                    json=notification.model_dump(mode='json'),
                    timeout=aiohttp.ClientTimeout(total=10)
                ) as response:
                    if response.status == 200:
                        self.logger.info(f"Уведомление отправлено: {notification.type}")
                        return True
                    else:
                        self.logger.error(f"Ошибка отправки уведомления: {response.status}")
                        return False
                        
        except Exception as e:
            self.logger.error(f"Ошибка при отправке уведомления: {e}")
            return False
    
    async def send_torrent_completed_notification(
        self, 
        torrent_id: str, 
        torrent_name: str, 
        file_path: str,
        size: int,
        download_time: int
    ) -> bool:
        """Отправить уведомление о завершении загрузки торрента"""
        
        # Форматируем размер
        size_mb = size / (1024 * 1024)
        size_gb = size / (1024 * 1024 * 1024)
        
        if size_gb >= 1:
            size_str = f"{size_gb:.2f} GB"
        else:
            size_str = f"{size_mb:.1f} MB"
        
        notification = NotificationData(
            type=NotificationType.TORRENT_COMPLETED,
            title="🎉 Загрузка завершена!",
            message=(
                f"📁 <b>{torrent_name}</b>\n\n"
                f"📊 Размер: {size_str}\n"
                f"📂 Путь: {file_path}"
            ),
            torrent_id=torrent_id,
            torrent_name=torrent_name,
            file_path=file_path,
            size=size,
            download_time=download_time
        )
        
        return await self.send_notification(notification)
    
    async def send_torrent_error_notification(
        self, 
        torrent_id: str, 
        torrent_name: str, 
        error_message: str
    ) -> bool:
        """Отправить уведомление об ошибке торрента"""
        
        notification = NotificationData(
            type=NotificationType.TORRENT_ERROR,
            title="❌ Ошибка торрента",
            message=(
                f"📁 <b>{torrent_name}</b>\n\n"
                f"🚫 Ошибка: {error_message}\n\n"
                f"Проверьте торрент в списке активных загрузок."
            ),
            torrent_id=torrent_id,
            torrent_name=torrent_name
        )
        
        return await self.send_notification(notification)