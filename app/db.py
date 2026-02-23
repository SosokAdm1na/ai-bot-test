import aiosqlite

_db: aiosqlite.Connection | None = None


async def db_init(path: str) -> None:
    """
    Инициализация единого подключения (быстрее, чем открывать connect на каждый запрос).
    """
    global _db
    _db = await aiosqlite.connect(path)
    _db.row_factory = aiosqlite.Row

    await _db.executescript(
        """
        PRAGMA journal_mode=WAL;

        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS user_state (
            user_id INTEGER PRIMARY KEY,

            mode TEXT NOT NULL DEFAULT 'chat',

            panel_message_id INTEGER,

            -- суточные лимиты по режимам
            daily_key TEXT,
            daily_text_count INTEGER DEFAULT 0,
            daily_image_count INTEGER DEFAULT 0,
            daily_hr_count INTEGER DEFAULT 0,

            -- антиспам/скорость
            last_ts REAL,
            burst_json TEXT,

            -- для картинки/контекста (если нужно)
            last_prompt TEXT,
            last_image_data_url TEXT,

            -- broadcast (админ)
            pending_broadcast_text TEXT,
            awaiting_broadcast INTEGER DEFAULT 0
        );
        """
    )
    await _db.commit()

    # миграции для старых БД (добавляем недостающие колонки)
    await _ensure_columns(
        "user_state",
        {
            "panel_message_id": "INTEGER",
            "daily_key": "TEXT",
            "daily_text_count": "INTEGER DEFAULT 0",
            "daily_image_count": "INTEGER DEFAULT 0",
            "daily_hr_count": "INTEGER DEFAULT 0",
            "last_ts": "REAL",
            "burst_json": "TEXT",
            "last_prompt": "TEXT",
            "last_image_data_url": "TEXT",
            "pending_broadcast_text": "TEXT",
            "awaiting_broadcast": "INTEGER DEFAULT 0",
        },
    )
    await _db.commit()


async def _ensure_columns(table: str, cols: dict[str, str]) -> None:
    c = db()
    cur = await c.execute(f"PRAGMA table_info({table})")
    rows = await cur.fetchall()
    existing = {r["name"] for r in rows}

    for col, ddl in cols.items():
        if col not in existing:
            await c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")


def db() -> aiosqlite.Connection:
    if _db is None:
        raise RuntimeError("DB not initialized")
    return _db


async def ensure_user(user_id: int) -> None:
    c = db()
    await c.execute("INSERT OR IGNORE INTO users(user_id) VALUES(?)", (user_id,))
    await c.execute("INSERT OR IGNORE INTO user_state(user_id) VALUES(?)", (user_id,))
    await c.commit()


async def get_state(user_id: int) -> dict:
    c = db()
    cur = await c.execute("SELECT * FROM user_state WHERE user_id=?", (user_id,))
    row = await cur.fetchone()
    return dict(row) if row else {}


async def set_mode(user_id: int, mode: str) -> None:
    c = db()
    await c.execute("UPDATE user_state SET mode=? WHERE user_id=?", (mode, user_id))
    await c.commit()


async def set_panel_message_id(user_id: int, mid: int | None) -> None:
    c = db()
    await c.execute("UPDATE user_state SET panel_message_id=? WHERE user_id=?", (mid, user_id))
    await c.commit()


async def set_last_prompt(user_id: int, prompt: str | None) -> None:
    c = db()
    await c.execute("UPDATE user_state SET last_prompt=? WHERE user_id=?", (prompt, user_id))
    await c.commit()


async def set_last_image_data_url(user_id: int, data_url: str | None) -> None:
    c = db()
    await c.execute("UPDATE user_state SET last_image_data_url=? WHERE user_id=?", (data_url, user_id))
    await c.commit()


async def set_daily_counters(
    user_id: int,
    daily_key: str,
    text_count: int,
    image_count: int,
    hr_count: int,
) -> None:
    c = db()
    await c.execute(
        """
        UPDATE user_state
        SET daily_key=?, daily_text_count=?, daily_image_count=?, daily_hr_count=?
        WHERE user_id=?
        """,
        (daily_key, text_count, image_count, hr_count, user_id),
    )
    await c.commit()


async def set_antispam_blob(
    user_id: int,
    last_ts: float | None,
    burst_json: str,
) -> None:
    c = db()
    await c.execute(
        "UPDATE user_state SET last_ts=?, burst_json=? WHERE user_id=?",
        (last_ts, burst_json, user_id),
    )
    await c.commit()


async def set_broadcast_state(user_id: int, awaiting: int, pending_text: str | None) -> None:
    c = db()
    await c.execute(
        "UPDATE user_state SET awaiting_broadcast=?, pending_broadcast_text=? WHERE user_id=?",
        (awaiting, pending_text, user_id),
    )
    await c.commit()


async def get_user_ids() -> list[int]:
    c = db()
    cur = await c.execute("SELECT user_id FROM users")
    rows = await cur.fetchall()
    return [int(r["user_id"]) for r in rows]


async def get_stats(today_key: str) -> dict:
    c = db()

    cur = await c.execute("SELECT COUNT(*) AS n FROM users")
    total = int((await cur.fetchone())["n"])

    cur = await c.execute(
        """
        SELECT COUNT(*) AS n
        FROM user_state
        WHERE daily_key=? AND (daily_text_count + daily_image_count + daily_hr_count) > 0
        """,
        (today_key,),
    )
    active_today = int((await cur.fetchone())["n"])

    return {"total_users": total, "active_today": active_today}