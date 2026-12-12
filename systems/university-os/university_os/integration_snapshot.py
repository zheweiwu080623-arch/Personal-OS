"""任务快照 —— 让"顺延"这件事**将来**能算出来（研究线 ④ 的前置件）。

为什么需要它（实测结论）：Cairn 的任务表**没有字段级历史**，所以"同一条任务改了几次截止日期"
在那份 198 条任务的库里**根本算不出来**。回溯报告只能用代理指标（创建→截止跨度、挂了多久）。

办法很便宜：**每天一次快照**，把每个任务的 `(status, due_at, priority)` 追加一行。
两周之后，同一任务出现过的不同 `due_at` 个数 = 真的被顺延了几次。

三条纪律：
  1. **只读 Cairn**（走既有的只读接口，不碰它的库）；
  2. **只写 UOS 自己的数据**（`personal/store/task_snapshots.jsonl`，只追加）；
  3. **幂等**：同一天重复跑不产生重复行（按 (day, key) 去重）。
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json

from . import config
from .protocol import external_tasks
from .store import JsonlLog, now_iso

TZ = dt.timezone(dt.timedelta(hours=8))


def snapshot_path(data_dir=None):
    base = data_dir or config.data_dir()
    return base / "store" / "task_snapshots.jsonl"


def task_key(task) -> str:
    """稳定键：**优先用 Cairn 的真 id**（`/api/state` 带 id，实测 198/198）。

    为什么不能只用标题哈希（2026-10-12 实测踩到）：Cairn 里有**同名任务**
    （例如两条 "[学业] 每周节奏"，截止日期不同），标题哈希会把它们合并成一条，
    于是"顺延次数"会被算成假的。所以有 id 用 id，没有才退回首哈希。
    """
    if isinstance(task, dict):
        real = str(task.get("external_id") or task.get("id") or "")
        title = task.get("title") or ""
        if real:
            return f"cairn:{real}"
    else:
        title = str(task or "")
    return "cairn:" + hashlib.sha256(str(title).encode("utf-8")).hexdigest()[:12]


def snapshot_tasks(svc, *, data_dir=None, when: dt.datetime | None = None,
                   limit: int = 200) -> dict:
    """取一次快照。返回 {ok, day, seen, written, unchanged, source, reason?}。"""
    moment = when or dt.datetime.now(TZ)
    day = moment.astimezone(TZ).date().isoformat()
    view = external_tasks.cairn_tasks(svc, status="all", limit=limit)
    out = {"schema": "uos.task_snapshot.v1", "day": day, "at": moment.isoformat(),
           "source": view.get("source"), "seen": 0, "written": 0, "unchanged": 0,
           "ok": False}
    if not view.get("available"):
        out["reason"] = view.get("reason") or "Cairn 不可用"
        out["unknown"] = view.get("unknown")
        return out

    log = JsonlLog(snapshot_path(data_dir))
    existing = log.tail(10 ** 6)
    today_keys = {r.get("key") for r in existing if r.get("day") == day}
    # 同一任务今天的形态：用来判断"有没有变"（重复跑时能看出来）
    last_state: dict[str, tuple] = {}
    for rec in existing:
        last_state[rec.get("key")] = (rec.get("status"), rec.get("due_at"), rec.get("priority"))

    written = 0
    unchanged = 0
    for task in view.get("items") or []:
        title = task.get("title") or ""
        key = task_key(task)
        out["seen"] += 1
        if key in today_keys:
            unchanged += 1
            continue
        today_keys.add(key)        # 同一次运行里也要去重（同名不同 id 时用得上）
        row = {"day": day, "at": out["at"], "key": key, "title": title[:120],
               "status": task.get("status"), "due_at": task.get("due_at"),
               "priority": task.get("priority"), "source": "Cairn",
               "external_id": task.get("id") or "", "recorded_at": now_iso()}
        prev = last_state.get(key)
        row["changed"] = bool(prev) and prev != (row["status"], row["due_at"], row["priority"])
        log.append(row)
        written += 1
    out.update({"ok": True, "written": written, "unchanged": unchanged})
    return out


def postponements(data_dir=None) -> dict:
    """从快照里算"真·顺延"：同一任务出现过的不同 due_at 个数 − 1。"""
    log = JsonlLog(snapshot_path(data_dir))
    rows = log.tail(10 ** 6)
    per_key: dict[str, dict] = {}
    for rec in rows:
        key = rec.get("key")
        if not key:
            continue
        item = per_key.setdefault(key, {"title": rec.get("title"), "days": set(),
                                        "dues": [], "statuses": set()})
        item["days"].add(rec.get("day"))
        if rec.get("due_at"):
            item["dues"].append((rec.get("day"), rec.get("due_at")))
        if rec.get("status"):
            item["statuses"].add(rec.get("status"))
    out = []
    for key, item in per_key.items():
        distinct = []
        for _, due in sorted(item["dues"]):
            if not distinct or distinct[-1] != due:
                distinct.append(due)
        out.append({"key": key, "title": item["title"], "observed_days": len(item["days"]),
                    "due_changes": max(0, len(distinct) - 1), "due_timeline": distinct,
                    "statuses": sorted(item["statuses"])})
    out.sort(key=lambda r: -r["due_changes"])
    return {"schema": "uos.task_postponement.v1", "tasks": len(out),
            "with_changes": sum(1 for r in out if r["due_changes"] > 0),
            "rows": out,
            "note": ("顺延次数 = 观察到的不同 due_at 个数 − 1；"
                     "观察天数越多越准（每天跑一次快照）")}


def render(result: dict) -> str:
    if not result.get("ok"):
        return (f"任务快照：**没取到**（{result.get('reason')}）\n"
                f"→ {result.get('unknown') or '下次 Cairn 可用时再试'}")
    return (f"任务快照（{result['day']}）：看到 {result['seen']} 条 · "
            f"新写入 {result['written']} · 今天已记过 {result['unchanged']}\n"
            f"（文件：{snapshot_path()}，只追加）")
