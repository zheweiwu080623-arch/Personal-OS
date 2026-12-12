"""路径与运行时配置。

**唯一原则**：system code 与 personal data 必须分离。
  * 代码 / schema：`university_os/`（本包）
  * 个人数据：`UNIVERSITY_OS_DATA` 指向的目录，默认是项目根的 `personal/`
所以"导出 / 备份 / 迁移 / 删除个人数据"= 对整个 `personal/` 目录做一次操作。
"""
from __future__ import annotations

import os
import pathlib

# 项目根（outputs/university-os/）
ROOT = pathlib.Path(__file__).resolve().parent.parent


def data_dir() -> pathlib.Path:
    """个人数据目录（单一目录，整体可导出 / 可删除）。"""
    raw = os.environ.get("UNIVERSITY_OS_DATA")
    d = pathlib.Path(raw).expanduser() if raw else ROOT / "personal"
    d.mkdir(parents=True, exist_ok=True)
    return d


def store_dir() -> pathlib.Path:
    d = data_dir() / "store"
    d.mkdir(parents=True, exist_ok=True)
    return d


def integrations() -> dict:
    """`personal/integrations.json` 的内容（**所有本机路径都从这里读**）。

    本机路径（导出文件在哪、动画落在哪个盘）属于**个人数据**，不许写死进代码 ——
    有一条测试专门盯这件事。所以模块只按 key 去这里取，取不到就如实说"没配置"。
    环境变量 `UNIVERSITY_OS_<KEY 大写>` 可以覆盖单个键（方便临时试）。
    """
    import json
    path = data_dir() / "integrations.json"
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def path_setting(key: str) -> str:
    raw = os.environ.get(f"UNIVERSITY_OS_{key.upper()}")
    if raw:
        return str(raw)
    value = integrations().get(key)
    return str(value) if value else ""


def audit_dir() -> pathlib.Path:
    d = data_dir() / "audit"
    d.mkdir(parents=True, exist_ok=True)
    return d


def out_dir() -> pathlib.Path:
    """工作流产出的简报落在这里（也属于个人数据）。"""
    d = data_dir() / "outbox"
    d.mkdir(parents=True, exist_ok=True)
    return d


def store_path(name: str) -> pathlib.Path:
    return store_dir() / f"{name}.json"


def scratch_dir() -> pathlib.Path:
    """临时工作目录 —— **显式决定**，不让它散落到项目根。

    为什么需要这个：在受限沙箱里 `%TEMP%` 可能不可写（或没传进子进程），
    这时 Python 的 `tempfile` 会退化成"当前目录"，于是测试目录就散在代码旁边。
    顺序：系统 TEMP/TMP/TMPDIR（**先真写一次探针确认可写**）→ 项目内 `.scratch/`。
    """
    for key in ("TEMP", "TMP", "TMPDIR"):
        raw = os.environ.get(key)
        if not raw:
            continue
        candidate = pathlib.Path(raw)
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            probe = candidate / f".uos-write-probe-{os.getpid()}"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            return candidate
        except OSError:
            continue
    fallback = ROOT / ".scratch"
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback


def make_scratch(prefix: str) -> pathlib.Path:
    """建一个临时目录（测试与自测专用，跑完可以直接删）。"""
    import tempfile
    return pathlib.Path(tempfile.mkdtemp(prefix=prefix, dir=str(scratch_dir())))


def audit_path() -> pathlib.Path:
    return audit_dir() / "audit.jsonl"


# ---- 外部系统（只读接入；没有它们系统照样能跑） ----
def codex_home() -> pathlib.Path:
    raw = os.environ.get("CODEX_HOME")
    return pathlib.Path(raw).expanduser() if raw else pathlib.Path.home() / ".codex"


def sessions_dir() -> pathlib.Path:
    return codex_home() / "sessions"


CAIRN_URL = os.environ.get("CAIRN_URL", "http://127.0.0.1:3210")


def pigeon_dir() -> pathlib.Path | None:
    """Pigeon 的位置**不进代码** —— 它在别人的机器上是另一条路径。
    优先环境变量 `PIGEON_DIR`，其次个人数据目录里的 `integrations.json`。
    两者都没有 → 返回 None，适配器如实报告"未配置"，系统照常运行。
    """
    raw = os.environ.get("PIGEON_DIR")
    if raw:
        return pathlib.Path(raw).expanduser()
    cfg = data_dir() / "integrations.json"
    try:
        if cfg.exists():
            import json
            data = json.loads(cfg.read_text(encoding="utf-8"))
            value = (data or {}).get("pigeon_dir")
            if value:
                return pathlib.Path(str(value)).expanduser()
    except (OSError, ValueError):
        return None
    return None

