import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Config:
    TELEGRAM_BOT_TOKEN: str
    OPENROUTER_API_KEY: str
    ADMIN_IDS: set[int]
    DB_PATH: str
    CORP_CERT_PATH: str | None


def _must(name: str) -> str:
    v = os.getenv(name, "").strip()
    if not v:
        raise RuntimeError(f"Нет {name} в .env")
    return v


def _parse_admins() -> set[int]:
    admins: set[int] = set()

    raw_list = os.getenv("ADMIN_IDS", "").strip()
    if raw_list:
        for part in raw_list.split(","):
            part = part.strip()
            if part.isdigit():
                admins.add(int(part))

    raw_single = os.getenv("ADMIN_ID", "").strip()
    if raw_single.isdigit():
        admins.add(int(raw_single))

    return admins


cfg = Config(
    TELEGRAM_BOT_TOKEN=_must("TELEGRAM_BOT_TOKEN"),
    OPENROUTER_API_KEY=_must("OPENROUTER_API_KEY"),
    ADMIN_IDS=_parse_admins(),
    DB_PATH=os.getenv("DB_PATH", "db.sqlite3"),
    CORP_CERT_PATH=os.getenv("CORP_CERT_PATH", "").strip() or None,
)