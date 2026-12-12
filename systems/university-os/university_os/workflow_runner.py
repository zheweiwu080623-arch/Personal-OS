"""Workflow Runner —— 七个工作流的唯一入口（蓝图 §5/§6、Prompt 0 §三）。

它自己**不做业务**：只负责「决定该不该跑 → 跑 → 落账 → 产生证据 → 写会话」这五件事，
业务仍在 `workflows/*` 里。

四条硬规矩：

1. **幂等**：`idempotency_key = <workflow>@<scheduled_at>`。同一把键已经跑完过 → 直接
   返回 `status=skipped(duplicate)`，**不重复发通知、不重复写证据**；
2. **超时是真的**：`isolate=True` 时工作流跑在**子进程**里，超时就 kill（不是"记一笔就算了"）；
3. **失败留痕**：任何异常都变成 `status=failed` + `error`，再抛也是这条账先落盘；
4. **每次运行至少一条证据**：AgentAction 证据（LOW 置信度，来源 `agent`），
   所以"它到底跑过没有"在证据层也查得到。
"""
from __future__ import annotations

import datetime as dt
import json
import os
import pathlib
import subprocess
import sys

from . import config
from .protocol import freshness as fr
from .workflow_process import WorkflowProcessError, run_managed_process
from .workflow_runs import WorkflowRunStore, idempotency_key
from .workflow_runtime import WorkflowRuntimeStore

TZ = dt.timezone(dt.timedelta(hours=8))


def _morning_review(svc, *, date: str = "") -> dict:
    """2.3 晨报：既有 morning（今日重点）+ **昨日实际 vs 今日调整**（`daily_review`）。"""
    from . import briefings, daily_review
    from .workflows import morning
    from .workflows.common import finish
    target_date = date or _now_local().date().isoformat()
    moment = briefings.scheduled_at(
        briefings.MORNING, target_date, getattr(svc, "data_dir", None))
    base = morning.run(svc, date=target_date)
    day = daily_review.brief(svc, now=moment)
    markdown = (base.get("markdown") or "") + "\n" + day["markdown"]
    res = finish(svc, "morning-review", "晨报：昨日实际 + 今日计划",
                 markdown.splitlines(),
                 {"morning": base.get("data") or {}, "daily": day["data"]})
    context = getattr(svc, "_workflow_context", {}) or {}
    briefing = briefings.build_morning_record(
        svc, target_date=target_date, base=base, daily=day,
        report_path=res.get("path") or "",
        generation_run_id=str(context.get("job_id") or ""),
    )
    return {"report_path": res.get("path") or "", "markdown": res.get("markdown") or "",
            "data": {"morning": base.get("data") or {}, "daily": day["data"],
                     "briefing_id": briefing.get("briefing_id"),
                     "briefing_status": briefing.get("status")},
            "actions_proposed": list(day.get("actions_proposed") or []),
            "intent": "morning_review", "briefing_id": briefing.get("briefing_id") or ""}


def _evening_review(svc, *, date: str = "") -> dict:
    """2.4 晚报：既有 evening（日回顾）+ **通知 / 机会 / 可编辑草稿**（`evening.py`）。"""
    from . import briefings, daily_review
    from . import evening as evening_mod
    from .workflows import evening as evening_wf
    from .workflows.common import finish
    target_date = date or _now_local().date().isoformat()
    moment = briefings.scheduled_at(
        briefings.EVENING, target_date, getattr(svc, "data_dir", None))
    base = evening_wf.run(svc, date=target_date)
    brief = evening_mod.brief(svc, now=moment)
    completion_day = daily_review.yesterday(svc, day=target_date, now=moment)
    completion_review = {
        "data": {"yesterday": completion_day},
        "markdown": "",
    }
    markdown = (base.get("markdown") or "") + "\n" + brief["markdown"]
    res = finish(svc, "evening-review", "晚报：通知 + 机会 + 回复草稿",
                 markdown.splitlines(),
                 {"evening": base.get("data") or {}, "brief": brief["data"],
                  "completion_review": completion_day})
    context = getattr(svc, "_workflow_context", {}) or {}
    briefing = briefings.build_evening_record(
        svc, target_date=target_date, base=base, brief=brief,
        completion_review=completion_review,
        report_path=res.get("path") or "",
        generation_run_id=str(context.get("job_id") or ""),
    )
    return {"report_path": res.get("path") or "", "markdown": res.get("markdown") or "",
            "data": {"evening": base.get("data") or {}, "brief": brief["data"],
                     "completion_review": completion_day,
                     "briefing_id": briefing.get("briefing_id"),
                     "briefing_status": briefing.get("status")},
            "actions_proposed": list(brief.get("actions_proposed") or []),
            "intent": "evening_review", "briefing_id": briefing.get("briefing_id") or ""}


def _evening_opportunity_review(svc, *, date: str = "") -> dict:
    """Prompt 4：**机会收件箱 + 可编辑回复草稿**（只出草稿，不代发）。"""
    from . import evening as evening_mod
    from .workflows.common import finish
    brief = evening_mod.brief(svc, with_drafts=True)
    res = finish(svc, "evening-opportunity", "机会收件箱与回复草稿",
                 brief["markdown"].splitlines(), {"brief": brief["data"]})
    return {"report_path": res.get("path") or "", "markdown": res.get("markdown") or "",
            "data": brief["data"], "actions_proposed": list(brief.get("actions_proposed") or []),
            "intent": "evening_opportunity_review"}


def _weekly_review(svc, *, date: str = "") -> dict:
    from .workflows import weekly
    res = weekly.run(svc)
    return {"report_path": res.get("path") or "", "markdown": res.get("markdown") or "",
            "data": res.get("data") or {}, "intent": "weekly_review"}


def _sleep_adaptive_planning(svc, *, date: str = "") -> dict:
    """睡眠感知排期（参考文档 Prompt 1 第一版）：**只出建议，绝不改日历**。

    建议如果涉及改日程，会以 `actions_proposed`（approval=yellow）的形式报出来，
    由人确认后才可能落地 —— 第一版连落地通道都还没有，所以这里只登记"本该改什么"。
    """
    from . import sleep as sleep_mod
    from .workflows.common import finish
    store = sleep_mod.SleepStore(getattr(svc, "data_dir", None))
    moment = None
    if date:
        try:
            moment = dt.datetime.fromisoformat(date).replace(
                tzinfo=TZ, hour=12, minute=0, second=0, microsecond=0)
        except ValueError:
            moment = None
    plan = sleep_mod.plan_adjustment(store, now=moment)
    base = plan["baseline"]
    md = sleep_mod.render_baseline(base) + "\n\n" + sleep_mod.render_plan(plan)
    actions = []
    if base.get("enough_data") and plan.get("suggestions"):
        actions.append({"kind": "calendar_adjustment", "approval": "yellow",
                        "summary": "根据睡眠情况调整今天的安排（第一版只建议，不自动改）",
                        "target": {"date": plan["date"]}, "executed": False})
    res = finish(svc, "sleep-plan", "生成睡眠感知的今日排期建议", md.splitlines(),
                 {"plan": plan, "baseline": base})
    return {"report_path": res.get("path") or "", "markdown": res.get("markdown") or "",
            "data": {"plan": plan, "baseline": base},
            "actions_proposed": actions, "intent": "sleep_adaptive_planning"}


def _task_supervision(svc, *, date: str = "", limit: int = 12) -> dict:
    """任务监督：评估 + 剩余工作 + 下一步 + 延期归因（参考文档 Prompt 3）。

    写回策略：**契约草案只起草不生效**（yellow + executed=false），
    任务状态一个字节都不动（Cairn 才是权威）。
    """
    from . import supervision as sup
    from .workflows.common import finish
    result = sup.supervise(svc, limit=limit)
    md = sup.render(result)
    actions = []
    if result["data"]["contract_drafts"]:
        actions.append({"kind": "confirm_task_contracts", "approval": "yellow",
                        "summary": f"确认 {len(result['data']['contract_drafts'])} 个任务的完成条件草案"
                                   "（确认后它们才可能有 DONE/UNKNOWN 之外的结论）",
                        "target": {"count": len(result["data"]["contract_drafts"])},
                        "executed": False})
    res = finish(svc, "task-supervision", "监督最近到期的任务", md.splitlines(),
                 {"supervision": result["data"]})
    return {"report_path": res.get("path") or "", "markdown": res.get("markdown") or "",
            "data": result["data"], "actions_proposed": actions,
            "intent": "task_supervision"}


def _focus_session_review(svc, *, date: str = "") -> dict:
    """专注时段复盘（Prompt 3 前半）：抓快照 → 评估 → 给出下一件最紧急的事。

    **不采集**键盘/截屏/私人窗口/浏览历史；没有证据时只请人补**一句话**。
    """
    from . import focus as focus_mod
    store = focus_mod.FocusStore(getattr(svc, "data_dir", None))
    cap = focus_mod.capture(svc, store=store)
    if not cap.get("ok"):
        md = [f"# 专注时段复盘（{date or '今天'}）", f"- **没取到**：{cap.get('reason')}",
              f"- {cap.get('unknown') or ''}"]
        from .workflows.common import finish
        res = finish(svc, "focus-review", "专注时段复盘", md,
                     {"capture": cap})
        return {"report_path": res.get("path") or "", "markdown": res.get("markdown") or "",
                "data": {"capture": cap},
                "actions_proposed": [], "intent": "focus_session_review",
                "unknowns": [str(cap.get("unknown") or cap.get("reason"))]}
    sessions = store.all()
    md = [f"# 专注时段复盘（{date or '今天'}）",
          f"- 新开 {cap['opened']} · 已复盘 {cap['reviewed']} · **待你补一句话 {cap['needs_checkin']}**"
          f"（共看到 {cap['sessions_seen']} 个时段）"]
    recent = sessions[-5:]
    for rec in recent:
        md += ["", focus_mod.render_session(rec)]
    if not sessions:
        md += ["", "（Cairn 里目前没有专注记录 —— 这一项要等你开始用它的专注计时才有数据；"
                   "系统不会为了「有输出」而编一段专注。）"]
    needs = [r["ref"] for r in sessions if r.get("status") == "needs_checkin"]
    actions = []
    if needs:
        actions.append({"kind": "ask_user_checkin", "approval": "yellow",
                        "summary": f"{len(needs)} 个专注时段没有可核实证据，需要你补一句话",
                        "target": {"refs": needs[:5]}, "executed": False})
    from .workflows.common import finish
    res = finish(svc, "focus-review", "专注时段复盘", md, {"capture": cap, "needs_checkin": needs})
    return {"report_path": res.get("path") or "", "markdown": res.get("markdown") or "",
            "data": {"capture": cap, "needs_checkin": needs, "sessions": len(sessions)},
            "actions_proposed": actions, "intent": "focus_session_review"}


def _weekly_interest_recommendation(svc, *, date: str = "", write: bool = True) -> dict:
    """每周兴趣推荐（Prompt 5）。

    产出一份可点击的提案 + 把候选**收进资料库（状态=待审阅）**；
    然后**尝试自动执行**（第 5/6 步）——见 `_try_auto_execute`。
    """
    from . import recommend as rec
    from .workflows.common import finish
    try:
        from .cli import _catalog_client
        catalog = _catalog_client(svc)
    except Exception:                                               # noqa: BLE001
        catalog = None
    result = rec.weekly(svc, write=write, catalog=catalog)
    auto = _try_auto_execute(svc, result)
    md = rec.render(result) + "\n" + auto["markdown"]
    actions = []
    if result["data"]["music"]["apple_links"]:
        actions.append({"kind": "apple_music_playlist",
                        "approval": "grant" if auto["executed"] else "red",
                        "summary": auto["summary"] or
                                   "把这周的提案做成 Apple Music 私人歌单（需要先授权官方接口）",
                        "target": {"tracks": result["data"]["music"]["kept"]},
                        "next_step": "python run.py playlist plan → playlist approve <plan_id>"
                                     "（RED，一次一用；没配令牌会被如实拒绝）",
                        "executed": bool(auto["executed"]),
                        "auto_reason": auto["reason"]})
    if auto.get("downloads") is not None:
        actions.append({"kind": "resource_download",
                        "approval": "grant" if auto["downloads"].get("ran") else "yellow",
                        "summary": auto["downloads"].get("reason") or "资源下载",
                        "target": {}, "executed": bool(auto["downloads"].get("ran"))})
    if result["data"]["library"]["by_status"].get("待审阅"):
        actions.append({"kind": "review_library", "approval": "green",
                        "summary": f"{result['data']['library']['by_status']['待审阅']} 条待你审阅"
                                   "（已收藏/已完成/已忽略）", "target": {}, "executed": False})
    res = finish(svc, "weekly-interest", "每周兴趣推荐与资料库整理", md.splitlines(),
                 {"weekly": result["data"], "auto": auto["record"]})
    return {"report_path": res.get("path") or "", "markdown": res.get("markdown") or "",
            "data": result["data"], "actions_proposed": actions,
            "intent": "weekly_interest_recommendation"}


def _world_observation_loop(svc, *, date: str = "") -> dict:
    """Observe registered sources, infer candidates, and propose undated schedules.

    This is the periodic integration point.  It gets a real run window from the
    previous successful *world_observation_loop* run, not from a hardcoded day.
    Completion authority is untouched: observations are evidence-derived, and
    scheduling proposals remain SYSTEM_PROPOSED until the user confirms them.
    """
    from . import observations, scheduling
    from .workflows.common import finish

    run_store = WorkflowRunStore(getattr(svc, "data_dir", None))
    previous = [r for r in run_store.merged()
                if r.get("workflow_name") == "world_observation_loop"
                and r.get("status") in ("done", "skipped")]
    since = previous[0].get("started_at") if previous else ""
    if not since:
        since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=24)).isoformat()
    source_ids = list(
        (getattr(svc, "_workflow_context", {}) or {}).get("observation_source_ids") or []
    ) or None
    observed = observations.observe(svc, source_ids=source_ids)
    proposed = scheduling.propose_undated(svc, limit=20)
    brief = observations.brief(svc, since=since, limit=15)
    proposal_rows = scheduling.list_proposals(
        getattr(svc, "data_dir", None), status=scheduling.PENDING)
    proposals = proposal_rows.get("items") or []
    new_ids = set(observed.get("observations_created") or [])
    new_rows = [r for r in brief.get("rows") or [] if r.get("id") in new_ids]
    candidates = [r for r in new_rows
                  if r.get("possible_task") or r.get("possible_deadline")]
    schedule_new = set(proposed.get("created") or [])
    schedule_rows = proposals
    stale_undated = _stale_undated_tasks(svc)
    actions = []
    if candidates:
        actions.append({"kind": "review_observation_candidates", "approval": "yellow",
                        "summary": f"审阅 {len(candidates)} 条新推断候选",
                        "target": {"observations": [r["id"] for r in candidates[:10]]},
                        "executed": False})
    if schedule_rows:
        actions.append({"kind": "confirm_schedule_proposals", "approval": "yellow",
                        "summary": f"审阅 {len(schedule_rows)} 个待确认的无日期任务排期提议",
                        "target": {"proposals": [r["id"] for r in schedule_rows[:10]]},
                        "executed": False})
    if stale_undated:
        actions.append({"kind": "review_stale_undated_tasks", "approval": "green",
                        "summary": f"{len(stale_undated)} 个任务等待 ≥7 天且没有日期；"
                                   "先决定保留、拆分还是放弃",
                        "target": {"tasks": [r["ref"] for r in stale_undated[:10]]},
                        "executed": False})
    lines = [f"# 自主观察循环 · {(date or dt.datetime.now(TZ).date().isoformat())}", "",
             f"> 观察窗口起点：{since}", "",
             "## 一、发生了什么",
             f"- 同步来源 {len((observed.get('sync') or {}).get('sources') or [])} 个；"
             f"新增规范化观察 {len(observed.get('observations_created') or [])} 条；"
             f"重复 {len(observed.get('observations_duplicate') or [])} 条。",
             f"- 当前仍在关注面 {observed.get('summary', {}).get('open', 0)} 条；"
             f"待判断 {observed.get('summary', {}).get('needs_review', 0)} 条。", "",
             "## 二、最有用的变化"]
    if candidates:
        for row in candidates[:8]:
            detail = []
            if row.get("possible_task"):
                detail.append("可能形成任务")
            deadline = row.get("possible_deadline") or {}
            if deadline:
                detail.append("可能截止 " + " ".join(
                    x for x in (deadline.get("date"), deadline.get("time")) if x))
            lines.append(f"- **{row.get('summary')}**（{row.get('source')}；"
                         + "；".join(detail) + "）")
    else:
        lines.append("- 没有达到候选阈值的新变化；普通叙述不会被强行变成任务。")
    lines += ["", "## 三、无日期任务的排期",
              f"- 本轮新建提议 {len(schedule_new)} 个；待确认总数 {len(schedule_rows)} 个。"]
    for row in schedule_rows[:8]:
        lines.append(f"- {row.get('title')} → {row.get('proposed_date')} "
                     f"{row.get('proposed_window')}（{row.get('confidence')}；SYSTEM_PROPOSED）")
    if not schedule_rows:
        lines.append("- 本轮没有新的可提议任务。")
    lines += ["", "## 四、我主动发现但你没有点名的事"]
    if stale_undated:
        worst = stale_undated[0]
        lines.append(f"- **{worst['title']}** 已等待 {worst['age_days']} 天仍没有日期；"
                     "建议先决定是否保留，再安排时间。")
    stale_sources = (observed.get("sync") or {}).get("totals", {}).get("problems", 0)
    if stale_sources:
        lines.append(f"- 本轮有 {stale_sources} 个来源不可用/离线；"
                     "这不是「没有变化」，而是「不知道那边有没有变化」。")
    if not stale_undated and not stale_sources:
        lines.append("- 本轮没有足够证据支持额外结论。")
    lines += ["", "## 五、需要你决定"]
    if actions:
        lines += [f"- {a['summary']}（只提议，未执行）" for a in actions]
    else:
        lines.append("- 无。")
    unknown = list(observed.get("unknowns") or []) + list(proposed.get("unknowns") or [])
    if unknown:
        lines += ["", "## 不知道的事"] + [f"- {x}" for x in unknown]
    lines += ["", "## 边界",
              "- 观察只来自已注册来源；低相关且无候选的内容自动移出关注面但保留历史。",
              "- 推断和排期都不等于用户承诺；没有修改 Cairn 的任务或截止日期。",
              "- 文件/笔记变化只是进展线索，不会直接判定任务完成。"]
    payload = {
        "schema": "uos.world_observation_loop.v1",
        "since": since,
        "observation_run": observed,
        "schedule_proposals": proposed,
        "new_candidates": candidates,
        "stale_undated_tasks": stale_undated[:10],
    }
    res = finish(svc, "world-observation-loop", "同步已注册来源并生成观察摘要",
                 lines, payload)
    return {"report_path": res.get("path") or "", "markdown": res.get("markdown") or "",
            "data": payload, "actions_proposed": actions,
            "intent": "world_observation_loop"}


def _stale_undated_tasks(svc, *, days: int = 7) -> list[dict]:
    from .scheduling import actionable_title
    from .protocol import external_tasks
    view = external_tasks.cairn_tasks(svc, status="open", limit=300)
    if not view.get("available"):
        return []
    now = dt.datetime.now(dt.timezone.utc)
    rows = []
    for task in view.get("items") or []:
        if (task.get("due_at") or not task.get("created_at")
                or not actionable_title(task.get("title") or "")):
            continue
        try:
            created = dt.datetime.fromisoformat(
                str(task["created_at"]).replace("Z", "+00:00"))
        except ValueError:
            continue
        if created.tzinfo is None:
            created = created.replace(tzinfo=dt.timezone.utc)
        age = max(0, (now - created).days)
        if age >= days:
            rows.append({"ref": f"ext:cairn:task:{task.get('external_id')}",
                         "title": task.get("title"), "age_days": age,
                         "priority": task.get("priority")})
    rows.sort(key=lambda r: (r["age_days"], r.get("priority") or 9), reverse=True)
    return rows


def _try_auto_execute(svc, result: dict) -> dict:
    """有常设授权就试一次自动执行；没有就明说"退回等人批"。**失败绝不当成功。**"""
    from . import apple_music as am
    from . import downloaders as dl
    from .external_writes import DownloadPolicy, execute_auto, plan_playlist
    from .grants import GrantStore

    data_dir = getattr(svc, "data_dir", None)
    lines = ["", "## 自动执行（第 5 / 6 步）"]
    record: dict = {}
    summary = reason = ""
    executed = False
    policy = DownloadPolicy(data_dir).get()
    grants = GrantStore(data_dir)
    plan_out = plan_playlist(svc)
    if plan_out.get("ok"):
        plan = plan_out["plan"]
        decision = grants.may_execute("apple_music_playlist", target=plan.get("target") or "")
        record["playlist_grant"] = decision
        lines.append(f"- 歌单计划：`{plan['id']}`（{plan['payload'].get('track_count')} 首）")
        lines.append(f"- 常设授权：{decision['reason']}")
        if decision["ok"]:
            allow = policy.get("network") == "on"
            client = am.client_for(data_dir) if allow else None
            out = execute_auto(svc, plan["id"], allow_network=allow, client=client)
            executed = bool(out.get("ok"))
            reason = out.get("reason") or ""
            summary = (("已自动建/更新歌单：" + reason) if executed
                       else ("自动执行没成（" + reason + "），已退回等你批一次"))
            lines.append(f"- 执行：{'✅ 成功' if executed else '❌ 没成'} —— {reason}")
        else:
            reason = decision["reason"]
            summary = "把这周的提案做成 Apple Music 私人歌单（没有常设授权 → 等你批一次）"
            lines.append("- 执行：没做（没有常设授权 → 照 RED 走）")
    else:
        reason = plan_out.get("reason") or ""
        lines.append(f"- 歌单计划：没出（{reason}）")
    record["playlist_executed"] = executed

    downloads = None
    try:
        from .cli import _download_candidates
        items = _download_candidates(svc)
    except Exception:                                               # noqa: BLE001
        items = []
    if items:
        dl_out = dl.run(svc, items, dry_run=policy.get("network") != "on")
        downloads = {"reason": dl_out.get("reason"), "ran": bool(dl_out.get("done")),
                     "checked": len(dl_out.get("checked") or []),
                     "done": len(dl_out.get("done") or [])}
        lines.append(f"- 下载：{dl_out.get('reason')}")
    elif result["data"]["video"].get("needs_review"):
        downloads = {"reason": "来源未验证（葡萄），一条都没下", "ran": False,
                     "checked": 0, "done": 0}
        lines.append("- 下载：" + downloads["reason"])
    record["downloads"] = downloads
    lines.append("- 纪律：凭据、常设授权、`network` 开关、来源白名单 —— "
                 "任何一环没满足，都不会偷偷发出去")
    return {"markdown": "\n".join(lines), "summary": summary, "reason": reason,
            "executed": executed, "record": record, "downloads": downloads}


# 白名单：只有这些名字能被 runner 调用（与蓝图 §5.2 的七个对应，先落三个已实现的）
WORKFLOWS = {
    "sleep_adaptive_planning": _sleep_adaptive_planning,
    "focus_session_review": _focus_session_review,
    "task_supervision": _task_supervision,
    "weekly_interest_recommendation": _weekly_interest_recommendation,
    "morning_review": _morning_review,
    "evening_review": _evening_review,
    "weekly_academic_research_review": _weekly_review,
    "evening_opportunity_review": _evening_opportunity_review,
    "world_observation_loop": _world_observation_loop,
}

# 七个契约都落地了（Prompt 4 的"机会收件箱 + 回复草稿"在第十六轮补上）
NOT_IMPLEMENTED_YET: dict[str, str] = {}


def _now_local() -> dt.datetime:
    return dt.datetime.now(TZ)


def _slot(moment: dt.datetime, minute: int = 0) -> str:
    """把时刻归到"整点档"——同一天的同一档算同一次运行（幂等的粒度）。"""
    return moment.replace(minute=minute, second=0, microsecond=0).isoformat()


def _sources_checked(svc) -> list[dict]:
    out = []
    for row in fr.source_freshness(svc).get("sources") or []:
        out.append({"source": row.get("source"), "status": row.get("freshness"),
                    "as_of": row.get("last_pull") or ""})
    return out


def _classify_failure(exc: BaseException, *, timed_out: bool = False) -> dict:
    """Map runtime failures into the small Day 3 failure taxonomy."""
    if timed_out or isinstance(exc, subprocess.TimeoutExpired):
        return {"code": "TIMEOUT", "stage": "PROCESS_EXECUTION", "retryable": True}
    if isinstance(exc, WorkflowProcessError):
        return {
            "code": exc.failure_code or "PROCESS_CRASH",
            "stage": (exc.process or {}).get("failure_stage") or "PROCESS_EXECUTION",
            "retryable": (exc.failure_code or "PROCESS_CRASH") in (
                "TRANSIENT", "TIMEOUT", "PROCESS_CRASH"
            ),
        }
    if isinstance(exc, (ConnectionError, TimeoutError)):
        return {"code": "TRANSIENT", "stage": "DEPENDENCY", "retryable": True}
    if isinstance(exc, (PermissionError,)):
        return {"code": "AUTHORIZATION_ERROR", "stage": "AUTHORIZATION", "retryable": False}
    if isinstance(exc, (ValueError, TypeError, KeyError)):
        return {"code": "INVALID_INPUT", "stage": "INPUT", "retryable": False}
    if isinstance(exc, OSError):
        return {"code": "CONFIGURATION_ERROR", "stage": "CONFIGURATION", "retryable": False}
    return {"code": "UNKNOWN", "stage": "WORKFLOW", "retryable": False}


def _runtime_response(projection: dict, reason: str) -> dict:
    status = {
        "CIRCUIT_OPEN": "blocked",
        "RETRY_WAIT": "retry_wait",
        "ALREADY_RUNNING": "running",
        "INTERRUPTED": "interrupted",
    }.get(reason, "blocked")
    return {
        "status": status,
        "error": projection.get("failure_summary") or reason,
        "runtime": projection,
        "duplicate": reason == "ALREADY_RUNNING",
        "runtime_refusal": reason,
    }


def run(svc, name: str, *, scheduled_at: str = "", trigger: str = "manual",
        isolate: bool = False, timeout_sec: int = 900, date: str = "",
        slot_minute: int = 0, next_run_at: str = "", version: int = 1,
        source_ids: list[str] | None = None, managed: bool = False,
        manual_recovery: bool = False, recovery_reason: str = "",
        principal: str = "user") -> dict:
    """跑一次工作流并落账。返回那条 run 记录（含 status / report_path / evidence）。"""
    if name not in WORKFLOWS:
        hint = NOT_IMPLEMENTED_YET.get(name)
        raise ValueError(f"没有这个工作流：{name}" + (f"（{hint}）" if hint else
                                                    f"（可用：{', '.join(WORKFLOWS)}）"))
    store = WorkflowRunStore(config.data_dir() if getattr(svc, "data_dir", None) is None
                             else svc.data_dir)
    moment = dt.datetime.fromisoformat(scheduled_at) if scheduled_at else _now_local()
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=TZ)
    # Most scheduled workflows are hourly/idempotent at minute 00.  A
    # sub-hour daemon passes an already-normalized 15-minute boundary so that
    # separate quarter-hour runs do not collapse into the same hourly key.
    minute = int(slot_minute)
    if minute < 0 or minute > 59:
        raise ValueError(f"slot_minute 要在 0..59 之间，收到 {slot_minute}")
    slot = _slot(moment, minute=minute)
    base_key = idempotency_key(name, slot)
    key = base_key if int(version) <= 1 else f"{base_key}#v{int(version)}"

    managed_effective = bool(managed or name == "world_observation_loop")
    runtime = WorkflowRuntimeStore(
        config.data_dir() if getattr(svc, "data_dir", None) is None else svc.data_dir
    )
    previous = store.by_key(key)
    if previous and previous.get("status") in ("done", "skipped"):
        done = dict(previous)
        done["duplicate"] = True
        done["note"] = f"这一档已经跑过了（{previous.get('status')}），不重复执行"
        return done
    if managed_effective and previous and previous.get("status") == "running":
        projection = runtime.projection(name)
        return {
            "status": "interrupted" if projection.get("status") == "STALE" else "running",
            "error": "同一逻辑运行仍有未完成记录；不会自动创建新的执行。",
            "duplicate": True,
            "runtime": projection,
            "job_id": previous.get("job_id") or "",
            "session_id": previous.get("session_id") or "",
        }

    claim = None
    if managed_effective:
        claim = runtime.claim(
            name, scheduled_at=slot, trigger=trigger, timeout_sec=timeout_sec,
            source_ids=source_ids, manual_recovery=manual_recovery,
            principal=principal, recovery_reason=recovery_reason,
        )
        if not claim.get("ok"):
            reason = claim.get("reason") or "RUNTIME_REJECTED"
            if reason == "ALREADY_RUNNING":
                active = claim.get("active") or {}
                existing = store.by_job_id(active.get("job_id") or "")
                if existing:
                    done = dict(existing)
                    done["duplicate"] = True
                    done["runtime"] = claim.get("projection")
                    done["note"] = "同一工作流实例已有活动执行；返回原会话。"
                    return done
            return _runtime_response(claim.get("projection") or {}, reason)

    started = store.start(name, scheduled_at=slot, trigger=trigger, timeout_sec=timeout_sec,
                          input_snapshot={"date": date or slot[:10]},
                          agent_runtime={"kind": "deterministic", "name": "uos-core",
                                         "isolate": bool(isolate)},
                          idempotency_key_override=key,
                          job_id=(claim or {}).get("active", {}).get("job_id", ""),
                          session_id=(claim or {}).get("active", {}).get("session_ref", ""),
                          attempt_id=(claim or {}).get("active", {}).get("attempt_ref", ""))
    job_id = started["job_id"]
    session = svc.sessions.start(f"workflow:{name}", agent="workflow-runner",
                                 intent=name,
                                 session_id=(claim or {}).get("active", {}).get("session_ref", ""))
    sid = session["id"]
    t0 = dt.datetime.now(TZ)
    result: dict = {}
    status = "done"
    error = ""
    failure = {"code": "", "stage": "", "retryable": False}
    process_meta: dict = {}
    previous_context = getattr(svc, "_workflow_context", None)
    svc._workflow_context = {
        "name": name,
        "job_id": job_id,
        "scheduled_at": slot,
        "trigger": trigger,
        "next_run_at": next_run_at,
        "observation_source_ids": list(source_ids or []),
    }
    try:
        effective_date = date or slot[:10]
        if isolate:
            result = _run_isolated(
                svc, name, slot, timeout_sec, date=effective_date,
                job_id=job_id, trigger=trigger, next_run_at=next_run_at,
                source_ids=source_ids, managed=managed_effective,
                on_process=(lambda meta: runtime.attach_process(
                    name, (claim or {}).get("active", {}).get("attempt_ref", ""), meta
                )) if managed_effective else None,
                on_heartbeat=(lambda: runtime.heartbeat(
                    name, (claim or {}).get("active", {}).get("attempt_ref", "")
                )) if managed_effective else None)
            process_meta = result.pop("_process", {}) or {}
        else:
            result = WORKFLOWS[name](svc, date=effective_date)
    except subprocess.TimeoutExpired as exc:
        status, error = "timeout", f"超过 {timeout_sec}s 仍未结束（已杀掉子进程）"
        failure = _classify_failure(exc, timed_out=True)
    except WorkflowProcessError as exc:
        process_meta = exc.process or {}
        status = "timeout" if process_meta.get("timed_out") else "failed"
        error = f"{type(exc).__name__}: {exc}"
        failure = _classify_failure(exc, timed_out=status == "timeout")
    except Exception as exc:                                        # noqa: BLE001
        status, error = "failed", f"{type(exc).__name__}: {exc}"
        failure = _classify_failure(exc)
    finally:
        if previous_context is None:
            try:
                delattr(svc, "_workflow_context")
            except AttributeError:
                pass
        else:
            svc._workflow_context = previous_context
    duration_ms = int((dt.datetime.now(TZ) - t0).total_seconds() * 1000)

    evidence_ids: list[str] = []
    if status == "done":
        from .protocol import boundary
        out = boundary.WriteBoundary(svc).propose_agent_result(
            action=f"workflow:{name}", target=result.get("report_path") or name,
            result="success", agent="workflow-runner", session_id=sid,
            related={"source": "workflow_runner"})
        ev = out.get("evidence") or {}
        if ev.get("id"):
            evidence_ids.append(ev["id"])

    fresh = fr.state_freshness(svc)
    run_rec = store.finish(
        job_id, status=status, report_path=result.get("report_path") or "",
        sources_checked=_sources_checked(svc),
        data_freshness={"state": fresh.get("state"),
                        "stale_sources": fresh.get("stale_sources") or [],
                        "unavailable_sources": fresh.get("unavailable_sources") or []},
        tools_called=list(result.get("tools_called") or []),
        actions_proposed=list(result.get("actions_proposed") or []),
        evidence_created=evidence_ids, error=error,
        note=f"{duration_ms}ms")
    svc.sessions.record_tool(sid, f"workflow:{name}", ok=status == "done",
                             summary=f"{status} {duration_ms}ms")
    if evidence_ids:
        svc.sessions.record_evidence(sid, evidence_ids)
    svc.sessions.record_unresolved(sid, [] if status == "done"
                                   else [f"这次运行没成功：{error or status}"])
    svc.sessions.finish(sid, f"{name}: {status}", status="done" if status == "done" else "failed")
    if status != "done":
        svc.audit.record(agent=f"workflow-runner:{name}", request=f"run {name}",
                         decision=f"workflow-{status}", tool=f"workflow:{name}",
                         tool_input={"scheduled_at": slot}, result=error or status)

    briefing_id = ""
    if name in ("morning_review", "evening_review"):
        from . import briefings
        kind = briefings.MORNING if name == "morning_review" else briefings.EVENING
        target_date = date or slot[:10]
        if status == "done":
            if evidence_ids:
                briefings.BriefingStore(
                    getattr(svc, "data_dir", None)
                ).attach_generation_evidence(job_id, evidence_ids)
            row = briefings.BriefingStore(
                getattr(svc, "data_dir", None)).latest(kind, target_date)
            briefing_id = str((row or {}).get("briefing_id") or "")
        else:
            row = briefings.record_failure(
                svc, kind=kind, target_date=target_date,
                generation_run_id=job_id,
                error=error or status,
            )
            briefing_id = str(row.get("briefing_id") or "")

    merged = store.by_key(key) or run_rec
    merged["session_id"] = sid
    merged["duration_ms"] = duration_ms
    merged["markdown"] = result.get("markdown") or ""
    if briefing_id:
        merged["briefing_id"] = briefing_id
    if managed_effective and claim:
        runtime_result = runtime.finish_attempt(
            name, claim, status=status, error=error,
            failure_code=failure.get("code") or "",
            failure_stage=failure.get("stage") or "",
            retryable=bool(failure.get("retryable")),
            exit_code=process_meta.get("exit_code"),
            termination_state=process_meta.get("termination_state") or "not_applicable",
            process=process_meta,
            log_text=(process_meta.get("stdout") or "") + "\n" + (process_meta.get("stderr") or ""),
        )
        runtime_projection = runtime_result.get("projection") or {}
        merged["runtime"] = runtime_projection
        merged["attempt_receipt"] = runtime_result.get("receipt")
        merged["failure_code"] = failure.get("code") or ""
        merged["failure_stage"] = failure.get("stage") or ""
        merged["termination_state"] = (runtime_result.get("receipt") or {}).get("termination_state") or ""
        merged["circuit_state"] = runtime_projection.get("circuit_state") or ""
        if runtime_projection.get("status") == "CIRCUIT_OPEN":
            status = "blocked"
        merged["status"] = status
    return merged


def _run_isolated(svc, name: str, slot: str, timeout_sec: int, *, date: str = "",
                  job_id: str = "", trigger: str = "manual",
                  next_run_at: str = "", source_ids: list[str] | None = None,
                  managed: bool = False, on_process=None, on_heartbeat=None) -> dict:
    """在子进程里跑（超时能真杀掉）。子进程只产出结果，不写 run 账（父进程写）。"""
    run_py = pathlib.Path(__file__).resolve().parent.parent / "run.py"
    data_dir = pathlib.Path(getattr(svc, "data_dir", None) or config.data_dir())
    argv = [sys.executable, "-X", "utf8", str(run_py), "--data-dir", str(data_dir),
            "workflow", "_exec", name, "--scheduled-at", slot,
            "--date", date or slot[:10], "--job-id", job_id,
            "--trigger", trigger, "--next-run-at", next_run_at, "--json"]
    for source_id in source_ids or []:
        argv.extend(["--source", source_id])
    if managed:
        proc_result = run_managed_process(
            argv, cwd=str(pathlib.Path(run_py).resolve().parent),
            timeout_sec=timeout_sec, on_start=on_process,
            on_heartbeat=on_heartbeat,
        )
        if proc_result.get("timed_out"):
            raise WorkflowProcessError(
                f"超过 {timeout_sec}s 仍未结束（已请求终止进程树）",
                failure_code="TIMEOUT", process=proc_result,
            )
        if not proc_result.get("termination_confirmed"):
            raise WorkflowProcessError(
                "进程树终止未确认，拒绝把它当作已结束",
                failure_code="TERMINATION_UNCONFIRMED", process=proc_result,
            )
        if proc_result.get("exit_code") != 0:
            raise WorkflowProcessError(
                f"子进程退出码 {proc_result.get('exit_code')}："
                f"{(proc_result.get('stderr') or '')[-300:]}",
                failure_code="PROCESS_CRASH", process=proc_result,
            )
        text = (proc_result.get("stdout") or "").strip()
    else:
        kwargs = {}
        if os.name == "nt":
            # Preserve generic workflow behavior. The managed world-observation
            # path above uses a Job Object instead.
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startupinfo.wShowWindow = getattr(subprocess, "SW_HIDE", 0)
            kwargs["startupinfo"] = startupinfo
            kwargs["creationflags"] = (
                getattr(subprocess, "CREATE_NEW_CONSOLE", 0x00000010)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
            )
        proc = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=timeout_sec, **kwargs)
        if proc.returncode != 0:
            raise RuntimeError(f"子进程退出码 {proc.returncode}：{(proc.stderr or '')[-300:]}")
        text = (proc.stdout or "").strip()
    try:
        # 子进程输出的是 pretty-printed JSON（多行）—— 要整段解析，不能只取最后一行
        payload = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        if start < 0:
            raise RuntimeError(f"子进程没有输出 JSON：{text[:200]!r}")
        payload = json.loads(text[start:])
    if not payload.get("ok"):
        raise RuntimeError(payload.get("error") or "子进程报告失败")
    if managed:
        payload["_process"] = proc_result
    return payload


def list_workflows() -> dict:
    return {"implemented": sorted(WORKFLOWS), "not_yet": NOT_IMPLEMENTED_YET}
