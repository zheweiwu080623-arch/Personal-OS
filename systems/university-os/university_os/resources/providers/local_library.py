"""LocalLibraryProvider —— 本地媒体库（构建指令里 Phase 5 的那个，但它今天就能用）。

为什么先做它：资源层最容易"设计得很美、但一条数据都取不到"。本地库**离线可跑、零权限风险**，
正好把 Resource 的管道先跑通 —— 而且它回答的就是真问题："我这台机器上已经有什么了？"

只读：扫注册目录里的媒体文件，抽文件名/大小/时间，按扩展名分音乐/视频/电子书/其它。
它不联网、不下载、不需要任何凭据；`get_download_options` 的语义是"本地已有，无需下载"。
"""
from __future__ import annotations

import fnmatch
import os
import pathlib

from ..provider import ProviderUnavailable, ResourceProvider
from ..schema import Resource, category_from_hint

AUDIO_EXT = (".flac", ".mp3", ".m4a", ".aac", ".wav", ".ape", ".ogg", ".opus", ".wma")
VIDEO_EXT = (".mkv", ".mp4", ".avi", ".mov", ".ts", ".m2ts", ".webm", ".flv", ".rmvb")
BOOK_EXT = (".pdf", ".epub", ".mobi", ".azw3", ".djvu", ".txt", ".md")
SOFTWARE_EXT = (".iso", ".dmg", ".msi", ".exe", ".zip", ".7z", ".rar", ".tar", ".gz")

DEFAULT_INCLUDE = AUDIO_EXT + VIDEO_EXT + BOOK_EXT + SOFTWARE_EXT
DEFAULT_EXCLUDE_DIRS = (".git", "node_modules", "__pycache__", ".scratch", "System Volume Information",
                        "$RECYCLE.BIN", "Windows", "ProgramData")


def _kind_of(suffix: str) -> tuple[str, str]:
    s = suffix.lower()
    if s in AUDIO_EXT:
        return "music", "audio"
    if s in VIDEO_EXT:
        return "anime", "video"
    if s in BOOK_EXT:
        return "book", "book"
    if s in SOFTWARE_EXT:
        return "software", "software"
    return "other", "unknown"


class LocalLibraryProvider(ResourceProvider):
    id = "local_library"
    title = "本地媒体库"
    kind = "library"

    def __init__(self, roots=None, *, include=None, exclude_dirs=None, max_files: int = 5000):
        raw = roots
        if raw is None:
            env = os.environ.get("UNIVERSITY_OS_LIBRARY_DIRS", "")
            raw = [p for p in env.split(os.pathsep) if p.strip()]
        if isinstance(raw, (str, pathlib.Path)):
            raw = [raw]
        self.roots = [pathlib.Path(str(p)).expanduser() for p in (raw or [])]
        self.include = tuple(include or DEFAULT_INCLUDE)
        self.exclude_dirs = tuple(exclude_dirs or DEFAULT_EXCLUDE_DIRS)
        self.max_files = int(max_files)

    # ---------------------------------------------------------------- 扫描
    def _files(self) -> list[pathlib.Path]:
        out: list[pathlib.Path] = []
        for root in self.roots:
            if not root.is_dir():
                continue
            for path in root.rglob("*"):
                if len(out) >= self.max_files:
                    return out
                if not path.is_file():
                    continue
                try:
                    rel_parts = {p.lower() for p in path.relative_to(root).parts}
                except ValueError:
                    continue
                if any(x.lower() in rel_parts for x in self.exclude_dirs):
                    continue
                if not any(fnmatch.fnmatch(path.name.lower(), f"*{ext}") for ext in self.include):
                    continue
                out.append(path)
        return out

    def _to_resource(self, path: pathlib.Path) -> Resource:
        category, media = _kind_of(path.suffix)
        try:
            stat = path.stat()
            size_mb = stat.st_size / (1024 * 1024)
            mtime = __import__("datetime").datetime.fromtimestamp(
                stat.st_mtime, __import__("datetime").timezone.utc).replace(
                    microsecond=0).isoformat()
        except OSError:
            size_mb, mtime = 0.0, ""
        size = (f"{size_mb / 1024:.2f} GB" if size_mb >= 1024 else f"{size_mb:.1f} MB")
        guessed_cat = category if category != "other" else category_from_hint(path.name)
        return Resource(
            id=str(path), provider=self.id, title=path.stem, category=guessed_cat,
            size=size, published_at=mtime, resource_url=path.as_uri(),
            download_available=True,
            # 本地已有的文件：授权是"你自己的盘"，版权状态仍按未知记（不替用户判版权）
            authorization_status="authorized", copyright_status="unknown",
            extra={"path": str(path), "media": media, "ext": path.suffix.lower(),
                   "bytes": int(size_mb * 1024 * 1024)},
        )

    # ---------------------------------------------------------------- 六个方法
    def search(self, query: str, filters: dict | None = None) -> list[Resource]:
        if not self.roots:
            raise ProviderUnavailable(
                "还没有注册本地媒体库目录 —— 设环境变量 UNIVERSITY_OS_LIBRARY_DIRS"
                "（分号分隔），或在创建 Provider 时传 roots。")
        filters = dict(filters or {})
        needle = str(query or "").lower()
        cat = str(filters.get("category") or "")
        media = str(filters.get("media") or "")
        hits = []
        for path in self._files():
            if needle and needle not in self._scan_text(path):
                continue
            resource = self._to_resource(path)
            if cat and resource.category != cat:
                continue
            if media and resource.extra.get("media") != media:
                continue
            hits.append(resource)
        hits.sort(key=lambda r: (r.category, r.title.lower()))
        return hits

    def _scan_text(self, path: pathlib.Path) -> str:
        """可搜文本 = 相对注册根的那一段路径（小写，用 `/` 连接，含文件名）。

        为什么带上目录：用户是按主题找东西的 —— "托福"、"电子书"、"第四周" 往往只出现在
        文件夹名里。只用文件名会给出"明明有却搜不到"的假否定。
        用**相对**路径而不是绝对路径，是为了避免拿 `Users` / 盘符这类公共片段命中一切。
        """
        rel = ""
        for root in self.roots:
            try:
                rel = path.relative_to(root).as_posix()
                break
            except ValueError:
                continue
        return (rel or path.name).lower()

    def get_resource(self, resource_id: str) -> Resource | None:
        path = pathlib.Path(str(resource_id))
        return self._to_resource(path) if path.is_file() else None

    def get_metadata(self, resource_id: str) -> dict:
        path = pathlib.Path(str(resource_id))
        if not path.is_file():
            raise ProviderUnavailable(f"本地没有这个文件：{resource_id}")
        resource = self._to_resource(path)
        return {"resource": resource.to_dict(), "source": "local-filesystem",
                "note": "只有文件系统层面的元数据（名称/大小/时间）；音频内嵌标签未解析。"}

    def get_account_status(self) -> dict:
        files = self._files()
        by_cat: dict[str, int] = {}
        total = 0
        for path in files:
            resource = self._to_resource(path)
            by_cat[resource.category] = by_cat.get(resource.category, 0) + 1
            total += int(resource.extra.get("bytes") or 0)
        return {"ok": True, "roots": [str(r) for r in self.roots],
                "files": len(files), "by_category": by_cat,
                "total_size_gb": round(total / (1024 ** 3), 2) if total else 0.0,
                "note": "这是「本地库现状」，不是账号；本地库没有登录概念。"}

    def get_download_options(self, resource_id: str) -> dict:
        path = pathlib.Path(str(resource_id))
        exists = path.is_file()
        return {
            "resource_id": str(resource_id),
            "options": ([{"kind": "open_local", "url": path.as_uri(),
                          "note": "本地已有，直接打开/播放即可。", "executed": False}]
                        if exists else []),
            "gates": {},
            "download_available": exists,
            "authorization_status": "authorized" if exists else "unknown",
            "copyright_status": "unknown",
            "auto_download": False,
            "note": "本地文件不需要下载；版权状态仍记为 unknown（系统不替用户判断版权）。",
        }

    def health_check(self) -> dict:
        ready = [r for r in self.roots if r.is_dir()]
        return {"ok": bool(ready), "roots": [str(r) for r in self.roots],
                "existing_roots": [str(r) for r in ready],
                "detail": (f"{len(ready)} 个目录可用" if ready
                           else "没有可用的媒体库目录（设 UNIVERSITY_OS_LIBRARY_DIRS）")}
