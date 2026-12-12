"""对外写入（参考文档 Prompt 5 的**第 5、6 步**）—— 规划可以自动，执行必须人点头。

这三条是从项目一开始就定的规矩，这里只是把它落到"对外"这一层：

1. **默认不动手**：建 Apple Music 歌单、下载资源，都先出一份**计划**；
   执行要过 `PermissionGate` 的 RED 通道，而且批准**一次一用**、
   指纹绑死在这份计划上（换一首歌就是另一个动作，得重新批准）。
2. **没凭据就说没凭据**：没有 MusicKit 令牌、没有可用客户端、通道没开 ——
   一律如实返回 `ok: False` + 下一步该做什么，**不假装成功**，也不静默跳过。
3. **默认不联网**：真正的 HTTP 调用要显式 `allow_network=True` 才会发生；
   在此之前只给"预演请求"（URL + 方法 + 体摘要）。所以整个模块默认可以离线测。

凭据只从**本地**读，读到了也**只回形状**（有没有、能不能用），绝不进日志 / prompt / 报告。
"""
from __future__ import annotations

import json
import os
import pathlib

from . import config, permissions
from .store import Collection, now_iso, uid

PLAN_STATUSES = ("待授权", "已批准", "已拒绝", "已取消", "已完成", "失败", "未配置")
KINDS = ("apple_music_playlist", "download")

APPLE_SECRET_FILE = "secrets/apple_music.json"
APPLE_TOKEN_ENVS = ("UNIVERSITY_OS_APPLE_MUSIC_USER_TOKEN",
                    "UNIVERSITY_OS_APPLE_MUSIC_DEV_TOKEN")


class WritePlanStore:
    """写入计划（只追加事实、状态可推进，不删）。"""

    def __init__(self, data_dir=None):
        base = pathlib.Path(data_dir) if data_dir else config.data_dir()
        self.col = Collection(base / "store" / "write_plans.json")

    def all(self) -> list[dict]:
        return sorted(self.col.all(), key=lambda r: str(r.get("created_at") or ""), reverse=True)

    def get(self, plan_id: str) -> dict | None:
        return self.col.get(plan_id)

    def plan(self, kind: str, *, target: str, payload=None, reason: str = "",
             sources=None) -> dict:
        """登记一份**计划**（不执行）。同一 target + 同一 payload 不重复登记。"""
        if kind not in KINDS:
            raise ValueError(f"kind 只能是 {', '.join(KINDS)}")
        blob = json.dumps(payload or {}, ensure_ascii=False, sort_keys=True)
        for rec in self.all():
            if (rec.get("kind") == kind and rec.get("target") == target
                    and json.dumps(rec.get("payload") or {}, ensure_ascii=False,
                                   sort_keys=True) == blob
                    and rec.get("status") in ("待授权", "未配置")):
                return {**rec, "duplicate": True}
        rec = {"id": uid("wplan"), "kind": kind, "target": target, "payload": payload or {},
               "reason": reason, "sources": list(sources or []),
               "approval": "red", "status": "待授权", "executed": False,
               "created_at": now_iso(), "updated_at": now_iso(), "history": []}
        return self.col.put(rec)

    def set_status(self, plan_id: str, status: str, *, note: str = "") -> dict | None:
        if status not in PLAN_STATUSES:
            raise ValueError(f"状态只能是 {', '.join(PLAN_STATUSES)}")
        rec = self.col.get(plan_id)
        if not rec:
            return None
        rec.setdefault("history", []).append(
            {"at": now_iso(), "from": rec.get("status"), "to": status, "note": note})
        rec["status"] = status
        rec["updated_at"] = now_iso()
        return self.col.put(rec)

    def mark_executed(self, plan_id: str, ok: bool, *, note: str = "") -> dict | None:
        """执行结果落库：`executed` 只有真的做成了才是 True。"""
        rec = self.col.get(plan_id)
        if not rec:
            return None
        rec["executed"] = bool(ok)
        rec["executed_at"] = now_iso() if ok else ""
        self.col.put(rec)
        return self.set_status(plan_id, "已完成" if ok else "失败", note=note)


# --------------------------------------------------------------------- 计划
def plan_playlist(svc, *, name: str = "", now=None) -> dict:
    """把资料库里**待审阅/已收藏**的音乐拼成一份歌单计划（不建、不查、不联网）。

    只收"来源与授权都清楚"的条目：葡萄那类**待验证来源**不进歌单计划
    —— 连自己都没确认能不能拿的东西，更不该往你的账号里写。
    """
    from .media_library import MediaLibrary
    lib = MediaLibrary(getattr(svc, "data_dir", None))
    tracks, skipped = [], []
    for rec in lib.all():
        if rec.get("kind") != "music":
            continue
        if rec.get("status") not in ("待审阅", "已收藏"):
            continue
        if rec.get("authorization") not in ("authorized", "unknown"):
            skipped.append({"title": rec.get("title"), "why": "来源未验证，不进歌单"})
            continue
        tracks.append({"title": rec.get("title") or "", "artist": rec.get("artist") or "",
                       "source": rec.get("source") or "", "item_id": rec.get("id")})
    stamp = (now or _now()).strftime("%Y-W%W")
    plan = {"playlist_name": name or f"University OS · {stamp}",
            "tracks": tracks, "track_count": len(tracks)}
    if not tracks:
        return {"ok": False, "reason": "资料库里还没有可入歌单的音乐（先跑 `recommend`）",
                "plan": plan, "skipped": skipped}
    rec = WritePlanStore(getattr(svc, "data_dir", None)).plan(
        "apple_music_playlist", target=plan["playlist_name"], payload=plan,
        reason="把本周提案做成私人歌单（需要 Apple Music 授权）",
        sources=["apple_music"])
    return {"ok": True, "plan": rec, "skipped": skipped}


def plan_playlist_from_tracks(svc, *, name: str, tracks, reason: str = "",
                              sources=None) -> dict:
    """用**给定的一组曲目**出歌单计划（例如《每周推荐》某一期）。

    和 `plan_playlist`（从资料库挑）互补：这里不挑不筛，直接把你给的那一批做成计划，
    但**来源与凭据照样要过闸门** —— 计划仍然是 red、executed=false。
    """
    cleaned = [t for t in (tracks or []) if str(t.get("title") or "").strip()]
    if not cleaned:
        return {"ok": False, "reason": "没有曲目可入歌单"}
    store = WritePlanStore(getattr(svc, "data_dir", None))
    plan = {"playlist_name": name, "tracks": cleaned, "track_count": len(cleaned),
            "with_id": len([t for t in cleaned if t.get("song_id")])}
    rec = store.plan("apple_music_playlist", target=name, payload=plan,
                     reason=reason or f"{name}（{len(cleaned)} 首）",
                     sources=list(sources or ["apple_music", "yici"]))
    return {"ok": True, "plan": rec}


def plan_downloads(svc) -> dict:
    """下载计划：**默认什么都不下**，并按当前通道如实说明。"""
    policy = DownloadPolicy(getattr(svc, "data_dir", None)).get()
    from .media_library import MediaLibrary
    lib = MediaLibrary(getattr(svc, "data_dir", None))
    candidates = [{"title": r.get("title"), "source": r.get("source"), "url": r.get("url"),
                   "why": "资料库里待审阅的条目"}
                  for r in lib.all()
                  if r.get("status") == "待审阅" and r.get("availability") != "本地已有"]
    client = download_client_status()
    return {"ok": True, "policy": policy, "candidates": candidates,
            "executable": bool(policy.get("auto_download")) and bool(client.get("ok")),
            "client": client,
            "reason": ("策略里 `auto_download` 是关的 → 只列候选，不下载"
                       if not policy.get("auto_download")
                       else ("策略开了，但没有可用的下载客户端"
                             if not client.get("ok") else "可以执行（仍要过 RED 审批）"))}


def download_client_status() -> dict:
    """下载器在不在。**只探本机端口**，不发任何外部请求。"""
    ports = (8080, 8081, 9090)
    import socket
    for port in ports:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.25)
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                return {"ok": True, "detail": f"127.0.0.1:{port} 有服务在听（还没确认它是不是下载器）",
                        "port": port}
    return {"ok": False, "detail": f"127.0.0.1 的 {ports} 都没人听 —— 要先开下载器并启用 WebUI",
            "port": None}


# --------------------------------------------------------------------- 策略
class DownloadPolicy:
    """下载策略：**默认全关**，而且**只有人能改**（Agent 不许给自己开权限）。"""

    DEFAULTS = {"auto_download": False, "allowed_sources": [], "max_size_mb": 0,
                "network": "off", "require_clear_authorization": True,
                "backend": "direct_http", "target_dir": ""}

    def __init__(self, data_dir=None):
        base = pathlib.Path(data_dir) if data_dir else config.data_dir()
        self.path = base / "store" / "download_policy.json"

    def get(self) -> dict:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = {}
        return {**self.DEFAULTS, **raw, "defaults": dict(self.DEFAULTS)}

    def set(self, *, by: str = "user", **changes) -> dict:
        if by != "user":
            raise PermissionError("下载策略只有人能改（Agent 不许给自己开权限）")
        unknown = set(changes) - set(self.DEFAULTS)
        if unknown:
            raise ValueError(f"不认识的字段：{', '.join(sorted(unknown))}")
        if "network" in changes and changes["network"] not in ("off", "on"):
            raise ValueError("network 只能是 off / on")
        if "backend" in changes and changes["backend"] not in ("direct_http", "yt_dlp",
                                                               "qbittorrent_webui"):
            raise ValueError("backend 只能是 direct_http / yt_dlp / qbittorrent_webui")
        if "allowed_sources" in changes and not isinstance(changes["allowed_sources"], list):
            raise ValueError("allowed_sources 要是列表")
        current = {k: v for k, v in self.get().items() if k in self.DEFAULTS}
        current.update(changes)
        current["updated_at"] = now_iso()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(current, ensure_ascii=False, indent=2),
                             encoding="utf-8")
        return {**self.DEFAULTS, **current}


# --------------------------------------------------------------------- 凭据
def apple_music_credentials(data_dir=None) -> dict:
    """凭据**只在本地**读；返回形状（有没有），**永不返回令牌本身**。"""
    base = pathlib.Path(data_dir) if data_dir else config.data_dir()
    found = [name for name in APPLE_TOKEN_ENVS if os.environ.get(name)]
    path = base / APPLE_SECRET_FILE
    file_keys: list[str] = []
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            file_keys = sorted(k for k, v in raw.items() if v)
        except (OSError, ValueError):
            file_keys = []
    ok = ("UNIVERSITY_OS_APPLE_MUSIC_USER_TOKEN" in found
          or "user_token" in file_keys or "music_user_token" in file_keys)
    return {"ok": ok, "env_keys": found, "file_present": path.is_file(),
            "file_keys": file_keys, "path": str(path),
            "detail": ("已找到用户令牌（内容不会被打印、不会被写进任何报告）" if ok
                       else f"没找到用户令牌：可以放进 {path}（键名 user_token），"
                            f"或设环境变量 {APPLE_TOKEN_ENVS[0]}")}


# --------------------------------------------------------------------- 执行
def execute_auto(svc, plan_id: str, *, allow_network: bool = False, client=None,
                 now=None) -> dict:
    """**自动执行**入口：有常设授权就直接做，没有就退回"等你批一次"。

    这就是"自动"与"RED 必须人确认"的接口：授权是**人**写下的一张有范围、
    有每周上限、会过期、可撤销的许可（`grants.py`）。授权用完了 / 过期了 /
    撤销了 → 本函数**一定**退回 `need_approval`，不会自作主张。
    """
    from .grants import GrantStore
    store = WritePlanStore(getattr(svc, "data_dir", None))
    plan = store.get(plan_id)
    if not plan:
        return {"ok": False, "reason": f"没有这份计划：{plan_id}"}
    grants = GrantStore(getattr(svc, "data_dir", None))
    decision = grants.may_execute("apple_music_playlist",
                                  target=plan.get("target") or "", now=now)
    if not decision["ok"]:
        auto = execute(svc, plan_id, client=client)
        auto["grant"] = decision
        auto["auto"] = False
        return auto
    creds = apple_music_credentials(getattr(svc, "data_dir", None))
    if not creds["ok"]:
        store.set_status(plan_id, "未配置", note="自动执行：缺 Apple Music 凭据")
        return {"ok": False, "auto": True, "grant": decision, "need_credentials": True,
                "credentials": creds, "reason": "有常设授权，但**没有凭据** → 不能执行："
                                                + creds["detail"]}
    if client is None:
        store.set_status(plan_id, "未配置", note="自动执行：没有可用的 Apple Music 客户端")
        return {"ok": False, "auto": True, "grant": decision, "need_client": True,
                "reason": "有常设授权和凭据，但没有可用的 Apple Music 客户端"}
    if not allow_network:
        return {"ok": False, "auto": True, "grant": decision, "need_network": True,
                "prepared_request": client.prepared_request(plan),
                "reason": "默认**不联网**：确认要发这一步就带 `--allow-network`"}
    out = client.create_playlist(plan)
    done = store.mark_executed(plan_id, bool(out.get("ok")), note=out.get("reason") or "")
    if out.get("ok"):
        grants.record_use(decision["grant_id"], note=f"{plan.get('target')}（自动）", now=now)
    _record_auto(svc, plan, out, decision)
    return {**out, "auto": True, "grant": decision, "plan": done or plan}


def _record_auto(svc, plan: dict, out: dict, decision: dict) -> None:
    """自动执行也要留痕：一条证据 + 一条审计（成不成都要）。"""
    try:
        from .evidence.model import Evidence
        svc.evidence.add(Evidence(
            source="apple_music", source_type="EXTERNAL_API",
            subject=str(plan.get("target") or "Apple Music 歌单"),
            event="playlist_updated" if out.get("ok") else "playlist_update_failed",
            data={"added": out.get("added"), "unresolved": len(out.get("unresolved") or []),
                  "reason": out.get("reason"), "grant": decision.get("grant_id")},
            confidence="HIGH" if out.get("ok") else "MEDIUM",
            provenance={"via": "external_writes.execute_auto"}))
    except Exception:                                               # noqa: BLE001
        pass
    try:
        svc.audit.record(agent="apple-music", request="create playlist",
                         decision="allow" if out.get("ok") else "deny",
                         tool="uos.external_write.apple_music_playlist",
                         tool_input={"target": plan.get("target"),
                                     "tracks": plan.get("payload", {}).get("track_count")},
                         tool_output={"ok": out.get("ok"), "reason": out.get("reason")},
                         permission=f"grant:{decision.get('grant_id') or 'none'}",
                         result="success" if out.get("ok") else "failed")
    except Exception:                                               # noqa: BLE001
        pass


def execute(svc, plan_id: str, *, approval_id: str = "", allow_network: bool = False,
            client=None) -> dict:
    """执行一份计划。**三重闸门**：计划在 → RED 批准对得上且没用过 → 凭据/客户端可用。

    批准**只在真的要发出去的那一刻**才消费：前面任何一关没过（缺凭据 / 缺客户端 /
    没开联网），这次批准都还留着，你配好之后可以直接继续用。
    """
    store = WritePlanStore(getattr(svc, "data_dir", None))
    plan = store.get(plan_id)
    if not plan:
        return {"ok": False, "reason": f"没有这份计划：{plan_id}"}
    if plan.get("kind") != "apple_music_playlist":
        return {"ok": False, "reason": f"这一版只实现 Apple Music 歌单的执行；"
                                      f"`{plan.get('kind')}` 只出计划（见 A23）"}

    fingerprint = permissions.action_fingerprint(
        tool="uos.external_write.apple_music_playlist", target=plan.get("target") or "",
        params=plan.get("payload") or {})
    if not approval_id:
        req = svc.gate.request("create apple music playlist 建私人歌单",
                               tool="uos.external_write.apple_music_playlist",
                               detail=f"{plan['target']}（{plan['payload'].get('track_count')} 首）",
                               level="red", irreversible=False, fingerprint=fingerprint,
                               target=plan.get("target") or "")
        store.set_status(plan_id, plan.get("status") or "待授权",
                         note="已申请 RED 批准，等你确认")
        return {"ok": False, "need_approval": True, "request_id": req.get("request_id"),
                "fingerprint": fingerprint,
                "reason": "这是 RED 动作：需要你批准一次（一次一用），"
                          f"批准后执行 `playlist approve {plan_id}`"}
    check = svc.gate.check(approval_id, fingerprint)
    if not check.get("ok"):
        return {"ok": False, "reason": f"批准不可用：{check.get('reason')}",
                "status": check.get("status")}

    creds = apple_music_credentials(getattr(svc, "data_dir", None))
    if not creds["ok"]:
        store.set_status(plan_id, "未配置", note="缺 Apple Music 用户令牌")
        return {"ok": False, "need_credentials": True, "credentials": creds,
                "reason": "已经批准，但**没有凭据** → 不能执行：" + creds["detail"]}
    if client is None:
        store.set_status(plan_id, "未配置", note="没有可用的 Apple Music 客户端")
        return {"ok": False, "need_client": True, "reason":
                "有凭据，但这一版**没有接 Apple Music 的写入客户端**（那需要 MusicKit 联调）；"
                "不假装成功"}
    if not allow_network:
        return {"ok": False, "need_network": True,
                "prepared_request": client.prepared_request(plan),
                "reason": "默认**不联网**：确认要发这一步就带 `--allow-network`"}
    # **只在真要发出去的那一刻**才消费这次批准。
    # 反例（2026-10-13 实测踩到）：把消费放在凭据检查之前，那么"批准了但没配令牌"
    # 这种**什么都没做**的尝试也会把一次批准烧掉，用户得重新批准一遍。
    if not svc.gate.consume(approval_id, fingerprint):
        return {"ok": False, "reason": "这次批准在最后一刻被用掉了（一次一用）—— 请重新批准"}
    out = client.create_playlist(plan)
    done = store.mark_executed(plan_id, bool(out.get("ok")),
                               note=out.get("reason") or "") or plan
    return {**out, "plan": done}


def _now():
    import datetime as dt
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))
