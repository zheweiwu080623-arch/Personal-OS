"""Display ViewModels (contract: contracts/viewmodel.v1.schema.json).

Builders take plain data — config dict, message rows, probe results — and never
touch the network, the filesystem or SQLite. That is what makes one ViewModel
usable by the console, `--json`, email, markdown and, later, a tray.

`console_lines` is a deliberate transitional field: it carries the exact lines
the legacy console prints so `render_console()` can stay byte-identical while
the structured `sections` take over as the real display contract.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Sequence


@dataclass(frozen=True)
class Item:
    title: str
    id: str = ""
    meta: str = ""
    body: str = ""
    level: str = "info"          # info | ok | warn | error | muted
    at: str | None = None
    url: str | None = None
    actions: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        out: dict[str, Any] = {"id": self.id or self.title, "title": self.title, "level": self.level}
        if self.meta:
            out["meta"] = self.meta
        if self.body:
            out["body"] = self.body
        if self.at:
            out["at"] = self.at
        if self.url:
            out["url"] = self.url
        if self.actions:
            out["actions"] = list(self.actions)
        return out


@dataclass(frozen=True)
class Section:
    id: str
    title: str
    items: tuple[Item, ...] = ()
    note: str = ""

    def to_dict(self) -> dict:
        out: dict[str, Any] = {"id": self.id, "title": self.title, "items": [i.to_dict() for i in self.items]}
        if self.note:
            out["note"] = self.note
        return out


@dataclass(frozen=True)
class ViewModel:
    id: str
    title: str
    status: str = "ok"           # ok | info | warn | error | idle | running
    summary: str = ""
    badge: int | None = None
    sections: tuple[Section, ...] = ()
    actions: tuple[dict, ...] = ()
    extra: dict = field(default_factory=dict)
    console_lines: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        out: dict[str, Any] = {"schema": "viewmodel.v1", "id": self.id, "title": self.title}
        if self.status != "ok":
            out["status"] = self.status
        if self.summary:
            out["summary"] = self.summary
        if self.badge is not None:
            out["badge"] = self.badge
        if self.sections:
            out["sections"] = [s.to_dict() for s in self.sections]
        if self.actions:
            out["actions"] = list(self.actions)
        if self.extra:
            out["extra"] = self.extra
        return out


STATUS_LEVEL = {
    "done": "ok",
    "skipped": "muted",
    "failed": "error",
    "error": "error",
    "pending": "warn",
    "executing": "running",
    "uncertain": "warn",
    "running": "running",
    "dry": "info",
}


def build_status(*, app_name: str, app_version: str, config_path: str, config: dict,
                 workdir: str, task_rows: Sequence[dict],
                 sync_thread_line: str | None = None,
                 resolve_workdir) -> ViewModel:
    """`--status` ViewModel. Parity with legacy console output."""
    senders = config.get("allow_senders") or []
    senders_text = ", ".join(senders) if senders else "（空，不接任何指令）"
    keep_session = "开" if (config.get("agent") or {}).get("keep_session", True) else "关"

    lines = [
        f"{app_name} v{app_version}",
        f"配置文件：{config_path}",
        f"中转邮箱：{config['imap']['user']}",
        f"白名单  ：{senders_text}",
        f"工作目录：{workdir}",
        f"会话续接：{keep_session}",
    ]
    if sync_thread_line:
        lines.append(sync_thread_line)

    if not task_rows:
        lines.append("")
        lines.append("还没有任何任务记录。")
    else:
        lines.append("")
        lines.append("最近任务：")
        for row in task_rows:
            subject = str(row.get("subject") or "")
            lines.append(
                f"  [{row['status']:>7}] {row['updated_at']}  {subject[:40]:<40} {row['sender']}"
            )

    items = tuple(
        Item(
            id=str(row.get("msgid") or ""),
            title=str(row.get("subject") or ""),
            meta=f"{row.get('updated_at')} · {row.get('sender')}",
            level=STATUS_LEVEL.get(str(row.get("status")), "info"),
            at=str(row.get("updated_at") or "") or None,
        )
        for row in task_rows
    )
    return ViewModel(
        id="pigeon.status",
        title=f"{app_name} 状态",
        status="ok",
        summary=f"{len(task_rows)} 条任务记录",
        badge=len(task_rows),
        sections=(Section(id="recent", title="最近任务", items=items),),
        extra={
            "app": "pigeon",
            "version": app_version,
            "config_path": config_path,
            "mailbox": config["imap"]["user"],
            "allow_senders": list(senders),
            "workdir": workdir,
            "keep_session": (config.get("agent") or {}).get("keep_session", True),
            "sync_thread": (config.get("agent") or {}).get("sync_thread") or "",
        },
        console_lines=tuple(lines),
    )


def build_budget(*, app_name: str, state: dict, budget: dict, spend_rows: Sequence[dict],
                 band_label: str) -> ViewModel:
    """`--budget` ViewModel. Parity with legacy console output."""
    price = (budget or {}).get("price") or {}
    lines = [f"{app_name} 花费看板", ""]
    lines.append(
        f"  单价（元/百万 tokens）：缓存命中 {price.get('cache_hit')}、"
        f"未命中 {price.get('cache_miss')}、输出 {price.get('output')}"
        f"　高峰时段 ×{budget.get('peak_multiplier', 2)}"
    )
    lines.append(f"  高峰时段：{band_label}（北京时间，其余时间为空闲、价格 ×1）")
    lines.append("")
    if state["enabled"]:
        lines.append(f"  今日：¥{state['today']:.2f} / ¥{state['daily_limit']:.2f}")
        lines.append(f"  本周：¥{state['week']:.2f} / ¥{state['weekly_limit']:.2f}")
        lines.append(f"  状态：{'已暂停接单（超预算）' if state['blocked'] else '正常接单'}")
    else:
        lines.append("  预算护栏：已关闭")

    items: list[Item] = []
    if spend_rows:
        lines.append("")
        lines.append("  最近 10 笔：")
        for row in spend_rows:
            cost = row.get("cost_cny")
            head = f"    ¥{cost:.3f}" if cost is not None else "    ¥  -  "
            tail = (
                f" 输入 {(row.get('tokens_in') or 0) / 10000:>8.1f} 万"
                f" / 输出 {(row.get('tokens_out') or 0) / 10000:>6.2f} 万"
                f"  {str(row.get('subject') or '')[:34]}"
            )
            lines.append(head + " " + tail)
            items.append(
                Item(
                    id=str(row.get("msgid") or row.get("subject") or ""),
                    title=str(row.get("subject") or ""),
                    meta=f"¥{cost:.3f}" if cost is not None else "¥ -",
                    level="ok",
                    body=f"输入 {row.get('tokens_in') or 0} / 输出 {row.get('tokens_out') or 0} tokens",
                )
            )

    warn = "warn" if state.get("blocked") else "ok"
    return ViewModel(
        id="pigeon.budget",
        title=f"{app_name} 花费看板",
        status=warn,
        summary=f"今日 ¥{state.get('today', 0):.2f} / ¥{state.get('daily_limit', 0):.2f}",
        sections=(Section(id="spend", title="最近 10 笔", items=tuple(items)),),
        extra={"enabled": state.get("enabled"), "blocked": state.get("blocked"),
               "today": state.get("today"), "week": state.get("week"),
               "daily_limit": state.get("daily_limit"), "weekly_limit": state.get("weekly_limit"),
               "price": price, "band_rule": band_label, "band_now": state.get("band")},
        console_lines=tuple(lines),
    )


def build_doctor(*, app_name: str, app_version: str, checks: Sequence[dict]) -> ViewModel:
    """`--doctor` ViewModel. `checks` = [{ok, fatal, label, detail}, ...] in order."""
    problems = sum(1 for c in checks if c.get("ok") is False and c.get("fatal"))
    lines = [f"{app_name} v{app_version} 体检", ""]
    items: list[Item] = []
    for c in checks:
        if c.get("raw"):
            lines.append(c["label"])
            continue
        mark = "✓" if c["ok"] else ("✗" if c.get("fatal") else "!")
        detail = c.get("detail") or ""
        lines.append(f"  {mark} {c['label']}" + (f"：{detail}" if detail else ""))
        items.append(Item(
            id=c["label"],
            title=c["label"],
            meta=detail,
            level="ok" if c["ok"] else ("error" if c.get("fatal") else "warn"),
        ))
    lines.append("")
    lines.append(f"体检结束：{'全部通过 ✓' if problems == 0 else f'{problems} 项需要处理 ✗'}")
    return ViewModel(
        id="pigeon.doctor",
        title=f"{app_name} 体检",
        status="ok" if problems == 0 else "error",
        summary=f"{len(checks)} 项检查，{problems} 项待处理",
        sections=(Section(id="checks", title="检查项", items=tuple(items)),),
        extra={"problems": problems},
        console_lines=tuple(lines),
    )
