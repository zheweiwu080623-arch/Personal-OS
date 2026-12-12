"""Tool Registry —— 所有外部能力都从这里进。

每个工具至少描述：name / purpose / input / output / risk_level / permission_required /
reversible / audit_required。
执行路径统一为：**Registry → PermissionGate → Tool → Audit**。
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict

from . import permissions
# 这些字段的值在写审计前一律打码 —— 审计日志不该成为新的泄密面。
# 清单放在 permissions.py，因为"动作指纹"也必须忽略凭据字段（两处只能有一份真相）。
SECRET_KEYS = permissions.SECRET_KEYS


def redact(value):
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if any(s in str(k).lower() for s in SECRET_KEYS):
                out[k] = "***"
            else:
                out[k] = redact(v)
        return out
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


@dataclass
class ToolDescriptor:
    name: str
    purpose: str
    input_schema: dict = field(default_factory=dict)
    output: str = ""
    risk_level: str = permissions.YELLOW
    permission_required: bool = True
    reversible: bool = True
    audit_required: bool = True
    source: str = "local"          # local / cairn / pigeon

    def as_dict(self) -> dict:
        return asdict(self)


class ToolNotFound(KeyError):
    pass


class ToolRegistry:
    def __init__(self, gate=None, audit=None):
        self._tools: dict[str, tuple[ToolDescriptor, object]] = {}
        self.gate = gate
        self.audit = audit

    def register(self, descriptor: ToolDescriptor, impl) -> None:
        if descriptor.risk_level not in (permissions.GREEN, permissions.YELLOW, permissions.RED):
            raise ValueError(f"未知风险等级：{descriptor.risk_level}")
        self._tools[descriptor.name] = (descriptor, impl)

    def names(self) -> list[str]:
        return sorted(self._tools)

    def describe(self, name: str) -> ToolDescriptor:
        if name not in self._tools:
            raise ToolNotFound(name)
        return self._tools[name][0]

    def listing(self) -> list[dict]:
        return [self._tools[n][0].as_dict() for n in self.names()]

    def invoke(self, name: str, payload: dict | None = None, *, agent: str = "orchestrator",
               request: str = "", approval_id: str | None = None) -> dict:
        """统一入口：权限 → 执行 → 审计。

        Phase 9 起，批准**绑定到具体动作**（工具 + 目标 + 规范化参数 = 指纹）：
        * 只有"指纹逐字一致 + 状态是 approved"才放行；
        * 放行时**先消费**再执行（一次一用，崩了也不能重放）；
        * 没有可用批准时才登记新的待批准记录 —— 成功执行不会留下孤立 pending。
        """
        if name not in self._tools:
            raise ToolNotFound(name)
        desc, impl = self._tools[name]
        payload = dict(payload or {})
        fingerprint = permissions.action_fingerprint(tool=name, params=payload)
        permission = {"decision": "auto", "level": permissions.GREEN}
        # 纵深防御：只要标了 RED，就必须走权限层 —— 哪怕模块把 permission_required 写成了 false
        if desc.permission_required or desc.risk_level == permissions.RED:
            check = self.gate.check(approval_id, fingerprint) if approval_id \
                else {"ok": False, "reason": "没有提供 approval_id"}
            if check["ok"]:
                permission = {"decision": "approved", "level": desc.risk_level,
                              "approval_id": approval_id, "fingerprint": fingerprint,
                              "request_id": check.get("request_id")}
                self.gate.consume(approval_id, fingerprint)     # 先消费，再执行
            else:
                # 只在"调用方根本没给批准"时登记新的待批准；
                # 给了一条不可用/不匹配的批准时只拒绝 —— 否则重放旧批准会刷出一堆无意义的 pending。
                if approval_id:
                    permission = {"decision": "rejected", "level": desc.risk_level,
                                  "reason": check["reason"], "request_id": None}
                else:
                    permission = self.gate.request(desc.name, tool=desc.name, target=name,
                                                   detail=redact(payload),
                                                   level=desc.risk_level,
                                                   irreversible=not desc.reversible,
                                                   fingerprint=fingerprint)
                if self.audit and desc.audit_required:
                    self.audit.record(agent=agent, request=request, decision="blocked-permission",
                                      tool=name, tool_input=redact(payload),
                                      permission=permission["level"], result=check["reason"])
                return {"ok": False, "blocked": True, "permission": permission,
                        "reason": check["reason"],
                        "message": f"需要用户确认（{permission['level']}）：{desc.purpose}"
                                   f"（{check['reason']}）"}
        safe_payload = redact(payload)
        try:
            result = impl(**payload)
            ok = True
        except Exception as exc:                      # 工具失败必须如实返回，不静默
            result = {"error": f"{type(exc).__name__}: {exc}"}
            ok = False
        if self.audit and desc.audit_required:
            self.audit.record(agent=agent, request=request,
                              decision="executed" if ok else "tool-failed",
                              tool=name, tool_input=safe_payload, tool_output=redact(result),
                              permission=permission.get("level", ""),
                              result="ok" if ok else result.get("error", "failed"))
        return {"ok": ok, "result": result, "permission": permission}

