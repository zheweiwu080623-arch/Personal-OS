"""晨间：今天该盯什么。
读：Current State / Tasks / Calendar（若 Cairn 在跑）/ 重要机会。
出：今日优先级 / 潜在风险 / 重要截止。
"""
from __future__ import annotations

from .common import (finish, h2, lines_or_empty, opportunities_due_soon, overdue, tasks_due_today)

NAME = "morning"


def run(svc, *, date: str = "") -> dict:
    state = svc.state.get()
    cairn_today = svc.cairn.today() if svc.cairn else {"ok": False, "error": "未接入"}
    due = tasks_due_today(svc, date) if date else tasks_due_today(svc)
    late = overdue(svc, date) if date else overdue(svc)
    soon = (opportunities_due_soon(svc, days=14, day=date)
            if date else opportunities_due_soon(svc, days=14))
    priorities = sorted(due, key=lambda t: (t.get("priority", 3), t.get("due_at") or "9999"))
    risks = list(state.get("current_risks") or [])
    risks += [{"kind": "opportunity_due_soon", "detail": o["title"],
               "due_at": o.get("deadline")} for o in soon]
    cal = []
    if cairn_today.get("ok"):
        cal = [{"title": e.get("title"), "start": e.get("start") or e.get("start_at")}
               for e in cairn_today.get("events", [])]
    md = [h2("今日优先级（按优先级/截止排）"), lines_or_empty(
        [f"- P{t.get('priority', 3)} {t['title']}" + (f"  · 截止 {t['due_at']}" if t.get("due_at") else "")
         for t in priorities], "今天没有到期任务")]
    md += [h2("潜在风险"), lines_or_empty(
        [f"- [{r.get('kind')}] {r.get('detail') or r.get('title')}" for r in risks], "暂未发现")]
    md += [h2("重要截止（未来 14 天）"), lines_or_empty(
        [f"- {o['title']} —— {o.get('deadline')}" for o in soon], "未来两周没有登记截止的机会")]
    md += [h2("日程（来自 Cairn）"), lines_or_empty(
        [f"- {c['start'] or '（无时间）'} {c['title']}" for c in cal],
        "Cairn 没在跑或今天没有日程 —— 系统照常工作，只是少一块输入")]
    if late:
        md += [h2("已逾期"), lines_or_empty([f"- {t['title']}" for t in late], "无")]
    md += [h2("数据来源"), f"- 状态更新于 {state.get('updated_at')}；"
            f"任务 {len(svc.plan.open_tasks())} 条；机会 {len(svc.opp.col.all())} 条；"
            f"Cairn {'在线' if cairn_today.get('ok') else '离线'}"]
    return finish(svc, NAME, "生成今日优先级与风险清单", md,
                  {"priorities": priorities, "risks": risks, "due_soon": soon, "calendar": cal})


render = lambda res: res["markdown"]      # noqa: E731

