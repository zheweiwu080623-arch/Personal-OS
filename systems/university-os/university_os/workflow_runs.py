"""Workflow Run 记录 —— 每次工作流跑过都必须留下的一条账（蓝图 §3 / Prompt 0 §三）。

为什么要有它：没有这条账，"昨天 07:00 那轮到底跑没跑、跑了多久、失败在哪"就只能靠猜；
而且没有幂等键，定时器抖一下就会重复发通知、重复写证据。

设计取舍：**只追加**（与事件日志同一个哲学）。一次运行写两条：

    {"kind": "start",  "run_id": ..., "workflow_name": ..., "idempotency_key": ...}
    {"kind": "finish", "run_id": ..., "status": "...", "report_path": ..., ...}

读的时候按 `run_id` 合并（后写的覆盖先写的）—— 于是既能查"最新状态"，
又能查"它重启过几次"（`attempts`）。字段与蓝图 §3 的十七项一一对应。
"""
from __future__ import annotations

import datetime as dt

from . import config
from .store import JsonlLog, now_iso, uid

# 蓝图 §3 要求的字段（少一个都算不完整）
RUN_FIELDS = (
    "job_id", "workflow_name", "scheduled_at", "started_at", "finished_at",
    "input_snapshot", "sources_checked", "data_freshness", "agent_runtime",
    "tools_called", "actions_proposed", "evidence_created", "report_path",
    "status", "error", "retry_count", "approval_state",
)

STATUSES = ("running", "done", "failed", "skipped", "partial", "blocked", "timeout")


def idempotency_key(workflow_name: str, scheduled_at: str) -> str:
    return f"{workflow_name}@{scheduled_at}"


class WorkflowRunStore:
    def __init__(self, data_dir=None):
        base = data_dir or config.data_dir()
        self.log = JsonlLog(base / "store" / "workflow_runs.jsonl")

    # ---- 写 ----
    def start(self, workflow_name: str, *, scheduled_at: str, trigger: str = "manual",
              input_snapshot: dict | None = None, agent_runtime: dict | None = None,
              timeout_sec: int = 900,
              idempotency_key_override: str = "", job_id: str = "",
              session_id: str = "", attempt_id: str = "") -> dict:
        rec = {
            "kind": "start",
            "job_id": job_id or uid("wfrun"),
            "workflow_name": workflow_name,
            "trigger": trigger,
            "scheduled_at": scheduled_at,
            "started_at": now_iso(),
            "input_snapshot": input_snapshot or {},
            "agent_runtime": agent_runtime or {"kind": "deterministic", "name": "uos-core"},
            "timeout_sec": int(timeout_sec),
            "idempotency_key": (idempotency_key_override
                                or idempotency_key(workflow_name, scheduled_at)),
            "status": "running",
            "retry_count": 0,
            "approval_state": "none",
            "session_id": session_id,
            "attempt_id": attempt_id,
        }
        self.log.append(rec)
        return rec

    def finish(self, job_id: str, *, status: str, report_path: str = "",
               sources_checked=None, data_freshness=None, tools_called=None,
               actions_proposed=None, evidence_created=None, error: str = "",
               retry_count: int | None = None, approval_state: str = "none",
               note: str = "") -> dict:
        if status not in STATUSES:
            raise ValueError(f"未知状态：{status}（允许：{', '.join(STATUSES)}）")
        rec = {
            "kind": "finish", "job_id": job_id, "finished_at": now_iso(), "status": status,
            "report_path": report_path or "", "error": error or "",
            "sources_checked": list(sources_checked or []),
            "data_freshness": data_freshness or {},
            "tools_called": list(tools_called or []),
            "actions_proposed": list(actions_proposed or []),
            "evidence_created": list(evidence_created or []),
            "approval_state": approval_state,
        }
        if retry_count is not None:
            rec["retry_count"] = int(retry_count)
        if note:
            rec["note"] = note
        self.log.append(rec)
        return rec

    # ---- 读 ----
    def merged(self) -> list[dict]:
        """按 job_id 合并 start/finish，按 scheduled_at 倒序。"""
        runs: dict[str, dict] = {}
        for rec in self.log.tail(10 ** 6):
            job = rec.get("job_id")
            if not job:
                continue
            if rec.get("kind") == "start":
                item = runs.setdefault(job, {})
                item.update({k: rec.get(k) for k in
                             ("job_id", "workflow_name", "trigger", "scheduled_at",
                              "started_at", "input_snapshot", "agent_runtime",
                              "timeout_sec", "idempotency_key")})
                item["attempts"] = int(item.get("attempts") or 0) + 1
                item.setdefault("status", "running")
            elif rec.get("kind") == "finish":
                item = runs.setdefault(job, {"job_id": job})
                item.update({k: rec.get(k) for k in rec if k != "kind"})
                item["attempts"] = int(item.get("attempts") or 1)
        out = list(runs.values())
        for item in out:
            item.setdefault("status", "running")
            for key in RUN_FIELDS:
                if key in ("input_snapshot", "data_freshness", "agent_runtime"):
                    item.setdefault(key, {})
                elif key == "retry_count":
                    item.setdefault(key, 0)
                else:
                    item.setdefault(key, "")
        out.sort(key=lambda r: str(r.get("scheduled_at") or ""), reverse=True)
        return out

    def by_key(self, key: str) -> dict | None:
        for run in self.merged():
            if run.get("idempotency_key") == key:
                return run
        return None

    def by_job_id(self, job_id: str) -> dict | None:
        return next((r for r in self.merged() if r.get("job_id") == job_id), None)

    def tail(self, n: int = 10) -> list[dict]:
        return self.merged()[: max(1, int(n))]

    def stats(self) -> dict:
        runs = self.merged()
        by_status: dict[str, int] = {}
        for r in runs:
            by_status[str(r.get("status"))] = by_status.get(str(r.get("status")), 0) + 1
        return {"count": len(runs), "by_status": by_status,
                "by_workflow": {w: sum(1 for r in runs if r.get("workflow_name") == w)
                                for w in {r.get("workflow_name") for r in runs}}}

    def render(self, run: dict) -> str:
        lines = [f"# Workflow Run {run.get('job_id')}",
                 f"- 工作流：{run.get('workflow_name')}　触发：{run.get('trigger')}",
                 f"- 计划时间：{run.get('scheduled_at')}　开始：{run.get('started_at')}"
                 f"　结束：{run.get('finished_at') or '（还在跑）'}",
                 f"- 状态：**{run.get('status')}**"
                 + (f"　错误：{run['error']}" if run.get("error") else ""),
                 f"- 幂等键：{run.get('idempotency_key')}（重试 {run.get('retry_count')} 次，"
                 f"记录 {run.get('attempts')} 段）"]
        if run.get("note"):
            lines.insert(1, f"（{run['note']}）")
        if run.get("report_path"):
            lines.append(f"- 报告：{run['report_path']}")
        if run.get("sources_checked"):
            lines.append("- 查过的来源：" + "、".join(
                f"{s.get('source')}({s.get('status')})" for s in run["sources_checked"]))
        fr = run.get("data_freshness") or {}
        if fr:
            lines.append(f"- 数据新鲜度：{fr.get('state')}"
                         + (f"（旧：{'、'.join(fr.get('stale_sources') or [])}）"
                            if fr.get("stale_sources") else ""))
        if run.get("tools_called"):
            lines.append("- 调用的工具：" + "、".join(run["tools_called"]))
        if run.get("evidence_created"):
            lines.append("- 产生的证据：" + "、".join(run["evidence_created"]))
        if run.get("agent_runtime"):
            lines.append(f"- Agent：{run['agent_runtime'].get('kind')}"
                         f"（{run['agent_runtime'].get('name')}）")
        return "\n".join(lines)
