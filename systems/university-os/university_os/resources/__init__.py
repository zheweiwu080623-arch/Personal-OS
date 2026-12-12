"""Resource Layer —— 个人媒体/资源层（Phase 7）。

这一层回答一个问题：**"我手上（被授权）能拿到的资源里，有没有我想要的？"**

三层职责分得很清楚：

    ResourceProvider   一个来源的能力（搜索 / 详情 / 账号状态 / 下载选项 / 体检）
    Resource           规范化之后的资源条目（含 authorization_status / copyright_status）
    LocalBridge        浏览器桥：页面由**用户的浏览器**抓、经桥交给 OS，OS 从不接触凭据

四条不变量：
  1. **不持有凭据**：Provider 不接收、不保存、不传用户名/密码；只读"桥送来的页面"或本地文件；
  2. **不自动下载**：`get_download_options()` 只返回选项与门槛，任何真的下载都要用户确认；
  3. **不假装有**：拿不到就说拿不到（`ProviderUnavailable`），绝不编造资源；
  4. **授权与版权分开记**：`authorization_status` / `copyright_status` 默认 `unknown`，
     "站内 Free" 只是分享率口径，**不等于**版权许可。
"""

from .schema import (AUTHORIZATION_STATUSES, COPYRIGHT_STATUSES, Resource,  # noqa: F401
                     RESOURCE_CATEGORIES)
from .provider import (ProviderRegistry, ProviderUnavailable, ResourceProvider)  # noqa: F401
from .bridge import LocalBridge  # noqa: F401

__all__ = ["Resource", "RESOURCE_CATEGORIES", "AUTHORIZATION_STATUSES", "COPYRIGHT_STATUSES",
           "ResourceProvider", "ProviderRegistry", "ProviderUnavailable", "LocalBridge"]

