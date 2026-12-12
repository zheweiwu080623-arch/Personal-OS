"""Evidence Store —— 证据的存放、去重、取代与冲突判定。

四条规则（构建指令 §11 的同步规则在这里落地）：
  1. **去重**：同一来源同主题同事件同 token → 只留一条，追加"又见到一次"的出处；
  2. **过期取代**：同来源同主题同事件出现更新的观察 → 旧的标 SUPERSEDED（**保留**，不删）；
  3. **冲突标记**：同一 subject 上出现方向相反的证据（做了 / 没做）→ 双方都标 CONFLICTED，
     谁都不许被当作依据（"不许静默选一个"）；
  4. **保留期**：超过 retention 的证据标 STALE —— 不是删除，是"不再作为依据"。
"""
from __future__ import annotations

import datetime as dt

from .. import config
from ..store import Collection, now_iso
from .model import ACTIVE, CONFLICTED, LOW, STALE, SUPERSEDED, Evidence, confidence_at_least

# 证据的来源类型 → 事件里的"谁发起的"。放在这里是因为它是**从来源类型推出来的**，
# 不需要每个调用点自己报（少一处自觉，就少一处可以撒谎的地方）。
ACTOR_BY_SOURCE_TYPE = {"USER": "user", "AGENT": "agent", "DEVICE": "device"}


def actor_of(rec: dict) -> str:
    """同步适配器（Git / 文件 / 邮箱 / 日历 / GitHub / 外部 API）一律记作 adapter。"""
    return ACTOR_BY_SOURCE_TYPE.get(str(rec.get("source_type") or "").upper(), "adapter")


class EvidenceStore:
    def __init__(self, data_dir=None, *, events=None):
        base = data_dir or config.data_dir()
        self.col = Collection(base / "store" / "evidence.json")
        self.events = events          # 可选：EventLog（记"拉到证据"这件事）

    # ---------------------------------------------------------------- 写
    def add(self, ev: Evidence, *, record_event: bool = True) -> dict:
        return self.add_many([ev], record_event=record_event)[0]

    def add_many(self, items: list[Evidence], *, record_event: bool = True) -> list[dict]:
        """Upsert a batch with one collection read and at most one full write.

        Duplicate handling, supersession and conflict detection keep the same
        semantics as ``add``; only the persistence boundary moves from per-item
        to per-batch.
        """
        records = self.col.all()
        by_dedup = {str(row.get("dedup_key") or ""): row for row in records}
        results: list[dict] = []
        events: list[dict] = []
        changed = False
        for ev in items:
            ev.finalize()
            rec = ev.to_dict()
            rec["seen_count"] = 1
            rec["observations"] = [
                {"at": rec["created_at"], "token": ev.provenance.get("token")}
            ]
            rec["last_token"] = ev.provenance.get("token") or ""
            dedup_key = ev.dedup_key

            # 1) Exact replay: retain the canonical row and counts.
            duplicate = by_dedup.get(dedup_key)
            if duplicate is not None:
                token = ev.provenance.get("token") or ""
                already_seen = not token or (
                    duplicate.get("last_token") == token
                    or any(item.get("token") == token
                           for item in duplicate.get("observations") or []
                           if isinstance(item, dict))
                )
                if not already_seen:
                    duplicate["seen_count"] = int(duplicate.get("seen_count") or 1) + 1
                    observations = duplicate.setdefault("observations", [])
                    if len(observations) < 20:
                        observations.append({"at": rec["created_at"], "token": token})
                    duplicate["last_token"] = token
                    duplicate["updated_at"] = now_iso()
                    changed = True
                result = dict(duplicate)
                result["duplicate"] = True
                results.append(result)
                continue

            # 2) Same source/subject/event: an older row yields to newer truth.
            for other in records:
                same_line = (
                    other.get("source") == rec["source"]
                    and other.get("subject") == rec["subject"]
                    and other.get("event") == rec["event"]
                )
                if not same_line or other.get("status") != ACTIVE:
                    continue
                if str(other.get("timestamp") or "") > str(rec.get("timestamp") or ""):
                    rec["status"] = SUPERSEDED
                    rec["note"] = (
                        f"比已有观察（{other['id']}）旧 —— 保留作历史，不作为依据"
                    )
                else:
                    other["status"] = SUPERSEDED
                    other["note"] = f"被更新的观察（{rec['id']}）取代"
                    other["updated_at"] = now_iso()

            rec["dedup_key"] = dedup_key
            rec["updated_at"] = now_iso()

            # 3) Opposite-direction evidence becomes CONFLICTED, never silently resolved.
            if rec["status"] == ACTIVE and ev.family != 0:
                for other in records:
                    if (other.get("subject") != rec["subject"]
                            or other.get("status") != ACTIVE):
                        continue
                    if other.get("family", 0) == -ev.family:
                        other["confidence"] = CONFLICTED
                        other["note"] = (
                            str(other.get("note") or "")
                            + f" | 与 {rec['id']} 方向相反"
                        ).strip(" |")
                        other["updated_at"] = now_iso()
                        rec["confidence"] = CONFLICTED
                        rec["note"] = (
                            str(rec.get("note") or "")
                            + f" | 与 {other['id']} 方向相反"
                        ).strip(" |")
                        rec.setdefault("conflicts_with", []).append(other["id"])

            rec["family"] = ev.family
            records.append(rec)
            by_dedup[dedup_key] = rec
            results.append(rec)
            events.append(rec)
            changed = True

        if changed:
            self.col.replace_all(records)

        if record_event and self.events is not None:
            for rec in events:
                self.events.append(
                    source=(rec.get("provenance") or {}).get("event_source")
                    or rec["source"],
                    event_type=f"evidence:{rec['event']}",
                    payload={
                        "subject": rec["subject"],
                        "confidence": rec["confidence"],
                        "status": rec["status"],
                    },
                    evidence_id=rec["id"],
                    timestamp=rec["timestamp"],
                    actor=actor_of(rec),
                )
        return results

    def mark(self, evidence_id: str, status: str, note: str = "") -> dict | None:
        rec = self.col.get(evidence_id)
        if not rec:
            return None
        rec["status"] = status
        if note:
            rec["note"] = note
        rec["updated_at"] = now_iso()
        return self.col.put(rec)

    def add_agent_action(self, *, action: str, target: str, result: str,
                         agent: str = "agent", session_id: str = "",
                         related: dict | None = None) -> dict:
        """Agent 的一次执行 → 一条 AgentAction 证据（构建指令 §8）。

        置信度固定 **LOW**：这是 agent 的自述，不是事实。
        它能不能让任务算完成，取决于任务的 completion criteria。
        """
        rel = dict(related or {})
        ev = Evidence(
            source=f"agent:{agent}", source_type="AGENT",
            subject=(target or action),
            event="agent_action",
            data={"action": action, "target": target, "result": result, "agent": agent,
                  "session": session_id},
            confidence=LOW,
            related_task=rel.get("task", ""), related_project=rel.get("project", ""),
            related_goal=rel.get("goal", ""),
            provenance={"adapter": "agent-runtime", "agent": agent, "session": session_id,
                        "token": f"{session_id}:{action}:{target}:{result}"},
        )
        return self.add(ev)

    def apply_retention(self, days: int, *, now: dt.datetime | None = None) -> list[str]:
        """超过保留期的证据 → STALE（保留记录，只是不再当依据）。"""
        if not days or days <= 0:
            return []
        moment = now or dt.datetime.now(dt.timezone.utc)
        cutoff = (moment - dt.timedelta(days=int(days))).isoformat()
        staled = []
        for rec in self.col.all():
            if rec.get("status") == ACTIVE and str(rec.get("timestamp") or "") < cutoff:
                rec["status"] = STALE
                rec["note"] = (str(rec.get("note") or "") + f" | 超过保留期 {days} 天").strip(" |")
                rec["updated_at"] = now_iso()
                self.col.put(rec)
                staled.append(rec["id"])
        return staled

    # ---------------------------------------------------------------- 读
    def all(self) -> list[dict]:
        return self.col.all()

    def get(self, evidence_id: str) -> dict | None:
        return self.col.get(evidence_id)

    def get_many(self, evidence_ids: list[str]) -> list[dict]:
        wanted = set(str(item) for item in evidence_ids if item)
        return [row for row in self.col.all() if row.get("id") in wanted]

    def active(self) -> list[dict]:
        return [r for r in self.col.all() if r.get("status") == ACTIVE]

    def query(self, *, subject: str = "", event: str = "", source_type: str = "",
              source: str = "", task: str = "", project: str = "", goal: str = "",
              min_confidence: str = "", include_inactive: bool = False) -> list[dict]:
        out = []
        for r in self.col.all():
            if not include_inactive and r.get("status") != ACTIVE:
                continue
            if subject and r.get("subject") != subject:
                continue
            if event and r.get("event") != event:
                continue
            if source_type and r.get("source_type") != source_type.upper():
                continue
            if source and r.get("source") != source:
                continue
            if task and r.get("related_task") != task:
                continue
            if project and r.get("related_project") != project:
                continue
            if goal and r.get("related_goal") != goal:
                continue
            if min_confidence and not confidence_at_least(r.get("confidence", LOW), min_confidence):
                continue
            out.append(r)
        out.sort(key=lambda r: str(r.get("timestamp") or ""), reverse=True)
        return out

    def conflicts(self) -> list[dict]:
        """**未裁决**的冲突：还 ACTIVE 且置信度是 CONFLICTED。

        裁决过的那条会被标 REJECTED（历史留着），所以不该再出现在这个列表里 ——
        否则"还有几件事要人管"永远数不准。
        """
        return [r for r in self.col.all()
                if r.get("confidence") == CONFLICTED and r.get("status") == ACTIVE]

    def for_task(self, task_id: str) -> list[dict]:
        return self.query(task=task_id)

    def summary(self) -> dict:
        from collections import Counter
        recs = self.col.all()
        return {
            "total": len(recs),
            "active": sum(1 for r in recs if r.get("status") == ACTIVE),
            "superseded": sum(1 for r in recs if r.get("status") == SUPERSEDED),
            "stale": sum(1 for r in recs if r.get("status") == STALE),
            "conflicted": sum(1 for r in recs if r.get("confidence") == CONFLICTED),
            "by_source_type": dict(Counter(r.get("source_type") for r in recs)),
            "by_confidence": dict(Counter(r.get("confidence") for r in recs)),
        }

    def render(self, records: list[dict] | None = None) -> str:
        recs = records if records is not None else self.all()
        if not recs:
            return "（还没有任何证据）"
        lines = []
        for r in recs:
            flag = "" if r.get("status") == ACTIVE else f"  <{r['status']}>"
            lines.append(f"- [{r.get('timestamp')}] {r.get('source_type')}/{r.get('source')} "
                         f"{r.get('event')}  subject={r.get('subject')} "
                         f"confidence={r.get('confidence')}{flag}")
            if r.get("note"):
                lines.append(f"    备注：{r['note']}")
        return "\n".join(lines)

    def export(self, path) -> int:
        import json
        import pathlib
        recs = self.col.all()
        pathlib.Path(path).write_text(json.dumps(recs, ensure_ascii=False, indent=2),
                                      encoding="utf-8")
        return len(recs)

    def purge(self) -> int:
        n = len(self.col.all())
        self.col.clear()
        return n

