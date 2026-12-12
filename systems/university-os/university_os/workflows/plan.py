"""规划：给一个目标 / 项目 / 时间约束，产出计划与取舍。
输出：Plan / Trade-offs / Risks / Next actions（默认只建议，不擅自建任务）。
"""
from __future__ import annotations

from .common import finish, h2, lines_or_empty

NAME = "plan"


def run(svc, *, target: str = "", constraint: str = "", hours: float = 0.0) -> dict:
    goal = svc.plan.col("goals").get(target)
    project = svc.plan.col("projects").get(target)
    title = (goal or project or {}).get("title") or target or "（未指定目标）"
    related = svc.mem.retrieve(title, limit=6)
    facts = [c for c in svc.ctx.all()
             if c.get("type") in ("CONSTRAINT", "PREFERENCE", "FACT") and title
             and (title[:4] in c["content"] or c.get("domain") == (goal or {}).get("domain"))]
    tasks = [t for t in svc.plan.open_tasks()
             if (project and t.get("project_id") == project["id"]) or title[:4] in t["title"]]
    steps = []
    if project:
        steps.append(f"确认「{project['title']}」本周的唯一关键结果（一个就够）")
    steps.append(f"把「{title}」拆成 <=2 小时的第一个动作，今天就做掉")
    steps.append("安排一段不受打扰的连续时间（>=90 分钟），不要靠碎片时间推进")
    steps.append("记录一次进展（Project update），让 State 与 Memory 跟上")
    tradeoffs = []
    if hours:
        tradeoffs.append(f"投入约 {hours} h —— 会挤占同等时长的科研块 / 课程复习")
    else:
        tradeoffs.append("未给出时间预算 —— 不设上限的计划等于没有计划")
    if constraint:
        tradeoffs.append(f"已声明约束：{constraint}")
    for c in facts[:4]:
        if c.get("type") == "CONSTRAINT":
            tradeoffs.append(f"硬约束：{c['content']}")
    risks = [f"证据不足：这条计划只有 {len(related)} 条相关记忆支撑，可能偏离实际"
             if len(related) < 2 else "记忆支撑尚可（>=2 条），但仍需人确认"]
    if tasks:
        risks.append(f"已有 {len(tasks)} 条相关未完成任务 —— 小心重复造任务")
    md = [h2("计划"), lines_or_empty([f"{i+1}. {s}" for i, s in enumerate(steps)], "（无）")]
    md += [h2("取舍（Trade-offs）"), lines_or_empty([f"- {t}" for t in tradeoffs], "（无）")]
    md += [h2("风险"), lines_or_empty([f"- {r}" for r in risks], "（无）")]
    md += [h2("下一步动作（建议，未自动创建任务）"),
           lines_or_empty([f"- {s}" for s in steps[1:2]], "（无）")]
    md += [h2("相关记忆"), lines_or_empty([f"- ({m['score']}) {m['content']}" for m in related], "（没有命中记忆）")]
    return finish(svc, NAME, f"为「{title}」生成计划", md,
                  {"target": title, "steps": steps, "tradeoffs": tradeoffs, "risks": risks,
                   "related_memory": related})


render = lambda res: res["markdown"]      # noqa: E731

