"""把桌面端那份 Codex 配置刷新到 Pigeon 自己的 CODEX_HOME 里。

为什么需要它：Pigeon 用的是**独立的一份** Codex 环境（[PIGEON_SOURCE_ROOT]\\codex-home），
这样它的登录态/会话和 Codex 桌面端互不打扰。这份副本来自 ~/.codex/config.toml，
所以**改了模型/供应商之后，跑一下这个脚本**（一条命令）即可让 Pigeon 跟上：

    python -X utf8 [PIGEON_SOURCE_ROOT]\\tools\\refresh-codex-home.py

只覆盖 config.toml；auth.json（Pigeon 自己的 apikey 登录态）不动。
顺带把 `notify` 那行去掉 —— 那是桌面端的联动（codex-computer-use），无头运行不需要，
去掉省得每次都去敲一遍桌面端。
"""
import os
import re
import shutil
import sys

sys.stdout.reconfigure(encoding="utf-8")

SRC = os.path.expanduser(r"~\.codex\config.toml")
PIGEON_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DST = os.path.join(PIGEON_DIR, "codex-home", "config.toml")

text = open(SRC, encoding="utf-8", errors="replace").read()
text = re.sub(r"(?m)^notify\s*=.*\n", "", text)
open(DST, "w", encoding="utf-8", newline="").write(text)

home = os.path.join(PIGEON_DIR, "codex-home")
print("已刷新:", DST)
print("CODEX_HOME 里现有文件:", sorted(os.listdir(home)))
print("auth.json 是否在:", os.path.exists(os.path.join(home, "auth.json")))
