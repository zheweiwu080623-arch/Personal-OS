"""回顾：对某个目标 / 项目 / 时间段，用**证据**说话。
输出：Progress / Evidence / Problems / Next decision。
"""
from __future__ import annotations

from .common import finish, h2, lines_or_empty

NAME = "review"


def run(svc, *, target: str = "") -> dict:
    goal = svc.plan.col("goals").get(target)
    project = svc.plan.col("projects").get(target)
    rec = goal or project
    title = (rec or {}).get("title") or target or "（未指定）"
    evidence = []
    if goal:
        evidence = [f"{p['at']}: {p['evidence']}" for p in goal.get("progress", [])]
    if project:
        evidence += [f"{u['at']}: {u['text']}" for u in project.get("updates", [])]
    # 作为"证据"的记忆要求更高重合度：单个汉字撞上不算相关
    mems = [m for m in svc.mem.retrieve(title, limit=8, min_overlap=2)
            if m.get("tier") in ("semantic", "episodic")]
    evidence += [f"(记忆) {m['content']}" for m in mems if m["content"] not in " ".join(evidence)]
    tasks = [t for t in svc.plan.col("tasks").all()
             if (project and t.get("project_id") == project["id"]) or title[:4] in t["title"]]
    done = [t for t in tasks if t.get("status") == "done"]
    openn = [t for t in tasks if t.get("status") == "open"]
    problems = []
    if not evidence:
        problems.append("**没有证据**：既没有 outcome 记录，也没有相关记忆 —— 无法判断进展")
    if openn and not done:
        problems.append(f"有 {len(openn)} 条未完成任务、0 条完成 —— 可能启动了太多")
    if not rec:
        problems.append("找不到对应的目标/项目记录（id 写错？）")
    if openn:
        next_decision = f"先关掉或改期这 {len(openn)} 条未完成里的至少一条，再谈新计划"
    elif evidence:
        next_decision = "已经有一定证据 —— 决定是加大投入还是收口"
    else:
        next_decision = "先把第一次证据做出来（哪怕很小），再决定要不要继续"
    md = [h2("进展（有证据才算）"), lines_or_empty([f"- {e}" for e in evidence[:12]],
                                                  "没有证据 —— 不要用感觉代替进展")]
    md += [h2("证据统计"), f"- 完成任务 {len(done)} 条 / 未完成 {len(openn)} 条 / 记忆命中 {len(mems)} 条"]
    md += [h2("问题"), lines_or_empty([f"- {p}" for p in problems], "（无）")]
    md += [h2("下一个决定"), f"- {next_decision}"]
    return finish(svc, NAME, f"回顾「{title}」", md,
                  {"target": title, "evidence": evidence, "problems": problems,
                   "next_decision": next_decision})


render = lambda res: res["markdown"]      # noqa: E731

