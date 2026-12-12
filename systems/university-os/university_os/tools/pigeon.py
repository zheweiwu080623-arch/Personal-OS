"""Pigeon 适配器（communication / remote execution / cross-device layer）。

只用它的命令行：`python -m pigeon status|budget|doctor --json`。
**发邮件/执行远程指令属于 RED** —— 这里只给出"计划"，真发要人点头。
"""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
import pathlib

from .. import config


class PigeonAdapter:
    def __init__(self, pigeon_dir: str | pathlib.Path | None = None, python: str | None = None):
        resolved = pigeon_dir or config.pigeon_dir()
        self.dir = pathlib.Path(resolved) if resolved else None
        self.python = python or sys.executable
        self.available = bool(self.dir) and (
            (self.dir / "pigeon").is_dir() or (self.dir / "pigeon.py").is_file())

    def _run(self, *args: str, timeout: float = 20.0) -> dict:
        if not self.available:
            if self.dir is None:
                return {"ok": False,
                        "error": "未配置 Pigeon（设 PIGEON_DIR，或在个人数据目录的 "
                                 "integrations.json 里写 pigeon_dir）"}
            return {"ok": False, "error": f"找不到 Pigeon：{self.dir}"}
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        cmd = [self.python, "-m", "pigeon", *args, "--json"]
        try:
            proc = subprocess.run(cmd, cwd=str(self.dir), env=env, timeout=timeout,
                                  capture_output=True, text=True, encoding="utf-8")
        except (subprocess.TimeoutExpired, OSError) as exc:
            return {"ok": False, "error": f"执行失败：{exc}"}
        out = (proc.stdout or "").strip()
        if not out:
            return {"ok": False, "error": (proc.stderr or "").strip()[:400] or "没有输出"}
        try:
            return {"ok": True, "data": json.loads(out)}
        except json.JSONDecodeError:
            return {"ok": False, "error": f"不是 JSON：{out[:200]}"}

    def status(self) -> dict:
        return self._run("status")

    def budget(self) -> dict:
        return self._run("budget")

    def doctor(self) -> dict:
        return self._run("doctor", timeout=40.0)

    def results(self, limit: int = 20) -> dict:
        """执行回执（ExecutionReceipt）：读 `outbox\\*.eml.sent`。

        Pigeon 每真正发出/回掉一封邮件，就在 outbox 里落一个 `.eml.sent` 文件 ——
        这是「确实执行过」的原始凭据。这里**只读**这些文件，把它们折成回执；
        不回读正文（那可能含隐私，也不是这一层该做的事）。
        """
        if not self.available or not self.dir:
            return {"ok": False, "error": "找不到 Pigeon 或未配置"}
        outbox = self.dir / "outbox"
        if not outbox.is_dir():
            return {"ok": True, "data": {"schema": "pigeon.results.v1",
                                         "count": 0, "receipts": []}}
        sent = sorted(outbox.glob("*.eml.sent"),
                      key=lambda p: p.stat().st_mtime, reverse=True)
        receipts = []
        for p in sent[: max(1, int(limit))]:
            st = p.stat()
            receipts.append({
                "id": f"pigeon:outbox:{p.name}",
                "executor": "pigeon",
                "action": "send_mail",
                "raw_ref": str(p),
                "name": p.name,
                "bytes": st.st_size,
                "executed_at": dt.datetime.fromtimestamp(
                    st.st_mtime, tz=dt.timezone.utc).replace(microsecond=0).isoformat(),
            })
        return {"ok": True, "data": {"schema": "pigeon.results.v1",
                                     "count": len(receipts), "receipts": receipts}}

    def send_plan(self, to: str, subject: str, body: str) -> dict:
        """**不发送** —— 只返回"本来会发什么"，等权限层放行。"""
        return {"planned": True, "to": to, "subject": subject, "body_chars": len(body),
                "note": "发送邮件属于 RED：必须人工确认后由 Pigeon 本体执行。"}

