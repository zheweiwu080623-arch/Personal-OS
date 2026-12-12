"""Codex desktop state adapter (read-only).

Pigeon can append a mail instruction into an existing Codex conversation
("同步会话"). Showing *which* conversation means resolving a thread id to its
title, which lives in Codex's own state database:

    ~/.codex/state_5.sqlite  ->  threads(id, name, title, ...)

This adapter mirrors what `pigeon.py` already does (`codex_thread_title`,
`codex_visible_ids`) so the new display layer produces the identical line.
Everything here is opened read-only; Pigeon never writes Codex state.
"""
from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path


def codex_home() -> Path:
    return Path(os.environ.get("CODEX_HOME") or (Path.home() / ".codex"))


def state_db() -> Path | None:
    path = codex_home() / "state_5.sqlite"
    return path if path.is_file() else None


def thread_title(thread_id: str) -> str | None:
    """Title of a conversation, or None when it cannot be resolved."""
    path = state_db()
    if path is None or not thread_id:
        return None
    try:
        con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    except sqlite3.Error:
        return None
    try:
        row = con.execute(
            "SELECT COALESCE(NULLIF(name, ''), title, '') AS title FROM threads WHERE id = ?",
            (thread_id,),
        ).fetchone()
    except sqlite3.Error:
        return None
    finally:
        con.close()
    if not row:
        return None
    return " ".join((row[0] or "").split()) or None


def visible_ids() -> set[str]:
    """Conversation ids the desktop app shows in its sidebar."""
    ids: set[str] = set()
    state = codex_home() / ".codex-global-state.json"
    if not state.is_file():
        return ids
    try:
        data = json.loads(state.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError):
        return ids
    for value in data.get("projectless-thread-ids") or []:
        ids.add(str(value))
    for value in data.get("thread-project-assignments") or {}:
        ids.add(str(value))
    return ids


def sync_thread_line(cfg: dict) -> str:
    """The exact `同步会话：…` line `pigeon.py --status` prints."""
    sync = str(((cfg.get("agent") or {}).get("sync_thread") or "")).strip()
    if not sync:
        return "同步会话：关（每封邮件各自独立；用 --threads / --bind-thread 打开）"
    title = thread_title(sync) or "（这个会话在 Codex 里已经找不到了）"
    return f"同步会话：{title}　{sync}"
