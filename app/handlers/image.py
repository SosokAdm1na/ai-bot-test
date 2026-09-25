import base64
import logging

from aiogram import Router, types
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.types import BufferedInputFile

from app.constants import Modes, IMG_FAST_MODEL_ID
from app.db import ensure_user, get_state, set_last_prompt
from app.handlers.common import can_user_send
from app.keyboards import regen_kb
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
    # только IMAGE; иначе пропускаем событие дальше по роутерам
    if (st.get("mode") or Modes.CHAT) != Modes.IMAGE:
        raise SkipHandler()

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

        if url.startswith("data:"):
            # base64 data-url: отправляем как файл, ссылка Telegram не подойдёт
            header, _, b64data = url.partition(",")
            try:
                photo = BufferedInputFile(base64.b64decode(b64data), filename="image.png")
            except Exception:
                await progress.edit_text("Не получилось получить изображение от провайдера. Попробуй переформулировать запрос.")
                return
            await message.answer_photo(photo=photo, caption=prompt[:1024], reply_markup=regen_kb())
        else:
            await message.answer_photo(photo=url, caption=prompt[:1024], reply_markup=regen_kb())

        await progress.delete()

    except Exception as e:
        logging.exception("Image generation failed: %s", e)
        try:
            await progress.edit_text("Ошибка генерации изображения. Попробуй ещё раз позже.")
        except Exception:
            pass


@router.callback_query(lambda c: (c.data or "") == "img:regen")
async def image_regen(cb: types.CallbackQuery):
    """Повторная генерация по последнему промпту (кнопка под картинкой)."""
    await cb.answer()
    uid = cb.from_user.id
    await ensure_user(uid)

    st = await get_state(uid)
    if (st.get("mode") or Modes.CHAT) != Modes.IMAGE:
        await cb.message.answer("Переключись в режим 🖼 Генерация изображений и попробуй снова.")
        return

    prompt = (st.get("last_prompt") or "").strip()
    if not prompt:
        await cb.message.answer("Нет сохранённого запроса. Отправь описание картинки текстом.")
        return

    ok, reason = await can_user_send(uid)
    if not ok:
        await cb.message.answer(reason)
        return

    progress = await cb.message.answer("Генерирую ещё вариант…")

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

        if url.startswith("data:"):
            _, _, b64data = url.partition(",")
            try:
                photo = BufferedInputFile(base64.b64decode(b64data), filename="image.png")
            except Exception:
                await progress.edit_text("Не получилось получить изображение от провайдера. Попробуй переформулировать запрос.")
                return
            await cb.message.answer_photo(photo=photo, caption=prompt[:1024], reply_markup=regen_kb())
        else:
            await cb.message.answer_photo(photo=url, caption=prompt[:1024], reply_markup=regen_kb())

        await progress.delete()

    except Exception as e:
        logging.exception("Image regen failed: %s", e)
        try:
            await progress.edit_text("Ошибка генерации изображения. Попробуй ещё раз позже.")
        except Exception:
            pass
