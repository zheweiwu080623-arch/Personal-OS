"""Bangumi 收藏导出 —— "这部番我是想看 / 在看 / 看过"的**权威依据**。

用途：判断一部动画该不该下、下完算不算"补上了"，都要先知道它的收藏状态。
`collection_type`：1=在看 2=想看 3=看过 4=搁置 5=抛弃（导出的 96 条里
想看 78、在看 13、看过 3、搁置 2 —— 所以"想看"是主体，需求清单名副其实）。

用法：

    bangumi import <导出.json>      # 导入（记下来源与时间）
    bangumi show Example Series          # 查一部：状态、集数、评分
    bangumi watching | wish         # 列在看 / 想看
"""
from __future__ import annotations

import json
import pathlib

from . import config
from .store import Collection, now_iso, uid

COLLECTION = {1: "在看", 2: "想看", 3: "看过", 4: "搁置", 5: "抛弃"}
def default_json() -> str:
    """Bangumi 导出的位置来自个人配置（`integrations.json` 的 `bangumi_export_json`）。"""
    return config.path_setting("bangumi_export_json")


class BangumiStore:
    def __init__(self, data_dir=None):
        base = pathlib.Path(data_dir) if data_dir else config.data_dir()
        self.col = Collection(base / "store" / "bangumi.json")

    def all(self) -> list[dict]:
        return self.col.all()

    def by_status(self, status: str) -> list[dict]:
        return [r for r in self.all() if r.get("status") == status]

    def find(self, title: str) -> dict | None:
        want = _norm(title)
        if not want:
            return None
        for rec in self.all():
            if want in (_norm(rec.get("name")), _norm(rec.get("name_cn"))):
                return rec
        for rec in self.all():                      # 退一步：包含关系（"Example Series" vs "Example Series OVA"）
            for field in ("name", "name_cn"):
                have = _norm(rec.get(field))
                if have and (want in have or have in want):
                    return rec
        return None


def parse(path: str = "") -> dict:
    raw = path or default_json()
    if not raw:
        return {"ok": False, "items": [],
                "reason": "没配置 Bangumi 导出位置：请在 personal/integrations.json 里写 "
                          '`"bangumi_export_json": "<导出 .json 的路径>"`'}
    file = pathlib.Path(raw)
    if not file.is_file():
        return {"ok": False, "reason": f"找不到导出：{file}", "items": []}
    try:
        raw = json.loads(file.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError) as exc:
        return {"ok": False, "reason": f"{type(exc).__name__}: {exc}", "items": []}
    rows = raw if isinstance(raw, list) else (raw.get("data") or [])
    items = []
    for row in rows:
        subject = row.get("subject") or {}
        ctype = row.get("collection_type")
        items.append({"subject_id": subject.get("id") or row.get("subject_id"),
                      "name": subject.get("name") or "",
                      "name_cn": subject.get("name_cn") or "",
                      "date": subject.get("date") or "",
                      "type": row.get("subject_type"),
                      "collection": ctype,
                      "status": COLLECTION.get(ctype, f"未知({ctype})"),
                      "ep_status": row.get("ep_status") or 0,
                      "rate": row.get("rate") or 0,
                      "tags": subject.get("tags") or [],
                      "updated_at": row.get("updated_at") or ""})
    return {"ok": True, "path": str(file), "items": items, "count": len(items),
            "exported_at": file.stat().st_mtime}


def import_json(data_dir=None, path: str = "") -> dict:
    """导入（幂等：按 subject_id 覆盖，不会翻倍）。"""
    parsed = parse(path)
    if not parsed["ok"]:
        return parsed
    store = BangumiStore(data_dir)
    existing = {str(r.get("subject_id")): r for r in store.all()}
    fresh = 0
    for item in parsed["items"]:
        key = str(item["subject_id"])
        rec = dict(item, id=(existing.get(key) or {}).get("id") or uid("bgm"),
                   source=parsed["path"], imported_at=now_iso())
        store.col.put(rec)
        fresh += 1
    counts: dict[str, int] = {}
    for rec in store.all():
        counts[rec["status"]] = counts.get(rec["status"], 0) + 1
    return {"ok": True, "imported": fresh, "store_count": len(store.all()),
            "by_status": counts, "source": parsed["path"]}


def render(item: dict) -> str:
    if not item:
        return "- （没有这条记录）"
    return (f"- {item.get('name_cn') or item.get('name')}"
            f"（{item.get('name')}）　**{item.get('status')}**"
            f"　首播 {item.get('date') or '?'}　看到第 {item.get('ep_status')} 集"
            f"　我的评分 {item.get('rate') or '未评'}　`bgm:{item.get('subject_id')}`")


def _norm(text) -> str:
    return "".join(ch for ch in str(text or "").lower() if ch.isalnum())
