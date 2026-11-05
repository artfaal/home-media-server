"""Сервис мониторинга торрентов"""
import asyncio
import logging
from typing import Dict, Set, Optional
from datetime import datetime

from shared.models import TorrentStatus
from .transmission_client import TransmissionService
from .notification_service import NotificationService


class TorrentMonitor:
    """Мониторинг изменений статусов торрентов"""
    
    def __init__(self, transmission_service: TransmissionService, notification_service: NotificationService):
        self.transmission = transmission_service
        self.notifications = notification_service
        self.logger = logging.getLogger("torrent-manager.monitor")
        
        # Состояние торрентов для отслеживания изменений
        self.torrent_states: Dict[str, Dict] = {}
        self.monitoring = False
        self.monitor_task: Optional[asyncio.Task] = None
        
    async def start_monitoring(self, interval: int = 60):
        """Запустить мониторинг торрентов"""
        if self.monitoring:
            self.logger.warning("Мониторинг уже запущен")
            return
            
        self.monitoring = True
        self.monitor_task = asyncio.create_task(self._monitor_loop(interval))
        self.logger.info(f"Мониторинг торрентов запущен (интервал: {interval}с)")
        
    async def stop_monitoring(self):
        """Остановить мониторинг торрентов"""
        self.monitoring = False
        if self.monitor_task:
            self.monitor_task.cancel()
            try:
                await self.monitor_task
            except asyncio.CancelledError:
                pass
        self.logger.info("Мониторинг торрентов остановлен")
        
    async def _monitor_loop(self, interval: int):
        """Основной цикл мониторинга"""
        while self.monitoring:
            try:
                await self._check_torrent_changes()
                await asyncio.sleep(interval)
            except asyncio.CancelledError:
                break
            except Exception as e:
                self.logger.error(f"Ошибка в цикле мониторинга: {e}")
                await asyncio.sleep(interval)
                
    async def _check_torrent_changes(self):
        """Проверить изменения в торрентах"""
        try:
            # Получаем текущий список торрентов
            current_torrents = await self.transmission.get_torrents()
            
            for torrent in current_torrents:
                torrent_id = torrent.id
                current_state = {
                    'id': torrent.id,
                    'name': torrent.name,
                    'status': torrent.status,
                    'progress': torrent.progress,
                    'download_dir': torrent.download_dir,
                    'size': torrent.size,
                    'uploaded': torrent.uploaded,
                    'downloaded': torrent.downloaded,
                    'completion_date': torrent.completion_date
                }
                
                # Проверяем изменения статуса
                if torrent_id in self.torrent_states:
                    old_state = self.torrent_states[torrent_id]
                    await self._handle_status_change(old_state, current_state)
                else:
                    # Новый торрент
                    self.logger.info(f"Новый торрент обнаружен: {torrent.name}")
                
                # Обновляем состояние
                self.torrent_states[torrent_id] = current_state
                
            # Удаляем торренты которых больше нет
            current_ids = {t.id for t in current_torrents}
            removed_ids = set(self.torrent_states.keys()) - current_ids
            for removed_id in removed_ids:
                removed_torrent = self.torrent_states.pop(removed_id)
                self.logger.info(f"Торрент удален: {removed_torrent['name']}")
                
        except Exception as e:
            self.logger.error(f"Ошибка проверки торрентов: {e}")
            
    async def _handle_status_change(self, old_state: Dict, new_state: Dict):
        """Обработать изменение статуса торрента"""
        old_status = old_state['status']
        new_status = new_state['status']
        
        # Торрент завершился
        if (old_status != TorrentStatus.COMPLETED and 
            new_status == TorrentStatus.COMPLETED and
            new_state['progress'] >= 100.0):
            
            await self._handle_torrent_completion(old_state, new_state)
            
        # Торрент получил ошибку
        elif (old_status != TorrentStatus.ERROR and 
              new_status == TorrentStatus.ERROR):
              
            await self._handle_torrent_error(new_state)
            
        # Торрент начал сидировать (после завершения загрузки)
        elif (old_status == TorrentStatus.DOWNLOADING and 
              new_status == TorrentStatus.SEEDING and
              new_state['progress'] >= 100.0):
              
            await self._handle_torrent_completion(old_state, new_state)
            
    async def _handle_torrent_completion(self, old_state: Dict, new_state: Dict):
        """Обработать завершение загрузки торрента"""
        torrent_id = new_state['id']
        torrent_name = new_state['name']
        file_path = new_state['download_dir']
        size = new_state['size']
        
        # Вычисляем приблизительное время загрузки
        # (это приблизительная оценка, точное время требует дополнительного отслеживания)
        download_time = 3600  # Заглушка: 1 час
        
        self.logger.info(f"Торрент завершён: {torrent_name}")
        
        # Отправляем уведомление
        success = await self.notifications.send_torrent_completed_notification(
            torrent_id=torrent_id,
            torrent_name=torrent_name,
            file_path=file_path,
            size=size,
            download_time=download_time
        )
        
        if not success:
            self.logger.error(f"Не удалось отправить уведомление о завершении: {torrent_name}")
            
    async def _handle_torrent_error(self, torrent_state: Dict):
        """Обработать ошибку торрента"""
        torrent_id = torrent_state['id']
        torrent_name = torrent_state['name']
        
        self.logger.warning(f"Торрент с ошибкой: {torrent_name}")
        
        # Отправляем уведомление об ошибке
        success = await self.notifications.send_torrent_error_notification(
            torrent_id=torrent_id,
            torrent_name=torrent_name,
            error_message="Торрент получил статус ошибки"
        )
        
        if not success:
            self.logger.error(f"Не удалось отправить уведомление об ошибке: {torrent_name}")
            
    def get_monitoring_status(self) -> Dict:
        """Получить статус мониторинга"""
        return {
            "monitoring": self.monitoring,
            "tracked_torrents": len(self.torrent_states),
            "torrents": list(self.torrent_states.keys())
        }