"""Remote Execution via Pigeon（构建指令 §5）。

    University OS → Agent → Pigeon → Tablet → Action → Result → Evidence → University OS

三条边界：
  1. **Pigeon 不保存个人状态**：它只是通信 / 执行通道，往返的是任务与结果，不是状态；
  2. **发给设备属于 RED**：`PigeonAdapter.send_plan()` 只返回"本来会发什么"，
     真正发送要人批准（沿用 Phase 1 的决定）；
  3. **结果回来就是证据**：设备执行完的结果不直接改状态，而是一条
     `remote_result` 证据（family=0）—— 能不能算完成仍由判据决定。

`execute()` 支持两种模式：
  * `dry_run=True`（默认）：只产出计划与远端"会做什么"，不写任何证据；
  * `dry_run=False`：模拟设备执行并回传结果 → 落一条证据 + 一条 job 记录。
"""
from __future__ import annotations

from .. import config
from ..store import Collection, now_iso, uid

JOB_OK = "ok"
JOB_BLOCKED = "blocked"
JOB_DENIED = "denied"


class RemoteExecutor:
    def __init__(self, svc):
        self.svc = svc
        base = getattr(svc, "data_dir", None) or config.data_dir()
        self.jobs = Collection(base / "store" / "remote_jobs.json")

    def execute(self, device_id: str, action: str, params: dict | None = None, *,
                dry_run: bool = True, approved: bool = False, agent: str = "codex") -> dict:
        devices = getattr(self.svc, "devices", None)
        ok, why = True, ""
        if devices is not None:
            ok, why = devices.is_allowed(device_id, action="execute")
        if not ok:
            self.svc.events.append(source=f"device:{device_id}", event_type="remote_denied",
                                   payload={"action": action, "reason": why})
            return {"ok": False, "status": JOB_DENIED, "reason": why}

        job = {"id": uid("job"), "device": device_id, "action": action,
               "params": dict(params or {}), "agent": agent, "created_at": now_iso(),
               "dry_run": bool(dry_run), "approved": bool(approved), "status": "planned"}

        # 1) 通过 Pigeon 把指令发出去 —— 它只出计划（发送是 RED，需要人批准）
        pigeon = getattr(self.svc, "pigeon", None)
        plan = None
        if pigeon is not None:
            plan = pigeon.send_plan(to="<device channel>", subject=f"[uos job] {action}",
                                    body=str(job["params"]))
            job["pigeon_plan"] = plan

        if dry_run:
            job["status"] = "planned"
            job["would_execute"] = {"device": device_id, "action": action,
                                    "params": job["params"]}
            self.jobs.put(job)
            return {"ok": True, "status": "planned", "job": job, "plan": plan,
                    "note": "演练：没有发送、没有执行、没有产生证据"}

        if not approved:
            job["status"] = JOB_BLOCKED
            job["reason"] = "发送到设备属于 RED：需要用户批准（approved=True）"
            self.jobs.put(job)
            self.svc.events.append(source=f"device:{device_id}", event_type="remote_blocked",
                                   payload={"action": action, "job": job["id"]})
            return {"ok": False, "status": JOB_BLOCKED, "job": job,
                    "note": job["reason"]}

        # 2) 设备执行 → 结果回传
        result = self._run_on_device(device_id, action, job["params"])
        job["status"] = JOB_OK
        job["executed_at"] = now_iso()
        job["result"] = result
        self.jobs.put(job)

        # 3) 结果 → 证据（**不直接改状态**）
        evidence = self.svc.evidence.add_agent_action(
            action=f"remote:{action}", target=f"{device_id}",
            result=str(result.get("summary") or result.get("status") or "done"),
            agent=agent, session_id="", related=result.get("related") or {})
        self.svc.evidence.col.put({**evidence, "event": "remote_result",
                                  "subject": f"remote:{device_id}:{action}",
                                  "data": {"device": device_id, "action": action,
                                           "result": result.get("summary") or "",
                                           "job": job["id"]}})
        self.svc.events.append(source=f"device:{device_id}", event_type="remote_executed",
                               payload={"job": job["id"], "action": action,
                                        "result": result.get("status")},
                               evidence_id=evidence["id"])
        return {"ok": True, "status": JOB_OK, "job": job, "result": result,
                "evidence": evidence["id"], "plan": plan,
                "note": "结果已作为证据入库；它是否让某个任务算完成，由该任务的判据决定"}

    def _run_on_device(self, device_id: str, action: str, params: dict) -> dict:
        """**模拟**设备执行。真实设备要自己实现这一步（平板侧 App / 脚本）。

        这里只做两件可验证的事：报告"执行了"，以及把动作挂到可能的 task 上。
        """
        return {"status": "done", "device": device_id, "action": action,
                "summary": f"{device_id} 执行 {action} 完成（模拟）",
                "related": {"task": params.get("task_id") or ""}}

    def jobs_of(self, device_id: str = "") -> list[dict]:
        recs = self.jobs.all()
        return [r for r in recs if not device_id or r.get("device") == device_id]

