"""AgentActionAdapter —— "系统自己做过什么"也必须是可查的证据。

数据来源是本系统自己的审计日志（`personal/audit/audit.jsonl`）。
置信度固定 LOW：**agent 不能靠自述给自己发奖状**（构建指令 §3 的例子）。
"""
from __future__ import annotations

import json
import pathlib

from ... import config
from ...store import now_iso
from ..model import Evidence
from .base import AdapterUnavailable, SourceAdapter


class AgentActionAdapter(SourceAdapter):
    source_type = "AGENT"
    name = "agent-action"

    def _audit_path(self) -> pathlib.Path:
        base = pathlib.Path(self.scope.get("audit_file") or
                            (self.context or {}).get("data_dir") or config.data_dir())
        return base / "audit" / "audit.jsonl" if base.is_dir() else base

    def discover(self) -> dict:
        p = self._audit_path()
        if not p.exists():
            # 审计日志还没有内容 ≠ 来源坏了：这是"空的"，不是"不可用"。
            parent_ok = p.parent.exists()
            return {"available": bool(parent_ok) or p.parent.parent.exists(),
                    "detail": f"审计日志还没有内容：{p}" if parent_ok else f"审计目录不存在：{p.parent}",
                    "scope": self.scope}
        return {"available": True, "detail": f"读自己的审计日志：{p}", "scope": self.scope}

    def pull(self) -> list[dict]:
        p = self._audit_path()
        if not p.exists():
            return []          # 还没有审计记录 = 空，不是错误
        limit = int(self.scope.get("limit") or 50)
        records = []
        with p.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        facts = []
        for rec in records[-limit:]:
            facts.append({"subject": rec.get("tool") or rec.get("agent") or "agent",
                          "event": "agent_action",
                          "data": {"agent": rec.get("agent"), "decision": rec.get("decision"),
                                   "tool": rec.get("tool"), "result": str(rec.get("result"))[:200]},
                          "timestamp": rec.get("ts") or "",
                          "token": rec.get("id") or f"{rec.get('ts')}-{rec.get('tool')}"})
        return facts

    def normalize(self, raw: dict) -> Evidence:
        return Evidence(
            source=self.source_id, source_type=self.source_type,
            subject=raw["subject"], event=raw["event"], data=raw.get("data") or {},
            timestamp=raw.get("timestamp") or now_iso(),
            # agent 自述：永远 LOW
            confidence="LOW",
            provenance={"adapter": self.name, "token": raw.get("token")},
            **self.default_links(raw),
        )

