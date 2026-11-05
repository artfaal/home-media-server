"""Клиент для работы с Transmission"""
import base64
import logging
from typing import List, Optional, Dict, Any
from pathlib import Path

import transmission_rpc
from transmission_rpc import Torrent, Session

from shared.config import TransmissionConfig
from shared.models import TorrentInfo, TorrentStatus


class TransmissionService:
    """Сервис для работы с Transmission RPC"""
    
    def __init__(self, config: TransmissionConfig):
        self.config = config
        self.client: Optional[transmission_rpc.Client] = None
        self.logger = logging.getLogger("torrent-manager.transmission")
    
    async def connect(self):
        """Подключение к Transmission"""
        try:
            self.logger.info(f"Попытка подключения к Transmission:")
            self.logger.info(f"  Host: {self.config.host}")
            self.logger.info(f"  Port: {self.config.port}")
            self.logger.info(f"  Username: {self.config.username}")
            self.logger.info(f"  Password: {'***' if self.config.password else 'None'}")
            
            self.client = transmission_rpc.Client(
                host=self.config.host,
                port=self.config.port,
                username=self.config.username,
                password=self.config.password,
                timeout=30
            )
            
            # Проверяем подключение
            session = self.client.session_stats()
            self.logger.info(f"Подключение к Transmission успешно: {self.config.host}:{self.config.port}")
            return True
            
        except Exception as e:
            self.logger.error(f"Ошибка подключения к Transmission: {e}")
            self.logger.error(f"Тип ошибки: {type(e)}")
            raise
    
    async def disconnect(self):
        """Отключение от Transmission"""
        if self.client:
            self.client = None
            self.logger.info("Отключение от Transmission")
    
    def _ensure_connected(self):
        """Проверка подключения"""
        if not self.client:
            raise ConnectionError("Нет подключения к Transmission")
    
    def _torrent_to_info(self, torrent: Torrent) -> TorrentInfo:
        """Конвертация Transmission торрента в TorrentInfo"""
        try:
            # Определение статуса - используем безопасный доступ к атрибутам
            try:
                torrent_status = getattr(torrent, 'status', 'stopped')
                if hasattr(torrent, 'status_name'):
                    torrent_status = torrent.status_name
            except:
                torrent_status = 'stopped'
                
            status_map = {
                "stopped": TorrentStatus.PAUSED,
                "check pending": TorrentStatus.DOWNLOADING,
                "checking": TorrentStatus.DOWNLOADING,
                "download pending": TorrentStatus.DOWNLOADING,
                "downloading": TorrentStatus.DOWNLOADING,
                "seed pending": TorrentStatus.SEEDING,
                "seeding": TorrentStatus.SEEDING
            }
            
            status = status_map.get(torrent_status, TorrentStatus.PAUSED)
            
            # Проверяем ошибки
            try:
                if hasattr(torrent, 'error_string') and torrent.error_string:
                    status = TorrentStatus.ERROR
            except:
                pass
            
            # Безопасное извлечение размера - пробуем все возможные атрибуты
            total_size = 0
            size_attrs = ['total_size', 'sizeWhenDone', 'totalSize', 'size', 'length']
            for attr in size_attrs:
                try:
                    val = getattr(torrent, attr, None)
                    if val is not None and val > 0:
                        total_size = val
                        break
                except:
                    continue
            
            # Безопасное извлечение прогресса
            progress = 0.0
            try:
                progress = getattr(torrent, 'progress', 0.0)
                if progress is None:
                    progress = 0.0
            except:
                progress = 0.0
            
            # Безопасное извлечение ETA
            eta = None
            try:
                eta_obj = getattr(torrent, 'eta', None)
                if eta_obj and hasattr(eta_obj, 'total_seconds'):
                    eta = eta_obj.total_seconds()
            except:
                pass
            
            return TorrentInfo(
                id=str(getattr(torrent, 'id', 0)),
                name=getattr(torrent, 'name', 'Unknown'),
                status=status,
                progress=float(progress),
                download_dir=getattr(torrent, 'download_dir', ''),
                size=int(total_size),
                uploaded=int(getattr(torrent, 'uploaded_ever', 0) or 0),
                downloaded=int(getattr(torrent, 'downloaded_ever', 0) or 0),
                upload_ratio=float(getattr(torrent, 'ratio', 0.0) or 0.0),
                eta=eta,
                peers=int(getattr(torrent, 'peers_connected', 0) or 0),
                seeds=int(getattr(torrent, 'peers_sending_to_us', 0) or 0),
                created_date=getattr(torrent, 'date_created', None),
                completion_date=getattr(torrent, 'date_done', None)
            )
        except Exception as e:
            self.logger.error(f"Ошибка конвертации торрента: {e}")
            # Возвращаем минимальный объект в случае ошибки
            return TorrentInfo(
                id=str(getattr(torrent, 'id', 0)),
                name=getattr(torrent, 'name', 'Unknown'),
                status=TorrentStatus.ERROR,
                progress=0.0,
                download_dir='',
                size=0,
                uploaded=0,
                downloaded=0,
                upload_ratio=0.0,
                eta=None,
                peers=0,
                seeds=0,
                created_date=None,
                completion_date=None
            )
    
    async def get_torrents(self) -> List[TorrentInfo]:
        """Получить список всех торрентов"""
        self._ensure_connected()
        
        try:
            torrents = self.client.get_torrents()
            return [self._torrent_to_info(t) for t in torrents]
        except Exception as e:
            self.logger.error(f"Ошибка получения списка торрентов: {e}")
            raise
    
    async def get_torrent(self, torrent_id: str) -> Optional[TorrentInfo]:
        """Получить информацию о торренте"""
        self._ensure_connected()
        
        try:
            torrent = self.client.get_torrent(int(torrent_id))
            return self._torrent_to_info(torrent)
        except Exception as e:
            self.logger.error(f"Ошибка получения торрента {torrent_id}: {e}")
            return None
    
    async def add_torrent(
        self, 
        torrent_data: Optional[str] = None,
        magnet_link: Optional[str] = None,
        download_dir: Optional[str] = None,
        paused: bool = False
    ) -> TorrentInfo:
        """Добавить торрент"""
        self._ensure_connected()
        
        try:
            if torrent_data:
                # Декодируем base64 данные торрента
                torrent_binary = base64.b64decode(torrent_data)
                torrent = self.client.add_torrent(
                    torrent_binary,
                    download_dir=download_dir,
                    paused=paused
                )
            elif magnet_link:
                torrent = self.client.add_torrent(
                    magnet_link,
                    download_dir=download_dir,
                    paused=paused
                )
            else:
                raise ValueError("Необходимо указать torrent_data или magnet_link")
            
            self.logger.info(f"Торрент добавлен: {torrent.name}")
            return self._torrent_to_info(torrent)
            
        except Exception as e:
            self.logger.error(f"Ошибка добавления торрента: {e}")
            raise
    
    async def start_torrent(self, torrent_id: str) -> bool:
        """Запустить торрент"""
        self._ensure_connected()
        
        try:
            self.client.start_torrent(int(torrent_id))
            self.logger.info(f"Торрент {torrent_id} запущен")
            return True
        except Exception as e:
            self.logger.error(f"Ошибка запуска торрента {torrent_id}: {e}")
            return False
    
    async def stop_torrent(self, torrent_id: str) -> bool:
        """Остановить торрент"""
        self._ensure_connected()
        
        try:
            self.client.stop_torrent(int(torrent_id))
            self.logger.info(f"Торрент {torrent_id} остановлен")
            return True
        except Exception as e:
            self.logger.error(f"Ошибка остановки торрента {torrent_id}: {e}")
            return False
    
    async def remove_torrent(self, torrent_id: str, delete_data: bool = False) -> bool:
        """Удалить торрент"""
        self._ensure_connected()
        
        try:
            self.client.remove_torrent(int(torrent_id), delete_data=delete_data)
            self.logger.info(f"Торрент {torrent_id} удален (данные: {'удалены' if delete_data else 'сохранены'})")
            return True
        except Exception as e:
            self.logger.error(f"Ошибка удаления торрента {torrent_id}: {e}")
            return False
    
    async def move_torrent(self, torrent_id: str, new_location: str) -> bool:
        """Переместить торрент в другую директорию"""
        self._ensure_connected()
        
        try:
            self.logger.info(f"Попытка перемещения торрента {torrent_id} в {new_location}")
            # Передаем путь напрямую в Transmission (он проверит путь на своей стороне)
            # Увеличиваем timeout для больших файлов
            self.client.move_torrent_data(int(torrent_id), new_location, timeout=120)
            self.logger.info(f"Торрент {torrent_id} успешно перемещен в {new_location}")
            return True
        except Exception as e:
            self.logger.error(f"Ошибка перемещения торрента {torrent_id}: {e}")
            return False
    
    async def get_session_stats(self) -> Dict[str, Any]:
        """Получить статистику сессии"""
        self._ensure_connected()
        
        try:
            stats = self.client.session_stats()
            return {
                "download_speed": stats.download_speed,
                "upload_speed": stats.upload_speed,
                "active_torrent_count": stats.active_torrent_count,
                "paused_torrent_count": stats.paused_torrent_count,
                "torrent_count": stats.torrent_count
            }
        except Exception as e:
            self.logger.error(f"Ошибка получения статистики: {e}")
            return {}