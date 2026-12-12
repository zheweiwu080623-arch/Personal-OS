"""GitHubAdapter —— 远端仓库事实（release / commit）。

两种模式，**都明确标注**：
  * 真实模式：本机装了 `gh` CLI 且已登录 → `gh api` 只读查询；
  * mock 模式：`scope.mock = true` + `scope.releases/commits` 由人写明 →
    用来在没有凭据时把链路跑通（构建指令 §6：不要因为缺凭据停下）。

mock 产出的证据带 `provenance.mock = true` —— 它**永远**不该被当成真实事实。
"""
from __future__ import annotations

import json
import subprocess

from ...store import now_iso
from ..model import Evidence
from .base import AdapterUnavailable, SourceAdapter


class GitHubAdapter(SourceAdapter):
    source_type = "GITHUB"
    name = "github"

    def _mock(self) -> bool:
        return bool(self.scope.get("mock"))

    def discover(self) -> dict:
        if self._mock():
            return {"available": True, "detail": "mock 模式（数据由 scope 手工声明，非真实 API）",
                    "scope": self.scope}
        if not _gh_available():
            return {"available": False,
                    "detail": "本机没有 gh CLI（也没有登录）—— 用 mock 模式或先安装 gh"}
        if not self.scope.get("repo"):
            return {"available": False, "detail": "scope.repo 未声明（形如 owner/name）"}
        return {"available": True, "detail": f"gh CLI 模式：{self.scope['repo']}", "scope": self.scope}

    def pull(self) -> list[dict]:
        if self._mock():
            facts = []
            for rel in (self.scope.get("releases") or []):
                facts.append({"subject": rel.get("name") or rel.get("tag"), "event": "release_published",
                              "data": dict(rel), "timestamp": rel.get("published_at") or "",
                              "token": rel.get("tag") or rel.get("name")})
            for c in (self.scope.get("commits") or []):
                facts.append({"subject": c.get("message") or c.get("sha"), "event": "commit_created",
                              "data": dict(c), "timestamp": c.get("date") or "",
                              "token": c.get("sha")})
            return facts
        repo = self.scope["repo"]
        facts = []
        for rel in self._api(f"repos/{repo}/releases?per_page=10"):
            facts.append({"subject": rel.get("name") or rel.get("tag_name"),
                          "event": "release_published",
                          "data": {"tag": rel.get("tag_name"), "name": rel.get("name"),
                                   "repo": repo, "url": rel.get("html_url")},
                          "timestamp": rel.get("published_at") or "",
                          "token": rel.get("tag_name")})
        for c in self._api(f"repos/{repo}/commits?per_page=10"):
            sha = c.get("sha")
            msg = ((c.get("commit") or {}).get("message") or "").splitlines()[0]
            facts.append({"subject": msg, "event": "commit_created",
                          "data": {"sha": sha, "repo": repo, "subject": msg},
                          "timestamp": ((c.get("commit") or {}).get("committer") or {}).get("date") or "",
                          "token": sha})
        return facts

    def _api(self, path: str) -> list:
        proc = subprocess.run(["gh", "api", path], capture_output=True, text=True,
                              encoding="utf-8", timeout=40)
        if proc.returncode != 0:
            raise AdapterUnavailable((proc.stderr or "").strip()[:200] or "gh api 失败")
        try:
            data = json.loads(proc.stdout or "[]")
        except json.JSONDecodeError as exc:
            raise AdapterUnavailable(f"gh 返回的不是 JSON：{exc}") from exc
        return data if isinstance(data, list) else [data]

    def normalize(self, raw: dict) -> Evidence:
        return Evidence(
            source=self.source_id, source_type=self.source_type,
            subject=raw["subject"], event=raw["event"], data=raw.get("data") or {},
            timestamp=raw.get("timestamp") or now_iso(),
            provenance={"adapter": self.name, "token": raw.get("token"),
                        "mock": self._mock(), "repo": self.scope.get("repo")},
            **self.default_links(raw),
        )


def _gh_available() -> bool:
    try:
        proc = subprocess.run(["gh", "--version"], capture_output=True, timeout=10)
        return proc.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False

