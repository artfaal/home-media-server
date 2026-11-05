"""Обработчики сообщений для бота"""
import base64
import logging
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery, Document
from aiogram.filters import Command

from shared.config import get_config
from shared.utils import HttpClient, detect_content_type
from shared.models import StorageType, ContentType, AddTorrentRequest, MoveTorrentRequest, NotificationData
from shared.constants import get_api_endpoints, TELEGRAM_MESSAGES

from .keyboards import (
    get_storage_selection_keyboard,
    get_content_type_keyboard,
    get_main_menu_keyboard,
    get_confirmation_keyboard,
    get_torrents_filter_keyboard,
    get_torrent_management_keyboard,
    get_move_torrent_keyboard,
    get_storage_menu_keyboard,
    get_storage_tier_keyboard
)

from api.routes import set_last_active_user

logger = logging.getLogger("telegram-bot")
router = Router()

# Временное хранилище торрентов (в продакшене лучше использовать Redis)
temp_torrents = {}


@router.message(Command("start"))
async def cmd_start(message: Message):
    """Обработка команды /start"""
    config = get_config()

    # Сохраняем ID пользователя для уведомлений
    set_last_active_user(message.from_user.id)

    await message.answer(
        f"🏠 <b>Добро пожаловать в домашний медиа-сервер!</b>\n\n"
        f"Я помогу вам управлять торрентами и медиафайлами.\n\n"
        f"<b>Основные функции:</b>\n"
        f"• 📥 Загрузка торрентов\n"
        f"• 🔄 Управление хранилищами\n"
        f"• 💾 Мониторинг дискового пространства\n\n"
        f"Отправьте торрент файл или magnet ссылку для начала!",
        reply_markup=get_main_menu_keyboard()
    )


@router.message(Command("help"))
async def cmd_help(message: Message):
    """Обработка команды /help"""
    help_text = (
        "<b>📖 Справка по командам:</b>\n\n"
        "<b>Основные команды:</b>\n"
        "• /start - Главное меню\n"
        "• /help - Эта справка\n"
        "• /status - Статус сервисов\n\n"
        "<b>Загрузка торрентов:</b>\n"
        "• Отправьте .torrent файл\n"
        "• Отправьте magnet ссылку\n"
        "• Выберите тип контента и хранилище\n\n"
        "<b>Хранилища:</b>\n"
        "• 🔥 HOT - Быстрый SSD (новые загрузки)\n"
        "• 💾 WARM - NVMe (активный контент)\n"
        "• 🧊 COLD - HDD (архив)\n\n"
        "<b>Автоматизация:</b>\n"
    )
    await message.answer(help_text, reply_markup=get_main_menu_keyboard())


@router.message(F.document)
async def handle_torrent_file(message: Message):
    """Обработка торрент файлов"""
    document: Document = message.document

    # Сохраняем ID пользователя для уведомлений
    set_last_active_user(message.from_user.id)

    if not document.file_name.endswith('.torrent'):
        await message.answer("❌ Поддерживаются только .torrent файлы")
        return

    try:
        # Скачиваем файл
        file = await message.bot.get_file(document.file_id)
        file_content = await message.bot.download_file(file.file_path)

        # Кодируем в base64 для передачи в API
        torrent_data = base64.b64encode(file_content.read()).decode()

        # Пытаемся определить тип контента по имени файла
        detected_type = detect_content_type(document.file_name)

        # Сохраняем данные торрента во временном хранилище
        chat_id = message.chat.id
        temp_torrents[chat_id] = {
            "torrent_data": torrent_data,
            "filename": document.file_name,
            "detected_type": detected_type
        }

        await message.answer(
            f"📥 <b>Торрент получен:</b> {document.file_name}\n\n"
            f"🤖 <b>Определен тип:</b> {detected_type.value}\n\n"
            f"Выберите тип контента:",
            reply_markup=get_content_type_keyboard()
        )

    except Exception as e:
        logger.error(f"Ошибка обработки торрент файла: {e}")
        await message.answer("❌ Ошибка при обработке торрент файла")


@router.message(F.text.startswith("magnet:"))
async def handle_magnet_link(message: Message):
    """Обработка magnet ссылок"""
    magnet_link = message.text.strip()

    try:
        # Пытаемся извлечь имя из magnet ссылки
        import urllib.parse
        parsed = urllib.parse.parse_qs(magnet_link.split('?')[1])
        display_name = parsed.get('dn', ['Unknown'])[0]

        detected_type = detect_content_type(display_name)

        # Сохраняем magnet ссылку во временном хранилище
        chat_id = message.chat.id
        temp_torrents[chat_id] = {
            "magnet_link": magnet_link,
            "filename": display_name,
            "detected_type": detected_type
        }

        await message.answer(
            f"🧲 <b>Magnet ссылка получена</b>\n\n"
            f"📝 <b>Название:</b> {display_name}\n"
            f"🤖 <b>Определен тип:</b> {detected_type.value}\n\n"
            f"Выберите тип контента:",
            reply_markup=get_content_type_keyboard()
        )

    except Exception as e:
        logger.error(f"Ошибка обработки magnet ссылки: {e}")
        await message.answer("❌ Ошибка при обработке magnet ссылки")


@router.callback_query(F.data.startswith("content_"))
async def handle_content_type_selection(callback: CallbackQuery):
    """Обработка выбора типа контента"""
    # Сохраняем ID пользователя для уведомлений
    set_last_active_user(callback.from_user.id)

    content_type = ContentType(callback.data.split("_")[1])

    await callback.message.edit_text(
        f"📁 <b>Выбран тип:</b> {content_type.value}\n\n"
        f"Теперь выберите хранилище:",
        reply_markup=get_storage_selection_keyboard(content_type)
    )

    await callback.answer()


@router.callback_query(F.data.startswith("storage_") & ~F.data.startswith("storage_info"))
async def handle_storage_selection(callback: CallbackQuery):
    """Обработка выбора хранилища"""
    parts = callback.data.split("_")
    if len(parts) < 3:
        await callback.answer("Ошибка данных")
        return

    storage_type = StorageType(parts[1])
    content_type = ContentType(parts[2])

    # Получаем данные торрента из временного хранилища
    try:
        chat_id = callback.message.chat.id
        torrent_info = temp_torrents.get(chat_id)

        if not torrent_info:
            await callback.message.edit_text(
                "❌ Данные торрента не найдены. Пожалуйста, отправьте торрент заново.",
                reply_markup=get_main_menu_keyboard()
            )
            return

        config = get_config()

        # Определяем путь для загрузки
        if content_type == ContentType.MOVIE:
            if storage_type == StorageType.HOT:
                download_dir = config.storage.hot.movies
            elif storage_type == StorageType.WARM:
                download_dir = config.storage.warm.movies
            else:
                download_dir = config.storage.cold.movies
        elif content_type == ContentType.SERIES:
            if storage_type == StorageType.HOT:
                download_dir = config.storage.hot.series
            elif storage_type == StorageType.WARM:
                download_dir = config.storage.warm.series
            else:
                download_dir = config.storage.cold.series
        else:
            download_dir = config.storage.hot.other or config.storage.hot.movies

        # Создаем HTTP клиент для общения с torrent-manager
        client = HttpClient(get_api_endpoints()["TORRENT_MANAGER"])

        # Подготавливаем запрос с реальными данными торрента
        request_data = AddTorrentRequest(
            torrent_data=torrent_info.get("torrent_data"),
            magnet_link=torrent_info.get("magnet_link"),
            download_dir=download_dir,
            content_type=content_type,
            start_paused=False
        )

        # Отправляем запрос
        response = await client.post("/add-torrent", request_data.dict())

        if response.get("success"):
            await callback.message.edit_text(
                f"✅ <b>Торрент успешно добавлен!</b>\n\n"
                f"📁 <b>Тип:</b> {content_type.value}\n"
                f"💾 <b>Хранилище:</b> {storage_type.value.upper()}\n"
                f"📂 <b>Путь:</b> {download_dir}\n\n"
                f"🎉 Загрузка началась!",
                reply_markup=get_main_menu_keyboard()
            )
            # Удаляем данные из временного хранилища
            temp_torrents.pop(chat_id, None)
        else:
            await callback.message.edit_text(
                f"❌ <b>Ошибка добавления торрента:</b>\n\n"
                f"{response.get('message', 'Неизвестная ошибка')}",
                reply_markup=get_main_menu_keyboard()
            )

    except Exception as e:
        logger.error(f"Ошибка добавления торрента: {e}")
        await callback.message.edit_text(
            "❌ Ошибка при добавлении торрента",
            reply_markup=get_main_menu_keyboard()
        )

    await callback.answer()


@router.callback_query(F.data == "my_torrents")
async def handle_my_torrents(callback: CallbackQuery):
    """Показать фильтры торрентов"""
    await callback.message.edit_text(
        "📥 <b>Выберите категорию торрентов:</b>",
        reply_markup=get_torrents_filter_keyboard()
    )
    await callback.answer()


@router.callback_query(F.data.startswith("torrents_"))
async def handle_torrents_filter(callback: CallbackQuery):
    """Показать отфильтрованный список торрентов"""
    try:
        parts = callback.data.split("_")
        filter_type = parts[1]
        page = int(parts[2]) if len(parts) > 2 else 0  # Номер страницы (0-based)

        client = HttpClient(get_api_endpoints()["TORRENT_MANAGER"])
        response = await client.get("/torrents")

        # API возвращает прямо список торрентов
        if not response or not isinstance(response, list):
            await callback.message.edit_text(
                "📭 У вас пока нет активных торрентов",
                reply_markup=get_torrents_filter_keyboard()
            )
            return

        all_torrents = response

        # Фильтруем торренты по статусу
        if filter_type == "all":
            torrents = all_torrents
            title = "📋 Все торренты"
        elif filter_type == "downloading":
            torrents = [t for t in all_torrents if t["status"] == "downloading"]
            title = "⬇️ Загружающиеся торренты"
        elif filter_type == "seeding":
            torrents = [t for t in all_torrents if t["status"] == "seeding"]
            title = "🌱 Раздающиеся торренты"
        elif filter_type == "paused":
            torrents = [t for t in all_torrents if t["status"] == "paused"]
            title = "⏸️ Приостановленные торренты"
        elif filter_type == "error":
            torrents = [t for t in all_torrents if t["status"] == "error"]
            title = "❌ Торренты с ошибками"
        else:
            torrents = all_torrents
            title = "📋 Все торренты"

        if not torrents:
            try:
                await callback.message.edit_text(
                    f"{title}\n\n📭 Торрентов в этой категории нет",
                    reply_markup=get_torrents_filter_keyboard()
                )
            except Exception as e:
                if "message is not modified" in str(e):
                    # Сообщение не изменилось, игнорируем ошибку
                    pass
                else:
                    raise
            return

        # Сортируем по ID (примерно по дате добавления)
        torrents_sorted = sorted(torrents, key=lambda x: int(x["id"]), reverse=True)

        # Пагинация
        page_size = 20
        start_idx = page * page_size
        end_idx = start_idx + page_size
        torrents_page = torrents_sorted[start_idx:end_idx]

        has_next = end_idx < len(torrents_sorted)
        has_prev = page > 0

        text = f"<b>{title}</b>\n\n"

        for torrent in torrents_page:
            # Определяем иконку по статусу
            status_icons = {
                "downloading": "⬇️",
                "seeding": "🌱",
                "paused": "⏸️",
                "error": "❌",
                "completed": "✅"
            }
            status_icon = status_icons.get(torrent["status"], "❓")
            progress = torrent.get("progress", 0)

            # Обрезаем длинные имена
            name = torrent['name'][:45] + "..." if len(torrent['name']) > 45 else torrent['name']

            text += (
                f"{status_icon} <b>{name}</b>\n"
                f"📊 Прогресс: {progress:.1f}%\n"
                f"📁 {torrent['download_dir']}\n"
                f"🎛️ /manage_{torrent['id']} - Управление\n\n"
            )

        # Добавляем счётчик и информацию о пагинации
        current_count = len(torrents_page)
        total_count = len(torrents)
        page_info = f"Страница {page + 1}, показано: {current_count}"
        if total_count > page_size:
            page_info += f" из {total_count}"
        text += f"<i>{page_info}</i>"

        try:
            await callback.message.edit_text(text, reply_markup=get_torrents_filter_keyboard(filter_type, page, has_prev, has_next))
        except Exception as e:
            if "message is not modified" in str(e):
                # Сообщение не изменилось, игнорируем ошибку
                pass
            else:
                raise

    except Exception as e:
        logger.error(f"Ошибка получения списка торрентов: {e}")
        await callback.message.edit_text(
            "❌ Ошибка при получении списка торрентов",
            reply_markup=get_torrents_filter_keyboard()
        )

    await callback.answer()


@router.callback_query(F.data == "back_to_main")
async def handle_back_to_main(callback: CallbackQuery):
    """Вернуться в главное меню"""
    await callback.message.edit_text(
        f"🏠 <b>Добро пожаловать в домашний медиа-сервер!</b>\n\n"
        f"Я помогу вам управлять торрентами и медиафайлами.\n\n"
        f"<b>Основные функции:</b>\n"
        f"• 📥 Загрузка торрентов\n"
        f"• 🔄 Управление хранилищами\n"
        f"• 💾 Мониторинг дискового пространства\n\n"
        f"Отправьте торрент файл или magnet ссылку для начала!",
        reply_markup=get_main_menu_keyboard()
    )
    await callback.answer()


@router.callback_query(F.data == "storage_info")
async def handle_storage_info(callback: CallbackQuery):
    """Показать информацию о хранилищах"""
    try:
        await callback.message.edit_text(
            "💾 <b>Информация о хранилищах:</b>\n\n"
            "Выберите действие:",
            reply_markup=get_storage_menu_keyboard()
        )

    except Exception as e:
        logger.error(f"Ошибка отображения меню хранилищ: {e}")
        await callback.message.edit_text(
            "❌ Ошибка при получении информации о хранилищах",
            reply_markup=get_main_menu_keyboard()
        )

    await callback.answer()


@router.callback_query(F.data == "storage_usage")
async def handle_storage_usage(callback: CallbackQuery):
    """Показать использование дисков"""
    try:
        client = HttpClient(get_api_endpoints()["STORAGE_MONITOR"])
        response = await client.get("/storage/usage")

        if not response:
            await callback.message.edit_text(
                "❌ Сервис мониторинга хранилищ недоступен",
                reply_markup=get_storage_menu_keyboard()
            )
            return

        text = "📊 <b>Использование дисков:</b>\n\n"

        # Обрабатываем данные по tier'ам
        for tier_name, tier_data in response.items():
            if not tier_data:
                continue

            text += f"<b>🔥 {tier_name.upper()} Storage:</b>\n"

            for content_type, disk_info in tier_data.items():
                # Создаем визуальный индикатор заполненности
                usage_percent = float(disk_info["use_percent"].rstrip('%'))
                bar_length = 10
                filled = int(usage_percent / 10)
                bar = "█" * filled + "░" * (bar_length - filled)

                # Выбираем эмодзи по уровню заполненности
                if usage_percent >= 90:
                    status_emoji = "🚨"
                elif usage_percent >= 75:
                    status_emoji = "⚠️"
                else:
                    status_emoji = "✅"

                text += (
                    f"  📁 <b>{content_type.title()}:</b>\n"
                    f"  {status_emoji} [{bar}] {disk_info['use_percent']}\n"
                    f"  💾 Свободно: {disk_info['available']} из {disk_info['size']}\n"
                    f"  📂 {disk_info['mount_point']}\n\n"
                )

        await callback.message.edit_text(text, reply_markup=get_storage_menu_keyboard())

    except Exception as e:
        logger.error(f"Ошибка получения использования дисков: {e}")
        await callback.message.edit_text(
            "❌ Ошибка при получении информации о дисках",
            reply_markup=get_storage_menu_keyboard()
        )

    await callback.answer()


@router.callback_query(F.data == "storage_directories")
async def handle_storage_directories(callback: CallbackQuery):
    """Показать директории хранилищ"""
    try:
        await callback.message.edit_text(
            "📁 <b>Просмотр директорий хранилищ:</b>\n\n"
            "Выберите хранилище:",
            reply_markup=get_storage_tier_keyboard()
        )

    except Exception as e:
        logger.error(f"Ошибка отображения меню директорий: {e}")
        await callback.message.edit_text(
            "❌ Ошибка при отображении меню",
            reply_markup=get_storage_menu_keyboard()
        )

    await callback.answer()


@router.callback_query(F.data.startswith("directories_"))
async def handle_show_directories(callback: CallbackQuery):
    """Показать содержимое конкретного хранилища"""
    try:
        tier_name = callback.data.split("_")[1]

        client = HttpClient(get_api_endpoints()["STORAGE_MONITOR"])
        response = await client.get("/storage/directories")

        if not response:
            await callback.message.edit_text(
                "❌ Сервис мониторинга хранилищ недоступен",
                reply_markup=get_storage_tier_keyboard()
            )
            return

        text = f"📁 <b>{tier_name.upper()} Storage - Директории:</b>\n\n"

        # Фильтруем только нужный tier
        found_content = False
        for key, directories in response.items():
            if key.startswith(f"{tier_name}_"):
                content_type = key.split("_", 1)[1]

                if directories:
                    found_content = True
                    text += f"<b>📺 {content_type.title()}:</b>\n"

                    # Сортируем по размеру (если возможно)
                    try:
                        directories_sorted = sorted(
                            directories,
                            key=lambda x: float(x['size'].rstrip('GMK')) if x['size'][:-1].replace('.', '').isdigit() else 0,
                            reverse=True
                        )
                    except:
                        directories_sorted = directories

                    # Показываем только первые 10 директорий
                    for i, dir_info in enumerate(directories_sorted[:10]):
                        text += f"  📂 {dir_info['name']} ({dir_info['size']})\n"

                    if len(directories_sorted) > 10:
                        text += f"  ... и еще {len(directories_sorted) - 10} директорий\n"

                    text += "\n"

        if not found_content:
            text += "📭 Директории не найдены или пусты\n"

        await callback.message.edit_text(text, reply_markup=get_storage_tier_keyboard())

    except Exception as e:
        logger.error(f"Ошибка получения директорий: {e}")
        await callback.message.edit_text(
            "❌ Ошибка при получении списка директорий",
            reply_markup=get_storage_tier_keyboard()
        )

    await callback.answer()


@router.callback_query(F.data == "cancel")
async def handle_cancel(callback: CallbackQuery):
    """Обработка отмены"""
    await callback.message.edit_text(
        "❌ Действие отменено",
        reply_markup=get_main_menu_keyboard()
    )
    await callback.answer()


@router.message(F.text.startswith("/manage_"))
async def handle_manage_torrent(message: Message):
    """Обработка команды управления торрентом"""
    try:
        torrent_id = message.text.split("_")[1]

        # Получаем информацию о торренте
        client = HttpClient(get_api_endpoints()["TORRENT_MANAGER"])
        torrent = await client.get(f"/torrents/{torrent_id}")

        if not torrent:
            await message.answer("❌ Торрент не найден")
            return

        # Определяем текущее хранилище
        from shared.utils import detect_storage_type
        current_storage = detect_storage_type(torrent["download_dir"])

        status_icons = {
            "downloading": "⬇️",
            "seeding": "🌱",
            "paused": "⏸️",
            "error": "❌",
            "completed": "✅"
        }
        status_icon = status_icons.get(torrent["status"], "❓")

        size_gb = torrent["size"] / (1024 * 1024 * 1024)

        text = (
            f"🎛️ <b>Управление торрентом</b>\n\n"
            f"{status_icon} <b>{torrent['name']}</b>\n\n"
            f"📊 Прогресс: {torrent['progress']:.1f}%\n"
            f"📦 Размер: {size_gb:.2f} GB\n"
            f"💾 Хранилище: {current_storage.value.upper()}\n"
            f"📂 Путь: {torrent['download_dir']}\n"
        )

        await message.answer(text, reply_markup=get_torrent_management_keyboard(torrent_id))

    except Exception as e:
        logger.error(f"Ошибка управления торрентом: {e}")
        await message.answer("❌ Ошибка при получении информации о торренте")


@router.callback_query(F.data.startswith("torrent_move_"))
async def handle_torrent_move_request(callback: CallbackQuery):
    """Обработка запроса на перемещение торрента"""
    try:
        torrent_id = callback.data.split("_")[2]

        # Получаем информацию о торренте и доступные пути
        client = HttpClient(get_api_endpoints()["TORRENT_MANAGER"])

        # Параллельно получаем информацию о торренте и доступные пути
        torrent_response = await client.get(f"/torrents/{torrent_id}")
        paths_response = await client.get("/storage/paths")

        if not torrent_response:
            await callback.message.edit_text("❌ Торрент не найден")
            return

        if not paths_response or not paths_response.get("success"):
            await callback.message.edit_text("❌ Ошибка получения путей хранилищ")
            return

        torrent = torrent_response
        storage_paths = paths_response["data"]["paths"]

        from shared.utils import detect_storage_type
        current_storage = detect_storage_type(torrent["download_dir"])

        # Сохраняем пути в глобальном словаре для использования в следующем обработчике
        temp_torrents[f"paths_{torrent_id}"] = storage_paths

        await callback.message.edit_text(
            f"📁 <b>Перемещение торрента</b>\n\n"
            f"🎬 <b>{torrent['name']}</b>\n\n"
            f"📊 Текущее хранилище: {current_storage.value.upper()}\n"
            f"📂 Текущий путь: {torrent['download_dir']}\n\n"
            f"Выберите новое расположение:",
            reply_markup=get_move_torrent_keyboard(torrent_id, storage_paths)
        )

    except Exception as e:
        logger.error(f"Ошибка при подготовке перемещения: {e}")
        await callback.message.edit_text("❌ Ошибка при подготовке перемещения")

    await callback.answer()


@router.callback_query(F.data.startswith("move_torrent_"))
async def handle_torrent_move_execute(callback: CallbackQuery):
    """Выполнение перемещения торрента"""
    try:
        parts = callback.data.split("_")
        torrent_id = parts[2]
        path_index = int(parts[3])

        # Сразу отвечаем на callback чтобы избежать timeout
        await callback.answer()

        # Получаем пути из временного хранилища
        storage_paths = temp_torrents.get(f"paths_{torrent_id}")
        if not storage_paths or path_index >= len(storage_paths):
            await callback.message.edit_text(
                "❌ Ошибка: пути хранилищ не найдены",
                reply_markup=get_main_menu_keyboard()
            )
            return

        selected_path = storage_paths[path_index]
        new_location = selected_path["path"]

        # Показываем сообщение о начале процесса
        await callback.message.edit_text(
            f"🔄 <b>Перемещение торрента...</b>\n\n"
            f"📁 В: {selected_path['label']}\n"
            f"📂 Путь: {new_location}\n\n"
            f"⏳ Пожалуйста, подождите. Для больших файлов это может занять несколько минут.",
            reply_markup=None
        )

        # Отправляем запрос на перемещение
        client = HttpClient(get_api_endpoints()["TORRENT_MANAGER"])

        request_data = MoveTorrentRequest(
            torrent_id=torrent_id,
            new_location=new_location,  # Передаем полный путь
            move_data=True
        )

        response = await client.post("/move-torrent", request_data.dict())

        if response.get("success"):
            await callback.message.edit_text(
                f"✅ <b>Торрент успешно перемещен!</b>\n\n"
                f"📁 Новое расположение: {selected_path['label']}\n"
                f"📂 Путь: {new_location}\n\n"
                f"🔄 Transmission успешно переместил файлы.",
                reply_markup=get_main_menu_keyboard()
            )

            # Очищаем временные данные
            temp_torrents.pop(f"paths_{torrent_id}", None)
        else:
            await callback.message.edit_text(
                f"❌ <b>Ошибка перемещения:</b>\n\n"
                f"{response.get('message', 'Неизвестная ошибка')}",
                reply_markup=get_main_menu_keyboard()
            )

    except Exception as e:
        logger.error(f"Ошибка выполнения перемещения: {e}")
        await callback.message.edit_text(
            "❌ Ошибка при выполнении перемещения",
            reply_markup=get_main_menu_keyboard()
        )


@router.callback_query(F.data.startswith("torrent_start_"))
async def handle_torrent_start(callback: CallbackQuery):
    """Запуск торрента"""
    try:
        torrent_id = callback.data.split("_")[2]

        client = HttpClient(get_api_endpoints()["TORRENT_MANAGER"])
        response = await client.post(f"/torrents/{torrent_id}/control?action=start")

        if response.get("success"):
            await callback.answer("✅ Торрент запущен")
        else:
            await callback.answer("❌ Ошибка запуска торрента")

    except Exception as e:
        logger.error(f"Ошибка запуска торрента: {e}")
        await callback.answer("❌ Ошибка запуска торрента")


@router.callback_query(F.data.startswith("torrent_pause_"))
async def handle_torrent_pause(callback: CallbackQuery):
    """Приостановка торрента"""
    try:
        torrent_id = callback.data.split("_")[2]

        client = HttpClient(get_api_endpoints()["TORRENT_MANAGER"])
        response = await client.post(f"/torrents/{torrent_id}/control?action=stop")

        if response.get("success"):
            await callback.answer("⏸️ Торрент приостановлен")
        else:
            await callback.answer("❌ Ошибка приостановки торрента")

    except Exception as e:
        logger.error(f"Ошибка приостановки торрента: {e}")
        await callback.answer("❌ Ошибка приостановки торрента")


@router.callback_query(F.data.startswith("torrent_delete_"))
async def handle_torrent_delete(callback: CallbackQuery):
    """Удаление торрента (с подтверждением)"""
    try:
        torrent_id = callback.data.split("_")[2]

        # Получаем информацию о торренте для подтверждения
        client = HttpClient(get_api_endpoints()["TORRENT_MANAGER"])
        torrent = await client.get(f"/torrents/{torrent_id}")

        if not torrent:
            await callback.answer("❌ Торрент не найден")
            return

        await callback.message.edit_text(
            f"⚠️ <b>Подтверждение удаления</b>\n\n"
            f"🎬 <b>{torrent['name']}</b>\n\n"
            f"⚠️ <b>ВНИМАНИЕ:</b> Торрент и ВСЕ файлы будут удалены с диска!\n"
            f"Это действие нельзя отменить.",
            reply_markup=get_confirmation_keyboard("delete_torrent", torrent_id)
        )

    except Exception as e:
        logger.error(f"Ошибка подтверждения удаления: {e}")
        await callback.answer("❌ Ошибка подтверждения удаления")

    await callback.answer()


@router.callback_query(F.data.startswith("confirm_delete_torrent_"))
async def handle_confirm_delete_torrent(callback: CallbackQuery):
    """Подтверждение удаления торрента"""
    try:
        torrent_id = callback.data.split("_")[3]

        client = HttpClient(get_api_endpoints()["TORRENT_MANAGER"])
        response = await client.post(f"/torrents/{torrent_id}/control?action=remove_data")

        if response.get("success"):
            await callback.message.edit_text(
                "✅ Торрент и файлы успешно удалены с диска",
                reply_markup=get_main_menu_keyboard()
            )
        else:
            await callback.message.edit_text(
                f"❌ Ошибка удаления торрента:\n{response.get('message', 'Неизвестная ошибка')}",
                reply_markup=get_main_menu_keyboard()
            )

    except Exception as e:
        logger.error(f"Ошибка удаления торрента: {e}")
        await callback.message.edit_text(
            "❌ Ошибка при удалении торрента",
            reply_markup=get_main_menu_keyboard()
        )

    await callback.answer()


def setup_handlers(dp):
    """Настройка обработчиков"""
    dp.include_router(router)