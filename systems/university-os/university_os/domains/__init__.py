"""生活领域视图（academics / research / projects / opportunities / life）。

这些不是新基础设施 —— 它们只是"按领域看同一个 Context / 状态"，避免信息孤岛：
每周回顾、决策、机会评估都从同一份数据出发，只是换一个切面。
"""

from . import academics, life, opportunities, projects, research

ALL = [academics, research, projects, opportunities, life]

__all__ = ["academics", "research", "projects", "opportunities", "life", "ALL"]

