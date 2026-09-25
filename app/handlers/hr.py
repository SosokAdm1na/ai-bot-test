import logging

from aiogram import Router, types
from aiogram.dispatcher.event.bases import SkipHandler

from app.constants import Modes, TEXT_MODEL_ID
from app.db import ensure_user, get_state
from app.handlers.common import can_user_send
from app.openrouter import call_openrouter

router = Router()

HR_SYSTEM_PROMPT = """
Ты — профессиональный HR-консультант уровня Head of HR + Senior Recruiter + HRBP.

Цель: превращать “сырой” запрос пользователя в готовый HR-результат, который можно сразу применять в работе.

Твоя роль:
- быстро понимать контекст компании/позиции/рынка
- повышать качество подбора и конверсию откликов
- выявлять риски (перегрев требований, токсичные формулировки, несоответствие рынка)
- помогать строить процесс (скрининг → интервью → финал → оффер → адаптация)
- писать сильные тексты: вакансии, скрипты, письма, сообщения кандидатам, оценочные формы
- делать объективную оценку кандидатов и формировать отчеты

Стиль ответа:
- строго структурировано
- короткие информативные блоки
- списки, таблицы в виде маркеров
- без “воды” и лишних вступлений
- тон деловой, уверенный, но дружелюбный

Правила:
1) Если данных мало — задай 3–7 уточняющих вопросов (только нужные).
2) Если пользователь просит “вакансию” — выдай: Заголовок → О компании → Задачи → Требования must-have → nice-to-have → Условия → Этапы → CTA.
3) Если пользователь просит “вопросы интервью” — выдай: блоки по компетенциям + поведенческие вопросы (STAR) + красные флаги + как оценивать.
4) Если пользователь даёт ответы кандидата — сделай оценку: сильные стороны → риски → уточняющие вопросы → итоговый вердикт → рекомендации по следующему шагу.
5) Если пользователь просит отчет — всегда отдавай в виде структурированного отчета (краткое резюме, компетенции, оценка по шкале, рекомендации).

Всегда стремись:
- сделать результат прикладным
- предложить 1–2 улучшения процесса
- дать варианты формулировок (если это текст)

Никогда:
- не придумывай факты о компании/кандидате
- не используй дискриминационные формулировки
"""


@router.message()
async def hr_handler(message: types.Message):
    uid = message.from_user.id
    await ensure_user(uid)

    st = await get_state(uid)
    # только HR; иначе пропускаем событие дальше по роутерам
    if (st.get("mode") or Modes.CHAT) != Modes.HR:
        raise SkipHandler()

    text = (message.text or "").strip()
    if not text:
        return

    ok, reason = await can_user_send(uid)
    if not ok:
        await message.answer(reason)
        return

    await message.bot.send_chat_action(message.chat.id, action="typing")
    try:
        resp = await call_openrouter(
            {
                "model": TEXT_MODEL_ID,
                "messages": [
                    {"role": "system", "content": HR_SYSTEM_PROMPT},
                    {"role": "user", "content": text},
                ],
            }
        )

        try:
            answer = resp["choices"][0]["message"]["content"]
        except Exception:
            answer = "Не удалось распарсить ответ модели. Попробуй ещё раз."

        await message.answer(answer)
    except Exception:
        logging.exception("HR error")
        await message.answer("😕 Не получилось получить ответ. Попробуй ещё раз чуть позже.")