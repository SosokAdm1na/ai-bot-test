import os
import logging
import httpx
from app.config import cfg

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

_client: httpx.AsyncClient | None = None


def _resolve_verify() -> bool | str:
    """
    Возвращает параметр verify для httpx:
    - True -> стандартная валидация SSL (через системные CA)
    - str  -> путь до кастомного CA-bundle/сертификата
    """
    if not cfg.CORP_CERT_PATH:
        return True

    path = cfg.CORP_CERT_PATH.strip()
    if not path:
        return True

    # Нормализуем слэши и переменные окружения
    path = os.path.expandvars(path)
    path = os.path.normpath(path)

    if not os.path.exists(path):
        logging.warning("CORP_CERT_PATH указан, но файл не найден: %s. Использую verify=True", path)
        return True

    return path


async def openrouter_init() -> None:
    global _client

    verify = _resolve_verify()

    limits = httpx.Limits(
        max_connections=20,
        max_keepalive_connections=10,
        keepalive_expiry=30,
    )

    _client = httpx.AsyncClient(timeout=120, verify=verify, limits=limits)


async def openrouter_close() -> None:
    global _client
    if _client:
        await _client.aclose()
        _client = None


def client() -> httpx.AsyncClient:
    if _client is None:
        raise RuntimeError("OpenRouter client not initialized")
    return _client


async def call_openrouter(payload: dict) -> dict:
    headers = {
        "Authorization": f"Bearer {cfg.OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": "http://localhost",
        "X-Title": "brushtorr-gpt-bot",
    }
    r = await client().post(OPENROUTER_URL, headers=headers, json=payload)
    if r.status_code != 200:
        raise RuntimeError(r.text)
    return r.json()