"""保活看门狗的「无窗口启动器」（2026-09-19）。

问题：计划任务直接跑 `powershell.exe -WindowStyle Hidden` 时，控制台窗口仍会被**先创建**
再隐藏 —— 屏幕上就每 5 分钟闪一下。

做法：让计划任务运行 `pythonw.exe pigeon-guard-launch.py`：
  1) pythonw 是 GUI 子系统的可执行文件 → 自己完全没有控制台；
  2) 它再用 CREATE_NO_WINDOW 启动 PowerShell 子进程 → 子进程也不会有窗口。
两层都不产生窗口，所以任务怎么跑都看不到黑框。
"""
import subprocess
import sys
from pathlib import Path

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
GUARD = HERE / "pigeon-guard.ps1"


def main() -> int:
    if not GUARD.is_file():
        return 2
    try:
        subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-File", str(GUARD), "-Root", str(ROOT)],
            creationflags=CREATE_NO_WINDOW,
            timeout=600,
            stdin=subprocess.DEVNULL,
        )
    except Exception:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
