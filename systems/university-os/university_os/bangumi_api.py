"""Bangumi 官方 API（v0）—— 给动画需求补齐"共几集 / 什么时候播 / 评分多少"。

为什么需要它：现在的需求清单只知道"缺 Example Series"，但**不知道它一共 13 集**，
于是"下完了没有"根本没法判断。有了集数，验收才有依据。

三条纪律（都是这轮实测得出的）：

* **必须带 User-Agent**：bgm.tv 会对空 UA 直接 403（公开接口也一样）；
* **只读**：本项目不写你的 Bangumi 账号（收藏状态仍用你导出的那份文件）；
* 查不到就写"查不到"，**不猜**（宁可在清单里留一条 UNKNOWN）。
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request

API = "https://api.bgm.tv"
UA = "University-OS/1.0 (personal use; +https://bgm.tv)"
TIMEOUT = 20


def _request(path: str, *, params=None, body=None, method: str = "GET",
             transport=None) -> dict:
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    if transport is not None:
        return transport(method, url, {"User-Agent": UA,
                                       "Content-Type": "application/json",
                                       "Accept": "application/json"}, data, TIMEOUT)
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("User-Agent", UA)              # 少这个会被 403
    req.add_header("Accept", "application/json")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8", "replace") or "{}")
    except urllib.error.HTTPError as exc:
        raw = ""
        try:
            raw = exc.read().decode("utf-8", "replace")
        except Exception:                                           # noqa: BLE001
            raw = ""
        return exc.code, {"error": raw[:200]}
    except Exception as exc:                                        # noqa: BLE001
        return 0, {"error": f"{type(exc).__name__}: {exc}"}


def _reason(status: int, payload: dict) -> str:
    if status == 0:
        return "连不上 bgm.tv（网络/代理）：" + str(payload.get("error") or "")
    if status == 403:
        return "403：被拒（多半是 User-Agent 被判为脚本，或触发了限流）"
    if status == 404:
        return "404：没有这个条目"
    if status == 429:
        return "429：请求太频繁，等一会儿"
    return f"HTTP {status}" + (f"：{str(payload.get('error') or '')[:120]}" if payload else "")


def subject(bgm_id: int, *, transport=None) -> dict:
    """取条目：名字 / 首播日 / 集数 / 评分 / 简介（只取用得上的字段）。"""
    status, payload = _request(f"/v0/subjects/{int(bgm_id)}", transport=transport)
    if not (200 <= status < 300) or not isinstance(payload, dict):
        return {"ok": False, "status": status, "reason": _reason(status, payload or {})}
    rating = payload.get("rating") or {}
    return {"ok": True, "id": payload.get("id"), "name": payload.get("name"),
            "name_cn": payload.get("name_cn"),
            "air_date": payload.get("date"),
            "platform": payload.get("platform"),
            "eps": payload.get("total_episodes") or payload.get("eps") or 0,
            "score": rating.get("score"), "rank": rating.get("rank"),
            "url": f"{API}/v0/subjects/{bgm_id}"}


def episodes(bgm_id: int, *, type_: int = 0, limit: int = 200, transport=None) -> dict:
    """取剧集列表（默认正片）。用来回答"一共多少集、下全了没有"。"""
    rows, offset = [], 0
    while len(rows) < limit:
        status, payload = _request("/v0/episodes", params={
            "subject_id": int(bgm_id), "type": int(type_), "limit": 100, "offset": offset},
            transport=transport)
        if not (200 <= status < 300) or not isinstance(payload, dict):
            if rows:
                break
            return {"ok": False, "status": status, "reason": _reason(status, payload or {})}
        batch = payload.get("data") or []
        rows.extend({"id": r.get("id"), "sort": r.get("sort"),
                     "name": r.get("name"), "name_cn": r.get("name_cn"),
                     "airdate": r.get("airdate")} for r in batch)
        total = payload.get("total")
        offset += 100
        if not batch or (total is not None and offset >= int(total)):
            break
        time.sleep(0.2)                    # 别把公开接口打疼
    return {"ok": True, "count": len(rows), "items": rows[:limit]}


def search(keyword: str, *, limit: int = 5, transport=None) -> dict:
    """按名字搜动画条目（公开接口，不需要登录）。"""
    body = {"keyword": keyword, "filter": {"type": [2]}}       # 2 = 动画
    status, payload = _request("/v0/search/subjects", body=body, method="POST",
                               params={"limit": int(limit)}, transport=transport)
    if not (200 <= status < 300) or not isinstance(payload, dict):
        return {"ok": False, "status": status, "reason": _reason(status, payload or {})}
    rows = payload.get("data") or []
    return {"ok": True, "items": [{"id": r.get("id"),
                                   "name": r.get("name"), "name_cn": r.get("name_cn"),
                                   "air_date": r.get("date"),
                                   "score": (r.get("rating") or {}).get("score")}
                                  for r in rows]}


def enrich_demand(data_dir=None, *, limit: int = 20, transport=None) -> dict:
    """把需求清单里的作品补上"共几集 / 首播日 / 评分"，写回 `yici` 的条目里。

    先查 Bangumi 的本地记录（你有导出），再退回名字搜索 —— **不猜**：
    匹配不到就如实留 UNKNOWN。
    """
    from . import bangumi as bgm
    from . import yici

    store = yici.YiCiStore(data_dir)
    local = bgm.BangumiStore(data_dir)
    enriched, unknown = [], []
    seen: dict[str, dict] = {}
    for item in yici.anime_demand(data_dir)["items"][:limit]:
        title = item["title"]
        hit = local.find(title)                     # 你自己标注过的那条最权威
        bgm_id = int((hit or {}).get("subject_id") or 0)
        found = {}
        if bgm_id:
            found = subject(bgm_id, transport=transport)
        if not found.get("ok"):
            searched = search(title, transport=transport)
            if searched.get("ok") and searched["items"]:
                found = subject(searched["items"][0]["id"], transport=transport)
        if not found.get("ok"):
            unknown.append({"title": title, "why": found.get("reason") or "没找到条目"})
            continue
        seen[title] = found
        for row in store.by_kind("anime"):
            if row.get("title") == title or title in str(row.get("title") or ""):
                row.update({"bangumi_id": found["id"], "eps": found["eps"],
                            "air_date": found["air_date"], "score": found["score"],
                            "enriched_at": __import__("datetime").datetime.now(
                                __import__("datetime").timezone(
                                    __import__("datetime").timedelta(hours=8))).isoformat()})
                store.put(row)
        enriched.append({"title": title, "bangumi_id": found["id"], "eps": found["eps"],
                         "air_date": found["air_date"], "score": found["score"]})
    return {"ok": True, "enriched": enriched, "unknown": unknown,
            "counts": {"补上": len(enriched), "没查到": len(unknown)}}
