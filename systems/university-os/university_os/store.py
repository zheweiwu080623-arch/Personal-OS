"""最小的 JSON 存储层：原子写 + 追加式 JSONL。

刻意不做的东西：数据库、ORM、迁移框架、向量索引。
一个文件一个集合，人能直接打开看 —— 可读、可迁移、可 diff。
"""
from __future__ import annotations

import json
import os
import pathlib
import time
import uuid
from datetime import datetime, timedelta, timezone

# 用户的时区（北京时间 UTC+8）。**存储一律用 UTC**（now_iso），
# 但"今天是几号"这种人看的判断必须按本地日，否则凌晨 0–8 点会算错一天。
LOCAL_TZ = timezone(timedelta(hours=8))


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def today_local() -> str:
    """本地（UTC+8）当天的日期，YYYY-MM-DD。"""
    return datetime.now(LOCAL_TZ).date().isoformat()


def uid(prefix: str = "itm") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _read_json(path: pathlib.Path, default):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return default


def _write_json(path: pathlib.Path, data) -> None:
    """原子写：先写唯一临时文件再 replace，避免半截文件与多进程撞名。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    # Windows can briefly deny replacement while another process or a scanner
    # has the destination open. Retry a small bounded number of times; never
    # escalate and never wait indefinitely.
    last_error = None
    for attempt in range(6):
        try:
            os.replace(tmp, path)
            return
        except PermissionError as exc:
            last_error = exc
            if attempt < 5:
                time.sleep(0.05 * (attempt + 1))
    try:
        tmp.unlink()
    except OSError:
        pass
    raise last_error


class Collection:
    """一组同构记录（list[dict]），按 id 索引。没有"模式"，只有约定的字段。"""

    def __init__(self, path: pathlib.Path, id_field: str = "id"):
        self.path = pathlib.Path(path)
        self.id_field = id_field

    def all(self) -> list[dict]:
        data = _read_json(self.path, [])
        return data if isinstance(data, list) else []

    def get(self, item_id: str) -> dict | None:
        for rec in self.all():
            if rec.get(self.id_field) == item_id:
                return rec
        return None

    def put(self, record: dict) -> dict:
        records = self.all()
        key = record[self.id_field]
        for i, rec in enumerate(records):
            if rec.get(self.id_field) == key:
                records[i] = record
                break
        else:
            records.append(record)
        _write_json(self.path, records)
        return record

    def replace_all(self, records: list[dict]) -> list[dict]:
        """Replace a whole collection in one atomic write.

        Batch callers use this after loading the collection once.  Keeping the
        single-record ``put`` API intact preserves compatibility while avoiding
        one full-file read/write per item in hot sync paths.
        """
        _write_json(self.path, list(records))
        return records

    def delete(self, item_id: str) -> bool:
        records = self.all()
        kept = [r for r in records if r.get(self.id_field) != item_id]
        if len(kept) == len(records):
            return False
        _write_json(self.path, kept)
        return True

    def find(self, **filters) -> list[dict]:
        out = []
        for rec in self.all():
            if all(rec.get(k) == v for k, v in filters.items()):
                out.append(rec)
        return out

    def clear(self) -> None:
        _write_json(self.path, [])


class JsonlLog:
    """只追加的日志（审计 / 事件）。永不重写，天然可回溯。"""

    def __init__(self, path: pathlib.Path):
        self.path = pathlib.Path(path)

    def append(self, record: dict) -> dict:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        return record

    def tail(self, n: int = 20) -> list[dict]:
        if not self.path.exists():
            return []
        with open(self.path, "r", encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        out = []
        for line in lines[-max(1, n):]:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return out

