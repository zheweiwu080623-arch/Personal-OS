"""Event Log —— 事实发生的历史（只追加，永不修改）。

和 Evidence 的区别：
  * **Evidence** = 一条观察（可能重复、可能被取代、可能冲突）；
  * **Event**    = "在某个时刻，某个来源发生了一件事"的历史条目，带 `evidence_id` 指回观察。

为什么要分成两个：Evidence 是可以被重新评估的（置信度会变、会被取代），
但"当时确实拉到了这条数据"这件事**不能被后来的判断改写** —— 否则就没法复盘了。

所以：`events/events.jsonl` 只有 append，没有 update、没有 delete。
"""
from __future__ import annotations

import json
from collections import Counter

from .. import config
from ..store import JsonlLog, now_iso, uid

# ---------------------------------------------------------------- 来源与事件的"所有权"
# 这些 source 前缀只有对应的一方可以写：用户本人 / 同步适配器 / 设备队列 / 外部系统。
# Agent 不能把事件挂到这些名下 —— 否则它就能伪造"用户确认过""Git 提交过"。
RESERVED_SOURCES = ("user", "git", "github", "email", "calendar", "filesystem",
                    "device", "cairn", "pigeon", "external_api", "system")

# 这些事件类型是**事实类**的：它们能直接支撑完成判据（completion criteria）。
# 所以只能由对应适配器或用户本人产生；Agent 自己断言它们 = 绕过证据评估。
FACT_EVENT_TYPES = (
    "user_confirmed_done", "commit_created", "release_published", "release_created",
    "tests_passed", "test_failed", "file_exists", "file_missing", "sections_present",
    "email_received", "calendar_event", "branch_merged", "tag_created", "device_seen",
    "application_accepted", "professor_replied",
)


def base_source(source) -> str:
    """`agent:codex` → `agent`；`git:cairn` → `git`。"""
    return str(source or "").strip().split(":")[0].lower()


def is_reserved_source(source) -> bool:
    return base_source(source) in RESERVED_SOURCES


def is_fact_event(event_type) -> bool:
    return str(event_type or "").strip() in FACT_EVENT_TYPES


def agent_source(agent: str) -> str:
    """Agent 写事件时的规范来源名 —— 一眼看得出这是"某个 Agent 说的"。"""
    return f"agent:{(agent or 'agent').strip() or 'agent'}"


class EventLog:
    def __init__(self, data_dir=None):
        base = data_dir or config.data_dir()
        self.dir = base / "events"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.log = JsonlLog(self.dir / "events.jsonl")

    def append(self, *, source: str, event_type: str, payload: dict | None = None,
               evidence_id: str = "", timestamp: str = "",
               actor: str = "internal", agent: str = "") -> dict:
        """追加一条事件（只追加）。

        `actor` 说明**谁发起的**：`user` / `adapter` / `device` / `agent` / `internal`。
        它和 `source` 一起回答"这条记录是谁说的"，是后面区分"外部已核实事实"
        与"Agent 自述"的依据。
        """
        rec = {
            "id": uid("evt"),
            "timestamp": timestamp or now_iso(),
            "recorded_at": now_iso(),
            "source": source,
            "event_type": event_type,
            "payload": payload or {},
            "evidence_id": evidence_id,
            "actor": actor,
            "agent": agent,
        }
        return self.log.append(rec)

    def all(self) -> list[dict]:
        return self.log.tail(10 ** 9)

    def tail(self, n: int = 20) -> list[dict]:
        return self.log.tail(n)

    def since(self, iso_ts: str) -> list[dict]:
        return [e for e in self.all() if str(e.get("timestamp") or "") >= iso_ts]

    def stats(self) -> dict:
        events = self.all()
        return {
            "count": len(events),
            "by_source": dict(Counter(e.get("source") for e in events)),
            "by_type": dict(Counter(e.get("event_type") for e in events)),
            "by_actor": dict(Counter(e.get("actor") or "(未标注)" for e in events)),
            "first": events[0]["timestamp"] if events else None,
            "last": events[-1]["timestamp"] if events else None,
        }

    # ---- replay：从事件历史重算"我们曾经观察到什么" ----
    def replay(self) -> dict:
        """**只读**重放。产物是"派生事实"，不是新的历史。

        用途：State 文件损坏时，从事件重算而不是手改（构建指令 §10）。
        """
        events, evidence_ids, by_source, by_type = [], [], Counter(), Counter()
        last_seen = {}
        for e in self.all():
            events.append({"timestamp": e.get("timestamp"), "source": e.get("source"),
                           "event_type": e.get("event_type")})
            if e.get("evidence_id"):
                evidence_ids.append(e["evidence_id"])
            by_source[e.get("source")] += 1
            by_type[e.get("event_type")] += 1
            key = e.get("source")
            ts = str(e.get("timestamp") or "")
            if key and ts > str(last_seen.get(key) or ""):
                last_seen[key] = ts
        return {"event_count": len(events), "evidence_ids": evidence_ids,
                "by_source": dict(by_source), "by_type": dict(by_type),
                "last_seen_by_source": last_seen, "replayed_at": now_iso()}

    def export(self, path) -> int:
        import pathlib
        events = self.all()
        pathlib.Path(path).write_text(json.dumps(events, ensure_ascii=False, indent=2),
                                      encoding="utf-8")
        return len(events)

