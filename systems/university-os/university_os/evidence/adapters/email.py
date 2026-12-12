"""EmailAdapter —— 只读**注册过的导出目录 / 文件夹**，不碰你的实时邮箱（构建指令 §6）。

为什么这么做：构建指令 §12 明确"不要自动读取私人邮件全部内容"。
所以这一版只认"导出文件夹"里的 `.eml`，只解析**信封字段**（主题 / 发件人 / 日期 /
Message-ID），**不读正文**；`folders` 可以进一步把范围缩到某几个子文件夹。

重要邮件 → 具体事件，靠**显式登记的规则**（不是猜）：

    {"dir": "C:\\...\\mail-export", "folders": ["inbox", "admissions"],
     "rules": [
       {"id": "offer", "event": "application_accepted",
        "from_contains": "admissions", "subject_contains": "offer"},
       {"id": "prof", "event": "professor_replied", "from_contains": "@sjtu.edu.cn",
        "subject_contains": "Re:"},
       {"id": "ddl", "event": "deadline_changed", "subject_contains": "deadline"}]}

命中规则 → 产出该事件；没命中 → 只是 `email_received`（中性）。
规则只匹配信封字段；**正文永远不参与判断**。
"""
from __future__ import annotations

import email
import email.policy
import pathlib

from ...store import now_iso
from ..model import Evidence
from .base import AdapterUnavailable, SourceAdapter


class EmailAdapter(SourceAdapter):
    source_type = "EMAIL"
    name = "email"

    def _dir(self) -> pathlib.Path:
        raw = self.scope.get("dir")
        if not raw:
            raise AdapterUnavailable("scope.dir 未声明 —— 只允许读你显式导出的目录")
        d = pathlib.Path(str(raw)).expanduser()
        if not d.is_dir():
            raise AdapterUnavailable(f"目录不存在：{d}")
        return d

    def discover(self) -> dict:
        try:
            d = self._dir()
        except AdapterUnavailable as exc:
            return {"available": False, "detail": str(exc)}
        n = len(list(d.glob("*.eml")))
        return {"available": True, "detail": f"{d} 里有 {n} 封 .eml（只读信封字段，不读正文）",
                "scope": self.scope}

    def pull(self) -> list[dict]:
        facts = []
        for path in self._eml_files()[: int(self.scope.get("limit") or 50)]:
            with path.open("rb") as fh:
                msg = email.message_from_binary_file(fh, policy=email.policy.default)
            mid = (msg.get("Message-ID") or path.name).strip("<>")
            sender = str(msg.get("From") or "")
            subject = str(msg.get("Subject") or path.stem)
            rule = self._match_rule(sender, subject)
            event = (rule or {}).get("event") or "email_received"
            facts.append({
                "subject": subject,
                "event": event,
                "data": {"from": sender, "subject": subject, "message_id": mid,
                         "date": str(msg.get("Date") or ""),
                         "mailbox": self.scope.get("mailbox") or "",
                         "folder": path.parent.name, "file": path.name,
                         "rule": (rule or {}).get("id") or "",
                         "matched_on": "envelope-only（不读正文）"},
                "token": mid,
            })
        return facts

    def _eml_files(self) -> list[pathlib.Path]:
        """按注册的文件夹取 .eml；没写 folders 就只看目录顶层。"""
        root = self._dir()
        folders = self.scope.get("folders") or []
        if not folders:
            return sorted(root.glob("*.eml"))
        out: list[pathlib.Path] = []
        for folder in folders:
            sub = root / str(folder)
            if sub.is_dir():
                out.extend(sorted(sub.glob("*.eml")))
        return out

    def _match_rule(self, sender: str, subject: str) -> dict | None:
        for rule in (self.scope.get("rules") or []):
            if not isinstance(rule, dict) or not rule.get("event"):
                continue
            if rule.get("from_contains") and str(rule["from_contains"]).lower() not in sender.lower():
                continue
            if rule.get("subject_contains") and \
                    str(rule["subject_contains"]).lower() not in subject.lower():
                continue
            return rule
        return None

    def normalize(self, raw: dict) -> Evidence:
        return Evidence(
            source=self.source_id, source_type=self.source_type,
            subject=raw["subject"], event=raw["event"], data=raw.get("data") or {},
            timestamp=raw.get("timestamp") or now_iso(),
            provenance={"adapter": self.name, "token": raw.get("token"),
                        "read_scope": "headers-only"},
            **self.default_links(raw),
        )

