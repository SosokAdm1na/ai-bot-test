import json
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from aiogram import Router, types
from aiogram.filters import CommandStart
from aiogram.types import FSInputFile

from app.config import cfg
from app.constants import Modes, DAILY_TEXT_LIMIT, DAILY_IMAGE_LIMIT, DAILY_HR_LIMIT
from app.db import (
    ensure_user,
    get_state,
    set_daily_counters,
    set_antispam_blob,
)
from app.keyboards import reply_menu, main_menu_kb
from app.services.cleanup import upsert_panel

router = Router()

try:
    TZ = ZoneInfo("Europe/Riga")
except Exception:
    TZ = ZoneInfo("UTC")

# антиспам
MIN_SECONDS_BETWEEN_MSG = 1.2
BURST_WINDOW_SEC = 10
BURST_MAX_MSG = 7


def today_key() -> str:
    return datetime.now(TZ).date().isoformat()


async def can_user_send(user_id: int) -> tuple[bool, str]:
    """
    Единая проверка:
    - админы без ограничений
    - суточные лимиты по режимам
    - антиспам/скорость
    """
    if user_id in cfg.ADMIN_IDS:
        return True, ""

    st = await get_state(user_id)

    key = today_key()
    cur_key = (st.get("daily_key") or key)

    text_c = int(st.get("daily_text_count") or 0)
    img_c = int(st.get("daily_image_count") or 0)
    hr_c = int(st.get("daily_hr_count") or 0)

    if cur_key != key:
        cur_key = key
        text_c = img_c = hr_c = 0
        await set_daily_counters(user_id, cur_key, text_c, img_c, hr_c)

    mode = st.get("mode") or Modes.CHAT

    if mode == Modes.CHAT and text_c >= DAILY_TEXT_LIMIT:
        return False, f"Лимит на сегодня: {DAILY_TEXT_LIMIT} текстовых запросов."
    if mode == Modes.IMAGE and img_c >= DAILY_IMAGE_LIMIT:
        return False, f"Лимит на сегодня: {DAILY_IMAGE_LIMIT} генерации изображений."
    if mode == Modes.HR and hr_c >= DAILY_HR_LIMIT:
        return False, f"Лимит на сегодня: {DAILY_HR_LIMIT} сообщений в HR-режиме."

    now = time.time()
    last_ts = st.get("last_ts")
    if last_ts and (now - float(last_ts)) < MIN_SECONDS_BETWEEN_MSG:
        return False, "Слишком быстро 🙂 Подожди секунду и попробуй ещё раз."

    burst = []
    try:
        burst = json.loads(st.get("burst_json") or "[]")
    except Exception:
        burst = []
    burst = [x for x in burst if (now - float(x)) <= BURST_WINDOW_SEC]
    if len(burst) >= BURST_MAX_MSG:
        return False, "Дай пару секунд 🙂 Похоже на слишком частые сообщения."

    burst.append(now)

    # инкремент по текущему режиму
    if mode == Modes.CHAT:
        text_c += 1
    elif mode == Modes.IMAGE:
        img_c += 1
    elif mode == Modes.HR:
        hr_c += 1

    await set_daily_counters(user_id, cur_key, text_c, img_c, hr_c)
    await set_antispam_blob(user_id, now, json.dumps(burst))

    return True, ""


WELCOME_TEXT = (
    "Привет 👋\n\n"
    "Это бот с AI-инструментами, которые помогают быстрее думать, создавать и автоматизировать задачи.\n\n"
    "Бот работает на последней версии ChatGPT — GPT-5.2.\n\n"
    "🚀 Что умеет бот:\n\n"
    "📝 Работа с текстом\n"
    "— Напишет пост, письмо или объявление\n"
    "— Исправит ошибки и улучшит стиль\n"
    "— Сократит, расширит или структурирует текст\n"
    "— Поможет с идеями и формулировками\n\n"
    "🖼 Генерация изображений\n"
    "— Создаст картинку по твоему описанию\n"
    "— Придумает обложку, аватар, иллюстрацию\n"
    "— Подготовит визуал для соцсетей или рекламы\n\n"
    "🧑‍💼 HR-ассистент\n"
    "— Поможет составить вакансию\n"
    "— Подготовит вопросы для собеседования\n"
    "— Проанализирует ответы кандидатов\n"
    "— Сформирует структурированный отчет\n\n"
    "Выбирай режим и приступай к работе ⚡"
)


@router.message(CommandStart())
async def start(message: types.Message):
    uid = message.from_user.id
    await ensure_user(uid)

    photo = FSInputFile("assets/welcome.jpg")

    # одно сообщение: фото + caption + нижняя кнопка меню
    await message.answer_photo(
        photo=photo,
        caption=WELCOME_TEXT,
        reply_markup=reply_menu(),
    )

    is_admin = uid in cfg.ADMIN_IDS
    st = await get_state(uid)

    await upsert_panel(
        bot=message.bot,
        chat_id=message.chat.id,
        user_id=uid,
        text=(
            "━━━━━━━━━━━━━━━━━━\n"
            "⚙ Выбирай режим и следуй инструкции\n"
            "━━━━━━━━━━━━━━━━━━"
        ),
        reply_markup=main_menu_kb(st.get("mode"), is_admin),
    )


@router.message(lambda m: (m.text or "").strip() == "📋 Меню")
async def menu_button(message: types.Message):
    uid = message.from_user.id
    await ensure_user(uid)

    is_admin = uid in cfg.ADMIN_IDS
    st = await get_state(uid)

    await upsert_panel(
        bot=message.bot,
        chat_id=message.chat.id,
        user_id=uid,
        text=(
            "━━━━━━━━━━━━━━━━━━\n"
            "⚙ Выбирай режим и следуй инструкции\n"
            "━━━━━━━━━━━━━━━━━━"
        ),
        reply_markup=main_menu_kb(st.get("mode"), is_admin),
    )