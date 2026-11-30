"""أزرار البوت."""
from __future__ import annotations

from typing import Sequence, Tuple
from urllib.parse import quote

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from quality import QualityOption


def _cost_text(cost: int) -> str:
    return "مجاني" if cost <= 0 else f"{cost} نقطة"


def quality_keyboard(token: str, items: Sequence[Tuple[QualityOption, int]]) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    row: list[InlineKeyboardButton] = []
    for option, cost in items:
        parts = [option.label]
        if option.size_text:
            parts.append(option.size_text)
        parts.append(_cost_text(cost))
        label = " · ".join(parts)
        if len(label) > 60:
            label = label[:59] + "…"
        row.append(InlineKeyboardButton(label, callback_data=f"dl:{token}:{option.key}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    return InlineKeyboardMarkup(rows)


def share_keyboard(link: str, text: str) -> InlineKeyboardMarkup:
    share_url = f"https://t.me/share/url?url={quote(link, safe='')}&text={quote(text, safe='')}"
    return InlineKeyboardMarkup([[InlineKeyboardButton("📤 شارك اللينك", url=share_url)]])


def menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("🎁 لينك الدعوة", callback_data="menu:invite"),
                InlineKeyboardButton("⭐ نقاطي", callback_data="menu:points"),
            ],
            [InlineKeyboardButton("❓ المساعدة", callback_data="menu:help")],
        ]
    )
