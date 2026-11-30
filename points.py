"""حساب تكلفة الجودة بالنقاط.

القاعدة: الجودة الرديئة (360p وأقل) والصوت مجانيين، والجودات الأعلى
بتتكلف نقاط. الأسعار بتتقرأ من متغير البيئة QUALITY_COSTS وبتتقدر
تتغير من الأدمن بأمر /setcost من غير إعادة نشر.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, Optional

import config
from quality import QualityOption

COST_KEYS = ("best", "1080", "720", "480", "360", "240", "144", "audio", "default")


def quality_costs(db) -> Dict[str, int]:
    """الأسعار الفعلية: الافتراضي من البيئة + أي تعديل من الأدمن في قاعدة البيانات."""
    costs: Dict[str, int] = dict(config.QUALITY_COSTS)
    for key in COST_KEYS:
        stored = db.get_setting(f"cost:{key}")
        if stored is None:
            continue
        try:
            costs[key] = int(stored)
        except (TypeError, ValueError):
            continue
    return costs


def cost_for_option(costs: Dict[str, int], option: QualityOption) -> int:
    """تكلفة جودة معينة."""
    default = int(costs.get("default", config.DEFAULT_QUALITY_COST))
    if option.audio_only:
        return int(costs.get("audio", 0))
    if option.height:
        key = str(int(option.height))
        if key in costs:
            return int(costs[key])
        higher = sorted(int(k) for k in costs if k.isdigit() and int(k) >= int(option.height))
        if higher:
            return int(costs[str(higher[0])])
        return default
    return int(costs.get("best", default))


@dataclass
class Charge:
    allowed: bool
    free: bool
    cost: int
    balance: int


def charge(db, user_id: int, cost: int, is_admin: bool = False) -> Charge:
    """يحاول يخصم تكلفة التحميل. الأدمن معاه نقاط لا حدود لها."""
    user = db.get_user(user_id) or {}
    balance = int(user.get("points") or 0)
    if is_admin:
        return Charge(allowed=True, free=True, cost=0, balance=balance)
    if cost <= 0:
        return Charge(allowed=True, free=True, cost=0, balance=balance)
    if balance >= cost:
        new_balance = db.add_points(user_id, -cost, reason="download")
        return Charge(allowed=True, free=False, cost=cost, balance=new_balance)
    return Charge(allowed=False, free=False, cost=cost, balance=balance)


def refund(db, user_id: int, cost: int) -> None:
    if cost > 0:
        db.add_points(user_id, cost, reason="download_refund")


def free_options(costs: Dict[str, int], options: Iterable[QualityOption]) -> list[QualityOption]:
    return [opt for opt in options if cost_for_option(costs, opt) <= 0]
