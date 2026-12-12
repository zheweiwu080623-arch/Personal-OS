"""Budget guard.

Same accounting as the legacy `budget_state()`, but the price band comes from
`core.price.band_for()` (Mon-Fri 09:00-12:00 / 14:00-18:00 Beijing = peak)
instead of the legacy `budget.offpeak_hours: [1..8]` list, which treats weekday
daytime work as off-peak.
"""
from __future__ import annotations

import datetime as dt

from .price import band_for, price_band_label, rate_for


def cost_of(cfg: dict, usage: tuple[int, int, int], when: dt.datetime | None = None) -> float:
    """Cost in CNY for one task, using the corrected peak/off-peak rule."""
    moment = when or dt.datetime.now()
    rate = rate_for(moment, cfg)
    tin, cached, tout = usage
    miss = max(0, int(tin) - int(cached))
    million = 1_000_000
    return (
        int(cached) / million * rate["cache_hit"]
        + miss / million * rate["cache_miss"]
        + int(tout) / million * rate["output"]
    )


def budget_state(cfg: dict, spent_since, now: dt.datetime | None = None) -> dict:
    """`spent_since` is any callable taking a POSIX timestamp and returning CNY."""
    moment = now or dt.datetime.now()
    start_of_day = moment.replace(hour=0, minute=0, second=0, microsecond=0)
    start_of_week = start_of_day - dt.timedelta(days=moment.weekday())
    budget = cfg.get("budget") or {}
    today = spent_since(start_of_day.timestamp())
    week = spent_since(start_of_week.timestamp())
    enabled = bool(budget.get("enabled", True))
    daily_limit = float(budget.get("daily_cny", 0) or 0)
    weekly_limit = float(budget.get("weekly_cny", 0) or 0)
    return {
        "enabled": enabled,
        "today": today,
        "week": week,
        "daily_limit": daily_limit,
        "weekly_limit": weekly_limit,
        "blocked": enabled and (today >= daily_limit or week >= weekly_limit),
        "band": band_for(moment, cfg),
    }


def rule_label(cfg: dict) -> str:
    """The same sentence `pigeon.py --budget` prints."""
    return price_band_label(cfg)
