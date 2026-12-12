"""统一 Context Model。

要回答的问题：**这条信息是什么性质的？**（fact 还是推断？谁说的？多可信？还新鲜吗？）

八种类型：FACT / PREFERENCE / GOAL / CONSTRAINT / PLAN / OBSERVATION / INTERPRETATION / DECISION
五种状态：CONFIRMED / PROVISIONAL / INFERRED / STALE / CONFLICTED

两条硬规则（来自构建指令 §六）：
  1) **不许把 inference 当 fact** —— 非用户来源的内容不允许直接写成 CONFIRMED；
  2) **冲突不许静默覆盖** —— 同 key 出现不同内容时，两条都留着并标 CONFLICTED，等人来裁。
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict

from . import config
from .store import Collection, now_iso, uid

CONTEXT_TYPES = [
    "FACT",
    "PREFERENCE",
    "GOAL",
    "CONSTRAINT",
    "PLAN",
    "OBSERVATION",
    "INTERPRETATION",
    "DECISION",
]

STATUSES = ["CONFIRMED", "PROVISIONAL", "INFERRED", "STALE", "CONFLICTED"]

# 谁提供的 → 允许的默认可信度上限。agent 自己推出来的永远拿不到 CONFIRMED。
SOURCE_TRUST = {
    "user": ("CONFIRMED", 0.95),
    "document": ("PROVISIONAL", 0.8),
    "import": ("PROVISIONAL", 0.7),
    "integration": ("PROVISIONAL", 0.75),
    "agent-inference": ("INFERRED", 0.5),
    "llm": ("INFERRED", 0.45),
}


@dataclass
class ContextItem:
    type: str
    content: str
    source: str = "user"
    key: str = ""                     # 同一件事的稳定标识（冲突检测靠它）
    confidence: float = 0.0
    status: str = ""
    domain: str = "general"           # academics / research / projects / opportunities / life
    tags: list[str] = field(default_factory=list)
    links: list[str] = field(default_factory=list)
    note: str = ""
    id: str = ""
    created_at: str = ""
    updated_at: str = ""

    def finalize(self) -> "ContextItem":
        if self.type not in CONTEXT_TYPES:
            raise ValueError(f"未知 context 类型：{self.type}（允许：{', '.join(CONTEXT_TYPES)}）")
        status, cap = SOURCE_TRUST.get(self.source, ("PROVISIONAL", 0.6))
        if not self.status:
            self.status = status
        # 不许把推断洗成事实
        if self.source in ("agent-inference", "llm") and self.status == "CONFIRMED":
            self.status = "INFERRED"
        if not self.confidence:
            self.confidence = cap
        self.confidence = round(max(0.0, min(1.0, float(self.confidence))), 2)
        if self.status not in STATUSES:
            raise ValueError(f"未知状态：{self.status}")
        self.id = self.id or uid("ctx")
        stamp = now_iso()
        self.created_at = self.created_at or stamp
        self.updated_at = stamp
        return self


class ContextModel:
    """Context 的增删改查 + 冲突 / 陈旧处理。"""

    def __init__(self, data_dir=None):
        base = data_dir or config.data_dir()
        self.col = Collection(base / "store" / "context.json")

    # ---- 写 ----
    def add(self, item: ContextItem, by: str = "user") -> dict:
        item.finalize()
        rec = asdict(item)
        conflicts = self._conflicts(rec)
        if conflicts:
            stale_ids = []
            for other in conflicts:
                if other["content"].strip() == rec["content"].strip():
                    return other            # 同一件事、同一内容 → 幂等，不重复存
                other["status"] = "CONFLICTED"
                other["note"] = (other.get("note", "") + f" | 与 {rec['id']} 冲突").strip(" |")
                other["updated_at"] = now_iso()
                self.col.put(other)
                stale_ids.append(other["id"])
            rec["status"] = "CONFLICTED"
            rec["links"] = list(rec["links"]) + stale_ids
            rec["note"] = (rec.get("note", "") + f" | 与 {', '.join(stale_ids)} 冲突").strip(" |")
        rec.setdefault("history", [])
        rec["history"].append({"at": rec["created_at"], "by": by, "action": "add"})
        self.col.put(rec)
        return rec

    def _conflicts(self, rec: dict) -> list[dict]:
        if not rec.get("key"):
            return []
        out = []
        for other in self.col.all():
            if other["id"] == rec["id"]:
                continue
            if other.get("key") == rec["key"] and other.get("status") != "STALE":
                out.append(other)
        return out

    def update(self, item_id: str, by: str = "user", **changes) -> dict | None:
        rec = self.col.get(item_id)
        if not rec:
            return None
        rec.update(changes)
        if "content" in changes:
            rec["status"] = "PROVISIONAL"
        rec["updated_at"] = now_iso()
        rec.setdefault("history", []).append({"at": rec["updated_at"], "by": by, "action": "update",
                                              "fields": sorted(changes)})
        self.col.put(rec)
        return rec

    def confirm(self, item_id: str, by: str = "user") -> dict | None:
        """人工确认：把 PROVISIONAL / INFERRED 升成 CONFIRMED。"""
        rec = self.col.get(item_id)
        if not rec:
            return None
        rec["status"] = "CONFIRMED"
        rec["confidence"] = max(float(rec.get("confidence", 0.5)), 0.95)
        rec["updated_at"] = now_iso()
        rec.setdefault("history", []).append({"at": rec["updated_at"], "by": by, "action": "confirm"})
        self.col.put(rec)
        return rec

    def mark_stale(self, item_id: str) -> dict | None:
        return self.update(item_id, by="system", status="STALE")

    def delete(self, item_id: str) -> bool:
        return self.col.delete(item_id)

    # ---- 读 ----
    def get(self, item_id: str) -> dict | None:
        return self.col.get(item_id)

    def all(self) -> list[dict]:
        return self.col.all()

    def list(self, **filters) -> list[dict]:
        return self.col.find(**filters)

    def by_type(self, ctype: str) -> list[dict]:
        return self.list(type=ctype)

    def unresolved_conflicts(self) -> list[dict]:
        return [r for r in self.col.all() if r.get("status") == "CONFLICTED"]

    # ---- 可迁移性 ----
    def export(self, path) -> int:
        import json
        import pathlib
        p = pathlib.Path(path)
        p.write_text(json.dumps(self.col.all(), ensure_ascii=False, indent=2), encoding="utf-8")
        return len(self.col.all())

    def purge(self) -> int:
        n = len(self.col.all())
        self.col.clear()
        return n

