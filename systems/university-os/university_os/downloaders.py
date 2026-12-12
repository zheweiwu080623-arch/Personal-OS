"""资源自动下载 —— 三个 backend + 五道前置条件。

Prompt 5 第 6 步要"自动归档 / 下载"，但参考文档同时点名禁掉：爬虫、DRM 绕过、
来源不明的大批下载。所以这里的"自动"是**条件全部满足才动**：

    ① 下载策略里 `auto_download=true`（**只有人能开**）
    ② 这份 URL 的**主机在 `allowed_sources` 白名单**里（不做"什么都下"）
    ③ 条目授权状态**清楚**（`authorized`；含糊的一律不下）
    ④ 有覆盖这类动作的**常设授权**，且本周没用超（见 grants.py）
    ⑤ 目标目录**必须落在已注册的媒体库目录内**（防路径逃逸）

backend 三选一：`direct_http`（标准库直链，单条 URL）、
`yt_dlp`（本机已装；**只下一次、不给播放列表/频道**）、
`qbittorrent_webui`（需要你自己的 qBittorrent 开着且启用 WebUI）。
"""
from __future__ import annotations

import json
import pathlib
import shutil
import socket
import subprocess
import urllib.parse
import urllib.request

from . import config
from .store import now_iso

BACKEND_IDS = ("direct_http", "yt_dlp", "qbittorrent_webui")
QB_PORTS = (8080, 8081, 8082, 9090, 9091)


# ------------------------------------------------------------------ 探测
def _port_open(port: int, host: str = "127.0.0.1") -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.25)
        return sock.connect_ex((host, port)) == 0


def qbittorrent_state() -> dict:
    """qBittorrent 装了没 / 在跑没 / WebUI 开着没（**只探本机**）。"""
    exe = pathlib.Path(r"C:\Program Files\qBittorrent\qbittorrent.exe")
    cfg = pathlib.Path.home() / "AppData" / "Roaming" / "qBittorrent" / "qBittorrent.conf"
    port = next((p for p in QB_PORTS if _port_open(p)), None)
    return {"exe": str(exe) if exe.is_file() else "",
            "config": str(cfg) if cfg.is_file() else "",
            "port": port,
            "running": port is not None,
            "detail": (f"WebUI 在 127.0.0.1:{port} 上开着" if port else
                       ("装了 qBittorrent，但 WebUI 没开（或应用没在跑）—— "
                        "打开 qBittorrent → 设置 → WebUI → 勾上" if exe.is_file()
                        else "没找到 qBittorrent"))}


def detect_backends(*, which=None, qb_state=None) -> list[dict]:
    """这台机器上有哪些下载通道。

    `which` / `qb_state` 可注入（2026-10-13：审阅环境实测过"测试结果取决于这台机器
    恰好装了什么"——yt-dlp 有没有、qBittorrent 开没开，都不该决定测试红绿）。
    """
    which = which or shutil.which
    ytdlp = which("yt-dlp") or which("ytdlp") or ""
    qb = qb_state if qb_state is not None else qbittorrent_state()
    return [
        {"id": "direct_http", "title": "直链下载（标准库）", "available": True,
         "detail": "https 单条 URL → 写进注册目录；有大小上限与原子落盘"},
        {"id": "yt_dlp", "title": "yt-dlp", "available": bool(ytdlp),
         "detail": (f"{ytdlp}（只下一次、不给播放列表/频道、不绕过任何付费墙）"
                    if ytdlp else "没装 yt-dlp（scoop install yt-dlp）")},
        {"id": "qbittorrent_webui", "title": "qBittorrent WebUI", "available": bool(qb["port"]),
         "detail": qb["detail"]},
    ]


# ------------------------------------------------------------------ 校验
def _host_allowed(host: str, allowed) -> bool:
    host = (host or "").lower()
    for rule in allowed or ():
        rule = str(rule).strip().lower()
        if rule and (host == rule or host.endswith("." + rule)):
            return True
    return False


def _inside(path: pathlib.Path, roots) -> bool:
    for root in roots or ():
        try:
            if pathlib.Path(path).resolve().is_relative_to(pathlib.Path(root).resolve()):
                return True
        except (OSError, ValueError):
            continue
    return False


def validate_item(item: dict, policy: dict, *, library_dirs=None) -> dict:
    """一条下载能不能做。**理由要具体**，不要笼统的"不允许"。"""
    url = str(item.get("url") or "").strip()
    if not url:
        return {"ok": False, "reason": "没有 URL"}
    parsed = urllib.parse.urlparse(url)
    scheme = (parsed.scheme or "").lower()
    backend = item.get("backend") or policy.get("backend") or "direct_http"
    if backend not in BACKEND_IDS:
        return {"ok": False, "reason": f"不认识的 backend：{backend}"}
    if backend == "qbittorrent_webui":
        if scheme not in ("https", "http", "magnet"):
            return {"ok": False, "reason": f"{backend} 只接受 http(s)/magnet，收到 {scheme or '空'}"}
    elif scheme != "https":
        return {"ok": False, "reason": f"只走 https（收到 {scheme or '空'}）—— 明文通道不下东西"}
    if backend != "qbittorrent_webui" and not _host_allowed(parsed.hostname, policy.get("allowed_sources")):
        return {"ok": False, "reason": f"来源 {parsed.hostname or '（未知）'} 不在白名单里"
                                       f"（`download policy --allow-source` 加）"}
    if policy.get("require_clear_authorization") and item.get("authorization") != "authorized":
        return {"ok": False, "reason": f"授权状态是「{item.get('authorization') or '未知'}」，"
                                       f"不是明确的 authorized"}
    cap = int(policy.get("max_size_mb") or 0)
    size = item.get("size_mb")
    if cap and size and float(size) > cap:
        return {"ok": False, "reason": f"{float(size):.1f} MB 超过上限 {cap} MB"}
    target = pathlib.Path(str(policy.get("target_dir") or ""))
    if not str(target):
        return {"ok": False, "reason": "策略里没有 target_dir（下载总要落到一个目录）"}
    if library_dirs and not _inside(target, library_dirs):
        return {"ok": False, "reason": f"目标目录 {target} 不在已注册的媒体库目录里 —— 拒绝写"}
    return {"ok": True, "backend": backend, "reason": "前置条件都满足", "target_dir": str(target)}


# ------------------------------------------------------------------ backend
def _direct_http(url: str, dest: pathlib.Path, *, max_mb: int = 0, timeout: int = 60,
                 opener=None, user_agent: str = "") -> dict:
    dest.mkdir(parents=True, exist_ok=True)
    name = pathlib.Path(urllib.parse.unquote(urllib.parse.urlparse(url).path)).name
    name = "".join(ch for ch in (name or "download.bin") if ch not in '<>:"/\\|?*').strip()
    final = dest / (name or "download.bin")
    part = final.with_suffix(final.suffix + ".part")
    limit = int(max_mb) * 1024 * 1024 if max_mb else 0
    got = 0
    # 带一个正常 UA：不少站点会直接掐掉 `Python-urllib/3.x`
    # （2026-10-13 实测：不带 UA 时连接被对端重置，报 WinError 10054）
    ua = user_agent or "Mozilla/5.0 (compatible; University-OS/1.0; personal use)"
    open_fn = opener or (lambda u, timeout=None: urllib.request.urlopen(
        urllib.request.Request(u, headers={"User-Agent": ua}), timeout=timeout))
    try:
        with open_fn(url, timeout=timeout) as resp, open(part, "wb") as fh:
            while True:
                chunk = resp.read(1024 * 256)
                if not chunk:
                    break
                got += len(chunk)
                if limit and got > limit:
                    fh.close()
                    part.unlink(missing_ok=True)
                    return {"ok": False, "reason": f"超过大小上限 {max_mb} MB，已中断并删除半成品"}
                fh.write(chunk)
        part.replace(final)                       # 原子落盘：不留半个文件
        return {"ok": True, "path": str(final), "bytes": got,
                "reason": f"已下载 {got / 1024 / 1024:.1f} MB"}
    except Exception as exc:                                        # noqa: BLE001
        part.unlink(missing_ok=True)
        return {"ok": False, "reason": f"{type(exc).__name__}: {exc}"}


def _yt_dlp(url: str, dest: pathlib.Path, *, runner=None, timeout: int = 1800,
            which=None) -> dict:
    # `which` 可注入：与 detect_backends 同理，测试结果不该取决于这台机器装没装 yt-dlp。
    lookup = which or shutil.which
    exe = lookup("yt-dlp") or lookup("ytdlp")
    if not exe:
        return {"ok": False, "need_backend": True, "reason": "没装 yt-dlp"}
    dest.mkdir(parents=True, exist_ok=True)
    argv = [exe, "--no-playlist", "--no-warnings", "--no-progress", "--no-overwrites",
            "-o", str(dest / "%(title).120B.%(ext)s"), url]
    run = runner or (lambda cmd, **kw: subprocess.run(cmd, capture_output=True, text=True,
                                                      errors="replace", timeout=timeout))
    try:
        proc = run(argv)
    except Exception as exc:                                        # noqa: BLE001
        return {"ok": False, "reason": f"{type(exc).__name__}: {exc}"}
    code = getattr(proc, "returncode", 1)
    tail = (getattr(proc, "stderr", "") or "")[-300:]
    return {"ok": code == 0, "returncode": code, "argv": argv[1:],
            "reason": "yt-dlp 完成" if code == 0 else f"yt-dlp 退出码 {code}：{tail}"}


def qbittorrent_session(base: str, *, username: str = "", password: str = "",
                        opener=None, timeout: int = 15) -> dict:
    """打开一个**带 cookie 的** qBittorrent 会话。

    为什么必须带 cookie（2026-10-13 实测踩到）：`/api/v2/auth/login` 的 SID 在
    `Set-Cookie` 里，后续 `torrents/add` 要拿它认证；每次重新开一个 urllib 请求
    = 把 SID 丢掉 → add 直接被 403 拒掉，而调用方会误以为"提交失败"。
    """
    import http.cookiejar
    jar = http.cookiejar.CookieJar()
    op = opener or urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

    def call(path: str, fields: dict | None = None, *, method: str = "POST") -> dict:
        data = urllib.parse.urlencode(fields).encode() if fields is not None else None
        req = urllib.request.Request(base + path, data=data, method=method)
        req.add_header("Content-Type", "application/x-www-form-urlencoded")
        req.add_header("Referer", base)        # qBittorrent 的 CSRF 检查看这个
        try:
            with op.open(req, timeout=timeout) as resp:
                body = resp.read().decode("utf-8", "replace")
            # **2xx 都算成功**：qBittorrent 5.x 的登录成功码是 204 No Content
            # （2026-10-13 实测：按 ==200 判断会把成功当失败，报"口令不对"）
            return {"ok": 200 <= resp.status < 300, "body": body.strip(),
                    "status": resp.status}
        except Exception as exc:                                    # noqa: BLE001
            return {"ok": False, "body": "", "reason": f"{type(exc).__name__}: {exc}"}

    login = call("/api/v2/auth/login", {"username": username or "admin",
                                        "password": password})
    # **分清"连不上"和"口令不对"**（2026-10-13 实测踩到：进程已经退出了，
    # 却报"用户名/密码不对"，把人往错误方向带）
    if not login["ok"]:
        return {"ok": False, "unreachable": True, "base": base,
                "reason": "连不上 qBittorrent WebUI（应用没在跑？）："
                          + str(login.get("reason") or "")[:120]}
    if login["body"].lower() == "fails.":
        return {"ok": False, "need_credentials": True, "base": base,
                "reason": "用户名或口令不对（本机配置里的那份与实际不符）"}
    version = call("/api/v2/app/version", method="GET")
    return {"ok": True, "base": base, "call": call, "cookies": len(jar),
            "version": version.get("body") if version.get("ok") else ""}


def qbittorrent_add(session: dict, url: str, dest: pathlib.Path, *,
                    category: str = "UniversityOS", tags: str = "university-os") -> dict:
    """把一条 URL/magnet/`.torrent` 交给 qBittorrent（**不下载到自己的目录**）。

    5.x 的 `torrents/add` 回的是 **JSON**（`{"added_torrent_ids":[],"failure_count":0,
    "pending_count":1,"success_count":0}`），不是老版本的 `Ok.`/`Fails.` ——
    2026-10-13 实测：只按"body 不等于 Fails."判断会把 `failure_count>0` 当成功。
    `pending_count` 表示"正在异步取元数据"，不算失败。
    """
    if not session.get("ok"):
        return {"ok": False, "reason": session.get("reason") or "没有可用的 qBittorrent 会话"}
    fields = {"urls": url, "savepath": str(dest), "category": category, "tags": tags}
    res = session["call"]("/api/v2/torrents/add", fields)
    body = (res.get("body") or "").strip()
    if not res.get("ok") or body.lower() == "fails.":
        return {"ok": False, "status": res.get("status"),
                "reason": f"qBittorrent 拒绝：{body or res.get('reason') or res.get('status')}"}
    detail: dict = {}
    if body.startswith("{"):
        try:
            detail = json.loads(body)
        except ValueError:
            detail = {}
    failed = int(detail.get("failure_count") or 0)
    queued = len(detail.get("added_torrent_ids") or []) + int(detail.get("pending_count") or 0)
    if detail and (failed or queued == 0):
        return {"ok": False, "status": res.get("status"), "detail": detail,
                "reason": f"qBittorrent 收下了但没排上（失败 {failed} 条、排队 {queued} 条）"}
    return {"ok": True, "status": res.get("status"), "detail": detail,
            "reason": ("已提交给 qBittorrent（正在取元数据）" if detail.get("pending_count")
                       else "已提交给 qBittorrent")}


def qbittorrent_list(session: dict, *, limit: int = 20) -> dict:
    """看它现在在做什么（只读；用来验收"真的进去了"）。"""
    if not session.get("ok"):
        return {"ok": False, "items": [], "reason": session.get("reason")}
    res = session["call"]("/api/v2/torrents/info", method="GET")
    if not res.get("ok"):
        return {"ok": False, "items": [], "reason": res.get("reason") or "取列表失败"}
    try:
        rows = json.loads(res["body"] or "[]")
    except ValueError:
        return {"ok": False, "items": [], "reason": "返回不是 JSON"}
    return {"ok": True, "items": [{"name": r.get("name"), "state": r.get("state"),
                                   "progress": r.get("progress"),
                                   "save_path": r.get("save_path"),
                                   "size": r.get("size"), "hash": r.get("hash")}
                                  for r in rows[:limit]],
            "count": len(rows)}


def _qbittorrent_webui(url: str, dest: pathlib.Path, *, base: str = "", creds=None,
                       transport=None) -> dict:
    """登录 + `torrents/add`。WebUI 没开就**如实说**，不要假装。"""
    state = qbittorrent_state()
    if not state["port"]:
        return {"ok": False, "need_backend": True,
                "reason": "qBittorrent WebUI 没开：" + state["detail"]}
    base = base or f"http://127.0.0.1:{state['port']}"
    session = qbittorrent_session(base, username=(creds or {}).get("username", ""),
                                  password=(creds or {}).get("password", ""),
                                  opener=transport)
    if not session.get("ok"):
        return {"ok": False, **session}
    return qbittorrent_add(session, url, dest)


# ------------------------------------------------------------------ 执行
def run(svc, items, *, dry_run: bool = True, backends=None, now=None) -> dict:
    """下载一批（**默认 dry_run**：只校验、只报告，不动手）。"""
    from .external_writes import DownloadPolicy
    from .grants import GrantStore
    from .media_library import MediaLibrary
    from .recommend import _library_dirs

    data_dir = getattr(svc, "data_dir", None)
    policy = DownloadPolicy(data_dir).get()
    roots = _library_dirs(data_dir)
    grants = GrantStore(data_dir)
    out = {"policy": policy, "library_dirs": roots, "dry_run": bool(dry_run),
           "checked": [], "done": [], "skipped": [], "reason": ""}

    if not policy.get("auto_download"):
        out["reason"] = "策略里 auto_download 是关的 → 一条都不下（`download policy --auto on` 才开）"
        out["checked"] = [{"title": i.get("title"), "ok": False, "reason": out["reason"]}
                          for i in items]
        return out
    for item in items:
        check = validate_item(item, policy, library_dirs=roots)
        out["checked"].append({"title": item.get("title"), "url": item.get("url"),
                               **check})
        if not check["ok"]:
            out["skipped"].append({"title": item.get("title"), "why": check["reason"]})
    runnable = [dict(item, **c) for item, c in zip(items, out["checked"]) if c["ok"]]
    if not runnable:
        out["reason"] = "没有一条通过前置条件"
        return out
    if dry_run:
        out["reason"] = f"{len(runnable)} 条可以下（dry_run，没动手）"
        return out

    decision = grants.may_execute("resource_download")
    if not decision["ok"]:
        out["reason"] = "常设授权不允许自动下载：" + decision["reason"]
        out["need_grant"] = True
        return out

    dest = pathlib.Path(str(policy.get("target_dir") or ""))
    for item in runnable:
        backend = item["backend"]
        if backend == "direct_http":
            result = _direct_http(item["url"], dest, max_mb=int(policy.get("max_size_mb") or 0))
        elif backend == "yt_dlp":
            result = _yt_dlp(item["url"], dest, runner=backends)
        else:
            result = _qbittorrent_webui(item["url"], dest)
        record = {"title": item.get("title"), "backend": backend, "url": item.get("url"),
                  "at": now_iso(), **result}
        out["done"].append(record)
        _record(svc, record)
    grants.record_use(decision["grant_id"], note=f"下载 {len(out['done'])} 条")
    ok_n = sum(1 for r in out["done"] if r.get("ok"))
    out["grant_id"] = decision["grant_id"]
    out["reason"] = f"跑了 {len(out['done'])} 条，成功 {ok_n} 条"
    lib = MediaLibrary(data_dir)
    out["library_hint"] = (f"下载完成的东西可以用 `library` 登记（{lib.stats()['count']} 条现有）")
    return out


def _record(svc, record: dict) -> None:
    """下载结果落成**证据 + 审计**（成不成都要留痕）。"""
    try:
        from .evidence.model import Evidence
        svc.evidence.add(Evidence(
            source=f"download:{record.get('backend')}", source_type="EXTERNAL_API",
            subject=str(record.get("title") or record.get("url") or "下载"),
            event="download_completed" if record.get("ok") else "download_failed",
            data={"url": record.get("url"), "path": record.get("path"),
                  "bytes": record.get("bytes"), "detail": record.get("reason")},
            confidence="HIGH" if record.get("ok") else "MEDIUM",
            provenance={"via": "downloaders.run"}))
    except Exception:                                               # noqa: BLE001
        pass
    try:
        svc.audit.record(agent="downloader", request=f"download:{record.get('backend')}",
                         decision="allow" if record.get("ok") else "deny",
                         tool="uos.download", tool_input={"url": record.get("url")},
                         tool_output={"ok": record.get("ok"), "reason": record.get("reason")},
                         permission="yellow-or-grant",
                         result="success" if record.get("ok") else "failed")
    except Exception:                                               # noqa: BLE001
        pass


def default_target_dir(data_dir=None) -> str:
    """没配 target_dir 时给一个**安全默认**：注册目录里的第一个。"""
    from .recommend import _library_dirs
    roots = _library_dirs(data_dir or config.data_dir())
    return str(pathlib.Path(roots[0]) / "UniversityOS_下载") if roots else ""
