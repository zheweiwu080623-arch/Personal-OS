"""机会分析：把一条机会按 Fit / Value / Cost / Risk / Timing / Recommendation 讲清楚。
（复用 Opportunity Engine，不另起一套逻辑。）
"""
from __future__ import annotations

from .common import finish, h2

NAME = "opportunity"


def run(svc, *, opp_id: str = "", title: str = "") -> dict:
    if opp_id:
        rec = svc.opp.col.get(opp_id)
    elif title:
        hit = [o for o in svc.opp.col.all() if title.lower() in o["title"].lower()]
        rec = hit[0] if hit else None
    else:
        rec = None
    if not rec:
        raise KeyError(opp_id or title)
    e = svc.opp.explain(rec["id"])
    md = [svc.opp.render(rec["id"])]
    md += [h2("与当前状态的对照"),
           f"- 现行目标：{len(svc.state.get().get('active_goals') or [])} 个",
           f"- 待办：{len(svc.plan.open_tasks())} 条",
           f"- 约束：{len(svc.state.get().get('current_constraints') or [])} 条"]
    return finish(svc, NAME, f"评估机会「{rec['title']}」", md, e)


render = lambda res: res["markdown"]      # noqa: E731

