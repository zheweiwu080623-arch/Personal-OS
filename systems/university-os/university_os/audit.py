"""Audit —— 让用户能回答一句："Agent 刚才为什么这么做？"

每条 action 记：timestamp / agent / request / context_used / decision / tool / input / output
/ permission / result。
审计的目的不是监控用户，而是**可解释、可复查、可追责**。
"""
from __future__ import annotations

import json

from . import config
from .store import JsonlLog, now_iso, uid


class Audit:
    def __init__(self, data_dir=None):
        base = data_dir or config.data_dir()
        self.log = JsonlLog(base / "audit" / "audit.jsonl")

    def record(self, *, agent: str, request: str, decision: str, context_used=None,
               tool: str = "", tool_input=None, tool_output=None, permission: str = "",
               result: str = "", turn: str = "") -> dict:
        rec = {
            "id": uid("aud"),
            "ts": now_iso(),
            "agent": agent,
            "request": request,
            "context_used": _truncate(context_used),
            "decision": decision,
            "tool": tool,
            "input": _truncate(tool_input),
            "output": _truncate(tool_output),
            "permission": permission,
            "result": result,
            "turn": turn,
        }
        return self.log.append(rec)

    def tail(self, n: int = 20) -> list[dict]:
        return self.log.tail(n)

    def explain_last(self, n: int = 1) -> str:
        recs = self.tail(n)
        if not recs:
            return "（还没有审计记录）"
        lines = []
        for r in recs:
            lines.append(f"[{r['ts']}] {r['agent']}")
            lines.append(f"  请求：{r['request']}")
            lines.append(f"  用了什么上下文：{r['context_used']}")
            lines.append(f"  决定：{r['decision']}")
            if r.get("tool"):
                lines.append(f"  工具：{r['tool']}  权限：{r.get('permission') or '—'}")
            lines.append(f"  结果：{r['result']}")
            lines.append("")
        return "\n".join(lines)


MAX_CHARS = 1200


def _truncate(value):
    if value is None:
        return None
    if not isinstance(value, str):
        try:
            value = json.dumps(value, ensure_ascii=False)
        except TypeError:
            value = str(value)
    return value if len(value) <= MAX_CHARS else value[:MAX_CHARS] + f"…（截断，共 {len(value)} 字）"

