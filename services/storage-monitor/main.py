"""Storage Monitor Service - основной модуль"""
import sys
import os
from pathlib import Path

# Добавляем корневую директорию проекта в путь Python
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))

from fastapi import FastAPI, HTTPException
from typing import Dict, List
import uvicorn
import logging

from shared.config import get_config
from disk_service import DiskService, DiskUsage, DirectoryInfo

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="Storage Monitor Service", version="1.0.0")
disk_service = DiskService()


@app.get("/health")
async def health_check():
    """Проверка здоровья сервиса"""
    return {"status": "healthy", "service": "storage-monitor"}


@app.get("/storage/usage")
async def get_storage_usage() -> Dict[str, Dict]:
    """
    Получить информацию об использовании дисков для всех storage tier'ов

    Returns:
        Словарь с информацией о дисках для каждого tier'а
    """
    try:
        config = get_config()

        # Собираем пути для всех tier'ов
        storage_paths = {}

        # HOT storage
        if config.storage.hot.series:
            storage_paths['hot_series'] = config.storage.hot.series
        if config.storage.hot.movies:
            storage_paths['hot_movies'] = config.storage.hot.movies
        if config.storage.hot.other:
            storage_paths['hot_other'] = config.storage.hot.other

        # WARM storage
        if config.storage.warm.series:
            storage_paths['warm_series'] = config.storage.warm.series
        if config.storage.warm.movies:
            storage_paths['warm_movies'] = config.storage.warm.movies
        if config.storage.warm.other:
            storage_paths['warm_other'] = config.storage.warm.other

        # COLD storage
        if config.storage.cold.series:
            storage_paths['cold_series'] = config.storage.cold.series
        if config.storage.cold.movies:
            storage_paths['cold_movies'] = config.storage.cold.movies
        if config.storage.cold.other:
            storage_paths['cold_other'] = config.storage.cold.other

        usage_info = disk_service.get_storage_tier_info(storage_paths)

        # Группируем по tier'ам для более удобного представления
        result = {
            'hot': {},
            'warm': {},
            'cold': {}
        }

        for key, disk_info in usage_info.items():
            tier = key.split('_')[0]  # hot, warm, cold
            content_type = '_'.join(key.split('_')[1:])  # series, movies, other

            if tier in result:
                result[tier][content_type] = {
                    'filesystem': disk_info.filesystem,
                    'size': disk_info.size,
                    'used': disk_info.used,
                    'available': disk_info.available,
                    'use_percent': disk_info.use_percent,
                    'mount_point': disk_info.mount_point
                }

        return result

    except Exception as e:
        logger.error(f"Ошибка при получении информации о storage: {e}")
        raise HTTPException(status_code=500, detail=f"Ошибка получения информации о storage: {str(e)}")


@app.get("/storage/directories")
async def get_storage_directories() -> Dict[str, List[Dict]]:
    """
    Получить листинг директорий с размерами для movies и series во всех tier'ах

    Returns:
        Словарь с директориями для каждого tier'а и типа контента
    """
    try:
        config = get_config()

        # Собираем пути для movies и series
        storage_paths = {
            'hot': {
                'series': config.storage.hot.series,
                'movies': config.storage.hot.movies
            },
            'warm': {
                'series': config.storage.warm.series,
                'movies': config.storage.warm.movies
            },
            'cold': {
                'series': config.storage.cold.series,
                'movies': config.storage.cold.movies
            }
        }

        directories_info = disk_service.get_content_directories(storage_paths)

        # Преобразуем DirectoryInfo в словари для JSON
        result = {}
        for key, directories in directories_info.items():
            result[key] = [
                {
                    'name': dir_info.name,
                    'size': dir_info.size,
                    'path': dir_info.path
                }
                for dir_info in directories
            ]

        return result

    except Exception as e:
        logger.error(f"Ошибка при получении листинга директорий: {e}")
        raise HTTPException(status_code=500, detail=f"Ошибка получения листинга директорий: {str(e)}")


@app.get("/storage/summary")
async def get_storage_summary():
    """
    Получить сводную информацию о storage - комбинация usage и directories
    """
    try:
        usage = await get_storage_usage()
        directories = await get_storage_directories()

        return {
            'usage': usage,
            'directories': directories,
            'timestamp': __import__('datetime').datetime.now().isoformat()
        }

    except Exception as e:
        logger.error(f"Ошибка при получении сводной информации: {e}")
        raise HTTPException(status_code=500, detail=f"Ошибка получения сводной информации: {str(e)}")


if __name__ == "__main__":
    config = get_config()
    port = 8005  # Уникальный порт для storage-monitor

    logger.info(f"Запуск Storage Monitor Service на порту {port}")
    logger.info("Настроенные storage пути:")
    logger.info(f"  HOT - Series: {config.storage.hot.series}")
    logger.info(f"  HOT - Movies: {config.storage.hot.movies}")
    logger.info(f"  WARM - Series: {config.storage.warm.series}")
    logger.info(f"  WARM - Movies: {config.storage.warm.movies}")
    logger.info(f"  COLD - Series: {config.storage.cold.series}")
    logger.info(f"  COLD - Movies: {config.storage.cold.movies}")

    uvicorn.run(app, host="0.0.0.0", port=port)