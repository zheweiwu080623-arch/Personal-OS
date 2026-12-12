"""Resource Schema —— 规范化之后的"一条资源"。

字段按构建指令给的清单；两个状态字段是**刻意**默认 `unknown` 的：

  * `authorization_status` —— 我有没有得到下载/使用的授权
      authorized / not_authorized / unknown / requires_user_confirmation
  * `copyright_status` —— 版权状态
      unknown / public_domain / open_license / licensed / all_rights_reserved

**"站内 Free" 不是授权**：它只表示"不计你的下载量"（分享率维度），与版权无关。
所以任何下载动作的默认值都是 `requires_user_confirmation`。
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

RESOURCE_CATEGORIES = ("anime", "music", "book", "course", "software", "other")

AUTHORIZATION_STATUSES = ("authorized", "not_authorized", "unknown",
                          "requires_user_confirmation")
COPYRIGHT_STATUSES = ("unknown", "public_domain", "open_license", "licensed",
                      "all_rights_reserved")

DEFAULT_AUTHORIZATION = "unknown"
DEFAULT_COPYRIGHT = "unknown"


@dataclass
class Resource:
    id: str
    provider: str
    title: str
    category: str = "other"
    size: str = ""
    quality: str = ""
    codec: str = ""
    audio: str = ""
    subtitle: str = ""
    seeders: int = 0
    leechers: int = 0
    published_at: str = ""
    resource_url: str = ""
    download_available: bool = False
    authorization_status: str = DEFAULT_AUTHORIZATION
    copyright_status: str = DEFAULT_COPYRIGHT
    extra: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.category not in RESOURCE_CATEGORIES:
            self.category = "other"
        if self.authorization_status not in AUTHORIZATION_STATUSES:
            self.authorization_status = DEFAULT_AUTHORIZATION
        if self.copyright_status not in COPYRIGHT_STATUSES:
            self.copyright_status = DEFAULT_COPYRIGHT

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def is_downloadable_without_confirmation(self) -> bool:
        """只有**明确授权**且不涉及版权疑虑时才算"可以不经确认"。"""
        return (self.download_available
                and self.authorization_status == "authorized"
                and self.copyright_status in ("public_domain", "open_license"))


def category_from_hint(text: str) -> str:
    """从标题/分类串猜一个粗类别（**只是提示**，猜不出就 other）。"""
    t = (text or "").lower()
    table = {
        "anime": ("动画", "番剧", "anime", "bdrip", "webrip", "tva", "字幕组"),
        "music": ("音乐", "music", "flac", "album", "专辑", "ost", "hires"),
        "book": ("ebook", "电子书", "pdf", "epub", "mobi", "azw3", "今日荐书"),
        "course": ("课程", "讲座", "lecture", "公开课", "mit", "udemy", "教程", "讲义"),
        "software": ("软件", "iso", "matlab", "solidworks", "adobe", "windows", "macos"),
    }
    for cat, keys in table.items():
        if any(k in t for k in keys):
            return cat
    return "other"

