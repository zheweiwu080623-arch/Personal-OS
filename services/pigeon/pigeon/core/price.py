"""Token price model (single source of truth for cost maths).

Provider notice the user supplied on 2026-09-17:

    CNY per 1M tokens        cache hit   cache miss   output
    off-peak                     0.02        1.0        4.0
    peak                         0.04        2.0        8.0

    Peak    = Beijing time, Monday to Friday, 09:00-12:00 and 14:00-18:00.
    Off-peak = everything else, at half the peak price.

The user confirmed this rule on 2026-09-18 and `pigeon.config.json` was migrated
the same day, so `peak_days` / `peak_windows` are now read from the config with
the same values as the fallback below.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

CN_TZ = dt.timezone(dt.timedelta(hours=8))

PEAK_WINDOWS = ((9, 12), (14, 18))  # Beijing time, Monday-Friday
PEAK_DAYS = (0, 1, 2, 3, 4)         # Monday = 0

PRICE_OFFPEAK = {"cache_hit": 0.02, "cache_miss": 1.0, "output": 4.0}
PRICE_PEAK = {"cache_hit": 0.04, "cache_miss": 2.0, "output": 8.0}


def local_now() -> dt.datetime:
    return dt.datetime.now(CN_TZ)


def peak_windows(cfg: dict | None = None) -> tuple[tuple[int, int], ...]:
    raw = ((cfg or {}).get("budget") or {}).get("peak_windows")
    if not raw:
        return PEAK_WINDOWS
    out = []
    for item in raw:
        try:
            start, end = int(item[0]), int(item[1])
        except (TypeError, ValueError, IndexError):
            continue
        if 0 <= start < end <= 24:
            out.append((start, end))
    return tuple(out) or PEAK_WINDOWS


def peak_weekdays(cfg: dict | None = None) -> set[int]:
    names = {"MON": 0, "TUE": 1, "WED": 2, "THU": 3, "FRI": 4, "SAT": 5, "SUN": 6}
    raw = ((cfg or {}).get("budget") or {}).get("peak_days")
    if isinstance(raw, str):
        text = raw.strip().upper()
        if text in ("", "MON-FRI", "WEEKDAY", "WEEKDAYS"):
            return set(PEAK_DAYS)
        if text in ("ALL", "DAILY", "EVERYDAY"):
            return set(range(7))
        if text in ("NONE", "OFF"):
            return set()
        days = {names[text[i:i + 3]] for i in range(0, len(text) - 2, 4)
                if text[i:i + 3] in names}
        if days:
            return days
    elif isinstance(raw, (list, tuple)) and raw:
        days = set()
        for item in raw:
            key = str(item).strip().upper()[:3]
            if key in names:
                days.add(names[key])
            elif str(item).strip().isdigit() and 0 <= int(item) <= 6:
                days.add(int(item))
        if days:
            return days
    return set(PEAK_DAYS)


def band_for(moment: dt.datetime, cfg: dict | None = None) -> str:
    """Return 'peak' or 'offpeak' for a Beijing-time moment."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=CN_TZ)
    else:
        moment = moment.astimezone(CN_TZ)
    if moment.weekday() not in peak_weekdays(cfg):
        return "offpeak"
    for start, end in peak_windows(cfg):
        if start <= moment.hour < end:
            return "peak"
    return "offpeak"


def rate_for(moment: dt.datetime, cfg: dict | None = None) -> dict:
    return PRICE_PEAK if band_for(moment, cfg) == "peak" else PRICE_OFFPEAK


def price_band_label(cfg: dict | None = None) -> str:
    """Human-readable rule, e.g. 「周一至周五 09:00-12:00、14:00-18:00」."""
    days = peak_weekdays(cfg)
    if not days:
        day_text = "无（全天空闲）"
    elif days == set(range(7)):
        day_text = "每天"
    elif days == set(PEAK_DAYS):
        day_text = "周一至周五"
    else:
        zh = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
        day_text = "、".join(zh[d] for d in sorted(days))
    spans = "、".join(f"{s:02d}:00-{e:02d}:00" for s, e in peak_windows(cfg))
    return f"{day_text} {spans}"


@dataclass(frozen=True)
class Cost:
    cached_cny: float
    miss_cny: float
    output_cny: float
    band: str

    @property
    def total(self) -> float:
        return self.cached_cny + self.miss_cny + self.output_cny


def cost_of(tokens_in: int, tokens_cached: int, tokens_out: int, moment: dt.datetime,
            cfg: dict | None = None) -> Cost:
    rate = rate_for(moment, cfg)
    cached = max(0, int(tokens_cached or 0))
    miss = max(0, int(tokens_in or 0) - cached)
    out = max(0, int(tokens_out or 0))
    return Cost(
        cached_cny=cached * rate["cache_hit"] / 1_000_000.0,
        miss_cny=miss * rate["cache_miss"] / 1_000_000.0,
        output_cny=out * rate["output"] / 1_000_000.0,
        band=band_for(moment, cfg),
    )
