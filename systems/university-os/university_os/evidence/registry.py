"""Source Registry + Privacy Boundary —— 只有**注册过**的来源能进入系统。

构建指令 §12 说得很直接：不要自动读全盘、浏览器历史、聊天记录、全部邮件。
所以这里的第一条规则是 **默认拒绝**：

    没注册的来源 → 同步直接拒绝（并且记一条事件，让"为什么没数据"可查）

每个来源必须写清四件事（构建指令 §13）：
    SOURCE      谁（source id / 类型）
    PERMISSION  允许做什么（只读 / 允许的动作）
    DATA SCOPE  能看多大范围（路径 / 仓库 / 邮箱文件夹 / 日历）
    RETENTION   证据留多久（天）
"""
from __future__ import annotations

from .. import config
from ..store import Collection, now_iso
from .model import SOURCE_TYPES

ENABLED = "enabled"
DISABLED = "disabled"
ERROR = "error"

# 来源的"最近一次结果" —— freshness 与体检都读它，不必重新拉一次才知道能不能用
LAST_OK = "ok"
LAST_EMPTY = "empty"
LAST_UNAVAILABLE = "unavailable"
LAST_DENIED = "permission_denied"
LAST_OFFLINE = "offline"
LAST_ERROR = "error"

# 允许被注册的动作（保守起见，本阶段只有只读）
ALLOWED_PERMISSIONS = ("read",)


class SourceRegistry:
    def __init__(self, data_dir=None):
        base = data_dir or config.data_dir()
        self.col = Collection(base / "store" / "sources.json")

    # ---- 注册 ----
    def register(self, source_id: str, *, source_type: str, adapter: str,
                 scope: dict | None = None, permissions: list[str] | None = None,
                 retention_days: int = 90, enabled: bool = True,
                 device: str = "", note: str = "", location: str = "") -> dict:
        stype = str(source_type or "").upper()
        if stype not in SOURCE_TYPES:
            raise ValueError(f"未知 source_type：{source_type}（允许：{', '.join(SOURCE_TYPES)}）")
        perms = [str(p) for p in (permissions or ["read"])]
        bad = [p for p in perms if p not in ALLOWED_PERMISSIONS]
        if bad:
            raise ValueError(f"本阶段只允许只读来源，收到不允许的权限：{', '.join(bad)}")
        if not scope:
            raise ValueError("必须显式声明 data scope（能看多大范围）—— 不允许隐式全盘")
        rec = {
            "id": source_id,
            "source_type": stype,
            "adapter": adapter,
            "permissions": perms,
            "scope": dict(scope),
            "location": location or _location_from_scope(scope),
            "retention_days": int(retention_days or 0),
            "enabled": bool(enabled),
            "status": ENABLED if enabled else DISABLED,
            "device": device,
            "note": note,
            "last_pull": "",
            "last_attempt_at": "",
            "last_success_at": "",
            "cursor": "",
            "last_result": "",
            "last_status": "",
            "last_error": "",
            "created_at": now_iso(),
            "updated_at": now_iso(),
        }
        return self.col.put(rec)

    # ---- 查询 ----
    def get(self, source_id: str) -> dict | None:
        return self.col.get(source_id)

    def all(self) -> list[dict]:
        return self.col.all()

    def enabled(self) -> list[dict]:
        return [r for r in self.col.all() if r.get("enabled")]

    def is_allowed(self, source_id: str) -> tuple[bool, str]:
        rec = self.col.get(source_id)
        if not rec:
            return False, f"来源未注册：{source_id}（explicit source registration：先 register 再拉取）"
        if not rec.get("enabled"):
            return False, f"来源已停用：{source_id}"
        if "read" not in (rec.get("permissions") or []):
            return False, f"来源没有 read 权限：{source_id}"
        return True, ""

    def touch(self, source_id: str, result: str = "", *, status: str = "",
              error: str = "", success: bool = True, cursor: str = "",
              attempt: bool = True) -> dict | None:
        rec = self.col.get(source_id)
        if not rec:
            return None
        observed = now_iso()
        if attempt:
            rec["last_attempt_at"] = observed
        # A failed source must not advance its freshness cursor.  ``last_pull``
        # remains the last successfully reconciled boundary; attempts and errors
        # stay separately visible.
        if success:
            rec["last_pull"] = observed
            rec["last_success_at"] = observed
            if cursor:
                rec["cursor"] = str(cursor)
        rec["last_result"] = result
        if status:
            rec["last_status"] = status
        rec["last_error"] = error
        rec["updated_at"] = now_iso()
        return self.col.put(rec)

    def set_enabled(self, source_id: str, enabled: bool) -> dict | None:
        rec = self.col.get(source_id)
        if not rec:
            return None
        rec["enabled"] = bool(enabled)
        rec["status"] = ENABLED if enabled else DISABLED
        rec["updated_at"] = now_iso()
        return self.col.put(rec)

    # ---- 展示 ----
    def describe(self, rec: dict) -> str:
        scope = rec.get("scope") or {}
        scope_txt = ", ".join(f"{k}={v}" for k, v in scope.items()) or "（未声明）"
        tail = ""
        if rec.get("last_pull"):
            tail = f"\n    上次拉取：{rec['last_pull']}  {rec.get('last_result') or ''}"
            if rec.get("last_attempt_at") and rec.get("last_attempt_at") != rec.get("last_pull"):
                tail += f"\n    上次尝试：{rec['last_attempt_at']}（失败时 cursor 不前进）"
            if rec.get("last_status"):
                tail += f"\n    上次结果：{rec['last_status']}"
                if rec.get("last_error"):
                    tail += f"（{rec['last_error']}）"
        return (f"{rec['id']}  [{rec['source_type']}]  {rec['status']}\n"
                f"    location：{rec.get('location') or '（未声明）'}\n"
                f"    读写权限：{', '.join(rec.get('permissions') or [])}\n"
                f"    数据范围：{scope_txt}\n"
                f"    保留：{rec.get('retention_days')} 天   适配器：{rec.get('adapter')}"
                + (f"\n    设备：{rec['device']}" if rec.get("device") else "")
                + tail)


def _location_from_scope(scope: dict | None) -> str:
    """给来源一句"它到底在哪儿"的人话描述，写进注册表便于事后复核范围。"""
    s = scope or {}
    if s.get("repo"):
        return f"git 仓库：{s['repo']}"
    items = list(s.get("dirs") or []) + list(s.get("paths") or [])
    if items:
        head = "目录" if s.get("dirs") else "路径"
        shown = "；".join(str(x) for x in items[:3])
        more = f"（共 {len(items)} 条）" if len(items) > 3 else ""
        return f"{head}：{shown}{more}"
    if s.get("dir"):
        return f"邮箱导出目录：{s['dir']}"
    if s.get("provider"):
        return f"日历提供方：{s['provider']} {s.get('url') or ''}".strip()
    if s.get("fixture"):
        return f"SYNTHETIC fixture：{s['fixture']}"
    if s.get("heartbeat_file"):
        return f"心跳文件：{s['heartbeat_file']}"
    if s.get("inbox_file"):
        return f"收件箱：{s['inbox_file']}"
    if s.get("devices"):
        return "设备离线队列：" + "、".join(str(d) for d in s["devices"])
    if s.get("device"):
        return f"设备离线队列：{s['device']}"
    return "（scope 里没有可直接描述的位置）"

    def render(self) -> str:
        recs = self.all()
        if not recs:
            return "（还没有注册任何来源 —— 这是默认状态，按设计如此）"
        return "\n".join(self.describe(r) for r in recs)

