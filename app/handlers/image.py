import logging

from aiogram import Router, types
from aiogram.types import BufferedInputFile

from app.constants import Modes, IMG_FAST_MODEL_ID
from app.db import ensure_user, get_state, set_last_prompt
from app.handlers.common import can_user_send
from app.openrouter import call_openrouter

router = Router()


def _extract_image_url(resp: dict) -> str | None:
    """
    OpenRouter часто возвращает изображение в message.images[0].url
    """
    try:
        msg = resp["choices"][0]["message"]
        images = msg.get("images")
        if isinstance(images, list) and images:
            url = images[0].get("url")
            if url:
                return url
    except Exception:
        pass
    return None


@router.message()
async def image_handler(message: types.Message):
    uid = message.from_user.id
    await ensure_user(uid)

    st = await get_state(uid)
    if (st.get("mode") or Modes.CHAT) != Modes.IMAGE:
        return

    prompt = (message.text or "").strip()
    if not prompt:
        return

    ok, reason = await can_user_send(uid)
    if not ok:
        await message.answer(reason)
        return

    await set_last_prompt(uid, prompt)

    progress = await message.answer("Генерирую изображение…")

    try:
        resp = await call_openrouter(
            {
                "model": IMG_FAST_MODEL_ID,
                "messages": [{"role": "user", "content": prompt}],
            }
        )

        url = _extract_image_url(resp)
        if not url:
            await progress.edit_text("Не получилось получить изображение от провайдера. Попробуй переформулировать запрос.")
            return

        # Обычно OpenRouter отдаёт url на картинку
        # Просто отправляем ссылку как фото (Телеграм сам подтянет)
        await message.answer_photo(photo=url)

        await progress.delete()

    except Exception as e:
        logging.exception("Image generation failed: %s", e)
        try:
            await progress.edit_text("Ошибка генерации изображения. Попробуй ещё раз позже.")
        except Exception:
            pass