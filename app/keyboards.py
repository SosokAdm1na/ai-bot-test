from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup
from app.constants import Modes


def reply_menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="📋 Меню")]],
        resize_keyboard=True,
        is_persistent=True,
    )


def main_menu_kb(current_mode: str | None, is_admin: bool) -> InlineKeyboardMarkup:
    def mark(mode: str, title: str) -> str:
        return f"{title} ✓" if current_mode == mode else title

    rows = [
        [InlineKeyboardButton(text=mark(Modes.CHAT, "📝 Текстовая модель"), callback_data=f"menu:{Modes.CHAT}")],
        [InlineKeyboardButton(text=mark(Modes.IMAGE, "🖼 Генерация изображений"), callback_data=f"menu:{Modes.IMAGE}")],
        [InlineKeyboardButton(text=mark(Modes.HR, "🧑‍💼 HR ассистент"), callback_data=f"menu:{Modes.HR}")],
    ]

    if is_admin:
        rows.append([InlineKeyboardButton(text="📣 Broadcast (админ)", callback_data="admin:broadcast")])

    rows.append([InlineKeyboardButton(text="🤖 Заказать бота", callback_data="menu:order")])
    rows.append([InlineKeyboardButton(text="❓ Как пользоваться", callback_data="menu:howto")])

    return InlineKeyboardMarkup(inline_keyboard=rows)


def back_to_menu_kb():
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="⬅️ В меню", callback_data="menu:root")]]
    )


def order_kb():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✉️ Написать в Telegram", url="https://t.me/sosok_adm1na")],
            [InlineKeyboardButton(text="⬅️ В меню", callback_data="menu:root")],
        ]
    )


def broadcast_kb():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📝 Ввести текст", callback_data="admin:bc_set")],
            [InlineKeyboardButton(text="👀 Предпросмотр", callback_data="admin:bc_preview")],
            [InlineKeyboardButton(text="✅ Отправить всем", callback_data="admin:bc_send")],
            [InlineKeyboardButton(text="♻️ Сброс", callback_data="admin:bc_reset")],
            [InlineKeyboardButton(text="⬅️ В меню", callback_data="menu:root")],
        ]
    )


def regen_kb():
    """
    Кнопка для повторной генерации изображения.
    Используется в image.py
    """
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔁 Ещё вариант", callback_data="img:regen")]
        ]
    )