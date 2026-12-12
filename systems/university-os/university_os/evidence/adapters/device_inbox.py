"""DeviceInboxAdapter —— 把设备离线队列里的本地事件读成证据（Phase 6 §2–§4）。

    Device → Local Event → Queue → Sync → **Evidence**   （→ Canonical State 只在 OS 侧推导）

三件事它必须做对：
  1. **验身份**：每一行带设备令牌；令牌不对 → 不收，并留一条 `permission_denied` 证据；
  2. **验通道**：只收这台设备 `permission_scope.channels` 里允许的通道（平板只有三类）；
  3. **只报事实、不解释**：`note_created` / `task_checked` / `document_modified` 原样上报，
     "它跟哪个任务有关"留给 Agent 与判据去判断（指令 §6）。

消费确认（mark_consumed）**不在这里做** —— 由同步引擎在证据真正入库之后调用 `after_commit`，
这样"重放"最多产生重复的**读取**，不会产生重复的**证据**。
"""
from __future__ import annotations

from ...store import now_iso
from ..model import Evidence
from ..queue import CHANNEL_EVENTS, DeviceQueue
from .base import AdapterUnavailable, SourceAdapter

# 设备报上来的一句话 → 事件名（family 由 model 决定）
STATE_EVENTS = {
    "done": "task_checked", "completed": "task_checked", "checked": "task_checked",
    "pending": "task_unchecked", "open": "task_unchecked", "unchecked": "task_unchecked",
}


class DeviceInboxAdapter(SourceAdapter):
    source_type = "DEVICE"
    name = "device-inbox"

    def _devices(self) -> list[str]:
        scope = self.scope
        if scope.get("devices"):
            return [str(d) for d in scope["devices"]]
        if scope.get("device"):
            return [str(scope["device"])]
        return []

    def _registry(self):
        return (self.context or {}).get("devices")

    def _queue(self) -> DeviceQueue:
        return DeviceQueue((self.context or {}).get("data_dir"))

    def discover(self) -> dict:
        devices = self._devices()
        if not devices:
            return {"available": False, "detail": "scope.devices 未声明 —— 不知道要读哪台设备的队列"}
        registry = self._registry()
        skipped = []
        for dev in devices:
            if registry is not None:
                rec = registry.get(dev)
                if not rec:
                    skipped.append(f"{dev}（未注册）")
                    continue
                if rec.get("revoked_at"):
                    skipped.append(f"{dev}（已撤销）")
        if skipped and len(skipped) == len(devices):
            return {"available": False, "detail": "所有设备都不可用：" + "、".join(skipped)}
        queue = self._queue()
        pending = sum(queue.pending(d) for d in devices)
        return {"available": True,
                "detail": f"{len(devices)} 台设备，待同步 {pending} 条本地事件", "scope": self.scope}

    def pull(self) -> list[dict]:
        registry = self._registry()
        queue = self._queue()
        facts: list[dict] = []
        for dev in self._devices():
            fresh = queue.drain(dev)
            repeats = queue.redelivered(dev)          # 重复投递：报出来，但证据会去重
            self._dups = {dev: [str(i.get("id")) for i in repeats]}
            for item in fresh + repeats:
                token = str(item.get("token") or "")
                if registry is not None:
                    ok, why = registry.verify_token(dev, token)
                    if not ok:
                        facts.append(self._denied(dev, item, f"身份校验失败：{why}"))
                        continue
                    ok, why = registry.is_allowed(dev, channel=str(item.get("channel") or ""))
                    if not ok:
                        facts.append(self._denied(dev, item, why))
                        continue
                channel = str(item.get("channel") or "")
                event = self._event_for(item, channel)
                data = dict(item.get("data") or {})
                data.update({"channel": channel, "device": dev,
                             "device_event_id": item.get("id")})
                facts.append({
                    # 主题：任务事件挂到任务上，笔记挂到笔记标题
                    "subject": self._subject(dev, event, data, item),
                    "event": event, "data": data,
                    "timestamp": item.get("at") or now_iso(),
                    # 去重键 = 设备事件 id：**重放不会产生重复证据**
                    "token": str(item.get("id")),
                    "task": data.get("task_id") or "",
                    "device_event_id": str(item.get("id")),
                    "_device": dev,
                    "_redelivered": bool(item.get("id") in self._dups.get(dev, [])),
                })
        return facts

    def _event_for(self, item: dict, channel: str) -> str:
        if channel in ("task_inbox", "task_state"):
            state = str((item.get("data") or {}).get("state") or "").lower()
            return STATE_EVENTS.get(state, "task_state")
        if channel == "documents":
            return "document_modified"
        if channel == "calendar":
            return "event_created"
        return str(item.get("event") or CHANNEL_EVENTS.get(channel, "note"))

    def _subject(self, dev: str, event: str, data: dict, item: dict) -> str:
        if event in ("task_checked", "task_unchecked", "task_state"):
            return f"task:{data.get('task_id') or 'unknown'}"
        if event == "note_created":
            return f"note:{data.get('title') or item.get('id')}"
        if event == "document_modified":
            return str(data.get("path") or f"doc:{item.get('id')}")
        if event == "event_created":
            return f"calendar:{data.get('date') or ''}:{data.get('title') or ''}"
        return f"{dev}:{item.get('id')}"

    def _denied(self, dev: str, item: dict, reason: str) -> dict:
        return {"subject": f"device:{dev}", "event": "permission_denied",
                "data": {"device": dev, "channel": item.get("channel"),
                         "device_event_id": item.get("id"), "reason": reason},
                "timestamp": item.get("at") or now_iso(),
                "token": f"denied-{item.get('id')}", "_device": dev}

    def normalize(self, raw: dict) -> Evidence:
        dev = raw.get("_device") or "unknown"
        return Evidence(
            source=self.source_id, source_type=self.source_type,
            subject=raw["subject"], event=raw["event"], data=raw.get("data") or {},
            timestamp=raw.get("timestamp") or now_iso(),
            related_task=raw.get("task") or "",
            provenance={"adapter": self.name, "device": dev,
                        "token": raw.get("token"),
                        "event_source": dev if str(dev).startswith("device:") else f"device:{dev}",
                        "device_event_id": raw.get("device_event_id")},
        )

    # ---- 证据入库之后的收尾（由同步引擎调用） ----
    def after_commit(self, committed: list[dict]) -> dict:
        per_device: dict[str, list[str]] = {}
        for rec in committed:
            dev = (rec.get("provenance") or {}).get("device")
            eid = (rec.get("provenance") or {}).get("device_event_id")
            if dev and eid:
                per_device.setdefault(dev, []).append(eid)
        queue = self._queue()
        for dev, ids in per_device.items():
            queue.mark_consumed(dev, ids)
        # 重复投递既然已经报过，就记下来（下次不再报同一份重复）
        for dev, ids in getattr(self, "_dups", {}).items():
            if ids:
                queue.mark_dups_reported(dev, ids)
        return {"consumed": {k: len(v) for k, v in per_device.items()}}
