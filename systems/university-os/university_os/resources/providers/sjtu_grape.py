"""SJTUGrapeProvider —— 交大葡萄（pt.sjtu.edu.cn，NexusPHP）的**只读**资源来源。

工作方式（构建指令的 Option A）：

    你的浏览器（已登录）→ 扩展抓页面 → LocalBridge → 本 Provider 解析

**它不做什么**（每一条都有测试盯着）：
  * 不接收、不保存、不使用用户名/密码（构造函数里带 `password` 会直接报错）；
  * 不自己发网络请求（没有会话、没有 cookie；请求由你的浏览器发）；
  * 不下载任何东西 —— `get_download_options()` 只返回选项与门槛；
  * 拿不到新鲜抓取时**不猜不编**，抛 `ProviderUnavailable` 并告诉你该打开哪个页面。

解析规则是**容错式**的：以 `details.php?id=` 为锚点切段，
再按 NexusPHP 的标准列序（分类 · 标题 · 评论 · 存活时间 · 大小 · 种子 · 下载 · 完成）取字段。
这些字段解析属于 [INFERRED] 级别 —— 真机校验要在有会话抓取时做（见 research doc §8）。
"""
from __future__ import annotations

import re

from ..bridge import LocalBridge
from ..provider import ProviderUnavailable, ResourceProvider
from ..schema import Resource, category_from_hint

BASE_URL = "https://pt.sjtu.edu.cn"

# 站内分类 id → 我们的粗类别（[OBSERVED]：catNNN 出现在 torrents.php 的筛选参数与分类图标里）
CATEGORY_HINTS = {
    "401": "anime", "402": "anime", "403": "anime", "406": "anime", "407": "anime",
    "434": "software", "435": "course",
}

# 站内中文标签 → 我们的字段名
LABEL_MAP = {
    "大小": "size", "类型": "site_category", "编码": "codec", "视频编码": "codec",
    "音频编码": "audio", "音频": "audio", "字幕": "subtitle", "分辨率": "resolution",
    "画质": "resolution", "媒介": "medium", "制作组": "group", "简介": "description",
}

SIZE_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:[KMGPT]i?B)", re.I)
DATE_RE = re.compile(r"20\d{2}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2})?")
INT_RE = re.compile(r"(?<![\w.])(\d{1,7})(?![\w.])")
BOOK_EXT_RE = re.compile(r"\.(?:pdf|epub|mobi|azw3|djvu|txt)\b", re.I)


def refine_category(category: str, title: str) -> str:
    """站内分类是粗的（"学习"既可能是课程也可能是电子书）——标题有明确格式时再细分一层。"""
    if category == "course" and BOOK_EXT_RE.search(title or ""):
        return "book"
    return category


def strip_tags(html: str) -> str:
    t = re.sub(r"(?s)<script.*?</script>", " ", html or "")
    t = re.sub(r"(?s)<style.*?</style>", " ", t)
    t = re.sub(r"(?s)<[^>]+>", " ", t)
    t = t.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    return re.sub(r"\s+", " ", t).strip()


class SJTUGrapeProvider(ResourceProvider):
    id = "sjtu_grape"
    title = "交大葡萄（pt.sjtu.edu.cn）"
    kind = "tracker"

    def __init__(self, bridge: LocalBridge | None = None, *, config: dict | None = None,
                 base_url: str = BASE_URL):
        cfg = dict(config or {})
        for forbidden in ("password", "passwd", "pass", "credential", "token", "cookie",
                          "passkey"):
            if forbidden in cfg:
                raise ValueError(
                    f"SJTUGrapeProvider 不接受凭据字段「{forbidden}」："
                    "登录态由**你的浏览器**持有，Provider 只读桥送来的页面。")
        self.bridge = bridge or LocalBridge()
        self.base_url = str(cfg.get("base_url") or base_url).rstrip("/")

    # ---------------------------------------------------------------- 六个方法
    def search(self, query: str, filters: dict | None = None) -> list[Resource]:
        filters = dict(filters or {})
        url = self.search_url(query, filters)
        capture = self.bridge.find(kind="torrents", url_contains="torrents.php")
        if capture is None:
            raise ProviderUnavailable(self._need_capture(url, "种子列表"))
        resources = self.parse_torrent_list(capture.get("html") or "")
        if query:
            needle = str(query).lower()
            resources = [r for r in resources
                         if needle in r.title.lower()
                         or needle in str(r.extra.get("site_category") or "").lower()]
        cat = str(filters.get("category") or "")
        if cat:
            resources = [r for r in resources if r.category == cat]
        return resources

    def get_resource(self, resource_id: str) -> Resource | None:
        rid = self._normalize_id(resource_id)
        capture = (self.bridge.find(kind="details", url_contains=f"id={rid}")
                   or self.bridge.find(kind="torrents", url_contains="torrents.php"))
        if capture is None:
            return None
        if capture.get("kind") == "details":
            return self.parse_detail(capture.get("html") or "", rid)
        for resource in self.parse_torrent_list(capture.get("html") or ""):
            if resource.id == rid:
                return resource
        return None

    def get_metadata(self, resource_id: str) -> dict:
        rid = self._normalize_id(resource_id)
        capture = self.bridge.find(kind="details", url_contains=f"id={rid}", fresh=False,
                                   max_age_minutes=24 * 60)
        if capture is None:
            raise ProviderUnavailable(
                self._need_capture(f"{self.base_url}/details.php?id={rid}", "种子详情页"))
        detail = self.parse_detail(capture.get("html") or "", rid)
        return {"resource": (detail.to_dict() if detail else None),
                "captured_at": capture.get("captured_at"),
                "source": "bridge-capture",
                "fields_basis": "NexusPHP 标准表结构 + 中文标签映射（[INFERRED]，需真机抓取校验）"}

    def get_account_status(self) -> dict:
        capture = self.bridge.find(kind="usercp", url_contains="usercp")
        if capture is None:
            return {"ok": False, "need_capture": f"{self.base_url}/usercp.php",
                    "detail": "还没有 usercp 页面的抓取 —— 在浏览器里打开它，让扩展交进来。",
                    "note": "Provider 不会自己去登录；账号状态只能来自你自己浏览器的页面。"}
        return {"ok": True, "captured_at": capture.get("captured_at"),
                "account": self.parse_account(capture.get("html") or ""),
                "source": "bridge-capture",
                "caveat": "数值来自页面文本解析，可能因站点改版而缺项；缺项就留空，不猜。"}

    def get_download_options(self, resource_id: str) -> dict:
        """**只返回选项与门槛，绝不执行下载。**"""
        rid = self._normalize_id(resource_id)
        resource = self.get_resource(rid)
        return {
            "resource_id": rid,
            "resource_url": f"{self.base_url}/details.php?id={rid}",
            "options": [
                {"kind": "open_in_browser", "url": f"{self.base_url}/details.php?id={rid}",
                 "note": "最稳的一条：你自己点开，用你浏览器的登录态下载。",
                 "executed": False, "authorization": "requires_user_confirmation"},
                {"kind": "torrent_file", "url": f"{self.base_url}/download.php?id={rid}",
                 "note": "直接取 .torrent（由你的浏览器发起）；本 Provider 不会代取。",
                 "executed": False, "authorization": "requires_user_confirmation"},
            ],
            "gates": {
                "newcomer_test": "已由你本人完成（2026-10-12 [OBSERVED]）；"
                                 "未完成时 download.php 会 302 到 newcomertest.php",
                "client_whitelist": "tracker 实测放行 qBittorrent 5.2.3 / Transmission / uTorrent；"
                                    "拒绝 Deluge、Vuze、BitTorrent、aria2/Motrix、迅雷、uTorrent Web。"
                                    "站内 FAQ 的清单已过时，**tracker 才是执法层**。",
                "dht": "站规明文要求关闭 DHT（并视为 PeX 欺诈）；本机 qBittorrent 已关 DHT/PeX/LSD。",
                "concurrent_downloads": "User 等级同时最多 2 个下载线程（站规原文）。",
                "ratio_risk": "下载会进入分享率计算（降级红线见站规）；"
                              "语言类与专业课类学习资料 Free 永久 —— 不计下载量。",
            },
            "download_available": bool(resource.download_available) if resource else False,
            "authorization_status": "requires_user_confirmation",
            "copyright_status": (resource.copyright_status if resource else "unknown"),
            "auto_download": False,
            "note": "「Free」只表示不计你的下载量，**不等于版权许可**；是否下载与用途由你确认。",
        }

    def health_check(self) -> dict:
        fresh = self.bridge.find(kind="torrents", url_contains="torrents.php")
        return {
            "ok": fresh is not None,
            "mode": "bridge-captures（不持有凭据、不自己发请求）",
            "captures": len(self.bridge.all(limit=50)),
            "fresh_torrents_capture": bool(fresh),
            "detail": ("有新鲜抓取，可解析" if fresh else
                       "没有新鲜的种子列表抓取 —— 在浏览器里打开 "
                       f"{self.base_url}/torrents.php?search=关键词 让扩展交进来"),
        }

    # ---------------------------------------------------------------- URL
    def search_url(self, query: str, filters: dict | None = None) -> str:
        from urllib.parse import quote
        filters = dict(filters or {})
        parts = [f"search={quote(str(query or ''))}"]
        for key, value in (filters.get("params") or {}).items():
            parts.append(f"{key}={value}")
        for cid in (filters.get("cat_ids") or []):
            parts.append(f"cat{cid}=1")
        return f"{self.base_url}/torrents.php?" + "&".join(parts)

    # ---------------------------------------------------------------- 解析
    def parse_torrent_list(self, html: str) -> list[Resource]:
        """以 `details.php?id=` 为锚点切段解析。

        为什么不用 `<tr>` 切：NexusPHP 的标题单元格里嵌了一张 `<table class="torrentname">`，
        按 `<tr>` 切会把一行劈成两半，导致这一行的"分类"单元格落到上一段里
        （fixture 测试正是这样抓到"动画分类识别不出来"的）。
        所以：分类往链接**前**找最近的 `catNNN`；其余列取链接之后、跳过嵌套表的那几个 `<td>`。
        """
        out: list[Resource] = []
        text_html = html or ""
        links = list(re.finditer(r"details\.php\?id=(\d+)", text_html))
        for index, match in enumerate(links):
            rid = match.group(1)
            start = match.start()
            end = links[index + 1].start() if index + 1 < len(links) else len(text_html)
            seg = text_html[start:end]
            title = self._title_of(seg)
            if not title:
                continue
            back = text_html[max(0, start - 700):start]
            cat_ids = re.findall(r"cat(\d{2,3})(?:=1|\.gif)", back)
            alt = re.findall(r'alt="([^"]{1,16})"', back)
            tail = seg
            nested = re.search(r'(?is)<table[^>]*class="torrentname".*?</table>', tail)
            tail = (tail[nested.end():] if nested
                    else re.sub(r"(?is)^[^>]*>.*?</a>", "", tail, count=1))
            cells = [strip_tags(c) for c in re.findall(r"(?is)<td[^>]*>(.*?)</td>", tail)]
            text = strip_tags(seg)
            size_idx = next((i for i, c in enumerate(cells) if SIZE_RE.search(c or "")), -1)
            size_m = SIZE_RE.search(cells[size_idx]) if size_idx >= 0 else SIZE_RE.search(text)
            date_m = DATE_RE.search(text)
            seeders, leechers = self._swarm(cells, size_idx, text)
            category = next((CATEGORY_HINTS[c] for c in cat_ids if c in CATEGORY_HINTS), "")
            site_cat = alt[-1] if alt else ""
            resource = Resource(
                id=rid, provider=self.id, title=title,
                category=(refine_category(category, title) if category
                          else category_from_hint(f"{title} {site_cat}")),
                size=size_m.group(0) if size_m else "",
                seeders=seeders, leechers=leechers,
                published_at=date_m.group(0) if date_m else "",
                resource_url=f"{self.base_url}/details.php?id={rid}",
                download_available="download.php?id=" in seg,
                extra={"cat_ids": cat_ids, "site_category": site_cat,
                       "parsed_from": "list-row", "cells": len(cells)},
            )
            if not any(r.id == resource.id for r in out):
                out.append(resource)
        return out

    def _swarm(self, cells: list[str], size_idx: int, text: str) -> tuple[int, int]:
        """种子/下载数：优先取"大小"单元格之后的两个纯数字单元格；否则退回文本启发式。"""
        def as_int(value: str) -> int | None:
            v = (value or "").strip().replace(",", "")
            return int(v) if v.isdigit() else None

        if size_idx >= 0:
            nums = [n for n in (as_int(c) for c in cells[size_idx + 1:]) if n is not None]
            if nums:
                return nums[0], (nums[1] if len(nums) > 1 else 0)
        cleaned = DATE_RE.sub(" ", text)          # 日期里的数字先拿掉，别让它当种子数
        nums = [int(m.group(1)) for m in INT_RE.finditer(cleaned)]
        if len(nums) >= 3:
            return nums[-3], nums[-2]             # 标准列序里"完成数"在最后
        return (nums[0] if nums else 0), (nums[1] if len(nums) > 1 else 0)

    def parse_detail(self, html: str, resource_id: str) -> Resource | None:
        title = ""
        m = re.search(r"(?is)<h1[^>]*>(.*?)</h1>", html or "")
        if m:
            title = strip_tags(m.group(1))
        if not title:
            m = re.search(r"(?is)details\.php\?id=\d+[^>]*>(.{0,160}?)</a>", html or "")
            title = strip_tags(m.group(1)) if m else ""
        if not title:
            return None
        fields = self._info_table(html)
        text = strip_tags(html)
        size_m = SIZE_RE.search(text)
        site_cat = fields.get("site_category") or ""
        return Resource(
            id=self._normalize_id(resource_id), provider=self.id, title=title,
            category=(refine_category(CATEGORY_HINTS.get("435", ""), title)
                      if site_cat in ("学习", "电子书") else category_from_hint(f"{title} {site_cat}")),
            size=(fields.get("size") or (size_m.group(0) if size_m else "")),
            quality=fields.get("resolution") or "",
            codec=fields.get("codec") or "",
            audio=fields.get("audio") or "",
            subtitle=fields.get("subtitle") or "",
            published_at=(DATE_RE.search(text).group(0) if DATE_RE.search(text) else ""),
            resource_url=f"{self.base_url}/details.php?id={self._normalize_id(resource_id)}",
            download_available="download.php?id=" in (html or ""),
            extra={"fields": fields, "parsed_from": "detail-page"},
        )

    def parse_account(self, html: str) -> dict:
        """从 usercp 页抽账号状态。抽不到就留空 —— **不猜**。"""
        pairs = self._label_value_pairs(html)
        wanted = ("分享率", "上传量", "下载量", "魔力值", "邀请", "等级", "加入日期",
                  "Ratio", "Uploaded", "Downloaded", "Bonus", "Invites", "Class")
        out = {k: v for k, v in pairs.items()
               if any(w.lower() in k.lower() for w in wanted)}
        out["_raw_pair_count"] = len(pairs)
        if not out or len(out) == 1:
            out["_note"] = "页面上没解析到账号字段（站点可能改版）—— 留空，不猜。"
        return out

    # ---------------------------------------------------------------- 小工具
    def _title_of(self, seg: str) -> str:
        m = re.match(r"(?is)[^>]*>(.{1,200}?)</a>", seg)
        if m:
            text = strip_tags(m.group(1))
            if text:
                return text
        m = re.search(r'(?is)title="([^"]{4,200})"', seg)
        return strip_tags(m.group(1)) if m else ""

    def _info_table(self, html: str) -> dict:
        """「标签单元格 + 数值单元格」→ 我们的字段名（中文标签走 LABEL_MAP）。"""
        raw: dict[str, str] = {}
        pattern = (r"(?is)<td[^>]*>\s*([^<]{1,20}?)\s*[:：]?\s*</td>\s*"
                   r"<td[^>]*>(.*?)</td>")
        for label, value in re.findall(pattern, html or ""):
            key = strip_tags(label).strip(" :：")
            val = strip_tags(value)[:200]
            if key and val and key not in raw:
                raw[key] = val
        return {LABEL_MAP.get(k, k): v for k, v in raw.items()}

    def _label_value_pairs(self, html: str) -> dict:
        """账号页优先按"标签格 + 数值格"取（NexusPHP 的表没有冒号）；再退回 `标签：值` 文本。"""
        pairs = self._info_table(html)
        for key, value in re.findall(r"([\u4e00-\u9fffA-Za-z ]{2,12})\s*[:：]\s*(\S{1,24})",
                                     strip_tags(html)):
            pairs.setdefault(key.strip(), value.strip())
        return pairs

    def _normalize_id(self, resource_id: str) -> str:
        m = re.search(r"(\d{3,})", str(resource_id or ""))
        return m.group(1) if m else str(resource_id)

    def _need_capture(self, url: str, what: str) -> str:
        return (f"缺少新鲜的{what}抓取 —— 请在你的浏览器里打开：{url}"
                f"，让扩展把页面交给桥（默认只认 {self.bridge.fresh_minutes} 分钟内的抓取）。"
                f"本 Provider 不会自己去登录，也不会替你发请求。")
