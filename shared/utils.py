"""Общие утилиты для всех сервисов"""
import os
import logging
import asyncio
import aiohttp
from pathlib import Path
from typing import Optional, Dict, Any, Union
from datetime import datetime

from .models import ApiResponse, ContentType, StorageType


def setup_logging(service_name: str, level: str = "INFO") -> logging.Logger:
    """Настроить логирование для сервиса"""
    logger = logging.getLogger(service_name)
    logger.setLevel(getattr(logging, level.upper()))
    
    if not logger.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            f'%(asctime)s - {service_name} - %(levelname)s - %(message)s'
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    
    return logger


class HttpClient:
    """HTTP клиент для общения между сервисами"""
    
    def __init__(self, base_url: str, timeout: int = 30):
        self.base_url = base_url.rstrip('/')
        self.timeout = aiohttp.ClientTimeout(total=timeout)
        
    async def get(self, endpoint: str, **kwargs) -> Dict[str, Any]:
        """GET запрос"""
        return await self._request("GET", endpoint, **kwargs)
    
    async def post(self, endpoint: str, json_data: Dict[str, Any] = None, **kwargs) -> Dict[str, Any]:
        """POST запрос"""
        return await self._request("POST", endpoint, json=json_data, **kwargs)
    
    async def put(self, endpoint: str, json_data: Dict[str, Any] = None, **kwargs) -> Dict[str, Any]:
        """PUT запрос"""
        return await self._request("PUT", endpoint, json=json_data, **kwargs)
    
    async def delete(self, endpoint: str, **kwargs) -> Dict[str, Any]:
        """DELETE запрос"""
        return await self._request("DELETE", endpoint, **kwargs)
    
    async def _request(self, method: str, endpoint: str, **kwargs) -> Dict[str, Any]:
        """Выполнить HTTP запрос"""
        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        
        async with aiohttp.ClientSession(timeout=self.timeout) as session:
            async with session.request(method, url, **kwargs) as response:
                if response.content_type == 'application/json':
                    data = await response.json()
                else:
                    data = {"response": await response.text()}
                
                if response.status >= 400:
                    raise aiohttp.ClientResponseError(
                        request_info=response.request_info,
                        history=response.history,
                        status=response.status,
                        message=data.get('error', 'Unknown error')
                    )
                
                return data


def format_file_size(size_bytes: int) -> str:
    """Форматировать размер файла в читаемый вид"""
    if size_bytes == 0:
        return "0 B"
    
    units = ['B', 'KB', 'MB', 'GB', 'TB']
    unit_index = 0
    size = float(size_bytes)
    
    while size >= 1024 and unit_index < len(units) - 1:
        size /= 1024
        unit_index += 1
    
    return f"{size:.1f} {units[unit_index]}"


def format_duration(seconds: int) -> str:
    """Форматировать продолжительность в читаемый вид"""
    if seconds < 60:
        return f"{seconds}s"
    elif seconds < 3600:
        minutes = seconds // 60
        seconds = seconds % 60
        return f"{minutes}m {seconds}s"
    else:
        hours = seconds // 3600
        minutes = (seconds % 3600) // 60
        return f"{hours}h {minutes}m"


def detect_content_type(file_path: str) -> ContentType:
    """Определить тип контента по пути файла"""
    path = Path(file_path).resolve()
    path_str = str(path).lower()
    
    # Ключевые слова для сериалов
    series_keywords = [
        'season', 'episode', 's01e01', 'series', 'сезон', 'серия', 
        's01', 's02', 's03', 'сериал', 'e01', 'e02', 'ep01'
    ]
    
    # Ключевые слова для фильмов
    movie_keywords = [
        'movie', 'film', 'фильм', 'кино', 'cinema',
        '2024', '2023', '2022', '2021', '2020', '2019', '2018'
    ]
    
    # Проверяем сериалы
    if any(keyword in path_str for keyword in series_keywords):
        return ContentType.SERIES
    # Проверяем фильмы
    elif any(keyword in path_str for keyword in movie_keywords):
        return ContentType.MOVIE
    else:
        return ContentType.OTHER


def detect_storage_type(file_path: str) -> StorageType:
    """Определить тип хранилища по пути файла"""
    path = Path(file_path).resolve()
    path_str = str(path)
    
    if '/Users/southnet-mac-server/Downloads/' in path_str:
        return StorageType.HOT
    elif '/Volumes/stuff/' in path_str:
        return StorageType.WARM
    elif '/Volumes/cold/' in path_str:
        return StorageType.COLD
    else:
        return StorageType.HOT  # По умолчанию


def ensure_directory(path: Union[str, Path]) -> Path:
    """Убедиться что директория существует, создать если нет"""
    dir_path = Path(path)
    dir_path.mkdir(parents=True, exist_ok=True)
    return dir_path


def get_file_extension(file_path: str) -> str:
    """Получить расширение файла"""
    return Path(file_path).suffix.lower()


def is_video_file(file_path: str) -> bool:
    """Проверить является ли файл видео"""
    video_extensions = {'.mp4', '.mkv', '.avi', '.mov', '.wmv', '.flv', '.webm', '.m4v'}
    return get_file_extension(file_path) in video_extensions


def is_audio_file(file_path: str) -> bool:
    """Проверить является ли файл аудио"""
    audio_extensions = {'.mp3', '.flac', '.wav', '.aac', '.ogg', '.m4a'}
    return get_file_extension(file_path) in audio_extensions


def sanitize_filename(filename: str) -> str:
    """Очистить имя файла от недопустимых символов"""
    import re
    # Удалить недопустимые символы для имен файлов
    filename = re.sub(r'[<>:"/\\|?*]', '', filename)
    # Заменить множественные пробелы одним
    filename = re.sub(r'\s+', ' ', filename)
    return filename.strip()


async def wait_for_service(service_url: str, timeout: int = 60) -> bool:
    """Ждать пока сервис станет доступен"""
    client = HttpClient(service_url, timeout=5)
    end_time = asyncio.get_event_loop().time() + timeout
    
    while asyncio.get_event_loop().time() < end_time:
        try:
            await client.get("/health")
            return True
        except Exception:
            await asyncio.sleep(2)
    
    return False


def create_api_response(success: bool, message: str, data: Any = None, error: str = None) -> ApiResponse:
    """Создать стандартный API ответ"""
    return ApiResponse(
        success=success,
        message=message,
        data=data,
        error=error
    )


class AsyncTimer:
    """Асинхронный таймер для периодических задач"""
    
    def __init__(self, interval: float, callback, *args, **kwargs):
        self.interval = interval
        self.callback = callback
        self.args = args
        self.kwargs = kwargs
        self.task = None
        self._running = False
    
    async def start(self):
        """Запустить таймер"""
        if self._running:
            return
        
        self._running = True
        self.task = asyncio.create_task(self._run())
    
    async def stop(self):
        """Остановить таймер"""
        self._running = False
        if self.task:
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass
    
    async def _run(self):
        """Основной цикл таймера"""
        while self._running:
            try:
                if asyncio.iscoroutinefunction(self.callback):
                    await self.callback(*self.args, **self.kwargs)
                else:
                    self.callback(*self.args, **self.kwargs)
            except Exception as e:
                logging.error(f"Error in timer callback: {e}")
            
            await asyncio.sleep(self.interval)