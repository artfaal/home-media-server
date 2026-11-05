"""API маршруты для Torrent Manager"""
from typing import List, Optional
from fastapi import APIRouter, HTTPException, Depends, Request
from fastapi.responses import JSONResponse

from shared.models import (
    TorrentInfo, AddTorrentRequest, MoveTorrentRequest, 
    ApiResponse, HealthCheck
)
from shared.utils import create_api_response


def get_torrent_service(request: Request):
    """Получить сервис торрентов из состояния приложения"""
    return request.app.state.torrent_service


def get_transmission_service(request: Request):
    """Получить сервис Transmission из состояния приложения"""
    return request.app.state.transmission_service


def setup_routes(app):
    """Настройка всех маршрутов"""
    router = APIRouter()
    
    @router.get("/health", response_model=HealthCheck)
    async def health_check():
        """Health check endpoint"""
        return HealthCheck(
            service="torrent-manager",
            status="healthy"
        )
    
    @router.get("/torrents", response_model=List[TorrentInfo])
    async def get_torrents(
        status: Optional[str] = None,
        torrent_service = Depends(get_torrent_service)
    ):
        """Получить список торрентов"""
        try:
            torrents = await torrent_service.get_torrents(status_filter=status)
            return torrents
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))
    
    @router.get("/torrents/{torrent_id}", response_model=TorrentInfo)
    async def get_torrent(
        torrent_id: str,
        torrent_service = Depends(get_torrent_service)
    ):
        """Получить информацию о торренте"""
        try:
            torrent = await torrent_service.get_torrent(torrent_id)
            if not torrent:
                raise HTTPException(status_code=404, detail="Торрент не найден")
            return torrent
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))
    
    @router.post("/add-torrent", response_model=ApiResponse)
    async def add_torrent(
        request: AddTorrentRequest,
        torrent_service = Depends(get_torrent_service)
    ):
        """Добавить новый торрент"""
        try:
            if not request.torrent_data and not request.magnet_link:
                raise HTTPException(
                    status_code=400, 
                    detail="Необходимо указать torrent_data или magnet_link"
                )
            
            torrent = await torrent_service.add_torrent(request)
            
            return create_api_response(
                success=True,
                message=f"Торрент '{torrent.name}' успешно добавлен",
                data={"torrent": torrent.dict()}
            )
            
        except Exception as e:
            return create_api_response(
                success=False,
                message="Ошибка добавления торрента",
                error=str(e)
            )
    
    @router.post("/torrents/{torrent_id}/control")
    async def control_torrent(
        torrent_id: str,
        action: str,
        torrent_service = Depends(get_torrent_service)
    ):
        """Управление торрентом (start/stop/remove)"""
        try:
            valid_actions = ["start", "stop", "remove", "remove_data"]
            if action not in valid_actions:
                raise HTTPException(
                    status_code=400,
                    detail=f"Недопустимое действие. Доступны: {valid_actions}"
                )
            
            success = await torrent_service.control_torrent(torrent_id, action)
            
            if success:
                return create_api_response(
                    success=True,
                    message=f"Действие '{action}' выполнено для торрента {torrent_id}"
                )
            else:
                return create_api_response(
                    success=False,
                    message=f"Не удалось выполнить действие '{action}'"
                )
                
        except Exception as e:
            return create_api_response(
                success=False,
                message="Ошибка управления торрентом",
                error=str(e)
            )
    
    @router.post("/move-torrent", response_model=ApiResponse)
    async def move_torrent(
        request: MoveTorrentRequest,
        torrent_service = Depends(get_torrent_service)
    ):
        """Переместить торрент в другое хранилище"""
        try:
            success = await torrent_service.move_torrent(request)
            
            if success:
                return create_api_response(
                    success=True,
                    message=f"Торрент {request.torrent_id} перемещен в {request.new_location}"
                )
            else:
                return create_api_response(
                    success=False,
                    message="Не удалось переместить торрент"
                )
                
        except Exception as e:
            return create_api_response(
                success=False,
                message="Ошибка перемещения торрента",
                error=str(e)
            )
    
    @router.delete("/torrents/{torrent_id}")
    async def delete_torrent(
        torrent_id: str,
        delete_data: bool = False,
        torrent_service = Depends(get_torrent_service)
    ):
        """Удалить торрент"""
        try:
            action = "remove_data" if delete_data else "remove"
            success = await torrent_service.control_torrent(torrent_id, action)
            
            if success:
                return create_api_response(
                    success=True,
                    message=f"Торрент {torrent_id} удален"
                )
            else:
                return create_api_response(
                    success=False,
                    message="Не удалось удалить торрент"
                )
                
        except Exception as e:
            return create_api_response(
                success=False,
                message="Ошибка удаления торрента",
                error=str(e)
            )
    
    @router.get("/statistics")
    async def get_statistics(
        torrent_service = Depends(get_torrent_service)
    ):
        """Получить статистику торрентов"""
        try:
            stats = await torrent_service.get_statistics()
            return create_api_response(
                success=True,
                message="Статистика получена",
                data=stats
            )
        except Exception as e:
            return create_api_response(
                success=False,
                message="Ошибка получения статистики",
                error=str(e)
            )
    
    @router.get("/monitor-status")
    async def get_monitor_status(request: Request):
        """Получить статус мониторинга торрентов"""
        try:
            torrent_monitor = request.app.state.torrent_monitor
            status = torrent_monitor.get_monitoring_status()
            
            return create_api_response(
                success=True,
                message="Статус мониторинга получен",
                data=status
            )
        except Exception as e:
            return create_api_response(
                success=False,
                message="Ошибка получения статуса мониторинга",
                error=str(e)
            )
    
    @router.get("/session-info")
    async def get_session_info(
        transmission_service = Depends(get_transmission_service)
    ):
        """Получить информацию о сессии Transmission"""
        try:
            stats = await transmission_service.get_session_stats()
            return create_api_response(
                success=True,
                message="Информация о сессии получена",
                data=stats
            )
        except Exception as e:
            return create_api_response(
                success=False,
                message="Ошибка получения информации о сессии",
                error=str(e)
            )
    
    @router.get("/storage/paths")
    async def get_storage_paths(request: Request):
        """Получить все доступные пути хранилищ"""
        try:
            config = request.app.state.config
            
            paths = []
            
            # HOT Storage
            paths.append({
                "type": "hot",
                "label": "🔥 HOT - Series",
                "path": config.storage.hot.series,
                "content_type": "series"
            })
            paths.append({
                "type": "hot", 
                "label": "🔥 HOT - Movies",
                "path": config.storage.hot.movies,
                "content_type": "movies"
            })
            if config.storage.hot.other:
                paths.append({
                    "type": "hot",
                    "label": "🔥 HOT - Other", 
                    "path": config.storage.hot.other,
                    "content_type": "other"
                })
            
            # WARM Storage
            paths.append({
                "type": "warm",
                "label": "💾 WARM - Series",
                "path": config.storage.warm.series,
                "content_type": "series"
            })
            paths.append({
                "type": "warm",
                "label": "💾 WARM - Movies", 
                "path": config.storage.warm.movies,
                "content_type": "movies"
            })
            if config.storage.warm.other:
                paths.append({
                    "type": "warm",
                    "label": "💾 WARM - Other",
                    "path": config.storage.warm.other,
                    "content_type": "other"
                })
            
            # COLD Storage
            paths.append({
                "type": "cold",
                "label": "🧊 COLD - Series",
                "path": config.storage.cold.series,
                "content_type": "series"
            })
            paths.append({
                "type": "cold",
                "label": "🧊 COLD - Movies",
                "path": config.storage.cold.movies,
                "content_type": "movies"
            })
            if config.storage.cold.other:
                paths.append({
                    "type": "cold",
                    "label": "🧊 COLD - Other",
                    "path": config.storage.cold.other,
                    "content_type": "other"
                })
            
            return create_api_response(
                success=True,
                message="Пути хранилищ получены",
                data={"paths": paths}
            )
            
        except Exception as e:
            return create_api_response(
                success=False,
                message="Ошибка получения путей хранилищ",
                error=str(e)
            )
    
    # Добавляем роутер к приложению
    app.include_router(router)