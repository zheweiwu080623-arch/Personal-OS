"""UserInputAdapter —— 用户明确说出来的话（这是唯一能拿到 CONFIRMED 的来源）。

数据来源是一个**只追加**的收件箱：`personal/inbox/user_input.jsonl`。
每行：
    {"subject": "task:task_ab12", "event": "user_confirmed_done",
     "task": "task_ab12", "note": "...", "id": "u-001", "at": "2026-10-12T09:00:00+08:00"}

用户可以自己写这个文件（比如从平板同步过来），也可以用
`python run.py evidence add --source-type USER ...` 直接记一条。
"""
from __future__ import annotations

import json
import pathlib

from ... import config
from ...store import now_iso
from ..model import Evidence
from .base import AdapterUnavailable, SourceAdapter


class UserInputAdapter(SourceAdapter):
    source_type = "USER"
    name = "user-input"

    def _inbox(self) -> pathlib.Path:
        base = pathlib.Path(self.scope.get("inbox_file") or
                            (self.context or {}).get("data_dir") or config.data_dir())
        return base if base.suffix == ".jsonl" else base / "inbox" / "user_input.jsonl"

    def discover(self) -> dict:
        p = self._inbox()
        if not p.exists():
            return {"available": True, "detail": f"收件箱还不存在（还没有用户输入）：{p}",
                    "scope": self.scope}
        return {"available": True, "detail": f"用户输入收件箱：{p}", "scope": self.scope}

    def pull(self) -> list[dict]:
        p = self._inbox()
        if not p.exists():
            return []
        raw = []
        with p.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    item = json.loads(line)
                except json.JSONDecodeError:
                    continue
                raw.append({
                    "subject": item.get("subject") or item.get("task") or "user-input",
                    "event": item.get("event") or "note",
                    "data": {k: v for k, v in item.items() if k not in ("subject", "event")},
                    "timestamp": item.get("at") or item.get("timestamp") or "",
                    "token": item.get("id") or item.get("at") or json.dumps(item, sort_keys=True),
                    "task": item.get("task") or "",
                })
        return raw

    def normalize(self, raw: dict) -> Evidence:
        return Evidence(
            source=self.source_id, source_type=self.source_type,
            subject=raw["subject"], event=raw["event"], data=raw.get("data") or {},
            timestamp=raw.get("timestamp") or now_iso(),
            confidence="CONFIRMED",        # 用户亲口说的 → 最高（构建指令 §3）
            provenance={"adapter": self.name, "token": raw.get("token"), "channel": "user-input"},
            **self.default_links(raw),
        )

