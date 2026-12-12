"""Apple Music 资料库导出（`My Apple Music Library.csv`）——离线也能用的那份底账。

这份 CSV 的列是：`Track name / Artist name / Album / Playlist name / Type / ISRC / Apple - id`。
它比 API 多一样东西：**每个榜单的成员关系**（`Playlist name` 列），
所以"Example Playlist里到底有哪些歌""这首歌的 Apple id 是多少"**不联网就能回答**。

用途有三：

1. **导出**：把某个歌单（例如「Example Playlist」）写成 Markdown；
2. **解析**：给《每周推荐》里的"歌名 + 歌手"查 **Apple id**，这样建歌单不用逐个搜；
3. **兜底**：没有凭据时，能进歌单的部分照样能凑出来（有 id 就够）。
"""
from __future__ import annotations

import csv
import json
import pathlib

from . import config
from .store import now_iso

def default_csv() -> str:
    """导出文件的位置来自**个人配置**（`integrations.json` 的 `music_export_csv`）。

    本机路径不许写死在代码里 —— 有一条测试专门盯这件事。没配就如实说"没配"。
    """
    return config.path_setting("music_export_csv")


def load(path: str = "") -> dict:
    """读 CSV。**只读、不改原文件**；返回原始行 + 按歌单分组。"""
    raw = path or default_csv()
    if not raw:
        return {"ok": False, "tracks": [], "playlists": {},
                "reason": "没配置导出文件位置：请在 personal/integrations.json 里写 "
                          '`"music_export_csv": "<My Apple Music Library.csv 的路径>"`'}
    file = pathlib.Path(raw)
    if not file.is_file():
        return {"ok": False, "reason": f"找不到导出文件：{file}", "tracks": [], "playlists": {}}
    text = None
    for enc in ("utf-8-sig", "utf-16", "utf-8", "cp1252"):
        try:
            text = file.read_text(encoding=enc)
            break
        except (UnicodeDecodeError, LookupError):
            continue
    if text is None:
        return {"ok": False, "reason": "这个文件读不出文本（编码不认识）", "tracks": [],
                "playlists": {}}
    rows = []
    for raw in csv.DictReader(text.splitlines()):
        title = (raw.get("Track name") or "").strip()
        if not title:
            continue
        rows.append({"title": title, "artist": (raw.get("Artist name") or "").strip(),
                     "album": (raw.get("Album") or "").strip(),
                     "playlist": (raw.get("Playlist name") or "").strip(),
                     "type": (raw.get("Type") or "").strip(),
                     "isrc": (raw.get("ISRC") or "").strip(),
                     "apple_id": (raw.get("Apple - id") or "").strip()})
    playlists: dict[str, list] = {}
    for row in rows:
        playlists.setdefault(row["playlist"] or "（没有歌单归属）", []).append(row)
    return {"ok": True, "path": str(file), "tracks": rows, "playlists": playlists,
            "count": len(rows), "exported_at": _stamp(file)}


def _stamp(path: pathlib.Path) -> str:
    import datetime as dt
    try:
        return dt.datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
    except OSError:
        return ""


def cache(data_dir=None, path: str = "") -> dict:
    """把解析结果存一份到 `personal/store/`（带来源与时间，便于追溯）。"""
    base = pathlib.Path(data_dir) if data_dir else config.data_dir()
    loaded = load(path)
    if not loaded["ok"]:
        return loaded
    target = base / "store" / "music_library.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"source": loaded["path"],
                                  "exported_at": loaded["exported_at"],
                                  "cached_at": now_iso(),
                                  "playlists": {k: len(v) for k, v in
                                                loaded["playlists"].items()}},
                                 ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "cache": str(target), "source": loaded["path"],
            "playlists": {k: len(v) for k, v in loaded["playlists"].items()},
            "count": loaded["count"], "exported_at": loaded["exported_at"]}


def to_markdown(name: str, *, path: str = "", limit: int = 0) -> str:
    """把某个歌单写成 Markdown（**默认写全**，不偷偷截断）。"""
    loaded = load(path)
    if not loaded["ok"]:
        return f"# {name}\n\n读取失败：{loaded['reason']}\n"
    rows = loaded["playlists"].get(name)
    if rows is None:
        near = [k for k in loaded["playlists"] if name and name[:2] in k]
        hint = f"（最接近的是：{'、'.join(near[:5])}）" if near else ""
        return (f"# {name}\n\n**这份导出里没有这个歌单**{hint}\n\n"
                f"可用的歌单：{'、'.join(loaded['playlists'])}\n")
    picked = rows[:limit] if limit else rows
    lines = [f"# {name}", "",
             f"> 共 **{len(rows)}** 首" + (f"（这里只列了前 {len(picked)} 首）" if limit else "")
             + f"　·　来源：`{loaded['path']}`"
             + (f"　·　导出时间：{loaded['exported_at']}" if loaded["exported_at"] else ""),
             "",
             "| # | 曲目 | 艺人 | 专辑 | Apple id | ISRC |",
             "| --- | --- | --- | --- | --- | --- |"]
    for index, row in enumerate(picked, 1):
        lines.append(f"| {index} | {row['title']} | {row['artist']} | {row['album']} "
                     f"| {row['apple_id']} | {row['isrc']} |")
    lines += ["", "---", "",
              "*这份清单直接从你的 Apple Music 资料库导出生成，未经任何改写；"
              "`Apple id` 可以直接用来建/补歌单。*"]
    return "\n".join(lines) + "\n"


def export_markdown(name: str, out_path: str, *, path: str = "") -> dict:
    text = to_markdown(name, path=path)
    target = pathlib.Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    return {"ok": "**这份导出里没有这个歌单**" not in text, "path": str(target),
            "bytes": len(text.encode("utf-8"))}


def build_index(path: str = "") -> dict:
    """`歌名 + 艺人` → Apple id 的查表（用来给《每周推荐》里的曲目配 id）。"""
    loaded = load(path)
    if not loaded["ok"]:
        return loaded
    by_name, by_title = {}, {}
    for row in loaded["tracks"]:
        key = _norm(row["title"])
        by_title.setdefault(key, []).append(row)
        by_name[f"{key}|{_norm(row['artist'])}"] = row
    return {"ok": True, "by_name": by_name, "by_title": by_title,
            "count": len(loaded["tracks"]), "path": loaded["path"]}


def resolve(title: str, artist: str = "", *, path: str = "") -> dict | None:
    """在本地导出里找这首歌（**有 id 就不用联网搜**）。找不到返回 None。"""
    index = build_index(path)
    if not index.get("ok"):
        return None
    key = _norm(title)
    hit = index["by_name"].get(f"{key}|{_norm(artist)}")
    if hit:
        return {"apple_id": hit["apple_id"], "title": hit["title"],
                "artist": hit["artist"], "album": hit["album"], "how": "本地导出（歌名+艺人）"}
    for row in index["by_title"].get(key, []):
        if not artist or _norm(artist) in _norm(row["artist"]) or _norm(row["artist"]) in _norm(artist):
            return {"apple_id": row["apple_id"], "title": row["title"],
                    "artist": row["artist"], "album": row["album"], "how": "本地导出（歌名）"}
    return None


def _norm(text) -> str:
    return "".join(ch for ch in str(text or "").lower() if ch.isalnum())
