"""每周兴趣推荐（参考文档 Prompt 5）—— **只读 + 只提案**那一半。

Prompt 5 的七步里，这一轮做的是第 1–4 步和第 7 步：

  1 根据兴趣产生候选 → 2 记录曲目/艺人/来源与 **Apple Music 链接** → 3 去重 + 每周上限 →
  4 在 Cairn 里预览 → 7 检查重复与数量上限

**第 5 步（用官方接口建私人歌单/加曲目）与"自动归档"留到之后**（那是对外写入，
需要你先授权，且必须走权限层）。所以这里：

* **不假装有 Apple Music API 结果**：没有授权时只给**可点击的官方搜索链接**，并标明这是链接；
* **不下载任何东西**：`availability` 只写"本地已有 / 只在线上 / 未知"；
* 授权不明确的来源（例如葡萄）**只标"待验证来源"**，链接都不给（因为还没确认你有权访问）。

资料库字段与状态见 `media_library.py`（标题/艺人/来源/链接/理由/发现时间/标签/状态/授权信息）。
"""
from __future__ import annotations

import datetime as dt
import pathlib
import re
import urllib.parse

from . import config
from .interests import InterestStore
from .media_library import MediaLibrary
from .resources.providers.local_library import LocalLibraryProvider

TZ = dt.timezone(dt.timedelta(hours=8))
MUSIC_CAP = 20          # 每周音乐上限（参考文档第 7 步）
VIDEO_CAP = 10
APPLE_SEARCH = "https://music.apple.com/search?term="


def _apple_link(term: str) -> str:
    return APPLE_SEARCH + urllib.parse.quote(str(term or ""))


# 媒体扩展名：只剥这些已知后缀。
#
# **不要用 `pathlib.Path(...).stem`**——2026-10-12 实测踩到：
# `Path("01. heart notes").stem == "01"`，`Path("07. Mr. Brightside").stem == "07. Mr"`。
# 因为 stem 是"最后一个点之后的都算扩展名"，含句点的**标题**会被腰斩，
# 音轨号还会被误当成艺人名。所以这里手工只去掉真正是媒体后缀的那一截。
_MEDIA_EXT = {
    ".mp3", ".m4a", ".m4b", ".aac", ".flac", ".wav", ".wave", ".aif", ".aiff",
    ".ogg", ".oga", ".opus", ".wma", ".ape", ".alac", ".dsf", ".dff", ".mid",
    ".mp4", ".m4v", ".mkv", ".webm", ".avi", ".mov", ".flv", ".wmv", ".ts",
}

# 音轨号前缀：`12. 标题` / `12 - 标题` / `12、标题`。
# 用 `\uXXXX` 显式转义书写（而不是直接写 – — －），避免文件编码/控制台编码
# 把破折号吃掉后变成"匹配任何点号"这种静默走样。
_TRACK_RE = re.compile(r"^(\d{1,3})\s*(?:[.\-]|\u2013|\u2014|\uFF0D|\uFF0E)\s+(.*)$")

# 「艺人 - 标题」的分隔符：半角/全角连字符与 en/em dash，前后带空格。
_ARTIST_SEPS = (" - ", " \u2013 ", " \u2014 ", " \uFF0D ", "\uFF0D")


def _strip_media_ext(name: str) -> str:
    """只剥掉**已知媒体后缀**，其余原样返回（保留标题里的句点）。"""
    text = str(name or "").strip()
    low = text.lower()
    for ext in _MEDIA_EXT:
        if low.endswith(ext):
            return text[: -len(ext)].strip()
    return text


def _split_artist(title: str) -> tuple[str, str]:
    """从文件名猜「艺人 - 标题」，返回 **(艺人, 标题)**。

    本地文件最常见的几类是：
        `12 - 标题`            ← **12 是音轨号，不是艺人**（2026-10-12 实测踩到）
        `12. 标题`
        `艺人 - 标题`
    所以这里先剥掉音轨号；剩下的第一段只有当它**不是纯数字**时才当艺人。
    宁可返回空艺人（报告里写"艺人未识别"），也不要编一个歌手出来。

    返回顺序固定为 `(artist, title)`，与调用方
    `artist, title = _split_artist(res.title)` 一致；两处必须同时改。
    """
    text = _strip_media_ext(title)
    m = _TRACK_RE.match(text)                                     # "12. 标题" / "12 - 标题"
    if m:
        text = m.group(2).strip()
    for sep in _ARTIST_SEPS:
        if sep in text:
            left, right = (p.strip() for p in text.split(sep, 1))
            if left and right:
                if left.isdigit():
                    return "", text                           # 左边是数字 → 不是艺人
                return left, right
    return "", text


def _interest_tokens(label: str, aliases=()) -> set[str]:
    """兴趣标签 → 检索词。**单字符词一律丢掉**。

    2026-10-12 实测踩到：标签 `Example Genre / R&B / Groove` 被 `_tokens` 拆出 `b`、`r`，
    于是任何标题里带 B 的文件（例如 `12. そういう目B.flac`）都被算成"命中 R&B"。
    这种假命中比"没有命中"更糟——它会让你以为系统看懂了你的品味。
    所以这里只保留 ≥2 字符的词（`ai`、`llm` 这类 2 字符英文词仍然保留）。
    """
    from .memory import _tokens
    toks = _tokens(str(label or ""))
    for alias in aliases or ():
        toks |= _tokens(str(alias))
    return {t for t in toks if len(t) >= 2}


def _haystack(res, roots=()) -> str:
    """给一条本地文件拼"可检索文本"：文件名 + **相对注册根目录的上层文件夹名**。

    为什么带上层目录：动画/OST 的目录层级很深
    （`<MEDIA_ASSETS>\\raw辉夜大小姐想让我告白…\\CDs\\[221123] SPCD 06 OST Vol.3 (flac)\\01. レアかぐや.flac`），
    作品名只在上层文件夹里，光看文件名永远匹配不到"某部作品"这个兴趣。
    只取相对**注册根**的路径，避免把整条盘符路径当特征。
    """
    path = pathlib.Path(str(res.id))
    rel = path.name
    for root in roots or ():
        try:
            rel = str(path.relative_to(root))
            break
        except (ValueError, OSError):
            continue
    parts = [p for p in pathlib.PurePath(rel).parts if p not in (".", "")]
    return " ".join(parts) or rel


def apple_catalog_candidates(interests: InterestStore, *, client=None, per_tag: int = 3,
                             limit: int = MUSIC_CAP) -> dict:
    """用**官方目录**把"风格/艺人标签"变成具体曲目 —— 这才是"兴趣推荐连接 AM"。

    为什么必须有这一路：`Example Genre`、`Example Artist A`、`Example Artist B` 这类标签在你磁盘上
    **一个文件都没有**，只看本地文件的话它们永远进不了歌单。有了凭据就用官方目录搜，
    搜到的是**真实曲目**（带 id 和链接），不是让模型编出来的名字。

    没有凭据 / 搜失败 → 如实记成 `unavailable`，**不编**、不假装。
    """
    out = {"items": [], "unavailable": [], "searched": []}
    if client is None:
        out["unavailable"].append("读目录需要 Apple Music 凭据（`playlist credentials` 看怎么配）")
        return out
    for tag in interests.active():
        if tag.get("kind") not in ("music", "artist"):
            continue
        term = str(tag.get("label") or "").strip()
        if not term:
            continue
        found = client.search_songs(term, limit=per_tag)
        out["searched"].append(term)
        if not found.get("ok"):
            out["unavailable"].append(f"搜「{term}」失败：{found.get('reason')}")
            continue
        for row in found["items"][:per_tag]:
            out["items"].append({
                "title": row["title"], "artist": row["artist"],
                "source": "Apple Music 目录", "url": row.get("url") or "",
                "availability": "只在线上（Apple Music 目录）",
                "reason": f"匹配兴趣「{tag['label']}」",
                "tags": [tag["label"]], "authorization": "authorized",
                "song_id": row.get("id") or "", "album": row.get("album") or ""})
    out["items"] = out["items"][:limit]
    return out


def music_candidates(svc, interests: InterestStore, *, per_tag: int = 6,
                     limit: int = MUSIC_CAP, catalog=None) -> dict:
    """音乐候选：**你磁盘上已有的**文件 + （有凭据时）**官方目录**搜出来的曲目
    + 每个标签的 Apple Music 搜索链接。"""
    from .memory import _tokens
    lib = None
    try:
        lib = LocalLibraryProvider(_library_dirs(_data_dir(svc)))
    except Exception:                                                 # noqa: BLE001
        lib = None
    local_rows = []
    if lib is not None and lib.roots:
        try:
            local_rows = [r for r in lib.search("") if r.category == "music"]
        except Exception:                                             # noqa: BLE001
            local_rows = []
    out = {"from_local": [], "apple_links": [], "unavailable": []}
    if lib is None or not lib.roots:
        out["unavailable"].append("本地媒体库没有注册目录 —— 这一路为空")
    for tag in interests.active():
        if tag.get("kind") not in ("music", "artist"):
            continue
        tokens = _interest_tokens(tag.get("label") or "", tag.get("aliases") or [])
        hits = []
        for res in local_rows:
            hay = _tokens(_haystack(res, lib.roots if lib is not None else ()))
            if tokens & hay:
                artist, title = _split_artist(res.title)
                hits.append({"title": title or res.title, "artist": artist,
                             "source": "本地文件", "url": str(res.id),
                             "availability": f"本地已有（{res.size}）",
                             "reason": f"匹配兴趣「{tag['label']}」",
                             "tags": [tag["label"]], "authorization": "authorized"})
        out["from_local"].extend(hits[:per_tag])
        out["apple_links"].append({
            "tag": tag["label"], "url": _apple_link(tag["label"]),
            "why": "Apple Music 官方搜索页（**这是链接，不是 API 结果**：没有授权时系统不查目录）",
        })
    if len(out["from_local"]) > limit:
        # 被上限截掉的要**报出来**，不能悄悄消失（否则报告会写"超上限 0 条"，
        # 而实际上有 3 条被丢掉了 —— 2026-10-12 测试里就是这么发现的）
        out["truncated"] = [{"title": r["title"], "why": f"超出本周上限（{limit}）"}
                            for r in out["from_local"][limit:]]
        out["from_local"] = out["from_local"][:limit]
    # 扫到了多少、其中多少能认出艺人 —— 用来解释"为什么 0 条命中"，
    # 免得 0 条看起来像坏了（2026-10-12 实测：本地 169 个文件全是 `NN. 曲名` 的 OST，无艺人字段）
    out["scanned"] = len(local_rows)
    out["named_artist"] = sum(1 for r in local_rows if _split_artist(r.title)[0])
    out["catalog"] = apple_catalog_candidates(interests, client=catalog, limit=limit)
    return out


def video_candidates(svc, interests: InterestStore, *, per_tag: int = 4,
                     limit: int = VIDEO_CAP) -> dict:
    """动画/视频候选：本地已有的动画文件 + **待验证来源**（葡萄，未确认权限时只标记）。"""
    from .memory import _tokens
    out = {"from_local": [], "needs_review": [], "unavailable": []}
    tags = [t for t in interests.active() if t.get("kind") in ("anime", "game")]
    if not tags:
        return out
    try:
        lib = LocalLibraryProvider(_library_dirs(_data_dir(svc)))
        roots = list(lib.roots)
        rows = [r for r in lib.search("") if r.category in ("anime", "other")]
    except Exception:                                                 # noqa: BLE001
        roots, rows = [], []
    for tag in tags:
        tokens = _interest_tokens(tag.get("label") or "", tag.get("aliases") or [])
        # 动画的标题常常只在**文件夹名**里（"某番剧/S01/E01.mkv"），所以整条相对路径都看
        hits = [r for r in rows if tokens & _tokens(_haystack(r, roots))]
        for res in hits[:per_tag]:
            out["from_local"].append({
                "title": _strip_media_ext(pathlib.Path(str(res.id)).name), "artist": "",
                "source": "本地文件", "url": str(res.id),
                "availability": f"本地已有（{res.size}）",
                "reason": f"匹配兴趣「{tag['label']}」", "tags": [tag["label"]],
                "authorization": "authorized"})
    # 葡萄：**先确认你有没有访问权**才谈得上用它（参考文档要求）
    grape = None
    try:
        grape = svc.resources.get("sjtu_grape")
    except Exception:                                                 # noqa: BLE001
        grape = None
    if grape is not None:
        health = grape.health_check()
        out["needs_review"].append({
            "source": "sjtu_grape", "ok": bool(health.get("ok")),
            "detail": health.get("detail") or "",
            "why": ("待验证来源：它是**你的**账号能访问的资源库，但系统只在你把页面交给桥之后才看得到内容；"
                    "权限与版权未明确前，不给下载、只标记待你决定")})
    if len(out["from_local"]) > limit:
        out["truncated"] = [{"title": r["title"], "why": f"超出本周上限（{limit}）"}
                            for r in out["from_local"][limit:]]
        out["from_local"] = out["from_local"][:limit]
    return out


def _data_dir(svc) -> pathlib.Path | None:
    """服务对象带的数据目录；没有就用全局配置（测试里可注入，避免碰真实 personal/）。"""
    raw = getattr(svc, "data_dir", None)
    return pathlib.Path(raw) if raw else None


def _library_dirs(data_dir=None) -> list[str]:
    """**显式注册过**的媒体库目录（Prompt 5 的要求：不许全盘扫描）。"""
    import json
    base = pathlib.Path(data_dir) if data_dir else config.data_dir()
    try:
        raw = json.loads((base / "integrations.json").read_text(encoding="utf-8"))
        return [str(p) for p in (raw.get("library_dirs") or [])]
    except (OSError, ValueError):
        return []


def weekly(svc, *, week: str = "", music_cap: int = MUSIC_CAP, video_cap: int = VIDEO_CAP,
           write: bool = True, now: dt.datetime | None = None, catalog=None) -> dict:
    """生成一周的提案；默认把它**收进资料库（状态=待审阅）**，去重是自动的。"""
    moment = now or dt.datetime.now(TZ)
    stamp = week or f"{moment.date().isocalendar()[0]}-W{moment.date().isocalendar()[1]:02d}"
    interests = InterestStore(getattr(svc, "data_dir", None))
    seeded = interests.seed_if_empty()
    library = MediaLibrary(getattr(svc, "data_dir", None))

    music = music_candidates(svc, interests, limit=music_cap, catalog=catalog)
    video = video_candidates(svc, interests, limit=video_cap)
    added, duplicates, capped = [], [], []
    def _collect(rows, kind: str, cap: int):
        kept = 0
        seen_fp = library.fingerprints()
        for row in rows:
            from .media_library import fingerprint
            fp = fingerprint(row["title"], row.get("artist") or "")
            if kept >= cap:
                capped.append({"title": row["title"], "why": f"超出本周上限（{cap}）"})
                continue
            if fp in seen_fp:
                duplicates.append({"title": row["title"], "why": "资料库里已有同一首/同一作品"})
                continue
            seen_fp.add(fp)
            kept += 1
            if write:
                rec = library.add(title=row["title"], kind=kind, artist=row.get("artist") or "",
                                  source=row.get("source") or "", url=row.get("url") or "",
                                  reason=row.get("reason") or "", tags=row.get("tags"),
                                  availability=row.get("availability") or "",
                                  authorization=row.get("authorization") or "unknown",
                                  status="待审阅", discovered_at=moment.isoformat())
                added.append(rec)
                if rec.get("duplicate"):
                    duplicates.append({"title": row["title"], "why": "入库时发现重复"})
            else:
                added.append(dict(row, kind=kind, status="待审阅"))
        return kept

    music_rows = list(music["from_local"]) + list((music.get("catalog") or {}).get("items") or [])
    music_kept = _collect(music_rows, "music", music_cap)
    video_kept = _collect(video["from_local"], "anime", video_cap)
    capped.extend(music.get("truncated") or [])
    capped.extend(video.get("truncated") or [])
    data = {
        "week": stamp,
        "generated_at": moment.isoformat(),
        "interests": {"active": [t["label"] for t in interests.active()],
                      "muted": [t["label"] for t in interests.all() if t.get("status") == "muted"],
                      "seeded_now": [t["label"] for t in seeded]},
        "music": {**music, "kept": music_kept, "added": len([a for a in added if a.get("kind") == "music"])},
        "video": {**video, "kept": video_kept},
        "duplicates": duplicates, "capped": capped,
        "library": library.stats(),
        "writes_performed": bool(write),
        "authorization": {
            "apple_music": "未授权：只给官方搜索链接，不查目录、不建歌单（第 5 步等你的授权）",
            "downloads": "本阶段不下载任何东西；来源与版权不明确的只标记待审阅",
            "local_files": "本地已有的文件只登记路径，不做拷贝/移动",
        },
    }
    catalog_items = (music.get("catalog") or {}).get("items") or []
    because = [f"兴趣标签 {len(data['interests']['active'])} 个（已关 {len(data['interests']['muted'])} 个）",
               f"本地音乐候选 {len(music['from_local'])} 条、Apple Music 目录搜到 "
               f"{len(catalog_items)} 条 → 收入 {music_kept} 条",
               f"动画/视频候选 {len(video['from_local'])} 条 → 收入 {video_kept} 条",
               f"去重跳过 {len(duplicates)} 条，超上限 {len(capped)} 条"]
    unknowns = []
    if not _library_dirs(_data_dir(svc)):
        unknowns.append("本地媒体库没有注册目录：音乐/动画候选只能给 Apple Music 链接")
    if music["apple_links"]:
        unknowns.append("Apple Music 未授权：只能给搜索链接，不能确认曲目是否存在")
    if not music["from_local"] and music.get("scanned"):
        extra = ("；这些文件的名字里**没有艺人字段**（形如 `01. 曲名` 的 OST 音轨）"
                 if not music.get("named_artist") else "")
        unknowns.append(
            f"本地扫到 {music['scanned']} 个音乐文件，但没有任何文件名或所在目录命中当前标签{extra}"
            "。想让它命中，就加一个带**具体艺人/作品名**的标签，"
            "例如 `python run.py interests add \"辉夜大小姐\" --kind artist`"
            "（不是系统没找，是标签太宽泛：宽泛风格词本来就无法从文件名里认出来）")
    return {"schema": "uos.weekly_interest.v1", "data": data, "why": because,
            "unknowns": unknowns}


def render(result: dict) -> str:
    d = result["data"]
    lines = [f"# 每周兴趣推荐（{d['week']}）",
             f"- 生成于 {d['generated_at'][:16]}　"
             f"兴趣标签：在用的 {len(d['interests']['active'])} 个"
             + (f"（已关 {len(d['interests']['muted'])} 个）" if d["interests"]["muted"] else ""),
             ""]
    if d["interests"]["seeded_now"]:
        lines += [f"- 这是第一次运行，已写入参考文档给的初始标签："
                  f"{'、'.join(d['interests']['seeded_now'])}（你可以随时改/关/删）", ""]
    lines += ["## 音乐提案（每周上限 %d）" % MUSIC_CAP]
    if d["music"]["from_local"]:
        for row in d["music"]["from_local"]:
            lines.append(f"- **{row['title']}**"
                         + (f" — {row['artist']}" if row.get("artist") else "")
                         + f"　[{row['source']}（{row['availability']}）]　{row['reason']}")
    else:
        lines.append("- （本地没有匹配到音乐文件）")
    catalog = (d["music"].get("catalog") or {})
    if catalog.get("items"):
        lines += ["", "### Apple Music 目录里的真实曲目（官方搜索，不是模型编的）"]
        for row in catalog["items"]:
            lines.append(f"- **{row['title']}**"
                         + (f" — {row['artist']}" if row.get("artist") else "")
                         + f"　[{row['reason']}]"
                         + (f"　{row['url']}" if row.get("url") else ""))
    for why in catalog.get("unavailable") or []:
        lines.append(f"- ⚠️ {why}")
    if d["music"]["apple_links"]:
        lines += ["", "Apple Music 官方搜索页（**链接，不是 API 结果** —— 未授权时系统不查目录）："]
        for row in d["music"]["apple_links"]:
            lines.append(f"- {row['tag']}：{row['url']}")
    lines += ["", "## 动画 / 视频"]
    if d["video"]["from_local"]:
        for row in d["video"]["from_local"]:
            lines.append(f"- {row['title']}　[{row['availability']}]　{row['reason']}")
    else:
        lines.append("- （本地没有匹配到动画文件）")
    for row in d["video"].get("needs_review") or []:
        lines.append(f"- ⚠️ {row['source']}：{row['why']}"
                     + (f"（现在：{row['detail']}）" if row.get("detail") else ""))
    if d["duplicates"] or d["capped"]:
        lines += ["", "## 去重与上限（第 7 步）"]
        lines += [f"- 去重跳过：{x['title']}（{x['why']}）" for x in d["duplicates"][:6]]
        lines += [f"- 超出上限：{x['title']}（{x['why']}）" for x in d["capped"][:6]]
        if not d["duplicates"] and not d["capped"]:
            lines.append("- 本周没有重复、也没超上限")
    lib = d["library"]
    lines += ["", "## 资料库",
              f"- 共 {lib['count']} 条（" + "、".join(f"{k} {v}" for k, v in lib["by_status"].items())
              + f"）　重复组 {lib['duplicates']}",
              "- 反馈入口：`python run.py library status <id> --status 已收藏|已完成|已忽略`"]
    lines += ["", "## 为什么这样推荐"] + [f"- {w}" for w in result["why"]]
    lines += ["", "## 授权与边界"]
    for key, text in d["authorization"].items():
        lines.append(f"- {key}：{text}")
    if result["unknowns"]:
        lines += ["", "## 不知道的事"] + [f"- {u}" for u in result["unknowns"]]
    return "\n".join(lines)
