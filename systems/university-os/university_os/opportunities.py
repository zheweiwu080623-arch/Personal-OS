"""Opportunity Engine（基础版）。

字段：title / source / deadline / relevance / effort / expected_value / fit / risk / status

**重要**：这些数字是**估计**，不是客观事实。explain() 会带上 basis（依据），
每个数字都可以被人一句话推翻。禁止把评分包装成"系统判定"。
"""
from __future__ import annotations

import datetime as dt

from . import config
from .store import Collection, now_iso, today_local, uid

LO, HI = 0, 5


def bounded(value, default=3) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return float(default)
    return max(LO, min(HI, v))


def add_days(day: str, n: int) -> str:
    return (dt.date.fromisoformat(day) + dt.timedelta(days=n)).isoformat()


class OpportunityEngine:
    def __init__(self, data_dir=None):
        base = data_dir or config.data_dir()
        self.col = Collection(base / "store" / "opportunities.json")

    def add(self, title: str, *, source: str = "user", deadline: str = "", relevance=3,
            effort=3, expected_value=3, fit=3, risk=3, status: str = "new",
            basis: str = "", tags: list[str] | None = None) -> dict:
        rec = {"id": uid("opp"), "kind": "opportunity", "title": title, "source": source,
               "deadline": deadline, "relevance": bounded(relevance), "effort": bounded(effort),
               "expected_value": bounded(expected_value), "fit": bounded(fit),
               "risk": bounded(risk), "status": status, "basis": basis,
               "tags": list(tags or []), "created_at": now_iso(), "updated_at": now_iso()}
        return self.col.put(rec)

    def score(self, rec: dict) -> dict:
        """可解释的优先级，不是"客观评分"。
        net = (价值 × 契合 × 相关度) ÷ (平均(投入, 风险) + 1)
        """
        value = bounded(rec.get("expected_value"))
        fit = bounded(rec.get("fit"))
        effort = bounded(rec.get("effort"))
        risk = bounded(rec.get("risk"))
        rel = bounded(rec.get("relevance"))
        net = round((value * fit * rel) / ((effort + risk) / 2.0 + 1.0), 3)
        return {"net": net, "value": value, "fit": fit, "effort": effort, "risk": risk,
                "relevance": rel, "formula": "(价值×契合×相关度) ÷ (平均(投入,风险)+1)"}

    def explain(self, opp_id: str) -> dict:
        rec = self.col.get(opp_id)
        if not rec:
            raise KeyError(opp_id)
        s = self.score(rec)
        today = today_local()
        deadline = rec.get("deadline") or ""
        if deadline and deadline < today:
            timing = "已过截止（先确认是否还能投）"
        elif deadline and deadline <= add_days(today, 7):
            timing = "一周内截止 —— 要行动就必须现在排进日程"
        elif deadline:
            timing = f"还有时间（截止 {deadline}）"
        else:
            timing = "没有明确截止 —— 容易被无限推迟"
        worth, not_worth = [], []
        if s["fit"] >= 4:
            worth.append("与当前目标/能力契合度高（fit>=4）")
        if s["value"] >= 4:
            worth.append("预期价值高（value>=4）")
        if s["relevance"] >= 4:
            worth.append("与当前阶段相关（relevance>=4）")
        if s["effort"] >= 4:
            not_worth.append("投入大（effort>=4），要看是否挤占主线")
        if s["risk"] >= 4:
            not_worth.append("风险/不确定性高（risk>=4）")
        if not deadline:
            not_worth.append("没有截止时间，容易被拖延掉")
        if not worth:
            worth.append("暂时看不到明显价值 —— 可能不值得")
        if not not_worth:
            not_worth.append("暂未发现明显代价 —— 但请注意信息可能不全")
        cost = {
            "time": f"估计投入 {int(s['effort'])}/5" + ("（需要连续多日）" if s["effort"] >= 4 else ""),
            "attention": "需要与主线任务争夺注意力" if s["effort"] >= 3 else "占用注意力有限",
            "opportunity_cost": "如果做它，本周科研块/课程复习会被压缩" if s["effort"] >= 3
                                else "机会成本较低",
        }
        if rec.get("status") in ("dropped", "declined"):
            rec_action = "已放弃 —— 结论：不做"
        elif s["net"] >= 6:
            rec_action = "值得做 —— 建议本周内迈出第一步"
        elif s["net"] >= 3:
            rec_action = "可以观察 —— 先花 <=30 分钟把关键未知问清楚，再决定"
        else:
            rec_action = "暂时不做 —— 除非出现新信息"
        return {
            "id": rec["id"], "title": rec["title"], "source": rec.get("source"),
            "deadline": deadline, "status": rec.get("status"), "score": s, "timing": timing,
            "why_worth_attention": worth, "why_maybe_not": not_worth,
            "should_act_now": rec_action, "cost": cost,
            "basis": rec.get("basis") or "（未记录依据 —— 所有数字都是估计）",
            "disclaimer": "以上分数是估计，不是客观事实；依据栏为空时应先补依据再决策。",
        }

    def render(self, opp_id: str) -> str:
        e = self.explain(opp_id)
        lines = [f"# 机会评估：{e['title']}", "",
                 f"- 来源：{e['source']} ｜ 状态：{e['status']}",
                 f"- 截止：{e['deadline'] or '（无）'} ｜ 时间判断：{e['timing']}",
                 f"- 估计得分：net={e['score']['net']}（{e['score']['formula']}）", "",
                 "## 为什么值得关注"]
        lines += [f"- {x}" for x in e["why_worth_attention"]]
        lines += ["", "## 为什么可能不值得"]
        lines += [f"- {x}" for x in e["why_maybe_not"]]
        lines += ["", "## 现在是否应该行动", f"- {e['should_act_now']}", "", "## 需要付出什么",
                  f"- 时间：{e['cost']['time']}", f"- 注意力：{e['cost']['attention']}",
                  f"- 机会成本：{e['cost']['opportunity_cost']}", "",
                  f"> {e['disclaimer']}", f"> 依据：{e['basis']}"]
        return "\n".join(lines)

