"""Personal University OS V1 —— 个人上下文 / 记忆 / 状态 / 编排 / 能力层。

设计边界（见仓库根 ARCHITECTURE.md）：
  * 本包是 **system code**，里面**不允许**出现任何真实个人数据；
  * 全部个人数据落在 `personal/`（默认，可用环境变量 UNIVERSITY_OS_DATA 改）；
  * 只依赖 Python 标准库 —— 无向量库、无图数据库、无框架、无外网。
"""

__version__ = "1.0.0"

