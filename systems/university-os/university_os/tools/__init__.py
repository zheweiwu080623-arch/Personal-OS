"""能力层适配器：把 Cairn / Pigeon 包成统一工具。

**不许**让 University OS 直接耦合它们的内部实现 —— 这里只走它们对外的稳定接口：
  * Cairn  ：本机 HTTP 只读接口（`/api/health`、`/api/mcp/*`、`/api/capabilities/model-tools`）
  * Pigeon ：它的命令行（`python -m pigeon status --json`）
两者都不可用时，系统必须仍然能启动、能跑工作流、能过测试（降级为"离线模式"）。
"""

from .cairn import CairnAdapter
from .pigeon import PigeonAdapter

__all__ = ["CairnAdapter", "PigeonAdapter"]

