"""`uos.agent_context()` —— Agent 与 University OS 之间的**桥**（构建指令 §13）。

它回答的问题：**"为了处理这个请求，Agent 最少需要知道什么？"**

所以它一次性给出结构化的一包（不是把整个 Personal Context 倒出去）：

    request / state / goals / constraints / projects / tasks /
    relevant_memory / relevant_evidence / freshness / unknowns / conflicts

外加三个便于 Agent 决策的字段：`context`（按 §3 的 query spec 选出来的条目）、
`intent`（识别出的意图）、`sync`（这一步到底同步了什么、为什么）。
"""
from __future__ import annotations

import datetime as dt

from . import external_tasks, freshness as fr

DEFAULT_LIMIT = 12


def _age_days(iso_ts: str | None) -> float | None:
    if not iso_ts:
        return None
    try:
        then = dt.datetime.fromisoformat(str(iso_ts).replace("Z", "+00:00"))
    except ValueError:
        return None
    if then.tzinfo is None:
        then = then.replace(tzinfo=dt.timezone.utc)
    return (dt.datetime.now(dt.timezone.utc) - then).total_seconds() / 86400.0


def select_context(svc, request: str, *, domains: list[str] | None = None,
                   types: list[str] | None = None, freshness: str = "any",
                   limit: int = DEFAULT_LIMIT) -> list[dict]:
    """§3 的 Context Selection：domains / types / freshness / limit 四个旋钮。"""
    from ..memory import _tokens
    want_domains = {str(d).lower() for d in (domains or [])}
    want_types = {str(t).upper() for t in (types or [])}
    tokens = _tokens(request)
    scored: list[dict] = []

    for rec in svc.ctx.all():
        if want_domains and str(rec.get("domain") or "").lower() not in want_domains:
            continue
        if want_types and str(rec.get("type") or "").upper() not in want_types:
            continue
        if freshness == "recent":
            age = _age_days(rec.get("updated_at"))
            if age is not None and age > 30:
                continue
        if freshness == "confirmed" and rec.get("status") != "CONFIRMED":
            continue
        score = 0.0
        if rec.get("type") in ("GOAL", "CONSTRAINT"):
            score += 0.4
        if rec.get("status") == "CONFIRMED":
            score += 0.2
        score += 0.5 * min(1.0, len(tokens & _tokens(rec.get("content", ""))) / 3.0)
        if rec.get("status") == "CONFLICTED":
            score += 0.1
        scored.append({"kind": "context", "id": rec["id"], "type": rec.get("type"),
                       "domain": rec.get("domain"), "status": rec.get("status"),
                       "confidence": rec.get("confidence"), "source": rec.get("source"),
                       "updated_at": rec.get("updated_at"), "content": rec.get("content"),
                       "score": round(score, 3)})

    for rec in svc.mem.all():
        if rec.get("status") in ("ARCHIVED", "DELETED"):
            continue
        if freshness == "recent":
            age = _age_days(rec.get("updated_at"))
            if age is not None and age > 30:
                continue
        overlap = len(tokens & _tokens(rec.get("content", "")))
        score = 0.35 * min(1.0, overlap / 3.0) + 0.3 * float(rec.get("relevance") or 0.5)
        if rec.get("status") == "CONFIRMED":
            score += 0.15
        scored.append({"kind": "memory", "id": rec["id"], "tier": rec.get("tier"),
                       "status": rec.get("status"), "confidence": rec.get("confidence"),
                       "updated_at": rec.get("updated_at"), "content": rec.get("content"),
                       "score": round(score, 3)})

    scored.sort(key=lambda r: -r["score"])
    kept = [s for s in scored if s["score"] > 0][:max(1, limit)]
    return kept or scored[:3]


def _relevant_evidence(svc, request: str, task_ids: list[str], *, limit: int = 8) -> list[dict]:
    from ..memory import _tokens
    tokens = _tokens(request)
    # 单个长词（>=4 个字符的英文词，如 "Pigeon"）本身就算强信号 ——
    # 否则一个词的问题会一条证据都取不到（中文双字组门槛 >1 就是为了防噪音）。
    long_tokens = {t for t in tokens if len(t) >= 4 and t.isascii()}
    out = []
    for rec in svc.evidence.all():
        if rec.get("status") != "ACTIVE":
            continue
        linked = rec.get("related_task") in task_ids if task_ids else False
        hay = _tokens(f"{rec.get('subject')} {rec.get('event')} {rec.get('source')}")
        overlap = len(tokens & hay)
        if not linked and overlap < 2 and not (long_tokens & hay):
            continue
        out.append({"id": rec["id"], "timestamp": rec.get("timestamp"),
                    "source": rec.get("source"), "source_type": rec.get("source_type"),
                    "subject": rec.get("subject"), "event": rec.get("event"),
                    "confidence": rec.get("confidence"), "status": rec.get("status"),
                    "related_task": rec.get("related_task")})
    out.sort(key=lambda r: str(r.get("timestamp") or ""), reverse=True)
    return out[:limit]


def _source_quality_record(row: dict) -> dict | None:
    """Project a freshness row without collapsing its source state or audit data."""
    source_id = str(row.get("source_id") or row.get("source") or "").strip()
    if not source_id:
        return None
    status = str(row.get("freshness") or row.get("status") or fr.UNKNOWN).lower()
    time = row.get("time")
    if time is None:
        time = (row.get("last_pull") if status in (fr.STALE, fr.NEVER)
                else row.get("last_attempt_at") or row.get("last_pull"))
    reason = (row.get("reason") or row.get("last_error") or row.get("last_result")
              or row.get("phrase") or f"source status is {status}")
    return {"source_id": source_id, "status": status, "time": time, "reason": reason}


def build(svc, request: str, *, domains: list[str] | None = None,
          types: list[str] | None = None, freshness_filter: str = "any",
          limit: int = DEFAULT_LIMIT, sync_policy: str = fr.SYNC_IF_STALE,
          allow_sync: bool = True, session_id: str = "", agent: str = "codex",
          intent: str | None = None) -> dict:
    """组装 Context Packet。这是 Agent 进入系统的**唯一**入口。"""
    from ..orchestrator import classify_request
    cls = classify_request(request)
    intent = intent or cls["intent"]

    decision = fr.decide_sync(svc, sync_policy)
    sync_result = None
    synced: list[str] = []
    if allow_sync and decision["will_sync"]:
        sync_result = svc.sync.sync(decision["will_sync"])
        synced = decision["will_sync"]
        if session_id:
            svc.sessions.record_sync(session_id, synced)

    selected = select_context(svc, request, domains=domains, types=types,
                              freshness=freshness_filter, limit=limit)
    if session_id:
        svc.sessions.record_context(session_id, [s["id"] for s in selected], budget=limit)

    state = svc.state.get()
    open_tasks = svc.plan.open_tasks()
    tokens_req = None
    from ..memory import _tokens
    tokens_req = _tokens(request)
    tasks = sorted(open_tasks,
                   key=lambda t: -len(tokens_req & _tokens(t.get("title") or "")))[:6]
    task_ids = [t["id"] for t in tasks]
    projects = [{"id": p["id"], "title": p.get("title"), "domain": p.get("domain"),
                 "status": p.get("status"), "goal_id": p.get("goal_id")}
                for p in svc.plan.col("projects").all() if p.get("status") == "active"][:6]
    goals = list(state.get("active_goals") or [])[:6]
    constraints = list(state.get("current_constraints") or [])[:6]

    memory_hits = [{"id": c["id"], "content": c["content"], "tier": c.get("tier"),
                    "score": c.get("score"), "status": c.get("status")}
                   for c in selected if c["kind"] == "memory"]
    evidence_hits = _relevant_evidence(svc, request, task_ids)

    # 外部任务（Cairn）：只在"这次请求确实关心待办/安排/DDL"时才去问一次。
    # 本地任务与外部任务**分开列**，避免被当成两份独立任务重复计数。
    external = {"asked": False, "available": False, "source": "Cairn", "items": []}
    if external_tasks.needs_task_lookup(request, intent):
        external = external_tasks.cairn_tasks(svc, limit=10)
        external["asked"] = True

    unknowns: list[str] = []
    if not goals:
        unknowns.append("没有任何 active 目标 —— 规划与决策缺参照系")
    if not constraints:
        unknowns.append("没有约束信息 —— 建议可能不现实")
    awaiting = [t["id"] for t in open_tasks if not (t.get("completion_criteria") or [])]
    if awaiting:
        unknowns.append(f"{len(awaiting)} 个任务没有完成判据 —— 它们永远只能得到 UNKNOWN")
    policy_blocked = [r["source"] for r in fr.source_freshness(svc)["sources"]
                      if r["freshness"] in ("never", "stale")]
    if policy_blocked and not allow_sync:
        unknowns.append(f"这些来源是旧的但你没让同步：{', '.join(policy_blocked)}")
    if (state.get("semester") or "").startswith("(未设定"):
        unknowns.append("学期未设定（等 Personal Context 注入）")
    if synced:
        unknowns.append(f"本次同步了：{', '.join(synced)}（其它来源用现有数据）")
    if external.get("asked") and not external.get("available"):
        unknowns.append(str(external.get("unknown")
                            or "Cairn 任务查询失败：待办情况未知（不等于没有任务）"))

    conflicts = []
    for c in svc.ctx.unresolved_conflicts():
        conflicts.append({"kind": "context", "id": c["id"], "content": c["content"]})
    for m in svc.mem.conflicts():
        conflicts.append({"kind": "memory", "id": m["id"], "content": m["content"]})
    for e in svc.evidence.conflicts():
        conflicts.append({"kind": "evidence", "id": e["id"],
                          "content": f"{e.get('subject')} / {e.get('event')}"})

    freshness_data = fr.state_freshness(svc)
    freshness_rows = freshness_data.get("source_freshness") or []
    quality_rows = [record for row in freshness_rows
                    if (record := _source_quality_record(row))]
    stale_sources = [row for row in quality_rows
                     if row["status"] in (fr.STALE, fr.NEVER)]
    unavailable_states = {"unavailable", "offline", fr.DISABLED, fr.ERROR,
                          fr.PERMISSION_DENIED}
    unavailable_sources = [row for row in quality_rows
                           if row["status"] in unavailable_states]
    unknown_sources = [row for row in quality_rows if row["status"] == fr.UNKNOWN]
    if unavailable_sources:
        unknowns.append("这些来源当前不可用：" + ", ".join(
            row["source_id"] for row in unavailable_sources))
    if unknown_sources:
        unknowns.append("这些来源状态未知：" + ", ".join(
            row["source_id"] for row in unknown_sources))
    all_projects = svc.plan.col("projects").all()
    active_projects = [p for p in all_projects if p.get("status") == "active"]
    all_goals = list(state.get("active_goals") or [])
    task_total = external.get("total_count") if external.get("asked") else None
    data_quality = {
        "actual": [
            {"source": "University OS state", "status": "available",
             "meaning": "structured local state; this is not an external task count"},
            {"source": "Cairn tasks", "status": (
                "available" if external.get("asked") and external.get("available")
                else ("not_requested" if not external.get("asked") else "unavailable")),
             "returned_count": external.get("returned_count") if external.get("asked") else None,
             "total_count": task_total if external.get("asked") else None},
            {"source": "source registry freshness", "status": "checked",
             "fresh_count": sum(1 for row in quality_rows if row["status"] == fr.FRESH),
             "stale_count": len(stale_sources),
             "unavailable_count": len(unavailable_sources),
             "unknown_count": len(unknown_sources)},
        ],
        "stale": stale_sources,
        "unavailable": unavailable_sources,
        "unknown": unknowns,
        "rule": "UNKNOWN/unavailable is not zero; returned rows are not a total.",
    }
    ownership = {
        "goals": {"canonical_owner": "University OS / User",
                  "source_of_truth": "personal context", "authority": "user-confirmed"},
        "projects": {"canonical_owner": "University OS / User",
                     "source_of_truth": "University OS projects collection",
                     "authority": "user-owned"},
        "tasks": {
            "canonical_owner": "Cairn for operational tasks; University OS for local task records",
            "source_of_truth": "Cairn task store + University OS local task store (kept separate)",
            "read_projection": "external_tasks is read-only and is not copied into local tasks",
        },
    }

    packet = {
        "schema": "uos.agent_context.v1",
        "request": request,
        "intent": intent,
        "intent_hits": cls["hits"],
        "state": state,
        "goals": goals,
        "constraints": constraints,
        "projects": projects,
        "goal_sources": {
            "canonical": "University OS / User",
            "total_count": len(all_goals), "returned_count": len(goals),
            "truncated": len(all_goals) > len(goals),
        },
        "project_sources": {
            "canonical": "University OS / User",
            "total_count": len(active_projects), "returned_count": len(projects),
            "truncated": len(active_projects) > len(projects),
        },
        "tasks": [{"id": t["id"], "title": t.get("title"), "due_at": t.get("due_at"),
                   "priority": t.get("priority"), "status": t.get("status"),
                   "criteria_count": len(t.get("completion_criteria") or [])} for t in tasks],
        "task_sources": {
            "local": {"label": "University OS 本地任务", "count": len(open_tasks),
                      "meaning": "本系统自己管的任务：可以被 task.update / 判据评估"},
            "external": {"label": "Cairn 任务（只读）", "count": external.get("count"),
                         "available": bool(external.get("available")),
                         "total_count": external.get("total_count"),
                         "returned_count": external.get("returned_count"),
                         "page_size": external.get("page_size"),
                         "truncated": bool(external.get("truncated")),
                         "queried_at": external.get("queried_at"),
                         "freshness": external.get("freshness"),
                         "meaning": "在 Cairn 里：本系统**不复制、不修改**，只读快照"},
        },
        "external_tasks": {"source": "Cairn", "available": bool(external.get("available")),
                           "asked": bool(external.get("asked")),
                           "reason": external.get("reason"),
                           "count": external.get("count"),
                           "total_count": external.get("total_count"),
                           "returned_count": external.get("returned_count"),
                           "page_size": external.get("page_size"),
                           "truncated": bool(external.get("truncated")),
                           "items": external.get("items") or [],
                           "id_basis": external.get("id_basis")},
        "relevant_memory": memory_hits,
        "relevant_evidence": evidence_hits,
        "freshness": freshness_data,
        "data_quality": data_quality,
        "state_ownership": ownership,
        "unknowns": unknowns,
        "conflicts": conflicts,
        "context": selected,
        "sync": {"policy": decision["policy"], "reason": decision["reason"],
                 "synced": synced, "skipped": decision["skipped"],
                 "result": sync_result},
        "permission": {"read": True, "propose": "allowed",
                       "confirm_required": ["fact", "preference", "goal", "constraint",
                                            "decision", "memory"]},
        "as_of": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat(),
    }
    return packet


def render(packet: dict) -> str:
    """人类可读版（Markdown）。机器接口是 JSON。"""
    lines = [f"# Context Packet：{packet['request']}",
             f"- 意图：{packet['intent']}（命中 {packet.get('intent_hits') or '无'}）",
             f"- 同步：{packet['sync']['policy']} —— {packet['sync']['reason']}"
             + (f"（同步了 {', '.join(packet['sync']['synced'])}）"
                if packet["sync"]["synced"] else ""),
             "",
             "## 新鲜度", "```", fr.render(packet["freshness"]), "```", "",
             f"## 目标（{len(packet['goals'])}）"]
    lines += [f"- {g.get('title')}" for g in packet["goals"]] or ["- （无）"]
    lines += ["", f"## 约束（{len(packet['constraints'])}）"]
    lines += [f"- {c.get('content')}" for c in packet["constraints"]] or ["- （无）"]
    lines += ["", f"## 相关任务（{len(packet['tasks'])}）"]
    for t in packet["tasks"]:
        lines.append(f"- {t['title']}"
                     + (f"（截止 {t['due_at']}）" if t.get("due_at") else "")
                     + f"  判据 {t['criteria_count']} 条")
    if not packet["tasks"]:
        lines.append("- （无）")
    ext = packet.get("external_tasks") or {}
    if ext.get("asked"):
        head = (f"（只读，{ext.get('count')} 条）" if ext.get("available") else "（不可用）")
        lines += ["", f"## 外部任务：Cairn {head}"]
        if ext.get("available"):
            for it in ext.get("items") or []:
                lines.append(f"- {it['title']}"
                             + (f"（截止 {it['due_at']}）" if it.get("due_at") else ""))
        else:
            lines.append(f"- ⚠️ 查询失败/不可用：{ext.get('reason')} —— 不等于「没有任务」")
    lines += ["", f"## 相关记忆（{len(packet['relevant_memory'])}）"]
    for m in packet["relevant_memory"]:
        lines.append(f"- ({m['score']}) {m['content']}")
    if not packet["relevant_memory"]:
        lines.append("- （无）")
    lines += ["", f"## 相关证据（{len(packet['relevant_evidence'])}）"]
    for e in packet["relevant_evidence"]:
        lines.append(f"- [{e['timestamp']}] {e['source_type']}/{e['source']} · {e['event']}"
                     f"（{e['confidence']}）")
    if not packet["relevant_evidence"]:
        lines.append("- （无）")
    lines += ["", f"## 不知道的事（{len(packet['unknowns'])}）"]
    lines += [f"- {u}" for u in packet["unknowns"]] or ["- （无）"]
    lines += ["", f"## 冲突（{len(packet['conflicts'])}）"]
    lines += [f"- [{c['kind']}] {c['content']}" for c in packet["conflicts"]] or ["- （无）"]
    return "\n".join(lines)

