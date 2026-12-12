"""晚间：今天发生了什么，值不值得记下来。
读：今天的事件 / 完成的任务 / 未完成的任务。
出：日回顾 / 可能的记忆 / 状态变化。
"""
from __future__ import annotations

from .common import finish, h2, lines_or_empty, overdue, tasks_due_today, today_iso

NAME = "evening"


def run(svc, *, note: str = "", date: str = "") -> dict:
    day = date or today_iso()
    done_today = [t for t in svc.plan.col("tasks").all()
                  if t.get("status") == "done" and str(t.get("completed_at", "")).startswith(day)]
    due_today = tasks_due_today(svc, day)
    unfinished = [t for t in due_today if t not in done_today]
    late = overdue(svc, day)
    state_change = svc.state.rebuild()          # 每日重建一次，让状态跟上现实
    candidates = []
    for t in done_today:
        candidates.append({"tier": "episodic", "content": f"完成：{t['title']}",
                           "mtype": "task-done", "source": "user", "relevance": 0.5,
                           "key": f"done:{t['id']}"})
    if note:
        candidates.append({"tier": "episodic", "content": note, "mtype": "daily-note",
                           "source": "user", "relevance": 0.6, "key": f"day:{day}"})
    md = [h2("今天完成"), lines_or_empty([f"- {t['title']}" for t in done_today], "（没有记录到完成的任务）")]
    md += [h2("今天到期未完成"), lines_or_empty([f"- {t['title']}" for t in unfinished], "（无）")]
    md += [h2("逾期累计"), lines_or_empty([f"- {t['title']}（截止 {t.get('due_at')}）" for t in late], "（无）")]
    md += [h2("可能值得进长期记忆的条目"),
           lines_or_empty([f"- [{c['tier']}] {c['content']}" for c in candidates],
                          "今天没有值得长期保存的东西 —— 这很正常，不要为了填满记忆而编造条目")]
    md += [h2("状态变化"), f"- 重建后：目标 {len(state_change['active_goals'])} · "
            f"项目 {len(state_change['active_projects'])} · 待办 {len(state_change['pending_tasks'])} · "
            f"风险 {len(state_change['current_risks'])}"]
    res = finish(svc, NAME, "生成日回顾与记忆候选", md,
                 {"done": done_today, "unfinished": unfinished, "overdue": late,
                  "memory_candidates": candidates})
    return res


def commit_memory(svc, candidates: list[dict]) -> list[dict]:
    """把候选写进记忆 —— 由调用方显式触发（默认不自动写）。"""
    out = []
    for c in candidates:
        out.append(svc.mem.create(c["tier"], c["content"], mtype=c.get("mtype", "note"),
                                  source=c.get("source", "user"),
                                  relevance=c.get("relevance", 0.5), key=c.get("key", "")))
    return out


render = lambda res: res["markdown"]      # noqa: E731

