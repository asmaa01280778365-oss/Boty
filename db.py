"""طبقة قاعدة البيانات (SQLite) - مستخدمين، نقاط، دعوات، تحميلات."""
from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id     INTEGER PRIMARY KEY,
    username    TEXT,
    first_name  TEXT,
    invited_by  INTEGER,
    points      INTEGER NOT NULL DEFAULT 0,
    is_banned   INTEGER NOT NULL DEFAULT 0,
    is_blocked  INTEGER NOT NULL DEFAULT 0,
    downloads   INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL,
    last_seen   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS invites (
    invitee_id  INTEGER PRIMARY KEY,
    inviter_id  INTEGER NOT NULL,
    points      INTEGER NOT NULL,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_invites_inviter ON invites(inviter_id);

CREATE TABLE IF NOT EXISTS downloads (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    url         TEXT,
    platform    TEXT,
    quality     TEXT,
    cost        INTEGER NOT NULL DEFAULT 0,
    status      TEXT NOT NULL,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_downloads_user ON downloads(user_id);

CREATE TABLE IF NOT EXISTS points_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    amount      INTEGER NOT NULL,
    reason      TEXT,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_points_log_user ON points_log(user_id);

CREATE TABLE IF NOT EXISTS settings (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL
);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def today_key() -> str:
    return datetime.now(timezone.utc).date().isoformat()


class Database:
    """اتصال واحد بـ SQLite مع قفل، مناسب لبوت تيليجرام واحد."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False, timeout=30)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ---------- مستخدمين ----------

    def ensure_user(
        self,
        user_id: int,
        username: Optional[str] = None,
        first_name: Optional[str] = None,
    ) -> bool:
        """يسجل المستخدم لو جديد. بيرجع True لو المستخدم جديد."""
        now = now_iso()
        with self._lock:
            row = self._conn.execute(
                "SELECT user_id FROM users WHERE user_id = ?", (user_id,)
            ).fetchone()
            if row:
                self._conn.execute(
                    "UPDATE users SET username = COALESCE(?, username), "
                    "first_name = COALESCE(?, first_name), last_seen = ? WHERE user_id = ?",
                    (username, first_name, now, user_id),
                )
                self._conn.commit()
                return False
            self._conn.execute(
                "INSERT INTO users (user_id, username, first_name, points, created_at, last_seen) "
                "VALUES (?, ?, ?, 0, ?, ?)",
                (user_id, username, first_name, now, now),
            )
            self._conn.commit()
            return True

    def get_user(self, user_id: int) -> Optional[Dict[str, Any]]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM users WHERE user_id = ?", (user_id,)
            ).fetchone()
        return dict(row) if row else None

    def set_invited_by(self, user_id: int, inviter_id: int) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE users SET invited_by = ? WHERE user_id = ?", (inviter_id, user_id)
            )
            self._conn.commit()

    def is_banned(self, user_id: int) -> bool:
        user = self.get_user(user_id)
        return bool(user and user["is_banned"])

    def set_banned(self, user_id: int, banned: bool) -> None:
        self.ensure_user(user_id)
        with self._lock:
            self._conn.execute(
                "UPDATE users SET is_banned = ? WHERE user_id = ?", (1 if banned else 0, user_id)
            )
            self._conn.commit()

    def mark_blocked(self, user_id: int, blocked: bool = True) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE users SET is_blocked = ? WHERE user_id = ?", (1 if blocked else 0, user_id)
            )
            self._conn.commit()

    def list_user_ids(self, include_banned: bool = False) -> List[int]:
        sql = "SELECT user_id FROM users"
        if not include_banned:
            sql += " WHERE is_banned = 0"
        with self._lock:
            rows = self._conn.execute(sql + " ORDER BY user_id").fetchall()
        return [int(r["user_id"]) for r in rows]

    def count_users(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()
        return int(row["c"])

    # ---------- نقاط ----------

    def add_points(self, user_id: int, amount: int, reason: str = "adjust") -> int:
        """يضيف (أو يخصم لو الرقم سالب) نقاط ويسجل العملية. الرصيد مبيبقاش أقل من صفر."""
        now = now_iso()
        with self._lock:
            self._conn.execute(
                "INSERT OR IGNORE INTO users (user_id, points, created_at, last_seen) VALUES (?, 0, ?, ?)",
                (user_id, now, now),
            )
            self._conn.execute(
                "UPDATE users SET points = MAX(0, points + ?) WHERE user_id = ?", (amount, user_id)
            )
            self._conn.execute(
                "INSERT INTO points_log (user_id, amount, reason, created_at) VALUES (?, ?, ?, ?)",
                (user_id, amount, reason, now),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT points FROM users WHERE user_id = ?", (user_id,)
            ).fetchone()
        return int(row["points"])

    def points_history(self, user_id: int, limit: int = 10) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT amount, reason, created_at FROM points_log "
                "WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                (user_id, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def top_users(self, limit: int = 10) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT user_id, first_name, username, points FROM users "
                "WHERE is_banned = 0 ORDER BY points DESC, user_id ASC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    # ---------- دعوات ----------

    def record_invite(self, invitee_id: int, inviter_id: int, points: int) -> bool:
        """بيسجل دعوة ناجحة مرة واحدة لكل شخص. بيرجع True لو اتحسبت."""
        now = now_iso()
        with self._lock:
            try:
                self._conn.execute(
                    "INSERT INTO invites (invitee_id, inviter_id, points, created_at) VALUES (?, ?, ?, ?)",
                    (invitee_id, inviter_id, points, now),
                )
            except sqlite3.IntegrityError:
                return False
            self._conn.execute(
                "UPDATE users SET points = points + ? WHERE user_id = ?", (points, inviter_id)
            )
            self._conn.execute(
                "INSERT INTO points_log (user_id, amount, reason, created_at) VALUES (?, ?, ?, ?)",
                (inviter_id, points, f"invite:{invitee_id}", now),
            )
            self._conn.commit()
        return True

    def count_invites(self, inviter_id: int) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS c FROM invites WHERE inviter_id = ?", (inviter_id,)
            ).fetchone()
        return int(row["c"])

    def count_all_invites(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) AS c FROM invites").fetchone()
        return int(row["c"])

    # ---------- تحميلات ----------

    def increment_downloads(self, user_id: int) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE users SET downloads = downloads + 1 WHERE user_id = ?", (user_id,)
            )
            self._conn.commit()

    def log_download(
        self,
        user_id: int,
        url: str,
        platform: str,
        quality: str,
        cost: int,
        status: str,
    ) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO downloads (user_id, url, platform, quality, cost, status, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (user_id, url[:500], platform[:50], quality[:50], cost, status, now_iso()),
            )
            self._conn.commit()

    def downloads_today(self) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS c FROM downloads WHERE status = 'ok' AND created_at >= ?",
                (today_key(),),
            ).fetchone()
        return int(row["c"])

    def total_downloads(self) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS c FROM downloads WHERE status = 'ok'"
            ).fetchone()
        return int(row["c"])

    # ---------- إعدادات ----------

    def get_setting(self, key: str, default: Optional[str] = None) -> Optional[str]:
        with self._lock:
            row = self._conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, str(value)),
            )
            self._conn.commit()

    # ---------- إحصاءات ----------

    def stats(self) -> Dict[str, int]:
        with self._lock:
            users = self._conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
            banned = self._conn.execute(
                "SELECT COUNT(*) AS c FROM users WHERE is_banned = 1"
            ).fetchone()["c"]
            points = self._conn.execute(
                "SELECT COALESCE(SUM(points), 0) AS s FROM users"
            ).fetchone()["s"]
            invites = self._conn.execute("SELECT COUNT(*) AS c FROM invites").fetchone()["c"]
        return {
            "users": int(users),
            "banned": int(banned),
            "points_held": int(points),
            "invites": int(invites),
            "downloads_total": self.total_downloads(),
            "downloads_today": self.downloads_today(),
        }
