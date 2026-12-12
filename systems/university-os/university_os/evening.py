"""2.4 晚报 —— 重要通知 + 科研机会 + **可编辑回复草稿**。

蓝图里 2.4 缺的两件，这里补齐：

1. **把科研机会汇进晚报**（之前 UOS 有 `opportunity` 工作流，但和晚报是两条线）；
2. **可编辑回复草稿**（三边都没有 —— 见 `drafts.py`；Pigeon 只做"执行并回信"，
   而且它的 `send` 至今是桩，所以本系统**只出草稿、不代发**）。

通知通道说明（A15）：Cairn 的邮件 digest（07:00/21:00）本来就在发，今日页也能显示
UOS 卡片（Phase 10A）。所以晚报这里**只负责内容**，投递方式留给你选；
`outbox_payload()` 会把一份现成的通知写进 UOS outbox，`delivered` 永远是 false。
"""
from __future__ import annotations

import datetime as dt
import json
import pathlib

from . import config

TZ = dt.timezone(dt.timedelta(hours=8))


def _now() -> dt.datetime:
    return dt.datetime.now(TZ)


def _days_left(deadline: str, today: str) -> int | None:
    if not deadline:
        return None
    try:
        return (dt.date.fromisoformat(deadline) - dt.date.fromisoformat(today)).days
    except ValueError:
        return None


def _opportunities(svc, *, now: dt.datetime | None = None, limit: int = 6) -> dict:
    """机会：算分、看截止日、分"临近 / 已过"。**分数是规则算的，不是模型猜的。**"""
    from .opportunities import OpportunityEngine
    engine = OpportunityEngine(getattr(svc, "data_dir", None))
    today = (now or _now()).date().isoformat()
    rows = []
    for rec in engine.col.all():
        if str(rec.get("status") or "").lower() in ("dropped", "done", "closed", "已放弃"):
            continue                       # 已经放弃的不该出现在晚报里当"机会"
        try:
            scored = engine.score(rec)
        except Exception:                                           # noqa: BLE001
            scored = {"net": 0}
        deadline = str(rec.get("deadline") or "")[:10]
        rows.append({"id": rec.get("id"), "title": rec.get("title"),
                     "deadline": deadline, "source": rec.get("source"),
                     "score": scored.get("net"),
                     "why": scored.get("formula") or "",
                     "state": ("已过" if deadline and deadline < today else
                               "临近" if deadline else "没写截止"),
                     "days_left": _days_left(deadline, today)})
    rows.sort(key=lambda r: (r["state"] != "临近", -(r["score"] or 0)))
    return {"ok": True, "items": rows[:limit], "count": len(rows),
            "fresh": [r for r in rows if r["state"] == "临近"],
            "expired": [r for r in rows if r["state"] == "已过"],
            "no_deadline": [r for r in rows if r["state"] == "没写截止"]}


def _today_evidence(svc, *, now: dt.datetime | None = None) -> dict:
    """今天系统里发生了什么的**事实**（证据 + 审计），用来当"通知汇总"。"""
    day = (now or _now()).date().isoformat()
    try:
        rows = [e for e in svc.evidence.all() if str(e.get("created_at") or "")[:10] == day]
    except Exception:                                               # noqa: BLE001
        rows = []
    by_source: dict[str, int] = {}
    for row in rows:
        key = str(row.get("source") or "?")
        by_source[key] = by_source.get(key, 0) + 1
    alerts = [r for r in rows
              if str(r.get("event") or "").endswith(("failed", "conflict",
                                                     "permission_denied"))]
    return {"day": day, "count": len(rows), "by_source": by_source,
            "alerts": alerts[:6], "items": rows[-8:]}


def _cairn_notifications(svc) -> dict:
    """Cairn 的通知表（只读）。读不到就如实说 —— 晚报不能假装"没有通知"。"""
    getter = getattr(svc.cairn, "notifications", None)
    if not callable(getter):
        return {"available": False,
                "reason": "Cairn 适配器还没有 notifications 方法"
                          "（要读它的通知表，得先加一个只读接口）",
                "items": []}
    try:
        view = getter(limit=20)
    except Exception as exc:                                        # noqa: BLE001
        return {"available": False, "reason": f"{type(exc).__name__}: {exc}", "items": []}
    items = (view.get("items") if isinstance(view, dict) else view) or []
    return {"available": True, "items": items}


def brief(svc, *, now: dt.datetime | None = None, with_drafts: bool = True) -> dict:
    """晚报正文 + 可执行动作（草稿一律 yellow：**你确认后才可能发**）。"""
    from .drafts import DraftStore, draft_for_opportunity, render as render_draft

    moment = now or _now()
    opp = _opportunities(svc, now=moment)
    ev = _today_evidence(svc, now=moment)
    cairn = _cairn_notifications(svc)
    store = DraftStore(getattr(svc, "data_dir", None))
    existing = [d for d in store.all() if d.get("status") in ("草稿", "待确认")]

    made = []
    draft_source = ""
    if with_drafts:
        if opp["fresh"]:
            picks, draft_source = opp["fresh"][:2], "临近的机会"
        elif opp["no_deadline"]:
            # 没有临近机会时**不空手**：给分最高的那条先起草一封询问，
            # 但要写明"它没写截止日期"——起草的理由是"问清楚"，不是"来不及了"
            picks, draft_source = opp["no_deadline"][:1], "没写截止日期的机会（分数最高的那条）"
        else:
            picks = []
        for row in picks:
            if any(d.get("related", {}).get("opportunity") == row["id"] for d in existing):
                continue
            full = _opportunity_record(svc, row["id"]) or row
            made.append(draft_for_opportunity(svc, full, kind="inquiry"))

    lines = [f"# 晚报 · {moment.date().isoformat()}", "",
             f"> 今天的证据 {ev['count']} 条 · 机会 {opp['count']} 条"
             f"（临近 {len(opp['fresh'])}）· 待你处理的草稿 {len(existing) + len(made)} 份", ""]
    lines += ["## 一、重要通知"]
    if cairn["available"] and cairn["items"]:
        lines += [f"- {r.get('title') or r.get('text') or r}" for r in cairn["items"][:10]]
    else:
        lines.append(f"- （Cairn 通知没读到：{cairn.get('reason')}）")
    if ev["alerts"]:
        lines.append("**今天出过问题的**：")
        lines += [f"- {r.get('event')}：{r.get('subject')}（{r.get('source')}）"
                  for r in ev["alerts"]]
    lines += ["", "## 二、科研机会"]
    if opp["items"]:
        for row in opp["items"]:
            left = "" if row["days_left"] is None else f"，还有 {row['days_left']} 天"
            lines.append(f"- **{row['title']}**（{row['state']}{left}）"
                         f"　分数 {row['score']}：{row.get('why') or ''}")
    else:
        lines.append("- （还没有登记机会：走 `propose opportunity …` 或 `opp add`）")
    lines += ["", "## 三、可编辑回复草稿（**我不会替你发**）"]
    rows = existing + made
    if rows:
        if draft_source:
            lines.append(f"- 起草依据：{draft_source}")
        lines += [render_draft(d) for d in rows]
        lines += ["", "改与取用：`draft show <id>` ｜ "
                      "`draft edit <id> --append \"…\"` ｜ "
                      "`draft export <id> [--out 路径]` ｜ "
                      "`draft status <id> --status 已复制`"]
    else:
        lines.append("- （今天没有要起草的：机会里既没有临近的、也没有缺截止日期的）")
    lines += ["", "## 边界",
              "- 草稿**只停在草稿**：没有「已发送」这个状态"
              "（Pigeon 的 send 还是桩，A17）",
              "- 通知通道没接（A15）：内容在这里，投递方式"
              "（Cairn 邮件 digest / 今日页卡片）等你选",
              "- 机会分数是**规则**算的（截止日 + 相关度），不是模型判断"]
    actions = [{"kind": "draft_ready", "approval": "yellow",
                "summary": f"草稿待确认：{d.get('subject')}", "target": {"draft": d["id"]},
                "executed": False, "never_auto_sends": True} for d in rows]
    actions += [{"kind": "opportunity_followup", "approval": "yellow",
                 "summary": f"机会临近：{r['title']}（{r['deadline']}）",
                 "target": {"opportunity": r["id"]}, "executed": False}
                for r in opp["fresh"][:3]]
    return {"markdown": "\n".join(lines),
            "data": {"opportunities": opp, "evidence": ev, "cairn_notifications": cairn,
                     "drafts": [d["id"] for d in rows], "new_drafts": [d["id"] for d in made]},
            "actions_proposed": actions,
            "reason": f"通知 {len(cairn['items'])} 条；机会临近 {len(opp['fresh'])}；"
                      f"草稿 {len(rows)}（新起草 {len(made)}）"}


def _opportunity_record(svc, opp_id: str) -> dict | None:
    from .opportunities import OpportunityEngine
    try:
        return OpportunityEngine(getattr(svc, "data_dir", None)).col.get(opp_id)
    except Exception:                                               # noqa: BLE001
        return None


def outbox_payload(kind: str, title: str, lines, *, channel: str = "") -> dict:
    """把一份**现成的通知**写进 UOS outbox（供 Cairn 邮件 digest / 今日页取用）。

    **通道未接**（A15）：这里只准备内容，不投递 —— 不假装已经发过通知。
    """
    base = pathlib.Path(config.data_dir()) / "outbox"
    base.mkdir(parents=True, exist_ok=True)
    path = base / f"notify-{kind}-{_now().strftime('%Y%m%d-%H%M%S')}.json"
    payload = {"schema": "uos.notification.v1", "kind": kind, "title": title,
               "lines": list(lines), "channel": channel or "未接（A15）",
               "delivered": False, "created_at": _now().isoformat()}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "path": str(path), "delivered": False, "channel": payload["channel"]}
