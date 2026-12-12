"""决策：读目标 / 约束 / 状态 / 相关记忆 / 机会成本，产出选项而不是结论。
输出：Options / Trade-offs / Recommendation / Uncertainty。
"""
from __future__ import annotations

from .common import finish, h2, lines_or_empty

NAME = "decision"


def run(svc, *, question: str = "") -> dict:
    if not question:
        raise ValueError("decision 需要一个 --question")
    state = svc.state.get()
    mems = svc.mem.retrieve(question, limit=6)
    constraints = state.get("current_constraints") or []
    goals = state.get("active_goals") or []
    opps = sorted(svc.opp.col.all(), key=lambda o: -svc.opp.score(o)["net"])[:3]
    options = [
        {"name": "做（现在就投入）",
         "pros": ["最快拿到反馈", "避免拖延带来的隐性成本"],
         "cons": ["会挤占主线（见下方机会成本）"]},
        {"name": "不做（明确拒绝）",
         "pros": ["保护注意力与连续性", "让主线不被打断"],
         "cons": ["可能错过窗口期；如果是机会类，窗口可能不再来"]},
        {"name": "先小步试探（限时 30–60 分钟）",
         "pros": ["用最低成本消除关键未知", "拿到信息再决定，避免拍脑袋"],
         "cons": ["需要明确「试探结束」的判断标准，否则会变成半途而废"]},
    ]
    tradeoffs = []
    for c in constraints[:4]:
        tradeoffs.append(f"约束 · {c['content']}（来源 {c['source']}，置信度 {c['confidence']}）")
    for g in goals[:3]:
        tradeoffs.append(f"现行目标 · {g['title']} —— 任何新决定都要与它对齐")
    if opps:
        tradeoffs.append("机会成本 · 若做这件事，排在前面的是：" +
                         "；".join(f"{o['title']}(net={svc.opp.score(o)['net']})" for o in opps))
    uncertainty = []
    if not mems:
        uncertainty.append("记忆里没有相关内容 —— 缺乏历史依据，判断容易偏")
    if not constraints and not goals:
        uncertainty.append("还没有约束/目标数据 —— 现在做的是**无参照系**的判断")
    uncertainty.append("本推荐基于已登记信息，不包含未记录的现实因素（身体状况、情绪、他人安排）")
    recommendation = ("先「小步试探」：把关键未知写成 2–3 个问题，限时 60 分钟回答；"
                      "答完再决定做/不做。" if mems or goals else
                      "先把目标与约束补进系统（哪怕三条），再做这个决定 —— 否则只是在猜。")
    md = [h2(f"决策：{question}")]
    md += [h2("选项")]
    for o in options:
        md.append(f"- **{o['name']}**")
        md.append(f"  - 支持：{'；'.join(o['pros'])}")
        md.append(f"  - 反对：{'；'.join(o['cons'])}")
    md += [h2("取舍与会拿什么去换"), lines_or_empty([f"- {t}" for t in tradeoffs], "- （没有约束/目标数据可参照）")]
    md += [h2("推荐"), f"- {recommendation}"]
    md += [h2("不确定性"), lines_or_empty([f"- {u}" for u in uncertainty], "（无）")]
    md += [h2("相关记忆"), lines_or_empty([f"- ({m['score']}) {m['content']}" for m in mems], "（无命中）")]
    return finish(svc, NAME, f"就「{question}」生成选项与推荐", md,
                  {"question": question, "options": options, "tradeoffs": tradeoffs,
                   "recommendation": recommendation, "uncertainty": uncertainty})


render = lambda res: res["markdown"]      # noqa: E731

