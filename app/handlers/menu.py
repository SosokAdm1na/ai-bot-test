import asyncio
from aiogram import Router, types

from app.config import cfg
from app.constants import Modes, TEXT_MODEL_ID, IMG_FAST_MODEL_ID
from app.db import ensure_user, set_mode, get_state
from app.keyboards import main_menu_kb, back_to_menu_kb, order_kb
from app.services.cleanup import upsert_panel

router = Router()


def _model_for_mode(mode: str | None) -> str:
    if mode == Modes.IMAGE:
        return IMG_FAST_MODEL_ID
    if mode in (Modes.CHAT, Modes.HR):
        return TEXT_MODEL_ID
    return ""


def footer(mode: str | None) -> str:
    m = _model_for_mode(mode)
    if not m:
        return ""
    return f"\n\n━━━━━━━━━━━━━━━━━━\nModel • {m}"


HOWTO_TEXT = (
    "❓ Как пользоваться ботом\n\n"
    "Выбери нужный режим в меню и следуй подсказкам на экране.\n\n"
    "🚀 Доступные режимы\n\n"
    "📝 Работа с текстом\n"
    "Помогает с любыми текстовыми задачами:\n"
    "— ответы на вопросы\n"
    "— посты и статьи\n"
    "— письма и объявления\n"
    "— идеи и структуры\n"
    "— объяснение сложных тем\n\n"
    "Просто напиши, что нужно сделать.\n\n"
    "🖼 Генерация изображений\n"
    "Опиши сцену, стиль или идею —\n"
    "бот создаст изображение по твоему запросу.\n"
    "Чем подробнее описание, тем точнее результат.\n\n"
    "🧑‍💼 HR-ассистент\n"
    "Инструменты для подбора персонала:\n"
    "— составление вакансий\n"
    "— вопросы для интервью\n"
    "— оценка кандидатов\n"
    "— подготовка отчётов\n\n"
    "Просто выбери режим и начни работу."
)


@router.callback_query(lambda c: c.data == "menu:root")
async def root(cb: types.CallbackQuery):
    await cb.answer()
    uid = cb.from_user.id
    await ensure_user(uid)

    is_admin = uid in cfg.ADMIN_IDS
    st = await get_state(uid)
    mode = st.get("mode")

    await upsert_panel(
        bot=cb.message.bot,
        chat_id=cb.message.chat.id,
        user_id=uid,
        text=(
            "━━━━━━━━━━━━━━━━━━\n"
            "⚙ Выбирай режим и следуй инструкции\n"
            "━━━━━━━━━━━━━━━━━━"
        ) + footer(mode),
        reply_markup=main_menu_kb(mode, is_admin),
    )


@router.callback_query(lambda c: c.data.startswith("menu:"))
async def select_mode(cb: types.CallbackQuery):
    await cb.answer()
    uid = cb.from_user.id
    await ensure_user(uid)

    action = cb.data.split(":")[1]
    is_admin = uid in cfg.ADMIN_IDS

    if action in (Modes.CHAT, Modes.IMAGE, Modes.HR):
        await cb.message.bot.send_chat_action(cb.message.chat.id, "typing")
        await asyncio.sleep(0.4)

        await set_mode(uid, action)

        if action == Modes.CHAT:
            info = (
                "━━━━━━━━━━━━━━━━━━\n"
                "📝 Текстовая модель\n"
                "━━━━━━━━━━━━━━━━━━\n\n"
                "Напиши сообщение — я помогу с любой текстовой задачей."
            )
        elif action == Modes.IMAGE:
            info = (
                "━━━━━━━━━━━━━━━━━━\n"
                "🖼 Генерация изображений\n"
                "━━━━━━━━━━━━━━━━━━\n\n"
                "Отправь описание — создам изображение."
            )
        else:
            info = (
                "━━━━━━━━━━━━━━━━━━\n"
                "🧑‍💼 HR-ассистент\n"
                "━━━━━━━━━━━━━━━━━━\n\n"
                "Опиши HR-задачу — подготовлю структуру и материалы."
            )

        # первый апдейт без галочки
        await upsert_panel(
            bot=cb.message.bot,
            chat_id=cb.message.chat.id,
            user_id=uid,
            text=info,
            reply_markup=main_menu_kb(None, is_admin),
        )

        await asyncio.sleep(0.15)

        # второй апдейт с галочкой + модель
        await upsert_panel(
            bot=cb.message.bot,
            chat_id=cb.message.chat.id,
            user_id=uid,
            text=info + footer(action),
            reply_markup=main_menu_kb(action, is_admin),
        )
        return

    if action == "order":
        ORDER_POST = (
            "━━━━━━━━━━━━━━━━━━\n"
            "🤖 Telegram-боты и AI-автоматизация\n"
            "━━━━━━━━━━━━━━━━━━\n\n"
            "Создаю цифровые решения, которые продают, автоматизируют процессы и снижают нагрузку на команду.\n\n"
            "• Магазины и каталоги\n"
            "• Системы заказов и оплаты\n"
            "• Умные рассылки\n"
            "• Админ-панель управления\n"
            "• Интеграции и автоматизация\n"
            "• AI-ассистенты для обработки клиентов\n\n"
            "Внедряю искусственный интеллект в бизнес-процессы так, чтобы он работал на прибыль, а не «для галочки».\n\n"
            "Если вам нужен такой же бот — или решение под ваши задачи — напишите напрямую 👇"
        )

        await upsert_panel(
            bot=cb.message.bot,
            chat_id=cb.message.chat.id,
            user_id=uid,
            text=ORDER_POST,  # без footer
            reply_markup=order_kb(),
        )
        return

    if action == "howto":
        await upsert_panel(
            bot=cb.message.bot,
            chat_id=cb.message.chat.id,
            user_id=uid,
            text=HOWTO_TEXT,
            reply_markup=back_to_menu_kb(),
        )