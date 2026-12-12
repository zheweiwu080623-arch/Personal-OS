"""GitAdapter —— 本地仓库的只读事实（构建指令 §4）。

读：repositories / commits / branches（含已合并）/ tags / releases / 测试结果（可选）
产出的事件：commit_created · commit_reverted · branch_merged · tag_created ·
            release_created · tests_passed / test_failed（来自显式登记的测试报告文件）

scope 形如：
    {"repo": "<EXAMPLE_REPO>", "commits": 20, "branches": true, "tags": true,
     "test_report": "<EXAMPLE_PATH>\last-tests.json"}

只跑 `git log` / `status` / `branch` / `tag` / `for-each-ref` 这类**只读**命令：
不 fetch、不 checkout、不改任何东西。测试结果**不靠跑测试**，只读你（或 CI）写下的报告文件。
"""
from __future__ import annotations

import os
import pathlib
import subprocess

from ...store import now_iso
from ..model import Evidence
from .base import AdapterUnavailable, SourceAdapter


def _git_subprocess_kwargs() -> dict:
    """Never let a direct Git child allocate a visible Windows console."""
    if os.name != "nt":
        return {}
    return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)}


class GitAdapter(SourceAdapter):
    source_type = "GIT"
    name = "git"

    def _repo(self) -> pathlib.Path:
        raw = self.scope.get("repo") or self.scope.get("path")
        if not raw:
            raise AdapterUnavailable("scope.repo 未声明 —— 不知道要看哪个仓库")
        repo = pathlib.Path(str(raw)).expanduser()
        if not (repo / ".git").exists():
            raise AdapterUnavailable(f"{repo} 不是一个 Git 仓库（没有 .git）")
        return repo

    def discover(self) -> dict:
        try:
            repo = self._repo()
        except AdapterUnavailable as exc:
            return {"available": False, "detail": str(exc)}
        if not _git_available():
            return {"available": False, "detail": "本机没有 git 命令"}
        return {"available": True, "detail": f"仓库：{repo}", "scope": self.scope}

    def _run(self, *args: str) -> str:
        repo = self._repo()
        # `-c safe.directory=<repo>`：Sandbox / 多用户环境下 git 会以"仓库不属于当前用户"
        # （dubious ownership）拒绝读取。这里只对**本次命令**、**这一个**注册过的仓库放行，
        # 不去改用户的全局 git 配置，而且只跑只读子命令（log/status/tag）。
        proc = subprocess.run(["git", "-c", f"safe.directory={repo}", "-C", str(repo), *args],
                              capture_output=True, text=True, encoding="utf-8", timeout=30,
                              **_git_subprocess_kwargs())
        if proc.returncode != 0:
            raise AdapterUnavailable((proc.stderr or "").strip()[:200] or "git 命令失败")
        return proc.stdout or ""

    def pull(self) -> list[dict]:
        limit = int(self.scope.get("commits") or 20)
        fmt = "%H%x1f%an%x1f%aI%x1f%s"
        log = self._run("log", f"-n{limit}", f"--pretty=format:{fmt}")
        facts = []
        for line in log.splitlines():
            parts = line.split("\x1f")
            if len(parts) != 4:
                continue
            sha, author, iso, subject = parts
            event = "commit_reverted" if subject.lower().startswith("revert") else "commit_created"
            facts.append({"subject": subject, "event": event,
                          "data": {"sha": sha, "author": author, "subject": subject,
                                   "repo": str(self._repo())},
                          "timestamp": iso, "token": sha})
        facts += self._branches()
        facts += self._tags()
        facts += self._test_report()
        status = self._run("status", "--porcelain")
        dirty = [l for l in status.splitlines() if l.strip()]
        if dirty:
            facts.append({"subject": str(self._repo()), "event": "working_tree_dirty",
                          "data": {"changed": len(dirty), "sample": dirty[:5]},
                          "token": f"dirty-{len(dirty)}"})
        return facts

    # ---- 分支（含"已合并"） ----
    def _branches(self) -> list[dict]:
        if self.scope.get("branches") is False:
            return []
        repo = str(self._repo())
        heads = [b.strip() for b in self._run("for-each-ref", "--format=%(refname:short)",
                                              "refs/heads").splitlines() if b.strip()]
        if not heads:
            return []
        base = "main" if "main" in heads else ("master" if "master" in heads else "")
        out = []
        if base:
            merged = [b.strip() for b in self._run("branch", "--merged", base).splitlines()
                      if b.strip()]
            for name in merged:
                # `git branch` marks the current branch with `*` and branches
                # checked out in another worktree with `+`.  Both are display
                # prefixes, not part of the revision name.
                clean = name.lstrip("*+ ").strip()
                if not clean or clean == base:
                    continue
                sha = self._run("rev-parse", "--short", clean).strip()
                out.append({"subject": f"{clean} → {base}", "event": "branch_merged",
                            "data": {"branch": clean, "into": base, "sha": sha, "repo": repo},
                            "token": f"merged-{clean}-{sha}"})
        return out

    # ---- tag / release ----
    def _tags(self) -> list[dict]:
        if self.scope.get("tags") is False:
            return []
        import re
        repo = str(self._repo())
        # 注意：`git tag --format` **不展开** `%x1f`（会原样打出来），所以改用
        # for-each-ref + 制表符（`%09` 是能展开的）。
        raw = self._run("for-each-ref",
                        "--format=%(refname:short)%09%(objectname:short)%09%(creatordate:iso-strict)",
                        "refs/tags")
        out = []
        for line in raw.splitlines():
            parts = line.split("\t")
            if len(parts) < 2:
                continue
            name, sha = parts[0], parts[1]
            when = parts[2] if len(parts) > 2 else ""
            out.append({"subject": name, "event": "tag_created",
                        "data": {"tag": name, "sha": sha, "repo": repo},
                        "timestamp": when, "token": f"tag-{name}-{sha}"})
            # 版本号形状的 tag 才算一次"发布"（`v1.2.0` / `1.2`），别的 tag 只是标记
            if re.match(r"^v?\d+\.\d+(\.\d+)?$", name):
                out.append({"subject": name, "event": "release_created",
                            "data": {"tag": name, "sha": sha, "repo": repo,
                                     "basis": "tag 形状匹配版本号"},
                            "timestamp": when, "token": f"release-{name}-{sha}"})
        return out

    # ---- 测试结果：只读一份**显式登记**的报告文件，绝不靠跑测试 ----
    def _test_report(self) -> list[dict]:
        raw_path = self.scope.get("test_report")
        if not raw_path:
            return []
        import json
        path = pathlib.Path(str(raw_path)).expanduser()
        if not path.exists():
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        passed = data.get("passed")
        failed = data.get("failed")
        if passed is None and failed is None:
            return []
        failed = int(failed or 0)
        passed = int(passed or 0)
        event = "tests_passed" if failed == 0 and passed > 0 else "test_failed"
        subject = str(data.get("label") or path.name)
        return [{"subject": subject, "event": event,
                 "data": {"passed": passed, "failed": failed, "report": str(path),
                          "label": subject},
                 "timestamp": data.get("at") or "",
                 "token": f"{passed}-{failed}-{data.get('at') or ''}"}]

    def normalize(self, raw: dict) -> Evidence:
        return Evidence(
            source=self.source_id, source_type=self.source_type,
            subject=raw["subject"], event=raw["event"], data=raw.get("data") or {},
            timestamp=raw.get("timestamp") or now_iso(),
            provenance={"adapter": self.name, "token": raw.get("token"),
                        "repo": (raw.get("data") or {}).get("repo")},
            **self.default_links(raw),
        )


def _git_available() -> bool:
    try:
        subprocess.run(["git", "--version"], capture_output=True, timeout=10,
                       **_git_subprocess_kwargs())
        return True
    except (OSError, subprocess.SubprocessError):
        return False

