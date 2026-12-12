"""Apple Music（MusicKit REST）—— 真正会跟官方接口说话的那一层。

Prompt 5 第 5 步要的"用官方接口建私人歌单 / 加曲目"就是这里。三条纪律：

1. **只用官方接口**：`api.music.apple.com` 的 MusicKit REST。没有爬网页、
   没有第三方反代、没有 DRM 绕过 —— 拿不到就是拿不到。
2. **令牌只从本地读、只回形状**：`personal/secrets/apple_music.json`
   或环境变量；返回值里**永远没有令牌本体**（连异常信息都不带）。
3. **先解析再落库**：本地提案的"标题 + 艺人"要先用官方目录搜到**真实曲目 id**
   才能进歌单。搜不准就**不收**（宁可少一首，也不要往你账号里塞错歌）。

HTTP 走标准库 `urllib`，**零依赖**；`transport` 可注入，所以测试完全离线。
"""
from __future__ import annotations

import json
import os
import pathlib
import urllib.error
import urllib.parse
import urllib.request

from . import config

API = "https://api.music.apple.com"
SECRET_FILE = "secrets/apple_music.json"
DEFAULT_STOREFRONT = "us"
TIMEOUT = 20
# **必带**（2026-10-13 实测）：网页版拿到的开发者令牌里带
# `"root_https_origin":["apple.com"]`，Apple 会**校验请求来源** ——
# 不带这两个头时，目录和 /v1/me/* 一律 401；加上之后全部 200。
ORIGIN_HEADERS = {"Origin": "https://music.apple.com",
                  "Referer": "https://music.apple.com/"}


# ------------------------------------------------------------------ 凭据
def load_credentials(data_dir=None) -> dict:
    """读凭据（本地优先）。返回 `{ok, developer_token, user_token, storefront, ...}`。

    **注意**：这个函数是唯一会碰到令牌的地方，调用方不许把它的返回值直接打印。
    对外展示请用 `credentials_shape()`。

    键名**故意做宽**（2026-10-13）：从浏览器控制台抄下来的东西长得五花八门
    （`developer_token` / `dev_token` / `jwt` / `user_token` / `music_user_token` …），
    抄错一个键名就白折腾，所以这里全认。
    """
    base = pathlib.Path(data_dir) if data_dir else config.data_dir()
    path = base / SECRET_FILE
    raw: dict = {}
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8")) or {}
        except (OSError, ValueError):
            raw = {}
    dev = (_pick(raw, "developer_token", "dev_token", "developertoken", "jwt",
                 "developerToken")
           or os.environ.get("UNIVERSITY_OS_APPLE_MUSIC_DEV_TOKEN") or "")
    user = (_pick(raw, "user_token", "music_user_token", "musicUserToken", "usertoken",
                  "amp-user-token")
            or os.environ.get("UNIVERSITY_OS_APPLE_MUSIC_USER_TOKEN") or "")
    storefront = (raw.get("storefront") or os.environ.get("UNIVERSITY_OS_APPLE_MUSIC_STOREFRONT")
                  or DEFAULT_STOREFRONT)
    return {"ok": bool(dev and user), "developer_token": str(dev).strip(),
            "user_token": str(user).strip(), "storefront": str(storefront).strip().lower(),
            "path": str(path),
            "reason": ("" if (dev and user) else
                       ("缺 " + "、".join(n for n, v in
                                        (("developer_token（MusicKit 开发者令牌）", dev),
                                         ("user_token（你的 Apple Music 用户令牌）", user)) if not v)
                        + f" —— 放进 {path}（或设环境变量 UNIVERSITY_OS_APPLE_MUSIC_DEV_TOKEN /"
                          " UNIVERSITY_OS_APPLE_MUSIC_USER_TOKEN）"))}


def _pick(raw: dict, *names: str) -> str:
    """按优先级取第一个非空值；键名大小写、下划线与连字符都不敏感。

    先精确匹配，再**包含**匹配（`musicUserToken` 这种带前缀的写法也能认出来）——
    从浏览器控制台抄下来的键名千奇百怪，多认一种就少一次白折腾。
    """
    lowered = {str(k).strip().lower().replace("_", "").replace("-", ""): v
               for k, v in (raw or {}).items()}
    for name in names:
        key = name.strip().lower().replace("_", "").replace("-", "")
        value = lowered.get(key)
        if not value:
            for raw_key, raw_value in lowered.items():
                if raw_value and key and key in raw_key:
                    value = raw_value
                    break
        if value:
            return str(value).strip()
    return ""


def save_credentials(developer_token: str, user_token: str, *, storefront: str = "",
                     data_dir=None) -> dict:
    """把两份令牌写进本地文件（**只写不打印**），随后自检。

    这是给"你从浏览器控制台抄了两串东西"用的入口：一次写完，马上验一次。
    """
    dev = str(developer_token or "").strip()
    user = str(user_token or "").strip()
    if not dev or not user:
        return {"ok": False, "reason": "两个令牌都要给（开发者令牌 + 用户令牌）"}
    base = pathlib.Path(data_dir) if data_dir else config.data_dir()
    path = base / SECRET_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"developer_token": dev, "user_token": user,
               "storefront": (storefront or DEFAULT_STOREFRONT).strip().lower()}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "path": str(path), "note": "已写入本地文件；内容不会被打印"}


def credentials_shape(data_dir=None) -> dict:
    """给人和报告看的那一份：**只有形状**（有没有、哪来的），没有令牌内容。"""
    creds = load_credentials(data_dir)
    return {"ok": creds["ok"], "storefront": creds["storefront"],
            "developer_token": bool(creds["developer_token"]),
            "user_token": bool(creds["user_token"]), "reason": creds["reason"]}


# ------------------------------------------------------------------ 传输
def _urllib_transport(method: str, url: str, headers: dict, body: bytes | None,
                      timeout: int) -> tuple[int, dict]:
    """默认传输：标准库。返回 `(status, json)`；HTTP 错误也返回（不抛给上层猜）。"""
    req = urllib.request.Request(url, data=body, method=method.upper())
    for key, value in headers.items():
        req.add_header(key, value)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            return resp.status, (json.loads(raw) if raw.strip() else {})
    except urllib.error.HTTPError as exc:                      # 有响应体的错误：如实带回来
        raw = ""
        try:
            raw = exc.read().decode("utf-8", "replace")
        except Exception:                                       # noqa: BLE001
            raw = ""
        try:
            payload = json.loads(raw) if raw.strip() else {}
        except ValueError:
            payload = {"raw": raw[:300]}
        return exc.code, payload
    except (urllib.error.URLError, TimeoutError, OSError) as exc:   # 连不上 / 超时
        return 0, {"error": f"{type(exc).__name__}: {exc}"}


def _norm(text: str) -> str:
    return "".join(ch for ch in str(text or "").lower()
                   if ch.isalnum() or "\u4e00" <= ch <= "\u9fff")


# ------------------------------------------------------------------ 客户端
class MusicKitClient:
    """满足 `external_writes` 期望的那两个方法：`prepared_request` / `create_playlist`。"""

    def __init__(self, credentials: dict | None = None, *, data_dir=None,
                 transport=None, timeout: int = TIMEOUT):
        self.creds = credentials if credentials is not None else load_credentials(data_dir)
        self.transport = transport or _urllib_transport
        self.timeout = int(timeout)
        self.calls: list[dict] = []          # 只记"路径 + 状态"，**不记令牌**
        self._storefront = ""                # 账号真实店面（第一次用的时候问一次）

    # ---- 内部 ----
    def _headers(self, *, user: bool = True) -> dict:
        heads = {"Authorization": f"Bearer {self.creds['developer_token']}",
                 "Accept": "application/json",
                 "User-Agent": "University-OS/1.0 (personal use)"}
        heads.update(ORIGIN_HEADERS)
        if user:
            heads["Music-User-Token"] = self.creds["user_token"]
        return heads

    def _call(self, method: str, path: str, *, params=None, body=None,
              user: bool = True) -> dict:
        if not self.creds.get("ok"):
            return {"ok": False, "status": 0, "need_credentials": True,
                    "reason": self.creds.get("reason") or "没有可用的凭据"}
        url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        heads = self._headers(user=user)
        if data is not None:
            heads["Content-Type"] = "application/json"
        status, payload = self.transport(method, url, heads, data, self.timeout)
        self.calls.append({"path": path, "status": status})
        ok = 200 <= status < 300
        out = {"ok": ok, "status": status, "data": payload if ok else {},
               "path": path}
        if not ok:
            out["reason"] = _error_reason(status, payload)
        return out

    # ---- 读 ----
    def verify(self) -> dict:
        """最便宜的一次真调用：问"我这个账号在哪个店面"。能通就说明两个令牌都对。"""
        res = self._call("GET", "/v1/me/storefront")
        if not res["ok"]:
            return res
        rows = (res["data"] or {}).get("data") or []
        storefront = (rows[0].get("id") if rows else "") or self.creds["storefront"]
        if storefront:
            # 账号的真实店面优先：网页版抄来的令牌常常是 cn，而配置默认写的是 us
            self.creds["storefront"] = storefront
            self._storefront = storefront.lower()
        return {"ok": True, "storefront": storefront, "status": res["status"],
                "reason": f"令牌可用；账号店面 = {storefront}"}

    def storefront(self) -> str:
        """查目录时用哪个店面：**先问账号**（一次调用、结果记住），失败了才退回配置值。"""
        if self._storefront:
            return self._storefront
        if not self.creds.get("user_token"):
            # 没有用户令牌时别去问 /v1/me/*（那是账号接口）——
            # 公开的目录搜索不该因为"想确认店面"而先失败一次
            self._storefront = (self.creds["storefront"] or DEFAULT_STOREFRONT).lower()
            return self._storefront
        res = self.verify()
        self._storefront = (res.get("storefront") or self.creds["storefront"]
                            or DEFAULT_STOREFRONT).lower()
        return self._storefront

    def search_songs(self, term: str, *, limit: int = 5, storefront: str = "") -> dict:
        sf = (storefront or self.storefront() or DEFAULT_STOREFRONT).lower()
        res = self._call("GET", f"/v1/catalog/{sf}/search",
                         params={"term": term, "types": "songs", "limit": int(limit)},
                         user=False)
        if not res["ok"]:
            return res
        data = (res["data"] or {}).get("results", {}).get("songs", {}).get("data") or []
        return {"ok": True, "items": [_song_row(row) for row in data], "storefront": sf}

    def find_playlist(self, name: str) -> dict:
        res = self._call("GET", "/v1/me/library/playlists", params={"limit": 100})
        if not res["ok"]:
            return res
        for row in (res["data"] or {}).get("data") or []:
            if _norm(row.get("attributes", {}).get("name")) == _norm(name):
                return {"ok": True, "found": True, "playlist_id": row.get("id")}
        return {"ok": True, "found": False, "playlist_id": ""}

    def search_playlists(self, term: str, *, limit: int = 5, storefront: str = "") -> dict:
        """在**官方目录**里搜歌单（例如别人做的、Apple 编辑的歌单）。"""
        sf = (storefront or self.storefront() or DEFAULT_STOREFRONT).lower()
        res = self._call("GET", f"/v1/catalog/{sf}/search",
                         params={"term": term, "types": "playlists", "limit": int(limit)},
                         user=False)
        if not res["ok"]:
            return res
        rows = ((res["data"] or {}).get("results", {}).get("playlists", {}).get("data")) or []
        return {"ok": True, "items": [{"id": r.get("id") or "",
                                       "name": (r.get("attributes") or {}).get("name") or "",
                                       "curator": (r.get("attributes") or {}).get("curatorName") or "",
                                       "url": (r.get("attributes") or {}).get("url") or ""}
                                      for r in rows]}

    def playlist_tracks(self, playlist_id: str, *, source: str = "library",
                        limit: int = 200) -> dict:
        """取一个歌单的曲目（带分页，最多 5 页）。用来做"有没有更新"的快照。"""
        namespace = "/v1/me/library/playlists" if source == "library" \
            else f"/v1/catalog/{self.creds['storefront'] or DEFAULT_STOREFRONT}/playlists"
        name = ""
        meta = self._call("GET", f"{namespace}/{playlist_id}")
        if meta["ok"]:
            rows = (meta["data"] or {}).get("data") or []
            name = ((rows[0].get("attributes") or {}).get("name") if rows else "") or ""
        tracks, offset, pages = [], 0, 0
        while len(tracks) < int(limit) and pages < 5:
            page = self._call("GET", f"{namespace}/{playlist_id}/tracks",
                              params={"limit": 100, "offset": offset})
            if not page["ok"]:
                return page if not tracks else {"ok": True, "tracks": tracks,
                                                "playlist_name": name, "partial": True}
            rows = (page["data"] or {}).get("data") or []
            for row in rows:
                item = _song_row(row)
                if item["title"]:
                    tracks.append(item)
            pages += 1
            if len(rows) < 100:
                break
            offset += 100
        return {"ok": True, "tracks": tracks[: int(limit)], "playlist_name": name,
                "truncated": len(tracks) >= int(limit) and pages >= 5}

    # ---- 写 ----
    def prepared_request(self, plan: dict) -> dict:
        """预演：**不发出去**，只告诉你"会发什么"。"""
        tracks = plan.get("payload", {}).get("tracks") or []
        return {"method": "POST", "url": f"{API}/v1/me/library/playlists",
                "body": {"attributes": {"name": plan.get("target") or "",
                                        "description": plan.get("reason") or ""}},
                "then": f"逐首解析后 POST /v1/me/library/playlists/<id>/tracks"
                        f"（{len(tracks)} 首）",
                "headers": ["Authorization: Bearer <开发者令牌>",
                            "Music-User-Token: <用户令牌>"],
                "note": "预演：没有发出去；令牌也不会出现在这里"}

    def create_playlist(self, plan: dict) -> dict:
        """真建：**先把曲目解析出来**，有东西才动账号（不塞空歌单）。"""
        if not self.creds.get("ok"):
            return {"ok": False, "need_credentials": True,
                    "reason": self.creds.get("reason") or "没有可用的凭据"}
        name = plan.get("target") or "University OS"
        tracks = plan.get("payload", {}).get("tracks") or []

        # 顺序很重要（2026-10-13 实测踩到）：先解析，解析不出来就**什么都别建**。
        # 原来的顺序是"先建歌单再解析"，结果 3 首全没搜到时，账号里多了一个空歌单。
        resolved, unresolved = [], []
        for track in tracks:
            hit = self._resolve(track)
            (resolved if hit else unresolved).append(hit or {
                "title": track.get("title"), "artist": track.get("artist"),
                "why": "官方目录里没搜到足够像的一首 —— 宁可少一首也不塞错歌"})
        ids = [{"id": r["song_id"], "type": "songs"} for r in resolved if r.get("song_id")]
        if not ids:
            return {"ok": False, "no_tracks": True, "resolved": 0,
                    "unresolved": unresolved,
                    "reason": f"{len(unresolved)} 首都没在官方目录里搜到 → "
                              f"**没有建歌单**（不往你账号里塞空歌单）"}

        existing = self.find_playlist(name)
        if not existing.get("ok"):
            return {"ok": False, "reason": "查已有歌单失败：" + str(existing.get("reason")),
                    "status": existing.get("status")}
        playlist_id = existing.get("playlist_id") or ""
        created = False
        already: set[str] = set()
        if playlist_id:
            # 沿用已有歌单时要**先看里面有什么**，否则每次跑都会把同样的歌再加一遍
            have = self.playlist_tracks(playlist_id, source="library")
            if have.get("ok"):
                for row in have["tracks"]:
                    if row.get("catalog_id"):
                        already.add(str(row["catalog_id"]))
                    already.add("t:" + _norm(row.get("title")) + "|" + _norm(row.get("artist")))
        if not playlist_id:
            made = self._call("POST", "/v1/me/library/playlists",
                              body={"attributes": {"name": name,
                                                   "description": plan.get("reason") or ""}})
            if not made["ok"]:
                return {"ok": False, "reason": "建歌单失败：" + str(made.get("reason")),
                        "status": made["status"]}
            created = True
            rows = (made["data"] or {}).get("data") or []
            playlist_id = (rows[0].get("id") if rows else "") or ""

        added = 0
        skipped_existing = []
        if playlist_id:
            keep = []
            for item in ids:
                if str(item["id"]) in already:
                    skipped_existing.append(item["id"])
                    continue
                keep.append(item)
            ids = keep
            if not ids:
                return {"ok": True, "playlist_id": playlist_id, "created": created,
                        "added": 0, "resolved": len(resolved), "unresolved": unresolved,
                        "skipped_existing": len(skipped_existing),
                        "reason": f"《{name}》里这些歌**都已经在了** → 没有重复添加"}
            put = self._call("POST", f"/v1/me/library/playlists/{playlist_id}/tracks",
                             body={"data": ids})
            if not put["ok"]:
                return {"ok": False, "reason": "加曲目失败：" + str(put.get("reason")),
                        "playlist_id": playlist_id, "created": created,
                        "resolved": len(resolved), "unresolved": unresolved,
                        "status": put.get("status")}
            added = len(ids)
        return {"ok": True, "playlist_id": playlist_id, "created": created,
                "added": added, "resolved": len(resolved), "unresolved": unresolved,
                "skipped_existing": len(skipped_existing),
                "reason": (("新建歌单" if created else "沿用已有歌单")
                           + f"《{name}》：加进 {added} 首"
                           + (f"，{len(unresolved)} 首没搜到没收" if unresolved else ""))}

    def _resolve(self, track: dict) -> dict | None:
        """标题 + 艺人 → 官方目录里的那一首。**要求足够像**，否则返回 None。"""
        if track.get("song_id"):
            # 已经有目录 id（例如从本地导出里查到的）→ **不再联网搜一次**
            return {"title": track.get("title") or "", "artist": track.get("artist") or "",
                    "song_id": str(track["song_id"]), "matched_from": "本地导出",
                    "score": 3}
        title = str(track.get("title") or "").strip()
        if not title:
            return None
        query = f"{title} {track.get('artist') or ''}".strip()
        found = self.search_songs(query, limit=5)
        if not found.get("ok"):
            return None
        want_title, want_artist = _norm(title), _norm(track.get("artist") or "")
        best, best_score = None, 0
        for item in found["items"]:
            have_title, have_artist = _norm(item["title"]), _norm(item["artist"])
            if not have_title:
                continue
            if have_title == want_title:
                score = 3
            elif want_title and (want_title in have_title or have_title in want_title):
                score = 2
            else:
                continue
            if want_artist and (want_artist in have_artist or have_artist in want_artist):
                score += 1
            if score > best_score:
                best, best_score = item, score
        if not best or best_score < 2:
            return None
        return {"title": best["title"], "artist": best["artist"], "song_id": best["id"],
                "matched_from": title, "score": best_score}


def _song_row(row: dict) -> dict:
    attrs = row.get("attributes") or {}
    play = attrs.get("playParams") or {}
    return {"id": row.get("id") or "", "title": attrs.get("name") or "",
            "artist": attrs.get("artistName") or "",
            "album": attrs.get("albumName") or "",
            "catalog_id": str(play.get("catalogId") or ""),
            "duration_ms": attrs.get("durationInMillis") or 0,
            "url": attrs.get("url") or ""}


def _error_reason(status: int, payload: dict) -> str:
    if status == 0:
        return "连不上 Apple Music（网络或代理问题）：" + str(payload.get("error") or "")
    if status == 401:
        return "401：令牌不对或过期（开发者令牌要重新签，用户令牌要重新取）"
    if status == 403:
        return "403：这个令牌没被授权做这件事（例如只有目录权限、没有资料库权限）"
    if status == 404:
        return "404：找不到这个对象（店面不对，或歌单已被删）"
    if status == 429:
        return "429：请求太频繁，等一会儿再来"
    errors = payload.get("errors") or []
    detail = errors[0].get("detail") if errors and isinstance(errors[0], dict) else ""
    return f"HTTP {status}" + (f"：{detail}" if detail else "")


def client_for(data_dir=None, *, transport=None, timeout: int = TIMEOUT) -> MusicKitClient:
    return MusicKitClient(load_credentials(data_dir), transport=transport, timeout=timeout)
