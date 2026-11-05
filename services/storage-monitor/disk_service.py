"""Сервис для работы с дисковым пространством"""
import os
import subprocess
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@dataclass
class DiskUsage:
    """Информация об использовании диска"""
    filesystem: str
    size: str
    used: str
    available: str
    use_percent: str
    mount_point: str


@dataclass
class DirectoryInfo:
    """Информация о директории"""
    name: str
    size: str
    path: str


class DiskService:
    """Сервис для работы с дисковым пространством"""

    def get_disk_usage(self, path: str) -> Optional[DiskUsage]:
        """
        Получить информацию об использовании диска для указанного пути
        Использует команду `df -h path`
        """
        try:
            result = subprocess.run(
                ['df', '-h', path],
                capture_output=True,
                text=True,
                check=True
            )

            lines = result.stdout.strip().split('\n')
            if len(lines) < 2:
                logger.error(f"Неожиданный вывод df для {path}: {result.stdout}")
                return None

            # Пропускаем заголовок и берем первую строку данных
            data_line = lines[1].split()

            # Обработка случая, когда filesystem слишком длинный и перенесен на следующую строку
            if len(data_line) < 6:
                # Filesystem на отдельной строке
                if len(lines) >= 3:
                    filesystem = lines[1].strip()
                    data_line = lines[2].split()
                    if len(data_line) >= 5:
                        return DiskUsage(
                            filesystem=filesystem,
                            size=data_line[0],
                            used=data_line[1],
                            available=data_line[2],
                            use_percent=data_line[3],
                            mount_point=data_line[4]
                        )
                logger.error(f"Неожиданный формат вывода df для {path}")
                return None

            return DiskUsage(
                filesystem=data_line[0],
                size=data_line[1],
                used=data_line[2],
                available=data_line[3],
                use_percent=data_line[4],
                mount_point=data_line[5]
            )

        except subprocess.CalledProcessError as e:
            logger.error(f"Ошибка выполнения df для {path}: {e}")
            return None
        except Exception as e:
            logger.error(f"Неожиданная ошибка при получении информации о диске {path}: {e}")
            return None

    def get_directory_listing(self, path: str) -> List[DirectoryInfo]:
        """
        Получить листинг директорий с их размерами
        Использует команду `du -sh path/*`
        """
        try:
            if not os.path.exists(path):
                logger.warning(f"Путь не существует: {path}")
                return []

            if not os.path.isdir(path):
                logger.warning(f"Путь не является директорией: {path}")
                return []

            # Используем du -sh для получения размеров всех поддиректорий
            result = subprocess.run(
                ['du', '-sh', f'{path}/*'],
                capture_output=True,
                text=True,
                shell=True
            )

            directories = []
            if result.stdout:
                for line in result.stdout.strip().split('\n'):
                    if line.strip():
                        parts = line.split('\t', 1)
                        if len(parts) == 2:
                            size = parts[0]
                            full_path = parts[1]
                            name = os.path.basename(full_path)

                            directories.append(DirectoryInfo(
                                name=name,
                                size=size,
                                path=full_path
                            ))

            # Сортируем по имени
            directories.sort(key=lambda x: x.name)
            return directories

        except Exception as e:
            logger.error(f"Ошибка при получении листинга директории {path}: {e}")
            return []

    def get_storage_tier_info(self, storage_paths: Dict[str, str]) -> Dict[str, DiskUsage]:
        """
        Получить информацию о дисках для всех storage tier'ов

        Args:
            storage_paths: Словарь {tier_name: path}

        Returns:
            Словарь {tier_name: DiskUsage}
        """
        result = {}

        for tier_name, path in storage_paths.items():
            if path and os.path.exists(path):
                disk_info = self.get_disk_usage(path)
                if disk_info:
                    result[tier_name] = disk_info
                else:
                    logger.warning(f"Не удалось получить информацию о диске для {tier_name}: {path}")
            else:
                logger.warning(f"Путь не существует для {tier_name}: {path}")

        return result

    def get_content_directories(self, storage_paths: Dict[str, str]) -> Dict[str, List[DirectoryInfo]]:
        """
        Получить листинг директорий для movies и series во всех storage tier'ах

        Args:
            storage_paths: Словарь {tier_name: {content_type: path}}

        Returns:
            Словарь {f"{tier_name}_{content_type}": [DirectoryInfo]}
        """
        result = {}

        for tier_name, content_paths in storage_paths.items():
            if isinstance(content_paths, dict):
                for content_type, path in content_paths.items():
                    if path and os.path.exists(path):
                        directories = self.get_directory_listing(path)
                        key = f"{tier_name}_{content_type}"
                        result[key] = directories
                    else:
                        logger.warning(f"Путь не существует для {tier_name}/{content_type}: {path}")

        return result