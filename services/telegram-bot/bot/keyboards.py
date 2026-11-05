"""Клавиатуры для бота"""
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder

from shared.models import StorageType, ContentType


def get_storage_selection_keyboard(content_type: ContentType = ContentType.OTHER) -> InlineKeyboardMarkup:
    """Клавиатура выбора хранилища"""
    builder = InlineKeyboardBuilder()

    # Иконки для разных типов хранилища
    storage_icons = {
        StorageType.HOT: "🔥",
        StorageType.WARM: "💾",
        StorageType.COLD: "🧊"
    }

    # Создаем кнопки для каждого типа хранилища
    for storage in [StorageType.HOT, StorageType.WARM, StorageType.COLD]:
        icon = storage_icons[storage]
        text = f"{icon} {storage.value.upper()}"
        callback_data = f"storage_{storage.value}_{content_type.value}"
        builder.add(InlineKeyboardButton(text=text, callback_data=callback_data))

    builder.adjust(1)  # По одной кнопке в ряд
    return builder.as_markup()


def get_content_type_keyboard() -> InlineKeyboardMarkup:
    """Клавиатура выбора типа контента"""
    builder = InlineKeyboardBuilder()

    content_icons = {
        ContentType.MOVIE: "🎬",
        ContentType.SERIES: "📺",
        ContentType.OTHER: "📁"
    }

    for content_type in [ContentType.MOVIE, ContentType.SERIES, ContentType.OTHER]:
        icon = content_icons[content_type]
        text = f"{icon} {content_type.value.title()}"
        callback_data = f"content_{content_type.value}"
        builder.add(InlineKeyboardButton(text=text, callback_data=callback_data))

    builder.adjust(2)  # По две кнопки в ряд
    return builder.as_markup()


def get_torrent_management_keyboard(torrent_id: str) -> InlineKeyboardMarkup:
    """Клавиатура управления торрентом"""
    builder = InlineKeyboardBuilder()

    buttons = [
        ("▶️ Запустить", f"torrent_start_{torrent_id}"),
        ("⏸️ Пауза", f"torrent_pause_{torrent_id}"),
        ("🗑️ Удалить", f"torrent_delete_{torrent_id}"),
        ("📁 Переместить", f"torrent_move_{torrent_id}"),
        ("ℹ️ Информация", f"torrent_info_{torrent_id}")
    ]

    for text, callback_data in buttons:
        builder.add(InlineKeyboardButton(text=text, callback_data=callback_data))

    builder.adjust(2)  # По две кнопки в ряд
    return builder.as_markup()


def get_move_torrent_keyboard(torrent_id: str, storage_paths: list = None) -> InlineKeyboardMarkup:
    """Клавиатура для перемещения торрента с выбором конкретных путей"""
    builder = InlineKeyboardBuilder()

    if storage_paths:
        # Используем переданные пути
        for i, path_info in enumerate(storage_paths):
            text = path_info["label"]
            # Кодируем индекс пути в callback_data
            callback_data = f"move_torrent_{torrent_id}_{i}"
            builder.add(InlineKeyboardButton(text=text, callback_data=callback_data))
    else:
        # Fallback к старой логике
        storage_icons = {
            StorageType.HOT: "🔥",
            StorageType.WARM: "💾",
            StorageType.COLD: "🧊"
        }

        for storage in [StorageType.HOT, StorageType.WARM, StorageType.COLD]:
            icon = storage_icons[storage]
            text = f"{icon} Переместить в {storage.value.upper()}"
            callback_data = f"move_torrent_{torrent_id}_{storage.value}"
            builder.add(InlineKeyboardButton(text=text, callback_data=callback_data))

    # Кнопка отмены
    builder.add(InlineKeyboardButton(text="❌ Отмена", callback_data="cancel"))

    builder.adjust(1)
    return builder.as_markup()


def get_main_menu_keyboard() -> InlineKeyboardMarkup:
    """Главное меню бота"""
    builder = InlineKeyboardBuilder()

    buttons = [
        ("📥 Мои торренты", "my_torrents"),
        ("💾 Хранилища", "storage_info")
    ]

    for text, callback_data in buttons:
        builder.add(InlineKeyboardButton(text=text, callback_data=callback_data))

    builder.adjust(2)
    return builder.as_markup()


def get_confirmation_keyboard(action: str, item_id: str = "") -> InlineKeyboardMarkup:
    """Клавиатура подтверждения действия"""
    builder = InlineKeyboardBuilder()

    yes_callback = f"confirm_{action}_{item_id}" if item_id else f"confirm_{action}"
    no_callback = "cancel"

    builder.add(
        InlineKeyboardButton(text="✅ Да", callback_data=yes_callback),
        InlineKeyboardButton(text="❌ Нет", callback_data=no_callback)
    )

    builder.adjust(2)
    return builder.as_markup()


def get_back_keyboard() -> InlineKeyboardMarkup:
    """Простая кнопка назад"""
    builder = InlineKeyboardBuilder()
    builder.add(InlineKeyboardButton(text="🔙 Назад", callback_data="back"))
    return builder.as_markup()


def get_torrents_filter_keyboard(current_filter: str = None, page: int = 0, has_prev: bool = False, has_next: bool = False) -> InlineKeyboardMarkup:
    """Создать клавиатуру фильтров торрентов с пагинацией"""
    builder = InlineKeyboardBuilder()

    # Фильтры торрентов (если не на странице списка)
    if current_filter is None:
        builder.add(InlineKeyboardButton(
            text="📋 Все (последние 20)",
            callback_data="torrents_all_0"
        ))
        builder.add(InlineKeyboardButton(
            text="⬇️ Загружаются",
            callback_data="torrents_downloading_0"
        ))
        builder.add(InlineKeyboardButton(
            text="🌱 Раздаются",
            callback_data="torrents_seeding_0"
        ))
        builder.add(InlineKeyboardButton(
            text="⏸️ Приостановлены",
            callback_data="torrents_paused_0"
        ))
        builder.add(InlineKeyboardButton(
            text="❌ С ошибками",
            callback_data="torrents_error_0"
        ))
        builder.add(InlineKeyboardButton(
            text="🔙 Назад",
            callback_data="back_to_main"
        ))

        builder.adjust(2, 2, 1, 1)
    else:
        # Пагинация (если просматриваем список)
        pagination_buttons = []

        if has_prev:
            pagination_buttons.append(InlineKeyboardButton(
                text="⬅️ Предыдущие",
                callback_data=f"torrents_{current_filter}_{page-1}"
            ))

        if has_next:
            pagination_buttons.append(InlineKeyboardButton(
                text="Следующие ➡️",
                callback_data=f"torrents_{current_filter}_{page+1}"
            ))

        if pagination_buttons:
            for btn in pagination_buttons:
                builder.add(btn)
            builder.adjust(len(pagination_buttons))

        # Кнопка назад к фильтрам
        builder.add(InlineKeyboardButton(
            text="🔙 К фильтрам",
            callback_data="my_torrents"
        ))

    return builder.as_markup()


def get_storage_menu_keyboard() -> InlineKeyboardMarkup:
    """Меню для управления хранилищами"""
    builder = InlineKeyboardBuilder()

    buttons = [
        ("📊 Использование дисков", "storage_usage"),
        ("📁 Просмотр директорий", "storage_directories"),
        ("🔙 Главное меню", "back_to_main")
    ]

    for text, callback_data in buttons:
        builder.add(InlineKeyboardButton(text=text, callback_data=callback_data))

    builder.adjust(1)  # По одной кнопке в ряд
    return builder.as_markup()


def get_storage_tier_keyboard() -> InlineKeyboardMarkup:
    """Клавиатура выбора хранилища для просмотра директорий"""
    builder = InlineKeyboardBuilder()

    storage_tiers = [
        ("🔥 HOT Storage", "directories_hot"),
        ("💾 WARM Storage", "directories_warm"),
        ("🧊 COLD Storage", "directories_cold"),
        ("🔙 Назад к хранилищам", "storage_info")
    ]

    for text, callback_data in storage_tiers:
        builder.add(InlineKeyboardButton(text=text, callback_data=callback_data))

    builder.adjust(1)
    return builder.as_markup()