from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest

from app.db import get_state, set_panel_message_id


async def upsert_panel(
    bot: Bot,
    chat_id: int,
    user_id: int,
    text: str,
    reply_markup,
) -> int:
    """
    Гарантирует, что у пользователя есть одно panel-сообщение.
    Пытается отредактировать существующее; если нельзя — отправляет новое и сохраняет message_id.
    """
    st = await get_state(user_id)
    mid = st.get("panel_message_id")

    if mid:
        try:
            await bot.edit_message_text(
                chat_id=chat_id,
                message_id=int(mid),
                text=text,
                reply_markup=reply_markup,
            )
            return int(mid)
        except TelegramBadRequest:
            # например: message to edit not found / not modified / can't be edited
            pass
        except Exception:
            pass

    msg = await bot.send_message(chat_id, text, reply_markup=reply_markup)
    await set_panel_message_id(user_id, msg.message_id)
    return msg.message_id