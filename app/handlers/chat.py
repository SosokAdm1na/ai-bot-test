import logging
from aiogram import Router, types
from aiogram.dispatcher.event.bases import SkipHandler

from app.constants import Modes, TEXT_MODEL_ID
from app.db import ensure_user, get_state
from app.handlers.common import can_user_send
from app.openrouter import call_openrouter

router = Router()


def extract_text(resp: dict) -> str:
    try:
        msg = resp["choices"][0]["message"]
        content = msg.get("content", "")
        if isinstance(content, list):
            parts = []
            for p in content:
                if isinstance(p, dict) and p.get("type") == "text":
                    parts.append(p.get("text", ""))
            return "\n".join([x for x in parts if x]).strip()
        if isinstance(content, str):
            return content.strip()
    except Exception:
        pass
    return ""


@router.message()
async def chat_text_router(message: types.Message):
    uid = message.from_user.id
    await ensure_user(uid)

    text = (message.text or "").strip()
    if not text:
        return

    st = await get_state(uid)
    mode = st.get("mode") or Modes.CHAT

    # только CHAT; иначе пропускаем событие дальше по роутерам
    if mode != Modes.CHAT:
        raise SkipHandler()

    ok, reason = await can_user_send(uid)
    if not ok:
        await message.answer(reason)
        return

    await message.bot.send_chat_action(message.chat.id, action="typing")
    try:
        payload = {
            "model": TEXT_MODEL_ID,
            "messages": [{"role": "user", "content": text}],
            "temperature": 0.7,
            "max_tokens": 700,
        }
        resp = await call_openrouter(payload)
        answer = extract_text(resp) or "Пустой ответ от модели. Попробуй переформулировать запрос."
        await message.answer(answer)
    except Exception:
        logging.exception("CHAT error")
        await message.answer("😕 Не получилось получить ответ. Попробуй ещё раз чуть позже.")