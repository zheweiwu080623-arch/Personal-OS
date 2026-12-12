"""统一资料库（参考文档 Prompt 5 的「资料库」一节）。

它点名要存的字段：

    标题 · 作者/艺人 · 来源与链接 · 推荐理由 · 发现时间 · 兴趣标签 ·
    状态（待审阅 / 已收藏 / 已完成 / 已忽略）· 必要的下载授权信息

两条纪律：

1. **去重**（同一首歌/同一部作品只收一条）：按"规范化标题 + 艺人"算指纹，再叠加外部链接指纹；
2. **不把"加入资料库"说成"已经下载"**（参考文档原话：不得把"加入 Apple Music 资料库"
   误写成已经下载了无 DRM 的本地音频文件）—— 所以这里只记 `availability`（哪里能拿到），
   不记"已拥有本地文件"，除非真有本地路径。
"""
from __future__ import annotations

import hashlib
import re

from . import config
from .store import Collection, now_iso, uid

STATUSES = ("待审阅", "已收藏", "已完成", "已忽略")
KINDS = ("music", "anime", "video", "game", "book", "other")


def fingerprint(title: str, artist: str = "") -> str:
    """规范化指纹：小写、去标点与空白 —— 同一首歌的不同写法要撞到一起。"""
    def norm(text: str) -> str:
        return re.sub(r"[\s\-_·・,，.。()（）\[\]【】'\"!！?？:：;；/\\]+", "", str(text or "").lower())
    blob = f"{norm(title)}|{norm(artist)}"
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


class MediaLibrary:
    def __init__(self, data_dir=None):
        base = data_dir or config.data_dir()
        self.col = Collection(base / "store" / "media_library.json")

    def all(self) -> list[dict]:
        return sorted(self.col.all(), key=lambda r: str(r.get("discovered_at") or ""), reverse=True)

    def by_status(self, status: str) -> list[dict]:
        return [r for r in self.all() if r.get("status") == status]

    def get(self, item_id: str) -> dict | None:
        return self.col.get(item_id)

    def urls(self) -> set[str]:
        return {str(r.get("url")) for r in self.all() if r.get("url")}

    def fingerprints(self) -> set[str]:
        return {str(r.get("fingerprint")) for r in self.all() if r.get("fingerprint")}

    def add(self, *, title: str, kind: str = "music", artist: str = "", source: str = "",
            url: str = "", reason: str = "", tags=None, availability: str = "",
            authorization: str = "unknown", status: str = "待审阅",
            discovered_at: str = "") -> dict:
        """收一条（**去重**：指纹或链接撞了就返回已有那条并标 duplicate）。"""
        if kind not in KINDS:
            raise ValueError(f"kind 只能是 {', '.join(KINDS)}")
        if status not in STATUSES:
            raise ValueError(f"状态只能是 {', '.join(STATUSES)}")
        fp = fingerprint(title, artist)
        for rec in self.all():
            same_fp = rec.get("fingerprint") == fp
            same_url = bool(url) and rec.get("url") == url
            if same_fp or same_url:
                return {**rec, "duplicate": True}
        rec = {"id": uid("med"), "kind": kind, "title": " ".join(str(title).split()),
               "artist": " ".join(str(artist).split()), "fingerprint": fp,
               "source": source, "url": url, "reason": reason,
               "tags": list(tags or []), "availability": availability,
               "authorization": authorization, "status": status,
               "discovered_at": discovered_at or now_iso(),
               "updated_at": now_iso(), "history": []}
        return self.col.put(rec)

    def set_status(self, item_id: str, status: str, *, note: str = "") -> dict | None:
        """用户反馈：待审阅 → 已收藏 / 已完成 / 已忽略（每次变更都留历史）。"""
        if status not in STATUSES:
            raise ValueError(f"状态只能是 {', '.join(STATUSES)}")
        rec = self.col.get(item_id)
        if not rec:
            return None
        rec.setdefault("history", []).append(
            {"at": now_iso(), "from": rec.get("status"), "to": status, "note": note})
        rec["status"] = status
        rec["updated_at"] = now_iso()
        return self.col.put(rec)

    def duplicates(self) -> list[list[dict]]:
        """同一指纹多于一条（正常不该发生 —— 有的话说明是历史遗留）。"""
        groups: dict[str, list[dict]] = {}
        for rec in self.all():
            groups.setdefault(str(rec.get("fingerprint")), []).append(rec)
        return [rows for rows in groups.values() if len(rows) > 1]

    def stats(self) -> dict:
        rows = self.all()
        by_status: dict[str, int] = {}
        by_kind: dict[str, int] = {}
        for rec in rows:
            by_status[rec.get("status")] = by_status.get(rec.get("status"), 0) + 1
            by_kind[rec.get("kind")] = by_kind.get(rec.get("kind"), 0) + 1
        return {"count": len(rows), "by_status": by_status, "by_kind": by_kind,
                "duplicates": len(self.duplicates())}
