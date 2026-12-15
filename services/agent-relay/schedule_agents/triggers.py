"""Autonomous triggers for the collab loop (Phase C3).

Two trigger families:

* **event** — intake lines carrying ``trigger: {kind:"event", name}`` emitted by
  Cairn (Canvas/DDL bridge, new Research Topic, imported literature).  The
  trigger gate decides from ``collab-config.triggers`` whether to dispatch.
* **schedule** — local-time patrol rules (morning/evening look-ahead for
  unscheduled tasks; periodic literature triage).  A due rule appends a
  deterministic intake line so it travels the exact same dispatcher →
  deterministic validator → risk policy / approval inbox path as manual work.

Trigger state is stored in ``<writeback>/schedule_loop/trigger_state.json`` and
survives restarts.  Damaged state fails closed for schedule triggers.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import pathlib
import time

from .roles import parse_iso, parse_tz_offset

TRIGGER_STATE_SCHEMA = "personal-os.collab.trigger-state.v1"
INTAKE_SCHEMA = "personal-os.schedule-loop.intake.v1"
DEFAULT_TZ = "+08:00"
MAX_DAILY_CAP = 50
UNAVAILABLE_RETRY_SECONDS = 300


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())


def is_trigger_line(line: dict) -> bool:
    return isinstance(line, dict) and isinstance(line.get("trigger"), dict)


def trigger_enabled(config: dict, trigger: dict | None, *, env=None) -> bool:
    """Evaluate the trigger switches (single policy gate inside Agent Relay)."""
    if not isinstance(trigger, dict):
        return False
    cfg = (config or {}).get("triggers") if isinstance(config, dict) else {}
    cfg = cfg if isinstance(cfg, dict) else {}
    if cfg.get("enabled", True) is False:
        return False
    kind = str(trigger.get("kind") or "").strip()
    name = str(trigger.get("name") or "").strip()
    if kind == "event":
        event = cfg.get("event") if isinstance(cfg.get("event"), dict) else {}
        value = event.get(name, False)
        if name == "canvas_ddl" and value is None:
            env = env if env is not None else os.environ
            return str(env.get("SCHEDULE_LOOP_BRIDGE") or "").strip().lower() in {"on", "1", "true"}
        return value is True
    if kind == "schedule":
        schedule = cfg.get("schedule") if isinstance(cfg.get("schedule"), dict) else {}
        rule = schedule.get(name) if isinstance(schedule.get(name), dict) else {}
        return rule.get("enabled") is True
    return False


def state_path(writeback_dir) -> pathlib.Path:
    return pathlib.Path(writeback_dir) / "schedule_loop" / "trigger_state.json"


def _default_state() -> dict:
    return {
        "schema": TRIGGER_STATE_SCHEMA,
        "rules": {},
        "daily": {"date": "", "count": 0},
    }


class TriggerStateStore:
    def __init__(self, path) -> None:
        self.path = pathlib.Path(path)
        self.corrupt = False
        self.data = self._load()

    def _load(self) -> dict:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return _default_state()
        except (OSError, ValueError):
            self.corrupt = True
            return _default_state()
        if (
            not isinstance(raw, dict)
            or raw.get("schema") != TRIGGER_STATE_SCHEMA
            or not isinstance(raw.get("rules"), dict)
            or not isinstance(raw.get("daily"), dict)
        ):
            self.corrupt = True
            return _default_state()
        return raw

    def rule(self, name: str) -> dict:
        value = self.data["rules"].get(name)
        return value if isinstance(value, dict) else {}

    def set_rule(self, name: str, **fields) -> None:
        rule = self.data["rules"].get(name)
        if not isinstance(rule, dict):
            rule = {}
            self.data["rules"][name] = rule
        rule.update(fields)

    def fired_today(self, day: str) -> int:
        daily = self.data.get("daily") or {}
        if daily.get("date") != day:
            self.data["daily"] = {"date": day, "count": 0}
            return 0
        try:
            return int(daily.get("count") or 0)
        except (TypeError, ValueError):
            return 0

    def increment_today(self, day: str, by: int = 1) -> int:
        count = self.fired_today(day) + by
        self.data["daily"] = {"date": day, "count": count}
        return count

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(
            json.dumps(self.data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        last_error = None
        for attempt in range(5):
            try:
                tmp.replace(self.path)
                return
            except OSError as exc:
                last_error = exc
                time.sleep(0.05 * (attempt + 1))
        raise last_error  # type: ignore[misc]


def _to_local(now, tz: str) -> dt.datetime:
    if isinstance(now, str):
        parsed = parse_iso(now)
    elif isinstance(now, dt.datetime):
        parsed = now
    else:
        parsed = dt.datetime.now(dt.timezone.utc)
    if parsed is None:
        parsed = dt.datetime.now(dt.timezone.utc)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(parse_tz_offset(tz or DEFAULT_TZ))


def _hhmm(text: str):
    try:
        hours, minutes = str(text).strip().split(":")
        hour, minute = int(hours), int(minutes)
    except (TypeError, ValueError):
        return None
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return hour, minute


def due_patrol_window(times, now, tz: str = DEFAULT_TZ) -> str | None:
    """Return the most recent due ``YYYY-MM-DDTHH:MM`` window for today (or None)."""
    local = _to_local(now, tz)
    candidates = []
    for text in times or []:
        clock = _hhmm(text)
        if not clock:
            continue
        hour, minute = clock
        candidate = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if local >= candidate:
            candidates.append((candidate, f"{local.date().isoformat()}T{hour:02d}:{minute:02d}"))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def interval_due(last_run: str | None, interval_hours: float, now_dt: dt.datetime) -> bool:
    if not last_run:
        return True
    parsed = parse_iso(last_run)
    if parsed is None:
        return True
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return now_dt >= parsed + dt.timedelta(hours=float(interval_hours))


def select_unscheduled_tasks(store, *, now_dt: dt.datetime, horizon_hours: int, limit: int = 20) -> list[dict]:
    blocks = store.list_blocks()
    scheduled_ids = {block.get("task_id") for block in blocks if block.get("task_id")}
    end = now_dt + dt.timedelta(hours=int(horizon_hours))
    selected = []
    for task in store.list_tasks():
        if task.get("task_id") in scheduled_ids:
            continue
        if task.get("execution_status") not in ("Pending", "InProgress", "Blocked"):
            continue
        deadline = parse_iso(task.get("deadline"))
        if deadline is None:
            continue
        if deadline.tzinfo is None:
            deadline = deadline.replace(tzinfo=now_dt.tzinfo)
        if now_dt <= deadline <= end:
            selected.append(task)
    selected.sort(key=lambda task: str(task.get("deadline") or ""))
    return selected[: max(1, int(limit))]


def _trigger_id(prefix: str, anchor: str) -> str:
    digest = hashlib.sha256(anchor.encode("utf-8")).hexdigest()[:20]
    return f"trg_{prefix}_{digest}"


def append_intake_line(intake_path, line: dict) -> None:
    path = pathlib.Path(intake_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(line, ensure_ascii=False) + "\n")
        handle.flush()


def build_patrol_line(window_key: str, horizon_hours: int, task_ids: list[str], ts: str) -> dict:
    return {
        "schema": INTAKE_SCHEMA,
        "id": _trigger_id("schedule_patrol", f"{window_key}:{horizon_hours}"),
        "ts": ts,
        "source": "trigger:schedule-patrol",
        "task_type": "schedule",
        "text": f"定时巡检：未来 {int(horizon_hours)} 小时内有 {len(task_ids)} 项未排程任务，请给出最小扰动排程建议。",
        "trigger": {"kind": "schedule", "name": "schedule_patrol", "window": window_key},
        "payload": {
            "trigger": "schedule_patrol",
            "horizon_hours": int(horizon_hours),
            "task_ids": list(task_ids),
        },
    }


def build_literature_triage_line(items: list[dict], window: str, ts: str) -> dict:
    titles = "、".join(str(item.get("title") or "")[:60] for item in items[:5])
    literature_ids = [str(item.get("id")) for item in items if item.get("id")]
    project_ids = sorted({str(item.get("project_id")) for item in items if item.get("project_id")})
    return {
        "schema": INTAKE_SCHEMA,
        "id": _trigger_id("literature_triage", window + ":" + ",".join(literature_ids)),
        "ts": ts,
        "source": "trigger:literature-triage",
        "task_type": "research",
        "text": f"定期整理未处理文献（{len(items)} 篇）：{titles}。请生成文献整理草案与联动日程建议。",
        "trigger": {"kind": "schedule", "name": "literature_triage", "window": window},
        "payload": {
            "trigger": "literature_triage",
            "literature_ids": literature_ids,
            "project_ids": project_ids,
            "items": [
                {"id": item.get("id"), "title": str(item.get("title") or "")[:160], "project_id": item.get("project_id")}
                for item in items[:10]
            ],
        },
    }


def tick(
    *,
    store,
    config: dict,
    writeback_dir,
    intake_path,
    uos_reader=None,
    now=None,
    tz: str | None = None,
    env=None,
    max_runs_per_tick: int | None = None,
) -> dict:
    """Evaluate schedule triggers once and append due TaskEnvelope intake lines."""
    cfg = (config or {}).get("triggers") if isinstance(config, dict) else {}
    cfg = cfg if isinstance(cfg, dict) else {}
    result = {"schedule_fired": 0, "noop": [], "skipped": []}
    if cfg.get("enabled", True) is False:
        result["skipped"].append("master-disabled")
        return result
    tz_value = tz or str(cfg.get("timezone") or DEFAULT_TZ)
    now_dt = _to_local(now if now is not None else dt.datetime.now(dt.timezone.utc), tz_value)
    ts = now_dt.astimezone(dt.timezone.utc).isoformat(timespec="seconds")
    limits = cfg.get("limits") if isinstance(cfg.get("limits"), dict) else {}
    try:
        tick_limit = int(max_runs_per_tick or limits.get("max_runs_per_tick") or 5)
    except (TypeError, ValueError):
        tick_limit = 5
    tick_limit = max(1, min(5, tick_limit))
    try:
        daily_cap = max(0, min(MAX_DAILY_CAP, int(limits.get("max_proposals_per_day", 10))))
    except (TypeError, ValueError):
        daily_cap = 10
    state = TriggerStateStore(state_path(writeback_dir))
    if state.corrupt:
        result["corrupt"] = True
        return result
    schedule_cfg = cfg.get("schedule") if isinstance(cfg.get("schedule"), dict) else {}
    day_key = now_dt.date().isoformat()
    fired = 0
    changed = False
    fired_today = state.fired_today(day_key)

    patrol = schedule_cfg.get("schedule_patrol") if isinstance(schedule_cfg.get("schedule_patrol"), dict) else {}
    if patrol.get("enabled") is True:
        window = due_patrol_window(patrol.get("times") or [], now_dt, tz_value)
        rule = state.rule("schedule_patrol")
        if window and rule.get("last_window") != window:
            if fired >= tick_limit or fired_today >= daily_cap:
                state.set_rule("schedule_patrol", last_result="skipped:daily-cap", last_checked_at=ts)
                result["skipped"].append("schedule_patrol:daily-cap")
                changed = True
            else:
                try:
                    horizon = int(patrol.get("horizon_hours") or 48)
                except (TypeError, ValueError):
                    horizon = 48
                horizon = max(6, min(168, horizon))
                tasks = select_unscheduled_tasks(store, now_dt=now_dt, horizon_hours=horizon)
                if tasks:
                    line = build_patrol_line(window, horizon, [task["task_id"] for task in tasks], ts)
                    append_intake_line(intake_path, line)
                    fired += 1
                    fired_today += 1
                    changed = True
                    state.set_rule(
                        "schedule_patrol",
                        last_window=window,
                        last_fired_at=ts,
                        last_result=f"fired:{len(tasks)}",
                        last_line_id=line["id"],
                    )
                    result["schedule_fired"] += 1
                else:
                    state.set_rule(
                        "schedule_patrol",
                        last_window=window,
                        last_checked_at=ts,
                        last_result="noop:no-unscheduled-tasks",
                    )
                    result["noop"].append("schedule_patrol")
                    changed = True

    triage = schedule_cfg.get("literature_triage") if isinstance(schedule_cfg.get("literature_triage"), dict) else {}
    if triage.get("enabled") is True:
        rule = state.rule("literature_triage")
        try:
            interval_hours = max(1, min(168, int(triage.get("interval_hours") or 24)))
        except (TypeError, ValueError):
            interval_hours = 24
        try:
            batch_limit = max(1, min(20, int(triage.get("batch_limit") or 10)))
        except (TypeError, ValueError):
            batch_limit = 10
        due = interval_due(rule.get("last_run_at"), interval_hours, now_dt.astimezone(dt.timezone.utc))
        if due:
            # Avoid subprocess storms when the UOS reader is unavailable.
            checked = parse_iso(rule.get("last_checked_at"))
            recently_checked = bool(
                checked
                and (now_dt.astimezone(dt.timezone.utc) - checked).total_seconds() < UNAVAILABLE_RETRY_SECONDS
            )
            if rule.get("last_result") == "noop:reader-unavailable" and recently_checked:
                due = False
        if due and (fired >= tick_limit or fired_today >= daily_cap):
            state.set_rule("literature_triage", last_result="skipped:daily-cap", last_checked_at=ts)
            result["skipped"].append("literature_triage:daily-cap")
            changed = True
        elif due:
            inbox = None
            if callable(uos_reader):
                try:
                    inbox = uos_reader(limit=batch_limit)
                except Exception:
                    inbox = None
            if not isinstance(inbox, dict) or inbox.get("ok") is False:
                state.set_rule(
                    "literature_triage",
                    last_result="noop:reader-unavailable",
                    last_checked_at=ts,
                )
                result["noop"].append("literature_triage:reader-unavailable")
                changed = True
            else:
                items = inbox.get("items") if isinstance(inbox.get("items"), list) else []
                window = now_dt.isoformat(timespec="seconds")
                if items:
                    line = build_literature_triage_line(items[:batch_limit], window, ts)
                    append_intake_line(intake_path, line)
                    fired += 1
                    fired_today += 1
                    changed = True
                    state.set_rule(
                        "literature_triage",
                        last_run_at=ts,
                        last_fired_at=ts,
                        last_result=f"fired:{len(items[:batch_limit])}",
                        last_line_id=line["id"],
                    )
                    result["schedule_fired"] += 1
                else:
                    state.set_rule(
                        "literature_triage",
                        last_run_at=ts,
                        last_checked_at=ts,
                        last_result="noop:no-unprocessed-literature",
                    )
                    result["noop"].append("literature_triage")
                    changed = True
    if changed:
        state.data["daily"] = {"date": day_key, "count": fired_today}
        try:
            state.save()
        except OSError:
            pass
    return result
