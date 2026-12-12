"""专注时段复盘（参考文档 Prompt 3 的前半）。

流程（照抄参考文档，但把"开始/结束"的按钮留在 Cairn）：

    Cairn 里开始一个专注时段
      → UOS 抓一次 **pre 快照**（任务状态 + 当前证据条数）
      → 结束
      → UOS 抓 **post 快照** + 收集这窗口里的证据（文件/Git/任务变化）
      → 评估：完成 / 部分 / 卡住 / **没有可核实进展** / 未知
      → 给出"下一件最紧急的事"

三条纪律：

* **不采集**键盘、截屏、私人窗口、全量浏览历史（参考文档明说）——这里只读已注册来源的证据；
* **不因为计时结束就说完成了**：证据对不上就如实说，并且请人补**一句**确认（`user_checkin`）；
* 复盘结论是**评估**，不改 Cairn 里任何任务状态。
"""
from __future__ import annotations

import datetime as dt
import re

from . import config
from .checkin import (
    BLOCKED as CHECKIN_BLOCKED,
    COMPLETION as CHECKIN_COMPLETION,
    NOT_COMPLETED as CHECKIN_NOT_COMPLETED,
    PARTIAL as CHECKIN_PARTIAL,
    UNKNOWN as CHECKIN_UNKNOWN,
    classify_checkin,
)
from .store import Collection, now_iso

TZ = dt.timezone(dt.timedelta(hours=8))

STATUSES = ("open", "reviewed", "needs_checkin")


def _parse(value) -> dt.datetime | None:
    text = str(value or "").strip().replace("Z", "+00:00")
    if not text:
        return None
    if text.isdigit() and len(text) >= 10:
        n = int(text)
        return dt.datetime.fromtimestamp(n / 1000.0 if n > 10 ** 11 else n, TZ)
    try:
        got = dt.datetime.fromisoformat(text)
    except ValueError:
        return None
    return got if got.tzinfo else got.replace(tzinfo=TZ)


def cairn_focus(svc) -> dict:
    """读 Cairn 的专注记录（走它自己的接口，只读）。"""
    cairn = getattr(svc, "cairn", None)
    if cairn is None:
        return {"available": False, "reason": "本进程没有接 Cairn 适配器",
                "unknown": "专注记录查询不了 —— 不等于「没有专注」", "items": []}
    getter = getattr(cairn, "focus_sessions", None)
    if not callable(getter):
        return {"available": False, "reason": "适配器还没有 focus_sessions()",
                "unknown": "专注记录查询不了 —— 不等于「没有专注」", "items": []}
    try:
        res = getter()
    except Exception as exc:                                          # noqa: BLE001
        return {"available": False, "reason": f"{type(exc).__name__}: {exc}",
                "unknown": "查询 Cairn 出错：专注记录未知", "items": []}
    if not res.get("ok"):
        return {"available": False, "reason": str(res.get("error") or "Cairn 不可用"),
                "unknown": "Cairn 不可用：专注记录未知", "items": []}
    return {"available": True, "items": (res.get("data") or {}).get("sessions") or []}


class FocusStore:
    """UOS 侧的**衍生**记录（每条对应一个 Cairn 专注时段，不复制它的表）。"""

    def __init__(self, data_dir=None):
        base = data_dir or config.data_dir()
        self.col = Collection(base / "store" / "focus_reviews.json", id_field="ref")

    def all(self) -> list[dict]:
        return sorted(self.col.all(), key=lambda r: str(r.get("started_at") or ""))

    def get(self, ref: str) -> dict | None:
        return self.col.get(ref)

    def put(self, rec: dict) -> dict:
        return self.col.put(rec)


def _task_state(svc, limit: int = 40) -> dict:
    from .protocol import external_tasks
    view = external_tasks.cairn_tasks(svc, status="open", limit=limit)
    items = view.get("items") or []
    return {"available": bool(view.get("available")),
            "count": view.get("count", len(items)),
            "top": [{"ref": i.get("id"), "title": (i.get("title") or "")[:60],
                     "due_at": i.get("due_at")} for i in items[:10]],
            "evidence_total": len(svc.evidence.all())}


def _window_evidence(svc, start: dt.datetime, end: dt.datetime) -> list[dict]:
    out = []
    for rec in svc.evidence.all():
        ts = _parse(rec.get("timestamp"))
        if ts and start <= ts <= end:
            out.append(rec)
    return out


def capture(svc, *, store: FocusStore | None = None,
            now: dt.datetime | None = None) -> dict:
    """抓一次：给新开的时段记 pre 快照；给刚结束的时段做复盘。**幂等**。"""
    moment = now or dt.datetime.now(TZ)
    st = store or FocusStore(getattr(svc, "data_dir", None))
    view = cairn_focus(svc)
    if not view.get("available"):
        return {"schema": "uos.focus_capture.v1", "ok": False,
                "reason": view.get("reason"), "unknown": view.get("unknown"),
                "opened": 0, "reviewed": 0, "needs_checkin": 0}
    opened, reviewed, needs_checkin = 0, 0, 0
    for row in view["items"]:
        sid = str(row.get("id") or "")
        if not sid:
            continue
        ref = f"cairn:focus:{sid}"
        rec = st.get(ref)
        started = _parse(row.get("started_at")) or moment
        ended = _parse(row.get("ended_at"))
        if rec is None:
            rec = {"ref": ref, "cairn_id": sid, "label": row.get("label") or "",
                   "linked_task_ref": row.get("task_ref") or "",
                   "planned_minutes": row.get("minutes"),
                   "started_at": started.isoformat(), "ended_at": (ended or "").isoformat()
                   if ended else "",
                   "pre_snapshot": _task_state(svc), "status": "open",
                   "created_at": now_iso()}
            st.put(rec)
            opened += 1
            if not ended:
                continue
        if rec.get("status") == "open" and ended:
            ev = _window_evidence(svc, started, ended)
            rec["ended_at"] = ended.isoformat()
            rec["actual_minutes"] = int((ended - started).total_seconds() // 60)
            rec["post_snapshot"] = _task_state(svc)
            rec["evidence_ids"] = [e["id"] for e in ev[:20]]
            rec["evidence_count"] = len(ev)
            rec["evidence_by_type"] = {}
            for e in ev:
                k = str(e.get("source_type") or "?")
                rec["evidence_by_type"][k] = rec["evidence_by_type"].get(k, 0) + 1
            rec["next_action"] = _next_action(svc)
            if ev:
                rec["evaluation"] = {
                    "verdict": "PARTIALLY_COMPLETED", "confidence": "LOW",
                    "why": (f"这段时间里有 {len(ev)} 条观察（"
                            + "、".join(f"{k} {v}" for k, v in rec["evidence_by_type"].items())
                            + "），但它们**没有**对上任何完成条件 —— 所以不能说「做完了」")}
            else:
                rec["evaluation"] = {
                    "verdict": None, "confidence": "UNKNOWN",
                    "why": "这段时间里**没有任何可核实的观察** —— 我不猜你做了什么"}
                rec["status"] = "needs_checkin"
                needs_checkin += 1
            rec["reviewed_at"] = now_iso()
            if rec["status"] != "needs_checkin":
                rec["status"] = "reviewed"
                reviewed += 1
            st.put(rec)
    return {"schema": "uos.focus_capture.v1", "ok": True, "opened": opened,
            "reviewed": reviewed, "needs_checkin": needs_checkin,
            "sessions_seen": len(view["items"])}


def _next_action(svc) -> dict:
    """下一件最紧急的事：按"最近到期"取一条（与监督同一套口径）。"""
    from .protocol import external_tasks
    view = external_tasks.cairn_tasks(svc, status="open", limit=200)
    dated = []
    for item in view.get("items") or []:
        due = _parse(str(item.get("due_at") or "")[:10])
        if due:
            dated.append((due, item))
    if not dated:
        return {"title": "", "due_at": "", "why": "没有带截止日期的任务"}
    dated.sort(key=lambda x: x[0])
    due, item = dated[0]
    left = (due.date() - dt.datetime.now(TZ).date()).days
    return {"title": (item.get("title") or "")[:60], "due_at": item.get("due_at"),
            "days_left": left,
            "why": ("已逾期" if left < 0 else f"{left} 天内到期") + "，而且它排在最近"}


def normalize_task_ref(value: str) -> str:
    """Validate an explicit task reference without fuzzy title matching."""
    text = str(value or "").strip()
    if not text:
        return ""
    if re.fullmatch(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
                    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}", text):
        return f"ext:cairn:task:{text}"
    if text.startswith(("ext:cairn:task:", "uos:task:")):
        prefix = "ext:cairn:task:" if text.startswith("ext:cairn:task:") else "uos:task:"
        if text[len(prefix):].strip():
            return text
    raise ValueError("--task 必须是 ext:cairn:task:<uuid> 或 uos:task:<id>")


def check_in(svc, ref: str, note: str, *, task_ref: str = "",
             store: FocusStore | None = None) -> dict:
    """Record a user check-in without mutating any task's persistent state.

    An affirmative statement linked to an explicit task becomes a USER
    `user_confirmed_done` evidence record with `related_task`. An unlinked or
    non-affirmative statement remains a session observation (`user_checkin`) and
    can never satisfy a task's user-confirmation criterion.
    """
    st = store or FocusStore(getattr(svc, "data_dir", None))
    rec = st.get(ref)
    if rec is None:
        raise KeyError(ref)
    text = " ".join(str(note or "").split())
    if not text:
        raise ValueError("checkin 要给一句话（例如「做了一半，被环境问题卡住」）")
    classification = classify_checkin(text)
    verdict, why = _verdict_from_text(text)
    explicit_task = normalize_task_ref(task_ref)
    task_source = "argument" if explicit_task else ""
    if not explicit_task and rec.get("linked_task_ref"):
        try:
            explicit_task = normalize_task_ref(rec["linked_task_ref"])
            task_source = "focus_session"
        except ValueError:
            task_source = "invalid_focus_session_link"

    affirmative = classification.intent == CHECKIN_COMPLETION
    evidence_event = ("user_confirmed_done" if affirmative and explicit_task
                      else "user_checkin")
    evidence_id = ""
    evidence_error = ""
    try:
        from .evidence.model import Evidence
        ev = Evidence(
            source="user:focus-checkin", source_type="USER",
            subject=f"task:{explicit_task}" if explicit_task else ref,
            event=evidence_event,
            data={
                "note": text, "intent": classification.intent,
                "verdict": verdict, "session": ref, "task": explicit_task,
            },
            timestamp=now_iso(), confidence="CONFIRMED",
            related_task=explicit_task,
            provenance={
                "adapter": "focus-checkin", "channel": "cli", "session": ref,
                "token": f"{ref}|{explicit_task}|{classification.intent}",
            },
        )
        evidence_id = svc.evidence.add(ev)["id"]
    except Exception as exc:                                         # noqa: BLE001
        evidence_error = f"{type(exc).__name__}: {exc}"

    completion_authority = "user_declared" if affirmative else None
    claim = {
        "authority": "user_declared", "source": evidence_event,
        "text": text, "evidence_id": evidence_id,
        "machine_verified": False,
    } if affirmative else None
    evidence_ids = [evidence_id] if evidence_id else []
    rec["user_checkin"] = text
    rec["user_checkin_intent"] = classification.intent
    rec["user_checkin_evidence_id"] = evidence_id
    rec["user_checkin_event"] = evidence_event
    rec["task_ref"] = explicit_task
    rec["evaluation"] = {
        "verdict": verdict,
        "confidence": "UNKNOWN" if classification.intent == CHECKIN_UNKNOWN else "MEDIUM",
        "why": f"你本人说的：{text}（{classification.reason}）",
        "completion_authority": completion_authority,
        "machine_checked": False,
        "evidence_ids": evidence_ids,
        "claim": claim,
        "task_ref": explicit_task,
    }
    rec["status"] = "reviewed"
    rec["checked_in_at"] = now_iso()
    st.put(rec)
    return {
        "ref": ref, "verdict": verdict, "why": why,
        "user_checkin": text, "classification": classification.as_dict(),
        "evidence_id": evidence_id, "evidence_event": evidence_event,
        "evidence_error": evidence_error, "evidence_ids": evidence_ids,
        "task_ref": explicit_task, "task_ref_source": task_source,
        "completion_authority": completion_authority,
        "machine_checked": False, "claim": claim,
        "task_state_changed": False,
    }


def _verdict_from_text(text: str) -> tuple[str, str]:
    classification = classify_checkin(text)
    verdicts = {
        CHECKIN_COMPLETION: "COMPLETED",
        CHECKIN_PARTIAL: "PARTIALLY_COMPLETED",
        CHECKIN_BLOCKED: "BLOCKED",
        CHECKIN_NOT_COMPLETED: "NOT_COMPLETED",
        CHECKIN_UNKNOWN: "UNKNOWN",
    }
    return verdicts[classification.intent], classification.reason


def render(result: dict) -> str:
    if not result.get("ok"):
        return (f"# 专注复盘\n**没取到**：{result.get('reason')}\n"
                f"→ {result.get('unknown') or ''}")
    return (f"# 专注复盘：新开 {result['opened']} · 已复盘 {result['reviewed']}"
            f" · 待你补一句 {result['needs_checkin']}（共看到 {result['sessions_seen']} 个时段）")


def render_session(rec: dict) -> str:
    lines = [f"# 专注时段 {rec.get('ref')}",
             f"- {str(rec.get('started_at'))[:16]} → {str(rec.get('ended_at') or '（还在进行）')[:16]}"
             + (f"　实际 {rec['actual_minutes']} 分钟" if rec.get("actual_minutes") else ""),
             f"- 状态：{rec.get('status')}"]
    if rec.get("evaluation"):
        lines.append(f"- 评估：**{rec['evaluation'].get('verdict') or 'UNKNOWN'}**"
                     f"（{rec['evaluation'].get('confidence')}）— {rec['evaluation'].get('why')}")
    if rec.get("evidence_count") is not None:
        lines.append(f"- 这段里的观察：{rec.get('evidence_count')} 条"
                     + (f"（{'、'.join(f'{k} {v}' for k, v in (rec.get('evidence_by_type') or {}).items())}）"
                        if rec.get("evidence_by_type") else ""))
    if rec.get("next_action", {}).get("title"):
        nxt = rec["next_action"]
        lines.append(f"- 下一件最紧急的：{nxt['title']}（{nxt['why']}）")
    if rec.get("user_checkin"):
        lines.append(f"- 你补的说明：{rec['user_checkin']}")
    if rec.get("status") == "needs_checkin":
        lines += ["", "**需要你一句话**（让复盘不猜）：",
                  f"```bash",
                  f"python run.py focus checkin {rec.get('ref')} --note \"做了一半，被 X 卡住\"",
                  "```"]
    return "\n".join(lines)
