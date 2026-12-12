"""歌单监测器 —— 回答"这个歌单**最近更新了吗、更新了什么**"。

为什么需要它：`Example Playlist` 是你音乐库里的榜单之一（单曲循环的那批）。它会变，
但**"变化"本身不是证据** —— 得先把某一次的样子**存下来**，下次再比，
才能说清"新增了哪几首、少了哪几首、什么时候变的"。

    watch add Example Playlist          # 登记要盯的歌单（记下当前的样子）
    watch check                 # 再取一次 → 和快照比对 → 有变化才产生证据

纪律：

* **只在有变化时留证据**（没变就是没变，不制造噪音）；
* 快照只存"曲目 id / 标题 / 艺人 / 曲序"，**不存令牌**；
* 找不到歌单、没有凭据、拿不到列表 → **如实报**，不猜、不空白通过。
"""
from __future__ import annotations

import pathlib

from . import config
from .store import Collection, now_iso, uid


class WatchStore:
    def __init__(self, data_dir=None):
        base = pathlib.Path(data_dir) if data_dir else config.data_dir()
        self.col = Collection(base / "store" / "playlist_watches.json")

    def all(self) -> list[dict]:
        return sorted(self.col.all(), key=lambda r: str(r.get("created_at") or ""), reverse=True)

    def get(self, watch_id: str) -> dict | None:
        return self.col.get(watch_id)

    def by_name(self, name: str) -> dict | None:
        want = str(name or "").strip().lower()
        for rec in self.all():
            if str(rec.get("name") or "").strip().lower() == want:
                return rec
        return None

    def add(self, name: str, *, playlist_id: str = "", tracks=None, note: str = "",
            by: str = "user") -> dict:
        if by != "user":
            raise PermissionError("登记监测的歌单是人做的事（Agent 不许自己加监控）")
        text = str(name or "").strip()
        if not text:
            raise ValueError("歌单名不能为空")
        if self.by_name(text):
            raise ValueError(f"已经在盯这个歌单了：{text}")
        rec = {"id": uid("watch"), "name": text, "playlist_id": str(playlist_id or ""),
               "note": note, "snapshot": list(tracks or []), "checked_at": now_iso(),
               "created_at": now_iso(), "changes": [], "status": "active"}
        return self.col.put(rec)

    def save(self, rec: dict) -> dict:
        rec["updated_at"] = now_iso()
        return self.col.put(rec)

    def remove(self, watch_id: str) -> bool:
        if not self.col.get(watch_id):
            return False
        self.col.delete(watch_id)
        return True


def fetch_tracks(client, name: str, *, limit: int = 200) -> dict:
    """取一个歌单的曲目。**先找自己的资料库，再找官方目录**（两条都如实试）。"""
    if client is None:
        return {"ok": False, "need_credentials": True,
                "reason": "没有 Apple Music 凭据 → 取不到歌单内容"}
    found = client.find_playlist(name)
    if not found.get("ok"):
        return {"ok": False, "reason": "查资料库失败：" + str(found.get("reason"))}
    source, playlist_id = "library", found.get("playlist_id") or ""
    if not playlist_id:
        hit = client.search_playlists(name, limit=5)
        if not hit.get("ok"):
            return {"ok": False, "reason": "资料库里没有、目录也搜不到：" + str(hit.get("reason"))}
        exact = [r for r in hit["items"]
                 if _norm(r["name"]) == _norm(name)]
        if not exact:
            return {"ok": False, "not_found": True,
                    "reason": f"资料库和目录里都没有叫「{name}」的歌单（目录里最接近的是："
                              + "、".join(r["name"] for r in hit["items"][:3]) + "）"}
        source, playlist_id = "catalog", exact[0]["id"]
    tracks = client.playlist_tracks(playlist_id, source=source, limit=limit)
    if not tracks.get("ok"):
        return {"ok": False, "reason": "取曲目失败：" + str(tracks.get("reason"))}
    return {"ok": True, "source": source, "playlist_id": playlist_id,
            "playlist_name": tracks.get("playlist_name") or name,
            "tracks": tracks["tracks"], "count": len(tracks["tracks"])}


def diff(before, after) -> dict:
    """比对两次快照。按**曲目 id 优先、标题+艺人兜底**认同一首。"""
    before = [t for t in (before or []) if isinstance(t, dict)]
    after = [t for t in (after or []) if isinstance(t, dict)]
    key = lambda t: str(t.get("id") or "") or f"{_norm(t.get('title'))}|{_norm(t.get('artist'))}"
    old = {key(t): t for t in before}
    new = {key(t): t for t in after}
    added = [new[k] for k in new if k not in old]
    removed = [old[k] for k in old if k not in new]
    return {"changed": bool(added or removed), "added": added, "removed": removed,
            "before_count": len(before), "after_count": len(after)}


def check(svc, watch_id: str, *, client=None, limit: int = 200) -> dict:
    """取一次并比对。**有变化才产生证据**（没变就只更新检查时间）。"""
    store = WatchStore(getattr(svc, "data_dir", None))
    rec = store.get(watch_id)
    if not rec:
        return {"ok": False, "reason": f"没有这个监测：{watch_id}"}
    fetched = fetch_tracks(client, rec["name"], limit=limit)
    if not fetched.get("ok"):
        rec["checked_at"] = now_iso()
        rec["last_error"] = fetched.get("reason") or ""
        store.save(rec)
        return {"ok": False, "name": rec["name"], **fetched}
    change = diff(rec.get("snapshot"), fetched["tracks"])
    rec["snapshot"] = fetched["tracks"]
    rec["checked_at"] = now_iso()
    rec["playlist_id"] = fetched["playlist_id"]
    rec["source"] = fetched["source"]
    rec.pop("last_error", None)
    if change["changed"]:
        rec.setdefault("changes", []).append(
            {"at": rec["checked_at"], "added": [t.get("title") for t in change["added"]],
             "removed": [t.get("title") for t in change["removed"]],
             "count": change["after_count"]})
    store.save(rec)
    if change["changed"]:
        _record_change(svc, rec, change)
    return {"ok": True, "name": rec["name"], "source": fetched["source"], **change}


def _record_change(svc, rec: dict, change: dict) -> None:
    try:
        from .evidence.model import Evidence
        svc.evidence.add(Evidence(
            source="apple_music", source_type="EXTERNAL_API",
            subject=f"歌单「{rec['name']}」", event="playlist_updated",
            data={"added": [t.get("title") for t in change["added"]][:20],
                  "removed": [t.get("title") for t in change["removed"]][:20],
                  "count": change["after_count"], "via": "watchers.check"},
            confidence="HIGH", provenance={"via": "watchers.check",
                                           "playlist_id": rec.get("playlist_id") or ""}))
    except Exception:                                               # noqa: BLE001
        pass
    try:
        svc.audit.record(agent="playlist-watcher", request=f"check {rec['name']}",
                         decision="observed", tool="uos.watch.check",
                         tool_input={"watch": rec["id"]},
                         tool_output={"added": len(change["added"]),
                                      "removed": len(change["removed"])},
                         permission="green", result="success")
    except Exception:                                               # noqa: BLE001
        pass


def render(result: dict) -> str:
    if not result.get("ok"):
        return f"- ❌ {result.get('name') or ''}：{result.get('reason')}"
    if not result["changed"]:
        return (f"- {result['name']}：**没有变化**（{result['after_count']} 首，"
                f"来源 {result.get('source')}）")
    lines = [f"- {result['name']}：**有变化**（{result['before_count']} → "
             f"{result['after_count']} 首，来源 {result.get('source')}）"]
    for row in result["added"]:
        lines.append(f"    + {row.get('title')}"
                     + (f" — {row.get('artist')}" if row.get("artist") else ""))
    for row in result["removed"]:
        lines.append(f"    − {row.get('title')}"
                     + (f" — {row.get('artist')}" if row.get("artist") else ""))
    return "\n".join(lines)


def to_markdown(rec: dict) -> str:
    """把某个歌单的**当前快照**写成 markdown（它是从你的账号里真读出来的）。"""
    snapshot = [t for t in (rec.get("snapshot") or []) if isinstance(t, dict)]
    lines = [f"# {rec.get('name')}", "",
             f"> 共 **{len(snapshot)}** 首　·　来源：Apple Music（**你自己的账号**，"
             f"{rec.get('source') or '?'} 店面）"
             f"　·　读取时间：{str(rec.get('checked_at') or '')[:19]}", "",
             "| # | 曲目 | 艺人 | 专辑 |", "| --- | --- | --- | --- |"]
    for index, row in enumerate(snapshot, 1):
        lines.append(f"| {index} | {row.get('title') or ''} | {row.get('artist') or ''} "
                     f"| {row.get('album') or ''} |")
    changes = rec.get("changes") or []
    if changes:
        lines += ["", "## 历史上检测到的变化", ""]
        for row in changes[-5:]:
            lines.append(f"- {str(row.get('at'))[:19]}："
                         f"新增 {len(row.get('added') or [])} 首、"
                         f"移除 {len(row.get('removed') or [])} 首（现有 {row.get('count')} 首）")
    lines += ["", "---", "",
              "*这份清单直接从你的 Apple Music 账号读取，未经改写。*"]
    return "\n".join(lines) + "\n"


def _norm(text) -> str:
    return "".join(ch for ch in str(text or "").lower() if ch.isalnum())
