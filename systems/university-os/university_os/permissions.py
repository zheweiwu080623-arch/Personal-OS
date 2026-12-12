"""Permission Layer —— 任何可能影响现实世界的操作都必须先过这一层。

三档（默认保守）：
  GREEN   只读 / 只在本地写自己的数据 → 自动执行
  YELLOW  在用户的数据里写、通知、改状态 → 需要用户确认（可批量确认）
  RED     付款 / 删重要数据 / 正式提交 / 公开发布 / 发送高风险信息 / 不可逆
          → 必须人工确认，且**一次授权只对一次动作有效**

设计取舍：不做"自动学习授权"、不做"记住这次同意"。
宁可多问一句，也不给 agent 越权的后门。
"""
from __future__ import annotations

from . import config
from .store import Collection, now_iso, uid

GREEN, YELLOW, RED = "GREEN", "YELLOW", "RED"

# 写审计 / 算指纹前一律排除的字段名 —— 审计和指纹都不该成为新的泄密面。
SECRET_KEYS = ("token", "secret", "password", "passwd", "authorization", "auth",
               "cookie", "credential", "apikey", "api_key", "access_key", "授权码")

FINGERPRINT_VERSION = "fp1"

_PENDING = "pending"
_APPROVED = "approved"
_USED = "used"
_DENIED = "denied"

# 关键词 → 等级。命中即按最高等级处理。
RED_PATTERNS = [
    ("pay", RED), ("付款", RED), ("支付", RED), ("转账", RED), ("购买", RED),
    ("delete", RED), ("删除", RED), ("清空", RED), ("purge", RED), ("rm ", RED),
    ("submit", RED), ("提交", RED), ("报名", RED), ("上传成绩", RED),
    ("publish", RED), ("发布", RED), ("公开", RED), ("send email", RED),
    ("发邮件", RED), ("公开发帖", RED), ("转账", RED),
    ("irreversible", RED), ("不可逆", RED), ("覆盖", RED),
]
YELLOW_PATTERNS = [
    ("write", YELLOW), ("写文件", YELLOW), ("notify", YELLOW), ("通知", YELLOW),
    ("push", YELLOW), ("推送到手机", YELLOW), ("task", YELLOW), ("加一条任务", YELLOW),
    ("update state", YELLOW), ("改状态", YELLOW), ("mail", YELLOW),
]
GREEN_PATTERNS = [
    ("read", GREEN), ("读", GREEN), ("list", GREEN), ("query", GREEN), ("查", GREEN),
    ("health", GREEN), ("status", GREEN), ("today", GREEN), ("export", GREEN),
    ("导出", GREEN),
]

_EXPLICIT = {"read": GREEN, "write": YELLOW, "send": RED, "delete": RED, "submit": RED}

# 以"读"开头的动作（英文动词或中文）视为只读 —— 放在 YELLOW 之前判断，
# 否则 "read tasks" 会因为含 "task" 被误判成写操作。
READ_VERBS = ("read", "list", "get", "query", "show", "fetch", "check", "view", "status",
              "查", "看", "读", "列出", "查看", "获取")


def classify(action: str) -> str:
    """给一个动作定级。**保守**：关键词冲突时取更高等级；认不出来 → YELLOW。"""
    text = str(action or "").strip().lower()
    if not text:
        return YELLOW
    if text in _EXPLICIT:
        return _EXPLICIT[text]
    for needle, level in RED_PATTERNS:
        if needle in text:
            return RED
    if text.startswith(READ_VERBS):
        return GREEN
    for needle, level in YELLOW_PATTERNS:
        if needle in text:
            return YELLOW
    for needle, level in GREEN_PATTERNS:
        if needle in text:
            return GREEN
    return YELLOW


def _is_secret_key(key) -> bool:
    return any(s in str(key).lower() for s in SECRET_KEYS)


def normalize_params(params) -> dict:
    """规范化参数：去掉凭据字段、键排序、值原样（不猜类型）。"""
    if not isinstance(params, dict):
        return {"value": str(params)}
    out = {}
    for key in sorted(params, key=lambda k: str(k)):
        value = params[key]
        if _is_secret_key(key):
            out[key] = "***"
        elif isinstance(value, dict):
            out[key] = normalize_params(value)
        elif isinstance(value, list):
            out[key] = [normalize_params(v) if isinstance(v, dict) else v for v in value]
        else:
            out[key] = value
    return out


def action_fingerprint(*, tool: str, params=None, target: str = "") -> str:
    """**动作指纹**：工具名 + 目标对象 + 规范化后的参数 → 哈希。

    为什么需要它：只按"工具名"放行，意味着批准了"把 A 任务优先级改成高"，
    就能拿去改 B 任务、甚至改 A 的别的字段。指纹把一次批准**钉死在具体那个动作上**。

    只返回哈希，不返回参数本身 —— 指纹进审计日志也不会泄露明文。
    """
    import hashlib
    import json
    blob = json.dumps({"v": FINGERPRINT_VERSION, "tool": str(tool or ""),
                       "target": str(target or ""), "params": normalize_params(params or {})},
                      ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:32]


class PermissionGate:
    """待批准队列落在个人数据里；用户随时可以让它通过或拒绝。

    Phase 9 之后有三条硬规矩（都是被真问题逼出来的）：

    1. **批准绑定到具体动作**：记录里存 `fingerprint`（工具 + 目标 + 规范化参数），
       执行时必须逐字对上，否则拒绝 —— 换个参数、换个任务都算另一个动作；
    2. **状态只能单向走**：pending → approved → used（或 → denied）。
       `approve()` 不再能把 used / denied 静默改回 approved（那等于"复活已用掉的授权"）；
    3. **任何非法状态迁移都留审计**：谁想复活一条已用掉的批准，日志里看得到。
    """

    def __init__(self, data_dir=None, audit=None):
        base = data_dir or config.data_dir()
        self.col = Collection(base / "store" / "permissions.json")
        self.audit = audit

    # ---- 登记 ----
    def request(self, action: str, *, tool: str = "", detail: str = "",
                level: str | None = None, irreversible: bool = False,
                fingerprint: str = "", target: str = "") -> dict:
        lvl = level or classify(action)
        if lvl == GREEN and not irreversible:
            return {"decision": "auto", "level": GREEN, "action": action}
        rec = {"id": uid("perm"), "action": action, "tool": tool, "detail": detail,
               "level": lvl, "irreversible": bool(irreversible), "status": _PENDING,
               "fingerprint": fingerprint or "", "fingerprint_version": FINGERPRINT_VERSION,
               "target": str(target or ""), "created_at": now_iso(), "decided_at": None}
        if lvl == RED and irreversible:
            rec["note"] = "不可逆操作：必须逐次人工确认。"
        self.col.put(rec)
        return {"decision": "confirm" if lvl == YELLOW else "human", "level": lvl,
                "request_id": rec["id"], "action": action, "fingerprint": rec["fingerprint"],
                "target": rec["target"]}

    # ---- 人的决定 ----
    def approve(self, request_id: str, by: str = "user") -> dict | None:
        rec = self.col.get(request_id)
        if not rec:
            return None
        if rec.get("status") != _PENDING:
            self._note_invalid(request_id, rec, f"approve 被拒：当前状态是 {rec.get('status')}")
            return None                      # 不允许复活：已用 / 已拒 / 已批准 都不能再"批准"一次
        rec["status"] = _APPROVED
        rec["decided_at"] = now_iso()
        rec["decided_by"] = by
        return self.col.put(rec)

    def deny(self, request_id: str, by: str = "user", reason: str = "") -> dict | None:
        rec = self.col.get(request_id)
        if not rec:
            return None
        if rec.get("status") != _PENDING:
            self._note_invalid(request_id, rec, f"deny 被拒：当前状态是 {rec.get('status')}")
            return None
        rec["status"] = _DENIED
        rec["decided_at"] = now_iso()
        rec["decided_by"] = by
        rec["reason"] = reason
        return self.col.put(rec)

    # ---- 执行前校验 / 执行后消费 ----
    def check(self, request_id: str, fingerprint: str) -> dict:
        """执行前必须过这一关：状态可用 **且** 指纹逐字一致。"""
        rec = self.col.get(request_id) if request_id else None
        if not rec:
            return {"ok": False, "reason": "没有这条批准记录", "status": None}
        status = rec.get("status")
        if status == _PENDING:
            return {"ok": False, "reason": "这条批准还没被用户批准", "status": status,
                    "request_id": request_id}
        if status == _DENIED:
            return {"ok": False, "reason": "这条批准已被用户拒绝", "status": status,
                    "request_id": request_id}
        if status == _USED:
            return {"ok": False, "reason": "这条批准已经用过了（一次一用）", "status": status,
                    "request_id": request_id}
        if status != _APPROVED:
            return {"ok": False, "reason": f"批准状态不可用：{status}", "status": status,
                    "request_id": request_id}
        bound = rec.get("fingerprint") or ""
        if not bound:
            return {"ok": False, "reason": "这条批准没有绑定具体动作（旧记录）：请重新申请一次",
                    "status": status, "request_id": request_id}
        if bound != (fingerprint or ""):
            return {"ok": False, "reason": "这条批准绑定的是另一个动作（工具/目标/参数不一致）",
                    "status": status, "request_id": request_id}
        return {"ok": True, "reason": "批准有效且与本次动作一致", "status": status,
                "request_id": request_id, "bound_fingerprint": bound}

    def consume(self, request_id: str, fingerprint: str = "") -> dict | None:
        """一次授权只对**一次**动作有效：用过即作废。指纹不一致时拒绝消费。"""
        check = self.check(request_id, fingerprint) if fingerprint else \
            ({"ok": True} if self.is_approved(request_id) else {"ok": False, "reason": "未批准"})
        if not check["ok"]:
            if self.col.get(request_id):
                self._note_invalid(request_id, self.col.get(request_id),
                                   f"consume 被拒：{check['reason']}")
            return None
        rec = self.col.get(request_id)
        rec["status"] = _USED
        rec["used_at"] = now_iso()
        if fingerprint:
            rec["used_fingerprint"] = fingerprint
        return self.col.put(rec)

    def pending(self) -> list[dict]:
        return [r for r in self.col.all() if r.get("status") == _PENDING]

    def is_approved(self, request_id: str, fingerprint: str | None = None) -> bool:
        if fingerprint is None:
            rec = self.col.get(request_id)
            return bool(rec and rec.get("status") == _APPROVED)
        return self.check(request_id, fingerprint)["ok"]

    def _note_invalid(self, request_id: str, rec: dict, reason: str) -> None:
        """非法状态迁移（例如想复活一条 used 的批准）必须留下可审计的记录。"""
        if not self.audit:
            return
        self.audit.record(agent="permission-gate", request=reason,
                          decision="permission-invalid-transition", tool=rec.get("tool") or "",
                          tool_input={"request_id": request_id,
                                      "status": rec.get("status")},
                          permission=rec.get("level") or "", result=reason)

