"""机会：实习、科研、竞赛、交流 —— 与 Opportunity Engine 共用同一份数据。"""
from .base import render, summarize

NAME = "opportunities"
TITLE = "机会"


def view(svc) -> dict:
    res = summarize(svc, NAME, TITLE)
    ranked = sorted(svc.opp.col.all(),
                    key=lambda o: -svc.opp.score(o)["net"])
    res["ranked"] = [{"id": o["id"], "title": o["title"], "net": svc.opp.score(o)["net"],
                      "deadline": o.get("deadline"), "status": o.get("status")} for o in ranked[:8]]
    return res


def to_text(res: dict) -> str:
    text = render(res)
    if res.get("ranked"):
        text += "\n  · 排在最前的机会（net 为估计值）：" + "；".join(
            f"{o['title']}(net={o['net']})" for o in res["ranked"][:4])
    return text

