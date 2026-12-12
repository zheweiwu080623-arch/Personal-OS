"""适配器工厂：来源登记表里的 `adapter` 字段 → 具体的 SourceAdapter 实例。"""
from __future__ import annotations

from .agent_action import AgentActionAdapter
from .base import AdapterUnavailable, SourceAdapter
from .calendar import CalendarAdapter
from .cairn_canvas import CairnCanvasAdapter
from .device import DeviceAdapter
from .device_inbox import DeviceInboxAdapter
from .email import EmailAdapter
from .exported_messages import ExportedMessagesAdapter
from .filesystem import FilesystemAdapter
from .git import GitAdapter
from .github import GitHubAdapter
from .synthetic import SyntheticAdapter
from .user_input import UserInputAdapter

# `adapter` 名字 → 类。新增来源只改这里，同步引擎不用动（这就是分层的意义）。
ADAPTERS = {
    "filesystem": FilesystemAdapter,
    "git": GitAdapter,
    "github": GitHubAdapter,
    "email": EmailAdapter,
    "calendar": CalendarAdapter,
    "cairn-canvas": CairnCanvasAdapter,
    "agent-action": AgentActionAdapter,
    "user-input": UserInputAdapter,
    "device": DeviceAdapter,
    "device-inbox": DeviceInboxAdapter,
    "exported-messages": ExportedMessagesAdapter,
    "synthetic": SyntheticAdapter,
}

# 每个适配器默认的 source_type（登记时可以覆盖）
DEFAULT_SOURCE_TYPE = {
    "filesystem": "FILESYSTEM",
    "git": "GIT",
    "github": "GITHUB",
    "email": "EMAIL",
    "calendar": "CALENDAR",
    "cairn-canvas": "EXTERNAL_API",
    "agent-action": "AGENT",
    "user-input": "USER",
    "device": "DEVICE",
    "device-inbox": "DEVICE",
    "adb-starnote": "DEVICE",
    "exported-messages": "EXTERNAL_API",
    "synthetic": "EXTERNAL_API",
}


def adapter_names() -> list[str]:
    return sorted(set(ADAPTERS) | {"adb-starnote"})


def build_adapter(source: dict, *, context=None) -> SourceAdapter:
    name = str((source or {}).get("adapter") or "")
    if name == "adb-starnote":
        # Lazy import avoids a package-initialization cycle: device_adb imports
        # SourceAdapter from this package, while this registry is still loading.
        from ...device_adb import ADBStarNoteAdapter
        return ADBStarNoteAdapter(source, context=context)
    if name not in ADAPTERS:
        raise KeyError(f"未知适配器：{name}（可用：{', '.join(adapter_names())}）")
    return ADAPTERS[name](source, context=context)


__all__ = ["ADAPTERS", "DEFAULT_SOURCE_TYPE", "adapter_names", "build_adapter",
           "SourceAdapter", "AdapterUnavailable"]

