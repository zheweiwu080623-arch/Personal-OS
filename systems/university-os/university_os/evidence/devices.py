"""Device Registry —— 设备是**来源 / 客户端 / 执行节点**，不是状态副本（Phase 6 §1–§2/§8）。

两条结构性的区分：

  1. **设备不保存 Canonical State**。设备只产生"本地事件"，推上来变成证据，
     Canonical State 永远只在 University OS 这一侧推导：

         Device → Local Event → Queue → Sync → University OS → Canonical State

  2. **每台设备是独立身份 + 独立权限 + 独立可撤销 + 独立可审计**。
     一台设备被攻破，最多只能用它自己被允许的那几个通道，拿不到整个系统的权限。

设备记录里的 `permission_scope` 长这样：

    {"channels": ["notes", "task_inbox", "reading_notes"],   # 允许推哪几类本地事件
     "may_push": true, "may_receive": true, "may_execute": false}
"""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import secrets

from .. import config
from ..store import Collection, now_iso, uid

DEVICE_TYPES = ("PC", "TABLET", "PHONE", "OTHER")
ONLINE = "online"
OFFLINE = "offline"
UNKNOWN = "unknown"

DEFAULT_OFFLINE_AFTER_MIN = 30

# 各类设备第一阶段允许的通道（构建指令 §4：平板只接笔记 / 任务箱 / 阅读笔记）
CHANNELS_BY_TYPE = {
    "PC": ["notes", "task_inbox", "reading_notes", "documents", "task_state"],
    "TABLET": ["notes", "task_inbox", "reading_notes"],
    "PHONE": ["task_inbox", "notes", "calendar"],
    "OTHER": ["task_inbox"],
}
DEFAULT_SCOPE = {"may_push": True, "may_receive": True, "may_execute": False}


def default_scope(dtype: str) -> dict:
    scope = dict(DEFAULT_SCOPE)
    scope["channels"] = list(CHANNELS_BY_TYPE.get(dtype, CHANNELS_BY_TYPE["OTHER"]))
    scope["may_execute"] = dtype == "PC"
    return scope


def _hash_token(token: str) -> str:
    return hashlib.sha256(str(token).encode("utf-8")).hexdigest()


def _minutes_since(iso_ts: str) -> float | None:
    if not iso_ts:
        return None
    try:
        then = dt.datetime.fromisoformat(str(iso_ts).replace("Z", "+00:00"))
    except ValueError:
        return None
    if then.tzinfo is None:
        then = then.replace(tzinfo=dt.timezone.utc)
    delta = dt.datetime.now(dt.timezone.utc) - then
    return delta.total_seconds() / 60.0


class DeviceRegistry:
    def __init__(self, data_dir=None):
        base = data_dir or config.data_dir()
        self.col = Collection(base / "store" / "devices.json")

    def register(self, device_id: str, *, dtype: str = "OTHER", owner: str = "me",
                 capabilities: list[str] | None = None, status: str = UNKNOWN,
                 note: str = "", permission_scope: dict | None = None,
                 issue_token: bool = True) -> dict:
        dtype = str(dtype or "OTHER").upper()
        if dtype not in DEVICE_TYPES:
            raise ValueError(f"未知设备类型：{dtype}（允许：{', '.join(DEVICE_TYPES)}）")
        existing = self.col.get(device_id)
        scope = dict(permission_scope or (existing or {}).get("permission_scope")
                     or default_scope(dtype))
        scope.setdefault("channels", list(default_scope(dtype)["channels"]))
        for key, val in DEFAULT_SCOPE.items():
            scope.setdefault(key, val)
        rec = {
            "id": device_id,
            "type": dtype,
            "owner": owner,
            "capabilities": list(capabilities if capabilities is not None
                                 else (existing or {}).get("capabilities") or []),
            "last_seen": (existing or {}).get("last_seen", ""),
            "status": status if existing is None else (existing or {}).get("status", status),
            "permission_scope": scope,
            "token_hash": (existing or {}).get("token_hash", ""),
            "revoked_at": (existing or {}).get("revoked_at", ""),
            "revoked_reason": (existing or {}).get("revoked_reason", ""),
            "note": note or (existing or {}).get("note", ""),
            "created_at": (existing or {}).get("created_at", now_iso()),
            "updated_at": now_iso(),
        }
        if not rec["token_hash"] and issue_token:
            rec["token_hash"] = _hash_token(secrets.token_urlsafe(24))
        return self.col.put(rec)

    # ---- 身份 ----
    def issue_token(self, device_id: str) -> str:
        """给设备签一个新令牌。**明文只返回这一次**，库里只存哈希。"""
        rec = self.col.get(device_id)
        if not rec:
            raise KeyError(device_id)
        token = f"devtok_{secrets.token_urlsafe(24)}"
        rec["token_hash"] = _hash_token(token)
        rec["updated_at"] = now_iso()
        self.col.put(rec)
        return token

    def verify_token(self, device_id: str, token: str) -> tuple[bool, str]:
        rec = self.col.get(device_id)
        if not rec:
            return False, f"设备未注册：{device_id}"
        if rec.get("revoked_at"):
            return False, f"设备已撤销：{device_id}"
        if not rec.get("token_hash"):
            return False, f"设备没有签发过令牌：{device_id}"
        if not token:
            return False, "没有提供设备令牌"
        if not hmac.compare_digest(rec["token_hash"], _hash_token(token)):
            return False, "设备令牌不匹配（身份不对）"
        return True, ""

    # ---- 权限范围 ----
    def scope_of(self, device_id: str) -> dict:
        rec = self.col.get(device_id) or {}
        return dict(rec.get("permission_scope") or {})

    def is_allowed(self, device_id: str, *, channel: str = "",
                   action: str = "") -> tuple[bool, str]:
        rec = self.col.get(device_id)
        if not rec:
            return False, f"设备未注册：{device_id}"
        if rec.get("revoked_at"):
            return False, f"设备已被撤销（{rec.get('revoked_reason') or '无理由'}）"
        scope = rec.get("permission_scope") or {}
        if channel:
            if not scope.get("may_push", True):
                return False, f"{device_id} 不允许推送事件（may_push=false）"
            allowed = [str(c) for c in (scope.get("channels") or [])]
            if channel not in allowed:
                return False, (f"{device_id} 的权限范围不含通道「{channel}」"
                               f"（只允许：{', '.join(allowed) or '无'}）")
        if action == "execute" and not scope.get("may_execute"):
            return False, f"{device_id} 不允许执行远程任务（may_execute=false）"
        if action == "push" and not scope.get("may_push", True):
            return False, f"{device_id} 不允许推送（may_push=false）"
        return True, ""

    def set_scope(self, device_id: str, scope: dict) -> dict | None:
        rec = self.col.get(device_id)
        if not rec:
            return None
        merged = dict(rec.get("permission_scope") or {})
        merged.update(scope or {})
        rec["permission_scope"] = merged
        rec["updated_at"] = now_iso()
        return self.col.put(rec)

    def revoke(self, device_id: str, *, reason: str = "") -> dict | None:
        """撤销一台设备：令牌立即失效、它的来源停止推事件（历史证据保留）。"""
        rec = self.col.get(device_id)
        if not rec:
            return None
        rec["revoked_at"] = now_iso()
        rec["revoked_reason"] = reason
        rec["status"] = "revoked"
        rec["updated_at"] = now_iso()
        return self.col.put(rec)

    def heartbeat(self, device_id: str, *, at: str = "", status: str = ONLINE) -> dict | None:
        rec = self.col.get(device_id)
        if not rec:
            return None
        if rec.get("revoked_at"):
            return rec          # 撤销过的设备：心跳不能把它"复活"
        rec["last_seen"] = at or now_iso()
        rec["status"] = status
        rec["updated_at"] = now_iso()
        return self.col.put(rec)

    def all(self) -> list[dict]:
        return self.col.all()

    def get(self, device_id: str) -> dict | None:
        return self.col.get(device_id)

    def is_offline(self, device_id: str, *, after_min: int = DEFAULT_OFFLINE_AFTER_MIN) -> bool:
        rec = self.col.get(device_id)
        if not rec:
            return True
        age = _minutes_since(rec.get("last_seen") or "")
        return age is None or age > after_min

    def sweep(self, *, after_min: int = DEFAULT_OFFLINE_AFTER_MIN) -> list[dict]:
        """把太久没心跳的设备标成 offline（设备是来源，掉线只是"现在问不到它"）。"""
        changed = []
        for rec in self.col.all():
            if rec.get("revoked_at"):
                continue            # 撤销状态是终态，不被心跳/扫描改写
            age = _minutes_since(rec.get("last_seen") or "")
            should = OFFLINE if (age is None or age > after_min) else ONLINE
            if rec.get("status") != should:
                rec["status"] = should
                rec["updated_at"] = now_iso()
                self.col.put(rec)
                changed.append(rec)
        return changed

    def render(self) -> str:
        recs = self.all()
        if not recs:
            return "（还没有登记任何设备）"
        lines = []
        for r in recs:
            age = _minutes_since(r.get("last_seen") or "")
            seen = "从未" if age is None else f"{int(age)} 分钟前"
            scope = r.get("permission_scope") or {}
            channels = ", ".join(scope.get("channels") or []) or "—"
            flags = []
            if not scope.get("may_push", True):
                flags.append("不可推送")
            if scope.get("may_execute"):
                flags.append("可远程执行")
            if scope.get("may_receive", True):
                flags.append("可接收")
            lines.append(f"- {r['id']}  [{r['type']}]  {r['status']}  最后出现：{seen}")
            lines.append(f"    通道：{channels}" + (f"　（{'、'.join(flags)}）" if flags else ""))
            lines.append(f"    能力：{', '.join(r.get('capabilities') or []) or '—'}"
                         f"　身份：{'已签发令牌' if r.get('token_hash') else '无令牌'}")
        return "\n".join(lines)

