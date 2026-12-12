"""Launch the fallback Pigeon guard loop without a console window."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path


CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SCRIPT = HERE / "pigeon-guard-loop.ps1"


def main() -> int:
    if not SCRIPT.is_file():
        return 2
    try:
        subprocess.Popen(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(SCRIPT),
                "-Root",
                str(ROOT),
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=CREATE_NO_WINDOW,
        )
    except Exception:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
