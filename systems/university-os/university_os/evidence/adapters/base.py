"""SourceAdapter —— 所有来源的统一接口（构建指令 §6）。

    discover()        这个来源现在可用吗？它能看到什么范围？
    pull()            去拿"原始事实"（各来源自己的形状，不要求统一）
    normalize(raw)    一条原始事实 → 一条 Evidence
    emit_evidence()   pull + normalize，产出 Evidence 列表

为什么要有 normalize 这一步：同步的价值就在"把六种不同的现实翻译成同一种说法"。
适配器**不许**直接改状态、不许跳过注册、不许读 scope 之外的任何东西。
"""
from __future__ import annotations

from ...store import now_iso
from ..model import Evidence


class AdapterUnavailable(RuntimeError):
    """来源当前拿不到（没装、没连、没授权）—— 这不是崩溃，是要如实上报的情况。"""


class SourceAdapter:
    source_type = "EXTERNAL_API"
    name = "base"

    def __init__(self, source: dict | None = None, *, context=None):
        self.source = dict(source or {})
        self.source_id = self.source.get("id") or self.name
        self.scope = dict(self.source.get("scope") or {})
        self.context = context          # 可选：{data_dir, cairn, ...}

    # ---- 三个必须实现的 ----
    def discover(self) -> dict:
        """可用性自检。默认认为可用；子类覆盖。"""
        return {"available": True, "detail": "", "scope": self.scope}

    def pull(self) -> list[dict]:
        raise NotImplementedError

    def normalize(self, raw: dict) -> Evidence:
        raise NotImplementedError

    # ---- 组合 ----
    def emit_evidence(self) -> list[Evidence]:
        info = self.discover()
        if not info.get("available"):
            raise AdapterUnavailable(info.get("detail") or f"{self.source_id} 当前不可用")
        out = []
        for raw in self.pull():
            ev = self.normalize(raw)
            ev.provenance.setdefault("adapter", self.name)
            ev.provenance.setdefault("scope", self.scope)
            ev.provenance.setdefault("collected_at", now_iso())
            out.append(ev)
        return out

    # ---- 小工具 ----
    def default_links(self, raw: dict) -> dict:
        """把"事实 → 任务/项目/目标"的挂接显式化：来自 scope 的映射或原始事实自己带的字段。"""
        mapping = self.scope.get("tasks") or {}
        subject = str(raw.get("subject") or "")
        return {
            "related_task": raw.get("task") or self.scope.get("task") or mapping.get(subject, ""),
            "related_project": raw.get("project") or self.scope.get("project") or "",
            "related_goal": raw.get("goal") or self.scope.get("goal") or "",
        }

