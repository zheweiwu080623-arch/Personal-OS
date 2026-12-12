#!/usr/bin/env python3
"""最省事的入口：`python run.py <命令>`（等价于 `python -m university_os <命令>`）。"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from university_os.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())

