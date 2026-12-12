"""Completion Criteria + Task Evaluator —— **证据不等于完成**。

构建指令 §4 的要求原话是：不能因为"README 被改过"就把任务标成 DONE。
所以这里把"完成"变成一件**要拿出依据**的事：

    Evidence + Completion Criteria → Task Evaluator → DONE / PARTIAL / BLOCKED / UNKNOWN

一条判据长这样：

    { "id": "readme-exists", "kind": "file_exists", "params": {"path": "README.md"},
      "description": "README 存在", "min_confidence": "MEDIUM" }

判据的判定结果有四种：SATISFIED / UNSATISFIED / UNKNOWN / CONFLICTED。
**中性证据（例如"文件被改过"）默认不算满足** —— 除非判据明确点名那个事件。
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

from ..store import now_iso, uid
from .model import ACTIVE, CONFIRMED, CONFLICTED, HIGH, LOW, MEDIUM, confidence_at_least, event_family

CRITERION_KINDS = (
    "evidence",
    "file_exists",
    "file_absent",
    "tests_passed",
    "sections_present",
    "commit_exists",
    "release_published",
    "user_confirmation",
    "manual",
)

SATISFIED = "SATISFIED"
UNSATISFIED = "UNSATISFIED"
UNKNOWN = "UNKNOWN"
C_CRIT = "CONFLICTED"

DONE = "DONE"
PARTIAL = "PARTIAL"
BLOCKED = "BLOCKED"
VERDICT_UNKNOWN = "UNKNOWN"

KIND_EVENTS = {
    "file_exists": "file_exists",
    "file_absent": "file_missing",
    "tests_passed": "tests_passed",
    "sections_present": "sections_present",
    "commit_exists": "commit_created",
    "release_published": "release_published",
    "user_confirmation": "user_confirmed_done",
    "manual": "",
}

_CONF_FLOOR = (LOW, MEDIUM, HIGH, CONFIRMED)


@dataclass
class Criterion:
    kind: str = "evidence"
    id: str = ""
    description: str = ""
    event: str = ""                              # 留空 → 按 kind 推
    params: dict = field(default_factory=dict)   # 与 evidence.data 做子集匹配
    subject: str = ""                            # 留空 = 与本任务相关的任意证据
    min_confidence: str = MEDIUM
    required: bool = True

    def finalize(self) -> "Criterion":
        if self.kind not in CRITERION_KINDS:
            raise ValueError(f"未知判据种类：{self.kind}（允许：{', '.join(CRITERION_KINDS)}）")
        if not self.event:
            self.event = KIND_EVENTS.get(self.kind, "")
        if self.min_confidence not in _CONF_FLOOR:
            raise ValueError(f"未知最低置信度：{self.min_confidence}")
        self.id = self.id or uid("crit")
        self.params = dict(self.params or {})
        self.description = self.description or describe(self)
        return self


def describe(c: "Criterion") -> str:
    if c.kind == "user_confirmation":
        return "用户本人确认完成"
    if c.kind == "manual":
        return "需要人工判断（机器不下结论）"
    if c.kind == "file_exists":
        return f"文件存在：{c.params.get('path') or c.subject or '（未指定路径）'}"
    if c.kind == "file_absent":
        return f"文件不存在：{c.params.get('path') or c.subject or '（未指定路径）'}"
    if c.kind == "tests_passed":
        return "测试通过"
    if c.kind == "sections_present":
        return f"必需章节齐全：{c.params.get('sections') or '（未指定）'}"
    if c.kind == "commit_exists":
        return "存在一次提交"
    if c.kind == "release_published":
        return "已发布版本"
    return f"需要证据：{c.event or '（未指定事件）'}"


class CriteriaStore:
    """判据挂在 Task 记录上（`completion_criteria`）—— 不另起一份真相。"""

    def __init__(self, planning):
        self.plan = planning

    def set(self, task_id: str, criteria: list) -> dict | None:
        task = self.plan.col("tasks").get(task_id)
        if not task:
            return None
        out = []
        for c in criteria:
            crit = c if isinstance(c, Criterion) else Criterion(**c)
            out.append(asdict(crit.finalize()))
        task["completion_criteria"] = out
        task["updated_at"] = now_iso()
        return self.plan.col("tasks").put(task)

    def get(self, task_id: str) -> list[dict]:
        task = self.plan.col("tasks").get(task_id)
        return list((task or {}).get("completion_criteria") or [])

    def clear(self, task_id: str) -> dict | None:
        return self.set(task_id, [])


class TaskEvaluator:
    """把"证据 + 判据"变成结论 —— 并给出**为什么**。"""

    def __init__(self, evidence, planning, criteria: CriteriaStore | None = None):
        self.evidence = evidence
        self.plan = planning
        self.criteria = criteria or CriteriaStore(planning)

    # ---- 判定 ----
    def _candidates(self, task_id: str, crit: dict) -> list[dict]:
        """与这条判据有关的证据。**任务归属优先于 subject**（2026-10-17 修）：

        * 证据明确挂在**这个**任务上（`related_task == task_id`）→ 参与判定（不管 subject）；
        * 证据明确挂在**别的**任务上 → **永不参与本任务**，即使 subject 相同；
        * 证据没有任务归属 → 只在判据**显式写了 subject** 且吻合时参与（原有规则）。

        为什么：以前 `related or subject_hit` 会让"别的任务的证据"因为 subject 相同而被算进来，
        从而把 A 任务判成完成。缺任务归属 ≠ 归属到别的任务，两者必须分开。
        """
        subj = crit.get("subject") or ""
        out = []
        for ev in self.evidence.all():
            owner = str(ev.get("related_task") or "").strip()
            if owner:
                # 本地任务在本系统里的主键是裸 id，对外引用则是
                # `uos:task:<id>`。两者是同一任务的两种写法，不能因此漏掉
                # 用户确认。Cairn 的 `ext:cairn:task:<uuid>` 仍按完整 ref 精确比较。
                local_ref = (not str(task_id).startswith("uos:task:")
                             and owner == f"uos:task:{task_id}")
                if owner == task_id or local_ref:
                    out.append(ev)
                continue
            if subj and ev.get("subject") == subj:
                out.append(ev)
        return out

    def _match(self, ev: dict, crit: dict) -> str:
        """返回 support / reject / neutral / none。"""
        # `manual` 是契约里明说「机器判不了、只能等人」的判据。
        # 旧实现会把它当成「只要有一条正面证据就算满足」—— 那等于给 manual 开了后门。
        if crit.get("kind") == "manual":
            return "none"
        event = crit.get("event") or ""
        params = crit.get("params") or {}
        # 用户确认只能由 USER 来源产生。即使某条 AGENT / FILESYSTEM 记录冒用了
        # `user_confirmed_done` 事件名，也不能满足“用户本人确认”判据。
        if (crit.get("kind") == "user_confirmation" or event == "user_confirmed_done"):
            if str(ev.get("source_type") or "").upper() != "USER":
                return "none"
        if params and not _params_match(ev.get("data") or {}, params):
            return "none"
        if event:
            if ev.get("event") == event:
                # 判据点名了这个事件 —— 但**中性事件**（日历上的课 / 文件被改过 / 收到邮件…）
                # 默认仍然不算数：除非判据显式写 `allow_neutral: true`。
                # 否则"日历上有课"就能让"去上课"变成完成 —— 那正是 §5 禁止的推断。
                if event_family(event) == 0 and not crit.get("allow_neutral"):
                    return "neutral"
                return "support"
            if event_family(ev.get("event")) == -event_family(event):
                return "reject"
            # 判据要的是"完成类"证据，但对方是中性的（例如 file_modified）：
            # 它是**相关的**，只是不构成依据 —— 要说清楚，别让人以为系统没看见。
            if event_family(ev.get("event")) == 0 and event_family(event) != 0:
                return "neutral"
            return "none"
        fam = ev.get("family", 0)
        if fam > 0:
            return "support"
        if fam < 0:
            return "reject"
        return "neutral"

    def evaluate_criterion(self, task_id: str, crit: dict) -> dict:
        min_conf = crit.get("min_confidence", MEDIUM)
        support, reject, conflicted, neutral = [], [], [], []
        for ev in self._candidates(task_id, crit):
            if ev.get("status") != ACTIVE:
                continue
            if ev.get("confidence") == CONFLICTED:
                conflicted.append(ev)
                continue
            verdict = self._match(ev, crit)
            if verdict == "neutral":
                # 中性观察**只作说明**，不参与判定 —— 所以不受置信度门槛影响，
                # 这样"我们确实看到了相关动静，只是它不算数"能被说出来。
                neutral.append(ev)
                continue
            if not confidence_at_least(ev.get("confidence", LOW), min_conf):
                continue
            if verdict == "support":
                support.append(ev)
            elif verdict == "reject":
                reject.append(ev)
        if conflicted:
            result = C_CRIT
            reason = f"存在互相矛盾的证据（{len(conflicted)} 条）—— 需要人裁决"
            ids = [e["id"] for e in conflicted]
        elif support:
            result = SATISFIED
            reason = (f"满足：{support[0].get('event')}（置信度 {support[0].get('confidence')}，"
                      f"来源 {support[0].get('source')}）")
            ids = [e["id"] for e in support]
        elif reject:
            result = UNSATISFIED
            reason = f"已有相反证据：{reject[0].get('event')}（{reject[0].get('source')}）"
            ids = [e["id"] for e in reject]
        else:
            result = UNKNOWN
            reason = ("没有任何达到要求的证据" if not neutral
                      else f"只有中性证据（{neutral[0].get('event')}）—— 中性证据不构成完成依据")
            ids = [e["id"] for e in neutral]
        return {"id": crit.get("id"), "kind": crit.get("kind"),
                "description": crit.get("description"),
                "required": bool(crit.get("required", True)),
                "verdict": result, "reason": reason, "evidence": ids,
                "min_confidence": min_conf}

    def evaluate(self, task_id: str) -> dict:
        task = self.plan.col("tasks").get(task_id)
        if not task:
            raise KeyError(task_id)
        crits = self.criteria.get(task_id)
        results = [self.evaluate_criterion(task_id, c) for c in crits]
        required = [r for r in results if r["required"]]
        if not crits:
            verdict, why = VERDICT_UNKNOWN, "没有声明完成判据 —— 系统不替任务下结论（先 criteria set）"
        elif any(r["verdict"] == C_CRIT for r in required):
            verdict, why = VERDICT_UNKNOWN, "关键判据上有互相矛盾的证据 —— 需要人裁决，机器不选边"
        elif any(r["verdict"] == UNSATISFIED for r in required):
            verdict, why = BLOCKED, "有判据被证据明确否定 —— 现在不算完成"
        elif required and all(r["verdict"] == SATISFIED for r in required):
            verdict, why = DONE, "全部必需判据都有达标的证据支撑"
        elif any(r["verdict"] == SATISFIED for r in required):
            verdict, why = PARTIAL, "部分判据有证据，其余还没有 —— 只能算部分完成"
        else:
            verdict, why = VERDICT_UNKNOWN, "还没有任何判据拿到证据 —— 现在无法判断"
        used_ids = []
        for r in results:
            used_ids.extend(r["evidence"])
        used = [self.evidence.get(i) for i in dict.fromkeys(used_ids)]
        used = [u for u in used if u]
        return {
            "task_id": task_id, "task_title": task.get("title"),
            "verdict": verdict, "why": why, "criteria": results,
            "evidence": [{"id": u["id"], "timestamp": u.get("timestamp"),
                          "source": u.get("source"), "source_type": u.get("source_type"),
                          "event": u.get("event"), "confidence": u.get("confidence"),
                          "status": u.get("status"), "subject": u.get("subject")} for u in used],
            "sources": sorted({u.get("source") for u in used if u.get("source")}),
            "source_types": sorted({u.get("source_type") for u in used if u.get("source_type")}),
            "evidence_confidence": weakest([u.get("confidence") for u in used]) if used else None,
            "conflicts": [u["id"] for u in used if u.get("confidence") == CONFLICTED],
            "current_status": task.get("status"),
            "evaluated_at": now_iso(),
        }

    def evaluate_all(self) -> list[dict]:
        return [self.evaluate(t["id"]) for t in self.plan.col("tasks").all()]

    # ---- 应用（只在显式要求时） ----
    def apply(self, task_id: str, *, by: str = "completion-evaluator") -> dict:
        res = self.evaluate(task_id)
        mapping = {DONE: "done", PARTIAL: "partial", BLOCKED: "blocked", VERDICT_UNKNOWN: "unknown"}
        task = self.plan.col("tasks").get(task_id)
        task["status"] = mapping[res["verdict"]]
        task["status_source"] = by
        task["status_evidence"] = [e["id"] for e in res["evidence"]]
        task["status_reason"] = res["why"]
        task["updated_at"] = now_iso()
        self.plan.col("tasks").put(task)
        return res

    # ---- 解释 ----
    def render(self, res: dict) -> str:
        marks = {SATISFIED: "✅", UNSATISFIED: "❌", UNKNOWN: "·", C_CRIT: "⚠️"}
        lines = [f"# 为什么这个任务是这样的状态：{res.get('task_title')}", "",
                 f"**结论：{res['verdict']}** —— {res['why']}",
                 f"（任务当前记录状态：{res.get('current_status')}）", "", "## 判据"]
        if not res["criteria"]:
            lines.append("- （没有声明判据）")
        for c in res["criteria"]:
            lines.append(f"- {marks[c['verdict']]} {c['description']}  → {c['verdict']}"
                         f"（最低置信度要求 {c['min_confidence']}）")
            lines.append(f"    {c['reason']}")
        lines += ["", "## 用到的证据"]
        if not res["evidence"]:
            lines.append("- （没有证据）")
        for e in res["evidence"]:
            lines.append(f"- [{e['timestamp']}] {e['source_type']}/{e['source']} · {e['event']}"
                         f" · 置信度 {e['confidence']}"
                         + ("" if e["status"] == ACTIVE else f"（{e['status']}）"))
        lines += ["", "## 汇总",
                  f"- 来源：{', '.join(res['sources']) or '—'}",
                  f"- 结论置信度（取最弱环节）：{res['evidence_confidence'] or '—'}",
                  f"- 冲突：{', '.join(res['conflicts']) or '无'}"]
        return "\n".join(lines)


def weakest(levels: list[str]) -> str:
    """一组置信度里的"最弱环节" —— 结论只能和最短的那块板一样高。"""
    order = {CONFIRMED: 4, HIGH: 3, MEDIUM: 2, LOW: 1, CONFLICTED: 0}
    vals = [x for x in levels if x]
    if not vals:
        return LOW
    return min(vals, key=lambda x: order.get(x, 0))


def completion_interface(svc, task_id: str) -> dict:
    """Read-only task completion result with evidence and freshness uncertainty."""
    from ..observations import ObservationStore
    from ..protocol.freshness import source_freshness

    result = svc.evaluator.evaluate(task_id)
    task = svc.plan.col("tasks").get(task_id) or {}
    evidence_refs = [row.get("id") for row in result.get("evidence") or []
                     if row.get("id")]
    sources = set(result.get("sources") or [])
    freshness_rows = [
        row for row in source_freshness(svc).get("sources") or []
        if not sources or row.get("source") in sources
    ]
    freshness_sources = {str(row.get("source") or "") for row in freshness_rows}
    transition_history = []
    for item in task.get("status_history") or []:
        if isinstance(item, dict):
            transition_history.append(dict(item))
    task_refs = {str(task_id), f"uos:task:{task_id}"}
    for obs in ObservationStore(getattr(svc, "data_dir", None)).all():
        if str(obs.get("related_task_ref") or "") not in task_refs:
            continue
        for item in obs.get("status_history") or []:
            if isinstance(item, dict):
                transition_history.append({
                    **item,
                    "observation_id": obs.get("id"),
                    "evidence_refs": list(obs.get("evidence_refs") or []),
                })
    missing = [
        {
            "criterion_id": row.get("id"),
            "reason": row.get("reason"),
        }
        for row in result.get("criteria") or []
        if row.get("required") and row.get("verdict") != SATISFIED
    ]
    freshness_gaps = [
        {
            "source": row.get("source"),
            "state": row.get("freshness"),
            "completeness": row.get("completeness"),
            "last_successful_pull": row.get("last_successful_pull"),
            "content_freshness": row.get("content_freshness"),
        }
        for row in freshness_rows
        if row.get("freshness") not in ("fresh", "never")
        or row.get("completeness") == "UNKNOWN"
    ]
    if not sources:
        freshness_gaps.append({
            "source": "",
            "state": "UNKNOWN",
            "completeness": "UNKNOWN",
            "reason": "no evidence source was selected by the evaluator",
        })
    else:
        for source in sorted(sources - freshness_sources):
            freshness_gaps.append({
                "source": source,
                "state": "UNREGISTERED",
                "completeness": "UNKNOWN",
                "reason": "evidence source is not present in the source registry",
            })
    return {
        "schema": "uos.task_completion.v1",
        "task_id": task_id,
        "task_title": result.get("task_title") or task.get("title") or "",
        "status": result.get("verdict") or VERDICT_UNKNOWN,
        "evidence_refs": evidence_refs,
        "evidence": result.get("evidence") or [],
        "observation_time": result.get("evaluated_at") or now_iso(),
        "status_change_reason": result.get("why") or "",
        "confidence": result.get("evidence_confidence"),
        "uncertainty": {
            "missing_evidence": missing,
            "freshness_gaps": freshness_gaps,
            "conflicts": list(result.get("conflicts") or []),
        },
        "source_freshness": freshness_rows,
        "transition_history": transition_history,
        "transition_history_status": (
            "RECORDED" if transition_history else "NO_TRANSITION_RECORDED"
        ),
        "completion_authority": "evidence+criteria",
        "proposed_transition": {
            "from": task.get("status") or "",
            "to": result.get("verdict") or VERDICT_UNKNOWN,
            "reason": result.get("why") or "",
            "applied": False,
        },
    }


def _params_match(data: dict, params: dict) -> bool:
    """`evidence.data` 与判据 params 的**显式**匹配。

    支持四个操作符（都是写明的，不做隐式归一化 —— 隐式匹配会让"为什么算完成"说不清）：
        path        → 完全相等
        path__endswith / __contains / __icontains → 后缀 / 包含 / 忽略大小写包含
    """
    for key, want in params.items():
        if key.endswith("__endswith"):
            field, got = key[:-len("__endswith")], data.get(key[:-len("__endswith")])
            if got is None or not str(got).replace("\\", "/").endswith(
                    str(want).replace("\\", "/")):
                return False
        elif key.endswith("__icontains"):
            field, got = key[:-len("__icontains")], data.get(key[:-len("__icontains")])
            if got is None or str(want).lower() not in str(got).lower():
                return False
        elif key.endswith("__contains"):
            field, got = key[:-len("__contains")], data.get(key[:-len("__contains")])
            if got is None or str(want) not in str(got):
                return False
        else:
            if str(data.get(key)) != str(want):
                return False
    return True

