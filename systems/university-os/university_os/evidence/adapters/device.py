"""DeviceAdapter —— 设备的心跳与掉线（设备只是来源，不是个人状态）。

数据来源：`personal/inbox/device_heartbeats.jsonl`（例如平板同步脚本每次跑完追加一行）。
另外会检查设备登记表：太久没心跳的设备 → `device_offline` 证据（而不是假装它有数据）。
"""
from __future__ import annotations

import json
import pathlib

from ... import config
from ...store import now_iso
from ..model import Evidence
from .base import SourceAdapter


class DeviceAdapter(SourceAdapter):
    source_type = "DEVICE"
    name = "device"

    def _heartbeats(self) -> pathlib.Path:
        base = pathlib.Path(self.scope.get("heartbeat_file") or
                            (self.context or {}).get("data_dir") or config.data_dir())
        return base if base.suffix == ".jsonl" else base / "inbox" / "device_heartbeats.jsonl"

    def discover(self) -> dict:
        return {"available": True,
                "detail": f"心跳文件：{self._heartbeats()}（不存在时视为还没有设备汇报）",
                "scope": self.scope}

    def pull(self) -> list[dict]:
        facts = []
        p = self._heartbeats()
        if p.exists():
            with p.open("r", encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        item = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    dev = item.get("device") or item.get("id") or "unknown"
                    at = item.get("at") or item.get("timestamp") or ""
                    facts.append({"subject": f"device:{dev}", "event": "device_seen",
                                  "data": {"device": dev, "app": item.get("app"),
                                           "note": item.get("note")},
                                  "timestamp": at, "token": f"{dev}-{at}-seen"})
        devices = (self.context or {}).get("devices")
        if devices is not None:
            for rec in devices.all():
                if devices.is_offline(rec["id"], after_min=int(self.scope.get("offline_after_min") or 30)):
                    facts.append({"subject": f"device:{rec['id']}", "event": "device_offline",
                                  "data": {"device": rec["id"], "type": rec.get("type"),
                                           "last_seen": rec.get("last_seen") or "从未"},
                                  "token": f"{rec['id']}-offline-{rec.get('last_seen') or 'never'}"})
        return facts

    def normalize(self, raw: dict) -> Evidence:
        return Evidence(
            source=self.source_id, source_type=self.source_type,
            subject=raw["subject"], event=raw["event"], data=raw.get("data") or {},
            timestamp=raw.get("timestamp") or now_iso(),
            provenance={"adapter": self.name, "token": raw.get("token")},
            **self.default_links(raw),
        )

