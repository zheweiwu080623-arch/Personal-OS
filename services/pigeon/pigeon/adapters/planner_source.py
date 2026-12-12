"""PlannerSource —— 从 Planner 取数据的三级通道（P1-6）。

背景：以前 Pigeon 的「每周论文精选」作业是**直接打开 Planner 的 SQLite 文件、自己写 SQL**。
那意味着 Planner 的库一改名/换位置，Pigeon 就静默读不到数据（不报错，只是结果变空）。

现在的取数顺序：
    1. HTTP   —— GET /api/export/notifications?source=arxiv&days=7（Planner 在跑时最准）
    2. 快照   —— Planner 写出的 planner-notifications.v1.json（Planner 没跑时的兜底）
    3. SQLite —— 只读排障通道，必须显式打开（--allow-sqlite / allow_sqlite=True）

导出内容带 `exported_at`，超过 `max_stale_hours` 视为过期：默认继续往下一级找；
三级都不新鲜时，返回最后一份并把 `stale=True` 标出来（除非 allow_stale=False）。
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sqlite3
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_BASE_URL = "http://127.0.0.1:3210"
# 离线快照目录（Cairn 没在跑时的兜底）。Cairn 把 planner-notifications.v1.json 写到
# **它自己的 <数据目录>/export/** 下，所以这里指向那份导出。
# 优先级：环境变量 PIGEON_PLANNER_EXPORT > 作业里 source.export_dir > 这里的默认值
# （默认值按"当前用户桌面上有个 Cairn 目录"来猜，**不写死任何用户名**；
#   换机器/换布局就配环境变量或作业字段）。
DEFAULT_EXPORT = Path(os.environ.get("PIGEON_PLANNER_EXPORT")
                      or (Path.home() / "Desktop" / "Cairn" / "data" / "export"))

# SQLite 排障通道的默认查询（与旧配置里的 SQL 等价，只是不再写进配置）
DEBUG_SQL = ("SELECT title AS 标题, message AS 详情, url AS 链接, trigger_at AS 时间 "
             "FROM notifications WHERE source LIKE ? ORDER BY created_at DESC LIMIT ?")


@dataclass
class SourceItem:
    title: str
    message: str = ""
    url: str | None = None
    trigger_at: str | None = None
    source: str = ""
    external_id: str | None = None

    def as_block(self, index: int) -> str:
        pairs = [f"标题：{self.title}", f"详情：{self.message}"]
        if self.url:
            pairs.append(f"链接：{self.url}")
        if self.trigger_at:
            pairs.append(f"时间：{self.trigger_at}")
        return f"[{index}]\n" + "\n".join(pairs)


@dataclass
class SourceResult:
    items: list[SourceItem] = field(default_factory=list)
    via: str = ""
    exported_at: str | None = None
    stale: bool = False
    notes: list[str] = field(default_factory=list)
    error: str | None = None

    @property
    def count(self) -> int:
        return len(self.items)

    def as_text(self) -> str:
        return "\n\n".join(item.as_block(i) for i, item in enumerate(self.items, start=1))

    def as_dict(self) -> dict:
        return {
            "via": self.via,
            "count": self.count,
            "stale": self.stale,
            "exported_at": self.exported_at,
            "notes": self.notes,
            "error": self.error,
            "items": [item.__dict__ for item in self.items],
        }


def _age_hours(exported_at: str | None, now: dt.datetime | None = None) -> float | None:
    if not exported_at:
        return None
    text = str(exported_at).replace("Z", "+00:00")
    try:
        moment = dt.datetime.fromisoformat(text)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.astimezone()
    reference = now or dt.datetime.now().astimezone()
    return (reference - moment).total_seconds() / 3600.0


class PlannerSource:
    def __init__(self, *, base_url: str = DEFAULT_BASE_URL, export_dir: Path = DEFAULT_EXPORT,
                 allow_sqlite: bool = False, max_stale_hours: float = 24.0,
                 allow_stale: bool = True, timeout: float = 8.0):
        self.base_url = base_url.rstrip("/")
        self.export_dir = Path(export_dir)
        self.allow_sqlite = allow_sqlite
        self.max_stale_hours = float(max_stale_hours)
        self.allow_stale = allow_stale
        self.timeout = timeout

    # ---------------- 三个通道 ----------------

    def from_http(self, *, source: str, days: int, limit: int) -> SourceResult:
        url = f"{self.base_url}/api/export/notifications?source={source}&days={days}&limit={limit}"
        try:
            with urllib.request.urlopen(url, timeout=self.timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, OSError, json.JSONDecodeError, TimeoutError) as exc:
            return SourceResult(via="http", error=f"{type(exc).__name__}: {exc}")
        return self._from_payload(payload, via="http")

    def from_snapshot(self, *, source: str, days: int, limit: int) -> SourceResult:
        path = self.export_dir / "planner-notifications.v1.json"
        if not path.is_file():
            return SourceResult(via="snapshot", error=f"快照不存在：{path}")
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return SourceResult(via="snapshot", error=f"{type(exc).__name__}: {exc}")
        result = self._from_payload(payload, via="snapshot")
        # 快照可能包含全部来源，按 source 再筛一次（HTTP 通道由服务端筛过了）
        if source and result.items:
            needle = source.lower()
            result.items = [i for i in result.items if needle in (i.source or "").lower()]
            result.notes.append(f"快照本地按 source={source} 过滤")
        if limit and result.items:
            result.items = result.items[: int(limit)]
        return result

    def _from_payload(self, payload: dict, *, via: str) -> SourceResult:
        """把一份 planner-notifications.v1 载荷转成 SourceResult。"""
        if not isinstance(payload, dict) or "items" not in payload:
            return SourceResult(via=via, error="响应不是 planner-notifications.v1 载荷")
        schema = payload.get("schema")
        if schema and schema != "planner-notifications.v1":
            return SourceResult(via=via, error=f"schema 不认识：{schema}")
        items = [
            SourceItem(
                title=str(row.get("title") or ""),
                message=str(row.get("message") or ""),
                url=row.get("url"),
                trigger_at=row.get("trigger_at"),
                source=str(row.get("source") or ""),
                external_id=row.get("external_id"),
            )
            for row in (payload.get("items") or [])
        ]
        result = SourceResult(items=items, via=via, exported_at=payload.get("exported_at"))
        if payload.get("content_hash"):
            result.notes.append(f"content_hash={payload['content_hash']}")
        return result

    def from_sqlite(self, *, source: str, days: int, limit: int, db_path: Path | None = None) -> SourceResult:
        if not self.allow_sqlite:
            return SourceResult(via="sqlite", error="SQLite 排障通道未开启（需要 --allow-sqlite）")
        path = Path(db_path) if db_path else None
        if path is None or not path.is_file():
            return SourceResult(via="sqlite", error=f"数据库不存在：{path}")
        try:
            con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
        except sqlite3.Error as exc:
            return SourceResult(via="sqlite", error=str(exc))
        try:
            cur = con.execute(DEBUG_SQL, (f"%{source}%", int(limit)))
            rows = cur.fetchall()
        except sqlite3.Error as exc:
            return SourceResult(via="sqlite", error=str(exc))
        finally:
            con.close()
        items = [SourceItem(title=str(r[0] or ""), message=str(r[1] or ""),
                            url=r[2], trigger_at=r[3], source=f"sqlite:{source}")
                 for r in rows]
        return SourceResult(items=items, via="sqlite", notes=["仅排障用：默认关闭"])

    # ---------------- 统一的取数入口 ----------------

    def fetch(self, *, source: str = "arxiv", days: int = 7, limit: int = 40,
              prefer: str | None = None, db_path: Path | None = None) -> SourceResult:
        """按 HTTP → 快照 → SQLite 的顺序取数；`prefer` 可强制指定某一个通道。"""
        attempts = [prefer] if prefer else ["http", "snapshot", "sqlite"]
        last: SourceResult | None = None
        history: list[str] = []          # 记录"试过哪些通道、为什么没成"，一路带到结果里
        for channel in attempts:
            if channel == "http":
                result = self.from_http(source=source, days=days, limit=limit)
            elif channel == "snapshot":
                result = self.from_snapshot(source=source, days=days, limit=limit)
            elif channel == "sqlite":
                result = self.from_sqlite(source=source, days=days, limit=limit, db_path=db_path)
            else:
                continue

            age = _age_hours(result.exported_at)
            fresh = age is None or age <= self.max_stale_hours
            if result.error:
                history.append(f"{channel} 通道不可用：{result.error}")
                last = last or result
                continue
            if not fresh:
                result.stale = True
                result.notes.append(f"该通道数据已 {age:.1f} 小时未更新（阈值 {self.max_stale_hours:g} 小时）")
                history.append(f"{channel} 通道数据过期（{age:.1f} 小时）")
                last = result
                continue
            if not result.items:
                history.append(f"{channel} 通道没有条目")
                last = last or result
                continue
            result.notes = history + result.notes
            return result

        if last and last.items and self.allow_stale:
            last.stale = True
            last.notes = history + last.notes + ["所有通道都不新鲜，按 allow_stale 使用最后一份可用数据"]
            return last
        if last:
            # 计划里的口径：过期默认跳过并提示，只有 --allow-stale 才用旧数据。
            # 这里把 items 清空，避免调用方不小心把过期数据当成新鲜数据用。
            last.notes = history + last.notes + ["没有可用数据（allow_stale=False，过期数据被拒绝）"]
            last.items = []
            return last
        return SourceResult(via="none", notes=history, error="三个通道都没有拿到数据")
