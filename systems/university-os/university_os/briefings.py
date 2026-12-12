"""Briefing artifacts and their bounded automatic schedule.

Briefings are derived UOS artifacts.  They reference tasks, observations and
evidence by ID; they are not a second task, notification or evidence store.
Generation deliberately reuses ``daily_review``, ``evening`` and the existing
workflow runner.
"""
from __future__ import annotations

import datetime as dt
import json
import pathlib

from . import config
from .store import Collection, LOCAL_TZ, now_iso, uid

MORNING = "MORNING"
EVENING = "EVENING"
KINDS = (MORNING, EVENING)

READY = "READY"
PARTIAL = "PARTIAL"
STALE = "STALE"
FAILED = "FAILED"
NOT_GENERATED = "NOT_GENERATED"
STATUSES = (READY, PARTIAL, STALE, FAILED, NOT_GENERATED)

WORKFLOW_BY_KIND = {
    MORNING: "morning_review",
    EVENING: "evening_review",
}

DEFAULT_SCHEDULE = {
    "enabled": True,
    "morning": "07:00",
    "evening": "21:00",
}

REQUIRED_FIELDS = (
    "briefing_id", "kind", "target_date", "generated_at", "status", "summary",
    "top_items", "changes", "actions_actually_executed", "risks",
    "recommendations", "pending_user_decisions", "source_refs", "evidence_refs",
    "generation_run_id",
)


def _base(data_dir=None) -> pathlib.Path:
    return pathlib.Path(data_dir or config.data_dir())


def normalize_kind(kind: str) -> str:
    value = str(kind or "").strip().upper()
    aliases = {"morning": MORNING, "evening": EVENING}
    value = aliases.get(value.lower(), value)
    if value not in KINDS:
        raise ValueError(f"kind 只能是 MORNING 或 EVENING，收到 {kind!r}")
    return value


def _date(value: str = "", *, now: dt.datetime | None = None) -> str:
    if value:
        return dt.date.fromisoformat(str(value)[:10]).isoformat()
    moment = now or dt.datetime.now(LOCAL_TZ)
    return moment.astimezone(LOCAL_TZ).date().isoformat()


def _local_date(value: str) -> str:
    try:
        moment = dt.datetime.fromisoformat(str(value or ""))
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=dt.timezone.utc)
        return moment.astimezone(LOCAL_TZ).date().isoformat()
    except (TypeError, ValueError):
        return ""


def schedule(data_dir=None) -> dict:
    """Read the small optional override file; defaults are code, not hidden state."""
    path = _base(data_dir) / "store" / "briefing_schedule.json"
    raw = dict(DEFAULT_SCHEDULE)
    if path.is_file():
        try:
            override = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(override, dict):
                raw.update({k: override[k] for k in DEFAULT_SCHEDULE if k in override})
        except (OSError, ValueError):
            raw["config_error"] = f"无法读取 {path}"
    for kind in ("morning", "evening"):
        value = str(raw.get(kind) or DEFAULT_SCHEDULE[kind])
        try:
            dt.time.fromisoformat(value)
        except ValueError:
            raw["config_error"] = f"{kind} 时间格式应为 HH:MM，收到 {value!r}"
            raw[kind] = DEFAULT_SCHEDULE[kind]
    return {
        "schema": "uos.briefing_schedule.v1",
        "enabled": bool(raw.get("enabled", True)),
        "morning": str(raw["morning"]),
        "evening": str(raw["evening"]),
        "config_path": str(path),
        "config_error": str(raw.get("config_error") or ""),
    }


def scheduled_at(kind: str, target_date: str, data_dir=None) -> dt.datetime:
    cfg = schedule(data_dir)
    parsed = dt.time.fromisoformat(cfg[str(kind).lower()])
    day = dt.date.fromisoformat(target_date)
    return dt.datetime.combine(day, parsed, tzinfo=LOCAL_TZ)


def _blank(kind: str, target_date: str) -> dict:
    return {
        "briefing_id": "",
        "schema": "uos.briefing.v1",
        "kind": kind,
        "target_date": target_date,
        "generated_at": "",
        "status": NOT_GENERATED,
        "summary": "",
        "top_items": [],
        "changes": [],
        "actions_actually_executed": [],
        "risks": [],
        "recommendations": [],
        "pending_user_decisions": [],
        "source_refs": [],
        "evidence_refs": [],
        "generation_run_id": "",
        "report_path": "",
        "source_health": [],
        "completion_states": [],
        "unknowns": [],
    }


class BriefingStore:
    def __init__(self, data_dir=None):
        self.col = Collection(_base(data_dir) / "store" / "briefings.json")

    def all(self) -> list[dict]:
        return sorted(self.col.all(), key=lambda row: (
            str(row.get("target_date") or ""),
            str(row.get("generated_at") or ""),
        ), reverse=True)

    def get(self, briefing_id: str) -> dict | None:
        return self.col.get(briefing_id)

    def latest(self, kind: str, target_date: str) -> dict | None:
        rows = [row for row in self.col.all()
                if row.get("kind") == kind and row.get("target_date") == target_date]
        rows.sort(key=lambda row: str(row.get("generated_at") or ""), reverse=True)
        return rows[0] if rows else None

    def put(self, record: dict) -> dict:
        if not record.get("briefing_id"):
            record["briefing_id"] = uid("brief")
        if not record.get("id"):
            record["id"] = record["briefing_id"]
        for field in REQUIRED_FIELDS:
            if field not in record:
                record[field] = [] if field.endswith(("s", "refs")) else ""
        return self.col.put(record)

    def query(self, kind: str, target_date: str, *, now: dt.datetime | None = None) -> dict:
        row = self.latest(kind, target_date)
        if not row:
            missing = _blank(kind, target_date)
            missing["unknowns"] = ["该日期尚无生成记录；这是 NOT_GENERATED，不代表当天没有事项"]
            return missing
        out = dict(row)
        moment = now or dt.datetime.now(LOCAL_TZ)
        try:
            generated = dt.datetime.fromisoformat(str(out.get("generated_at")))
            if generated.tzinfo is None:
                generated = generated.replace(tzinfo=dt.timezone.utc)
            age_hours = (moment.astimezone(dt.timezone.utc) - generated.astimezone(
                dt.timezone.utc)).total_seconds() / 3600
            out["age_hours"] = round(max(0.0, age_hours), 1)
            if out.get("status") == READY and target_date == moment.astimezone(
                    LOCAL_TZ).date().isoformat() and age_hours > 12:
                out["status"] = STALE
                out["unknowns"] = list(dict.fromkeys(
                    list(out.get("unknowns") or []) +
                    ["简报超过 12 小时未重新生成；旧内容没有被当成当前事实"]))
        except (TypeError, ValueError):
            out["status"] = STALE
            out["unknowns"] = list(out.get("unknowns") or []) + ["generated_at 无法解析"]
        return out

    def attach_generation_evidence(self, generation_run_id: str, evidence_ids: list[str]) -> list[dict]:
        changed = []
        for row in self.col.all():
            if row.get("generation_run_id") != generation_run_id:
                continue
            refs = list(row.get("evidence_refs") or [])
            for evidence_id in evidence_ids:
                if evidence_id and evidence_id not in refs:
                    refs.append(evidence_id)
            row["evidence_refs"] = refs
            row["generation_evidence_refs"] = list(dict.fromkeys(evidence_ids))
            changed.append(self.col.put(row))
        return changed


def _observation_context(svc, target_date: str, kind: str
                         ) -> tuple[list[dict], list[dict], dict, list[dict]]:
    from .observations import ObservationRunStore, ObservationStore

    data_dir = getattr(svc, "data_dir", None)
    runs = ObservationRunStore(data_dir).tail(100)
    try:
        day = dt.date.fromisoformat(target_date)
        day_start = dt.datetime.combine(
            day, dt.time.min, tzinfo=LOCAL_TZ
        ).astimezone(dt.timezone.utc).isoformat()
    except ValueError:
        day_start = f"{target_date}T00:00:00+08:00"
    since = day_start
    window_source = "local_day_start"
    prior_kind = MORNING if str(kind).upper() == EVENING else EVENING
    prior = BriefingStore(data_dir).latest(prior_kind, target_date) \
        if str(kind).upper() == EVENING else None
    if prior and str(prior.get("generated_at") or "") > since:
        since = str(prior["generated_at"])
        window_source = f"last_{prior_kind.lower()}_briefing"
    latest = runs[0] if runs else {}
    for run in runs:
        if run.get("status") in ("SUCCESS", "PARTIAL"):
            latest = run
            break
    changes = []
    observation_rows = ObservationStore(data_dir).all()
    for row in observation_rows:
        changed_at = str(row.get("last_changed_at") or row.get("observed_at") or "")
        if changed_at < since:
            continue
        if changed_at and _local_date(changed_at) != target_date:
            continue
        changes.append({
            "observation_id": row.get("id"),
            "change_type": row.get("change_type"),
            "title": row.get("title"),
            "summary": row.get("summary"),
            "observed_at": row.get("observed_at"),
            "status": row.get("status"),
            "source_ref": str(row.get("source") or ""),
            "task_ref": str(row.get("related_task_ref") or ""),
            "canonical_item_id": str(row.get("canonical_item_id") or ""),
            "evidence_refs": list(row.get("evidence_refs") or []),
            "possible_deadline": row.get("possible_deadline"),
        })
    open_candidates = [
        row for row in observation_rows
        if row.get("status") in ("ACTIVE", "ACKNOWLEDGED", "ACTIONABLE", "SCHEDULED")
        and (row.get("possible_task") or row.get("possible_deadline"))
    ]
    if latest:
        health = list(latest.get("source_results") or [])
    else:
        from .protocol.freshness import source_freshness
        health = [{
            "source_id": row.get("source"),
            "status": "SUCCESS" if row.get("freshness") == "fresh" else "BLOCKED",
            "ok": row.get("freshness") == "fresh",
            "error": "" if row.get("freshness") == "fresh" else row.get("freshness"),
            "last_success_at": row.get("last_successful_pull") or "",
            "content_freshness": row.get("content_freshness"),
            "completeness": row.get("completeness"),
        } for row in source_freshness(svc).get("sources") or []]
    meta = {
        "last_observation_run_id": latest.get("run_id") or "",
        "last_observation_finished_at": latest.get("finished_at") or "",
        "last_success_at": latest.get("last_success_at") or "",
        "trigger_type": latest.get("trigger_type") or "",
        "source_health": health,
        "window_start": since,
        "window_source": window_source,
    }
    return changes[:50], health, meta, open_candidates


def _receipts(svc, target_date: str) -> list[dict]:
    out = []
    for ev in svc.evidence.all():
        if ev.get("event") != "execution_receipt":
            continue
        observed_at = str(ev.get("created_at") or ev.get("timestamp") or "")
        if _local_date(observed_at) != target_date:
            continue
        data = ev.get("data") or {}
        out.append({
            "receipt_id": ev.get("id"),
            "executor": data.get("executor") or ev.get("source"),
            "action_ref": data.get("action_ref") or ev.get("subject"),
            "result": data.get("result") or "",
            "status": data.get("status") or "",
            "raw_ref": data.get("raw_ref") or "",
            "evidence_ref": ev.get("id"),
        })
    return out


def _task_item(row: dict, *, why: str, next_step: str) -> dict:
    ref = str(row.get("ref") or row.get("external_id") or row.get("id") or "")
    return {
        "title": row.get("title") or "（未命名事项）",
        "why": why,
        "next_step": next_step,
        "task_ref": ref,
        "source_ref": "cairn:tasks",
        "evidence_refs": list(row.get("evidence") or []),
    }


def _observation_item(row: dict) -> dict:
    deadline = row.get("possible_deadline") or {}
    deadline_text = " ".join(
        str(item) for item in (deadline.get("date"), deadline.get("time")) if item
    )
    return {
        "title": row.get("title") or row.get("summary") or "（无标题观察）",
        "why": (
            "已注册来源出现了与个人上下文相关的规范化变化"
            + (f"；可能截止 {deadline_text}" if deadline_text else "")
        ),
        "next_step": "核实来源并决定是否保留、改期或采取需要批准的动作",
        "task_ref": row.get("related_task_ref") or row.get("task_ref") or "",
        "canonical_item_id": row.get("canonical_item_id") or "",
        "source_ref": str(row.get("source") or row.get("source_ref") or ""),
        "evidence_refs": list(row.get("evidence_refs") or []),
        "possible_deadline": deadline or None,
    }


def _task_ref_key(value) -> str:
    text = str(value or "").strip()
    if text.startswith("ext:cairn:task:"):
        return "cairn:" + text[len("ext:cairn:task:"):]
    if text.startswith("uos:task:"):
        return "uos:" + text[len("uos:task:"):]
    if text.startswith("cairn:"):
        return text
    return "cairn:" + text if text else ""


def _merge_top(items: list[dict], limit: int = 3) -> list[dict]:
    merged = []
    by_title: dict[str, dict] = {}
    by_task_ref: dict[str, dict] = {}
    by_canonical: dict[str, dict] = {}
    for item in items:
        key = " ".join(str(item.get("title") or "").lower().split())
        task_ref = _task_ref_key(item.get("task_ref"))
        canonical = str(item.get("canonical_item_id") or "")
        current = (
            by_task_ref.get(task_ref) if task_ref
            else None
        ) or (
            by_canonical.get(canonical) if canonical
            else None
        ) or (by_title.get(key) if key else None)
        if current:
            current["evidence_refs"] = list(dict.fromkeys(
                list(current.get("evidence_refs") or []) +
                list(item.get("evidence_refs") or [])))
            if item.get("task_ref") and not current.get("task_ref"):
                current["task_ref"] = item["task_ref"]
            if item.get("possible_deadline") and not current.get("possible_deadline"):
                current["possible_deadline"] = item["possible_deadline"]
                current["why"] = (str(current.get("why") or "") + "；"
                                  + str(item.get("why") or "")).strip("；")
            if item.get("canonical_item_id") and not current.get("canonical_item_id"):
                current["canonical_item_id"] = item["canonical_item_id"]
            if item.get("source_ref") and not current.get("source_ref"):
                current["source_ref"] = item["source_ref"]
            if task_ref:
                by_task_ref[task_ref] = current
            if canonical:
                by_canonical[canonical] = current
            continue
        item["evidence_refs"] = list(dict.fromkeys(item.get("evidence_refs") or []))
        merged.append(item)
        if key:
            by_title[key] = item
        if task_ref:
            by_task_ref[task_ref] = item
        if canonical:
            by_canonical[canonical] = item
    return merged[:max(0, int(limit))]


def _source_risks(health: list[dict], unknowns: list[str]) -> list[dict]:
    risks = [{"kind": "evidence_gap", "detail": text, "source_ref": "", "evidence_refs": []}
             for text in unknowns]
    for row in health:
        if row.get("ok"):
            continue
        risks.append({
            "kind": "source_error",
            "detail": f"{row.get('source_id')}: {row.get('error') or row.get('status')}",
            "source_ref": str(row.get("source_id") or ""),
            "evidence_refs": [],
        })
    return risks


def _refs(items: list[dict], key: str) -> list[str]:
    return sorted({str(item.get(key) or "") for item in items if item.get(key)})


def _evidence_refs(*groups) -> list[str]:
    refs = []
    for group in groups:
        for item in group or []:
            if isinstance(item, str):
                refs.append(item)
            elif isinstance(item, dict):
                refs.extend(str(x) for x in item.get("evidence_refs") or [] if x)
                refs.extend(str(x) for x in item.get("evidence") or [] if x)
    return list(dict.fromkeys(refs))


def build_morning_record(
    svc,
    *,
    target_date: str,
    base: dict,
    daily: dict,
    report_path: str,
    generation_run_id: str,
) -> dict:
    daily_data = daily.get("data") or {}
    yesterday = daily_data.get("yesterday") or {}
    today = daily_data.get("today") or {}
    changes, health, obs_meta, open_candidates = _observation_context(
        svc, target_date, MORNING)
    observation_items = []
    seen_observation_ids = set()
    for row in changes + open_candidates:
        observation_id = str(row.get("observation_id") or row.get("id") or "")
        if observation_id in seen_observation_ids:
            continue
        seen_observation_ids.add(observation_id)
        if row.get("status") in ("ACTIONABLE", "ACTIVE", "ACKNOWLEDGED", "SCHEDULED"):
            observation_items.append(_observation_item(row))
    items = list(observation_items)
    for row in today.get("overdue") or []:
        items.append(_task_item(
            row, why=f"已逾期；截止 {row.get('due')}",
            next_step="今天推进，或明确决定改期；系统不会代改 Cairn"))
    for row in today.get("due_today") or []:
        items.append(_task_item(
            row, why=f"今天到期；优先级 P{row.get('priority', '?')}",
            next_step="确认当前进度和今天可完成的最小一步"))
    for row in yesterday.get("missed") or []:
        items.append(_task_item(
            row, why=f"昨日未完成；截止 {row.get('due')}",
            next_step="决定今天补做、拆分或改期"))
    unknowns = list(dict.fromkeys(
        list(daily_data.get("yesterday", {}).get("unknowns") or []) +
        list(daily_data.get("today", {}).get("yesterday", {}).get("unknowns") or [])))
    risks = _source_risks(health, unknowns)
    recommendations = list(today.get("suggestions") or [])
    actions = list(daily.get("actions_proposed") or [])
    receipts = _receipts(svc, target_date)
    completed_evidence = [
        ev_id for row in yesterday.get("completed") or []
        for ev_id in (row.get("evidence") or [])
        if isinstance(ev_id, str)
    ]
    item_evidence = _evidence_refs(items, changes, open_candidates)
    status = PARTIAL if not daily.get("ok") or any(not row.get("ok") for row in health) else READY
    summary = (
        f"{target_date} 早报：昨日计划 {yesterday.get('numbers', {}).get('计划', 0)} 项，"
        f"完成 {yesterday.get('numbers', {}).get('完成', 0)} 项；"
        f"今天需要关注 {len(items)} 项；本轮记录 {len(changes)} 个变化。"
    )
    record = _blank(MORNING, target_date)
    record.update({
        "generated_at": now_iso(),
        "status": status,
        "summary": summary,
        "top_items": _merge_top(items, 3),
        "changes": changes,
        "actions_actually_executed": receipts,
        "risks": risks,
        "recommendations": recommendations[:4],
        "pending_user_decisions": actions,
        "source_refs": sorted(set(
            ["cairn:tasks"] + _refs(changes, "source_ref") +
            [str(row.get("source_id")) for row in health if row.get("source_id")])),
        "evidence_refs": _evidence_refs(completed_evidence, item_evidence, receipts),
        "generation_run_id": generation_run_id,
        "report_path": report_path,
        "source_health": health,
        "observation_run": obs_meta,
        "open_observation_items": len(open_candidates),
        "unknowns": unknowns,
        "morning_data": base.get("data") or {},
    })
    return BriefingStore(getattr(svc, "data_dir", None)).put(record)


def _completion_states(svc, daily: dict, changes: list[dict]) -> list[dict]:
    data = daily.get("data") or {}
    yesterday = data.get("yesterday") or {}
    by_title = {}
    by_task_ref = {}
    for row in changes:
        title = " ".join(str(row.get("title") or "").lower().split())
        if title:
            by_title[title] = row
        task_ref = _task_ref_key(row.get("task_ref"))
        if task_ref:
            by_task_ref[task_ref] = row
    out = []
    for row in yesterday.get("completed") or []:
        title_key = " ".join(str(row.get("title") or "").lower().split())
        evidence = list(row.get("evidence") or [])
        events = []
        for evidence_id in evidence:
            if isinstance(evidence_id, dict):
                events.append(evidence_id.get("event"))
            else:
                ev = svc.evidence.get(evidence_id) if hasattr(svc.evidence, "get") else None
                events.append((ev or {}).get("event"))
        if "user_confirmed_done" in events:
            state = "USER_CONFIRMED"
        elif evidence:
            state = "MACHINE_VERIFIED"
        else:
            state = "STATUS_ONLY"
        out.append({"title": row.get("title"), "task_ref": row.get("ref") or "",
                    "state": state, "evidence_refs": evidence,
                    "reason": "完成权威与直接证据一致" if state == "MACHINE_VERIFIED"
                    else ("用户确认" if state == "USER_CONFIRMED" else
                          "任务状态为完成，但缺少直接证据")})
    for row in yesterday.get("missed") or []:
        title_key = " ".join(str(row.get("title") or "").lower().split())
        obs = by_task_ref.get(_task_ref_key(row.get("ref"))) or by_title.get(title_key)
        out.append({
            "title": row.get("title"), "task_ref": row.get("ref") or "",
            "state": "IN_PROGRESS" if obs else "NOT_COMPLETED",
            "evidence_refs": list((obs or {}).get("evidence_refs") or []),
            "reason": "来源显示仍有进展/未提交" if obs else "任务权威仍显示未完成",
        })
    if not yesterday.get("ok"):
        out.append({"title": "任务完成状态", "task_ref": "", "state": "UNKNOWN",
                    "evidence_refs": [], "reason": "Cairn 任务来源不可用"})
    return out


def build_evening_record(
    svc,
    *,
    target_date: str,
    base: dict,
    brief: dict,
    completion_review: dict,
    report_path: str,
    generation_run_id: str,
) -> dict:
    changes, health, obs_meta, open_candidates = _observation_context(
        svc, target_date, EVENING)
    review_data = completion_review.get("data") or {}
    yesterday = review_data.get("yesterday") or {}
    observation_items = []
    seen_observation_ids = set()
    for row in changes + open_candidates:
        observation_id = str(row.get("observation_id") or row.get("id") or "")
        if observation_id in seen_observation_ids:
            continue
        seen_observation_ids.add(observation_id)
        if row.get("status") in ("ACTIONABLE", "ACTIVE", "ACKNOWLEDGED", "SCHEDULED"):
            observation_items.append(_observation_item(row))
    items = list(observation_items)
    for row in yesterday.get("missed") or []:
        items.append(_task_item(
            row, why=f"今天未完成；截止 {row.get('due')}",
            next_step="记录阻碍原因，并在明天安排最小可完成的一步"))
    unknowns = list(review_data.get("yesterday", {}).get("unknowns") or [])
    risks = _source_risks(health, unknowns)
    for row in yesterday.get("missed") or []:
        if row.get("title"):
            risks.append({"kind": "unfinished_task", "detail": row.get("title"),
                          "source_ref": "cairn:tasks", "evidence_refs": []})
    receipts = _receipts(svc, target_date)
    actions = list(brief.get("actions_proposed") or [])
    recommendations = []
    if yesterday.get("missed"):
        recommendations.append({
            "kind": "plan_unfinished",
            "summary": f"{len(yesterday['missed'])} 项未完成；明天先确认保留/拆分/改期",
            "why": "任务权威显示仍未完成",
            "next_step": "在 Cairn 中确认后，再由 UOS 生成排期建议",
            "confidence": "MEDIUM",
        })
    if any(not row.get("ok") for row in health):
        recommendations.append({
            "kind": "repair_sources",
            "summary": "先恢复失败来源，再判断相关事项是否变化",
            "why": "来源失败不能解释成没有变化",
            "next_step": "查看 observation_runs.jsonl 与来源授权状态",
            "confidence": "HIGH",
        })
    completion_states = _completion_states(svc, completion_review, changes)
    item_evidence = _evidence_refs(items, changes, open_candidates)
    status = PARTIAL if not review_data.get("ok") or any(
        not row.get("ok") for row in health) else READY
    summary = (
        f"{target_date} 晚报：完成 {len(yesterday.get('completed') or [])} 项，"
        f"未完成 {len(yesterday.get('missed') or [])} 项；"
        f"记录 {len(changes)} 个变化，实际回执 {len(receipts)} 条。"
    )
    record = _blank(EVENING, target_date)
    record.update({
        "generated_at": now_iso(),
        "status": status,
        "summary": summary,
        "top_items": _merge_top(items, 3),
        "changes": changes,
        "actions_actually_executed": receipts,
        "risks": risks[:12],
        "recommendations": recommendations,
        "pending_user_decisions": actions,
        "source_refs": sorted(set(
            ["cairn:tasks"] + _refs(changes, "source_ref") +
            [str(row.get("source_id")) for row in health if row.get("source_id")])),
        "evidence_refs": _evidence_refs(completion_states, item_evidence, receipts),
        "generation_run_id": generation_run_id,
        "report_path": report_path,
        "source_health": health,
        "observation_run": obs_meta,
        "open_observation_items": len(open_candidates),
        "completion_states": completion_states,
        "unknowns": unknowns,
        "evening_data": base.get("data") or {},
    })
    return BriefingStore(getattr(svc, "data_dir", None)).put(record)


def record_failure(svc, *, kind: str, target_date: str, generation_run_id: str,
                   error: str) -> dict:
    record = _blank(normalize_kind(kind), target_date)
    record.update({
        "generated_at": now_iso(),
        "status": FAILED,
        "summary": f"{target_date} {kind.lower()} 生成失败：{error}",
        "generation_run_id": generation_run_id,
        "unknowns": [error or "生成失败，未产生可用简报"],
    })
    return BriefingStore(getattr(svc, "data_dir", None)).put(record)


def due_items(now: dt.datetime | None = None, data_dir=None) -> list[dict]:
    from .workflow_runs import WorkflowRunStore

    moment = now or dt.datetime.now(LOCAL_TZ)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=LOCAL_TZ)
    moment = moment.astimezone(LOCAL_TZ)
    cfg = schedule(data_dir)
    if not cfg.get("enabled"):
        return []
    runs = WorkflowRunStore(data_dir).merged()
    due = []
    for kind in KINDS:
        target_date = moment.date().isoformat()
        slot = scheduled_at(kind, target_date, data_dir)
        if moment < slot:
            continue
        workflow = WORKFLOW_BY_KIND[kind]
        key = f"{workflow}@{slot.replace(second=0, microsecond=0).isoformat()}"
        same_slot = [
            row for row in runs
            if str(row.get("idempotency_key") or "") == key
            or str(row.get("idempotency_key") or "").startswith(key + "#v")
        ]
        statuses = [str(row.get("status") or "") for row in same_slot]
        valid_done = []
        for row in same_slot:
            if row.get("status") not in ("done", "skipped"):
                continue
            try:
                started = dt.datetime.fromisoformat(str(row.get("started_at") or ""))
                if started.tzinfo is None:
                    started = started.replace(tzinfo=dt.timezone.utc)
                if started.astimezone(LOCAL_TZ) >= slot:
                    valid_done.append(row)
            except ValueError:
                valid_done.append(row)
        if valid_done:
            continue
        if "running" in statuses:
            continue
        if statuses.count("failed") + statuses.count("timeout") >= 2:
            continue
        version = 1 if not same_slot else len(same_slot) + 1
        due.append({
            "kind": kind,
            "workflow": workflow,
            "target_date": target_date,
            "scheduled_at": slot.isoformat(),
            "attempts": len(statuses),
            "idempotency_key": key,
            "version": version,
        })
    return due


def run_due(svc, *, now: dt.datetime | None = None, isolate: bool = True,
            timeout_sec: int = 600) -> list[dict]:
    """Generate only the current day's missed-or-due slots, at most two attempts."""
    from . import workflow_runner

    results = []
    for item in due_items(now, getattr(svc, "data_dir", None)):
        try:
            rec = workflow_runner.run(
                svc, item["workflow"], scheduled_at=item["scheduled_at"],
                trigger="schedule", isolate=isolate, timeout_sec=timeout_sec,
                date=item["target_date"], version=int(item.get("version") or 1),
            )
            results.append({"kind": item["kind"], "run": rec})
        except Exception as exc:  # noqa: BLE001
            results.append({"kind": item["kind"], "error": f"{type(exc).__name__}: {exc}"})
    return results


def generate_now(svc, kind: str, *, target_date: str = "",
                 timeout_sec: int = 600) -> dict:
    from . import workflow_runner

    normalized = normalize_kind(kind)
    day = _date(target_date)
    slot = scheduled_at(normalized, day, getattr(svc, "data_dir", None))
    rec = workflow_runner.run(
        svc, WORKFLOW_BY_KIND[normalized], scheduled_at=slot.isoformat(),
        trigger="manual-debug", isolate=False, timeout_sec=timeout_sec, date=day)
    return rec


def schedule_status(data_dir=None, *, now: dt.datetime | None = None) -> dict:
    moment = now or dt.datetime.now(LOCAL_TZ)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=LOCAL_TZ)
    cfg = schedule(data_dir)
    today = moment.astimezone(LOCAL_TZ).date().isoformat()
    next_slots = []
    for kind in KINDS:
        slot = scheduled_at(kind, today, data_dir)
        if slot <= moment:
            slot = scheduled_at(
                kind, (moment.astimezone(LOCAL_TZ).date() + dt.timedelta(days=1)).isoformat(),
                data_dir)
        next_slots.append({"kind": kind, "scheduled_at": slot.isoformat()})
    return {
        "schema": "uos.briefing_schedule_status.v1",
        "trigger_mode": "scheduled polling check",
        "schedule": cfg,
        "due_now": due_items(moment, data_dir),
        "next_slots": next_slots,
    }
