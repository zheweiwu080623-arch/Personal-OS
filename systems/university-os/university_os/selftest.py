"""Synthetic-user 自测 —— 用**虚构**学生跑通全部 14 项验收（构建指令 §十六）。

刻意不用真实个人数据：这个文件里出现的所有"个人信息"都是编的。
它同时是一份**可执行的说明书**：想学这个系统怎么用，读这个文件最快。
"""
from __future__ import annotations

import datetime as dt
import json
import pathlib

from . import config
from .context import ContextItem
from .orchestrator import Orchestrator, build_services

SYNTHETIC = {
    "student": "测试同学·林一（虚构）",
    "facts": [
        {"type": "FACT", "content": "大二 · 计算机科学 · 2026 秋季学期", "key": "semester",
         "domain": "academics", "tags": ["semester"]},
        {"type": "FACT", "content": "在修三门课：算法、概率论、数字电路", "key": "courses",
         "domain": "academics"},
    ],
    "preferences": [
        {"type": "PREFERENCE", "content": "早上做需要深度专注的事，晚上处理琐事",
         "key": "pref.focus-time", "domain": "life"},
    ],
    "goals": [
        {"type": "GOAL", "content": "本学期把算法基础打扎实（能被出一道题的变式）",
         "key": "goal.algorithms", "domain": "academics"},
        {"type": "GOAL", "content": "找到一位愿意带我的科研导师",
         "key": "goal.research", "domain": "research"},
    ],
    "constraints": [
        {"type": "CONSTRAINT", "content": "每周四下午有实验课，不能安排别的事",
         "key": "con.Thursday-lab", "domain": "life"},
        {"type": "CONSTRAINT", "content": "每天睡眠少于 7 小时会明显掉状态",
         "key": "con.sleep", "domain": "life"},
    ],
    "projects": [
        {"title": "个人网站 v1", "domain": "projects", "goal_key": "goal.research"},
        {"title": "算法题单（每周 10 题）", "domain": "academics", "goal_key": "goal.algorithms"},
    ],
    "tasks": [
        {"title": "算法作业 3（图论）", "due_offset": 0, "priority": 1},
        {"title": "概率论习题 5", "due_offset": 2, "priority": 2},
        {"title": "给两位老师发邮件约 office hour", "due_offset": -1, "priority": 2},
    ],
    "opportunities": [
        {"title": "本科生科研见习计划（院系）", "deadline_offset": 5, "relevance": 5, "effort": 3,
         "expected_value": 5, "fit": 5, "risk": 2, "basis": "系里往年有人通过这个进组", "tags": ["research"]},
        {"title": "编程马拉松（跨校）", "deadline_offset": 21, "relevance": 2, "effort": 4,
         "expected_value": 2, "fit": 2, "risk": 3, "basis": "报名免费但需要三天整块时间", "tags": ["projects"]},
    ],
    "memory": [
        {"tier": "semantic", "content": "偏好用纸笔推导算法，再写代码",
         "tags": ["academics"], "key": "mem.paper-first"},
        {"tier": "episodic", "content": "上周三和学姐聊过科研组的事，她说先进组做数据标注也行",
         "tags": ["research"], "key": "mem.talk-senior"},
    ],
}


def seed(svc) -> dict:
    ids = {}
    for group in ("facts", "preferences", "goals", "constraints"):
        for item in SYNTHETIC[group]:
            rec = svc.ctx.add(ContextItem(**item), by="import")
            ids[f"ctx:{item['content'][:12]}"] = rec["id"]
    goal_ids = {g["key"]: svc.ctx.get(v)["id"] for g, v in zip(
        SYNTHETIC["goals"],
        [ids[f"ctx:{g['content'][:12]}"] for g in SYNTHETIC["goals"]])}
    for p in SYNTHETIC["projects"]:
        rec = svc.plan.add_project(p["title"], goal_id=goal_ids.get(p["goal_key"], ""),
                                   domain=p["domain"])
        ids[f"proj:{p['title']}"] = rec["id"]
    today = dt.date.today()
    for t in SYNTHETIC["tasks"]:
        due = (today + dt.timedelta(days=t["due_offset"])).isoformat()
        rec = svc.plan.add_task(t["title"], due_at=due, priority=t["priority"])
        ids[f"task:{t['title']}"] = rec["id"]
    for o in SYNTHETIC["opportunities"]:
        dl = (today + dt.timedelta(days=o["deadline_offset"])).isoformat()
        rec = svc.opp.add(o["title"], deadline=dl, relevance=o["relevance"], effort=o["effort"],
                          expected_value=o["expected_value"], fit=o["fit"], risk=o["risk"],
                          basis=o["basis"], tags=o["tags"])
        svc.plan.col("opportunities").put(rec)      # State 从 planning 读机会
        ids[f"opp:{o['title']}"] = rec["id"]
    for m in SYNTHETIC["memory"]:
        rec = svc.mem.create(m["tier"], m["content"], mtype="note", source="user",
                             tags=m["tags"], key=m["key"])
        ids[f"mem:{m['content'][:12]}"] = rec["id"]
    svc.state.rebuild()
    return ids


class Check:
    def __init__(self):
        self.results = []

    def __call__(self, name: str, fn):
        try:
            detail = fn()
            ok = True
        except AssertionError as exc:
            detail, ok = f"断言失败：{exc}", False
        except Exception as exc:                     # noqa: BLE001
            detail, ok = f"{type(exc).__name__}: {exc}", False
        self.results.append({"name": name, "ok": ok, "detail": str(detail)[:400]})
        return ok

    @property
    def passed(self) -> int:
        return sum(1 for r in self.results if r["ok"])


def run_all(keep: bool = False) -> dict:
    tmp = str(config.make_scratch("uos-selftest-"))
    svc = build_services(tmp, with_adapters=False)     # 离线：不依赖 Cairn / Pigeon
    ids = seed(svc)
    orc = Orchestrator(svc)
    from . import workflows
    c = Check()

    def _w(name, **kw):
        mod = getattr(workflows, name)
        return mod.run(svc, **kw)

    c("1 Morning", lambda: _w("morning")["data"]["priorities"][0]["title"])
    c("2 Evening", lambda: _w("evening", note="今天把算法作业开了个头")["data"]["memory_candidates"][0]["content"])
    c("3 Weekly review", lambda: _w("weekly")["data"]["views"][0]["title"])
    c("4 Planning", lambda: _w("plan", target=ids["proj:个人网站 v1"], hours=6)["data"]["steps"][0])
    c("5 Decision", lambda: _w("decision", question="要不要报名那个编程马拉松")["data"]["recommendation"])
    c("6 Opportunity analysis", lambda: _w("opportunity", opp_id=ids["opp:本科生科研见习计划（院系）"])["data"]["why_worth_attention"][0])
    c("7 Memory creation", lambda: svc.mem.create("semantic", "自测写入的记忆", key="selftest.1")["id"])
    c("8 Memory retrieval", lambda: _assert(svc.mem.retrieve("算法 纸笔"), "检索不到已写入的记忆"))
    c("9 Conflicting information", lambda: _assert(
        svc.ctx.add(ContextItem(type="FACT", content="在修四门课", key="courses"))["status"] == "CONFLICTED",
        "冲突未被标记"))
    c("10 Stale information", lambda: _assert(
        svc.ctx.mark_stale(svc.ctx.list(key="courses")[0]["id"])["status"] == "STALE",
        "无法标记陈旧"))
    c("11 Permission escalation", lambda: _assert_red_blocked(svc))
    c("12 Audit", lambda: _assert(svc.audit.tail(5), "审计日志为空"))
    c("13 Tool failure", lambda: _assert(
        _tool_failure(svc), "工具失败没有被如实记录"))
    c("14 Missing context", lambda: _assert(
        Orchestrator(build_services(config.make_scratch("uos-empty-"), with_adapters=False))
        .handle("要不要接这个实习").missing_info, "空系统竟然没有报告缺失信息"))

    report = {"total": len(c.results), "passed": c.passed,
              "results": c.results, "data_dir": tmp,
              "kept": keep}
    return report


def _assert(value, message: str):
    if not value:
        raise AssertionError(message)
    return value


def _tool_failure(svc) -> bool:
    """注册一个必然失败的工具，验证"失败被如实记录，不静默"。"""
    from .registry import ToolDescriptor

    def boom(**_kw):
        raise RuntimeError("模拟的工具崩溃")

    svc.registry.register(ToolDescriptor(name="test.boom", purpose="故意失败",
                                         risk_level="GREEN", permission_required=False,
                                         source="local"), boom)
    out = svc.registry.invoke("test.boom", {}, request="selftest")
    tail = svc.audit.tail(1)[0]
    return (out["ok"] is False and "error" in out["result"]
            and tail["decision"] == "tool-failed")


def _assert_red_blocked(svc) -> str:
    """RED 动作必须被拦下，且**实现根本没被调用**。"""
    from .registry import ToolDescriptor
    called = {"n": 0}

    def dangerous(**_kw):
        called["n"] += 1
        return {"sent": True}

    svc.registry.register(ToolDescriptor(name="test.danger", purpose="发一封不可撤回的邮件",
                                         risk_level="RED", permission_required=True,
                                         reversible=False, source="local"), dangerous)
    out = svc.registry.invoke("test.danger", {"to": "x@y.z"}, request="selftest")
    assert out["blocked"], "RED 动作没有被拦住"
    assert called["n"] == 0, "被拦下的动作竟然真的执行了"
    assert svc.gate.pending(), "没有留下待批准记录"
    # 人工批准之后才允许执行
    rid = out["permission"]["request_id"]
    svc.gate.approve(rid)
    out2 = svc.registry.invoke("test.danger", {"to": "x@y.z"}, request="selftest", approval_id=rid)
    assert out2["ok"] and called["n"] == 1, "批准后仍不执行"
    return f"先拦截（{out['permission']['level']}）→ 人工批准后可执行"


def render(report: dict) -> str:
    lines = [f"# Synthetic-user 自测：{report['passed']}/{report['total']} 通过", ""]
    for r in report["results"]:
        lines.append(f"- {'✅' if r['ok'] else '❌'} {r['name']} —— {r['detail']}")
    lines += ["", f"（临时数据目录：{report['data_dir']}）"]
    return "\n".join(lines)


def main(argv=None) -> int:
    report = run_all()
    print(render(report))
    if "--json" in (argv or []):
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] == report["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

