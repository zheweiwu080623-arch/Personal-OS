"""Three role-isolated agents for the Mini Collaboration Loop.

IngestAgent  -> raw notices/notes  -> standardized Task list (with source_ref)
PlannerAgent -> tasks + blocks     -> minimal-perturbation ChangeSet diff
CriticAgent  -> plan vs actual     -> verdict + candidate preferences

Every LLM output is parsed strictly; unparsable output triggers one retry and
then a deterministic fallback that never invents schedule changes.
"""

from __future__ import annotations

import datetime as dt
import json
import re

from .providers import ModelProvider


JSON_TEXT_RE = re.compile(r"(\{.*\}|\[.*\])", re.S)


def parse_iso(value):
    if not value:
        return None
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return dt.datetime.fromisoformat(text)
    except ValueError:
        return None


def extract_json(text: str):
    if not text:
        return None
    match = JSON_TEXT_RE.search(text)
    if not match:
        return None
    try:
        return json.loads(match.group(1))
    except json.JSONDecodeError:
        return None


def _ask(provider: ModelProvider, prompt: str, context=None) -> dict:
    first = provider.complete(prompt, context)
    parsed = extract_json(first.get("text") or "")
    if parsed is not None:
        return parsed
    retry = provider.complete(
        prompt + "\nAnswer with pure JSON only, no prose.",
        context,
    )
    retried = extract_json(retry.get("text") or "")
    if retried is not None:
        return retried
    return {}


def normalize_title(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "").strip().lower())


def parse_tz_offset(tz: str) -> dt.tzinfo:
    text = str(tz or "+08:00").strip()
    sign = 1
    if text.startswith("-"):
        sign = -1
        text = text[1:]
    elif text.startswith("+"):
        text = text[1:]
    hours_text, _, minutes_text = text.partition(":")
    return dt.timezone(sign * dt.timedelta(hours=int(hours_text or 0), minutes=int(minutes_text or 0)))


def normalize_deadline(value, now, tz: str = "+08:00"):
    """Fill in a missing year for month/day deadlines.

    A full ISO timestamp that already contains a year is returned unchanged;
    a month/day value uses the current year (or the next year when the current
    occurrence has already passed).  Unparseable values are left untouched.
    """
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    if re.search(r"\b(19|20)\d{2}\b", text):
        return value
    now_dt = parse_iso(now) if isinstance(now, str) else now()
    if now_dt is None:
        now_dt = dt.datetime.now(dt.timezone.utc)
    offset = parse_tz_offset(tz)
    month_day = re.match(
        r"^(\d{1,2})[月\-/](\d{1,2})日?(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?)?$",
        text,
    )
    if month_day:
        month, day = int(month_day.group(1)), int(month_day.group(2))
        hour = int(month_day.group(3) or 0)
        minute = int(month_day.group(4) or 0)
        second = int(month_day.group(5) or 0)
        candidate = None
        for year in (now_dt.year, now_dt.year + 1):
            try:
                candidate = dt.datetime(year, month, day, hour, minute, second, tzinfo=offset)
            except ValueError:
                continue
            if candidate >= now_dt - dt.timedelta(hours=12):
                break
        if candidate:
            return candidate.isoformat(timespec="seconds")
        return value
    parsed = parse_iso(text)
    if parsed is None:
        return value
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=offset)
    try:
        candidate = parsed.replace(year=now_dt.year)
    except ValueError:
        candidate = parsed.replace(year=now_dt.year, month=2, day=28)
    if candidate < now_dt - dt.timedelta(hours=12):
        try:
            candidate = candidate.replace(year=now_dt.year + 1)
        except ValueError:
            candidate = candidate.replace(year=now_dt.year + 1, month=2, day=28)
    return candidate.isoformat(timespec="seconds")


def ingest_offline(text: str, *, split_multi: bool = False) -> list[dict]:
    """Deterministic offline fallback: one task per intake line.

    With ``split_multi`` the line is split on explicit newlines only (never on
    punctuation), giving one task per line.  Default stays one task per line.
    """
    chunks = [text]
    if split_multi:
        chunks = [chunk.strip() for chunk in str(text).splitlines() if chunk.strip()]
    return [
        {
            "title": (chunk or "untitled intake")[:80].strip() or "untitled intake",
            "deadline": None,
            "estimated_minutes": 30,
            "priority": "MEDIUM",
            "source_index": index,
        }
        for index, chunk in enumerate(chunks)
    ]


class IngestAgent:
    name = "ingest-agent"

    def __init__(self, provider: ModelProvider, *, now=None, tz: str = "+08:00"):
        self.provider = provider
        self.now = now or (lambda: dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"))
        self.tz = tz

    def ingest(self, raw_texts: list[str]) -> dict:
        now_text = self.now()
        now_dt = parse_iso(now_text)
        year = now_dt.year if now_dt else dt.datetime.now(dt.timezone.utc).year
        prompt = (
            "Extract standardized study/schedule tasks from the notices below. "
            f"Current local time: {now_text} ({self.tz}); current year: {year}. "
            "Split each distinct todo item into its own task with its own "
            "source_index; never merge separate items into one task. "
            "For a deadline, if the source text does not state a year, use the "
            f"current year ({year}), or the next year when that date has already "
            "passed this year; never invent a past year. "
            "Return a JSON array of objects with exactly these fields: "
            "title (string), deadline (ISO-8601 with timezone or null), "
            "estimated_minutes (integer), priority (LOW|MEDIUM|HIGH), "
            "and source_index (the index of the input text this came from). "
            "Do not invent facts that are absent from the text.\n\n"
            + "\n".join(f"[{i}] {text}" for i, text in enumerate(raw_texts))
        )
        parsed = _ask(self.provider, prompt)
        tasks: list[dict] = []
        seen: set[str] = set()
        if isinstance(parsed, list):
            for item in parsed:
                if not isinstance(item, dict) or not item.get("title"):
                    continue
                source_index = int(item.get("source_index", -1))
                if not 0 <= source_index < len(raw_texts):
                    continue
                key = normalize_title(item["title"])
                if key in seen:
                    continue
                seen.add(key)
                tasks.append(
                    {
                        "title": str(item["title"]).strip(),
                        "deadline": normalize_deadline(item.get("deadline"), now_text, self.tz),
                        "estimated_minutes": int(item.get("estimated_minutes") or 0),
                        "priority": item.get("priority", "MEDIUM"),
                        "source_ref": {
                            "source_id": f"ingest:{source_index}",
                            "raw_excerpt": (raw_texts[source_index] or "")[:300],
                            "captured_at": self.now(),
                        },
                    }
                )
        return {"ok": bool(tasks), "tasks": tasks}


class PlannerAgent:
    name = "planner-agent"

    def __init__(self, provider: ModelProvider, *, now=None, tz: str = "+08:00"):
        self.provider = provider
        self.now = now or (lambda: dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"))
        self.tz = tz

    def plan(self, tasks: list[dict], blocks: list[dict], *, now=None) -> dict:
        now_text = now or self.now()
        prompt = (
            "You are a local replanning scheduler. Given current schedule blocks "
            "(do NOT move or delete any of them) and pending tasks, propose ONLY "
            "additions into free time, plus optional moves that are strictly "
            "necessary to fit a hard deadline. Return JSON: "
            '{"added":[blocks], "moved":[{"block_id","to":{"start_time","end_time"}}], '
            '"removed":[], "reasons":[{"title","evidence_refs"}]} . '
            "Block fields: block_id, task_id, start_time, end_time (ISO with "
            "timezone), is_human_locked(false), source(agent), status(Planned).\n\n"
            f"Current local time: {now_text} ({self.tz}).\n"
            f"tasks={json.dumps(tasks, ensure_ascii=False)}\n"
            f"blocks={json.dumps(blocks, ensure_ascii=False)}"
        )
        parsed = _ask(self.provider, prompt)
        diff = {
            "added": [],
            "moved": [],
            "removed": [],
        }
        reasons: list[dict] = []
        if isinstance(parsed, dict):
            diff["added"] = [b for b in (parsed.get("added") or []) if isinstance(b, dict)]
            diff["moved"] = [m for m in (parsed.get("moved") or []) if isinstance(m, dict)]
            diff["removed"] = [r for r in (parsed.get("removed") or []) if isinstance(r, str)]
            reasons = [r for r in (parsed.get("reasons") or []) if isinstance(r, dict)]
        return {"diff": diff, "reasons": reasons, "fallback_used": not parsed}

    def deterministic_fallback(self, tasks: list[dict], blocks: list[dict], *, now=None) -> dict:
        """First-fit additions only; existing blocks are never touched."""
        now_dt = parse_iso(now or self.now()) or dt.datetime.now(dt.timezone.utc)
        scheduled = {block.get("task_id") for block in blocks if block.get("task_id")}
        pending = [
            task
            for task in tasks
            if task.get("task_id") not in scheduled
            and task.get("execution_status", "Pending") in ("Pending", "InProgress", "Blocked")
        ]
        added: list[dict] = []
        occupied_end = None
        for block in blocks:
            end = parse_iso(block.get("end_time"))
            if end and (occupied_end is None or end > occupied_end):
                occupied_end = end
        base = occupied_end + dt.timedelta(minutes=10) if occupied_end else (
            now_dt + dt.timedelta(hours=1)
        )
        cursor = None
        for task in pending:
            minutes = max(int(task.get("estimated_minutes") or 30), 15)
            start = cursor or base
            if start.minute or start.second:
                start = (start + dt.timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
            else:
                start = start.replace(second=0, microsecond=0)
            end = start + dt.timedelta(minutes=minutes)
            added.append(
                {
                    "block_id": f"blk_fallback_{task['task_id']}",
                    "task_id": task["task_id"],
                    "start_time": start.isoformat(timespec="seconds"),
                    "end_time": end.isoformat(timespec="seconds"),
                    "is_human_locked": False,
                    "source": "agent",
                    "status": "Planned",
                }
            )
            cursor = end + dt.timedelta(minutes=10)
        return {
            "diff": {"added": added, "moved": [], "removed": []},
            "reasons": [{"title": "deterministic first-fit fallback", "evidence_refs": []}],
            "fallback_used": True,
        }


class CriticAgent:
    name = "critic-agent"

    def __init__(self, provider: ModelProvider):
        self.provider = provider

    def review(self, plan_blocks: list[dict], actual_events: list[dict]) -> dict:
        prompt = (
            "Compare the planned schedule with what actually happened. Return JSON: "
            '{"verdict":"OnTrack|Drifted|InsufficientEvidence", '
            '"candidate_preferences":[{"rule","confidence(0..1)","evidence_refs"}]}. '
            "Candidate preferences are suggestions ONLY and must not become rules "
            "without user confirmation.\n\n"
            f"plan={json.dumps(plan_blocks, ensure_ascii=False)}\n"
            f"actual={json.dumps(actual_events, ensure_ascii=False)}"
        )
        parsed = _ask(self.provider, prompt)
        if isinstance(parsed, dict):
            verdict = parsed.get("verdict")
            prefs = [
                p
                for p in (parsed.get("candidate_preferences") or [])
                if isinstance(p, dict) and p.get("rule")
            ]
            return {
                "ok": True,
                "verdict": verdict if verdict in ("OnTrack", "Drifted", "InsufficientEvidence") else "InsufficientEvidence",
                "candidate_preferences": prefs,
            }
        return {
            "ok": False,
            "verdict": "InsufficientEvidence",
            "candidate_preferences": [],
        }
