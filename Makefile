# Home Media Server - Makefile
# Удобное управление всеми сервисами

.PHONY: help start stop restart status logs clean setup
.PHONY: docker-start docker-stop docker-restart docker-logs docker-status
.PHONY: storage-start storage-stop storage-restart storage-status storage-install
.PHONY: all-start all-stop all-restart all-status

# Переменные
STORAGE_DIR = services/storage-monitor
STORAGE_PID_FILE = /tmp/storage-monitor.pid
PYTHON = python3

# Цвета для вывода
GREEN = \033[0;32m
YELLOW = \033[1;33m
RED = \033[0;31m
NC = \033[0m # No Color

# Помощь
help: ## Показать это сообщение помощи
	@echo "🏠 Home Media Server - Управление"
	@echo ""
	@echo "$(GREEN)Основные команды:$(NC)"
	@awk 'BEGIN {FS = ":.*?## "} /^[a-zA-Z_-]+:.*?## / {printf "  $(YELLOW)%-20s$(NC) %s\n", $$1, $$2}' $(MAKEFILE_LIST)
	@echo ""
	@echo "$(GREEN)Примеры использования:$(NC)"
	@echo "  make start          # Запустить все сервисы"
	@echo "  make stop           # Остановить все сервисы"
	@echo "  make logs           # Показать логи всех сервисов"
	@echo "  make docker-restart # Перезапустить только Docker сервисы"

# ==================== ОБЩИЕ КОМАНДЫ ====================

start: all-start ## Запустить все сервисы

stop: all-stop ## Остановить все сервисы

restart: all-restart ## Перезапустить все сервисы

status: all-status ## Показать статус всех сервисов

logs: docker-logs storage-status ## Показать логи всех сервисов

# ==================== ВСЕ СЕРВИСЫ ВМЕСТЕ ====================

all-start: ## Запустить все сервисы (Docker + Storage Monitor)
	@echo "$(GREEN)🚀 Запуск всех сервисов...$(NC)"
	@$(MAKE) storage-start
	@sleep 3
	@$(MAKE) docker-start
	@echo "$(GREEN)✅ Все сервисы запущены!$(NC)"

all-stop: ## Остановить все сервисы
	@echo "$(YELLOW)🛑 Остановка всех сервисов...$(NC)"
	@$(MAKE) docker-stop
	@$(MAKE) storage-stop
	@echo "$(GREEN)✅ Все сервисы остановлены!$(NC)"

all-restart: ## Перезапустить все сервисы
	@echo "$(YELLOW)🔄 Перезапуск всех сервисов...$(NC)"
	@$(MAKE) all-stop
	@sleep 2
	@$(MAKE) all-start

all-status: ## Показать статус всех сервисов
	@echo "$(GREEN)📊 Статус всех сервисов:$(NC)"
	@echo ""
	@$(MAKE) docker-status
	@echo ""
	@$(MAKE) storage-status

# ==================== DOCKER COMPOSE СЕРВИСЫ ====================

docker-start: ## Запустить Docker сервисы (telegram-bot, torrent-manager)
	@echo "$(GREEN)🐳 Запуск Docker сервисов...$(NC)"
	docker-compose up -d
	@echo "$(GREEN)✅ Docker сервисы запущены!$(NC)"

docker-stop: ## Остановить Docker сервисы
	@echo "$(YELLOW)🐳 Остановка Docker сервисов...$(NC)"
	docker-compose down
	@echo "$(GREEN)✅ Docker сервисы остановлены!$(NC)"

docker-restart: ## Перезапустить Docker сервисы
	@echo "$(YELLOW)🐳 Перезапуск Docker сервисов...$(NC)"
	docker-compose down
	docker-compose up -d
	@echo "$(GREEN)✅ Docker сервисы перезапущены!$(NC)"

docker-logs: ## Показать логи Docker сервисов
	@echo "$(GREEN)📋 Логи Docker сервисов:$(NC)"
	docker-compose logs --tail=50

docker-status: ## Показать статус Docker сервисов
	@echo "$(GREEN)🐳 Docker сервисы:$(NC)"
	@docker-compose ps

# ==================== STORAGE MONITOR (Python) ====================

storage-install: ## Установить зависимости для Storage Monitor
	@echo "$(GREEN)📦 Установка зависимостей Storage Monitor...$(NC)"
	cd $(STORAGE_DIR) && $(PYTHON) -m pip install -r requirements.txt
	@echo "$(GREEN)✅ Зависимости установлены!$(NC)"

storage-start: ## Запустить Storage Monitor в фоне
	@echo "$(GREEN)💾 Запуск Storage Monitor...$(NC)"
	@if [ -f $(STORAGE_PID_FILE) ] && kill -0 `cat $(STORAGE_PID_FILE)` 2>/dev/null; then \
		echo "$(YELLOW)⚠️  Storage Monitor уже запущен (PID: `cat $(STORAGE_PID_FILE)`)$(NC)"; \
	else \
		cd $(STORAGE_DIR) && nohup $(PYTHON) main.py > /tmp/storage-monitor.log 2>&1 & echo $$! > $(STORAGE_PID_FILE); \
		sleep 2; \
		if [ -f $(STORAGE_PID_FILE) ] && kill -0 `cat $(STORAGE_PID_FILE)` 2>/dev/null; then \
			echo "$(GREEN)✅ Storage Monitor запущен (PID: `cat $(STORAGE_PID_FILE)`)$(NC)"; \
		else \
			echo "$(RED)❌ Ошибка запуска Storage Monitor$(NC)"; \
			[ -f /tmp/storage-monitor.log ] && tail -10 /tmp/storage-monitor.log; \
		fi \
	fi

storage-stop: ## Остановить Storage Monitor
	@echo "$(YELLOW)💾 Остановка Storage Monitor...$(NC)"
	@if [ -f $(STORAGE_PID_FILE) ]; then \
		if kill -0 `cat $(STORAGE_PID_FILE)` 2>/dev/null; then \
			kill `cat $(STORAGE_PID_FILE)` && rm -f $(STORAGE_PID_FILE); \
			echo "$(GREEN)✅ Storage Monitor остановлен$(NC)"; \
		else \
			echo "$(YELLOW)⚠️  Storage Monitor не запущен$(NC)"; \
			rm -f $(STORAGE_PID_FILE); \
		fi \
	else \
		echo "$(YELLOW)⚠️  Storage Monitor не запущен$(NC)"; \
	fi

storage-restart: ## Перезапустить Storage Monitor
	@echo "$(YELLOW)💾 Перезапуск Storage Monitor...$(NC)"
	@$(MAKE) storage-stop
	@sleep 1
	@$(MAKE) storage-start

storage-status: ## Показать статус Storage Monitor
	@echo "$(GREEN)💾 Storage Monitor:$(NC)"
	@if [ -f $(STORAGE_PID_FILE) ] && kill -0 `cat $(STORAGE_PID_FILE)` 2>/dev/null; then \
		echo "  Status: $(GREEN)✅ Running$(NC) (PID: `cat $(STORAGE_PID_FILE)`)"; \
		echo "  Port: 8005"; \
		echo "  Logs: /tmp/storage-monitor.log"; \
	else \
		echo "  Status: $(RED)❌ Stopped$(NC)"; \
		[ -f $(STORAGE_PID_FILE) ] && rm -f $(STORAGE_PID_FILE); \
	fi

storage-logs: ## Показать логи Storage Monitor
	@echo "$(GREEN)📋 Логи Storage Monitor:$(NC)"
	@if [ -f /tmp/storage-monitor.log ]; then \
		tail -50 /tmp/storage-monitor.log; \
	else \
		echo "$(YELLOW)⚠️  Лог файл не найден$(NC)"; \
	fi

# ==================== ПОЛЕЗНЫЕ КОМАНДЫ ====================

setup: ## Первоначальная настройка проекта
	@echo "$(GREEN)⚙️  Настройка проекта...$(NC)"
	@if [ ! -f .env ]; then \
		echo "$(YELLOW)📝 Создание .env из .env.example...$(NC)"; \
		cp .env.example .env; \
		echo "$(YELLOW)⚠️  Не забудьте отредактировать .env файл!$(NC)"; \
	fi
	@$(MAKE) storage-install
	@echo "$(GREEN)✅ Настройка завершена!$(NC)"

clean: ## Очистить временные файлы и остановить все сервисы
	@echo "$(YELLOW)🧹 Очистка...$(NC)"
	@$(MAKE) all-stop
	@docker system prune -f
	@rm -f $(STORAGE_PID_FILE)
	@rm -f /tmp/storage-monitor.log
	@echo "$(GREEN)✅ Очистка завершена!$(NC)"

check-env: ## Проверить конфигурацию
	@echo "$(GREEN)🔍 Проверка конфигурации:$(NC)"
	@if [ -f .env ]; then \
		echo "  ✅ .env файл найден"; \
		echo "  📋 Основные настройки:"; \
		@grep -E '^(TELEGRAM_BOT_TOKEN|STORAGE_MONITOR_URL|TRANSMISSION_HOST)=' .env || echo "  ⚠️  Некоторые настройки не найдены"; \
	else \
		echo "  ❌ .env файл не найден. Выполните: make setup"; \
	fi

# ==================== ОТЛАДКА ====================

debug: ## Запустить Storage Monitor в режиме отладки (не в фоне)
	@echo "$(GREEN)🐛 Запуск Storage Monitor в режиме отладки...$(NC)"
	cd $(STORAGE_DIR) && $(PYTHON) main.py

build: ## Пересобрать Docker образы
	@echo "$(GREEN)🔨 Пересборка Docker образов...$(NC)"
	docker-compose build --no-cache
	@echo "$(GREEN)✅ Образы пересобраны!$(NC)"