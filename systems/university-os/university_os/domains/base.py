"""领域视图的公共逻辑：过滤 + 汇总。"""
from __future__ import annotations


def slice_domain(svc, name: str) -> dict:
    """取某个领域的全部相关材料（context / 目标 / 项目 / 任务 / 机会 / 记忆）。"""
    ctx = [c for c in svc.ctx.all() if c.get("domain") == name]
    goals = [g for g in svc.plan.col("goals").all() if g.get("domain") == name or name in (g.get("tags") or [])]
    projects = [p for p in svc.plan.col("projects").all() if p.get("domain") == name]
    project_ids = {p["id"] for p in projects}
    tasks = [t for t in svc.plan.open_tasks()
             if t.get("project_id") in project_ids or name in (t.get("tags") or [])]
    opps = [o for o in svc.plan.col("opportunities").all() if name in (o.get("tags") or [])]
    mems = [m for m in svc.mem.all() if name in (m.get("tags") or [])]
    return {"domain": name, "context": ctx, "goals": goals, "projects": projects,
            "tasks": tasks, "opportunities": opps, "memory": mems}


def summarize(svc, name: str, title: str) -> dict:
    """统一的四段式小结：在做 / 下一步 / 风险 / 缺什么。"""
    s = slice_domain(svc, name)
    doing = [p["title"] for p in s["projects"] if p.get("status") == "active"]
    doing += [g["title"] for g in s["goals"] if g.get("status") == "active"]
    nexts = [f"{t['title']}（{'截止 ' + t['due_at'] if t.get('due_at') else '无截止'}）" for t in s["tasks"]]
    risks = [c["content"] for c in s["context"] if c.get("type") == "CONSTRAINT"]
    risks += [f"{o['title']} 截止 {o.get('deadline') or '未定'}" for o in s["opportunities"]
              if o.get("deadline")]
    missing = []
    if not s["context"] and not s["projects"] and not s["tasks"] and not s["opportunities"]:
        missing.append("这个领域还没有任何数据 —— 先注入 Personal Context 或手动登记")
    conflicts = [c for c in s["context"] if c.get("status") == "CONFLICTED"]
    if conflicts:
        missing.append(f"有 {len(conflicts)} 条冲突信息待裁决")
    return {"domain": name, "title": title, "doing": doing, "next": nexts,
            "risks": risks, "missing": missing, "raw": s}


def render(res: dict) -> str:
    lines = [f"### {res['title']}"]
    lines.append("  · 在做：" + ("；".join(res["doing"]) if res["doing"] else "（无）"))
    lines.append("  · 下一步：" + ("；".join(res["next"][:6]) if res["next"] else "（无）"))
    lines.append("  · 风险 / 约束：" + ("；".join(res["risks"][:6]) if res["risks"] else "（无）"))
    lines.append("  · 缺口：" + ("；".join(res["missing"]) if res["missing"] else "（无）"))
    return "\n".join(lines)

