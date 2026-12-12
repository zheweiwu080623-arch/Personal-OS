#!/usr/bin/env python3
"""Run the Relay suite with provider overrides removed from a clean environment."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path


HERE = Path(__file__).resolve().parent


def main() -> int:
    git = shutil.which("git")
    if not git:
        print("FAIL: git is required on PATH", file=sys.stderr)
        return 2
    python_dir = str(Path(sys.executable).resolve().parent)
    git_dir = str(Path(git).resolve().parent)
    system_root = os.environ.get("SystemRoot", r"C:\Windows")
    clean_env = {
        "PATH": os.pathsep.join((python_dir, git_dir, str(Path(system_root) / "System32"))),
        "PATHEXT": os.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD"),
        "SYSTEMROOT": system_root,
        "WINDIR": os.environ.get("WINDIR", system_root),
        "TEMP": os.environ.get("TEMP", ""),
        "TMP": os.environ.get("TMP", ""),
        "PYTHONUTF8": "1",
    }
    clean_env = {key: value for key, value in clean_env.items() if value}
    command = [
        sys.executable,
        "-X",
        "utf8",
        "-m",
        "unittest",
        "discover",
        "-s",
        str(HERE / "tests"),
        "-v",
    ]
    print(f"Python: {sys.executable}")
    print(f"Git: {git}")
    print("Provider overrides: removed")
    result = subprocess.run(
        command,
        cwd=str(HERE),
        env=clean_env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        shell=False,
    )
    if result.stdout:
        sys.stdout.write(result.stdout)
    if result.stderr:
        sys.stderr.write(result.stderr)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    evidence = HERE / "evidence" / f"phase4-clean-tests-{stamp}.json"
    evidence.parent.mkdir(parents=True, exist_ok=True)
    evidence.write_text(
        json.dumps(
            {
                "schema": "agent_relay.phase4_clean_tests.v1",
                "python": sys.executable,
                "git": git,
                "command": command,
                "environment_keys": sorted(clean_env),
                "provider_overrides_removed": True,
                "exit_code": result.returncode,
                "stdout": result.stdout,
                "stderr": result.stderr,
                "completed_at": datetime.now().astimezone().isoformat(),
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
