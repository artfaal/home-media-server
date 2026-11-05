"""Сервис управления торрентами"""
import re
import logging
from typing import List, Optional, Dict, Any
from pathlib import Path

from shared.config import Config
from shared.models import (
    TorrentInfo, AddTorrentRequest, MoveTorrentRequest, 
    ContentType, StorageType
)
from shared.utils import detect_content_type, detect_storage_type
from .transmission_client import TransmissionService


class TorrentService:
    """Высокоуровневый сервис управления торрентами"""
    
    def __init__(self, transmission_service: TransmissionService, config: Config):
        self.transmission = transmission_service
        self.config = config
        self.logger = logging.getLogger("torrent-manager.service")
    
    def _get_download_path(self, storage_type: StorageType, content_type: ContentType) -> str:
        """Получить путь для загрузки"""
        storage_config = getattr(self.config.storage, storage_type.value)
        
        if content_type == ContentType.MOVIE:
            return storage_config.movies
        elif content_type == ContentType.SERIES:
            return storage_config.series
        else:
            # Для other используем movies или other если есть
            return getattr(storage_config, 'other', storage_config.movies)
    
    def _detect_content_from_name(self, name: str) -> ContentType:
        """Определить тип контента по имени"""
        name_lower = name.lower()
        
        # Паттерны для сериалов
        series_patterns = [
            r's\d{1,2}e\d{1,2}',  # S01E01
            r'season\s*\d{1,2}',  # Season 1
            r'\d{1,2}x\d{1,2}',   # 1x01
            r'episode\s*\d{1,2}', # Episode 1
            r'complete\s*series', # Complete Series
        ]
        
        for pattern in series_patterns:
            if re.search(pattern, name_lower):
                return ContentType.SERIES
        
        # Паттерны для фильмов
        movie_patterns = [
            r'\b(19|20)\d{2}\b',        # Год
            r'\b(bluray|brrip|dvdrip)\b', # Качество
            r'\b(720p|1080p|4k|2160p)\b', # Разрешение
        ]
        
        for pattern in movie_patterns:
            if re.search(pattern, name_lower):
                return ContentType.MOVIE
        
        return ContentType.OTHER
    
    async def add_torrent(self, request: AddTorrentRequest) -> TorrentInfo:
        """Добавить торрент"""
        try:
            # Если путь не указан, определяем автоматически
            if not hasattr(request, 'download_dir') or not request.download_dir:
                # Определяем тип контента если не указан
                if request.content_type == ContentType.OTHER:
                    # Пытаемся определить по данным торрента
                    if request.magnet_link:
                        name = self._extract_name_from_magnet(request.magnet_link)
                        request.content_type = self._detect_content_from_name(name)
                
                # Используем hot storage по умолчанию
                request.download_dir = self._get_download_path(StorageType.HOT, request.content_type)
            
            # Добавляем торрент через Transmission (он сам проверит путь на сервере)
            torrent = await self.transmission.add_torrent(
                torrent_data=request.torrent_data,
                magnet_link=request.magnet_link,
                download_dir=request.download_dir,
                paused=request.start_paused
            )
            
            self.logger.info(f"Торрент добавлен: {torrent.name} -> {request.download_dir}")
            return torrent
            
        except Exception as e:
            self.logger.error(f"Ошибка добавления торрента: {e}")
            raise
    
    def _extract_name_from_magnet(self, magnet_link: str) -> str:
        """Извлечь имя из magnet ссылки"""
        try:
            import urllib.parse
            parsed = urllib.parse.parse_qs(magnet_link.split('?')[1])
            return parsed.get('dn', ['Unknown'])[0]
        except:
            return 'Unknown'
    
    async def get_torrents(self, status_filter: Optional[str] = None) -> List[TorrentInfo]:
        """Получить список торрентов с фильтрацией"""
        torrents = await self.transmission.get_torrents()
        
        if status_filter:
            torrents = [t for t in torrents if t.status.value == status_filter]
        
        return torrents
    
    async def get_torrent(self, torrent_id: str) -> Optional[TorrentInfo]:
        """Получить информацию о торренте"""
        return await self.transmission.get_torrent(torrent_id)
    
    async def control_torrent(self, torrent_id: str, action: str) -> bool:
        """Управление торрентом (start/stop/remove)"""
        if action == "start":
            return await self.transmission.start_torrent(torrent_id)
        elif action == "stop":
            return await self.transmission.stop_torrent(torrent_id)
        elif action == "remove":
            return await self.transmission.remove_torrent(torrent_id, delete_data=False)
        elif action == "remove_data":
            return await self.transmission.remove_torrent(torrent_id, delete_data=True)
        else:
            raise ValueError(f"Неизвестное действие: {action}")
    
    async def move_torrent(self, request: MoveTorrentRequest) -> bool:
        """Переместить торрент"""
        try:
            # Получаем информацию о торренте
            torrent = await self.get_torrent(request.torrent_id)
            if not torrent:
                raise ValueError(f"Торрент {request.torrent_id} не найден")
            
            current_storage = detect_storage_type(torrent.download_dir)
            
            # Проверяем, что новый путь абсолютный
            if not request.new_location.startswith('/'):
                raise ValueError(f"Путь должен быть абсолютным: {request.new_location}")
            
            new_path = request.new_location
            
            # Перемещаем торрент
            success = await self.transmission.move_torrent(request.torrent_id, new_path)
            
            if success:
                new_storage = detect_storage_type(new_path)
                self.logger.info(
                    f"Торрент {torrent.name} перемещен: "
                    f"{current_storage.value} -> {new_storage.value}"
                )
            
            return success
            
        except Exception as e:
            self.logger.error(f"Ошибка перемещения торрента {request.torrent_id}: {e}")
            return False
    
    async def get_statistics(self) -> Dict[str, Any]:
        """Получить статистику торрентов"""
        try:
            torrents = await self.get_torrents()
            session_stats = await self.transmission.get_session_stats()
            
            # Группировка по статусам
            status_counts = {}
            for torrent in torrents:
                status = torrent.status.value
                status_counts[status] = status_counts.get(status, 0) + 1
            
            # Группировка по хранилищам
            storage_counts = {}
            total_size_by_storage = {}
            
            for torrent in torrents:
                storage = detect_storage_type(torrent.download_dir)
                storage_name = storage.value
                
                storage_counts[storage_name] = storage_counts.get(storage_name, 0) + 1
                total_size_by_storage[storage_name] = total_size_by_storage.get(storage_name, 0) + torrent.size
            
            return {
                "session": session_stats,
                "torrents": {
                    "total": len(torrents),
                    "by_status": status_counts,
                    "by_storage": storage_counts,
                    "size_by_storage": total_size_by_storage
                }
            }
            
        except Exception as e:
            self.logger.error(f"Ошибка получения статистики: {e}")
            return {}