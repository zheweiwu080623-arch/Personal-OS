"""每周：五个领域各看一遍，给出下一步。
分析：Academics / Research / Projects / Opportunities / Life。
输出：进展 / 问题 / 机会 / 下周优先级。
"""
from __future__ import annotations

from ..domains import ALL as DOMAINS
from .common import finish, h2, lines_or_empty, opportunities_due_soon, overdue

NAME = "weekly"


def run(svc) -> dict:
    views = [d.view(svc) for d in DOMAINS]
    progress, problems, opps = [], [], []
    for v in views:
        if v["doing"]:
            progress.append(f"[{v['title']}] " + "；".join(v["doing"][:3]))
        if v["risks"]:
            problems.append(f"[{v['title']}] " + "；".join(v["risks"][:3]))
        if v["missing"]:
            problems.append(f"[{v['title']}] 缺口：" + "；".join(v["missing"][:2]))
    late = overdue(svc)
    if late:
        problems.append(f"[全局] 逾期任务 {len(late)} 条：" + "；".join(t["title"] for t in late[:3]))
    soon = opportunities_due_soon(svc, days=21)
    for o in soon:
        opps.append(f"{o['title']}（截止 {o.get('deadline')}）")
    ranked = sorted(svc.opp.col.all(), key=lambda o: -svc.opp.score(o)["net"])[:5]
    for o in ranked:
        if o["title"] not in " ".join(opps):
            opps.append(f"{o['title']}（net={svc.opp.score(o)['net']}）")
    next_week = [f"P{t.get('priority', 3)} {t['title']}" for t in
                 sorted(svc.plan.open_tasks(), key=lambda t: (t.get("priority", 3), t.get("due_at") or "9999"))[:8]]
    md = [h2("五个领域一览")]
    md += [d.to_text(v) for d, v in zip(DOMAINS, views)]
    md += [h2("进展"), lines_or_empty([f"- {p}" for p in progress], "本周没有可报告的进展")]
    md += [h2("问题"), lines_or_empty([f"- {p}" for p in problems], "未发现明显问题")]
    md += [h2("机会"), lines_or_empty([f"- {o}" for o in opps], "没有在册机会")]
    md += [h2("下周优先级（草案）"), lines_or_empty([f"- {n}" for n in next_week], "待办为空")]
    return finish(svc, NAME, "生成周回顾", md,
                  {"views": views, "progress": progress, "problems": problems,
                   "opportunities": opps, "next_week": next_week})


render = lambda res: res["markdown"]      # noqa: E731

