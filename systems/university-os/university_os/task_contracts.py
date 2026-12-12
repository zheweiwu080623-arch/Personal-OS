"""Task Contract —— 任务「怎么算完成」的契约（参考文档 Prompt 3）。

为什么需要它：Cairn 里有 198 条任务，但**绝大部分没有完成条件**，所以任何"这个任务做完了吗"
都只能得到 UNKNOWN。契约把这件事说清楚：

    objective / definition_of_done / deadline / estimated_effort_hours /
    milestones / required_evidence / permitted_completion_policy

两条权威边界（照数据契约）：

* **任务本体在 Cairn**（它维护 status/due_at/priority）；这里只放"完成标准"，**不复制任务**；
* 契约用 `ref` 指向任务：`ext:cairn:task:<uuid>`（Cairn 的任务，用真 id）或 `uos:task:<id>`。

还有一条纪律：**Agent 不能自己写契约** —— 起草出来的只能当 draft（等人确认），
`set()` 里带 `by="agent"` 会被拒。
"""
from __future__ import annotations

import re

from . import config
from .store import Collection, now_iso

FIELDS = ("objective", "definition_of_done", "deadline", "estimated_effort_hours",
          "milestones", "required_evidence", "permitted_completion_policy")

# 允许的完成策略。`user_confirmation_only` 已退出支持集：
# 它此前能被写入，却没有任何判定路径，等于把一个永远到不了的承诺存进契约。
# 旧数据若仍带这个值，评估时会明确报“不支持”，不会静默套用别的策略。
DEFAULT_POLICY = "evidence_and_user"
POLICIES = ("evidence_only", "evidence_and_user")


def policy_supported(value) -> bool:
    """Whether a contract policy has a real evaluator path."""
    return str(value or DEFAULT_POLICY) in POLICIES


def ref_for(task: dict, *, source: str = "") -> str:
    """任务的稳定引用：Cairn 用真 id（uuid），本系统用 task_id。"""
    kind = str(source or task.get("_source") or "").lower()
    looks_like_uuid = str(task.get("id", "")).count("-") >= 4
    if kind == "cairn" or looks_like_uuid:
        return f"ext:cairn:task:{task.get('id')}"
    return f"uos:task:{task.get('id') or task.get('ref') or ''}"


class TaskContractStore:
    def __init__(self, data_dir=None):
        base = data_dir or config.data_dir()
        # 用 `ref` 当主键（任务引用本身），不额外造一个 id
        self.col = Collection(base / "store" / "task_contracts.json", id_field="ref")

    def set(self, ref: str, *, by: str = "user", **fields) -> dict:
        if by != "user":
            raise PermissionError("契约只能由人写；Agent 起草的只能走 upsert_draft")
        if not ref:
            raise ValueError("ref 不能为空（ext:cairn:task:<id> 或 uos:task:<id>）")
        unknown = [k for k in fields if k not in FIELDS and k != "note"]
        if unknown:
            raise ValueError(f"不认识的契约字段：{', '.join(unknown)}"
                             f"（允许：{', '.join(FIELDS)}）")
        policy = str(fields.get("permitted_completion_policy") or DEFAULT_POLICY)
        if policy not in POLICIES:
            raise ValueError(f"permitted_completion_policy 只能是 {', '.join(POLICIES)}")
        rec = self.col.get(ref) or {"ref": ref, "created_at": now_iso(), "drafts": []}
        for key in FIELDS:
            if key in fields:
                rec[key] = fields[key]
        for key in ("definition_of_done", "milestones", "required_evidence"):
            if rec.get(key) is not None and not isinstance(rec[key], list):
                rec[key] = [rec[key]]
        rec["status"] = "confirmed"
        rec["confirmed_at"] = now_iso()
        rec["confirmed_by"] = by
        if fields.get("note"):
            rec["note"] = str(fields["note"])
        return self.col.put(rec)

    def upsert_draft(self, ref: str, *, by: str = "agent", **fields) -> dict:
        """Agent 只许**起草**：写进 `drafts`，等人在 CLI/界面确认后才生效。"""
        if by == "user":
            return self.set(ref, by="user", **fields)
        rec = self.col.get(ref) or {"ref": ref, "created_at": now_iso(), "status": "draft-only"}
        drafts = list(rec.get("drafts") or [])
        drafts.append({"at": now_iso(), "by": by,
                       **{k: fields.get(k) for k in FIELDS if k in fields}})
        rec["drafts"] = drafts[-5:]
        rec.setdefault("status", "draft-only")
        return self.col.put(rec)

    def get(self, ref: str) -> dict | None:
        return self.col.get(ref)

    def all(self) -> list[dict]:
        return self.col.all()

    def remove(self, ref: str) -> bool:
        if not self.col.get(ref):
            return False
        self.col.delete(ref)
        return True

    def coverage(self, refs: list[str]) -> dict:
        have = {r for r in refs if (self.col.get(r) or {}).get("status") == "confirmed"}
        return {"total": len(refs), "with_contract": len(have),
                "missing": [r for r in refs if r not in have]}


def draft_from_task(task: dict, *, source: str = "cairn") -> dict:
    """从任务起草一份契约草案（**不生效**，等人确认）。

    2026-10-16 补：以前 `definition_of_done` / `required_evidence` 都是空数组 ——
    确认了也还是 UNKNOWN（等于给了个空壳）。现在按任务标题给一个**分类起点**，
    人只要改一句就能用。仍然只是草案：`set()` 会拒掉 `by="agent"`。
    """
    shape = suggest_completion(task)
    return {
        "ref": ref_for(task, source=source),
        "objective": " ".join(str(task.get("title") or "").split()),
        "deadline": task.get("due_at") or "",
        "definition_of_done": shape["definition_of_done"],
        "estimated_effort_hours": None,
        "milestones": [],
        "required_evidence": shape["required_evidence"],
        "permitted_completion_policy": "evidence_and_user",
        "note": (f"自动起草（{shape['kind']}类起点）：请按你的标准改一句再确认。"
                 "这两栏空着的话，这个任务只可能得到 UNKNOWN"),
        "drafted_at": now_iso(),
    }


# 完成条件的"起点"形状。**只是起句**，不是判定规则 —— 人确认后才算数。
# 为什么按这四类分：这是从 Cairn 现有任务标题里归纳的四种"做完的样子"，
# 每一类对应一种可核对的凭据。
_SHAPES = (
    ("提交",
     (r"提交", r"报名", r"登记", r"交作业", r"上传", r"submit", r"upload", r"assignment"),
     ["平台或邮件显示「已提交」（有回执/状态可查）"],
     ["提交回执（Pigeon 回执邮件 / 课程平台提交状态）"]),
    ("问清",
     (r"问清", r"问一下", r"确认", r"沟通", r"联系", r"咨询", r"商量", r"核对"),
     ["拿到明确答复，并记进笔记或邮件"],
     ["对方的回复（邮件 / 聊天记录 / 笔记）"]),
    # 练习排在"产出"前面：`完成 5 题` / `完成 4 课时` 这类，凭据是"完成量"而不是产物文件
    ("练习",
     (r"模考", r"练习", r"题", r"课时", r"视频", r"背诵", r"复习", r"背单词"),
     ["完成量达到你定下的目标（几条 / 几课时 / 什么分数）"],
     ["完成记录（截图 / 笔记 / 平台进度）"]),
    ("产出",
     (r"写", r"完成", r"整理", r"复盘", r"搭", r"建", r"做", r"收敛", r"设计", r"实现", r"修"),
     ["产物存在（文件 / 提交 / 链接），且你自己过一遍认为达标"],
     ["产物文件路径（本机文件或仓库提交）"]),
)
_DEFAULT_SHAPE = ("未分类",
                  ["（请补一句：什么算完成）"],
                  ["（请补：需要什么凭据）"])


def suggest_completion(task: dict) -> dict:
    """按标题给一个「怎么算完成」的起点（纯函数，可单独测）。"""
    text = " ".join(str(task.get("title") or "").split()).lower()
    for kind, patterns, dod, evidence in _SHAPES:
        if any(re.search(p, text) for p in patterns):
            return {"kind": kind, "definition_of_done": list(dod),
                    "required_evidence": list(evidence)}
    return {"kind": _DEFAULT_SHAPE[0],
            "definition_of_done": list(_DEFAULT_SHAPE[1]),
            "required_evidence": list(_DEFAULT_SHAPE[2])}
