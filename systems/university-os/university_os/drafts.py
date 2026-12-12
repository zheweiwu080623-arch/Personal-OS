"""2.4 的「可编辑回复草稿」—— 三边都没有的那个东西。

为什么单独做：参考文档要的是"**给人改的草稿**"，而不是"系统替我发出去了"。
Pigeon 的 `send` 至今是桩（A17 默认**不代发**），所以这里的立场很硬：

    **草稿永远只停在草稿**。没有"已发送"这个状态 ——
    除非将来 Pigeon 真的发了并带回凭证，否则系统不许声称"已经发出去"。

状态：`草稿` → `待确认` → `已复制` →（`已作废`）。其中"已复制"= 你把它取走手动发出去了。
每一步都留作者与时间（谁改的、改了什么），Agent 只能起草、不能替你确认。

草稿从哪来：机会（opportunity）、任务（task）、或你手写。模板是**确定性**的
（没有模型参与），填的都是记录里已有的字段 —— 缺字段就留 `【待补】`，不编。
"""
from __future__ import annotations

import pathlib

from . import config
from .store import Collection, now_iso, uid

KINDS = ("reply", "inquiry", "followup", "thanks", "note")
STATUSES = ("草稿", "待确认", "已复制", "已作废")


class DraftStore:
    def __init__(self, data_dir=None):
        base = pathlib.Path(data_dir) if data_dir else config.data_dir()
        self.col = Collection(base / "store" / "drafts.json")

    def all(self) -> list[dict]:
        return sorted(self.col.all(), key=lambda r: str(r.get("updated_at") or ""), reverse=True)

    def by_status(self, status: str) -> list[dict]:
        return [r for r in self.all() if r.get("status") == status]

    def get(self, draft_id: str) -> dict | None:
        return self.col.get(draft_id)

    def create(self, *, kind: str = "reply", to: str = "", subject: str = "", body: str = "",
               source: str = "", related=None, by: str = "agent", note: str = "") -> dict:
        if kind not in KINDS:
            raise ValueError(f"kind 只能是 {', '.join(KINDS)}")
        if not str(body or "").strip():
            raise ValueError("草稿不能是空的")
        rec = {"id": uid("draft"), "kind": kind, "to": str(to or ""),
               "subject": str(subject or ""), "body": str(body), "source": str(source or ""),
               "related": dict(related or {}), "status": "草稿", "created_by": by,
               "created_at": now_iso(), "updated_at": now_iso(),
               "history": [{"at": now_iso(), "by": by, "what": "创建", "note": note}]}
        return self.col.put(rec)

    def edit(self, draft_id: str, *, body: str = "", subject: str = "", to: str = "",
             append: str = "", by: str = "user") -> dict | None:
        """改草稿（**人和 Agent 都能改**，但作者会记下来）。"""
        rec = self.col.get(draft_id)
        if not rec:
            return None
        before = rec["body"]
        if body:
            rec["body"] = body
        if append:
            rec["body"] = (rec["body"].rstrip() + "\n" + append).strip()
        if subject:
            rec["subject"] = subject
        if to:
            rec["to"] = to
        if rec["body"] == before and not subject and not to:
            return rec
        rec.setdefault("history", []).append(
            {"at": now_iso(), "by": by, "what": "修改",
             "note": f"正文 {len(before)} → {len(rec['body'])} 字"})
        rec["updated_at"] = now_iso()
        return self.col.put(rec)

    def set_status(self, draft_id: str, status: str, *, by: str = "user",
                   note: str = "") -> dict | None:
        """状态只能人来推（Agent 不许把自己的草稿标成"已确认"）。"""
        if status not in STATUSES:
            raise ValueError(f"状态只能是 {', '.join(STATUSES)}")
        if by != "user":
            raise PermissionError("草稿状态只有人能改（Agent 只能起草）")
        rec = self.col.get(draft_id)
        if not rec:
            return None
        rec.setdefault("history", []).append(
            {"at": now_iso(), "by": by, "what": f"状态 {rec.get('status')} → {status}",
             "note": note})
        rec["status"] = status
        rec["updated_at"] = now_iso()
        return self.col.put(rec)

    def to_markdown(self, draft_id: str) -> str:
        rec = self.get(draft_id)
        if not rec:
            return ""
        head = [f"# 草稿 · {rec.get('subject') or rec['kind']}", "",
                f"- 收件人：{rec.get('to') or '【待补】'}",
                f"- 主题：{rec.get('subject') or '【待补】'}",
                f"- 状态：**{rec['status']}**（系统不会替你发）",
                f"- 来源：{rec.get('source') or '（手写）'}", "", "---", ""]
        return "\n".join(head) + rec["body"] + "\n"


def draft_for_opportunity(svc, opp: dict, *, kind: str = "inquiry",
                          by: str = "agent") -> dict:
    """按机会记录生成一份**确定性**草稿（模板填字段，缺的留【待补】）。"""
    title = opp.get("title") or "【待补：机会名称】"
    org = opp.get("org") or opp.get("source") or "【待补：机构】"
    deadline = opp.get("deadline") or "【待补：截止日期】"
    templates = {
        "inquiry": (f"关于「{title}」的询问",
                    f"老师您好：\n\n"
                    f"我是Example Student，Example Universitycomputer science student。"
                    f"我在「{title}」（{org}）上看到这个机会，想在 {deadline} 之前了解更具体的要求。\n\n"
                    f"想请教三点：\n1) 对申请者的背景要求；\n2) 需要准备的材料；\n3) 时间投入与截止时间。\n\n"
                    f"如果方便，我可以先发一份简短的自我介绍与研究兴趣。\n\n谢谢！\nExample Student"),
        "followup": (f"跟进：{title}",
                     f"老师您好：\n\n"
                     f"上周就「{title}」（{org}）发过一封询问，想跟进一下是否还有后续安排。"
                     f"如果需要补充材料，我可以马上准备。\n\n谢谢！\nExample Student"),
        "thanks": (f"感谢：{title}",
                   f"老师您好：\n\n"
                   f"感谢关于「{title}」的回复与指点。我会按您说的准备，"
                   f"有进展再向您汇报。\n\n谢谢！\nExample Student"),
    }
    subject, body = templates.get(kind, templates["inquiry"])
    return DraftStore(getattr(svc, "data_dir", None)).create(
        kind=kind, to=opp.get("contact") or "", subject=subject, body=body,
        source=f"opportunity:{opp.get('id') or opp.get('title')}",
        related={"opportunity": opp.get("id") or "", "deadline": opp.get("deadline") or ""},
        by=by, note="按机会记录生成（模板，确定性）")


def render(draft: dict) -> str:
    if not draft:
        return "- （没有这份草稿）"
    return (f"- [{draft['status']}] {draft.get('subject') or draft['kind']}"
            f"　收件人 {draft.get('to') or '【待补】'}"
            f"　`{draft['id']}`　（{len(draft['body'])} 字，由 {draft.get('created_by')} 起草）")
