"""Goal / Project / Task —— 三者必须分开。

  Goal    「为什么做？」      —— 一个方向性的、可以不设截止的意图
  Project 「持续推进什么？」  —— 一段时间内的持续投入，挂在某个 Goal 下
  Task    「下一步具体做什么？」—— 可完成、可有截止时间的最小动作

关系：Goal → Project → Task，并且
  Task 完成     → 更新 State
  Project 推进  → 生成 Memory
  Outcome 记录  → 更新 Goal progress（用证据，不用感觉）
"""
from __future__ import annotations

from . import config
from .store import Collection, now_iso, uid

STATUSES = ["active", "paused", "done", "dropped"]


class Planning:
    def __init__(self, data_dir=None):
        base = data_dir or config.data_dir()
        self._cols = {name: Collection(base / "store" / f"{name}.json")
                      for name in ("goals", "projects", "tasks", "opportunities")}

    def col(self, name: str) -> Collection:
        return self._cols[name]

    # ---- Goal ----
    def add_goal(self, title: str, *, why: str = "", horizon: str = "", source: str = "user") -> dict:
        rec = {"id": uid("goal"), "kind": "goal", "title": title, "why": why, "horizon": horizon,
               "progress": [], "status": "active", "source": source,
               "created_at": now_iso(), "updated_at": now_iso()}
        return self._cols["goals"].put(rec)

    def record_outcome(self, goal_id: str, evidence: str, *, at: str | None = None) -> dict | None:
        g = self._cols["goals"].get(goal_id)
        if not g:
            return None
        g.setdefault("progress", []).append({"at": at or now_iso(), "evidence": evidence})
        g["updated_at"] = now_iso()
        return self._cols["goals"].put(g)

    # ---- Project ----
    def add_project(self, title: str, *, goal_id: str = "", domain: str = "projects",
                    status: str = "active", source: str = "user") -> dict:
        rec = {"id": uid("proj"), "kind": "project", "title": title, "goal_id": goal_id,
               "domain": domain, "status": status, "updates": [], "source": source,
               "created_at": now_iso(), "updated_at": now_iso()}
        return self._cols["projects"].put(rec)

    def log_project_update(self, project_id: str, text: str, *, memory=None) -> dict | None:
        p = self._cols["projects"].get(project_id)
        if not p:
            return None
        p.setdefault("updates", []).append({"at": now_iso(), "text": text})
        p["updated_at"] = now_iso()
        self._cols["projects"].put(p)
        if memory is not None:
            memory.create("episodic", f"[{p['title']}] {text}", mtype="project-update",
                          source="user", relevance=0.6, key=f"project:{project_id}")
        return p

    # ---- Task ----
    def add_task(self, title: str, *, project_id: str = "", due_at: str = "",
                 priority: int = 3, source: str = "user", tags: list[str] | None = None) -> dict:
        rec = {"id": uid("task"), "kind": "task", "title": title, "project_id": project_id,
               "due_at": due_at, "priority": priority, "status": "open", "source": source,
               "tags": list(tags or []), "created_at": now_iso(), "updated_at": now_iso()}
        return self._cols["tasks"].put(rec)

    def complete_task(self, task_id: str) -> dict | None:
        t = self._cols["tasks"].get(task_id)
        if not t:
            return None
        t["status"] = "done"
        t["completed_at"] = now_iso()
        t["updated_at"] = now_iso()
        return self._cols["tasks"].put(t)

    def open_tasks(self) -> list[dict]:
        return [t for t in self._cols["tasks"].all() if t.get("status") == "open"]

    def set_status(self, kind: str, item_id: str, status: str) -> dict | None:
        col = self._cols[kind]
        rec = col.get(item_id)
        if not rec:
            return None
        rec["status"] = status
        rec["updated_at"] = now_iso()
        return col.put(rec)

    # ---- 一致性 ----
    def duplicates(self) -> list[list[dict]]:
        """同 title 的开放任务 —— 用于 Red Team 查"重复任务"。"""
        seen: dict[str, list[dict]] = {}
        for t in self.open_tasks():
            seen.setdefault(t["title"].strip().lower(), []).append(t)
        return [v for v in seen.values() if len(v) > 1]

    def export(self) -> dict:
        return {name: col.all() for name, col in self._cols.items()}

