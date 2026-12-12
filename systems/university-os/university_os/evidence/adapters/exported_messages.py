"""Read explicitly exported Feishu/WeChat messages without screen scraping.

Supported inputs are bounded JSON, JSONL or UTF-8 text files.  The adapter keeps
only a short excerpt and message metadata, not the original export or the whole
conversation.  It never accesses an account or captures the screen.
"""
from __future__ import annotations

import hashlib
import json
import pathlib

from ...store import now_iso
from ..model import Evidence
from .base import AdapterUnavailable, SourceAdapter


class ExportedMessagesAdapter(SourceAdapter):
    source_type = "EXTERNAL_API"
    name = "exported-messages"

    def discover(self) -> dict:
        files = self._files()
        if not files:
            return {"available": False,
                    "detail": "scope.files / scope.dirs 未声明或没有可读导出文件"}
        return {"available": True,
                "detail": f"找到 {len(files)} 个显式导出文件；只读信封与短摘录",
                "scope": self.scope}

    def pull(self) -> list[dict]:
        max_files = max(1, min(100, int(self.scope.get("max_files") or 20)))
        max_bytes = max(512, min(1024 * 1024, int(self.scope.get("max_bytes") or 262144)))
        max_chars = max(80, min(1000, int(self.scope.get("max_chars") or 280)))
        app = str(self.scope.get("app") or "exported-message")
        facts = []
        for path in self._files()[:max_files]:
            try:
                raw = path.read_bytes()[:max_bytes]
                text = raw.decode("utf-8", "replace")
            except OSError as exc:
                raise AdapterUnavailable(f"读不到导出文件 {path}: {exc}") from exc
            rows = _rows(path, text)
            for index, item in enumerate(rows):
                message = str(item.get("text") or item.get("content") or "").strip()
                if not message:
                    continue
                message_id = str(
                    item.get("id") or item.get("message_id") or
                    hashlib.sha256(
                        f"{path}|{index}|{message}".encode("utf-8")
                    ).hexdigest()[:20]
                )
                title = str(item.get("title") or item.get("subject") or "").strip()
                sender = str(item.get("sender") or item.get("from") or "").strip()
                observed = str(item.get("timestamp") or item.get("at") or "").strip()
                if not observed:
                    observed = now_iso()
                subject = title or message
                excerpt = " ".join(message.split())
                if len(excerpt) > max_chars:
                    excerpt = excerpt[: max_chars - 1] + "…"
                facts.append({
                    "subject": subject[:180],
                    "event": "message_received",
                    "data": {
                        "message_id": message_id,
                        "sender": sender[:120],
                        "app": app,
                        "title": title[:180],
                        "text_excerpt": excerpt,
                        "channel": str(item.get("chat") or item.get("channel") or "")[:120],
                    },
                    "timestamp": observed,
                    "token": f"{path}:{message_id}",
                })
        return facts

    def normalize(self, raw: dict) -> Evidence:
        return Evidence(
            source=self.source_id, source_type=self.source_type,
            subject=raw["subject"], event=raw["event"], data=raw.get("data") or {},
            timestamp=raw.get("timestamp") or now_iso(),
            confidence="MEDIUM",
            provenance={
                "adapter": self.name,
                "token": raw.get("token"),
                "export_only": True,
                "raw_content_retained": False,
            },
            **self.default_links(raw),
        )

    def _files(self) -> list[pathlib.Path]:
        include = tuple(str(x).lower() for x in
                        (self.scope.get("include") or [".json", ".jsonl", ".txt", ".md"]))
        cap = max(1, min(100, int(self.scope.get("max_files") or 20)))
        out = []
        for raw in self.scope.get("files") or []:
            path = pathlib.Path(str(raw)).expanduser()
            if path.is_file() and _included(path, include):
                out.append(path)
        for raw in self.scope.get("dirs") or []:
            root = pathlib.Path(str(raw)).expanduser()
            if not root.is_dir():
                continue
            for path in sorted(root.rglob("*")):
                if len(out) >= cap:
                    return _unique(out)
                if path.is_file() and _included(path, include):
                    out.append(path)
        return _unique(out)[:cap]


def _rows(path: pathlib.Path, text: str) -> list[dict]:
    if path.suffix.lower() in (".jsonl",):
        out = []
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(item, dict):
                out.append(item)
        return out
    if path.suffix.lower() == ".json":
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            return []
        if isinstance(payload, list):
            return [x for x in payload if isinstance(x, dict)]
        if isinstance(payload, dict):
            for key in ("messages", "items", "data"):
                rows = payload.get(key)
                if isinstance(rows, list):
                    return [x for x in rows if isinstance(x, dict)]
            return [payload]
        return []
    return [{"title": path.stem, "text": text, "timestamp": now_iso()}]


def _included(path: pathlib.Path, suffixes: tuple[str, ...]) -> bool:
    return not suffixes or path.suffix.lower() in suffixes


def _unique(rows: list[pathlib.Path]) -> list[pathlib.Path]:
    seen, out = set(), []
    for path in rows:
        key = str(path.resolve()).lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(path)
    return out
