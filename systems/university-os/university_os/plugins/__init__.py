"""插件目录 —— 挂在 University OS 上的独立小功能。

每个插件是一个自包含模块：自己的规则文件、自己的命令、自己的测试。
它们共用主系统已经建好的四件事：**权限层 / 审计 / 证据 / 个人数据目录**。
"""

from . import attachment_router  # noqa: F401

PLUGINS = {"attachment-router": attachment_router}

__all__ = ["attachment_router", "PLUGINS"]

