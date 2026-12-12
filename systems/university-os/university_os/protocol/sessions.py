"""Agent Session —— 回答"Agent 刚才到底做了什么"（构建指令 §14）。

一次会话记下：
    session_id / request / context_used / sources_synced / tools_used /
    actions / evidence_created / decisions / memory_candidates / result

它是**审计的"面向 Agent"的视图**：审计日志回答"系统做了什么"，
会话回答"这一次请求，Agent 看了什么、做了什么、留了什么证据"。
"""
from __future__ import annotations

from .. import config
from ..store import Collection, now_iso, uid

_LIST_FIELDS = ("tools_used", "actions", "evidence_created", "decisions",
                "memory_candidates", "sources_synced", "steps", "unresolved")

# 会话状态：open 是"记到一半"，其余三种都是**明确结束**。
SESSION_STATUSES = ("open", "done", "failed", "aborted")


class SessionStore:
    def __init__(self, data_dir=None):
        base = data_dir or config.data_dir()
        self.col = Collection(base / "store" / "agent_sessions.json")

    def start(self, request: str, *, agent: str = "codex", intent: str = "",
              session_id: str = "") -> dict:
        if session_id:
            existing = self.get(session_id)
            if existing:
                # A retry belongs to the same logical session. Reopen it for
                # the next attempt while retaining tools/evidence/history.
                existing["status"] = "open"
                existing["finished_at"] = None
                existing["request"] = request
                existing["intent"] = intent or existing.get("intent") or ""
                return self.col.put(existing)
        rec = {
            "id": session_id or uid("sess"),
            "agent": agent,
            "request": request,
            "intent": intent,
            "started_at": now_iso(),
            "finished_at": None,
            "status": "open",
            "context_used": {"ids": [], "count": 0, "budget": 0},
            "sources_synced": [],
            "tools_used": [],
            "actions": [],
            "evidence_created": [],
            "decisions": [],
            "memory_candidates": [],
            "state_changed": [],
            "unresolved": [],
            "result": "",
            "steps": [],
        }
        return self.col.put(rec)

    def get(self, session_id: str) -> dict | None:
        return self.col.get(session_id)

    def all(self) -> list[dict]:
        return self.col.all()

    def _update(self, session_id: str, **changes) -> dict | None:
        rec = self.col.get(session_id)
        if not rec:
            return None
        for key, value in changes.items():
            if key in _LIST_FIELDS and isinstance(value, list):
                rec.setdefault(key, []).extend(value)
            elif isinstance(value, dict) and isinstance(rec.get(key), dict):
                rec[key].update(value)
            else:
                rec[key] = value
        self.col.put(rec)
        return rec

    def record_context(self, session_id: str, ids: list[str], *, budget: int = 0) -> dict | None:
        return self._update(session_id,
                            context_used={"ids": list(ids), "count": len(ids), "budget": budget})

    def set_intent(self, session_id: str, intent: str) -> dict | None:
        return self._update(session_id, intent=intent)

    def record_sync(self, session_id: str, sources: list[str]) -> dict | None:
        return self._update(session_id, sources_synced=list(sources))

    def record_tool(self, session_id: str, tool: str, *, ok: bool = True,
                    summary: str = "") -> dict | None:
        return self._update(session_id,
                            tools_used=[{"tool": tool, "ok": bool(ok),
                                         "summary": summary, "at": now_iso()}])

    def record_action(self, session_id: str, action: str, *, target: str = "",
                      result: str = "", evidence_id: str = "") -> dict | None:
        return self._update(session_id,
                            actions=[{"at": now_iso(), "action": action, "target": target,
                                      "result": result, "evidence": evidence_id}])

    def record_evidence(self, session_id: str, ids: list[str]) -> dict | None:
        return self._update(session_id, evidence_created=[i for i in ids if i])

    def record_decision(self, session_id: str, decision: str) -> dict | None:
        return self._update(session_id, decisions=[{"at": now_iso(), "decision": decision}])

    def record_memory_candidates(self, session_id: str, ids: list[str]) -> dict | None:
        return self._update(session_id, memory_candidates=[i for i in ids if i])

    def record_unresolved(self, session_id: str, items: list[str]) -> dict | None:
        """记下这次没解决的问题（缺的信息、要人裁的冲突…）—— 回放时能看到。"""
        return self._update(session_id, unresolved=[str(i) for i in items if str(i).strip()])

    def record_step(self, session_id: str, step: int, name: str, detail: str,
                    *, ok: bool = True, skipped: bool = False) -> dict | None:
        return self._update(session_id, steps=[{"step": step, "name": name, "detail": detail,
                                                "ok": bool(ok), "skipped": bool(skipped)}])

    def finish(self, session_id: str, result: str, *, status: str = "done",
               state_changed: list[str] | None = None) -> dict | None:
        if status not in SESSION_STATUSES:
            raise ValueError(f"未知会话状态：{status}（允许：{', '.join(SESSION_STATUSES)}）")
        return self._update(session_id, finished_at=now_iso(), status=status, result=result,
                            state_changed=list(state_changed or []))

    # ---- 展示 ----
    def render(self, session_id: str) -> str:
        rec = self.col.get(session_id)
        if not rec:
            return f"（没有这个会话：{session_id}）"
        lines = [f"# Agent Session {rec['id']}",
                 f"- Agent：{rec['agent']}    状态：{rec['status']}",
                 f"- 请求：{rec['request']}",
                 f"- 意图：{rec.get('intent') or '（未识别）'}",
                 f"- 开始：{rec['started_at']}   结束：{rec.get('finished_at') or '—'}",
                 "",
                 f"## 用到的上下文（{rec['context_used'].get('count', 0)} 条，"
                 f"预算 {rec['context_used'].get('budget', 0)}）"]
        lines.append("  " + (", ".join(rec["context_used"].get("ids") or []) or "（无）"))
        lines += ["", "## 同步过的来源",
                  "  " + (", ".join(rec.get("sources_synced") or []) or "（没有同步）")]
        lines += ["", f"## 用过的工具（{len(rec.get('tools_used') or [])}）"]
        for t in rec.get("tools_used") or []:
            lines.append(f"  - {'✅' if t.get('ok') else '❌'} {t.get('tool')}"
                         f"  {t.get('summary') or ''}")
        lines += ["", f"## 动作（{len(rec.get('actions') or [])}）"]
        for a in rec.get("actions") or []:
            lines.append(f"  - {a.get('action')} → {a.get('target')}（{a.get('result')}）"
                         + (f"  证据 {a['evidence']}" if a.get("evidence") else ""))
        lines += ["", f"## 产生的证据（{len(rec.get('evidence_created') or [])}）",
                  "  " + (", ".join(rec.get("evidence_created") or []) or "（无）")]
        lines += ["", f"## 决定（{len(rec.get('decisions') or [])}）"]
        for d in rec.get("decisions") or []:
            lines.append(f"  - {d.get('decision')}")
        lines += ["", f"## 记忆候选（{len(rec.get('memory_candidates') or [])}）",
                  "  " + (", ".join(rec.get("memory_candidates") or [])
                          or "（无 —— 没有值得长期保存的东西）")]
        if rec.get("unresolved"):
            lines += ["", f"## 未解决的问题（{len(rec['unresolved'])}）"]
            lines += [f"  - {u}" for u in rec["unresolved"]]
        if rec.get("state_changed"):
            lines += ["", f"## 状态变化：{', '.join(rec['state_changed'])}"]
        lines += ["", f"## 结果\n  {rec.get('result') or '（未结束）'}"]
        if rec.get("steps"):
            lines += ["", "## 流水线步骤"]
            for s in rec["steps"]:
                mark = "·" if s.get("skipped") else ("✓" if s.get("ok") else "✗")
                lines.append(f"  {mark} [{s['step']:>2}] {s['name']}：{s['detail']}")
        return "\n".join(lines)

