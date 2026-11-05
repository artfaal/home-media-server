# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Architecture Overview

This is a microservices-based home media server system with 3 main components:

1. **Telegram Bot Controller** (`services/telegram-bot/`) - Primary user interface
2. **Torrent Manager** (`services/torrent-manager/`) - Handles torrent operations via Transmission API
3. **Storage Monitor** (`services/storage-monitor/`) - Monitors disk space across storage tiers

### Key Architectural Patterns

- **Configuration**: Uses `.env`-based configuration loaded through `shared/config.py` with Pydantic models
- **Inter-service Communication**: HTTP API calls between services using `shared/utils.HttpClient`
- **Shared Components**: Common models, utilities, and constants in `shared/` directory
- **Containerization**: Each service runs in Docker with unified build context from project root

### Storage Tier System

The system manages 3 storage tiers:
- **HOT** (SSD): Fast access, new downloads
- **WARM** (NVMe): Medium speed, active content
- **COLD** (HDD): Archive storage, large volumes

Storage paths are configured via environment variables (e.g., `HOT_STORAGE_SERIES`, `WARM_STORAGE_MOVIES`).

## Development Commands

### Setup and Configuration
```bash
# Initial setup
cp .env.example .env
# Edit .env with your configuration

# Build and run all services
docker-compose up -d

# View logs
docker-compose logs -f
docker-compose logs -f telegram-bot  # specific service
```

### Service Development
```bash
# Build individual service
cd services/telegram-bot
docker build -t media-telegram-bot .

# Run service locally (requires shared/ in Python path)
cd services/telegram-bot
python main.py
```

### Health Checks
```bash
curl http://localhost:8001/health  # Torrent Manager
curl http://localhost:8005/health  # Storage Monitor
```

## Configuration System

Configuration is loaded from environment variables via `shared/config.py`:

- **`get_config()`**: Returns cached Config object
- **`reload_config()`**: Forces config reload
- All services use the same configuration models
- No YAML files - pure .env configuration

Critical environment variables:
- `TELEGRAM_BOT_TOKEN`: Required for bot operation
- `TRANSMISSION_HOST/PORT/USERNAME/PASSWORD`: Transmission connection
- `*_STORAGE_*` variables: Define storage tier paths

## Service Integration

### Telegram Bot → Torrent Manager
- Bot receives torrent files/magnet links
- Calls `/add-torrent` API on torrent-manager
- Receives completion notifications via `/notification` webhook

### Torrent Manager → External Services
- Connects to external Transmission daemon
- Monitors torrent status every 30 seconds
- Sends HTTP notifications to telegram-bot on completion

### Data Models
Shared Pydantic models in `shared/models.py`:
- `TorrentInfo`: Complete torrent state
- `AddTorrentRequest`: API request format
- `StorageType/ContentType`: Enums for classification
- `NotificationData`: Inter-service messaging

## Service Lifecycle

Each service follows this pattern:
1. Load configuration from environment
2. Initialize service-specific components
3. Start background tasks (monitoring, polling)
4. Serve HTTP API via FastAPI
5. Graceful shutdown on termination

The telegram-bot runs aiogram polling alongside FastAPI for webhook support.

## Storage and Content Management

Content classification is automatic based on filename patterns:
- Series: S01E01, Season 1, 1x01 patterns
- Movies: Year, BluRay, resolution indicators
- Paths determined by content type and selected storage tier

Files are organized as:
```
/{storage-tier}/{content-type}/
/hot-storage/movies/
/warm-storage/series/
```

## Current Limitations

- Storage Monitor service exists but is not fully implemented
- No authentication beyond Telegram user_id filtering
- Single-user system (not multi-tenant)
- No database persistence (in-memory state only)