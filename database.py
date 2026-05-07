import sqlite3
import json
from datetime import datetime

DB_PATH = "sgnl.db"


def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS signals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            asset TEXT NOT NULL,
            asset_type TEXT NOT NULL,
            signal TEXT NOT NULL,
            confidence REAL NOT NULL,
            price REAL NOT NULL,
            indicators TEXT NOT NULL,
            created_at TEXT NOT NULL,
            price_24h REAL,
            price_7d REAL,
            price_30d REAL,
            correct_24h INTEGER,
            correct_7d INTEGER,
            correct_30d INTEGER
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
    """)
    defaults = {
        "strategy": "balanced",
        "budget": "100",
        "telegram_token": "",
        "telegram_chat_id": "",
        "notify_buy": "true",
        "notify_sell": "true",
        "notify_watch": "false",
        "notify_crash": "true",
        "notify_golden_cross": "true",
        "notify_resistance": "true",
    }
    for key, value in defaults.items():
        c.execute(
            "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (key, value)
        )
    conn.commit()
    conn.close()


def get_settings():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT key, value FROM settings")
    settings = dict(c.fetchall())
    conn.close()
    return settings


def update_setting(key, value):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute(
        "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, str(value))
    )
    conn.commit()
    conn.close()


def save_signal(asset, asset_type, signal, confidence, price, indicators):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute(
        """
        INSERT INTO signals (asset, asset_type, signal, confidence, price, indicators, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """,
        (
            asset,
            asset_type,
            signal,
            confidence,
            price,
            json.dumps(indicators),
            datetime.utcnow().isoformat(),
        ),
    )
    conn.commit()
    conn.close()


def get_recent_signals(limit=50):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute(
        """
        SELECT id, asset, asset_type, signal, confidence, price, indicators, created_at,
               correct_24h, correct_7d, correct_30d
        FROM signals ORDER BY created_at DESC LIMIT ?
    """,
        (limit,),
    )
    rows = c.fetchall()
    conn.close()
    return [
        {
            "id": r[0],
            "asset": r[1],
            "asset_type": r[2],
            "signal": r[3],
            "confidence": r[4],
            "price": r[5],
            "indicators": json.loads(r[6]),
            "created_at": r[7],
            "correct_24h": r[8],
            "correct_7d": r[9],
            "correct_30d": r[10],
        }
        for r in rows
    ]


def get_unresolved_signals():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute(
        """
        SELECT id, asset, signal, price, created_at,
               correct_24h, correct_7d, correct_30d
        FROM signals
        WHERE correct_24h IS NULL OR correct_7d IS NULL OR correct_30d IS NULL
    """
    )
    rows = c.fetchall()
    conn.close()
    return [
        {
            "id": r[0],
            "asset": r[1],
            "signal": r[2],
            "price": r[3],
            "created_at": r[4],
            "correct_24h": r[5],
            "correct_7d": r[6],
            "correct_30d": r[7],
        }
        for r in rows
    ]


def update_signal_resolution(signal_id, field, current_price, original_price, direction):
    correct = None
    if direction == "BUY":
        correct = 1 if current_price > original_price else 0
    elif direction == "SELL":
        correct = 1 if current_price < original_price else 0

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute(
        f"UPDATE signals SET price_{field} = ?, correct_{field} = ? WHERE id = ?",
        (current_price, correct, signal_id),
    )
    conn.commit()
    conn.close()


def get_performance():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute(
        "SELECT signal, correct_24h, correct_7d, correct_30d FROM signals"
    )
    rows = c.fetchall()
    conn.close()

    total = len(rows)
    resolved_24h = [r for r in rows if r[1] is not None]
    resolved_7d = [r for r in rows if r[2] is not None]
    resolved_30d = [r for r in rows if r[3] is not None]

    def accuracy(resolved, idx):
        if not resolved:
            return None
        return round(sum(1 for r in resolved if r[idx] == 1) / len(resolved) * 100, 1)

    return {
        "total_signals": total,
        "accuracy_24h": accuracy(resolved_24h, 1),
        "accuracy_7d": accuracy(resolved_7d, 2),
        "accuracy_30d": accuracy(resolved_30d, 3),
        "resolved_24h": len(resolved_24h),
        "resolved_7d": len(resolved_7d),
        "resolved_30d": len(resolved_30d),
    }
