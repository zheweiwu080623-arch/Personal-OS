"""兴趣标签（参考文档 Prompt 5）。

它的原话：**"兴趣标签只作为初始配置；系统应允许用户修改、关闭和删除。"**
所以这里是一个**用户可改**的小库，不是写死的常量：

    {id, label, kind, aliases, weight, status(active|muted), created_at, note}

* `kind`：music / artist / anime / game / research / place（决定它去哪条候选管道）；
* `muted` = "先别推荐这个"，但仍然留着（可恢复）—— 比直接删除更符合"让我改主意"。
"""
from __future__ import annotations

from . import config
from .store import Collection, now_iso, uid

KINDS = ("music", "artist", "anime", "game", "research", "place")

# 参考文档给的初始标签（只作**初始配置**，用户随时可改/可关/可删）
SEED = (
    ("Example Genre / R&B / Groove", "music", ["example-genre", "r&b", "groove", "示例风格"]),
    ("Example Artist A", "artist", ["example artist a", "example artist a"]),
    ("Example Artist B", "artist", ["Example Artist B", "example artist b"]),
    ("动画 MAD / AMV", "anime", ["mad", "amv", "动画混剪"]),
    ("动画作品", "anime", ["anime", "番剧"]),
    ("游戏", "game", ["game", "游戏"]),
    ("创作与 AI Agent 研究", "research", ["agent", "llm", "创作"]),
    ("Example Local Music Scene", "place", ["Example City", "example-city", "live", "演出"]),
)


class InterestStore:
    def __init__(self, data_dir=None):
        base = data_dir or config.data_dir()
        self.col = Collection(base / "store" / "interests.json")

    # ---- 读 ----
    def all(self, *, include_muted: bool = True) -> list[dict]:
        rows = self.col.all()
        return rows if include_muted else [r for r in rows if r.get("status") != "muted"]

    def active(self) -> list[dict]:
        return [r for r in self.all() if r.get("status") != "muted"]

    def get(self, interest_id: str) -> dict | None:
        return self.col.get(interest_id)

    # ---- 写（都是"用户改配置"，不是系统推断） ----
    def add(self, label: str, *, kind: str = "music", aliases=None, weight: float = 1.0,
            note: str = "") -> dict:
        text = " ".join(str(label or "").split())
        if not text:
            raise ValueError("兴趣标签不能为空")
        if kind not in KINDS:
            raise ValueError(f"kind 只能是 {', '.join(KINDS)}")
        for rec in self.all():
            if rec.get("label") == text:
                raise ValueError(f"已经有这个标签了：{text}（id {rec['id']}）")
        rec = {"id": uid("int"), "label": text, "kind": kind,
               "aliases": [str(a).lower() for a in (aliases or [])],
               "weight": float(weight), "status": "active", "note": note,
               "created_at": now_iso(), "updated_at": now_iso()}
        return self.col.put(rec)

    def set_status(self, interest_id: str, status: str) -> dict | None:
        if status not in ("active", "muted"):
            raise ValueError("status 只能是 active / muted")
        rec = self.col.get(interest_id)
        if not rec:
            return None
        rec["status"] = status
        rec["updated_at"] = now_iso()
        return self.col.put(rec)

    def remove(self, interest_id: str) -> bool:
        if not self.col.get(interest_id):
            return False
        self.col.delete(interest_id)
        return True

    def seed_if_empty(self) -> list[dict]:
        """首次运行时写进参考文档的初始标签（之后随用户改）。"""
        if self.all():
            return []
        return [self.add(label, kind=kind, aliases=aliases, note="参考文档给的初始标签")
                for label, kind, aliases in SEED]

    def tokens(self) -> set[str]:
        """活跃标签 → 匹配记号（标签 + 别名，走与系统其它检索同一套分词）。"""
        from .memory import _tokens
        out: set[str] = set()
        for rec in self.active():
            out |= _tokens(rec.get("label") or "")
            for alias in rec.get("aliases") or []:
                out |= _tokens(str(alias))
        return out
