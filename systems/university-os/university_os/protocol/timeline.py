"""Timeline —— 回答"X 最近发生了什么？"（Phase 5 的验收能力）。

答案只允许来自这四层：

    Git 证据 · Filesystem 证据 · Agent Sessions · Evidence（其它来源的证据）

**不用聊天记录、不用记忆文件、不用模型的印象。** 每条都带时间、来源与 id，
所以"我为什么这么说"永远可以往下追一层。
"""
from __future__ import annotations

import datetime as dt
import pathlib

from ..memory import _tokens

# 事件"有多值得看" —— 时间线不是流水账：提交/发布/执行结果排在文件存在性前面
WEIGHTS = {
    "application_accepted": 7, "test_failed": 7, "release_created": 6, "release_published": 6,
    "branch_merged": 6, "task_completed": 6, "commit_created": 5, "tests_passed": 5,
    "agent_action": 5, "commit_reverted": 5, "email_received": 4, "professor_replied": 4,
    "deadline_changed": 4, "tag_created": 4, "file_modified": 3, "working_tree_dirty": 2,
    "calendar_event": 2, "file_exists": 1, "dir_snapshot": 1, "device_seen": 1,
}


def _weight(event: str) -> int:
    return WEIGHTS.get(str(event or ""), 2)


def build(svc, query: str, *, days: int = 30, limit: int = 40) -> dict:
    """按关键词 + 时间窗，把证据与会话动作合成一条时间线。"""
    tokens = _tokens(query)
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=int(days))).isoformat()
    items: list[dict] = []

    # ---- 1. 证据层（Git / Filesystem / Email / Calendar / …） ----
    for rec in svc.evidence.all():
        ts = str(rec.get("timestamp") or rec.get("created_at") or "")
        if ts and ts < since:
            continue
        hay = " ".join([str(rec.get("subject") or ""), str(rec.get("event") or ""),
                        str((rec.get("data") or {}).get("subject") or ""),
                        str((rec.get("data") or {}).get("path") or ""),
                        str((rec.get("data") or {}).get("sha") or ""),
                        str(rec.get("source") or "")])
        if tokens and not (tokens & _tokens(hay)):
            continue
        items.append({
            "at": ts or rec.get("created_at"), "kind": "evidence",
            "source": rec.get("source"), "source_type": rec.get("source_type"),
            "event": rec.get("event"), "subject": rec.get("subject"),
            "confidence": rec.get("confidence"), "status": rec.get("status"),
            "id": rec.get("id"),
            "weight": _weight(rec.get("event")),
            "detail": (rec.get("data") or {}).get("subject")
                      or (rec.get("data") or {}).get("path") or "",
        })

    # ---- 2. Agent Sessions（"agent 自己做过什么"也算发生过的事） ----
    for sess in svc.sessions.all():
        for act in sess.get("actions") or []:
            at = str(act.get("at") or sess.get("started_at") or "")
            if at and at < since:
                continue
            hay = f"{act.get('action')} {act.get('target')} {sess.get('request')}"
            if tokens and not (tokens & _tokens(hay)):
                continue
            items.append({
                "at": at, "kind": "agent_action", "source": f"session:{sess.get('agent')}",
                "source_type": "AGENT", "event": act.get("action"),
                "subject": act.get("target"), "confidence": "LOW", "status": "ACTIVE",
                "id": sess.get("id"), "detail": f"（{act.get('result')}）"
                                                + (f" 证据 {act['evidence']}"
                                                   if act.get("evidence") else ""),
                "weight": 5,
            })
        if not (sess.get("actions") or []):
            at = str(sess.get("finished_at") or sess.get("started_at") or "")
            if at and at >= since and (not tokens or (tokens & _tokens(str(sess.get("request"))))):
                # 别把"这次提问本身"当成发生过的事（自我引用会让时间线永远以自己开头）
                if str(sess.get("request") or "").strip() == str(query or "").strip():
                    continue
                items.append({
                    "at": at, "kind": "agent_session", "source": f"session:{sess.get('agent')}",
                    "source_type": "AGENT", "event": "session", "subject": sess.get("request"),
                    "confidence": "", "status": sess.get("status"), "id": sess.get("id"),
                    "detail": str(sess.get("result") or "")[:80],
                    "weight": 2,
                })

    # 折叠：同一天、同一对象只留最值得看的那一条（不然 300 个文件会把真正的事埋掉）
    collapsed: dict[tuple, dict] = {}
    for rec in items:
        key = (rec.get("source"), str(rec.get("subject")), str(rec.get("at") or "")[:10])
        cur = collapsed.get(key)
        if cur is None or rec["weight"] > cur["weight"]:
            collapsed[key] = rec
    folded = len(items) - len(collapsed)
    kept = list(collapsed.values())
    kept.sort(key=lambda r: (r["weight"], str(r.get("at") or "")), reverse=True)
    trimmed = kept[:limit]
    by_source: dict[str, int] = {}
    by_event: dict[str, int] = {}
    by_type: dict[str, int] = {}
    for rec in kept:
        by_source[rec.get("source") or "?"] = by_source.get(rec.get("source") or "?", 0) + 1
        by_event[rec.get("event") or "?"] = by_event.get(rec.get("event") or "?", 0) + 1
        by_type[rec.get("source_type") or "?"] = by_type.get(rec.get("source_type") or "?", 0) + 1

    notes = ["时间线只由证据与会话拼出来：不含聊天记录、不含记忆推断",
             "同一条事实若有多个来源，会分别列出（而不是合并成一句无法追溯的话）"]
    if folded:
        notes.append(f"已折叠 {folded} 条同日同对象的重复记录（例如同一文件的存在性 + 时间戳）")
    if "GIT" not in by_type and any(t in by_type for t in ("FILESYSTEM",)):
        notes.append("**没有任何 Git 证据** —— 要么这段时间没有提交，要么被问的对象不在 git 仓库里")
    for line in _git_absence_notes(svc):
        notes.append(line)
    return {
        "query": query, "window_days": int(days), "since": since,
        "count": len(kept), "raw_count": len(items), "folded": folded, "shown": len(trimmed),
        "items": trimmed, "by_source": by_source, "by_event": by_event, "by_type": by_type,
        "sources_used": sorted({r.get("source") for r in kept if r.get("source")}),
        "notes": notes,
    }


def _git_absence_notes(svc) -> list[str]:
    """注册的目录如果压根不在 git 仓库里，就直接说出来 —— 免得"没有 Git 证据"被误读成"没干活"。"""
    out = []
    registry = getattr(svc, "sources", None)
    if registry is None:
        return out
    for rec in registry.all():
        scope = rec.get("scope") or {}
        for raw in (scope.get("dirs") or []):
            path = pathlib.Path(str(raw))
            if not path.exists():
                continue
            probe, inside = path, False
            while probe != probe.parent:
                if (probe / ".git").exists():
                    inside = True
                    break
                probe = probe.parent
            if not inside:
                out.append(f"注册目录 {path} 不在任何 git 仓库里（所以那里永远不会有 Git 证据）")
    return out


def render(res: dict) -> str:
    title = f"# 最近 {res['window_days']} 天：{res['query'] or '（全部）'}"
    lines = [title,
             f"共 {res.get('raw_count', res['count'])} 条记录，折叠后 {res['count']} 条"
             f"（显示前 {res['shown']} 条）", ""]
    if not res["items"]:
        lines.append("没有找到任何相关的证据或动作。")
        lines.append("—— 这本身就是一个结论：要么这段时间什么都没发生，")
        lines.append("   要么相关来源还没注册 / 还没同步（可以 `sync status` 查一下）。")
        return "\n".join(lines)
    for rec in res["items"]:
        mark = {"evidence": "·", "agent_action": "🤖", "agent_session": "🗒"}.get(rec["kind"], "·")
        lines.append(f"- {mark} [{rec['at']}] `{rec['source_type']}/{rec['source']}` "
                     f"**{rec['event']}** — {rec['subject']}"
                     + (f"（置信度 {rec['confidence']}）" if rec.get("confidence") else ""))
        if rec.get("detail"):
            lines.append(f"    {rec['detail']}")
    lines += ["", "## 来源分布"]
    for k, v in sorted(res["by_source"].items(), key=lambda kv: -kv[1]):
        lines.append(f"- {k}: {v}")
    if res.get("by_type"):
        lines += ["", "## 来源类型"]
        for k, v in sorted(res["by_type"].items(), key=lambda kv: -kv[1]):
            lines.append(f"- {k}: {v}")
    lines += ["", "## 事件分布"]
    for k, v in sorted(res["by_event"].items(), key=lambda kv: -kv[1])[:10]:
        lines.append(f"- {k}: {v}")
    if res.get("notes"):
        lines += ["", "## 读这条时间线要注意"]
        lines += [f"- {n}" for n in res["notes"]]
    return "\n".join(lines)

