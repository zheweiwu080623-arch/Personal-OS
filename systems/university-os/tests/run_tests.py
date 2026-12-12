#!/usr/bin/env python3
"""跑全部测试，并把结果写成一份可读的报告文件。"""
import os
import pathlib
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))


def _isolate_personal_data():
    """**把整套测试的个人数据目录指到临时目录。**

    为什么（2026-10-13 实测踩到）：有测试走 `cli.main(...)`，而 CLI 用的是
    `config.data_dir()`（真实 `personal/`）—— 于是"存 Apple Music 令牌"那一步
    会把**测试用的假令牌**写进真实文件。这类事故不该靠"每个测试都记得改路径"来防，
    所以在这里一次性把 `UNIVERSITY_OS_DATA` 指走。
    """
    if os.environ.get("UNIVERSITY_OS_TEST_KEEP_DATA"):
        return None
    tmp = tempfile.TemporaryDirectory(prefix="uos-tests-")
    os.environ["UNIVERSITY_OS_DATA"] = tmp.name
    return tmp


def _pin_environment_dependent_inputs():
    """把"会因这台机器不同而不同"的输入钉死，让测试结果可复现。

    目前钉两样（都是审阅环境实测暴露的）：
      * **成本用量**：默认来源要读本机 Codex 会话日志；没有日志的机器上闸门会保守拒绝，
        于是"本该成功"的用例失败。设一个固定的假用量，让测试与环境解耦。
      * **数据目录**：见 `_isolate_personal_data`。
    这两条都只影响测试进程；生产行为一个字没改。
    """
    os.environ.setdefault("UNIVERSITY_OS_COST_TEST_CNY", "1.0")


def _force_utf8_console() -> None:
    """Windows 上把测试结果重定向到管道时，默认编码可能是 cp1252，会崩在汇总那行。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


if __name__ == "__main__":
    _force_utf8_console()
    _isolate_personal_data()          # 别让测试碰到真实 personal/（见上面的注释）
    _pin_environment_dependent_inputs()   # 别让测试结果取决于这台机器上装了什么
    loader = unittest.TestLoader()
    suite = loader.discover(str(HERE), pattern="test_*.py")
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    print(f"\n共 {result.testsRun} 项：失败 {len(result.failures)} / 错误 {len(result.errors)}")
    raise SystemExit(0 if result.wasSuccessful() else 1)

