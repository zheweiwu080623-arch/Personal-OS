"""设备之间的冲突：不静默覆盖，进入 CONFLICTED 再解（构建指令 §7）。

场景：PC 说这个任务还 pending，平板说 done。两边都是"某台设备报的本地事实"，
谁也不是天然权威 —— 所以系统**不许**自己选一个，而是：

    1. 两条证据都标 CONFLICTED（证据层在入库时已经做了）；
    2. 记一条事件，说明谁和谁冲突；
    3. 等人解决：按用户指定 / 按时间 / 按证据强度（user > git > 设备 > agent）。

解决之后：选中的那条恢复 ACTIVE，另一条标 REJECTED（**保留**在历史里）。
"""
from __future__ import annotations

from .model import (ACTIVE, CONFIRMED, CONFLICTED, HIGH, LOW, MEDIUM,
                    default_confidence)

# 证据强度（用来做"按证据强度"这一档的裁决）
SOURCE_STRENGTH = {"USER": 4, "GIT": 3, "GITHUB": 3, "FILESYSTEM": 2, "CALENDAR": 2,
                   "EMAIL": 2, "DEVICE": 2, "EXTERNAL_API": 1, "AGENT": 1, "BROWSER": 1}
CONF_RANK = {CONFIRMED: 4, HIGH: 3, MEDIUM: 2, LOW: 1}

STRATEGIES = ("user", "timestamp", "evidence")


def groups(svc) -> list[dict]:
    """把冲突按 subject 分组，方便一次看清楚"哪件事上有分歧"。"""
    by_subject: dict[str, list[dict]] = {}
    for rec in svc.evidence.conflicts():
        by_subject.setdefault(str(rec.get("subject")), []).append(rec)
    out = []
    for subject, recs in by_subject.items():
        recs.sort(key=lambda r: str(r.get("timestamp") or ""))
        out.append({
            "subject": subject,
            "count": len(recs),
            "claims": [{"id": r.get("id"), "at": r.get("timestamp"), "source": r.get("source"),
                        "source_type": r.get("source_type"), "event": r.get("event"),
                        "confidence": r.get("confidence"),
                        "state": (r.get("data") or {}).get("state") or "",
                        "device": (r.get("provenance") or {}).get("device") or ""}
                       for r in recs],
        })
    return out


def _rank(rec: dict, strategy: str) -> tuple:
    if strategy == "timestamp":
        return (str(rec.get("timestamp") or ""), )
    return (CONF_RANK.get(rec.get("confidence"), 0),
            SOURCE_STRENGTH.get(rec.get("source_type"), 0),
            str(rec.get("timestamp") or ""))


def resolve(svc, subject: str, *, strategy: str = "timestamp", chosen_id: str = "",
            note: str = "", by: str = "user") -> dict:
    """裁决一件事上的冲突。返回谁被选中、谁被拒、以及依据。"""
    strategy = str(strategy or "timestamp").lower()
    if strategy not in STRATEGIES:
        raise ValueError(f"未知裁决策略：{strategy}（允许：{', '.join(STRATEGIES)}）")
    claims = [r for r in svc.evidence.conflicts() if str(r.get("subject")) == str(subject)]
    if len(claims) < 2:
        return {"resolved": False, "reason": f"「{subject}」上没有两条以上互相冲突的证据",
                "claims": [c.get("id") for c in claims]}

    if strategy == "user":
        if not chosen_id:
            raise ValueError("按用户裁决时必须给 --choose <evidence_id>")
        winner = next((c for c in claims if c.get("id") == chosen_id), None)
        if winner is None:
            raise ValueError(f"{chosen_id} 不是这件事上的冲突证据之一")
        basis = f"用户指定（{by}）"
    else:
        winner = max(claims, key=lambda c: _rank(c, strategy))
        basis = ("按证据强度（user > git > 文件/日历/设备 > agent）+ 置信度"
                 if strategy == "evidence" else "按时间（最新的一条算数）")

    rejected = []
    for rec in claims:
        if rec.get("id") == winner.get("id"):
            svc.evidence.mark(rec["id"], ACTIVE,
                              note=f"冲突已裁决：{basis}" + (f"；{note}" if note else ""))
            # 胜出的那条：从 CONFLICTED 恢复成它本该有的默认置信度
            fixed = svc.evidence.get(rec["id"])
            fixed["confidence"] = default_confidence(fixed.get("source_type"),
                                                    fixed.get("event"))
            svc.evidence.col.put(fixed)
        else:
            svc.evidence.mark(rec["id"], "REJECTED",
                              note=f"冲突中未被采纳（{basis}）")
            lost = svc.evidence.get(rec["id"])
            lost["confidence"] = default_confidence(lost.get("source_type"), lost.get("event"))
            svc.evidence.col.put(lost)
            rejected.append(rec["id"])
    svc.events.append(source="conflict-resolver", event_type="evidence_conflict_resolved",
                      payload={"subject": subject, "strategy": strategy,
                               "winner": winner["id"], "rejected": rejected, "basis": basis},
                      evidence_id=winner["id"])
    svc.audit.record(agent="conflict-resolver", request=f"resolve {subject}",
                     decision=f"chose {winner['id']}", tool="evidence.resolve",
                     tool_input={"strategy": strategy, "chosen": chosen_id},
                     tool_output={"rejected": rejected}, permission="GREEN",
                     result=basis)
    return {"resolved": True, "subject": subject, "strategy": strategy, "basis": basis,
            "winner": {"id": winner["id"], "source": winner.get("source"),
                       "event": winner.get("event"), "at": winner.get("timestamp")},
            "rejected": rejected}


def render(groups_list: list[dict]) -> str:
    if not groups_list:
        return "（没有未裁决的冲突）"
    lines = [f"# 未裁决冲突：{len(groups_list)} 件事"]
    for g in groups_list:
        lines.append("")
        lines.append(f"## {g['subject']}（{g['count']} 条说法）")
        for c in g["claims"]:
            who = c["device"] or c["source_type"]
            lines.append(f"- [{c['at']}] {who} · **{c['event']}**"
                         + (f"（state={c['state']}）" if c["state"] else "")
                         + f"　`{c['id']}`")
        lines.append("  裁决：`python run.py conflict resolve \"<subject>\" "
                     "--strategy timestamp|evidence|user [--choose <id>]`")
    return "\n".join(lines)

