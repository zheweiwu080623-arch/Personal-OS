"""CalendarAdapter —— 只读日历事实（构建指令 §5）。

只读**注册过的日历**与**被选中的事件**：
    {"provider": "cairn", "url": "http://127.0.0.1:3210",
     "calendars": ["Planner"],                       # 只留这些日历（为空=全部）
     "event_filter": {"include": ["考试|quiz"], "exclude": ["提醒"]}}

**一条铁律：Event ≠ completed task。**
「课上了」不能推出「你去上课了」；日历条目**永远**只产出中性证据（family=0），
所以它**绝不会**让任何任务变成 DONE —— 除非任务判据明确点名 `calendar_event`
并且人另外提供了出席证据。
"""
from __future__ import annotations

from ...store import now_iso
from ..model import Evidence
from .base import AdapterUnavailable, SourceAdapter


class CalendarAdapter(SourceAdapter):
    source_type = "CALENDAR"
    name = "calendar"

    def _client(self):
        ctx = self.context or {}
        client = ctx.get("cairn")
        if client is None:
            raise AdapterUnavailable("没有可用的日历通道（context.cairn 缺失）")
        return client

    def discover(self) -> dict:
        try:
            client = self._client()
        except AdapterUnavailable as exc:
            return {"available": False, "detail": str(exc)}
        health = client.health()
        if not health.get("ok"):
            return {"available": False, "detail": f"日历通道没在跑：{health.get('error')}"}
        return {"available": True, "detail": "Cairn 只读接口在线", "scope": self.scope}

    def pull(self) -> list[dict]:
        today = self._client().today()
        if not today.get("ok"):
            raise AdapterUnavailable(f"取日历失败：{today.get('error')}")
        date = today.get("date") or now_iso()[:10]
        raw_events = today.get("events") or []
        kept = [ev for ev in raw_events if self._keep(ev)]
        facts = [{"subject": f"calendar:{date}", "event": "calendar_event",
                  "data": {"date": date, "kind": "day_snapshot",
                           "events_total": len(raw_events), "events_registered": len(kept),
                           "semester_week": today.get("semester_week"),
                           "note": "只统计，不代表任何任务完成"},
                  "token": f"day-{date}-{len(raw_events)}-{len(kept)}"}]
        for i, ev in enumerate(kept):
            title = ev.get("title") or f"event-{i}"
            calendar = ev.get("calendar") or ev.get("calendar_name") or ev.get("source") or ""
            facts.append({"subject": f"calendar:{date}:{title}", "event": "calendar_event",
                          "data": {"date": date, "title": title,
                                   "calendar": calendar,
                                   "start": ev.get("start") or ev.get("start_at"),
                                   "kind": "event",
                                   "attendance": "unknown（不推断出勤）"},
                          "token": f"{date}-{title}"})
        return facts

    # ---- 注册过的日历 + 选中的事件 ----
    def _keep(self, ev: dict) -> bool:
        import re
        title = str(ev.get("title") or "")
        calendar = str(ev.get("calendar") or ev.get("calendar_name") or ev.get("source") or "")
        allowed = {str(c).strip().lower() for c in (self.scope.get("calendars") or []) if str(c).strip()}
        if allowed and calendar and calendar.strip().lower() not in allowed:
            return False
        flt = self.scope.get("event_filter") or {}
        inc = [re.compile(str(p), re.I) for p in (flt.get("include") or [])]
        exc = [re.compile(str(p), re.I) for p in (flt.get("exclude") or [])]
        if inc and not any(r.search(title) for r in inc):
            return False
        if any(r.search(title) for r in exc):
            return False
        return True

    def normalize(self, raw: dict) -> Evidence:
        return Evidence(
            source=self.source_id, source_type=self.source_type,
            subject=raw["subject"], event=raw["event"], data=raw.get("data") or {},
            timestamp=raw.get("timestamp") or now_iso(),
            provenance={"adapter": self.name, "token": raw.get("token"),
                        "via": "cairn:/api/mcp/today"},
            **self.default_links(raw),
        )

