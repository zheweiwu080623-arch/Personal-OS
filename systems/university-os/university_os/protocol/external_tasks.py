"""外部任务（当前只有 Cairn）的**只读**视图 —— Phase 9 §六。

为什么需要它：用户真正的待办大多在 Cairn 里，而 University OS 自己的任务存储是空的。
如果 Agent 只看本地存储，就会得出"没有待办"的错误结论。

所以这里提供一层只读快照：
  * 保留 `source=Cairn`、外部标识、查询时间与新鲜度；
  * **绝不**把 Cairn 任务复制成本地任务（那是两份真相，迟早打架）；
  * 查不到就明说"查不到"，而不是报"没有任务"。

Cairn `/api/mcp/tasks` now returns stable task ids. Older Cairn versions may still
lack ids; only then does the adapter use a title hash and labels that fallback.
"""
from __future__ import annotations

import datetime as dt
import hashlib

# 哪些意图/说法需要去翻外部任务（用于 Context Packet，避免每次请求都打一次网络）
TASK_HINTS = ("待办", "任务", "todolist", "to-do", "todo", "ddl", "截止", "deadline",
              "作业", "安排", "日程", "今天该", "这周该", "优先级", "计划")
TASK_INTENTS = frozenset({"morning", "weekly", "plan", "review", "decision", "opportunity"})

ID_BASIS = "cairn-task-id（取自 /api/mcp/tasks；P0 后该接口带数据库真 id）"
FALLBACK_ID_BASIS = "title-hash（退路：接口没给 id 时用标题派生，注意同名任务会撞）"


def needs_task_lookup(request: str, intent: str = "") -> bool:
    """这次请求要不要去问外部任务？"""
    if intent in TASK_INTENTS:
        return True
    low = str(request or "").lower()
    return any(hint in low for hint in TASK_HINTS)


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def _item(raw: dict) -> dict:
    title = str(raw.get("title") or "")
    digest = hashlib.sha256(title.encode("utf-8")).hexdigest()[:12]
    # 有真 id 就用真 id（2026-10-12 实测 /api/state 有 198/198 个 id）；
    # 没有才退回标题哈希 —— 并把这个事实写在 id_basis 里，别让人以为它稳定。
    real_id = str(raw.get("id") or "")
    return {"id": f"cairn:{real_id}" if real_id else f"cairn:{digest}",
            "external_id": real_id,
            "external": True, "source": "Cairn", "title": title,
            "status": raw.get("status"), "priority": raw.get("priority"),
            "due_at": raw.get("due_at"), "countdown": raw.get("countdown"),
            "level": raw.get("level"),
            "created_at": _iso_time(raw.get("created_at")),
            "updated_at": _iso_time(raw.get("updated_at")),
            "note": (str(raw.get("note"))[:200] if raw.get("note") else None)}


def _iso_time(value) -> str:
    """Cairn stores timestamps as epoch milliseconds; expose a stable ISO time."""
    if value in (None, ""):
        return ""
    text = str(value)
    if text.isdigit():
        stamp = int(text)
        if stamp > 10 ** 11:
            stamp = stamp / 1000.0
        return dt.datetime.fromtimestamp(stamp, dt.timezone.utc).replace(
            microsecond=0).isoformat()
    return text


_DONE_WORDS = ("done", "completed", "complete", "finished", "archived")


def _match_status(row: dict, status: str) -> bool:
    """Cairn 用 `todo` / `done`；调用方说的是 open / done / all —— 这里把它们对上。

    不要把 "open" 当成字面值去比（真实数据里没有 status="open" 的任务，那样会全部漏掉）。
    """
    want = str(status or "open").lower()
    got = str(row.get("status") or "").lower()
    if want in ("all", ""):
        return True
    if want in ("open", "todo", "pending", "doing"):
        return got not in _DONE_WORDS
    if want in ("done", "completed"):
        return got in _DONE_WORDS
    return got == want


def cairn_tasks(svc, *, status: str = "open", q: str = "", limit: int = 30) -> dict:
    """取 Cairn 任务的只读快照。**永不抛异常** —— 失败也要变成可读的状态。"""
    now = _now()
    cairn = getattr(svc, "cairn", None)
    base = {"source": "Cairn", "queried_at": now, "items": [], "count": None,
            "total_count": None, "returned_count": 0, "page_size": max(1, int(limit)),
            "truncated": False,
            "id_basis": ID_BASIS,
            "note": "只读快照：这些任务不在 University OS 的任务存储里，也不由它修改"}
    if cairn is None:
        return {**base, "available": False, "freshness": "unavailable",
                "reason": "本进程没有接 Cairn 适配器（离线运行或未配置）",
                "unknown": "Cairn 没接上：无法确认待办 —— 这**不等于**「没有任务」"}
    res = None
    try:
        task_api = getattr(cairn, "tasks", None)
        if callable(task_api):
            res = task_api(status=status, q=q, limit=limit)
        else:
            # Compatibility with older adapters/fakes that only expose the
            # unfiltered /api/state snapshot.
            full = getattr(cairn, "tasks_full", None)
            if not callable(full):
                return {**base, "available": False, "freshness": "unavailable",
                        "reason": "Cairn 适配器没有任务查询入口",
                        "unknown": "Cairn 任务接口未实现：待办情况未知 —— 这不等于「没有任务」"}
            full_res = full(limit=max(limit, 500))
            if not full_res.get("ok"):
                return {**base, "available": False, "freshness": "offline",
                        "reason": str(full_res.get("error") or "Cairn 不可用"),
                        "unknown": "Cairn 不可用：待办情况未知 —— 这不等于「没有任务」"}
            full_data = full_res.get("data") or {}
            raw = full_data.get("tasks") or []
            wanted = [dict(i) for i in raw if isinstance(i, dict) and _match_status(i, status)]
            if q:
                needle = str(q).lower()
                wanted = [i for i in wanted
                          if needle in str(i.get("title") or "").lower()]
            page = wanted[:max(1, int(limit))]
            return {
                **base, "available": True, "freshness": "live",
                "as_of": full_data.get("at"), "count": len(wanted),
                "total_count": len(wanted), "returned_count": len(page),
                "shown": len(page), "page_size": max(1, int(limit)),
                "truncated": bool(full_data.get("truncated")) or len(wanted) > len(page),
                "items": [_item(t) for t in page],
                "status_filter": status, "query": q,
                "id_basis": ID_BASIS if page and all(t.get("id") for t in page)
                else FALLBACK_ID_BASIS,
            }
    except Exception as exc:                                          # noqa: BLE001
        return {**base, "available": False, "freshness": "error",
                "reason": f"{type(exc).__name__}: {exc}",
                "unknown": "查询 Cairn 出错：待办情况未知 —— 这不等于「没有任务」"}
    if not res.get("ok"):
        return {**base, "available": False, "freshness": "offline",
                "reason": str(res.get("error") or "Cairn 不可用"),
                "unknown": "Cairn 不可用：待办情况未知 —— 这不等于「没有任务」"}
    data = res.get("data") or {}
    raw_items = data.get("tasks") if isinstance(data.get("tasks"), list) else \
        (data.get("items") if isinstance(data.get("items"), list) else [])
    items = [_item(t) for t in raw_items if isinstance(t, dict)]
    total = data.get("total_count", data.get("count"))
    returned = data.get("returned_count", len(items))
    page_size = data.get("page_size", limit)
    if total is None:
        # A legacy producer has no truncation metadata. Do not claim that the
        # returned array is the total; mark it unknown instead.
        total = None
    truncated = bool(data.get("truncated")) or (
        isinstance(total, int) and returned < total)
    id_basis = ID_BASIS if not raw_items or all(
        i.get("id") for i in raw_items) else FALLBACK_ID_BASIS
    return {**base, "available": True, "freshness": "live",
            "as_of": data.get("at"),
            # `count` stays the total for existing consumers; the three explicit
            # fields below are the only lossless pagination contract.
            "count": total,
            "total_count": total,
            "returned_count": returned,
            "shown": len(items),
            "page_size": page_size,
            "truncated": truncated,
            "items": items,
            "status_filter": status, "query": q, "id_basis": id_basis}


def render(view: dict) -> str:
    if not view.get("available"):
        return f"Cairn 任务：**不可用**（{view.get('reason')}）—— {view.get('unknown')}"
    total = view.get("total_count")
    shown = view.get("shown")
    total_text = f"{total} 条" if isinstance(total, int) else "总数未知"
    lines = [f"Cairn 任务（{total_text}，显示 {shown} 条，"
             f"查询于 {view.get('queried_at')}）"]
    for it in view.get("items") or []:
        due = f"　截止 {it['due_at']}" if it.get("due_at") else ""
        cnt = f"（{it['countdown']}）" if it.get("countdown") else ""
        lines.append(f"- {it['title']}{due}{cnt}")
    return "\n".join(lines)
