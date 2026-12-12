"""Offline Queue —— 设备离线时先把本地事件排进队列，重连后同步（构建指令 §3）。

    local event → queue → reconnect → sync → deduplicate → event store

每个队列条目必须带：**唯一事件 id · 时间戳 · 来源（设备）· 通道 · 令牌**。

两个性质是刻意设计的：
  * **可重放安全（replay safe）**：`drain` 只返回"还没被确认消费"的条目；
    如果消费过程中断了，重放会拿到同一批 id —— 而证据层的去重键里含这个 id，
    所以**重放不会产生重复证据**（这一点有测试）。
  * **设备不保存 Canonical State**：队列里只有"设备本地发生了什么"，
    它变成证据之后能不能影响状态，由 Completion / 冲突流程决定。
"""
from __future__ import annotations

import json
import pathlib

from .. import config
from ..store import now_iso, uid

# 通道 → 默认事件（设备只报"发生了什么"，不解释）
CHANNEL_EVENTS = {
    "notes": "note_created",
    "reading_notes": "note_created",
    "task_inbox": "task_state",
    "documents": "document_modified",
    "calendar": "calendar_event",
    "task_state": "task_state",
}


class DeviceQueue:
    def __init__(self, data_dir=None):
        base = data_dir or config.data_dir()
        self.dir = base / "inbox" / "devices"
        self.dir.mkdir(parents=True, exist_ok=True)

    # ---- 路径 ----
    def path(self, device_id: str) -> pathlib.Path:
        safe = str(device_id).replace(":", "_").replace("/", "_").replace("\\", "_")
        return self.dir / f"{safe}.jsonl"

    def _consumed_path(self, device_id: str) -> pathlib.Path:
        return self.dir / f"{self.path(device_id).stem}.consumed.json"

    # ---- 设备侧：写（离线也能写） ----
    def append(self, device_id: str, *, channel: str, event: str = "", data: dict | None = None,
               at: str = "", token: str = "", event_id: str = "") -> dict:
        eid = event_id or uid("dev")
        line = {
            "id": eid,
            "at": at or now_iso(),
            "device": device_id,
            "channel": str(channel),
            "event": event or CHANNEL_EVENTS.get(str(channel), "note"),
            "data": dict(data or {}),
            "token": token,
        }
        with self.path(device_id).open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(line, ensure_ascii=False) + "\n")
        return line

    # ---- 系统侧：读 ----
    def all(self, device_id: str) -> list[dict]:
        p = self.path(device_id)
        if not p.exists():
            return []
        out = []
        with p.open("r", encoding="utf-8", errors="replace") as fh:
            for raw in fh:
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    out.append(json.loads(raw))
                except json.JSONDecodeError:
                    continue
        return out

    def consumed_ids(self, device_id: str) -> set[str]:
        p = self._consumed_path(device_id)
        if not p.exists():
            return set()
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return set()
        return set(data.get("ids") or [])

    def drain(self, device_id: str) -> list[dict]:
        """返回还没被确认消费的条目（按时间排序）。**不删任何东西** —— 只读。"""
        done = self.consumed_ids(device_id)
        todo = [e for e in self.all(device_id) if e.get("id") not in done]
        todo.sort(key=lambda r: str(r.get("at") or ""))
        return todo

    def pending(self, device_id: str) -> int:
        return len(self.drain(device_id))

    def redelivered(self, device_id: str) -> list[dict]:
        """设备**重复投递**的事件：id 已经消费过，但队列文件里又出现了一次。

        每次重复只报一次（报过就记进 `reported_dup`），这样"重复投递"能被看见、
        又不会让每一轮同步都重复报。证据层按 id 去重，所以不会多出证据。
        """
        done = self.consumed_ids(device_id)
        if not done:
            return []
        reported = self.reported_dups(device_id)
        latest: dict[str, dict] = {}
        for item in self.all(device_id):
            eid = str(item.get("id"))
            if eid in done and eid not in reported:
                latest[eid] = item
        return list(latest.values())

    def reported_dups(self, device_id: str) -> set[str]:
        p = self.dir / f"{self.path(device_id).stem}.reported_dup.json"
        if not p.exists():
            return set()
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return set()
        return set(data.get("ids") or [])

    def mark_dups_reported(self, device_id: str, ids: list[str]) -> int:
        seen = self.reported_dups(device_id)
        seen.update(str(i) for i in ids)
        p = self.dir / f"{self.path(device_id).stem}.reported_dup.json"
        p.write_text(json.dumps({"ids": sorted(seen), "updated_at": now_iso()},
                                ensure_ascii=False, indent=2), encoding="utf-8")
        return len(seen)

    def mark_consumed(self, device_id: str, ids: list[str]) -> int:
        """确认消费：把 id 记进 consumed 集合。重复调用是幂等的。"""
        done = self.consumed_ids(device_id)
        done.update(str(i) for i in ids)
        self._consumed_path(device_id).write_text(
            json.dumps({"ids": sorted(done), "updated_at": now_iso()},
                       ensure_ascii=False, indent=2), encoding="utf-8")
        return len(done)

    def render(self, device_id: str) -> str:
        todo = self.drain(device_id)
        lines = [f"{device_id}：待同步 {len(todo)} 条（累计 "
                 f"{len(self.all(device_id))} 条，已消费 {len(self.consumed_ids(device_id))} 条）"]
        for e in todo[:10]:
            lines.append(f"  - [{e.get('at')}] {e.get('channel')}/{e.get('event')} "
                         f"{json.dumps(e.get('data') or {}, ensure_ascii=False)[:80]}")
        return "\n".join(lines)

