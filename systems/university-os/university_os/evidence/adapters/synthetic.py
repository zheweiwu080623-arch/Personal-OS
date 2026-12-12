"""SyntheticAdapter —— 受控的"假现实"，用于测试与演练（构建指令 §14）。

它替身的是这一组 Fake Source：**Fake Git / Fake Filesystem / Fake Email /
Fake Calendar / Fake Device / Fake User** —— 区别只在 fixture 里每条事实写什么
`source_type`，链路上和真的一样走（注册 → pull → normalize → 去重 → 冲突 → 判据）。

scope 形如：{"fixture": "C:\\...\\fake_git.json", "source_type": "GIT"}
fixture 内容：
    {"facts": [{"subject": "...", "event": "...", "data": {...},
                "timestamp": "...", "token": "...", "task": "task_x",
                "source_type": "GIT", "confidence": "HIGH"}]}

**纪律**：synthetic 产出的证据在 provenance 里带 `synthetic: true`，
`sources` 列表里也一眼看得出是假的 —— 它不允许被当成真实世界的事实。
"""
from __future__ import annotations

import json
import pathlib

from ...store import now_iso
from ..model import Evidence
from .base import AdapterUnavailable, SourceAdapter


class SyntheticAdapter(SourceAdapter):
    source_type = "EXTERNAL_API"
    name = "synthetic"

    def _fixture(self) -> pathlib.Path:
        raw = self.scope.get("fixture")
        if not raw:
            raise AdapterUnavailable("scope.fixture 未声明 —— synthetic 来源必须给一份假数据文件")
        p = pathlib.Path(str(raw)).expanduser()
        if not p.exists():
            raise AdapterUnavailable(f"fixture 不存在：{p}")
        return p

    def discover(self) -> dict:
        try:
            p = self._fixture()
        except AdapterUnavailable as exc:
            return {"available": False, "detail": str(exc)}
        return {"available": True,
                "detail": f"SYNTHETIC（假数据，仅供测试/演练）：{p.name}",
                "scope": self.scope}

    def pull(self) -> list[dict]:
        data = json.loads(self._fixture().read_text(encoding="utf-8"))
        facts = data.get("facts") if isinstance(data, dict) else data
        return list(facts or [])

    def normalize(self, raw: dict) -> Evidence:
        return Evidence(
            source=self.source_id,
            source_type=raw.get("source_type") or self.scope.get("source_type") or "EXTERNAL_API",
            subject=raw["subject"], event=raw["event"], data=raw.get("data") or {},
            timestamp=raw.get("timestamp") or now_iso(),
            confidence=raw.get("confidence") or "",
            provenance={"adapter": self.name, "token": raw.get("token"),
                        "synthetic": True, "fixture": str(self.scope.get("fixture"))},
            **self.default_links(raw),
        )

