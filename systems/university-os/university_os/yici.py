"""《每周推荐》导入器 + 动画需求匹配（数据来自 `2026-09-06\\yi-ci\\outputs`）。

那份数据里有两种东西，分开处理：

* **音乐**：每周推荐里的表格与"本周主打" → 可以拿去做 Apple Music 每周歌单（第 2 件事）；
* **动画**：每周动画推荐 + 「想看」备选清单 → 变成一张**需求清单**，
  再和你盘上已有的东西比对：**已经有了 / 还缺**（第 3 件事）。

两件事都遵守一条：**导入只写"我从哪读到的什么"，不写猜测。**
`<MEDIA_LIBRARY>` 是你要的落点，所以它同时是"检测已有"的目录和下载目标目录。
"""
from __future__ import annotations

import pathlib
import re

from . import config
from .store import Collection, now_iso, uid

def default_source_dir() -> str:
    """《每周推荐》目录来自个人配置（`integrations.json` 的 `yici_dir`）。"""
    return config.path_setting("yici_dir")


def tv_dir() -> str:
    """动画落点来自个人配置（`tv_anime_dir`）——同样是**个人数据，不许写死**。"""
    return config.path_setting("tv_anime_dir")

MUSIC_TABLE_HEAD = re.compile(r"^\|\s*歌曲\s*\|")
BOLD_MUSIC = re.compile(r"\*\*《?(?P<title>[^》*]+)》?\*\*\s*[—\-–]\s*(?P<artist>[^·|]+)")
SEARCH_HINT = re.compile(r"搜[：:]\s*`([^`]+)`")
# 紧跟在书名号**前面**的这类词，说明**书名号里是歌**、不是番剧：
# `OP《勇者》` / `ED《Anytime Anywhere》` / `搜：`才二十三 方大同``
# （踩过：整行跳过会把"既提番又提歌"的行一起丢掉，所以只能在**每个候选**上判断）
SONG_PREFIX = re.compile(r"(\bOP\b|\bED\b|插曲|主题曲|片头|片尾|配乐|原声|专辑|唱片|搜[：:])\s*$",
                         re.IGNORECASE)
# 加粗的才是"这条推荐的主角"：**《混沌武士》**(2004) 或 **我推的孩子 第三季**（2026）
BOLD_TITLE = re.compile(r"\*\*(?:《([^》]+)》|([^*]{2,30}))\*\*")


class YiCiStore:
    """从《每周推荐》导入的条目（每条都带"哪一期、哪个文件、哪一段"）。"""

    def __init__(self, data_dir=None):
        base = pathlib.Path(data_dir) if data_dir else config.data_dir()
        self.col = Collection(base / "store" / "yici_items.json")

    def all(self) -> list[dict]:
        return sorted(self.col.all(), key=lambda r: (str(r.get("week") or ""),
                                                     str(r.get("kind") or "")))

    def by_kind(self, kind: str) -> list[dict]:
        return [r for r in self.all() if r.get("kind") == kind]

    def get(self, item_id: str) -> dict | None:
        return self.col.get(item_id)

    def put(self, rec: dict) -> dict:
        return self.col.put(rec)

    def replace_week(self, week: str, rows: list[dict]) -> list[dict]:
        """同一期重导时**先清掉旧的**（幂等：不会越导越多）。"""
        for old in self.all():
            if old.get("week") == week:
                self.col.delete(old["id"])
        return [self.col.put(r) for r in rows]


def parse_week(text: str, *, source: str = "") -> dict:
    """解析一期《每周推荐》。容错优先：解析不出就当"这期没这类内容"，不硬凑。"""
    lines = text.splitlines()
    head = next((l for l in lines if l.startswith("# ")), "")
    date = ""
    hit = re.search(r"(\d{4}-\d{2}-\d{2})", head)
    if hit:
        date = hit.group(1)
    theme = ""
    for line in lines[:8]:
        if line.startswith("> 本周主题") or line.startswith("> 本周没有"):
            theme = line.lstrip("> ").strip()
            break
    music, anime, section = [], [], ""
    for index, line in enumerate(lines):
        if line.startswith("## "):
            section = line[3:].strip()
            continue
        if MUSIC_TABLE_HEAD.match(line):
            continue
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if len(cells) >= 3 and cells[0] and not set(cells[0]) <= set("-: "):
                music.append({"title": _clean(cells[0]), "artist": _clean(cells[1]),
                              "year": _clean(cells[2]) if len(cells) > 2 else "",
                              "why": _clean(cells[3]) if len(cells) > 3 else "",
                              "week": date, "source": source, "section": section,
                              "kind": "music"})
            continue
        if "音乐" in section or "金曲" in section or "主打" in section:
            found = BOLD_MUSIC.search(line)
            if found and ("《" in line):
                hint = SEARCH_HINT.search(text[index:index + 400])
                music.append({"title": _clean("《" + found.group("title") + "》").strip("《》"),
                              "artist": _clean(found.group("artist")),
                              "year": (re.search(r"(19|20)\d{2}", line).group(0)
                                       if re.search(r"(19|20)\d{2}", line) else ""),
                              "why": _clean(line), "week": date, "source": source,
                              "section": section, "kind": "music",
                              "search_hint": hint.group(1) if hint else ""})
        if "动画" in section:
            for chunk in BOLD_TITLE.finditer(line):
                # 「有书名号」就算明确的标题写法 —— 哪怕书名号在加粗内部
                # （`**《命运石之门》(STEINS;GATE，2011)**` 走的是另一条分支）
                bracketed = bool(chunk.group(1)) or "《" in (chunk.group(0) or "")
                # **先收拾干净再判断**：`《命运石之门》(STEINS;GATE，2011)` 要变成
                # `命运石之门` 才能过校验（否则括号里的逗号会被当成散文）
                title = _tidy_title(chunk.group(1) or chunk.group(2) or "")
                if SONG_PREFIX.search(line[:chunk.start()]):
                    continue                       # 这是 `OP《…》`，歌不是番
                if not bracketed and not re.match(r"^\s*[-*]\s*\*\*", line):
                    continue                       # 句子中间的加粗多半是形容词/流派，不是作品
                if _is_anime_title(title, music, from_list=False):
                    _push_anime(anime, title, date, source, section, line,
                                wanted="备选" in line or "想看" in line)
            # 「想看」备选：一整行用 、 分开的作品名（没有书名号也没有加粗）
            if "、" in line and not re.search(r"[《》*]", line):
                parts = [_clean(p) for p in re.split(r"[、,，]", line.split("：")[-1])]
                parts = [p for p in parts if 1 < len(p) <= 30]
                if len(parts) >= 3:
                    for title in parts:
                        if _is_anime_title(title, music, from_list=True):
                            _push_anime(anime, title, date, source, section, line, wanted=True)
    return {"date": date, "theme": theme, "source": source,
            "music": _dedup(music), "anime": _dedup(anime)}


def _push_anime(bucket: list, title: str, date: str, source: str, section: str,
                line: str, *, wanted: bool) -> None:
    title = _tidy_title(title)
    if not title or any(m["title"] == title for m in bucket):
        return
    bucket.append({"title": title, "week": date, "source": source, "section": section,
                   "kind": "anime", "why": _clean(line)[:120], "wanted": wanted})


def _tidy_title(title: str) -> str:
    """把"顺手多抓了一截"的标题收拾干净：`《命运石之门》(STEINS;GATE，2011)。` → `命运石之门`。"""
    text = _clean(title)
    inner = re.search(r"《([^》]+)》", text)
    if inner:
        text = inner.group(1)
    text = re.sub(r"[（(][^）)]*[）)]", "", text)      # 去掉括号里的年份 / 原名
    text = text.strip("。．.、,， 　\u3000")
    return _clean(text)


PROSE_MARKERS = ("推荐", "建议", "先补", "补完", "记得", "务必", "可以", "那一路", "一部", "这部")


def _is_anime_title(title: str, music_rows: list, *, from_list: bool = False) -> bool:
    """一条候选到底是不是"番剧名"。**宁可漏，也不要把歌名当番剧。**"""
    if not title or len(title) > 40:
        return False
    norm = _norm_title(title)
    if not norm:
        return False
    if any(word in title for word in PROSE_MARKERS):
        return False                                # "强烈推荐先补第一季" 这种是话，不是作品名
    if title.endswith("。") or "，" in title:
        return False
    for row in music_rows:
        if norm == _norm_title(row.get("title")) or norm == _norm_title(row.get("artist")):
            return False
    # 纯英文/数字且短（≤12 字符）的：**加粗出现的**多半是歌名/代号（`**TEST ME**`），
    # 但**「想看」清单里列出来的**就是作品名（`Example Series` 只有 9 个字符，曾被这条误杀）
    if not from_list and re.fullmatch(r"[A-Za-z0-9 '\-.()&/]+", title) and len(title) <= 12:
        return False
    return True


def import_dir(data_dir=None, source_dir: str = "", *, pattern: str = "每周推荐_*.md") -> dict:
    """把整个目录的《每周推荐》导进来（同一期可重复导，不会翻倍）。"""
    base = pathlib.Path(data_dir) if data_dir else config.data_dir()
    root = pathlib.Path(source_dir or default_source_dir() or ".")
    store = YiCiStore(base)
    weeks, counts = [], {"music": 0, "anime": 0}
    if not root.is_dir():
        return {"ok": False, "reason": f"找不到目录：{root}", "weeks": []}
    for path in sorted(root.glob(pattern)):
        parsed = parse_week(path.read_text(encoding="utf-8", errors="replace"),
                            source=str(path))
        rows = []
        for kind in ("music", "anime"):
            for row in parsed[kind]:
                rec = dict(row, id=uid("yici"), imported_at=now_iso())
                rows.append(rec)
                counts[kind] += 1
        store.replace_week(parsed["date"] or path.stem, rows)
        weeks.append({"file": path.name, "date": parsed["date"],
                      "music": len(parsed["music"]), "anime": len(parsed["anime"]),
                      "theme": parsed["theme"]})
    return {"ok": True, "dir": str(root), "weeks": weeks, "counts": counts,
            "store": {"music": len(store.by_kind("music")),
                      "anime": len(store.by_kind("anime"))}}


def music_playlist(data_dir=None, *, week: str = "", limit: int = 60) -> dict:
    """某一期（或最新一期）的音乐 → 可以直接进歌单的曲目行。"""
    from . import music_library
    store = YiCiStore(data_dir)
    rows = store.by_kind("music")
    if not rows:
        return {"ok": False, "reason": "还没有导入过《每周推荐》（先 `yici import`）"}
    weeks = sorted({r.get("week") for r in rows if r.get("week")})
    target_week = week or (weeks[-1] if weeks else "")
    picked = [r for r in rows if r.get("week") == target_week]
    if not picked:
        return {"ok": False, "reason": f"没有这一期：{target_week}（有：{'、'.join(weeks)}）"}
    tracks, need_search = [], 0
    for row in picked[:limit]:
        hit = music_library.resolve(row["title"], row.get("artist") or "")
        if not hit:
            need_search += 1
        tracks.append({"title": row["title"], "artist": row.get("artist") or "",
                       "source": f"《每周推荐》{target_week}", "url": row.get("url") or "",
                       "availability": "只在线上（Apple Music 目录）",
                       "reason": (row.get("why") or "")[:80], "tags": ["每周推荐"],
                       "authorization": "authorized", "week": target_week,
                       "song_id": (hit or {}).get("apple_id") or "",
                       "id_how": (hit or {}).get("how") or "需要在官方目录里搜"})
    return {"ok": True, "week": target_week, "playlist_name": f"每周推荐 {target_week}",
            "tracks": tracks, "weeks": weeks, "need_catalog_search": need_search,
            "with_id": len(tracks) - need_search,
            "skipped": [r["title"] for r in picked[limit:]]}


def anime_demand(data_dir=None) -> dict:
    """动画需求清单：去重后每个作品一条，附"哪一期最早提的、是不是备选"。"""
    store = YiCiStore(data_dir)
    rows = store.by_kind("anime")
    merged: dict[str, dict] = {}
    for row in rows:
        key = _norm_title(row["title"])
        if not key:
            continue
        rec = merged.setdefault(key, {"title": row["title"], "weeks": [], "why": "",
                                      "wanted": False, "kind": "anime"})
        if row.get("week") and row["week"] not in rec["weeks"]:
            rec["weeks"].append(row["week"])
        rec["wanted"] = rec["wanted"] or bool(row.get("wanted"))
        if not rec["why"] and row.get("why"):
            rec["why"] = row["why"]
    for rec in merged.values():
        rec["weeks"].sort()
        rec["first_week"] = rec["weeks"][0] if rec["weeks"] else ""
    return {"ok": True, "count": len(collapse(merged)), "items": collapse(merged)}


def collapse(merged: dict) -> list[dict]:
    """`我推的孩子` 和 `我推的孩子 第四季` 是同一部 —— 只留**最短的那个名字**，
    其余记进 `variants`（这样清单不会因为写法不同而显得需求翻倍）。"""
    rows = sorted(merged.values(), key=lambda r: len(r["title"]))
    kept: list[dict] = []
    for row in rows:
        norm = _norm_title(row["title"])
        host = next((k for k in kept
                     if norm and (_norm_title(k["title"]) in norm
                                  or norm in _norm_title(k["title"]))), None)
        if host is None:
            kept.append(row)
            continue
        host.setdefault("variants", [])
        if row["title"] not in host["variants"] and row["title"] != host["title"]:
            host["variants"].append(row["title"])
        for week in row["weeks"]:
            if week not in host["weeks"]:
                host["weeks"].append(week)
        host["weeks"].sort()
        host["first_week"] = host["weeks"][0] if host["weeks"] else host["first_week"]
        host["wanted"] = host["wanted"] or row["wanted"]
    return sorted(kept, key=lambda r: r["first_week"])


def register_tv_dir(data_dir=None, *, path: str = "") -> dict:
    """把 `<MEDIA_LIBRARY>` 登记成**媒体库目录**（这样"已经有了吗"看得出、也能往这里下）。"""
    import json
    base = pathlib.Path(data_dir) if data_dir else config.data_dir()
    target = pathlib.Path(path or tv_dir())
    file = base / "integrations.json"
    if not str(target):
        return {"ok": False, "reason": "没配置动画落点（`tv_anime_dir`）", "added": False}
    try:
        raw = json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {}
    except (OSError, ValueError):
        raw = {}
    dirs = [str(p) for p in (raw.get("library_dirs") or [])]
    added = str(target) not in dirs
    if added:
        dirs.append(str(target))
    raw["library_dirs"] = dirs
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "added": added, "library_dirs": dirs,
            "exists": target.is_dir(), "path": str(target)}


def local_match(data_dir=None, *, extra_dirs=None) -> dict:
    """每个需求作品在你盘上有没有 —— 看 `<MEDIA_LIBRARY>` 与已注册目录里的文件名/文件夹名。"""
    from .memory import _tokens
    from .recommend import _library_dirs
    from .resources.providers.local_library import LocalLibraryProvider

    dirs = list(_library_dirs(data_dir))
    for extra in (extra_dirs or []):
        if str(extra) not in dirs:
            dirs.append(str(extra))
    demand = anime_demand(data_dir)["items"]
    try:
        rows = LocalLibraryProvider(dirs).search("") if dirs else []
    except Exception:                                               # noqa: BLE001
        rows = []
    haystack = []
    for res in rows:
        path = pathlib.Path(str(res.id))
        haystack.append((_tokens(f"{res.title} {path.parent.name} {path.parent.parent.name}"),
                         str(path)))
    out = []
    for item in demand:
        tokens = {t for t in _tokens(item["title"]) if len(t) >= 2}
        hits = [path for tokens_blob, path in haystack if tokens & tokens_blob]
        out.append({**item, "have": bool(hits), "files": hits[:8],
                    "file_count": len(hits)})
    return {"ok": True, "dirs": dirs, "scanned": len(rows), "items": out,
            "have": [r for r in out if r["have"]],
            "missing": [r for r in out if not r["have"]]}


def anime_status(data_dir=None) -> dict:
    """给人和报告看的一行行：作品 / 哪一期提的 / 已经有了吗 / 要怎么才能拿到。"""
    from .bangumi import BangumiStore
    from .downloaders import detect_backends, qbittorrent_state

    match = local_match(data_dir)
    bgm = BangumiStore(data_dir)          # 有 Bangumi 记录就带上"想看/在看"（这是权威依据）
    for row in match["items"]:
        hit = bgm.find(row["title"])
        row["bangumi"] = ({"status": hit.get("status"), "ep_status": hit.get("ep_status"),
                           "rate": hit.get("rate"), "subject_id": hit.get("subject_id"),
                           "date": hit.get("date")} if hit else None)
    backends = {b["id"]: b for b in detect_backends()}
    qb = qbittorrent_state()
    source_ready = bool(backends.get("qbittorrent_webui", {}).get("available")) \
        or bool(backends.get("yt_dlp", {}).get("available"))
    for row in match["items"]:
        row["how"] = ("已经在盘上（%d 个文件）" % row["file_count"]) if row["have"] else (
            "需要一个可用来源：葡萄（要浏览器桥先交页面）+ 下载器打开 WebUI，"
            "或者你给一条直链（`yici anime add-source`）"
            if source_ready else
            "现在**没有可用来源**：葡萄要浏览器桥、qBittorrent WebUI 没开"
            f"（{qb['detail']}）")
    return {**match, "qbittorrent": qb, "backends": backends,
            "with_bangumi": len([r for r in match["items"] if r.get("bangumi")]),
            "summary": {"总需求": len(match["items"]), "已有": len(match["have"]),
                        "缺": len(match["missing"])}}


def attach_source(data_dir=None, *, title: str, url: str, authorization: str = "authorized",
                  by: str = "user") -> dict:
    """给某个"缺"的作品**挂一条来源链接**（人给）。挂了之后就能走下载管线进 `<MEDIA_LIBRARY>`。"""
    if by != "user":
        raise PermissionError("来源链接只能人给（Agent 不许自己找资源）")
    if not str(url or "").startswith(("http://", "https://", "magnet:")):
        raise ValueError("url 要是 http(s) 或 magnet 链接")
    store = YiCiStore(data_dir)
    rows = store.by_kind("anime")
    key = _norm_title(title)
    hit = [r for r in rows if _norm_title(r["title"]) == key]
    if not hit:
        hit = [r for r in rows if key and key in _norm_title(r["title"])]
    if not hit:
        return {"ok": False, "reason": f"需求清单里没有「{title}」（`yici anime` 看清单）"}
    updated = 0
    for rec in hit:
        rec["url"] = str(url)
        rec["authorization"] = authorization
        rec["sourced_at"] = now_iso()
        store.put(rec)
        updated += 1
    return {"ok": True, "title": hit[0]["title"], "matched": updated, "url": str(url),
            "authorization": authorization}


def download_items(data_dir=None, *, only_missing: bool = True) -> list[dict]:
    """把挂了来源的作品变成下载管线的条目（目标目录 = `<MEDIA_LIBRARY>`）。"""
    match = anime_status(data_dir)
    rows = []
    for row in (match["missing"] if only_missing else match["items"]):
        raw = YiCiStore(data_dir).by_kind("anime")
        key = _norm_title(row["title"])
        url = ""
        authorization = "unknown"
        for rec in raw:
            if _norm_title(rec["title"]) == key and rec.get("url"):
                url, authorization = rec["url"], rec.get("authorization") or "unknown"
        rows.append({"title": row["title"], "url": url, "authorization": authorization,
                     "week": row.get("first_week") or "", "kind": "anime"})
    return rows


def _clean(text: str) -> str:
    return re.sub(r"[`*_]", "", str(text or "")).strip()


def _dedup(rows: list[dict]) -> list[dict]:
    out, seen = [], set()
    for row in rows:
        key = (_norm_title(row.get("title")), _norm_title(row.get("artist")))
        if key in seen:
            continue
        seen.add(key)
        out.append(row)
    return out


def _norm_title(text) -> str:
    return re.sub(r"[\s·・\-—:：()（）\[\]【】《》\"'!！?？,，.。]", "", str(text or "").lower())
