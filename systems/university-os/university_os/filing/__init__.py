"""Filing Plugin —— 把"平板上发来的邮件附件"按名字放进对应的文件夹。

它不是新的"智能功能"，而是把已经存在的一条通路补完：

    平板 → 邮件（带附件）→ 中转邮箱 → Pigeon 落盘 inbox_files/<日期>/
        ↓  本插件
    按文件名判断"这属于哪一类" → 放进**已经存在**的那个文件夹
        ↓
    留痕：ledger（归档台账）+ 审计 + 事件 + 证据（file_filed）

四条纪律：
  1. **规则写在个人数据里**（`personal/filing_rules.json`），代码里不出现任何个人路径；
  2. **默认只预览**（dry-run），`--apply` 才动文件；默认**复制**而不是移动；
  3. **不覆盖**：目标已存在 → 改名加序号（可配 skip / overwrite，但 overwrite 要显式选）；
  4. **不猜**：没有规则命中 → 进 `_未分类/`，并明说"没匹配上"，不硬塞一个位置。
"""

from .filer import AttachmentFiler, PlanItem      # noqa: F401
from .rules import FilingRule, RuleSet            # noqa: F401

__all__ = ["AttachmentFiler", "PlanItem", "FilingRule", "RuleSet"]

