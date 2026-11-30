"""أدوات مساعدة صغيرة (بدون أي اعتماديات خارجية)."""
from __future__ import annotations

import re
from typing import Optional

URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
_TRAILING = ".,،;:!?)]}>»\"'"


def find_url(text: Optional[str]) -> Optional[str]:
    """أول لينك في النص، من غير علامات ترقيم زايدة في الآخر."""
    if not text:
        return None
    match = URL_RE.search(text)
    if not match:
        return None
    url = match.group(0).rstrip(_TRAILING)
    return url or None


def human_size(num: Optional[float]) -> str:
    """تحويل البايت لنص مقروء بالعربي."""
    if not num or num <= 0:
        return "؟"
    size = float(num)
    units = ["بايت", "كيلو", "ميجا", "جيجا"]
    for unit in units:
        if size < 1024 or unit == units[-1]:
            if unit == "بايت":
                return f"{int(size)} بايت"
            return f"{size:.0f} {unit}" if size >= 10 else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} جيجا"


def format_duration(seconds: Optional[float]) -> str:
    """تحويل الثواني لصيغة m:ss أو h:mm:ss."""
    if not seconds:
        return "؟"
    total = int(seconds)
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"
