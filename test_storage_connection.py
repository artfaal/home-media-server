#!/usr/bin/env python3
"""Тест подключения к storage-monitor"""
import sys
import os
from pathlib import Path

# Добавляем корневую директорию проекта в путь Python
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

from shared.config import get_config
from shared.constants import get_api_endpoints
from shared.utils import HttpClient
import asyncio

async def test_storage_monitor():
    """Тест подключения к storage-monitor"""
    print("🔍 Тестирование подключения к Storage Monitor...")

    # Проверяем конфигурацию
    config = get_config()
    endpoints = get_api_endpoints()

    print(f"📋 Конфигурация:")
    print(f"  Storage Monitor URL: {config.services.storage_monitor.url}")
    print(f"  Endpoint из get_api_endpoints(): {endpoints['STORAGE_MONITOR']}")

    # Тестируем подключение
    try:
        client = HttpClient(endpoints["STORAGE_MONITOR"])

        print(f"\n🏥 Тест health endpoint...")
        health = await client.get("/health")
        print(f"  Результат: {health}")

        print(f"\n📊 Тест storage usage endpoint...")
        usage = await client.get("/storage/usage")
        if usage:
            print(f"  Результат: OK - получили данные о {len(usage)} tier'ах")
            for tier_name, tier_data in usage.items():
                print(f"    {tier_name}: {len(tier_data)} типов контента")
        else:
            print(f"  Результат: ОШИБКА - нет данных")

        print(f"\n📁 Тест directories endpoint...")
        directories = await client.get("/storage/directories")
        if directories:
            print(f"  Результат: OK - получили данные о директориях")
            for key, dirs in directories.items():
                print(f"    {key}: {len(dirs)} директорий")
        else:
            print(f"  Результат: ОШИБКА - нет данных")

    except Exception as e:
        print(f"❌ ОШИБКА подключения: {e}")
        print(f"   Тип ошибки: {type(e).__name__}")
        import traceback
        traceback.print_exc()

    print(f"\n✅ Тест завершен")

if __name__ == "__main__":
    asyncio.run(test_storage_monitor())