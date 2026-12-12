"""工作流共用的小工具。"""
from __future__ import annotations

import datetime as dt

from ..store import today_local


def today_iso() -> str:
    return today_local()


def h2(title: str) -> str:
    return f"\n## {title}"


def lines_or_empty(items: list[str], empty: str) -> str:
    return "\n".join(items) if items else f"- {empty}"


def tasks_due_today(svc, day: str | None = None) -> list[dict]:
    d = day or today_iso()
    return [t for t in svc.plan.open_tasks() if str(t.get("due_at") or "").startswith(d)]


def overdue(svc, day: str | None = None) -> list[dict]:
    d = day or today_iso()
    return [t for t in svc.plan.open_tasks()
            if t.get("due_at") and str(t["due_at"])[:10] < d]


def opportunities_due_soon(svc, days: int = 14, day: str | None = None) -> list[dict]:
    base = dt.date.fromisoformat(day) if day else dt.date.today()
    horizon = (base + dt.timedelta(days=days)).isoformat()
    today = base.isoformat()
    out = [o for o in svc.opp.col.all()
           if o.get("deadline") and today <= o["deadline"] <= horizon
           and o.get("status") not in ("done", "dropped")]
    return sorted(out, key=lambda o: o["deadline"])


def finish(svc, name: str, request: str, md_lines: list[str], data: dict) -> dict:
    """收尾：写审计 + 落盘简报。工作流本身不越权做别的。"""
    body = "\n".join(md_lines).strip()
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    path = svc.outbox / f"{name}-{stamp}.md"
    path.write_text(body + "\n", encoding="utf-8")
    svc.audit.record(agent=f"workflow:{name}", request=request,
                     decision="produced-report",
                     context_used=f"state={svc.state.get().get('updated_at')}",
                     tool="local:write-report", tool_input={"path": str(path)},
                     tool_output={"chars": len(body)}, permission="GREEN", result=str(path))
    return {"workflow": name, "markdown": body, "data": data, "path": str(path)}

