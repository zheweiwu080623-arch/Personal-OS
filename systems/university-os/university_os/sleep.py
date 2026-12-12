"""睡眠记录与自适应排期（参考文档 Prompt 1 的第一版）。

参考文档把这条路写成**两步**，这里只做第一步：

  1. **第一版（本文件）**：接受**规范化的记录文件（JSON/CSV）或手动补录**，
     每条都带 `source` 与 `confidence`；**不接设备**；
  2. 第二版：再按实际拥有的设备接"合法的健康数据导出"。

三条禁令（照抄参考文档，写进代码）：
  * **不假装能直接读 iPhone 健康数据**；
  * **不默认你有 Apple Watch**；
  * **不凭电脑闲置时间推断你睡着了**（推断即便要做，也只能是 `is_estimated=True` 的弱信号，
    且**不得**当作睡眠事实）。

排程纪律：
  * 用最近 7 天的**稳健统计**（中位数），区分上课日与非上课日；
  * **数据不足就不调整**，只给建议；
  * **单日异常不重排整周**；
  * 永远先保护课程、固定活动与睡眠底线；
  * 每条建议都带原因、证据、可信度与影响范围。
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import pathlib
import statistics

from . import config
from .store import JsonlLog, now_iso, uid

TZ = dt.timezone(dt.timedelta(hours=8))

# SleepObservation 的字段（参考文档给的那一组，一个不少）
FIELDS = ("id", "sleep_start", "wake_time", "duration_hours", "source", "confidence",
          "recorded_at", "timezone", "is_estimated", "note")

SOURCES = ("manual", "file:json", "file:csv", "device")     # device 留给第二版
CONFIDENCE = ("CONFIRMED", "HIGH", "MEDIUM", "LOW")


def _parse_dt(value, *, tz=TZ) -> dt.datetime | None:
    text = str(value or "").strip().replace("Z", "+00:00")
    if not text:
        return None
    try:
        got = dt.datetime.fromisoformat(text)
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M", "%Y-%m-%d"):
            try:
                got = dt.datetime.strptime(text, fmt)
                break
            except ValueError:
                got = None
        if got is None:
            return None
    return got if got.tzinfo else got.replace(tzinfo=tz)


class SleepStore:
    """只追加的睡眠记录（`personal/store/sleep_observations.jsonl`）。"""

    def __init__(self, data_dir=None):
        base = data_dir or config.data_dir()
        self.log = JsonlLog(base / "store" / "sleep_observations.jsonl")

    # ---- 写 ----
    def add(self, *, sleep_start: str, wake_time: str, source: str = "manual",
            confidence: str = "CONFIRMED", timezone: str = "Asia/Shanghai",
            is_estimated: bool = False, note: str = "", recorded_at: str = "") -> dict:
        start = _parse_dt(sleep_start)
        wake = _parse_dt(wake_time)
        if start is None or wake is None:
            raise ValueError("sleep_start / wake_time 解析不了（要 ISO 或 YYYY-MM-DD HH:MM）")
        if wake <= start:                                  # 跨午夜：入睡在昨天
            wake = wake + dt.timedelta(days=1)
        hours = round((wake - start).total_seconds() / 3600.0, 2)
        if hours <= 0 or hours > 24:
            raise ValueError(f"算出来的睡眠时长不合理：{hours} 小时")
        rec = {
            "id": uid("sleep"), "sleep_start": start.isoformat(), "wake_time": wake.isoformat(),
            "duration_hours": hours, "source": source,
            "confidence": confidence if confidence in CONFIDENCE else "MEDIUM",
            "recorded_at": recorded_at or now_iso(), "timezone": timezone,
            "is_estimated": bool(is_estimated), "note": note,
            "wake_date": wake.astimezone(TZ).date().isoformat(),
        }
        self.log.append(rec)
        return rec

    def import_file(self, path: str) -> dict:
        """导入规范化文件：`.json`（一个数组或 {"observations": [...]}）或 `.csv`。"""
        p = pathlib.Path(path)
        if not p.exists():
            raise FileNotFoundError(str(p))
        if p.suffix.lower() == ".csv":
            with open(p, newline="", encoding="utf-8-sig") as fh:
                rows = list(csv.DictReader(fh))
        else:
            raw = json.loads(p.read_text(encoding="utf-8"))
            rows = raw.get("observations") if isinstance(raw, dict) else raw
            if not isinstance(rows, list):
                raise ValueError("JSON 里要是一个数组，或 {\"observations\": [...]}")
        added, skipped = [], []
        for i, row in enumerate(rows, 1):
            try:
                added.append(self.add(
                    sleep_start=str(row.get("sleep_start") or row.get("start") or ""),
                    wake_time=str(row.get("wake_time") or row.get("wake") or ""),
                    source=f"file:{p.suffix.lower().lstrip('.')}",
                    confidence=str(row.get("confidence") or "MEDIUM"),
                    timezone=str(row.get("timezone") or "Asia/Shanghai"),
                    is_estimated=bool(row.get("is_estimated")),
                    note=str(row.get("note") or ""),
                    recorded_at=str(row.get("recorded_at") or "")))
            except (ValueError, KeyError) as exc:
                skipped.append({"row": i, "why": str(exc)})
        return {"imported": len(added), "skipped": skipped, "path": str(p)}

    # ---- 读 ----
    def all(self) -> list[dict]:
        return sorted(self.log.tail(10 ** 6), key=lambda r: str(r.get("wake_time") or ""))

    def recent(self, days: int = 7, *, now: dt.datetime | None = None) -> list[dict]:
        moment = now or dt.datetime.now(TZ)
        floor = (moment - dt.timedelta(days=days)).date().isoformat()
        return [r for r in self.all() if str(r.get("wake_date") or "") >= floor]

    def by_date(self) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = {}
        for rec in self.all():
            out.setdefault(str(rec.get("wake_date") or ""), []).append(rec)
        return out


def _is_school_day(wake_date: str) -> bool:
    """上课日的**近似**：周一至周五。

    为什么是近似：Cairn 的课程表在它那边，这一版不读它（Prompt 1 明确"先不接设备/额外来源"）。
    所以这里只做工作日近似，并在输出里写明"这是近似，不是课表"。
    """
    try:
        return dt.date.fromisoformat(wake_date).weekday() < 5
    except ValueError:
        return False


def baseline(store: SleepStore, *, days: int = 7, now: dt.datetime | None = None) -> dict:
    """最近 N 天的稳健基线（中位数 + 离散度 + 数据够不够）。"""
    rows = [r for r in store.recent(days, now=now) if not r.get("is_estimated")]
    out = {"schema": "uos.sleep_baseline.v1", "window_days": days,
           "samples": len(rows), "enough_data": False, "source": "manual/file",
           "estimated_rows_ignored": len(store.recent(days, now=now)) - len(rows),
           "note": "只用非推断的记录；推断值不参与基线"}
    if len(rows) < 3:
        out["reason"] = (f"最近 {days} 天只有 {len(rows)} 条可信记录（<3）—— "
                         "**数据不足就不调整计划**，只提示你继续记")
        return out
    durations = [float(r["duration_hours"]) for r in rows]
    wake_minutes = []
    for r in rows:
        wake = _parse_dt(r.get("wake_time"))
        if wake:
            local = wake.astimezone(TZ)
            wake_minutes.append(local.hour * 60 + local.minute)
    out.update({
        "enough_data": True,
        "duration_median": round(statistics.median(durations), 2),
        "duration_min": round(min(durations), 2),
        "duration_max": round(max(durations), 2),
        "wake_median": _minutes_to_hhmm(int(statistics.median(wake_minutes))) if wake_minutes else "",
        "wake_spread_minutes": (max(wake_minutes) - min(wake_minutes)) if wake_minutes else None,
        "school_days": {"samples": len([r for r in rows if _is_school_day(r["wake_date"])]),
                        "duration_median": _median_for(rows, True, durations),
                        "wake_median": _wake_median_for(rows, True)},
        "off_days": {"samples": len([r for r in rows if not _is_school_day(r["wake_date"])]),
                     "duration_median": _median_for(rows, False, durations),
                     "wake_median": _wake_median_for(rows, False)},
        "school_day_rule": "周一至周五（**近似**：这一版没读 Cairn 的课表）",
    })
    return out


def _minutes_to_hhmm(minutes: int) -> str:
    minutes %= 24 * 60
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _median_for(rows, school: bool, durations) -> float | None:
    picked = [float(r["duration_hours"]) for r in rows if _is_school_day(r["wake_date"]) == school]
    return round(statistics.median(picked), 2) if picked else None


def _wake_median_for(rows, school: bool) -> str:
    mins = []
    for r in rows:
        if _is_school_day(r["wake_date"]) != school:
            continue
        wake = _parse_dt(r.get("wake_time"))
        if wake:
            local = wake.astimezone(TZ)
            mins.append(local.hour * 60 + local.minute)
    return _minutes_to_hhmm(int(statistics.median(mins))) if mins else ""


SLEEP_FLOOR_HOURS = 7.0      # 个人约束里的"每天睡够 7 小时"（来源：personal context）


def plan_adjustment(store: SleepStore, *, days: int = 7, now: dt.datetime | None = None) -> dict:
    """给"今天的排期"出一份**建议**（不改任何日历）。"""
    moment = now or dt.datetime.now(TZ)
    base = baseline(store, days=days, now=now)
    day = moment.date().isoformat()
    school = _is_school_day(day)
    out = {"schema": "uos.sleep_plan_suggestion.v1", "date": day,
           "school_day_assumed": school, "baseline": base,
           "suggestions": [], "confidence": "LOW", "changes_calendar": False,
           "unknowns": [], "reasons": []}
    if not base.get("enough_data"):
        out["unknowns"].append(base.get("reason") or "睡眠数据不足")
        out["suggestions"].append("按常规作息安排；**睡眠数据未知**，不建议据此改计划")
        out["reasons"].append("少于 3 条可信记录时，任何「按时长调整」的建议都是编的")
        return out

    recent = [r for r in store.recent(days, now=now) if not r.get("is_estimated")]
    latest = recent[-1] if recent else None
    out["confidence"] = "MEDIUM"
    out["reasons"].append(f"用最近 {base['samples']} 条可信记录的中位数"
                          f"（时长 {base['duration_median']}h、起床 {base['wake_median']}）")
    if latest:
        last_hours = float(latest["duration_hours"])
        delta = round(last_hours - float(base["duration_median"]), 2)
        out["last_night"] = {"date": latest.get("wake_date"), "hours": last_hours,
                             "delta_vs_median": delta}
        if last_hours < SLEEP_FLOOR_HOURS:
            out["suggestions"].append(
                f"昨晚只睡了 {last_hours}h（低于你设的 {SLEEP_FLOOR_HOURS:g}h 底线）"
                "：今天建议**减少一件非紧急事项**，并把最难的工作放在精神状态最好的那段")
            out["reasons"].append("低于底线是**单日信号**：只调今天，不动整周")
            out["confidence"] = "MEDIUM"
        elif abs(delta) <= 0.75:
            out["suggestions"].append("昨晚接近你的常态：计划可以不动")
        else:
            out["suggestions"].append(
                f"昨晚比常态多睡 {delta}h：今天可以多排一段深度工作（但别排满）")
    spread = base.get("wake_spread_minutes")
    if spread and spread >= 180:
        out["suggestions"].append(
            f"这 {base['samples']} 天起床时间跨度 {spread} 分钟（≥3 小时）："
            "作息在漂——先固定起床时间，比调整任务顺序更有效")
        out["reasons"].append("离散度大时，按「今天几点起」微调日程的意义有限")
    if school and base.get("school_days", {}).get("samples", 0) < 3:
        out["unknowns"].append("上课日的样本还太少：课表日的安排暂时按常态处理")
    out["reasons"].append("保护优先级：课程 / 固定活动 / 睡眠底线 > 任何新任务")
    out["reasons"].append("**没有改动任何日历**：要落地得走 Cairn 的写入通道并人工确认")
    return out


def render_baseline(base: dict) -> str:
    if not base.get("enough_data"):
        return (f"# 睡眠基线（最近 {base['window_days']} 天）\n"
                f"**数据不足**：{base.get('reason')}")
    lines = [f"# 睡眠基线（最近 {base['window_days']} 天，{base['samples']} 条可信记录）",
             f"- 睡眠时长中位数：**{base['duration_median']} h**"
             f"（{base['duration_min']}–{base['duration_max']}）",
             f"- 起床时间中位数：**{base['wake_median']}**"
             + (f"（跨度 {base['wake_spread_minutes']} 分钟）"
                if base.get("wake_spread_minutes") is not None else ""),
             f"- 上课日：{base['school_days']['samples']} 条"
             f"（时长 {base['school_days']['duration_median']}h，起床 {base['school_days']['wake_median']}）",
             f"- 非上课日：{base['off_days']['samples']} 条"
             f"（时长 {base['off_days']['duration_median']}h，起床 {base['off_days']['wake_median']}）",
             f"- 口径：{base['school_day_rule']}；{base['note']}"]
    if base.get("estimated_rows_ignored"):
        lines.append(f"- 另有 {base['estimated_rows_ignored']} 条**推断**记录被排除在基线之外")
    return "\n".join(lines)


def render_plan(plan: dict) -> str:
    lines = [f"# 今日睡眠感知排期建议（{plan['date']}）",
             f"- 可信度：**{plan['confidence']}**　改动日历：{'是' if plan['changes_calendar'] else '**否**'}"]
    if plan.get("last_night"):
        n = plan["last_night"]
        lines.append(f"- 昨晚：{n['hours']} h（相对常态 {n['delta_vs_median']:+}）")
    lines += ["", "## 建议"] + [f"- {s}" for s in plan["suggestions"]]
    lines += ["", "## 依据"] + [f"- {r}" for r in plan["reasons"]]
    if plan["unknowns"]:
        lines += ["", "## 不知道的事"] + [f"- {u}" for u in plan["unknowns"]]
    return "\n".join(lines)
