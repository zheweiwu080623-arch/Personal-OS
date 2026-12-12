"""证据采集（软件类任务）：把**真实**的 Git 事实与测试结果记成证据，并**显式**挂到任务上。

为什么需要这一层：
  * 适配器能"发现"提交，但它不知道那个提交属于哪个任务；
  * `evidence add` 要人把内容抄一遍（容易抄错、也容易懒得写）。

这一层只做两件**有界、只读**的事，绝不猜：
  1) 读一个仓库的 Git 事实（HEAD 的 sha / 分支 / 提交时间 / 标题）；
  2) 跑一个**白名单里的**测试套件，从真实输出里解析通过数。

关系是显式的：调用方给出 `task`（`ext:cairn:task:<uuid>` 或 `uos:task:<id>`），
证据的 `data` 全部来自命令输出 —— 采不到就报错，不生成"大概是这样"的记录。
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

from ..store import now_iso
from .model import HIGH, Evidence

# 允许采集的测试套件（**白名单**：命令写死在这里，不接受任意命令）。
# 路径一律**relative to this file** / `sys.executable` —— 系统代码里不写本机个人路径，
# 也不写死某个 Python 安装位置（红队测试 test_no_personal_path_in_system_code 会拦）。
_REPO_ROOT = Path(__file__).resolve().parents[3]        # …\Personal OS establishment
SUITES = {
    "cairn-portable": {
        "label": "Cairn 可移植测试",
        "cwd": str(_REPO_ROOT / "cairn"),
        "argv": ["node", "tests/run-portable.mjs"],
        "pattern": r"(\d+)\s*/\s*(\d+)\s*通过",
    },
    "uos": {
        "label": "University OS 测试",
        "cwd": str(_REPO_ROOT / "university-os"),
        "argv": [sys.executable, "-X", "utf8", "tests/run_tests.py"],
        "pattern": r"共\s*(\d+)\s*项：失败\s*(\d+)",
        "passes_index": 1,
    },
}


def git_facts(repo, *, timeout: int = 20) -> dict:
    """读一个仓库的 Git 事实（只读命令）。返回 {ok, repo, sha, branch, committed_at, subject}。"""
    path = Path(str(repo or "")).expanduser()
    if not path.is_dir():
        return {"ok": False, "repo": str(path), "error": f"目录不存在：{path}",
                "command": [], "cwd": str(path), "exit_code": None}
    fmt = "%H%x1f%cI%x1f%s"
    argv = ["git", "-C", str(path), "log", "-1", f"--format={fmt}"]
    try:
        out = subprocess.run(argv, capture_output=True, text=True, timeout=timeout,
                             encoding="utf-8", errors="replace")
        if out.returncode != 0:
            return {"ok": False, "repo": str(path),
                    "error": (out.stderr or out.stdout or "git log 失败").strip()[:200],
                    "command": argv, "cwd": str(path), "exit_code": out.returncode}
        sha, committed_at, subject = (out.stdout.strip().split("\x1f") + ["", "", ""])[:3]
        branch_argv = ["git", "-C", str(path), "rev-parse", "--abbrev-ref", "HEAD"]
        br = subprocess.run(branch_argv,
                            capture_output=True, text=True, timeout=timeout, encoding="utf-8",
                            errors="replace")
        branch = br.stdout.strip() if br.returncode == 0 else ""
        return {"ok": True, "repo": str(path), "sha": sha, "branch": branch,
                "committed_at": committed_at, "subject": subject,
                "command": argv, "aux_command": branch_argv,
                "cwd": str(path), "exit_code": out.returncode}
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "repo": str(path), "error": f"{type(exc).__name__}: {exc}"[:200],
                "command": argv, "cwd": str(path), "exit_code": None}


def parse_suite_output(name: str, text: str, *, exit_code: int = 0) -> dict:
    """把测试套件的输出解析成结构化结果。**纯函数**（2026-10-17 拆出来，便于直接测）。

    解析不出来就是错误 —— **不猜、不补数字**。
    """
    spec = SUITES.get(str(name or ""))
    if not spec:
        return {"ok": False, "error": f"不在白名单里的套件：{name}（可用：{', '.join(SUITES)}）"}
    m = re.search(spec["pattern"], str(text or ""))
    if not m:
        tail = (str(text or "").strip().splitlines() or [""])[-1][:160]
        return {"ok": False, "suite": name, "error": "从输出里没解析出结果（不猜）",
                "exit_code": exit_code, "tail": tail}
    if spec.get("passes_index"):                     # uos：共 N 项：失败 M
        total, failed = int(m.group(1)), int(m.group(2))
        passed = total - failed
    else:                                            # cairn：passed/total 通过
        passed, total = int(m.group(1)), int(m.group(2))
    return {"ok": True, "suite": name, "label": spec["label"], "passed": passed,
            "total": total, "failed": total - passed, "exit_code": exit_code}


def run_suite(name: str, *, runner=None, timeout: int = 900) -> dict:
    """跑一个**白名单**测试套件，从真实输出里解析结果。`runner` 只为测试注入。"""
    spec = SUITES.get(str(name or ""))
    if not spec:
        return {"ok": False, "error": f"不在白名单里的套件：{name}（可用：{', '.join(SUITES)}）"}
    if runner is not None:
        res = dict(runner(spec))
        res.setdefault("command", list(spec["argv"]))
        res.setdefault("cwd", spec["cwd"])
        return res
    try:
        out = subprocess.run(spec["argv"], cwd=spec["cwd"], capture_output=True, text=True,
                             timeout=timeout, encoding="utf-8", errors="replace")
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "suite": name, "error": f"{type(exc).__name__}: {exc}"[:200],
                "command": list(spec["argv"]), "cwd": spec["cwd"], "exit_code": None}
    res = parse_suite_output(name, f"{out.stdout or ''}\n{out.stderr or ''}", exit_code=out.returncode)
    res["command"] = list(spec["argv"])
    res["cwd"] = spec["cwd"]
    return res


def collect(svc, task: str, *, repo: str = "", suite: str = "", source: str = "local",
            runner=None) -> dict:
    """把真实 Git / 测试结果记成证据，并显式挂到 `task` 上。采不到就如实报错。"""
    if not str(task or "").strip():
        raise ValueError("必须给 task（证据要挂到任务上）")
    recorded, errors = [], []

    if repo:
        facts = git_facts(repo)
        if not facts.get("ok"):
            errors.append(f"git：{facts.get('error')}")
        else:
            prov = {
                "adapter": "collector:git",
                "command": list(facts.get("command") or []),
                "cwd": facts.get("cwd") or facts["repo"],
                "exit_code": facts.get("exit_code"),
                "observed_at": now_iso(),
                "source": source,
            }
            if facts.get("aux_command"):
                prov["aux_command"] = list(facts["aux_command"])
            rec = svc.evidence.add(Evidence(
                source=source, source_type="GIT",
                subject=f"{Path(facts['repo']).name}@{facts.get('branch') or '?'} 的最新提交",
                event="commit_created",
                data={"repo": facts["repo"], "sha": facts["sha"], "branch": facts.get("branch") or "",
                      "subject": facts.get("subject") or ""},
                timestamp=facts.get("committed_at") or now_iso(),
                confidence=HIGH, related_task=task, provenance=prov))
            recorded.append({"id": rec["id"], "event": "commit_created", "sha": facts["sha"]})

    if suite:
        result = run_suite(suite, runner=runner)
        if not result.get("ok"):
            errors.append(f"tests（{suite}）：{result.get('error')}")
        else:
            passed = result["passed"]
            prov = {
                "adapter": "collector:tests",
                "command": list(result.get("command") or []),
                "cwd": result.get("cwd") or "",
                "exit_code": result.get("exit_code"),
                "observed_at": now_iso(),
                "suite": suite,
                "source": source,
            }
            if runner is not None:
                prov["runner"] = "injected"          # 测试注入时如实标注，不假装真的跑了子进程
            rec = svc.evidence.add(Evidence(
                source=source, source_type="AGENT",
                subject=result["label"], event="tests_passed" if passed >= result["total"] else "test_failed",
                data={"suite": suite, "passed": passed, "total": result["total"],
                      "failed": result["failed"]},
                timestamp=now_iso(), confidence=HIGH, related_task=task, provenance=prov))
            recorded.append({"id": rec["id"], "event": rec["event"], "passed": passed,
                             "total": result["total"]})

    if not recorded and not errors:
        errors.append("什么都没采：至少给 --repo 或 --suite 之一")
    return {"ok": bool(recorded), "task": task, "recorded": recorded, "errors": errors}
