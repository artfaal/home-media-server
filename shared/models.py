"""Общие модели данных для всех сервисов"""
from enum import Enum
from typing import Optional, List, Dict, Any
from datetime import datetime
from pydantic import BaseModel, Field


class StorageType(str, Enum):
    HOT = "hot"
    WARM = "warm"
    COLD = "cold"


class ContentType(str, Enum):
    MOVIE = "movie"
    SERIES = "series"
    OTHER = "other"


class TorrentStatus(str, Enum):
    DOWNLOADING = "downloading"
    SEEDING = "seeding"
    PAUSED = "paused"
    ERROR = "error"
    COMPLETED = "completed"



class TorrentInfo(BaseModel):
    id: str
    name: str
    status: TorrentStatus
    progress: float = Field(ge=0, le=100)
    download_dir: str
    size: int
    uploaded: int = 0
    downloaded: int = 0
    upload_ratio: float = 0.0
    eta: Optional[int] = None
    peers: int = 0
    seeds: int = 0
    created_date: Optional[datetime] = None
    completion_date: Optional[datetime] = None


class AddTorrentRequest(BaseModel):
    torrent_data: Optional[str] = None  # Base64 encoded .torrent file
    magnet_link: Optional[str] = None
    download_dir: str
    content_type: ContentType = ContentType.OTHER
    start_paused: bool = False


class MoveTorrentRequest(BaseModel):
    torrent_id: str
    new_location: str
    move_data: bool = True




class StorageInfo(BaseModel):
    path: str
    total_space: int
    free_space: int
    used_space: int
    usage_percentage: float
    type: StorageType


class TelegramMessage(BaseModel):
    message_id: int
    chat_id: int
    user_id: int
    text: Optional[str] = None
    file_name: Optional[str] = None
    file_id: Optional[str] = None
    timestamp: datetime = Field(default_factory=datetime.now)


class ServiceStatus(BaseModel):
    service_name: str
    status: str  # "healthy", "unhealthy", "unknown"
    last_check: datetime
    error_message: Optional[str] = None
    uptime: Optional[int] = None  # seconds



class MediaFile(BaseModel):
    path: str
    name: str
    size: int
    extension: str
    content_type: ContentType
    storage_type: StorageType
    created_at: datetime
    modified_at: datetime
    
    @property
    def size_mb(self) -> float:
        return self.size / (1024 * 1024)
    
    @property
    def size_gb(self) -> float:
        return self.size / (1024 * 1024 * 1024)


class ApiResponse(BaseModel):
    success: bool
    message: str
    data: Optional[Dict[str, Any]] = None
    error: Optional[str] = None


class HealthCheck(BaseModel):
    service: str
    status: str
    timestamp: datetime = Field(default_factory=datetime.now)
    details: Optional[Dict[str, Any]] = None


class NotificationType(str, Enum):
    TORRENT_COMPLETED = "torrent_completed"
    TORRENT_ERROR = "torrent_error"
    STORAGE_WARNING = "storage_warning"


class NotificationData(BaseModel):
    type: NotificationType
    title: str
    message: str
    torrent_id: Optional[str] = None
    torrent_name: Optional[str] = None
    file_path: Optional[str] = None
    size: Optional[int] = None
    download_time: Optional[int] = None  # seconds
    storage_type: Optional[StorageType] = None
    created_at: datetime = Field(default_factory=datetime.now)