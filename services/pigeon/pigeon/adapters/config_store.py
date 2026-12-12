"""Config + state adapters.

Read-only on purpose: the display layer must never be the thing that mutates
state. Everything here is opened with `mode=ro` so a ViewModel build cannot
lock the live Pigeon loop or bump a counter.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path


class ConfigError(RuntimeError):
    pass


def pigeon_root() -> Path:
    """[PIGEON_SOURCE_ROOT] — the folder that holds pigeon.py, the config and the state db."""
    return Path(__file__).resolve().parent.parent.parent


_SCRIPT_DEFAULTS: dict | None = None


def script_defaults() -> dict:
    """从同一目录的 `pigeon.py` 里取 `default_config()` —— **默认值只留一份**。

    为什么要这么绕：包名（`pigeon/`）和脚本名（`pigeon.py`）撞车，不能直接 import；
    但把默认值抄一份到包里迟早会漂移 —— 2026-10-02 就踩到了：脚本那边新增了
    `routes` / `notify` / `fallback` 三个默认键，脚本读配置时会合并默认值所以看得见，
    而显示层（这个包）只读文件 → 同一份配置两边显示不一样（parity 测试当场抓到）。

    这里按**路径**把脚本当模块跑一次、只取它的 default_config()；取不到就返回 {}，
    行为退回"只看文件"（宁可与以前一样，也不要抛错把显示层弄挂）。
    """
    global _SCRIPT_DEFAULTS
    if _SCRIPT_DEFAULTS is not None:
        return _SCRIPT_DEFAULTS
    out: dict = {}
    try:
        import importlib.util
        script = Path(__file__).resolve().parents[2] / "pigeon.py"
        if script.is_file():
            spec = importlib.util.spec_from_file_location("pigeon_script_defaults", script)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)                     # 只执行定义，main() 在 __main__ 保护里
            out = dict(mod.default_config() or {})
    except Exception:                                        # noqa: BLE001
        out = {}
    _SCRIPT_DEFAULTS = out
    return out


def load_config(path: Path | None = None) -> dict:
    target = Path(path) if path else pigeon_root() / "pigeon.config.json"
    if not target.is_file():
        raise ConfigError(f"找不到配置文件：{target}")
    try:
        from_file = json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"配置文件不是合法 JSON：{exc}") from exc
    for key in ("imap", "smtp", "allow_senders", "agent", "paths"):
        if key not in from_file:
            raise ConfigError(f"配置缺少必需字段：{key}")
    # 合并顺序与脚本的 load_config() 一致：**默认值打底，文件覆盖**（字典逐层合并）。
    merged = script_defaults()
    for key, value in from_file.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = {**merged[key], **value}
        else:
            merged[key] = value
    return merged


def resolve_path(value: str, root: Path | None = None) -> Path:
    path = Path(value)
    return path if path.is_absolute() else (root or pigeon_root()) / path


class StateReader:
    """Read-only view of the messages table."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.conn: sqlite3.Connection | None = None

    def __enter__(self) -> "StateReader":
        if not self.path.is_file():
            raise FileNotFoundError(f"找不到状态库：{self.path}")
        self.conn = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True, timeout=10)
        self.conn.row_factory = sqlite3.Row
        return self

    def __exit__(self, *exc) -> None:
        if self.conn is not None:
            self.conn.close()
            self.conn = None

    def summary(self, limit: int = 15) -> list[dict]:
        rows = self.conn.execute(
            "SELECT msgid, sender, subject, status, attempts, thread_id, updated_at "
            "FROM messages ORDER BY updated_at DESC LIMIT ?",
            (limit,),
        )
        return [dict(r) for r in rows]

    def recent_spend(self, limit: int = 10) -> list[dict]:
        rows = self.conn.execute(
            "SELECT subject, status, cost_cny, tokens_in, tokens_cached, tokens_out, finished_ts "
            "FROM messages WHERE finished_ts IS NOT NULL ORDER BY finished_ts DESC LIMIT ?",
            (limit,),
        )
        return [dict(r) for r in rows]

    def spent_since(self, since_ts: float) -> float:
        row = self.conn.execute(
            "SELECT COALESCE(SUM(cost_cny), 0) AS total FROM messages "
            "WHERE finished_ts IS NOT NULL AND finished_ts >= ?",
            (since_ts,),
        ).fetchone()
        return float(row["total"] or 0.0)
