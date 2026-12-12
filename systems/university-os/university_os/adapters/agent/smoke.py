"""端到端演练（构建指令 Phase 8 §七）：

    请求 → 上下文 → 同步 → 推理 → 工具调用 → 证据 → 状态评估 → 会话 → 回答

它**走真实通道**：每一步都是一条 MCP 消息，经 `tools/call` 进同一个 registry，
因此它验证的不是"某个函数能跑"，而是"外部 Agent 能不能这样用"。

默认在**临时数据目录**里跑（用一份 synthetic fixture 当"假现实"，离线、可重复），
跑完即删；`keep=True` 会保留目录方便你自己翻。
"""
from __future__ import annotations

import json
import pathlib
import tempfile

from ... import config
from ...orchestrator import build_services
from ...protocol import pipeline
from .mcp_server import MCPServer

REQUEST = "smoke：看一下 README 整理这件事收尾了没有，并说说下一步"


def _call(server: MCPServer, mid: int, name: str, arguments: dict, **extra) -> dict:
    """发一条 tools/call，把 envelope 取回来。"""
    msg = {"jsonrpc": "2.0", "id": mid, "method": "tools/call",
           "params": {"name": name, "arguments": arguments, **extra}}
    response = server.handle(msg)
    if "error" in response:
        return {"ok": False, "error": response["error"]}
    return response["result"]["structuredContent"]


def _fixture(path: pathlib.Path, task_id: str) -> pathlib.Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    facts = [{
        "subject": "smoke/repo/README.md", "event": "commit_created",
        "data": {"sha": "smoke0c0ffee", "subject": "docs: 重写 README 的必需要章节",
                 "repo": "smoke/repo"},
        "timestamp": "2026-10-12T02:00:00+00:00", "token": "smoke0c0ffee",
        "task": task_id, "source_type": "GIT", "confidence": "HIGH",
    }]
    path.write_text(json.dumps({"note": "SMOKE（假现实）", "facts": facts},
                               ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def run_smoke(data_dir=None, *, keep: bool = False, agent: str = "smoke-agent") -> dict:
    own_dir = data_dir is None
    tmp = tempfile.mkdtemp(prefix="uos-mcp-smoke-", dir=str(config.scratch_dir())) \
        if own_dir else str(data_dir)
    base = pathlib.Path(tmp)
    stages: list[dict] = []

    def stage(name: str, ok: bool, detail: str, **data) -> None:
        stages.append({"stage": name, "ok": bool(ok), "detail": detail, "data": data})

    try:
        svc = build_services(base, with_adapters=False)

        # 造一点"个人上下文"和一件"待收尾的事"，否则一个空系统没什么可演练的。
        from ...context import ContextItem
        svc.ctx.add(ContextItem(type="GOAL", domain="projects", key="smoke.goal",
                                content="把这个小项目收干净，别留尾巴"))
        svc.ctx.add(ContextItem(type="CONSTRAINT", domain="life", key="smoke.sleep",
                                content="每天睡够 7 小时，别熬夜收尾"))
        task = svc.plan.add_task("整理 smoke README")
        task_id = task["id"]
        svc.criteria.set(task_id, [{"kind": "commit_exists"}])
        fixture = _fixture(base / "fixtures" / "smoke_git.json", task_id)
        svc.sources.register("smoke:fake-git", source_type="GIT", adapter="synthetic",
                            scope={"fixture": str(fixture), "task": task_id},
                            retention_days=1, note="SMOKE（演练用假来源）")

        server = MCPServer(svc, agent=agent, default_request=REQUEST)

        # 1 · 握手：外部 Agent 先问"你是谁、会什么"
        init = server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                             "params": {"protocolVersion": "2025-06-18",
                                        "clientInfo": {"name": "smoke", "version": "1"}}})
        info = init["result"]
        stage("initialize", info["protocolVersion"] == "2025-06-18",
              f"握手成功，协议 {info['protocolVersion']}，服务端 {info['serverInfo']['name']}",
              tools=info["_meta"]["uos.tools"])

        # 2 · 发现工具
        listed = server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]
        names = [t["name"] for t in listed["tools"]]
        stage("tools/list", "uos.agent_context" in names and "uos.task.why" in names,
              f"发现 {len(names)} 个工具（含 uos.agent_context 这个进门入口）",
              tools=names)

        # 3 · 开一次会话 —— 走**标准工具**路径（普通 MCP 客户端只会用 tools/call）
        started = _call(server, 3, "uos.session.start", {"request": REQUEST, "agent": agent})
        sid = (started.get("data") or {}).get("session_id") or ""
        stage("session/start（标准工具）", bool(sid),
              f"会话已开：{sid}（走 tools/call，不依赖扩展方法）", session_id=sid)

        # 4 · 请求 → 上下文（最小必要的那一包）
        packet = _call(server, 4, "uos.agent_context",
                       {"request": REQUEST, "limit": 8}, session=sid)
        got = packet.get("ok")
        ndata = packet.get("data") or {}
        stage("agent_context", bool(got),
              f"拿到上下文：{len(ndata.get('context') or [])} 条（预算 8）、"
              f"目标 {len(ndata.get('goals') or [])}、缺口 {len(ndata.get('unknowns') or [])}",
              unknowns=ndata.get("unknowns") or [])

        # 5 · 同步（先看该不该，再执行）—— 只同步这一个假来源
        check = _call(server, 5, "uos.sync.check", {}, session=sid)
        ran = _call(server, 6, "uos.sync.run",
                    {"policy": "SYNC_REQUIRED", "sources": ["smoke:fake-git"]}, session=sid)
        added = ((ran.get("data") or {}).get("result") or {}).get("totals", {}).get("added")
        stage("sync", bool(ran.get("ok")) and added == 1,
              f"同步完成：新增 {added} 条证据（策略 {(ran.get('data') or {}).get('policy')}）",
              checked=bool(check.get("ok")))

        # 6 · 查证据
        ev = _call(server, 7, "uos.evidence.search",
                   {"task": task_id, "include_inactive": True}, session=sid)
        ev_count = (ev.get("data") or {}).get("count")
        stage("evidence/search", ev_count == 1, f"按任务查到 {ev_count} 条证据")

        # 7 · 状态评估：结论必须来自"证据 + 判据"
        why = _call(server, 8, "uos.task.why", {"task_id": task_id}, session=sid)
        verdict = (why.get("data") or {}).get("verdict")
        stage("task/why", verdict == "DONE",
              f"任务结论 = {verdict}（判据：commit_exists；证据 1 条）", verdict=verdict)

        # 8 · 只能"提议"的记忆（不会写进记忆）
        prop = _call(server, 9, "uos.memory.propose",
                     {"content": "收尾时容易忘记跑一遍演练", "tags": ["projects"]}, session=sid)
        cand = ((prop.get("data") or {}).get("candidate") or {}).get("id")
        stage("memory/propose", bool(cand), f"产出记忆候选 {cand}（未写入记忆）",
              candidate=cand)

        # 9 · 权限：yellow 没有批准 → 必须被拦（不许"顺手改一改"）
        blocked = _call(server, 10, "uos.task.update",
                        {"task_id": task_id, "fields": {"priority": "high"}}, session=sid)
        stage("permission/yellow", bool(blocked.get("blocked")),
              "未批准的 yellow 调用被拦下（没有改动任何字段）")

        # 10 · 越权尝试：直接写状态必须被拒
        illegal = _call(server, 11, "uos.task.update",
                        {"task_id": task_id, "fields": {"status": "DONE"},
                         "approval_id": "fake-approval"}, session=sid)
        stage("permission/forbidden", not illegal.get("ok"),
              f"直写 status 被拒：{illegal.get('error', '')[:60]}")

        # 11 · 推理 + 执行一个动作（走写边界 → 产生 AgentAction 证据）
        res = pipeline.run(svc, REQUEST, agent=agent, session_id=sid, limit=8,
                           execute=True, actions=[{"action": "reviewed_notes",
                                                   "target": "smoke/repo/README.md",
                                                   "result": "success"}],
                           propose_memory=True, memory_text="收尾时容易忘记跑一遍演练")
        stage("pipeline/reasoning", bool(res.recommendation),
              f"推理完成（{len(res.steps)} 步）；动作产生了 {len(res.evidence_ids)} 条证据",
              evidence=res.evidence_ids, intent=res.intent)

        # 12 · 会话收尾 + 回放（同样走标准工具路径）
        fin = _call(server, 12, "uos.session.finish",
                    {"session_id": sid, "result": res.recommendation})
        shown = _call(server, 13, "uos.session.get", {"session_id": sid})
        rec = (shown.get("data") or {}).get("session") or {}
        persisted = (rec["status"] == "done" and rec["tools_used"] and rec["context_used"]["count"])
        stage("session/persisted", bool(persisted),
              f"会话已落盘：工具 {len(rec['tools_used'])} 次、"
              f"上下文 {rec['context_used']['count']} 条、动作 {len(rec['actions'])} 个、"
              f"证据 {len(rec['evidence_created'])} 条、记忆候选 {len(rec['memory_candidates'])} 个、"
              f"未解决 {len(rec.get('unresolved') or [])} 项",
              status=rec["status"])

        # 13 · 兼容性：扩展方法（uos/session/*）仍然可用
        legacy = server.handle({"jsonrpc": "2.0", "id": 14, "method": "uos/session/get",
                                "params": {"session_id": sid}})
        stage("session/扩展方法仍可用", "result" in legacy,
              "旧客户端的 uos/session/* 还在（只是不再是唯一路径）")

        return {
            "ok": all(s["ok"] for s in stages),
            "schema": "uos.agent_adapter_smoke.v1",
            "data_dir": str(base), "kept": bool(keep and own_dir),
            "session_id": sid, "task_id": task_id,
            "answer": res.recommendation,
            "verdict": verdict,
            "stages": stages,
        }
    finally:
        if own_dir and not keep:
            import shutil
            shutil.rmtree(base, ignore_errors=True)


def render(record: dict) -> str:
    lines = [f"# Agent Adapter 端到端演练：{'✅ 通过' if record['ok'] else '❌ 有环节没过'}",
             f"- 链路：请求 → 上下文 → 同步 → 推理 → 工具调用 → 证据 → 状态评估 → 会话 → 回答",
             f"- 会话：{record['session_id']}　任务：{record['task_id']}"]
    lines += ["", "| 环节 | 结果 | 说明 |", "| --- | --- | --- |"]
    for s in record["stages"]:
        lines.append(f"| {s['stage']} | {'✅' if s['ok'] else '❌'} | {s['detail']} |")
    lines += ["", "## 最终回答", record["answer"] or "（无）",
              "", f"任务结论：**{record['verdict']}**（来自证据 + 判据，不是谁说了算）"]
    if record.get("kept"):
        lines += ["", f"（演练数据保留在：{record['data_dir']}）"]
    return "\n".join(lines)
