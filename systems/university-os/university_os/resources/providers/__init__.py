"""具体 Provider。每个来源一个文件，都实现 ResourcesProvider 的六个方法。"""

from .local_library import LocalLibraryProvider  # noqa: F401
from .sjtu_grape import SJTUGrapeProvider  # noqa: F401

__all__ = ["SJTUGrapeProvider", "LocalLibraryProvider"]

