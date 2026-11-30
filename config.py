"""إعدادات البوت.

كل القيم الحساسة (التوكن، آيدي الأدمن) بتتقرأ من متغيرات البيئة
أو من ملف .env محلي. مفيش أي سر مكتوب جوه الكود.
"""
from __future__ import annotations

import os
from pathlib import Path

try:  # python-dotenv اختياري: لو مش متسطب، متغيرات البيئة العادية شغالة
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover
    pass


def _get_int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _get_ids(name: str) -> list[int]:
    raw = os.getenv(name, "")
    ids: list[int] = []
    for part in raw.replace(";", ",").replace(" ", ",").split(","):
        part = part.strip()
        if part.lstrip("-").isdigit():
            ids.append(int(part))
    return ids


def _get_costs(name: str, default: dict[str, int]) -> dict[str, int]:
    """يقرأ أسعار الجودات من نص زي 720=3,480=1."""
    raw = os.getenv(name, "").strip()
    costs = dict(default)
    if not raw:
        return costs
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        key, _, value = part.replace(":", "=").partition("=")
        key = key.strip().lower()
        try:
            costs[key] = int(value.strip())
        except ValueError:
            continue
    return costs


# --- إعدادات أساسية ---
BOT_TOKEN: str = os.getenv("BOT_TOKEN", "").strip()
ADMIN_IDS: list[int] = _get_ids("ADMIN_IDS")

# --- نظام النقاط ---
REFERRAL_POINTS: int = _get_int("REFERRAL_POINTS", 10)  # نقاط لكل دعوة ناجحة
DEFAULT_QUALITY_COST: int = _get_int("DEFAULT_QUALITY_COST", 1)  # تكلفة أي جودة مش مذكورة

# أسعار الجودات بالنقاط. الرديء مجاني، الأعلى بيتكلف.
# الصيغة: "best=5,1080=5,720=3,480=1,360=0,audio=0"
DEFAULT_QUALITY_COSTS: dict[str, int] = {
    "best": 5,
    "1080": 5,
    "720": 3,
    "480": 1,
    "360": 0,
    "240": 0,
    "144": 0,
    "audio": 0,
}
QUALITY_COSTS: dict[str, int] = _get_costs("QUALITY_COSTS", DEFAULT_QUALITY_COSTS)
QUALITY_COSTS.setdefault("default", DEFAULT_QUALITY_COST)

# --- التحميل ---
MAX_UPLOAD_MB: int = _get_int("MAX_UPLOAD_MB", 50)        # حد تيليجرام للبوتات العادية
COOLDOWN_SECONDS: int = _get_int("COOLDOWN_SECONDS", 10)  # أقل وقت بين تحميلين لنفس المستخدم
PENDING_TTL_SECONDS: int = _get_int("PENDING_TTL_SECONDS", 600)  # صلاحية اختيار الجودة
YTDLP_COOKIES_FILE: str = os.getenv("YTDLP_COOKIES_FILE", "").strip()
YTDLP_PROXY: str = os.getenv("YTDLP_PROXY", "").strip()

# --- التخزين والسجلات ---
DB_PATH: str = os.getenv("DB_PATH", "data/bot.db").strip() or "data/bot.db"
LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO").upper()

MAX_UPLOAD_BYTES: int = MAX_UPLOAD_MB * 1024 * 1024


def cookies_file() -> Path | None:
    """مسار ملف الكوكيز لو موجود فعلًا."""
    if not YTDLP_COOKIES_FILE:
        return None
    path = Path(YTDLP_COOKIES_FILE)
    return path if path.is_file() else None


def is_admin(user_id: int | None) -> bool:
    return bool(user_id) and int(user_id) in ADMIN_IDS
