"""任务监督（参考文档 Prompt 3 的后半：Completion Evaluator + Supervisor + 计划修正）。

它回答三个问题，**且只回答这三个**：

1. 这个任务现在算**完成到什么程度**？（五档结论 + 依据 + 可信度）
2. 它还差什么？（剩余工作 + 下一步最值得做的动作）
3. 如果它被反复推后，**原因更可能是什么**？（估时/拆分/依赖/冲突/信息/计划不现实）

三条纪律（参考文档原话 + 我的取舍）：

* **不许因为"专注计时结束了"就把任务判成完成** —— 结论只来自证据 + 完成判据 + 人确认；
* **延期不等于缺乏自律** —— 归因只列结构性原因，并且明说"这些是推断，不是对你人格的评价"；
* **没有契约（完成条件）就只能是 UNKNOWN** —— 这不是故障，是诚实的默认值，
  同时把它变成一条"请给它写契约"的待办（草案由 Agent 起草，人确认）。
"""
from __future__ import annotations

import datetime as dt
from collections import Counter

from .task_contracts import (
    DEFAULT_POLICY, TaskContractStore, draft_from_task, policy_supported, ref_for,
)
from .store import now_iso
from .evidence.model import ACTIVE, LOW
from .evidence.completion import (
    C_CRIT, CRITERION_KINDS, Criterion, SATISFIED, UNSATISFIED, TaskEvaluator, weakest,
)
from dataclasses import asdict

TZ = dt.timezone(dt.timedelta(hours=8))

# 对外的四档状态（Phase 7：Cairn 只消费这四个）。
# 内部五档里 `NO_VERIFIABLE_PROGRESS`（有契约但窗口内没有能对上的证据）对外**归到 UNKNOWN**：
# 那等于"我们不知道做没做"，说成 PARTIAL 就是替用户下结论了。
OUTWARD_STATE = {
    "COMPLETED": "DONE", "PARTIALLY_COMPLETED": "PARTIAL", "BLOCKED": "BLOCKED",
    "NO_VERIFIABLE_PROGRESS": "UNKNOWN", "UNKNOWN": "UNKNOWN",
}

# 五档结论（参考文档指定的那一组）
COMPLETED = "COMPLETED"
PARTIALLY_COMPLETED = "PARTIALLY_COMPLETED"
BLOCKED = "BLOCKED"
NO_VERIFIABLE_PROGRESS = "NO_VERIFIABLE_PROGRESS"
UNKNOWN = "UNKNOWN"
VERDICTS = (COMPLETED, PARTIALLY_COMPLETED, BLOCKED, NO_VERIFIABLE_PROGRESS, UNKNOWN)

# 完成权威（completion authority）—— 结论从哪来，必须显式写出来。
#
# 任务评估现在只允许两条路：
#   * machine_verified：契约判据 + 挂在任务上的合格证据（确定性判定）；
#   * machine_and_user：证据判据 + 用户明确确认都齐（两者都是完成权威）。
#
# `user_declared` 仍用于专注复盘里的用户声明，但它不能单独让任务契约完成。
#
# **没有 external_status 入口**：本轮 caller audit 没有找到任何需要「外部系统状态直接判完成」
# 的产品调用方。Cairn 的任务状态仍由 Cairn 拥有，但 `supervise()` 只读 open 任务，
# 不把 status=done 当作完成证据。将来真需要外部权威时，应当用带 source / receipt 的
# 显式类型，而不是再加一个布尔开关。
AUTHORITY_MACHINE = "machine_verified"
AUTHORITY_MACHINE_AND_USER = "machine_and_user"
AUTHORITY_USER = "user_declared"
COMPLETION_AUTHORITIES = (AUTHORITY_MACHINE, AUTHORITY_MACHINE_AND_USER, AUTHORITY_USER)


def _is_user_criterion(crit: dict) -> bool:
    """A criterion that can only be met by the user's own confirmation."""
    return (str(crit.get("kind") or "") == "user_confirmation"
            or str(crit.get("event") or "") == "user_confirmed_done")


def _claim(ev: dict | None) -> dict | None:
    if not ev:
        return None
    data = ev.get("data") or {}
    return {
        "authority": AUTHORITY_USER,
        "source": "user_confirmed_done",
        "text": str(data.get("note") or ev.get("subject") or "")[:200],
        "evidence_id": ev.get("id") or "",
        "machine_verified": False,
    }


def _parse_day(value) -> dt.date | None:
    text = str(value or "").strip()[:10]
    try:
        return dt.date.fromisoformat(text)
    except ValueError:
        return None


def _tokens(text: str) -> set[str]:
    """粗分词：中文按双字组、英文按词 —— 与系统里其它检索保持同一套口径。"""
    from .memory import _tokens as inner
    return inner(text or "")


def find_evidence(svc, task: dict, *, days: int = 14, now: dt.datetime | None = None) -> list[dict]:
    """找"大概和这个任务有关"的证据。

    ⚠️ 对 Cairn 的任务只能用**标题词匹配**（证据没有挂到外部 id 上）—— 所以这一项是
    `LOW` 可信度的线索，不是判据。要在报告里写清楚。
    """
    moment = now or dt.datetime.now(TZ)
    floor = (moment - dt.timedelta(days=days)).isoformat()
    want = _tokens(str(task.get("title") or ""))
    if not want:
        return []
    hits = []
    for rec in svc.evidence.all():
        if str(rec.get("timestamp") or "") < floor:
            continue
        hay = _tokens(f"{rec.get('subject')} {rec.get('event')} "
                      f"{(rec.get('data') or {}).get('subject') or ''} "
                      f"{(rec.get('data') or {}).get('path') or ''}")
        if len(want & hay) >= 2:
            hits.append(rec)
    return hits


def criteria_of(contract: dict | None) -> list[dict]:
    """把契约里的 `required_evidence` 编译成**可判判据**。

    两种写法都收（2026-10-16）：
      * 字符串：只认判据种类名（`tests_passed` / `file_exists` / `commit_exists` …），
        没有 params —— 能判"有没有这类证据"，判不了"是哪一份"；
      * dict：`{"kind": ..., "params": {...}, "min_confidence": ...}` —— 带 params 才是
        **精确**判据（例如"某个文件存在"）。params 的操作符见 `evidence/completion.py`。
    认不出来的条目**跳过并在返回值里记一笔**，不猜。
    """
    out, skipped = [], []
    for item in (contract or {}).get("required_evidence") or []:
        try:
            if isinstance(item, dict) and item.get("kind"):
                out.append(asdict(Criterion(**{k: v for k, v in item.items()
                                              if k in ("kind", "id", "description", "event",
                                                       "params", "subject", "min_confidence",
                                                       "required")}).finalize()))
            elif isinstance(item, str) and item in CRITERION_KINDS:
                out.append(asdict(Criterion(kind=item).finalize()))
            else:
                skipped.append(str(item)[:60])
        except (TypeError, ValueError) as exc:
            skipped.append(f"{str(item)[:40]}（{exc}）")
    return out


def machine_verdict(ref: str, contract: dict, evaluator) -> dict | None:
    """有可判判据时走这条路：**确定性**地判，并给出可核查的解释。

    没有可判判据（契约里只有人话描述）时返回 None —— 调用方回落到人话路径。
    结论取值仍是 DONE / PARTIAL / BLOCKED / UNKNOWN 四个（这里用 COMPLETED / … 常量）。
    """
    policy = str(contract.get("permitted_completion_policy") or DEFAULT_POLICY)
    if not policy_supported(policy):
        return {
            "verdict": UNKNOWN,
            "why": (f"完成策略 {policy!r} 已不受支持；没有把它静默当成别的策略。"
                    "请用 contract set 重新确认一个受支持的策略。"),
            "has_contract": True, "confidence": LOW, "basis": [],
            "criteria": [], "evidence_ids": [], "missing": [],
            "evaluated_at": now_iso(), "policy": policy,
            "machine_checked": False, "completion_authority": None,
            "claim": None,
        }

    criteria = criteria_of(contract)
    if not criteria or evaluator is None:
        return None
    # `evidence_and_user` 要求用户确认，即使契约没有显式写
    # `user_confirmation` 判据。把这条策略要求作为隐含的必需判据参与同一套
    # 评估，才能让输出里的 criteria / missing / evidence_ids 彼此一致。
    if policy == "evidence_and_user" and not any(
            _is_user_criterion(c) and c.get("required", True) for c in criteria):
        criteria.append(asdict(Criterion(
            kind="user_confirmation", id="policy:user_confirmation",
            description="策略要求你本人确认完成（明确且任务关联）",
        ).finalize()))
    results = [evaluator.evaluate_criterion(ref, c) for c in criteria]
    required = [r for r in results if r.get("required", True)]
    judged = [r for r in required if r["verdict"] in (SATISFIED, UNSATISFIED)]
    satisfied = [r for r in required if r["verdict"] == SATISFIED]
    conflicted = [r for r in required if r["verdict"] == C_CRIT]
    unsatisfied = [r for r in required if r["verdict"] == UNSATISFIED]
    missing = [r for r in required if r["verdict"] not in (SATISFIED, UNSATISFIED)]
    # 只有真正支撑某条判据结论的证据才进入 evidence_ids；中性观察不冒充依据。
    used_results = [r for r in results
                    if r["verdict"] in (SATISFIED, UNSATISFIED, C_CRIT)]
    ids = list(dict.fromkeys(
        [i for r in used_results for i in (r.get("evidence") or [])]))
    used = [evaluator.evidence.get(i) for i in ids]
    used = [u for u in used if u]
    used_ids = {u["id"] for u in used}
    # 每条被判为 SATISFIED 的必需判据，都必须至少有一条**可读**的证据撑着。
    required_supported = all(
        any(i in used_ids for i in (r.get("evidence") or []))
        for r in required if r["verdict"] == SATISFIED
    )
    # 结论的可信度 = **实际支撑它的那些证据**里最弱的一环（判据结果本身不带置信度字段）
    confidence = weakest([str(u.get("confidence") or LOW) for u in used]) if used else LOW
    user_required = any(c.get("required", True) and _is_user_criterion(c)
                        for c in criteria)
    user_evidence = next(
        (u for u in used
         if str(u.get("source_type") or "").upper() == "USER"
         and u.get("event") == "user_confirmed_done"),
        None,
    )
    if user_evidence is None:
        # A declaration that did not satisfy the contract is still preserved as a
        # claim, but it never enters evidence_ids or completion_authority by itself.
        try:
            linked = evaluator.evidence.for_task(ref)
        except (AttributeError, TypeError):
            linked = []
        user_evidence = next(
            (e for e in linked
             if e.get("status") == ACTIVE
             and str(e.get("source_type") or "").upper() == "USER"
             and e.get("event") == "user_confirmed_done"),
            None,
        )
    claim = _claim(user_evidence)
    policy_complete = bool(required) and not missing and required_supported

    if conflicted:
        verdict, why = UNKNOWN, "关键判据上有互相矛盾的证据 —— 需要人裁决，机器不选边"
    elif unsatisfied:
        verdict, why = BLOCKED, ("有判据被证据明确否定：" +
                                 "；".join(r.get("description") or r.get("id") for r in unsatisfied[:3]))
    elif policy_complete and policy == "evidence_only" and used:
        verdict, why = COMPLETED, "全部必需判据都有达标的证据支撑（策略：只看证据）"
    elif policy_complete and policy == "evidence_only":
        # 防御性兜底：判据说满足、却拿不到完整的证据记录时，不能判完成。
        verdict, why = UNKNOWN, ("判据显示满足，但支撑它们的证据记录不完整 —— "
                                 "不能据此判成机器核实完成")
    elif policy_complete and policy == "evidence_and_user" and user_required:
        verdict, why = COMPLETED, ("全部必需判据都有证据支撑，"
                                   "且有你本人的明确确认（策略：证据 + 用户确认）")
    elif required and not missing and policy == "evidence_and_user":
        verdict, why = PARTIALLY_COMPLETED, ("证据已经齐了，但策略要求你本人确认一句 —— "
                                             "系统不替你下「完成」这个结论")
    elif satisfied:
        verdict, why = PARTIALLY_COMPLETED, (
            f"{len(satisfied)}/{len(required)} 条必需判据有了证据，还差："
            + "；".join(r.get("description") or r.get("id") for r in missing[:3]))
    elif judged:
        verdict, why = PARTIALLY_COMPLETED, "有判据被证据否定、有判据还没有证据 —— 各占一半"
    else:
        verdict, why = UNKNOWN, "还没有任何一条判据拿到能对上的证据（证据要挂到这个任务上）"
    return {
        "verdict": verdict, "why": why, "has_contract": True, "confidence": confidence,
        "basis": [f"{u.get('id')} {u.get('event')}（{u.get('source_type') or ''}）" for u in used[:6]],
        "criteria": [{"id": r.get("id"), "description": r.get("description"),
                      "judgement": r["verdict"], "evidence": r.get("evidence") or []}
                     for r in results],
        "evidence_ids": ids, "missing": [r.get("id") for r in missing + unsatisfied],
        "evaluated_at": now_iso(), "policy": policy, "machine_checked": True,
        "completion_authority": (
            AUTHORITY_MACHINE if verdict == COMPLETED and policy == "evidence_only"
            else AUTHORITY_MACHINE_AND_USER if verdict == COMPLETED else None
        ),
        "claim": claim,
    }


def verdict(task: dict, *, contract: dict | None, evidence: list[dict],
            is_done: bool = False, evaluator=None, ref: str = "") -> dict:
    """五档结论。**没有契约 → UNKNOWN**（并说明为什么）。

    2026-10-16：契约里写了**可判判据**（带 params 的 required_evidence）时，
    走 `machine_verdict()` —— 证据挂在这个任务上就能确定性地判；没有可判判据才回落人话路径。

    2026-10-17 · 完成权威：
      * 自由文本不再作为 `verdict()` 的输入。用户确认必须先落成挂在任务上的
        `user_confirmed_done` 证据，再由契约策略决定它是否足够；
      * `evidence_only` 只由契约判据与合格证据完成；
      * `evidence_and_user` 还需要任务关联的用户确认，
        完成权威记为 `machine_and_user`；
      * `is_done=True` 是已废弃的布尔旁路：没有证据、没有来源、没有判据，**直接拒绝**。
        真实外部权威若将来需要，应走带来源回执的显式输入，而不是这个布尔值。
    """
    if is_done:
        raise ValueError(
            "is_done=True 被拒绝：一个布尔值不能代表证据、判据或可核验的来源。"
            "机器核实完成请用 contract + evidence；用户确认请先落成任务关联证据。"
        )
    out = {"verdict": UNKNOWN, "why": "", "basis": [], "confidence": "LOW",
           "has_contract": bool(contract and contract.get("status") == "confirmed"),
           "completion_authority": None, "machine_checked": False,
           "evidence_ids": [], "claim": None}
    if not out["has_contract"]:
        return {**out, "why": "这个任务还没有完成条件（contract）—— 没有它，任何结论都是猜的",
                "basis": [f"找到 {len(evidence)} 条可能相关的证据（按标题词匹配，弱线索）"]}
    policy = str(contract.get("permitted_completion_policy") or DEFAULT_POLICY)
    if not policy_supported(policy):
        return {**out, "why": (f"完成策略 {policy!r} 已不受支持；"
                               "没有把它静默当成别的策略。")}
    # 契约里有可判判据 → 确定性判定（证据必须挂在这个任务上，不靠标题词）
    machine = machine_verdict(ref or str(task.get("id") or ""), contract, evaluator)
    if machine:
        return {**out, **machine, "has_contract": True}
    criteria = contract.get("definition_of_done") or []
    if not criteria:
        return {**out, "why": "契约里没写「怎么算完成」（definition_of_done 是空的）",
                "basis": ["contract.definition_of_done 为空"]}
    if evidence:
        return {**out, "verdict": PARTIALLY_COMPLETED, "confidence": "LOW",
                "why": (f"有 {len(evidence)} 条相关观察，但它们**没有**逐条对上完成条件；"
                        "按纪律不能因此判完成"),
                "basis": [f"{e.get('id')} {e.get('event')}" for e in evidence[:5]]}
    return {**out, "verdict": NO_VERIFIABLE_PROGRESS, "confidence": "MEDIUM",
            "why": "有完成条件，但最近没有任何能对上的证据 —— 是「没有可核实的进展」，不是「没做」",
            "basis": ["contract 有，evidence 窗口内 0 条"]}


def postponement_causes(task: dict, stats: dict | None, *, today: dt.date | None = None) -> list[dict]:
    """延期归因（**只列结构性原因**，不评价你这个人）。"""
    moment = today or dt.datetime.now(TZ).date()
    out = []
    due = _parse_day(task.get("due_at"))
    changes = int((stats or {}).get("due_changes") or 0)
    if changes >= 1:
        out.append({"cause": "时间估计不准", "evidence": f"截止日期改过 {changes} 次"
                    f"（{'>'.join((stats or {}).get('due_timeline') or [])}）",
                    "suggestion": "下次给它一个更小的第一步，再用实际耗时校准估计"})
    if due and due < moment:
        late = (moment - due).days
        created = _parse_day(task.get("created_at")) if task.get("created_at") else None
        span = (due - created).days if created else None
        if span is not None and span > 14:
            out.append({"cause": "任务范围太大", "evidence":
                        f"从建到截止隔了 {span} 天、现在已逾期 {late} 天",
                        "suggestion": "拆成能在一两天内收尾的小块"})
        else:
            out.append({"cause": "优先级冲突 / 时间不够", "evidence":
                        f"已逾期 {late} 天（建的时候离截止不远）",
                        "suggestion": "要么现在就给它一段固定时间，要么明确降级"})
    if (stats or {}).get("observed_days") and changes == 0 and due and due < moment:
        out.append({"cause": "还没被正式处理过", "evidence": "截止日期没改过，也没观察到相关证据",
                    "suggestion": "先决定：现在做 / 明确延期 / 直接放弃"})
    if not out:
        out.append({"cause": "没有明显异常", "evidence": "没改期、没逾期",
                    "suggestion": "按计划继续"})
    out.append({"cause": "注", "evidence": "这些是**结构性推断**，不是对自律与否的评价",
                "suggestion": "若原因不成立，直接否掉——系统会改"})
    return out


def supervise(svc, *, limit: int = 12, days: int = 14, now: dt.datetime | None = None,
              contracts: TaskContractStore | None = None,
              snapshot_stats: dict | None = None) -> dict:
    """一次监督：把"现在该盯哪些任务、每个到什么程度、下一步做什么"摆出来。"""
    moment = now or dt.datetime.now(TZ)
    store = contracts or TaskContractStore(getattr(svc, "data_dir", None))
    stats = snapshot_stats if snapshot_stats is not None else snapshot_stats_from(
        getattr(svc, "data_dir", None))
    from .protocol import external_tasks

    view = external_tasks.cairn_tasks(svc, status="open", limit=200)   # 取全量再挑最近的
    evaluator = TaskEvaluator(svc.evidence, getattr(svc, "plan", None)) if getattr(svc, "evidence", None) else None
    tasks = []
    for item in view.get("items") or []:
        due = _parse_day(item.get("due_at"))
        if due is None:
            continue
        tasks.append((due, item))
    tasks.sort(key=lambda x: x[0])
    picked = [t for _, t in tasks[:limit]]

    rows = []
    needs_contract = []
    for task in picked:
        ref = ref_for({"id": task.get("external_id") or task.get("id")}, source="cairn")
        contract = store.get(ref)
        ev = find_evidence(svc, task, days=days, now=moment)
        v = verdict(task, contract=contract, evidence=ev, evaluator=evaluator, ref=ref)
        rs = stats.get(ref) or {}
        due = _parse_day(task.get("due_at"))
        days_left = (due - moment.date()).days if due else None
        row = {
            "ref": ref, "title": task.get("title"), "due_at": task.get("due_at"),
            "days_left": days_left, "priority": task.get("priority"),
            "verdict": v["verdict"], "why": v["why"], "confidence": v["confidence"],
            "basis": v["basis"], "has_contract": v["has_contract"],
            "machine_checked": bool(v.get("machine_checked")),
            "criteria": v.get("criteria") or [],
            "evidence_ids": v.get("evidence_ids") or [],
            "missing": v.get("missing") or [],
            "completion_authority": v.get("completion_authority"),
            "claim": v.get("claim"),
            "evaluated_at": v.get("evaluated_at") or moment.isoformat(),
            "state": OUTWARD_STATE.get(v["verdict"], "UNKNOWN"),
            "evidence_hits": len(ev),
            "due_changes": rs.get("due_changes", 0),
            "causes": postponement_causes(task, rs) if v["verdict"] != COMPLETED else [],
        }
        if not v["has_contract"]:
            needs_contract.append(draft_from_task({"title": task.get("title"),
                                                   "due_at": task.get("due_at"),
                                                   "id": task.get("external_id")},
                                                  source="cairn"))
        rows.append(row)
    counts = Counter(r["verdict"] for r in rows)
    data = {
        "date": moment.date().isoformat(),
        "checked": len(rows),
        "by_verdict": dict(counts),
        "needs_contract": len(needs_contract),
        "rows": rows,
        "contract_drafts": needs_contract[:8],
        "task_source": {"available": bool(view.get("available")),
                        "count": view.get("count"), "id_basis": view.get("id_basis"),
                        "reason": view.get("reason")},
        "evidence_window_days": days,
        "no_screen_monitoring": True,
    }
    notes = [
        "结论只来自**证据 + 完成条件 + 你本人的确认**；专注计时结束**不算**完成。",
        "对 Cairn 的任务，证据只能按标题词粗匹配（弱线索）—— 所以大部分任务在没有契约时只能是 UNKNOWN。",
        "延期归因只列结构性原因（估时/拆分/依赖/冲突/信息/不现实），不评价自律。",
        "**没有屏幕监控、没有全盘扫描、没有新建第二套任务库。**",
    ]
    unknowns = []
    if not view.get("available"):
        unknowns.append(str(view.get("unknown") or "Cairn 不可用：任务情况未知"))
    if needs_contract:
        unknowns.append(f"{len(needs_contract)} 个任务没有完成条件 —— 它们只可能得到 UNKNOWN")
    return {"schema": "uos.task_supervision.v1", "data": data, "notes": notes,
            "unknowns": unknowns, "generated_at": moment.isoformat()}


def snapshot_stats_from(data_dir=None) -> dict:
    """把任务快照里的"改期次数"改成按契约 ref 索引（`ext:cairn:task:<uuid>`）。"""
    try:
        from .integration_snapshot import postponements
        raw = postponements(data_dir)
    except Exception:                                                 # noqa: BLE001
        return {}
    out = {}
    for row in raw.get("rows") or []:
        key = str(row.get("key") or "")
        if not key.startswith("cairn:"):
            continue
        out[f"ext:cairn:task:{key.split(':', 1)[1]}"] = {
            "due_changes": row.get("due_changes", 0),
            "due_timeline": row.get("due_timeline") or [],
            "observed_days": row.get("observed_days", 0),
        }
    return out


def render(result: dict) -> str:
    d = result["data"]
    lines = [f"# 任务监督（{d['date']}）",
             f"- 检查了 {d['checked']} 个最近到期的任务："
             + "、".join(f"{k} {v}" for k, v in d["by_verdict"].items())
             + f"　其中 **{d['needs_contract']} 个没有完成条件**",
             f"- 任务来源：Cairn（{'可用' if d['task_source']['available'] else '不可用'}，"
             f"共 {d['task_source'].get('count')} 条；引用依据 {d['task_source'].get('id_basis')}）",
             ""]
    lines.append("| 剩余 | 结论 | 任务 | 为什么 | 改期 |")
    lines.append("| ---: | --- | --- | --- | ---: |")
    for row in d["rows"]:
        left = "已逾期" if (row["days_left"] or 0) < 0 else f"{row['days_left']} 天"
        lines.append(f"| {left} | {row['verdict']} | {' '.join(str(row['title']).split())[:34]} "
                     f"| {row['why'][:46]} | {row['due_changes']} |")
    causes = [r for r in d["rows"] if r["due_changes"] and r["causes"]]
    if causes:
        lines += ["", "## 被推后过的任务：结构性归因"]
        for row in causes:
            lines.append(f"- **{' '.join(str(row['title']).split())[:36]}**"
                         f"（改期 {row['due_changes']} 次）")
            for c in row["causes"][:3]:
                lines.append(f"  - {c['cause']}：{c['evidence']}　→ {c['suggestion']}")
    if d["contract_drafts"]:
        lines += ["", f"## 待你确认的契约草案（{len(d['contract_drafts'])} 个）",
                  "（Agent 只起草，不生效；确认命令在报告末尾）"]
        for draft in d["contract_drafts"][:5]:
            lines.append(f"- {draft['objective'][:40]}　`{draft['ref']}`")
    lines += ["", "## 说明"] + [f"- {n}" for n in result["notes"]]
    if result["unknowns"]:
        lines += ["", "## 不知道的事"] + [f"- {u}" for u in result["unknowns"]]
    if d["contract_drafts"]:
        first = d["contract_drafts"][0]["ref"]
        lines += ["", "```bash",
                  "# 给一个任务补完成条件（示例）",
                  f"python run.py contract set {first} \\",
                  "  --objective \"…\" --done \"测试通过\" --evidence \"tests_passed\"",
                  "```"]
    return "\n".join(lines)
