"""Cairn 适配器（只读）。

Cairn = capability / tool / modular integration layer。
我们只用它的**只读**接口：健康、今日、任务、优先级、能力清单。
任何写操作（发通知 / 推手机 / 写文件）都不在这里发生 —— 它们要么走权限层，
要么由 Cairn 自己的人在回路里确认。
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.error
import urllib.request

from .. import config


class CairnAdapter:
    def __init__(self, base_url: str | None = None, timeout: float = 4.0):
        self.base_url = (base_url or config.CAIRN_URL).rstrip("/")
        self.timeout = timeout

    # ---- 低层 ----
    def _get(self, path: str) -> dict:
        url = f"{self.base_url}{path}"
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return json.loads(resp.read().decode("utf-8", "replace"))

    # ---- 对上层暴露的 5 个动作（全部只读） ----
    def health(self) -> dict:
        try:
            data = self._get("/api/health")
            return {"ok": True, "pid": data.get("pid"), "node": data.get("node"),
                    "counts": data.get("counts")}
        except (urllib.error.URLError, OSError, TimeoutError, json.JSONDecodeError) as exc:
            return {"ok": False, "error": f"Cairn 没在跑或接口不通：{exc}"}

    def today(self) -> dict:
        try:
            data = self._get("/api/mcp/today")
            return {"ok": True, "date": data.get("date"), "semester_week": data.get("semester_week"),
                    "events": data.get("events") or [], "due_today": data.get("due_today") or []}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def tasks(self, status: str = "open", q: str = "", limit: int = 30) -> dict:
        try:
            query = urllib.parse.urlencode({
                "status": status, "q": q, "limit": max(1, int(limit)),
            })
            path = f"/api/mcp/tasks?{query}"
            return {"ok": True, "data": self._get(path)}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def tasks_full(self, limit: int = 300) -> dict:
        """Read all visible task rows from `/api/state` with stable database ids.

        The bounded response explicitly distinguishes the source total from the
        number copied into this call so callers cannot mistake a page for the
        whole task set.
        """
        try:
            data = self._get("/api/state")
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        tasks = data.get("tasks") if isinstance(data, dict) else None
        if not isinstance(tasks, list):
            return {"ok": False, "error": "/api/state 里没有 tasks 列表"}
        page_size = max(1, int(limit))
        out = []
        for t in tasks[:page_size]:
            if not isinstance(t, dict):
                continue
            out.append({"id": t.get("id") or "", "title": t.get("title") or "",
                        "status": t.get("status"), "due_at": t.get("due_at"),
                        "priority": t.get("priority"), "tags": t.get("tags") or "",
                        "source": t.get("source") or "", "note": t.get("notes"),
                        "created_at": t.get("created_at"), "updated_at": t.get("updated_at")})
        return {"ok": True, "data": {
            "schema": "cairn.state.tasks.v1",
            "total_count": len(tasks),
            "returned_count": len(out),
            "page_size": page_size,
            "truncated": len(tasks) > len(out),
            "count": len(tasks),
            "tasks": out,
        }}

    def focus_sessions(self, limit: int = 100) -> dict:
        """`/api/state` 里的专注（番茄）记录 —— 只有这一个来源，**不自己造计时器**。

        2026-10-12 实测：该表当前是空的（0 条），所以复盘会如实地"没有记录"。
        """
        try:
            data = self._get("/api/state")
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        rows = data.get("focus") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            return {"ok": False, "error": "/api/state 里没有 focus 列表"}
        out = []
        for row in rows[: max(1, int(limit))]:
            if not isinstance(row, dict):
                continue
            out.append({"id": row.get("id") or "", "label": row.get("label") or "",
                        "started_at": row.get("started_at"), "ended_at": row.get("ended_at"),
                        "minutes": row.get("minutes"), "created_at": row.get("created_at"),
                        # 只传来源里**显式存在**的任务引用；没有就留空，绝不按标题猜。
                        "task_ref": (row.get("task_ref") or row.get("linked_task_ref")
                                     or row.get("task_id") or "")})
        out.sort(key=lambda r: str(r.get("started_at") or ""))
        return {"ok": True, "data": {"schema": "cairn.state.focus.v1", "count": len(out),
                                     "sessions": out}}

    def priority(self, top: int = 10) -> dict:
        try:
            return {"ok": True, "data": self._get(f"/api/mcp/priority?top={top}")}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def capabilities(self) -> dict:
        try:
            data = self._get("/api/capabilities/model-tools")
            tools = data.get("tools") or data.get("capabilities") or []
            return {"ok": True, "count": len(tools),
                    "tools": [{"id": t.get("id") or t.get("name"),
                               "description": t.get("description", ""),
                               "write": "⚠️" in t.get("description", "")} for t in tools]}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def profile(self) -> dict:
        """个人画像（keywords / 课程代码 / 是否启用）——`/api/profile`。"""
        try:
            data = self._get("/api/profile")
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        prof = data.get("profile") if isinstance(data, dict) else None
        prof = prof if isinstance(prof, dict) else {}
        return {"ok": True,
                "data": {"schema": "cairn.profile.v1",
                         "enabled": bool(prof.get("enabled")),
                         "keywords": prof.get("keywords") or [],
                         "course_codes": (prof.get("courseCodes")
                                          or prof.get("course_codes") or [])}}

    def sources(self) -> dict:
        """数据源状态：连接器清单 + Canvas 巡检。两个只读接口。"""
        try:
            connectors = self._get("/api/connectors")
            watch = self._get("/api/canvas-watch")
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        rows = connectors.get("connectors") if isinstance(connectors, dict) else None
        if not isinstance(rows, list):
            rows = []
        watch = watch if isinstance(watch, dict) else {}
        return {"ok": True,
                "data": {"schema": "cairn.sources.status.v1",
                         "connectors": [
                             {"id": c.get("id"), "name": c.get("name")}
                             for c in rows if isinstance(c, dict)],
                         "canvas_watch": {
                             "enabled": bool(watch.get("enabled")),
                             "last_error": watch.get("last_error")}}}

    def connector_rows(self, connector_id: str) -> dict:
        """Read one registered connector instance (credentials stay at Cairn)."""
        encoded = urllib.parse.quote(str(connector_id or ""), safe="")
        try:
            data = self._get(f"/api/connectors/{encoded}")
            return {
                "ok": True,
                "source": data.get("source") or connector_id,
                "type": data.get("type") or "",
                "status": data.get("status") or "",
                "last_sync": data.get("last_sync"),
                "data": data.get("data") or [],
            }
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": str(exc)}

