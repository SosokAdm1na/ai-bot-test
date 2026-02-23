import asyncio
import base64
import json
import logging
import os
import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
from aiogram import Bot, Dispatcher, types
from aiogram.client.default import DefaultBotProperties
from aiogram.filters import CommandStart
from aiogram.types import (
    BufferedInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)
from dotenv import load_dotenv

# =========================
# ENV
# =========================
load_dotenv()

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
CORP_CERT_PATH = r"C:\certs\corp-root.cer"
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

if not BOT_TOKEN:
    raise RuntimeError("Нет TELEGRAM_BOT_TOKEN в .env")
if not OPENROUTER_API_KEY:
    raise RuntimeError("Нет OPENROUTER_API_KEY в .env")

logging.basicConfig(level=logging.INFO)
TZ = ZoneInfo("Europe/Warsaw")

# aiogram 3.7+ parse_mode через DefaultBotProperties
bot = Bot(
    token=BOT_TOKEN,
    default=DefaultBotProperties(parse_mode="Markdown"),
)
dp = Dispatcher()
sem = asyncio.Semaphore(5)

# =========================
# LIMITS
# =========================
DAILY_USER_LIMIT = 200
MIN_SECONDS_BETWEEN_MSG = 2.0
BURST_WINDOW_SEC = 10
BURST_MAX_MSG = 6

# =========================
# MODELS
# =========================
@dataclass(frozen=True)
class ModelItem:
    title: str
    model_id: str
    kind: str  # "text" or "image"


TEXT_MODEL_KEY = "text"
TEXT_MODEL = ModelItem("📝 Текстовая модель", "openai/gpt-4o-mini", "text")

# В меню оставляем: fast + premium
IMG_MODELS = {
    "img:fast": ModelItem("⚡ Быстрая генерация", "bytedance-seed/seedream-4.5", "image"),
    "img:premium": ModelItem("💎 Премиум генерация (качество)", "black-forest-labs/flux.2-pro", "image"),
}

# Скрытая модель для редактирования фото (самая стабильная для image->image)
EDIT_MODEL_ID = "google/gemini-2.5-flash-image"

ALL_MODELS_ORDER = [
    TEXT_MODEL_KEY,
    "img:fast",
    "img:premium",
]

# =========================
# USERS DB (json)
# =========================
USERS_FILE = Path("users.json")


def load_users() -> set[int]:
    if USERS_FILE.exists():
        try:
            data = json.loads(USERS_FILE.read_text(encoding="utf-8"))
            return set(map(int, data))
        except Exception:
            return set()
    return set()


def save_users(users: set[int]) -> None:
    USERS_FILE.write_text(
        json.dumps(sorted(list(users)), ensure_ascii=False, indent=2),
        encoding="utf-8"
    )


users_db: set[int] = load_users()


def remember_user(chat_id: int):
    if chat_id not in users_db:
        users_db.add(chat_id)
        save_users(users_db)


# =========================
# STATE
# =========================
user_selected_model = defaultdict(lambda: "img:fast")

# последнее фото пользователя для редактирования (data URL)
last_image: dict[int, str] = {}

# анти-спам
daily_count: dict[int, tuple[str, int]] = {}
recent_ts: dict[int, list[float]] = defaultdict(list)

# для кнопки "Ещё вариант"
last_gen_prompt: dict[int, str] = {}
last_gen_model_key: dict[int, str] = {}

# =========================
# KEYBOARDS
# =========================
def reply_menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="📋 Меню")]],
        resize_keyboard=True,
        is_persistent=True,
    )


def _current_model_title(uid: int) -> str:
    key = user_selected_model[uid]
    if key == TEXT_MODEL_KEY:
        return TEXT_MODEL.title
    return IMG_MODELS[key].title


def main_menu(uid: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"🎨 Модель: {_current_model_title(uid)}", callback_data="choose_model")],
        [InlineKeyboardButton(text="❓ Как пользоваться?", callback_data="howto")],
    ])


def back_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="back")]
    ])


def models_kb(uid: int) -> InlineKeyboardMarkup:
    kb = []
    cur = user_selected_model[uid]

    for key in ALL_MODELS_ORDER:
        if key == TEXT_MODEL_KEY:
            title = TEXT_MODEL.title
        else:
            title = IMG_MODELS[key].title

        mark = "✅ " if key == cur else ""
        kb.append([InlineKeyboardButton(text=mark + title, callback_data=f"set_model:{key}")])

    kb.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="back")])
    return InlineKeyboardMarkup(inline_keyboard=kb)


def another_variant_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔁 Ещё вариант", callback_data="regen:last")],
    ])

# =========================
# HELPERS
# =========================
def today_key() -> str:
    return datetime.now(TZ).date().isoformat()


def can_user_send(uid: int) -> tuple[bool, str]:
    key = today_key()
    cur_key, cur_count = daily_count.get(uid, (key, 0))
    if cur_key != key:
        cur_key, cur_count = key, 0

    if cur_count >= DAILY_USER_LIMIT:
        return False, f"На сегодня лимит сообщений исчерпан ({DAILY_USER_LIMIT}/день). Попробуй завтра 🙏"

    now = time.time()
    ts = recent_ts[uid]
    ts[:] = [x for x in ts if (now - x) <= BURST_WINDOW_SEC]

    if ts and (now - ts[-1]) < MIN_SECONDS_BETWEEN_MSG:
        return False, "Слишком быстро 😊 Подожди пару секунд и попробуй ещё раз."

    if len(ts) >= BURST_MAX_MSG:
        return False, "Похоже на спам 😊 Дай мне 10 секунд и продолжим."

    ts.append(now)
    daily_count[uid] = (cur_key, cur_count + 1)
    return True, ""


async def call_openrouter(payload: dict) -> dict:
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": "http://localhost",
        "X-Title": "tg-image-bot",
    }
    async with sem:
        async with httpx.AsyncClient(timeout=120, verify=CORP_CERT_PATH) as c:
            r = await c.post(OPENROUTER_URL, headers=headers, json=payload)

    if r.status_code != 200:
        raise RuntimeError(r.text)

    return r.json()


async def send_progress(chat_id: int, text: str) -> int | None:
    """Отправляет статус и возвращает message_id для удаления."""
    try:
        msg = await bot.send_message(chat_id, text)
        return msg.message_id
    except Exception:
        return None


async def delete_progress(chat_id: int, message_id: int | None):
    """Пытается удалить статусное сообщение."""
    if not message_id:
        return
    try:
        await bot.delete_message(chat_id=chat_id, message_id=message_id)
    except Exception:
        pass


def _as_url(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        if "url" in value and isinstance(value["url"], str):
            return value["url"]
        if "image_url" in value and isinstance(value["image_url"], dict):
            u = value["image_url"].get("url")
            if isinstance(u, str):
                return u
    return None


def extract_image_url(resp: dict) -> str | None:
    try:
        msg = resp["choices"][0]["message"]
        images = msg.get("images")
        if isinstance(images, list) and images:
            return _as_url(images[0])
    except Exception:
        pass

    try:
        msg = resp["choices"][0]["message"]
        content = msg.get("content")
        if isinstance(content, list):
            for part in content:
                if isinstance(part, dict):
                    u = _as_url(part.get("image_url")) or _as_url(part.get("url"))
                    if u:
                        return u
    except Exception:
        pass

    return None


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


def data_url_to_bytes(data_url: str) -> tuple[bytes, str]:
    header, b64 = data_url.split(",", 1)
    mime = header.split(";")[0].split(":")[1]
    return base64.b64decode(b64), mime


def guess_ext(mime: str) -> str:
    if mime == "image/png":
        return "png"
    if mime == "image/webp":
        return "webp"
    return "jpg"


async def fetch_image_bytes(url: str) -> tuple[bytes, str]:
    if url.startswith("data:"):
        return data_url_to_bytes(url)

    async with httpx.AsyncClient(timeout=120, verify=CORP_CERT_PATH) as c:
        r = await c.get(url)
        r.raise_for_status()
        mime = r.headers.get("content-type", "image/png").split(";")[0].strip()
        return r.content, mime


async def download_telegram_photo_as_data_url(message: types.Message) -> str:
    photo = message.photo[-1]
    f = await bot.get_file(photo.file_id)
    data = await bot.download_file(f.file_path)
    raw = data.read()
    b64 = base64.b64encode(raw).decode()
    return f"data:image/jpeg;base64,{b64}"


def howto_text() -> str:
    return (
        "**Как пользоваться?** ❓\n\n"
        "📝 **Текстовая модель**\n"
        "— отвечает как чат-бот, без картинок.\n"
        "Пример: _«Составь план тренировок на 3 дня»_.\n\n"
        "⚡ **Быстрая генерация**\n"
        "— быстро делает изображения, идеально для вариантов.\n"
        "Пример: _«Стикер-пёсик в стиле комикса, яркие цвета»_.\n\n"
        "💎 **Премиум генерация (качество)**\n"
        "— когда важны детали и “красота” картинки.\n"
        "Пример: _«Интерьер современной кухни, soft light, ultra detail»_.\n\n"
        "📸 **Редактирование фото**\n"
        "— пришли фото → затем напиши, что изменить.\n"
        "Пример: _«Сделай фон зимним, добавь мягкий свет, лицо не меняй»_.\n\n"
        "🔁 *Кнопка «Ещё вариант» повторит генерацию по последнему промпту.*"
    )

# =========================
# COMMANDS / REPLY MENU
# =========================
@dp.message(CommandStart())
async def start(message: types.Message):
    remember_user(message.chat.id)

    name = message.from_user.first_name or "друг"
    await message.answer(
        f"Привет, {name}! 👋\n"
        "Я закрепил кнопку «📋 Меню» рядом с полем ввода.",
        reply_markup=reply_menu()
    )
    await message.answer("📋 Меню", reply_markup=main_menu(message.from_user.id))


@dp.message(lambda m: (m.text or "").strip() == "📋 Меню")
async def menu_button(message: types.Message):
    remember_user(message.chat.id)
    await message.answer("📋 Меню", reply_markup=main_menu(message.from_user.id))


# =========================
# ADMIN: /broadcast
# =========================
@dp.message(lambda m: (m.text or "").startswith("/broadcast"))
async def broadcast_handler(message: types.Message):
    remember_user(message.chat.id)

    if message.from_user.id != ADMIN_ID:
        return

    text = (message.text or "").strip()
    parts = text.split(" ", 1)
    if len(parts) < 2 or not parts[1].strip():
        await message.answer(
            "**Рассылка (admin)**\n"
            "Использование:\n"
            "`/broadcast Текст сообщения`"
        )
        return

    payload = parts[1].strip()
    await message.answer(f"Начинаю рассылку… пользователей: `{len(users_db)}`")

    sent = 0
    failed = 0

    for chat_id in list(users_db):
        try:
            await bot.send_message(chat_id, payload)
            sent += 1
            await asyncio.sleep(0.05)  # антифлуд
        except Exception:
            failed += 1
            users_db.discard(chat_id)

    save_users(users_db)
    await message.answer(f"Готово ✅\nОтправлено: `{sent}`\nОшибок: `{failed}`")


# =========================
# CALLBACKS
# =========================
@dp.callback_query(lambda c: c.data == "back")
async def cb_back(cb: types.CallbackQuery):
    await cb.answer()
    await cb.message.edit_text("📋 Меню", reply_markup=main_menu(cb.from_user.id))


@dp.callback_query(lambda c: c.data == "choose_model")
async def cb_choose_model(cb: types.CallbackQuery):
    await cb.answer()
    await cb.message.edit_text("🤖 Выбери ИИ модель:", reply_markup=models_kb(cb.from_user.id))


@dp.callback_query(lambda c: c.data.startswith("set_model:"))
async def cb_set_model(cb: types.CallbackQuery):
    key = cb.data.split(":", 1)[1]
    await cb.answer()

    if key == TEXT_MODEL_KEY or key in IMG_MODELS:
        user_selected_model[cb.from_user.id] = key
        await cb.message.edit_text(
            f"Выбрано ✅\n{_current_model_title(cb.from_user.id)}",
            reply_markup=back_kb()
        )
    else:
        await cb.answer("Неизвестная модель", show_alert=True)


@dp.callback_query(lambda c: c.data == "howto")
async def cb_howto(cb: types.CallbackQuery):
    await cb.answer()
    await cb.message.edit_text(howto_text(), reply_markup=back_kb())


@dp.callback_query(lambda c: c.data == "regen:last")
async def cb_regen_last(cb: types.CallbackQuery):
    uid = cb.from_user.id
    chat_id = cb.message.chat.id
    await cb.answer()

    if uid in last_image:
        await bot.send_message(chat_id, "Для «Ещё вариант» сначала сгенерируй картинку по тексту 🙂")
        return

    prompt = last_gen_prompt.get(uid)
    model_key = last_gen_model_key.get(uid)

    if not prompt or not model_key or model_key not in IMG_MODELS:
        await bot.send_message(chat_id, "Пока нет последнего промпта для повтора. Сначала сгенерируй картинку 🙂")
        return

    progress_id = await send_progress(chat_id, "🔁 Принял! Делаю ещё вариант… Подожди немного 🙂")

    try:
        await bot.send_chat_action(chat_id, action="typing")

        model = IMG_MODELS[model_key]
        payload = {
            "model": model.model_id,
            "modalities": ["image"],
            "messages": [{"role": "user", "content": prompt}],
        }

        resp = await call_openrouter(payload)

        img_url = extract_image_url(resp)
        if not img_url:
            t = extract_text(resp) or "Модель не вернула изображение. Попробуй ещё раз."
            await bot.send_message(chat_id, f"😕 Не получилось получить изображение.\n\n{t}")
            return

        img_bytes, mime = await fetch_image_bytes(img_url)
        ext = guess_ext(mime)

        await bot.send_photo(
            chat_id,
            BufferedInputFile(img_bytes, f"result.{ext}"),
            caption="Готово ✅",
            reply_markup=another_variant_kb()
        )
    except Exception as e:
        logging.exception("Ошибка при regen")
        await bot.send_message(chat_id, f"😕 Ошибка при генерации: `{e}`")
    finally:
        await delete_progress(chat_id, progress_id)


# =========================
# PHOTO HANDLER (save for edit)
# =========================
@dp.message(lambda m: bool(m.photo))
async def photo_handler(message: types.Message):
    remember_user(message.chat.id)

    uid = message.from_user.id
    ok, reason = can_user_send(uid)
    if not ok:
        await message.answer(reason)
        return

    last_image[uid] = await download_telegram_photo_as_data_url(message)
    await message.answer("Фото получил ✅ Теперь напиши, что изменить.")


# =========================
# TEXT HANDLER
# =========================
@dp.message()
async def text_handler(message: types.Message):
    remember_user(message.chat.id)

    uid = message.from_user.id
    chat_id = message.chat.id
    text = (message.text or "").strip()

    if not text:
        await message.answer("Я понимаю только текст и фото 😊")
        return

    ok, reason = can_user_send(uid)
    if not ok:
        await message.answer(reason)
        return

    selected = user_selected_model[uid]

    # --- TEXT MODE ---
    if selected == TEXT_MODEL_KEY:
        await bot.send_chat_action(chat_id, action="typing")
        try:
            payload = {
                "model": TEXT_MODEL.model_id,
                "messages": [{"role": "user", "content": text}],
                "temperature": 0.7,
                "max_tokens": 450,
            }
            resp = await call_openrouter(payload)
            answer = extract_text(resp) or "…"
            await message.answer(answer)
        except Exception as e:
            logging.exception("Ошибка текста")
            await message.answer(f"😕 Не получилось получить ответ.\n`{e}`")
        return

    # --- IMAGE MODE ---
    is_edit = uid in last_image

    if is_edit:
        progress_id = await send_progress(chat_id, "🛠 Принял! Редактирую изображение… Подожди немного 🙂")
    else:
        progress_id = await send_progress(chat_id, "🎨 Принял! Генерирую изображение… Подожди немного 🙂")

    try:
        await bot.send_chat_action(chat_id, action="typing")

        # Редактирование фото — через скрытую модель
        if is_edit:
            payload = {
                "model": EDIT_MODEL_ID,
                "modalities": ["image"],
                "messages": [{
                    "role": "user",
                    "content": [
                        {"type": "text", "text": text},
                        {"type": "image_url", "image_url": {"url": last_image[uid]}},
                    ],
                }],
            }
        else:
            model = IMG_MODELS[selected]
            payload = {
                "model": model.model_id,
                "modalities": ["image"],
                "messages": [{"role": "user", "content": text}],
            }

            # сохраняем для кнопки "Ещё вариант"
            last_gen_prompt[uid] = text
            last_gen_model_key[uid] = selected

        resp = await call_openrouter(payload)

        img_url = extract_image_url(resp)
        if not img_url:
            t = extract_text(resp) or "Модель не вернула изображение. Попробуй другой промпт или другую модель."
            await message.answer(f"😕 Не получилось получить изображение.\n\n{t}")
            return

        img_bytes, mime = await fetch_image_bytes(img_url)
        ext = guess_ext(mime)

        kb = another_variant_kb() if not is_edit else None

        await bot.send_photo(
            chat_id,
            BufferedInputFile(img_bytes, f"result.{ext}"),
            caption="Готово ✅",
            reply_markup=kb
        )

        # сбрасываем фото после успешного редактирования
        if is_edit:
            last_image.pop(uid, None)

    except Exception as e:
        logging.exception("Ошибка изображения")
        await message.answer(f"😕 Ошибка при обработке изображения.\n`{e}`")
    finally:
        await delete_progress(chat_id, progress_id)


# =========================
# RUN
# =========================
async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
