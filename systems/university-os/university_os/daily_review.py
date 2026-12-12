"""2.3 晨报 —— **昨日实际表现** + **今日计划调整**。

蓝图里 2.3 缺的是两件：

1. **跨日对比**（昨天的计划 vs 实际做了什么）—— Cairn 的任务表只有"现状"，没有历史。
   解法：UOS 自己每天存的任务快照（`integration_snapshot`）+ Cairn 现状，
   两边一比就知道：**完成了 / 没做 / 被顺延了几次 / 新冒出来什么**；
2. **今日计划调整** —— 但"写回 Cairn 的日历/任务"这条路径**还没有**（A14 默认不动 Cairn），
   所以这里只出**可执行的建议**（每条带理由与来源），落地方式写清楚。

三条纪律：
  * **只读 Cairn**，只写 UOS 自己的账；
  * 算不出就说算不出（没快照 → "顺延次数未知"，不编）；
  * **调整是建议**，`actions_proposed` 全是 yellow，绝不自己改你的日程。
"""
from __future__ import annotations

import datetime as dt
import json

from . import config

TZ = dt.timezone(dt.timedelta(hours=8))


def _now() -> dt.datetime:
    return dt.datetime.now(TZ)


def _day(value) -> str:
    return str(value or "")[:10]


# ------------------------------------------------------------------ 数据
def _tasks(svc, *, limit: int = 300) -> dict:
    from .protocol import external_tasks
    try:
        return external_tasks.cairn_tasks(svc, status="all", limit=limit)
    except Exception as exc:                                        # noqa: BLE001
        try:
            return external_tasks.cairn_tasks(svc, status="open", limit=limit)
        except Exception as exc2:                                   # noqa: BLE001
            return {"available": False, "items": [],
                    "reason": f"{type(exc).__name__}/{type(exc2).__name__}: {exc2}"}


def _snapshots(data_dir=None) -> list[dict]:
    """读任务快照（只追加的 jsonl）。读不到就返回空 —— 上层会说"历史未知"。"""
    base = data_dir or config.data_dir()
    path = base / "store" / "task_snapshots.jsonl"
    if not path.is_file():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return rows


def _focus(svc, day: str) -> dict:
    try:
        res = svc.cairn.focus_sessions(limit=100)
    except Exception as exc:                                        # noqa: BLE001
        return {"available": False, "reason": f"{type(exc).__name__}: {exc}",
                "sessions": 0, "minutes": 0, "items": []}
    if not isinstance(res, dict) or not res.get("ok"):
        return {"available": False,
                "reason": str((res or {}).get("error") or "Cairn 不可用"),
                "sessions": 0, "minutes": 0, "items": []}
    # 真适配器的形状是 `data.sessions`（和 focus.py 一致）
    rows = (res.get("data") or {}).get("sessions") or []
    picked = [r for r in rows if _day(r.get("started_at")) == day]
    minutes = sum(int(row.get("minutes") or 0) for row in picked)
    return {"available": True, "sessions": len(picked), "minutes": minutes, "items": picked}


def _sleep(data_dir=None) -> dict:
    from .sleep import SleepStore, baseline
    store = SleepStore(data_dir)
    rows = store.recent(days=2)
    last = rows[-1] if rows else None
    base = baseline(store, days=7)
    enough = bool(base.get("enough_data"))
    return {"available": bool(last), "baseline": base,
            "last_night": ({"date": last.get("wake_date"),
                            "hours": last.get("duration_hours"),
                            "estimated": last.get("is_estimated")} if last else None),
            "baseline_hours": (base.get("duration_median") if enough else None),
            "reason": ("" if last else "没有睡眠记录（`sleep add` 补一条，或导入文件）")
                      or ("" if enough else base.get("reason") or "睡眠样本不足 3 条，不拿它调计划")}


# 能「支撑完成」的事件族（与 evidence/model.py 的 EVENT_FAMILIES 正方向一致）
_COMPLETION_EVENTS = {
    "task_completed", "user_confirmed_done", "commit_created", "release_published",
    "file_exists", "file_filed", "tests_passed", "pull_request_merged",
    "branch_merged", "application_accepted", "execution_receipt",
    "note_created", "task_checked",
}


def _completion_evidence(svc, title: str, *, limit: int = 3) -> list[dict]:
    """给「完成」找直接证据：按主题匹配（Evidence First：不能只凭 status）。"""
    store = getattr(svc, "evidence", None)
    if store is None:
        return []
    needle = (title or "").strip().lower()
    out = []
    for rec in store.active():
        if rec.get("event") not in _COMPLETION_EVENTS:
            continue
        subject = str(rec.get("subject") or "").strip().lower()
        if needle and (needle in subject or subject in needle):
            out.append({"id": rec.get("id"), "source": rec.get("source"),
                        "event": rec.get("event"), "confidence": rec.get("confidence")})
    return out[:limit]


# ------------------------------------------------------------------ 昨日
def yesterday(svc, *, day: str = "", now: dt.datetime | None = None) -> dict:
    """昨天的计划 vs 实际。**每一项都注明依据**，算不出的写 UNKNOWN。"""
    moment = now or _now()
    target = day or (moment.date() - dt.timedelta(days=1)).isoformat()
    view = _tasks(svc)
    items = view.get("items") or []
    planned, done, missed, no_due = [], [], [], 0
    for row in items:
        due = _day(row.get("due_at"))
        if not due:
            no_due += 1
            continue
        if due != target:
            continue
        status = str(row.get("status") or "").lower()
        entry = {"title": row.get("title"), "status": row.get("status"),
                 "due": due,
                 "priority": row.get("priority"), "ref": row.get("external_id") or row.get("id")}
        planned.append(entry)
        if status in ("done", "completed", "finished"):
            entry["evidence"] = _completion_evidence(svc, row.get("title"))
            entry["status_only"] = not entry["evidence"]
        (done if status in ("done", "completed", "finished") else missed).append(entry)

    postponed = {}
    for row in _snapshots(getattr(svc, "data_dir", None)):
        if _day(row.get("day")) > target:
            continue
        key = row.get("key") or row.get("title")
        dues = postponed.setdefault(key, {"title": row.get("title") or row.get("key"),
                                          "dues": set(), "last_seen": ""})
        if _day(row.get("due_at")):
            dues["dues"].add(_day(row.get("due_at")))
        dues["last_seen"] = max(dues["last_seen"], _day(row.get("day")))
    moved = [{"title": v["title"], "times": len(v["dues"]) - 1,
              "from": sorted(v["dues"])[0] if v["dues"] else "",
              "to": sorted(v["dues"])[-1] if v["dues"] else "", "last_seen": v["last_seen"]}
             for v in postponed.values() if len(v["dues"]) > 1]
    moved.sort(key=lambda r: -r["times"])

    focus = _focus(svc, target)
    sleep = _sleep(getattr(svc, "data_dir", None))
    numbers = {"计划": len(planned), "完成": len(done), "没做": len(missed),
               "顺延过": len(moved), "专注段": focus["sessions"],
               "专注分钟": focus["minutes"],
               "完成且有证据": len([d for d in done if not d.get("status_only")])}
    unknowns = []
    if not view.get("available"):
        unknowns.append("Cairn 任务读不到：" + str(view.get("reason")))
    if not _snapshots(getattr(svc, "data_dir", None)):
        unknowns.append("没有任务快照 → **顺延次数算不出来**"
                        "（跑 `integration snapshot-tasks`，每天一次）")
    if no_due:
        unknowns.append(f"{no_due} 条任务没有截止日期 → 归不进任何一天")
    if not focus["available"]:
        unknowns.append("Cairn 专注表读不到：" + str(focus.get("reason")))
    if not sleep["available"]:
        unknowns.append("睡眠：" + str(sleep.get("reason")))
    status_only = [d for d in done if d.get("status_only")]
    if status_only:
        unknowns.append(f"{len(status_only)} 条「完成」只凭状态、没有直接证据"
                        "（Evidence First：补 commit / 回执 / 文件证据，或标成 UNKNOWN）")
    return {"ok": bool(view.get("available")), "day": target, "planned": planned,
            "completed": done, "missed": missed, "postponed": moved[:10],
            "focus": focus, "sleep": sleep, "numbers": numbers, "unknowns": unknowns,
            "source": "Cairn 任务（现状）+ UOS 任务快照（历史）+ Cairn 专注 + UOS 睡眠"}


# ------------------------------------------------------------------ 今日
def today(svc, *, now: dt.datetime | None = None, limit: int = 5) -> dict:
    """今天该做什么 + **调整建议**（只建议；每条带理由，来源可查）。"""
    moment = now or _now()
    day = moment.date().isoformat()
    tomorrow = (moment.date() + dt.timedelta(days=1)).isoformat()
    view = _tasks(svc)
    items = view.get("items") or []
    due_today, overdue, soon = [], [], []
    for row in items:
        due = _day(row.get("due_at"))
        status = str(row.get("status") or "").lower()
        if status in ("done", "completed", "finished") or not due:
            continue
        entry = {"title": row.get("title"), "ref": row.get("external_id") or row.get("id"),
                 "due": due, "priority": row.get("priority")}
        if due == day:
            due_today.append(entry)
        elif due < day:
            overdue.append(entry)
        elif due <= tomorrow:
            soon.append(entry)
    overdue.sort(key=lambda r: r["due"])

    y = yesterday(svc, now=moment)
    suggestions = []
    if overdue:
        top = overdue[:3]
        suggestions.append({
            "kind": "处理逾期", "target": [t["title"] for t in top],
            "why": f"{len(overdue)} 条已经逾期，最早的是 {overdue[0]['due']}；"
                   f"今天先把最近的 1-3 条推进或明确改期",
            "how": "Cairn 里改期/降优先级（本系统**不代你改**：写回路径还没接，见 A14）",
            "approval": "yellow"})
    if y["postponed"]:
        worst = y["postponed"][0]
        suggestions.append({
            "kind": "别再顺延", "target": [worst["title"]],
            "why": f"「{worst['title']}」已经被顺延 {worst['times']} 次"
                   f"（{worst['from']} → {worst['to']}）—— 顺延次数是快照算出来的，不是估计",
            "how": "要么今天动它，要么把它拆小（写完成条件：`contract set`）",
            "approval": "yellow"})
    if y["sleep"]["available"] and y["sleep"].get("baseline_hours"):
        hours = y["sleep"]["last_night"]["hours"]
        if hours and hours < y["sleep"]["baseline_hours"] - 1:
            suggestions.append({
                "kind": "今天别排满", "target": ["上午的高耗任务"],
                "why": f"昨晚 {hours} h，低于 7 天基线 {y['sleep']['baseline_hours']} h",
                "how": "把最吃脑力的那件挪到你能睡够的第二天（睡眠侧建议见 `sleep plan`）",
                "approval": "yellow"})
    if not y["focus"]["sessions"]:
        suggestions.append({
            "kind": "今天至少一段专注", "target": ["任意一件今日到期"],
            "why": f"昨天 Cairn 里没有专注记录（专注段 0）",
            "how": "用 Cairn 的专注计时开一段；结束后 `focus capture` 会把这段时间的证据收集起来",
            "approval": "green"})
    return {"ok": bool(view.get("available")), "day": day, "due_today": due_today[:limit],
            "overdue": overdue[:limit], "soon": soon[:limit],
            "suggestions": suggestions[:4], "yesterday": y,
            "source": "Cairn 任务 + 昨天的对比结果 + UOS 睡眠基线"}


# ------------------------------------------------------------------ 报告
def brief(svc, *, now: dt.datetime | None = None) -> dict:
    """晨报正文（给工作流与今日页用）。"""
    moment = now or _now()
    y = yesterday(svc, now=moment)
    t = today(svc, now=moment)
    lines = [f"# 晨报 · {t['day']}", "",
             f"> 昨日（{y['day']}）实际：计划 {y['numbers']['计划']} · "
             f"完成 {y['numbers']['完成']} · 没做 {y['numbers']['没做']} · "
             f"顺延过 {y['numbers']['顺延过']} · 专注 {y['numbers']['专注段']} 段", ""]
    lines += ["## 一、昨天到底发生了什么（有依据的那部分）"]
    if y["completed"]:
        lines.append("**完成了**：")
        lines += [f"- {r['title']}" for r in y["completed"][:8]]
        with_ev = [r for r in y["completed"] if not r.get("status_only")]
        if len(with_ev) < len(y["completed"]):
            lines.append(f"（其中 {len(with_ev)}/{len(y['completed'])} 条有直接证据，"
                         f"其余只凭任务状态）")
    if y["missed"]:
        lines.append("**没完成的**：")
        lines += [f"- {r['title']}（{r['status']}，截止 {r['due']}）" for r in y["missed"][:8]]
    if not y["completed"] and not y["missed"]:
        lines.append("- 昨天**没有到期任务**（不是「全都做完了」，是当天没安排）")
    if y["postponed"]:
        lines += ["", "**被顺延过的**（从任务快照算出来的真·改期次数）："]
        lines += [f"- {r['title']}：{r['times']} 次（{r['from']} → {r['to']}）"
                  for r in y["postponed"][:6]]
    lines += ["", "## 二、今天"]
    if t["overdue"]:
        lines.append("**已逾期**：")
        lines += [f"- {r['title']}（{r['due']}）" for r in t["overdue"]]
    if t["due_today"]:
        lines.append("**今天到期**：")
        lines += [f"- {r['title']}" for r in t["due_today"]]
    if not t["overdue"] and not t["due_today"]:
        lines.append("- 今天没有到期任务")
    if t["suggestions"]:
        lines += ["", "## 三、调整建议（**只是建议**，我不会自己改你的日程）"]
        for row in t["suggestions"]:
            lines.append(f"- **{row['kind']}**：{'、'.join(row['target'])}")
            lines.append(f"    - 为什么：{row['why']}")
            lines.append(f"    - 怎么做：{row['how']}")
    if y["unknowns"]:
        lines += ["", "## 不知道的事"] + [f"- {u}" for u in y["unknowns"]]
    actions = [{"kind": s["kind"], "approval": s["approval"],
                "summary": f"{s['kind']}：{'、'.join(s['target'])}", "target": {},
                "executed": False} for s in t["suggestions"]]
    return {"markdown": "\n".join(lines), "data": {"yesterday": y, "today": t},
            "actions_proposed": actions,
            "reason": f"昨天 计划 {y['numbers']['计划']} / 完成 {y['numbers']['完成']}；"
                      f"今天到期 {len(t['due_today'])}，逾期 {len(t['overdue'])}"}
