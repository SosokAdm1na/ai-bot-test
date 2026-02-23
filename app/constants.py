from enum import StrEnum


class Modes(StrEnum):
    CHAT = "chat"
    IMAGE = "image"
    HR = "hr"


# -------- МОДЕЛИ --------
# OpenRouter model id: openai/gpt-5.2
TEXT_MODEL_ID = "openai/gpt-5.2"
IMG_FAST_MODEL_ID = "google/gemini-2.5-flash-image"


# -------- ЛИМИТЫ --------
DAILY_TEXT_LIMIT = 50
DAILY_IMAGE_LIMIT = 3
DAILY_HR_LIMIT = 20