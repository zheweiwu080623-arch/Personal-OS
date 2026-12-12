#!/usr/bin/env python3
"""Pigeon —— 用邮件把你的本地 AI agent 接到任意设备上。

手机 / 平板 / 工作本发一封邮件 -> 本机的 Codex（或任何命令行 agent）执行
-> 结果原路回信。不需要公网、不需要域名、不需要科学上网、不需要第三方账号。

单文件、零第三方依赖（只用 Python 标准库），配置与状态都在脚本旁边。

常用命令:
    python pigeon.py --init        交互式生成配置（第一次用这个）
    python pigeon.py --selftest    离线自检：不联网验证整条流水线
    python pigeon.py --once        跑一轮（适合交给计划任务）
    python pigeon.py --loop        常驻轮询（推荐）
    python pigeon.py --status      查看队列与最近任务
    python pigeon.py --threads     列出可同步的 Codex 会话（配合 --bind-thread）
    python pigeon.py --dry-run X.eml   处理一个本地邮件的副本，只写出回信不发送

安全提示: 配置文件里会保存邮箱授权码，请勿把它提交到 Git（.gitignore 已排除）。
"""

from __future__ import annotations

import argparse
import base64
import email
import email.policy
import email.utils
import getpass
import imaplib
import json
import logging
import os
import re
import shutil
import smtplib
import sqlite3
import subprocess
import sys
import warnings
import tempfile
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path

APP_NAME = "Pigeon"
APP_VERSION = "0.1.0"
HERE = Path(__file__).resolve().parent

# Windows 特有：从 pythonw（无控制台）启动**控制台程序**时，系统会默认新建一个
# 控制台窗口 —— 屏幕上就会"莫名其妙"闪出一个黑框（2026-09-19 用户反馈后定位）。
# 加上 CREATE_NO_WINDOW 后：子进程照常通过管道拿到输出，但不会建窗口。
NO_WINDOW_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0

# 自服务重启（2026-09-19）：想换新代码时不用提权去结束进程 ——
# 谁都能往这个文件里"投一张纸条"，常驻循环下一轮看到就自己退出，
# 看护脚本（PigeonLauncher / pigeon-guard）随即用新代码把它拉起来。
RESTART_FLAG = HERE / "pigeon.restart"
CONFIG_PATH = HERE / "pigeon.config.json"

LOG = logging.getLogger("pigeon")

# ---------------------------------------------------------------- 基础设施


_CRASH_STREAM = None


def parent_process_info() -> tuple[int, str]:
    """返回 (父进程 pid, 父进程可执行文件名)。

    用途：把"是谁启动了我"写进日志。2026-09-19 的故障里，托盘和守护进程是被
    Codex 桌面端自动更新时连带结束的（更新用 ForceTargetApplicationShutdown
    关掉自己那棵进程树），可当时没有任何记录能说明这一点，只能靠推测。
    留下父进程信息后，下一次同类事件一眼就能确认。
    """
    try:
        ppid = int(os.getppid())
    except Exception:
        return 0, "?"
    if os.name != "nt" or not ppid:
        return ppid, "?"
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = kernel32.OpenProcess(0x1000, False, ppid)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return ppid, "?"
        try:
            size = wintypes.DWORD(1024)
            buf = ctypes.create_unicode_buffer(1024)
            if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                return ppid, Path(buf.value).name
        finally:
            kernel32.CloseHandle(handle)
    except Exception as exc:
        LOG.warning("IMAP attempt receipt persistence failed: %s", type(exc).__name__)
    return ppid, "?"


def install_crash_logging(log_path: Path) -> None:
    """让"进程为什么没了"变成可查的证据。

    pythonw.exe 没有控制台：未捕获异常、解释器崩溃、看护线程挂掉，过去全是
    静默消失——日志里只剩最后一轮收信记录，看护那边也只看到心跳停了。
    这里挂上 faulthandler（原生崩溃会写栈）和两个未捕获异常钩子。
    """
    global _CRASH_STREAM
    try:
        import faulthandler

        crash_path = log_path.with_name(log_path.name + ".crash")
        _CRASH_STREAM = open(crash_path, "a", buffering=1, encoding="utf-8", errors="replace")
        faulthandler.enable(file=_CRASH_STREAM, all_threads=True)
    except Exception:
        _CRASH_STREAM = None

    def _excepthook(exc_type, exc, tb):
        LOG.error("未捕获异常，进程即将退出：%s", exc, exc_info=(exc_type, exc, tb))
        if _CRASH_STREAM is not None:
            try:
                import traceback

                _CRASH_STREAM.write(
                    f"\n=== {datetime.now().isoformat(timespec='seconds')} 未捕获异常 ===\n")
                traceback.print_exception(exc_type, exc, tb, file=_CRASH_STREAM)
                _CRASH_STREAM.flush()
            except Exception:
                pass

    sys.excepthook = _excepthook

    # 注意：这个形参不能以 "args" 结尾 —— --selftest 会扫描源码里所有
    # 「…args.属性」形式的引用，用来检查命令行参数是否都定义了，会被误判。
    def _thread_excepthook(hook):
        LOG.error("线程 %s 未捕获异常：%s", getattr(hook.thread, "name", "?"),
                  hook.exc_value,
                  exc_info=(hook.exc_type, hook.exc_value, hook.exc_traceback))

    try:
        threading.excepthook = _thread_excepthook
    except Exception:
        pass


def setup_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S %z")


def setup_logging(log_path: Path, quiet: bool = False) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    if log_path.exists() and log_path.stat().st_size > 5 * 1024 * 1024:
        backup = log_path.with_suffix(".log.1")
        try:
            if backup.exists():
                backup.unlink()
            log_path.rename(backup)
        except OSError:
            pass

    LOG.setLevel(logging.INFO)
    LOG.handlers.clear()
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%dT%H:%M:%S")
    try:
        from pigeon.services.redaction import RedactionFilter
        redactor = RedactionFilter()
    except Exception:
        redactor = None

    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(formatter)
    if redactor:
        file_handler.addFilter(redactor)
    LOG.addHandler(file_handler)

    if not quiet:
        stream_handler = logging.StreamHandler(sys.stdout)
        stream_handler.setFormatter(formatter)
        if redactor:
            stream_handler.addFilter(redactor)
        LOG.addHandler(stream_handler)


class ConfigError(RuntimeError):
    pass


def call_with_deadline(func, seconds: float):
    """在后台线程里跑阻塞调用，超时就不再等它（DNS 卡住时也不会吊死整个程序）。"""
    box: dict = {}

    def runner() -> None:
        try:
            box["value"] = func()
        except BaseException as exc:  # noqa: BLE001 - 原样抛给调用方
            box["error"] = exc

    thread = threading.Thread(target=runner, daemon=True)
    thread.start()
    thread.join(seconds)
    if thread.is_alive():
        raise TimeoutError(f"操作超过 {seconds:.0f} 秒仍未响应（网络或服务器无应答）")
    if "error" in box:
        raise box["error"]
    return box.get("value")


DEFAULT_TASK_TEMPLATE = (
    "这是一封通过邮件派发的任务，请直接完成。\n"
    "要求：\n"
    "1) 能一步完成就不要分两步，不要探索与任务无关的目录或文件；\n"
    "2) 完成后用不超过 {brief} 字汇报，先说结论；\n"
    "3) 信息不足时直接说明缺什么，不要猜。\n\n"
    "--- 邮件正文 ---\n"
    "{prompt}\n"
    "--- 邮件正文结束 ---"
)


DEFAULT_JOB_PROMPT = (
    "你是我的科研助手。下面是从 arXiv 抓到的候选论文清单（标题 / 作者 / 分类 / 摘要片段 / 链接）。\n"
    "我的研究方向：模块化 AI Agent —— agent 架构、工具与能力选择、记忆、自主规划、"
    "多智能体、评测，以及个性化与多模态交互。\n\n"
    "请从候选里挑出与我最相关的 {min_items}~{max_items} 篇（宁少而准），按相关度排序，每篇给出：\n"
    "1) 标题 + arXiv 链接\n"
    "2) 2~3 句：它解决什么问题、为什么和我的方向相关\n"
    "3) 建议：精读 / 泛读 / 只看摘要\n\n"
    "如果真正相关的不足 {min_items} 篇，就如实说明，不要凑数。全文控制在 800 字以内。\n\n"
    "--- 候选清单（共 {count} 条）---\n"
    "{data}\n"
    "--- 候选清单结束 ---"
)


WEEKDAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]


"""多线通知的默认配置（2026-10-02）：线1 经本机 Cairn（默认开）、线2 Bark 直推（填了 key 才用）、
线3 任意 webhook（飞书机器人等，填了 url 才用）。三条**并列**，互不依赖、谁成功都算通知到了。
（描述文案要与 pigeon/services/notifier.py 的 DEFAULT_LINES 保持一致 —— parity 测试会盯着。）"""
NOTIFY_DEFAULT_LINES = [
    {"kind": "cairn", "enabled": True},
    {"kind": "bark", "enabled": False, "key": "", "server": "https://api.day.app", "level": "active"},
    {"kind": "webhook", "enabled": False, "url": "", "format": "plain"},
]


def default_config() -> dict:
    return {
        "imap": {
            "host": "imap.163.com",
            "port": 993,
            "user": "你的中转邮箱@163.com",
            "password": "在这里填授权码（不是登录密码）",
            "mailbox": "INBOX",
            "reuse": True,
            "use_ssl": True,
        },
        "smtp": {
            "host": "smtp.163.com",
            "port": 465,
            "user": "你的中转邮箱@163.com",
            "password": "在这里填授权码（不是登录密码）",
            "use_ssl": True,
            "from_name": APP_NAME,
        },
        # 只有这些地址发来的邮件会被执行；空列表 = 不接任何指令（安全默认）
        "allow_senders": ["你的常用邮箱@qq.com"],
        # 例如 "[pigeon]"，留空表示不要求主题前缀
        "require_prefix": "",
        # agent 的工作目录（邮件任务在这里执行，建议单独开一个目录）
        "workdir": str(HERE / "workspace"),
        # 入站附件（2026-10-08）：邮件里的附件以前会被直接丢掉，agent 只拿到正文，
        # "把这个文件处理一下"这类指令必然落空。现在附件落到 workdir/<dir>/<YYYYMMDD>/，
        # 路径会写进任务正文，agent 直接就能读。max_mb 只挡超大附件。
        "attachments": {
            "enabled": True,
            "dir": "inbox_files",
            "max_mb": 25,
            "reply_echo": True,
        },
        "poll_interval_sec": 45,
        # 发送失败的回信自动补发：最快多久试一次（秒）与每轮最多补发几封
        "outbox_retry_sec": 900,
        "outbox_retry_max": 1,
        # 只补发"这么新的"回信（秒）。历史 .eml 是已发送的留档，
        # 补丁之前它们不会被改名，所以必须靠时间窗把它们排除在补发之外。
        "outbox_retry_max_age_sec": 86400,
        # 备用通道（2026-10-01）：邮件发不出去时，把同一条内容改投**本机 Cairn**，
        # 只走 127.0.0.1、不需要外网也不需要新凭据；Cairn 会写进「通知」页（可选推手机）。
        # 关键：这不改邮件状态 —— 原消息仍留在 outbox，邮件恢复后照旧补发（宁可收到两次，
        # 也不要"以为发出去了其实没有"）。不想要就写 "enabled": false。
        "fallback": {
            "enabled": True,
            "url": "http://127.0.0.1:3210/api/local-drop",
            "timeout_sec": 5,
            "push": True,
        },
        # 通知加速（2026-10-02，路线图 v0.3 的第一块）：任务跑完 / 回信发出去之后，
        # 往手机推**一条短句**（"你要的结果好了"），不用等邮件的往返。
        # 走的还是本机 Cairn 的投递口（Bark 的 key 在 Cairn 里，Pigeon 不另存凭据）。
        # 关掉：把 enabled 写 false。
        "notify": {
            "enabled": True,
            "max_chars": 140,
            # 并列的几条通知线：线1 经本机 Cairn（内容进通知页 + 它去推 Bark）、
            # 线2 Bark 直推（填 key 才生效，**不经过 Cairn** —— Cairn 挂了也能提醒你）、
            # 线3 任意 webhook（飞书机器人填 url + format:"feishu"）。
            "lines": [dict(x) for x in NOTIFY_DEFAULT_LINES],
        },
        # 分流（2026-10-02，用户要求"做分流"）：按**主题前缀**把邮件分到不同的线。
        # 每条线可以有自己的：任务模板（task_template）、Codex 会话（session，留空 = 用全局
        # agent.sync_thread）、"这条线要不要推手机"（notify）。
        # **不做多收件箱** —— 一个邮箱 + 前缀就够，而且"谁发的"仍然由 allow_senders 把关。
        # 匹配：前缀最长的先匹配（大小写不敏感）；空前缀 = 兜底（匹配所有）。
        # 一封都没匹配上（且没有兜底）→ 那封邮件不执行（和以前 require_prefix 的行为一致）。
        "routes": [
            {"id": "paper", "label": "论文", "prefix": "[论文]",
             "session": "", "task_template": "", "notify": True},
            {"id": "life", "label": "生活", "prefix": "[生活]",
             "session": "", "task_template": "", "notify": True},
            {"id": "misc", "label": "杂事", "prefix": "",
             "session": "", "task_template": "", "notify": True},
        ],
        # 心跳写文件的间隔（秒）：由独立心跳线程负责，见 HeartbeatThread 的说明
        "heartbeat_sec": 20,
        # 反向看护：托盘/看护脚本掉了就自动拉回来（用户在托盘里主动"关闭托盘"时不打扰）
        "guard_launcher": True,
        # 一轮最多处理几封邮件，避免一次涌入打爆机器
        "max_tasks_per_run": 3,
        "agent": {
            # 留空 = 自动查找 codex（PATH 找不到时会扫描常见安装位置）
            "command": "",
            # 给 agent 子进程单独加/覆盖的环境变量（支持 {workdir} {thread} {lastfile}）。
            # 用途之一：把 CODEX_HOME 指到 Pigeon 自己的那一份 Codex 配置/登录态，
            # 免得和 Codex 桌面端抢同一份 auth.json（2026-10-05 的真因）。
            "env": {},
            # {workdir} {lastfile} {thread} {prompt_file} 会被替换
            "new_args": [
                "codex", "exec", "--skip-git-repo-check",
                "-C", "{workdir}", "-s", "workspace-write",
                "-c", "forced_login_method=\"chatgpt\"",
                "--json", "-o", "{lastfile}", "-",
            ],
            "resume_args": [
                "codex", "exec", "resume", "{thread}",
                "--skip-git-repo-check",
                "-c", "forced_login_method=\"chatgpt\"",
                "--json", "-o", "{lastfile}", "-",
            ],
            "timeout_sec": 1800,
            "reply_limit_chars": 12000,
            # 设为 false 可关闭"同一发件人续接上一轮会话"
            "keep_session": True,
            # 「同步会话」：填一个 Codex 会话 id（用 --bind-thread 挑），
            # 之后每封邮件都会被追加进这个会话，邮件指令与结果就同步出现在
            # Codex 的会话历史里。留空 = 每封邮件各自独立会话（默认）。
            "sync_thread": "",
            # 每次执行前备份登录态，万一被 agent 侧副作用登出可以自动恢复
            "protect_auth": True,
            # 留空 = 跟随全局配置；填 low / medium / high 会按任务调用覆盖
            "reasoning_effort": "",
            # 要求 agent 汇报的长度上限（写在提示词里）
            "brief_chars": 200,
            # 包在邮件正文外面的任务约束模板；设为 "{prompt}" 可关闭包装
            "task_template": DEFAULT_TASK_TEMPLATE,
        },
        "paths": {
            "state": "pigeon.state.sqlite3",
            "log": "pigeon.log",
            "outbox": "outbox",
            "heartbeat": "pigeon.heartbeat",
            "pid": "pigeon.pid",
        },
        # 定时作业：到点自动跑一个提示词，把结果发到指定邮箱（见 --run-job / --add-arxiv-job）
        "jobs": [],
        # 花费护栏：给每封邮件指令设上限，超了就拒收并回信说明
        "budget": {
            "enabled": True,
            # 单价（元/百万 tokens）。高峰时段按下面 peak_multiplier 翻倍。
            "price": {"cache_hit": 0.02, "cache_miss": 1.0, "output": 4.0},
            "peak_multiplier": 2.0,
            # 高峰时段口径（用户 2026-09-18 确认，与官方价格表一致）：
            # 周一至周五 09:00-12:00 与 14:00-18:00（北京时间），其余时间空闲、价格减半。
            "peak_days": "MON-FRI",
            "peak_windows": [[9, 12], [14, 18]],
            "per_task_cny": 1.5,     # 单封超了就标红提示（不阻断）
            "daily_cny": 6.0,        # 当日累计超过就拒收新指令
            "weekly_cny": 25.0,      # 本周累计超过就拒收新指令
        },
    }


def resolve_path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else (HERE / path)


def load_config() -> dict:
    """加载配置。凭据一律从环境变量读取，不在 JSON 中存放明文。"""
    if not CONFIG_PATH.exists():
        raise ConfigError(
            f"找不到配置文件 {CONFIG_PATH}" + chr(10) +
            "先运行: python {Path(__file__).name} --init"
        )
    try:
        cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"配置文件不是合法 JSON: {exc}") from exc

    # 尝试从 .env 文件加载环境变量（如果存在）
    _load_dotenv()

    merged = default_config()
    for key, value in cfg.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key].update(value)
        else:
            merged[key] = value

    # 凭据收敛（2026-10-14）：纯环境变量模式。
    # 密码/密钥不再存 JSON，一律从环境变量读取。
    # 若配置文件中仍发现明文密码（旧数据），剥离它并警告。
    for section in ("imap", "smtp"):
        env_var = {
            "imap": "PIGEON_IMAP_PASSWORD",
            "smtp": "PIGEON_SMTP_PASSWORD",
        }[section]
        env_pass = os.environ.get(env_var)
        if env_pass:
            merged[section]["password"] = env_pass
        else:
            # 无环境变量时，若配置文件里有明文，复用旧的（兼容）；否则报错
            file_pass = merged[section].get("password", "")
            if file_pass and file_pass != "在这里填授权码（不是登录密码）":
                merged[section]["password"] = file_pass
                warnings.warn(
                    f"{CONFIG_PATH} 中 {section}.password 仍是明文，"
                    f"建议改用环境变量 {env_var}",
                    RuntimeWarning,
                )
            else:
                merged[section]["password"] = ""

    return merged


def _load_dotenv() -> None:
    """从 CONFIG_PATH 同级目录加载 .env（KEY=VALUE 每行一个）。"""
    env_path = CONFIG_PATH.parent / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip("'").strip('"')
        if key and key not in os.environ:
            os.environ[key] = value
def save_config(cfg: dict) -> None:
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- 状态存储


SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    msgid      TEXT PRIMARY KEY,
    uid        TEXT,
    sender     TEXT NOT NULL,
    subject    TEXT,
    body       TEXT,
    status     TEXT NOT NULL,        -- lifecycle: pending / executing / execution_done / submitted /
                                     -- fallback_local / delivery_failed / failed / uncertain / skipped
    execution_status TEXT,           -- pending / executing / done / failed / skipped / unknown
    delivery_status  TEXT,           -- not_attempted / submitted / fallback_local / failed / dry_run / unknown
    delivery_detail  TEXT,
    delivery_updated_at TEXT,
    delivery_outbox  TEXT,
    external_confirmation TEXT,
    attempts   INTEGER NOT NULL DEFAULT 0,
    thread_id  TEXT,
    error      TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    sender     TEXT PRIMARY KEY,
    thread_id  TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS kv (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.conn = sqlite3.connect(path, timeout=30)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self._migrate()
        self.conn.commit()

    def close(self) -> None:
        try:
            conn = getattr(self, "conn", None)
            if conn is not None:
                conn.close()
        except sqlite3.Error:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    def __del__(self):
        self.close()

    def _migrate(self) -> None:
        """给老库补上新列（幂等）。"""
        existing = {row[1] for row in self.conn.execute("PRAGMA table_info(messages)")}
        for column, ddl in (("cost_cny", "REAL"), ("tokens_in", "INTEGER"),
                            ("tokens_cached", "INTEGER"), ("tokens_out", "INTEGER"),
                            ("finished_ts", "REAL"), ("execution_status", "TEXT"),
                            ("delivery_status", "TEXT"), ("delivery_detail", "TEXT"),
                            ("delivery_updated_at", "TEXT"), ("delivery_outbox", "TEXT"),
                            ("external_confirmation", "TEXT")):
            if column not in existing:
                self.conn.execute(f"ALTER TABLE messages ADD COLUMN {column} {ddl}")

    def set_usage(self, msgid: str, cost: float | None, tin: int, cached: int,
                  tout: int, finished_ts: float) -> None:
        self.conn.execute(
            "UPDATE messages SET cost_cny = ?, tokens_in = ?, tokens_cached = ?, "
            "tokens_out = ?, finished_ts = ? WHERE msgid = ?",
            (cost, tin, cached, tout, finished_ts, msgid),
        )
        self.conn.commit()

    def spent_since(self, since_ts: float) -> float:
        row = self.conn.execute(
            "SELECT COALESCE(SUM(cost_cny), 0) AS total FROM messages "
            "WHERE finished_ts IS NOT NULL AND finished_ts >= ?",
            (since_ts,),
        ).fetchone()
        return float(row["total"] or 0.0)

    def recent_spend(self, limit: int = 10) -> list[sqlite3.Row]:
        return list(self.conn.execute(
            "SELECT subject, status, cost_cny, tokens_in, tokens_cached, tokens_out, finished_ts "
            "FROM messages WHERE finished_ts IS NOT NULL ORDER BY finished_ts DESC LIMIT ?",
            (limit,),
        ))

    def add_spend(self, msgid: str, subject: str, cost: float, tin: int, cached: int,
                  tout: int, finished_ts: float) -> None:
        """记一笔没有邮件往来的花费（例如定时作业），也计入预算。"""
        stamp = now_iso()
        self.conn.execute(
            "INSERT OR REPLACE INTO messages "
            "(msgid, uid, sender, subject, body, status, attempts, created_at, updated_at, "
            " cost_cny, tokens_in, tokens_cached, tokens_out, finished_ts) "
            "VALUES (?, '', 'job', ?, '', 'done', 1, ?, ?, ?, ?, ?, ?, ?)",
            (msgid, subject, stamp, stamp, cost, tin, cached, tout, finished_ts),
        )
        self.conn.commit()

    def seen(self, msgid: str) -> bool:
        row = self.conn.execute("SELECT 1 FROM messages WHERE msgid = ?", (msgid,)).fetchone()
        return row is not None

    def add_message(self, msgid: str, uid: str, sender: str, subject: str, body: str) -> None:
        stamp = now_iso()
        self.conn.execute(
            "INSERT OR IGNORE INTO messages "
            "(msgid, uid, sender, subject, body, status, execution_status, "
            " delivery_status, attempts, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, 'pending', 'pending', 'not_attempted', 0, ?, ?)",
            (msgid, uid, sender, subject, body, stamp, stamp),
        )
        self.conn.commit()

    def pending(self, limit: int) -> list[sqlite3.Row]:
        return list(
            self.conn.execute(
                "SELECT * FROM messages WHERE status = 'pending' ORDER BY created_at LIMIT ?",
                (limit,),
            )
        )

    def finish(self, msgid: str, status: str, thread_id: str | None = None, error: str | None = None) -> None:
        execution_status = "done" if status == "done" else status
        lifecycle = "execution_done" if status == "done" else status
        self.conn.execute(
            "UPDATE messages SET status = ?, execution_status = ?, "
            "thread_id = COALESCE(?, thread_id), error = ?, updated_at = ? WHERE msgid = ?",
            (lifecycle, execution_status, thread_id, error, now_iso(), msgid),
        )
        self.conn.commit()

    def set_delivery(self, msgid: str, status: str, detail: str = "",
                     outbox: str | Path | None = None,
                     external_confirmation: str | None = None) -> None:
        """Persist delivery separately from execution; never infer either from the other."""
        if not msgid:
            return
        allowed = {"not_attempted", "submitted", "fallback_local", "failed",
                   "dry_run", "unknown", "delivery_unknown", "confirmed_external"}
        delivery = status if status in allowed else "unknown"
        lifecycle = {
            "submitted": "submitted",
            "confirmed_external": "submitted",
            "fallback_local": "fallback_local",
            "failed": "delivery_failed",
            "dry_run": "dry_run",
            "unknown": "unknown",
            "delivery_unknown": "delivery_unknown",
            "not_attempted": "unknown",
        }[delivery]
        if external_confirmation is None:
            external_confirmation = (
                "not_attempted" if delivery == "dry_run" else "unknown")
        self.conn.execute(
            "UPDATE messages SET status = ?, delivery_status = ?, delivery_detail = ?, "
            "delivery_updated_at = ?, delivery_outbox = COALESCE(?, delivery_outbox), "
            "external_confirmation = ?, updated_at = ? WHERE msgid = ?",
            (lifecycle, delivery, detail or None, now_iso(), str(outbox) if outbox else None,
             external_confirmation, now_iso(), msgid),
        )
        self.conn.commit()

    # ---- C7（2026-10-04 拍板）：executing 中间态 + at-most-once -------------------
    # attempts 现在的含义是"开始执行过几次"（在 claim 里 +1），不再是"收尾过几次"。

    def claim(self, msgid: str) -> bool:
        """执行**之前**先落盘成 executing。返回 True 表示这条归我，可以执行。

        为什么要有这一步：以前的顺序是"执行完 → 写 done/failed"，所以执行到一半
        掉电/被杀时，这行还停在 pending，下次启动就会被当成没跑过、**再跑一遍**。
        先认领再执行，才能让"不确定"这件事被看见（见 recover_orphans）。
        """
        cur = self.conn.execute(
            "UPDATE messages SET status = 'executing', execution_status = 'executing', "
            "attempts = attempts + 1, updated_at = ? "
            "WHERE msgid = ? AND status = 'pending'",
            (now_iso(), msgid),
        )
        self.conn.commit()
        return cur.rowcount == 1

    def orphaned(self) -> list[sqlite3.Row]:
        """上次运行停在 executing、也就是"执行到一半被打断"的那些。"""
        return list(
            self.conn.execute(
                "SELECT * FROM messages WHERE status = 'executing' ORDER BY created_at"
            )
        )

    def uncertain(self) -> list[sqlite3.Row]:
        return list(
            self.conn.execute(
                "SELECT * FROM messages WHERE status = 'uncertain' ORDER BY updated_at"
            )
        )

    def mark_uncertain(self, msgid: str, why: str) -> None:
        self.conn.execute(
            "UPDATE messages SET status = 'uncertain', execution_status = 'unknown', "
            "error = ?, updated_at = ? WHERE msgid = ?",
            (why, now_iso(), msgid),
        )
        self.conn.commit()

    def requeue(self, msgid: str, why: str = "") -> None:
        """人工把 uncertain 放回队列（唯一的重跑入口）。"""
        self.conn.execute(
            "UPDATE messages SET status = 'pending', execution_status = 'pending', "
            "delivery_status = 'not_attempted', error = ?, updated_at = ? "
            "WHERE msgid = ? AND status = 'uncertain'",
            (why or "由用户手动放回队列", now_iso(), msgid),
        )
        self.conn.commit()

    def bodies_with_attachments(self) -> list[sqlite3.Row]:
        """正文里带附件块的任务（附件路径自愈用）。"""
        return list(
            self.conn.execute(
                "SELECT msgid, body FROM messages WHERE body LIKE '%--- 附件（Pigeon%' "
                "ORDER BY created_at"
            )
        )

    def messages_with_uid(self) -> list[sqlite3.Row]:
        """带 UID 的任务（＝收信来的），用来按 `{uid}_` 回查磁盘上的附件。"""
        return list(
            self.conn.execute(
                "SELECT msgid, uid, body FROM messages "
                "WHERE uid IS NOT NULL AND uid <> '' ORDER BY created_at"
            )
        )

    def set_body(self, msgid: str, body: str) -> None:
        self.conn.execute(
            "UPDATE messages SET body = ?, updated_at = ? WHERE msgid = ?",
            (body, now_iso(), msgid),
        )
        self.conn.commit()

    def backup_to(self, target: Path) -> None:
        """用 SQLite 自己的备份 API 复制一份（开着 WAL 也安全）。"""
        dest = sqlite3.connect(str(target))
        try:
            self.conn.backup(dest)
        finally:
            dest.close()

    def get_session(self, sender: str) -> str | None:
        row = self.conn.execute(
            "SELECT thread_id FROM sessions WHERE sender = ?", (sender,)
        ).fetchone()
        return row["thread_id"] if row else None

    def set_session(self, sender: str, thread_id: str) -> None:
        self.conn.execute(
            "INSERT INTO sessions (sender, thread_id, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(sender) DO UPDATE SET thread_id = excluded.thread_id, "
            "updated_at = excluded.updated_at",
            (sender, thread_id, now_iso()),
        )
        self.conn.commit()

    def clear_session(self, sender: str) -> None:
        self.conn.execute("DELETE FROM sessions WHERE sender = ?", (sender,))
        self.conn.commit()

    def get_kv(self, key: str) -> str | None:
        row = self.conn.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    def set_kv(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO kv (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        self.conn.commit()

    def summary(self) -> list[sqlite3.Row]:
        return list(
            self.conn.execute(
                "SELECT msgid, sender, subject, status, attempts, thread_id, updated_at "
                "FROM messages ORDER BY updated_at DESC LIMIT 15"
            )
        )


# ---------------------------------------------------------------- 邮件解析


def decode_header_value(raw: str | None) -> str:
    if not raw:
        return ""
    parts = email.header.decode_header(raw)
    out = []
    for text, charset in parts:
        if isinstance(text, bytes):
            out.append(text.decode(charset or "utf-8", errors="replace"))
        else:
            out.append(text)
    return "".join(out).strip()


def html_to_text(html: str) -> str:
    text = re.sub(r"(?is)<(script|style).*?</\1>", "", html)
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</p>", "\n\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = (text.replace("&nbsp;", " ").replace("&amp;", "&")
                .replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"'))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


QUOTE_MARKERS = (
    re.compile(r"^-{2,}\s*原始邮件\s*-{2,}"),
    re.compile(r"^-{2,}\s*Original Message\s*-{2,}", re.I),
    re.compile(r"^在\s.+\s写道[:：]\s*$"),
    re.compile(r"^On .+ wrote:\s*$"),
    re.compile(r"^发件人[:：]"),
    re.compile(r"^From:\s.+", re.I),
)


def strip_quoted(text: str) -> str:
    lines: list[str] = []
    for line in text.splitlines():
        if any(marker.match(line.strip()) for marker in QUOTE_MARKERS):
            break
        if line.lstrip().startswith(">"):
            continue
        lines.append(line)
    return "\n".join(lines).strip()


def extract_body(message: email.message.Message) -> str:
    plain: str | None = None
    html: str | None = None
    for part in message.walk():
        if part.is_multipart():
            continue
        ctype = part.get_content_type()
        if ctype not in ("text/plain", "text/html"):
            continue
        try:
            payload = part.get_payload(decode=True) or b""
            charset = part.get_content_charset() or "utf-8"
            content = payload.decode(charset, errors="replace")
        except Exception:
            continue
        if ctype == "text/plain" and plain is None:
            plain = content
        elif ctype == "text/html" and html is None:
            html = content
    body = plain if plain is not None else (html_to_text(html) if html else "")
    return strip_quoted(body)


# ------------------------------------------------------------- 入站附件（2026-10-08）
#
# 以前邮件里的附件会被直接丢掉：流水线只把正文交给 agent，于是"把这份文件处理一下"
# 这类指令必然落空（2026-10-08 实况：平板上发来的 quiz1 附件压根没进流水线）。
# 现在附件会落到 workdir/<dir>/<YYYYMMDD>/ 下，并把路径写进任务正文。

ATTACHMENT_BLOCK_BEGIN = "--- 附件（Pigeon 已保存到本机，可直接读取）---"
ATTACHMENT_BLOCK_END = "--- 附件结束 ---"
WINDOWS_BAD_CHARS = '<>:"/\\|?*'


def safe_filename(name: str, fallback: str = "attachment.bin") -> str:
    """把附件名洗成能直接落盘的名字：去掉路径成分与非法字符，并限长。"""
    name = decode_header_value(name or "")
    name = name.replace("\\", "/").split("/")[-1]
    name = "".join(ch for ch in name if ch.isprintable() and ch not in WINDOWS_BAD_CHARS)
    name = re.sub(r"\s+", " ", name).strip().strip(".")
    if not name:
        return fallback
    if len(name) > 120:
        stem, dot, ext = name.rpartition(".")
        if dot and len(ext) <= 12:
            name = stem[:120 - len(ext) - 1] + "." + ext
        else:
            name = name[:120]
    return name


def extract_attachments(message: email.message.Message) -> list[dict]:
    """挑出真正的附件（有文件名、或明确标了 attachment），并解出字节。"""
    found: list[dict] = []
    for part in message.walk():
        if part.is_multipart():
            continue
        filename = part.get_filename()
        disposition = str(part.get("Content-Disposition") or "")
        if not filename and "attachment" not in disposition.lower():
            continue
        try:
            payload = part.get_payload(decode=True) or b""
        except Exception:                                       # noqa: BLE001
            continue
        if not payload:
            continue
        found.append({
            "filename": decode_header_value(filename) if filename else "",
            "ctype": part.get_content_type(),
            "bytes": payload,
        })
    return found


def save_attachments(cfg: dict, uid: str, attachments: list[dict]) -> list[dict]:
    """把附件写进 workdir/<dir>/<YYYYMMDD>/，返回 [{"name", "path", "size"}]。"""
    conf = cfg.get("attachments") or {}
    if not conf.get("enabled", True) or not attachments:
        return []
    limit_mb = int(conf.get("max_mb", 25) or 25)
    folder = (resolve_path(cfg["workdir"]) / str(conf.get("dir") or "inbox_files")
              / datetime.now().strftime("%Y%m%d"))
    saved: list[dict] = []
    taken: set[str] = set()
    for index, item in enumerate(attachments, 1):
        data = item.get("bytes") or b""
        if len(data) > limit_mb * 1024 * 1024:
            LOG.warning("附件超过 %d MB，已跳过：%s", limit_mb, item.get("filename") or "(无名)")
            continue
        name = safe_filename(item.get("filename") or "", fallback=f"attachment-{index}.bin")
        stem, dot, ext = name.rpartition(".")
        base, suffix = (stem, "." + ext) if dot else (name, "")
        candidate = f"{uid}_{base}{suffix}"
        n = 1
        # 同一封邮件（同一个 UID）重跑时**覆盖**同名附件；只有同一封邮件里出现
        # 重名的多个附件时才加 -1/-2 后缀。
        while candidate.lower() in taken:
            candidate = f"{uid}_{base}-{n}{suffix}"
            n += 1
        taken.add(candidate.lower())
        try:
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / candidate
            target.write_bytes(data)
        except Exception as exc:                                # noqa: BLE001
            LOG.error("附件落盘失败（%s）：%s", candidate, exc)
            continue
        # 同时记一份"工作区相对路径"：正文里只写绝对路径的话，工作区一搬家，
        # 历史任务里的附件就全部指向不存在的文件（2026-10-15 实测踩到）。
        saved.append({
            "name": name,
            "path": target,
            "size": len(data),
            "rel": f"{conf.get('dir') or 'inbox_files'}/{folder.name}/{candidate}",
        })
        LOG.info("附件已保存：%s（%.0f KB）", target, len(data) / 1024)
    return saved


def attachment_block(saved: list[dict]) -> str:
    """写进任务正文的附件清单；没有附件就返回空串。

    每条给两行：**绝对路径**（agent 直接能打开）+ **工作区相对路径**（搬了家也找得回来）。
    第二行不以 "- " 开头，所以 attachments_of_body() 只认第一行，不受影响。
    """
    if not saved:
        return ""
    lines = [ATTACHMENT_BLOCK_BEGIN]
    for item in saved:
        lines.append(f"- {item['path']}（{item['size'] / 1024:.0f} KB）")
        if item.get("rel"):
            lines.append(f"  ↳ 工作区相对路径：{item['rel']}")
    lines.append(ATTACHMENT_BLOCK_END)
    return "\n".join(lines)


def attachments_of_body(body: str) -> list[str]:
    """从任务正文里读回附件路径（回信抬头与自检用）。"""
    paths: list[str] = []
    inside = False
    for line in (body or "").splitlines():
        stripped = line.strip()
        if stripped == ATTACHMENT_BLOCK_BEGIN:
            inside = True
            continue
        if stripped == ATTACHMENT_BLOCK_END:
            inside = False
            continue
        if inside and stripped.startswith("- "):
            paths.append(stripped[2:].strip())
    return paths


# 正文里每条附件后面跟着"（NN KB）"，取路径时要剥掉 —— 但只剥这种尺寸后缀，
# 文件名自己带括号（如 quiz1第一题内容(1).pdf）不能动。
ATTACHMENT_SIZE_RE = re.compile(r"（\d+(?:\.\d+)? KB）$")


def attachment_paths_of_body(body: str) -> list[str]:
    """正文里的**纯路径**（不带尺寸后缀）。"""
    out = []
    for line in attachments_of_body(body):
        out.append(ATTACHMENT_SIZE_RE.sub("", line).strip())
    return out


def attachments_dir(cfg: dict) -> Path:
    """附件落盘目录（默认 <workdir>/inbox_files）。"""
    conf = cfg.get("attachments") or {}
    return resolve_path(cfg["workdir"]) / str(conf.get("dir") or "inbox_files")


def relocate_path(recorded: str, workdir: Path) -> Path | None:
    """把"旧工作区下的绝对路径"换算到**当前**工作区。

    例：[PIGEON_SOURCE_ROOT]\\workspace\\inbox_files\\20261008\\x.pdf
        → <workdir>\\inbox_files\\20261008\\x.pdf（存在才返回）
    """
    parts = Path(str(recorded or "").strip()).parts
    for anchor in ("workspace", "inbox_files"):
        if anchor not in parts:
            continue
        idx = len(parts) - 1 - parts[::-1].index(anchor)
        tail = parts[idx + 1:] if anchor == "workspace" else parts[idx:]
        if not tail:
            continue
        candidate = workdir / Path(*tail)
        if candidate.is_file():
            return candidate
    return None


def resolve_attachment(cfg: dict, recorded: str) -> Path | None:
    """把一条记录过的附件路径解成"现在真的能打开"的路径；找不到返回 None。"""
    raw = str(recorded or "").strip()
    if not raw:
        return None
    direct = Path(raw)
    if direct.is_file():
        return direct
    moved = relocate_path(raw, resolve_path(cfg["workdir"]))
    if moved:
        return moved
    # 兜底：按文件名在附件目录里找（同名多个时取排序后的第一个）
    root = attachments_dir(cfg)
    if direct.name and root.is_dir():
        hit = next((p for p in sorted(root.rglob(direct.name)) if p.is_file()), None)
        if hit:
            return hit
    return None


def attachments_for_uid(cfg: dict, uid: str) -> list[dict]:
    """这封邮件**已经落盘**的附件（按 `{uid}_` 前缀找）——重跑时用来补正文。"""
    root = attachments_dir(cfg)
    out: list[dict] = []
    if not uid or not root.is_dir():
        return out
    for path in sorted(root.rglob(f"{uid}_*")):
        if not path.is_file():
            continue
        name = path.name.split("_", 1)[-1]
        rel = path.relative_to(resolve_path(cfg["workdir"])).as_posix()
        out.append({"name": name, "path": path, "size": path.stat().st_size, "rel": rel})
    return out


def repair_attachment_paths(cfg: dict, store: "Store") -> int:
    """自愈：把历史任务正文里**已经失效**的附件路径改写成现在的真实路径。

    为什么需要它：正文里存的是绝对路径，工作区一搬家就全指向不存在的文件，
    之后任何"接着那封邮件继续干"的执行都会读不到附件（2026-10-15 实测：
    10-08 那封记的还是 [PIGEON_SOURCE_ROOT]\\...，而 [PIGEON_SOURCE_ROOT] 已经不存在了）。
    只改**能解析到真实文件**的那些；第一次要写之前先给数据库留备份。
    """
    rows = store.bodies_with_attachments()
    fixed = 0
    filled = 0
    backed_up = False
    for row in rows:
        body = row["body"] or ""
        changed = body
        for recorded in attachment_paths_of_body(body):
            resolved = resolve_attachment(cfg, recorded)
            if resolved and str(resolved) != recorded:
                changed = changed.replace(recorded, str(resolved))
        if changed == body:
            continue
        if not backed_up:
            try:
                stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
                store.backup_to(Path(f"{store.path}.bak-attachpath-{stamp}"))
                LOG.info("附件路径自愈前已备份数据库：%s.bak-attachpath-%s", store.path, stamp)
            except OSError as exc:                              # noqa: BLE001
                LOG.warning("数据库备份失败（继续改，但请留意）：%s", exc)
            backed_up = True
        store.set_body(row["msgid"], changed)
        fixed += 1
        LOG.info("附件路径已自愈：%s", row["msgid"])

    # 第二遍：附件**已经在磁盘上**、正文里却一条都没记的（落了盘但没写进正文，
    # agent 就永远不会知道有这份文件）。按 `{uid}_` 前缀把它补回正文。
    for row in store.messages_with_uid():
        body = row["body"] or ""
        if ATTACHMENT_BLOCK_BEGIN in body:
            continue
        extra = attachments_for_uid(cfg, row["uid"])
        if not extra:
            continue
        if not backed_up:
            try:
                stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
                store.backup_to(Path(f"{store.path}.bak-attachpath-{stamp}"))
            except OSError as exc:                              # noqa: BLE001
                LOG.warning("数据库备份失败（继续改，但请留意）：%s", exc)
            backed_up = True
        store.set_body(row["msgid"], f"{body}\n\n{attachment_block(extra)}".strip())
        filled += 1
        LOG.info("附件记录已补回正文：%s（%d 个）", row["msgid"], len(extra))

    if fixed or filled:
        LOG.info("附件自愈完成：路径改写 %d 条 · 补记附件 %d 条", fixed, filled)
    return fixed + filled


def attach_to_task(cfg: dict, uid: str, parsed: dict) -> str:
    """落盘 + 拼正文：收信入口与 --dry-run 共用这一条路。"""
    saved = save_attachments(cfg, uid, parsed.get("attachments") or [])
    block = attachment_block(saved)
    body = parsed.get("body") or ""
    return (body + "\n\n" + block).strip() if block else body


def parse_email(raw: bytes) -> dict:
    message = email.message_from_bytes(raw, policy=email.policy.default)
    sender = email.utils.parseaddr(message.get("From", ""))[1].lower()
    msgid = (message.get("Message-ID") or "").strip()
    if not msgid:
        msgid = f"<no-id-{sender}-{message.get('Date', '')}-{len(raw)}@pigeon.local>"
    return {
        "msgid": msgid,
        "sender": sender,
        "subject": decode_header_value(message.get("Subject")),
        "date": decode_header_value(message.get("Date")),
        "references": message.get("References") or "",
        "body": extract_body(message),
        "raw": message,
        "attachments": extract_attachments(message),
    }


# ---------------------------------------------------------------- 邮箱收发


def imap_connect(cfg: dict, timeout: int = 30) -> imaplib.IMAP4_SSL:
    imap_cfg = cfg["imap"]
    client = imaplib.IMAP4_SSL(imap_cfg["host"], int(imap_cfg["port"]), timeout=timeout)
    client.login(imap_cfg["user"], imap_cfg["password"])
    # 163 / QQ 要求客户端先声明身份，否则可能报 Unsafe Login
    try:
        client.xatom("ID", f'("name" "{APP_NAME}" "version" "{APP_VERSION}" "vendor" "pigeon")')
    except Exception:
        pass
    client.select(imap_cfg.get("mailbox", "INBOX"))
    return client


class MailSession:
    """保持一个已登录的 IMAP 连接，避免每一轮都重新登录。

    163 对高频登录会风控（本项目已在 2026-09-15 / 09-30 收到两次账号安全提醒），
    而 163 的 IMAP 不支持 IDLE，所以只能用"登录一次、长期复用"来降频。
    连接一旦失效（超时、被服务端断开），下一次取用会自动重新登录。
    """

    def __init__(self) -> None:
        self._client = None
        self._key: tuple | None = None
        self.reuse = True
        self.logins = 0

    def client(self, cfg: dict):
        imap_cfg = cfg["imap"]
        self.reuse = bool(imap_cfg.get("reuse", True))
        key = (imap_cfg["host"], int(imap_cfg["port"]), imap_cfg["user"],
               imap_cfg.get("mailbox", "INBOX"))
        if self._client is not None and self._key == key:
            return self._client
        self.close()
        self._client = imap_connect(cfg)
        self._key = key
        self.logins += 1
        LOG.info("IMAP 登录成功（本次运行第 %d 次登录，之后复用同一连接）", self.logins)
        return self._client

    def drop(self) -> None:
        """连接不可用时丢弃句柄（不尝试 logout），下一轮重新登录。"""
        self._client = None
        self._key = None

    def close(self) -> None:
        client, self._client, self._key = self._client, None, None
        if client is not None:
            try:
                client.logout()
            except Exception:
                pass


MAIL_SESSION = MailSession()


def mark_delivered(path: Path | None) -> None:
    """发送成功后把 .eml 改名为 .eml.sent，避免被当成待发邮件重复发送。"""
    if path is None:
        return
    try:
        target = path.with_name(f"{path.name}.sent")
        if target.exists():
            target = path.with_name(f"{path.stem}-{int(time.time())}.eml.sent")
        path.rename(target)
    except OSError:
        pass


def pending_replies(cfg: dict, limit: int) -> list[Path]:
    """outbox 里还没发出去的回信（只认 reply-*.eml，不碰 Cairn 的 sendmail-*.eml）。"""
    outbox = resolve_path(cfg["paths"]["outbox"])
    if not outbox.exists():
        return []
    max_age = max(300, int(cfg.get("outbox_retry_max_age_sec") or 86400))
    cutoff = time.time() - max_age
    files = [p for p in outbox.glob("reply-*.eml") if p.stat().st_mtime >= cutoff]
    files.sort(key=lambda p: p.stat().st_mtime)
    return files[:limit]


def _outbox_message(store: Store, path: Path, message) -> sqlite3.Row | None:
    """Find the message that produced an outbox file, preferring its stored path."""
    to_addr = email.utils.parseaddr(message.get("To", ""))[1].strip().lower()
    subject = decode_header_value(message.get("Subject")).strip().lower()
    if not to_addr or not subject:
        return None
    rows = list(store.conn.execute(
        "SELECT msgid, delivery_status, delivery_outbox, external_confirmation "
        "FROM messages "
        "WHERE lower(COALESCE(sender, '')) = ? AND lower(COALESCE(subject, '')) = ? "
        "ORDER BY COALESCE(delivery_updated_at, updated_at) DESC",
        (to_addr, subject),
    ))
    wanted = path.resolve()
    for row in rows:
        stored = row["delivery_outbox"]
        if stored:
            try:
                if Path(stored).resolve() == wanted:
                    return row
            except OSError:
                pass
    return rows[0] if rows else None


def retry_outbox(cfg: dict, store: Store, dry_run: bool = False,
                 force: bool = False) -> int:
    """补发之前发送失败、仍留在 outbox 的回信。

    带退避（默认 15 分钟一次），避免 SMTP 凭据失效时每 15 秒都去撞一次登录。
    """
    if dry_run:
        return 0
    from pigeon.services.mail_reliability import RETRY_MAX_ATTEMPTS
    every = max(60, int(cfg.get("outbox_retry_sec") or 900))
    limit = max(1, int(cfg.get("outbox_retry_max") or 3))
    files = pending_replies(cfg, limit)
    if not files:
        return 0
    now = time.time()
    last = float(store.get_kv("outbox_retry_ts") or 0)
    if not force and now - last < every:
        return 0
    store.set_kv("outbox_retry_ts", str(now))
    sent = 0
    for path in files:
        retry_failures = 0
        retry_key = ""
        try:
            raw = path.read_bytes()
            message = email.message_from_bytes(raw, policy=email.policy.default)
            to_addr = email.utils.parseaddr(message.get("To", ""))[1]
            subject = decode_header_value(message.get("Subject"))
            # 正文按原样取（不走去引用逻辑，避免把回信内容截掉）
            text = raw.decode("utf-8", errors="replace")
            body = text.split("\n\n", 1)[1] if "\n\n" in text else text
            if not to_addr:
                LOG.warning("outbox 里的 %s 没有收件人，跳过", path.name)
                continue
            target = _outbox_message(store, path, message)
            if target and target["delivery_status"] == "delivery_unknown":
                LOG.warning("跳过投递结果不确定的回信，等待人工对账：%s", path.name)
                continue
            if target:
                retry_key = f"mail_retry_failures:{target['msgid']}"
                retry_failures = int(store.get_kv(retry_key) or 0)
                if retry_failures >= RETRY_MAX_ATTEMPTS:
                    store.set_kv(f"mail_retry_state:{target['msgid']}", "MANUAL_REQUIRED")
                    LOG.warning("跳过已达到自动重试上限的信件：%s", path.name)
                    continue
            if target and target["delivery_status"] in {"submitted", "confirmed_external"}:
                # A replay can be present on disk after the first SMTP acceptance.
                # Keep the successful transition and only archive the duplicate.
                if not target["external_confirmation"]:
                    store.conn.execute(
                        "UPDATE messages SET external_confirmation = 'unknown' WHERE msgid = ?",
                        (target["msgid"],))
                    store.conn.commit()
                mark_delivered(path)
                LOG.info("跳过已成功的重复补发：%s → %s", path.name, to_addr)
                continue
            smtp_send(cfg, to_addr, subject, body.strip("\n"), None, None)
            if target:
                store.set_delivery(
                    target["msgid"], "submitted",
                    "SMTP accepted after outbox retry; external delivery is not confirmed",
                    outbox=path, external_confirmation="unknown")
                store.set_kv(retry_key, "0")
                store.set_kv(f"mail_next_retry:{target['msgid']}", "")
                store.set_kv(f"mail_retry_state:{target['msgid']}", "")
            mark_delivered(path)
            sent += 1
            LOG.info("补发成功：%s → %s", path.name, to_addr)
        except Exception as exc:
            try:
                target = _outbox_message(store, path, message)
                if target and target["delivery_status"] not in {"submitted", "confirmed_external"}:
                    try:
                        from pigeon.adapters.smtp_mailbox import DeliveryUnknownError
                        from pigeon.services.mail_reliability import classify_mail_error, next_retry_at
                        failure = classify_mail_error(exc, operation="smtp")
                    except Exception:
                        DeliveryUnknownError = RuntimeError
                        failure = {"code": "UNKNOWN", "retryable": False}
                        next_retry_at = lambda **_kw: ""
                    state = "delivery_unknown" if isinstance(exc, DeliveryUnknownError) else "failed"
                    store.set_delivery(
                        target["msgid"], state,
                        f"Outbox retry failed: {failure.get('summary') or type(exc).__name__}",
                        outbox=path, external_confirmation="unknown")
                    retry_failures += 1
                    store.set_kv(retry_key, str(retry_failures))
                    can_retry = (
                        failure.get("retryable") and state == "failed"
                        and retry_failures < RETRY_MAX_ATTEMPTS
                    )
                    store.set_kv(
                        f"mail_next_retry:{target['msgid']}",
                        next_retry_at(failures=retry_failures) if can_retry else "",
                    )
                    store.set_kv(
                        f"mail_retry_state:{target['msgid']}",
                        "SCHEDULED" if can_retry else "MANUAL_REQUIRED",
                    )
            except Exception:  # noqa: BLE001 - retain the original retry error
                pass
            LOG.error("补发失败（留待下次）：%s：%s", path.name, exc)
            break
    return sent


def smtp_send(cfg: dict, to_addr: str, subject: str, body: str, in_reply_to: str | None,
              references: str | None) -> str:
    smtp_cfg = cfg["smtp"]
    message = EmailMessage()
    message["From"] = email.utils.formataddr((smtp_cfg.get("from_name") or APP_NAME, smtp_cfg["user"]))
    message["To"] = to_addr
    message["Subject"] = subject
    message["Date"] = email.utils.formatdate(localtime=True)
    message["Message-ID"] = email.utils.make_msgid(domain=smtp_cfg["user"].split("@")[-1])
    message["X-Pigeon"] = f"{APP_VERSION} result"
    if in_reply_to:
        message["In-Reply-To"] = in_reply_to
    if references:
        message["References"] = references
    elif in_reply_to:
        message["References"] = in_reply_to
    message.set_content(body, charset="utf-8")

    if smtp_cfg.get("use_ssl", True):
        server = smtplib.SMTP_SSL(smtp_cfg["host"], int(smtp_cfg["port"]), timeout=60)
    else:
        server = smtplib.SMTP(smtp_cfg["host"], int(smtp_cfg["port"]), timeout=60)
    try:
        if not smtp_cfg.get("use_ssl", True):
            server.starttls()
        server.login(smtp_cfg["user"], smtp_cfg["password"])
        try:
            server.send_message(message)
        except (smtplib.SMTPServerDisconnected, TimeoutError) as exc:
            from pigeon.adapters.smtp_mailbox import DeliveryUnknownError
            raise DeliveryUnknownError("SMTP 提交后连接断开，投递结果不确定") from exc
    except Exception:
        try:
            server.close()
        except Exception:
            pass
        raise
    try:
        server.quit()
    except Exception:
        # 邮件已经发出去了，这里只是"道别"没握上手，不能算失败（否则会被补发成重复邮件）
        pass
    return message["Message-ID"]


def save_outbox(cfg: dict, name: str, message_text: str) -> Path:
    outbox = resolve_path(cfg["paths"]["outbox"])
    outbox.mkdir(parents=True, exist_ok=True)
    path = outbox / name
    path.write_text(message_text, encoding="utf-8")
    return path


# ---------------------------------------------------------------- agent 调用


THREAD_KEYS = ("thread_id", "threadId", "session_id", "sessionId", "conversation_id")


def codex_home() -> Path:
    return Path(os.environ.get("CODEX_HOME") or (Path.home() / ".codex"))


def candidate_agent_paths() -> list[Path]:
    """agent 命令不在 PATH 里时，去几个常见安装位置找找。

    典型场景：Codex 桌面端把 CLI 装在 %LOCALAPPDATA%\\OpenAI\\Codex\\bin\\<版本>\\，
    这个目录不一定在普通终端（例如 VS Code 里的 PowerShell）的 PATH 中。
    """
    candidates: list[Path] = []
    env_path = os.environ.get("CODEX_CLI_PATH")
    if env_path:
        candidates.append(Path(env_path))
    local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    for base in (Path(local) / "OpenAI" / "Codex" / "bin",
                 Path(local) / "OpenAI" / "Codex"):
        if not base.is_dir():
            continue
        for version_dir in sorted(base.iterdir(), reverse=True):
            if not version_dir.is_dir():
                continue
            for name in ("codex.exe", "codex"):
                candidate = version_dir / name
                if candidate.is_file():
                    candidates.append(candidate)
    return candidates


def resolve_agent_command(cfg: dict) -> str | None:
    """返回可直接执行的 agent 命令；找不到就返回 None。"""
    configured = (cfg["agent"].get("command") or "").strip()
    if configured:
        if Path(configured).is_file():
            return configured
        found = shutil.which(configured)
        if found:
            return found
        # 配置里的路径已经失效（例如 Codex 更新后换了版本目录）：
        # 不要在这里就放弃，继续往下自动查找，否则一个死路径会挡住整条路。
        LOG.warning("配置里的 agent.command 已失效：%s（改为自动查找）", configured)
    argv0 = cfg["agent"]["new_args"][0]
    if Path(argv0).is_file():
        return argv0
    found = shutil.which(argv0)
    if found:
        return found
    for candidate in candidate_agent_paths():
        if candidate.is_file():
            # 顺手把失效的配置改写成新路径，下次不用再找一遍
            if configured and configured != str(candidate):
                cfg["agent"]["command"] = str(candidate)
                try:
                    save_config(cfg)
                    LOG.info("已把新的 agent 路径写回配置：%s", candidate)
                except OSError as exc:
                    LOG.warning("改写配置失败（不影响运行）：%s", exc)
            return str(candidate)
    return None


def codex_state_db() -> Path | None:
    """Codex 桌面端记录会话清单的数据库（只读用它，不写）。"""
    path = codex_home() / "state_5.sqlite"
    return path if path.is_file() else None


def codex_visible_ids() -> set[str]:
    """桌面端左侧列表里会显示的会话 id。

    桌面端把「没有归属项目、但确实展示在侧栏」的会话 id 记在全局状态文件里；
    codex exec 自己起的会话不在这个名单里，所以那种会话是看不见的。
    """
    ids: set[str] = set()
    state = codex_home() / ".codex-global-state.json"
    if not state.is_file():
        return ids
    try:
        data = json.loads(state.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError):
        return ids
    for value in data.get("projectless-thread-ids") or []:
        ids.add(str(value))
    for value in data.get("thread-project-assignments") or {}:
        ids.add(str(value))
    return ids


def list_codex_threads(limit: int = 30) -> list[dict]:
    """列出 Codex 桌面端最近用过的会话（同步邮件指令的候选）。"""
    path = codex_state_db()
    if path is None:
        return []
    try:
        con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    except sqlite3.Error:
        return []
    try:
        con.row_factory = sqlite3.Row
        rows = con.execute(
            "SELECT id, COALESCE(NULLIF(name, ''), title, '') AS title, "
            "       COALESCE(recency_at, updated_at) AS touched, cwd "
            "FROM threads "
            "WHERE archived = 0 AND source <> 'exec' AND source NOT LIKE '{%' "
            "ORDER BY touched DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
    except sqlite3.Error:
        return []
    finally:
        con.close()
    visible = codex_visible_ids()
    threads = []
    for row in rows:
        title = " ".join((row["title"] or "").split())
        threads.append({
            "id": row["id"],
            "title": title or "(无标题)",
            "touched": int(row["touched"] or 0),
            "cwd": row["cwd"] or "",
            "visible": row["id"] in visible,
        })
    return threads


def codex_thread_title(thread_id: str) -> str | None:
    path = codex_state_db()
    if path is None or not thread_id:
        return None
    try:
        con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    except sqlite3.Error:
        return None
    try:
        row = con.execute(
            "SELECT COALESCE(NULLIF(name, ''), title, '') AS title FROM threads WHERE id = ?",
            (thread_id,),
        ).fetchone()
    except sqlite3.Error:
        return None
    finally:
        con.close()
    if not row:
        return None
    return " ".join((row[0] or "").split()) or None


def match_codex_thread(value: str, threads: list[dict]) -> dict | None:
    """把用户的输入（序号 / id / id 前缀 / 标题片段）认成一个会话。"""
    wanted = value.strip()
    if not wanted:
        return None
    if wanted.isdigit():
        index = int(wanted)
        return threads[index - 1] if 1 <= index <= len(threads) else None
    lowered = wanted.lower()
    for thread in threads:
        if thread["id"].lower() == lowered:
            return thread
    prefix = [t for t in threads if t["id"].lower().startswith(lowered)]
    if len(prefix) == 1:
        return prefix[0]
    exact = [t for t in threads if t["title"].lower() == lowered]
    if len(exact) == 1:
        return exact[0]
    fuzzy = [t for t in threads if lowered in t["title"].lower()]
    if len(fuzzy) == 1:
        return fuzzy[0]
    if len(fuzzy) > 1:
        print(f"「{value}」匹配到 {len(fuzzy)} 个会话，请填序号：")
        for thread in fuzzy[:10]:
            print(f"    {thread['title'][:40]}  {thread['id']}")
    return None


def print_threads() -> int:
    """列出候选会话，供 --bind-thread 使用。"""
    threads = list_codex_threads()
    if not threads:
        print("没找到任何 Codex 会话。先在 Codex 桌面端新建一个会话、说一句话，再回来跑这个命令。")
        return 2
    print("Codex 里最近用过的会话（✓ = 会出现在 Codex 左侧列表里）：\n")
    for index, thread in enumerate(threads, start=1):
        when = datetime.fromtimestamp(thread["touched"]).strftime("%m-%d %H:%M")
        mark = "✓" if thread["visible"] else " "
        print(f"  [{index:>2}] {mark} {when}  {thread['title'][:38]:<38} {thread['id']}")
    print("\n把邮件指令同步进某个会话：")
    print("  python {0} --bind-thread 1        # 填上面的序号".format(Path(__file__).name))
    print("  python {0} --bind-thread latest   # 直接选最近用过的那个".format(Path(__file__).name))
    print("  python {0} --bind-thread off      # 解除同步".format(Path(__file__).name))
    return 0


def bind_thread(cfg: dict, value: str) -> int:
    """把某个 Codex 会话设为邮件指令的同步目标。"""
    wanted = (value or "").strip()
    if wanted.lower() in {"off", "none", "no", "关", "关闭", "解除", "取消", "-"}:
        cfg["agent"]["sync_thread"] = ""
        save_config(cfg)
        print("已解除同步：以后每封邮件都用独立会话（原来的行为）。")
        return 0

    threads = list_codex_threads(limit=200)
    if not threads:
        print("没找到任何 Codex 会话。先在 Codex 桌面端新建一个会话、说一句话，再回来绑定。")
        return 2
    if wanted.lower() in {"latest", "last", "recent", "最近", "最新", "上一个"}:
        target = threads[0]
    else:
        target = match_codex_thread(wanted, threads)
    if target is None:
        print(f"没认出来「{value}」。先跑 python {Path(__file__).name} --threads 看可选会话。")
        return 2

    cfg["agent"]["sync_thread"] = target["id"]
    save_config(cfg)
    print(f"已绑定同步会话：{target['title']}")
    print(f"  会话 id：{target['id']}")
    if not target["visible"]:
        print("  提醒：这个会话可能不在 Codex 左侧列表里（挑带 ✓ 的更稳妥）。")
    print("  之后每封邮件都会被追加进这个会话，在 Codex 里打开它就能看到指令和结果。")
    print(f"  解除：python {Path(__file__).name} --bind-thread off")
    return 0


THREAD_CONFLICT_MARKERS = (
    "already has an active writer",
    "thread-store conflict",
    "no rollout found",
    "thread/resume failed",
    "failed to create session",
)


def is_thread_conflict(text: str) -> bool:
    """这次失败是不是"续接会话"这一类问题（而不是任务本身失败）。"""
    low = (text or "").lower()
    return any(m.lower() in low for m in THREAD_CONFLICT_MARKERS)


def clear_stale_thread_lock(thread_id: str, max_age_sec: int = 180) -> bool:
    """续接会话之前，清掉**上一轮留下的僵尸写锁**。

    2026-10-05 实测：某个进程起过一次那个会话却没正常收尾，
    `~/.codex/thread-writer-locks/<thread>.lock` 就留在那儿（0 字节，持有者早就没了），
    之后每一次续接都被 "thread-store conflict: … already has an active writer" 拦下 ——
    锁在、人不在。这里按"锁文件比 max_age_sec 还老 = 僵尸"清理；正在跑的会话锁是
    秒级新鲜的，不会被误删。清不动就如实记一条警告，继续往下试。
    """
    if not thread_id:
        return False
    lock = codex_home() / "thread-writer-locks" / f"{thread_id}.lock"
    try:
        age = time.time() - lock.stat().st_mtime
    except OSError:
        return False
    if age < max_age_sec:
        return False
    try:
        lock.unlink()
        LOG.warning("清掉一个僵尸写锁（%.0f 分钟没动过）：%s", age / 60, lock.name)
        return True
    except OSError as exc:
        LOG.warning("僵尸写锁清不掉（%s）：%s", exc, lock)
        return False


def protect_auth_state(cfg: dict, restore: bool = False) -> None:
    """执行 agent 前备份登录态；若执行后 auth.json 消失，用备份恢复。

    背景：config.toml 里若存在 forced_login_method = "api"，CLI 会认为必须用
    API key 登录，于是在已用 ChatGPT 登录的机器上尝试登出（删除 auth.json）。
    本函数是那道保险，不改变你的任何配置。
    """
    if not cfg["agent"].get("protect_auth", True):
        return
    auth = codex_home() / "auth.json"
    backup = resolve_path(cfg["paths"]["state"]).with_name("pigeon.auth-backup.json")
    if restore:
        if not auth.exists() and backup.exists():
            auth.write_bytes(backup.read_bytes())
            LOG.warning("检测到登录态被清除，已从备份恢复 %s", auth)
        return
    if auth.exists():
        try:
            backup.write_bytes(auth.read_bytes())
        except OSError as exc:
            LOG.warning("备份登录态失败（不影响执行）：%s", exc)


def find_thread_id(jsonl: str) -> str | None:
    for line in jsonl.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        for key in THREAD_KEYS:
            value = event.get(key)
            if isinstance(value, str) and value:
                return value
        for container in ("thread", "session", "msg", "data"):
            nested = event.get(container)
            if isinstance(nested, dict):
                for key in THREAD_KEYS:
                    value = nested.get(key)
                    if isinstance(value, str) and value:
                        return value
    match = re.search(r'"thread_id"\s*:\s*"([^"]+)"', jsonl)
    return match.group(1) if match else None


def last_agent_message(jsonl: str) -> str:
    """从 --json 事件流里兜底取出 agent 的最后一条消息。"""
    collected: list[str] = []
    for line in jsonl.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        for key in ("text", "message", "content"):
            value = event.get(key)
            if isinstance(value, str) and value.strip():
                collected.append(value.strip())
    return "\n".join(collected).strip()


def turn_usages(text: str) -> list[dict]:
    """把事件流里每条 `turn.completed` 的 usage 抠出来（`codex --json` 每完成一轮发一条）。"""
    out: list[dict] = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict) or event.get("type") != "turn.completed":
            continue
        usage = event.get("usage")
        if isinstance(usage, dict):
            out.append(usage)
    return out


def parse_usage(text: str) -> tuple[int, int, int] | None:
    """**这一次运行**的用量（把本次运行里每一轮的 usage 加起来）。

    为什么要改（2026-10-05 用户报的 bug）：老实现取的是 `total_token_usage`，
    那是**整个会话的累计值** —— 续接同一个会话时，每封邮件都会顶出同一个大数字
    （实测输入 1357.3 万 / 约 ¥4.01），"超过单封预算 ¥1.50"跟着误报。
    真正属于"这一轮"的数字在 `turn.completed` 事件里。
    """
    turns = turn_usages(text)
    if not turns:
        return None
    return (
        sum(int(u.get("input_tokens", 0) or 0) for u in turns),
        sum(int(u.get("cached_input_tokens", 0) or 0) for u in turns),
        sum(int(u.get("output_tokens", 0) or 0) for u in turns),
    )


def parse_total_usage(text: str) -> tuple[int, int, int] | None:
    """（旧口径，只在"全新会话"时兜底）事件流里最后一次 `total_token_usage`。

    全新会话没有历史，累计值 == 本次值；续接会话时它会把历史一起算进来，所以别在那儿用。
    """
    usage = None
    key = '"total_token_usage"'
    start = 0
    while True:
        index = text.find(key, start)
        if index < 0:
            break
        rest = text[index + len(key):].lstrip()
        if rest.startswith(":"):
            try:
                usage, _ = json.JSONDecoder().raw_decode(rest[1:].lstrip())
            except (ValueError, json.JSONDecodeError):
                pass
        start = index + len(key)
    if not isinstance(usage, dict):
        return None
    return (
        int(usage.get("input_tokens", 0) or 0),
        int(usage.get("cached_input_tokens", 0) or 0),
        int(usage.get("output_tokens", 0) or 0),
    )


def rollout_usage(text: str) -> tuple[int, int, int] | None:
    """会话文件（rollout）里的**最后一轮**用量。

    rollout 的 `token_count` 事件同时带 `total_token_usage`（整个会话累计）与
    `last_token_usage`（这一轮）—— 取后者；老文件没有它时才退回累计值。
    """
    last: tuple[int, int, int] | None = None
    total: tuple[int, int, int] | None = None
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("{") or '"token_count"' not in line:
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        info = ((event.get("payload") or {}).get("info") or {})
        for key, is_last in (("last_token_usage", True), ("total_token_usage", False)):
            usage = info.get(key)
            if not isinstance(usage, dict):
                continue
            value = (int(usage.get("input_tokens", 0) or 0),
                     int(usage.get("cached_input_tokens", 0) or 0),
                     int(usage.get("output_tokens", 0) or 0))
            if is_last:
                last = value
            else:
                total = value
    return last or total


def rollout_token_events(thread_id: str | None) -> list[tuple[dict, dict]]:
    """按顺序取某个会话文件里所有 `token_count` 事件 → [(total 用量, 本次用量), …]。"""
    if not thread_id:
        return []
    root = codex_home() / "sessions"
    if not root.is_dir():
        return []
    try:
        candidates = sorted(root.rglob(f"*{thread_id}*.jsonl"))
    except OSError:
        return []
    for path in reversed(candidates):
        events: list[tuple[dict, dict]] = []
        try:
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                if '"token_count"' not in line or not line.lstrip().startswith("{"):
                    continue
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                info = ((event.get("payload") or {}).get("info") or {})
                total = info.get("total_token_usage")
                last = info.get("last_token_usage")
                if isinstance(total, dict) or isinstance(last, dict):
                    events.append((total if isinstance(total, dict) else {},
                                   last if isinstance(last, dict) else {}))
        except OSError:
            continue
        if events:
            return events
    return []


def _sum_usage(events: list[tuple[dict, dict]]) -> tuple[int, int, int] | None:
    if not events:
        return None
    tin = cached = tout = 0
    for total, last in events:
        src = last or total                      # 优先"这一轮"；老文件才用累计
        tin += int(src.get("input_tokens", 0) or 0)
        cached += int(src.get("cached_input_tokens", 0) or 0)
        tout += int(src.get("output_tokens", 0) or 0)
    return (tin, cached, tout)


def usage_from_rollout(thread_id: str | None) -> tuple[int, int, int] | None:
    """会话文件里的**最后一轮**用量。"""
    return _sum_usage(rollout_token_events(thread_id)[-1:])


def usage_since_run(thread_id: str | None, skip: int) -> tuple[int, int, int] | None:
    """**这一次运行**用了多少：只算这次跑完之后新写进会话文件的那几轮。

    为什么非得这样（2026-10-05 实测两轮才对出来）：续接会话时 `codex --json` 的
    `turn.completed.usage` **带的是整个会话的累计值**（实测 5,358,938 那种量级），
    真正属于"这次"的数字只写在会话文件的 `token_count.last_token_usage` 里。
    """
    events = rollout_token_events(thread_id)
    added = events[skip:] if 0 <= skip < len(events) else []
    if not added and events:
        added = events[-1:]                      # 兜底：至少别空着
    return _sum_usage(added)


# 计价时段规则（2026-09-18 用户确认）：
#   高峰 = 周一至周五 09:00-12:00 与 14:00-18:00（北京时间）；其余全部空闲，价格减半。
# 旧口径用 `offpeak_hours: [1..8]` 表示空闲时段，等于把「工作日白天」当成空闲、
# 把「周末白天」当成高峰，两个方向都错。规则现在由 peak_days / peak_windows 决定。
DEFAULT_PEAK_DAYS = (0, 1, 2, 3, 4)          # Monday = 0
DEFAULT_PEAK_WINDOWS = ((9, 12), (14, 18))


def peak_windows(cfg: dict) -> tuple[tuple[int, int], ...]:
    """配置里的高峰时段；非法或缺省时回落到官方口径。"""
    raw = (cfg.get("budget") or {}).get("peak_windows")
    if not raw:
        return DEFAULT_PEAK_WINDOWS
    out: list[tuple[int, int]] = []
    for item in raw:
        try:
            start, end = int(item[0]), int(item[1])
        except (TypeError, ValueError, IndexError):
            continue
        if 0 <= start < end <= 24:
            out.append((start, end))
    return tuple(out) or DEFAULT_PEAK_WINDOWS


def peak_weekdays(cfg: dict) -> set[int]:
    """哪些星期几算高峰日（0=周一）。"""
    names = {"MON": 0, "TUE": 1, "WED": 2, "THU": 3, "FRI": 4, "SAT": 5, "SUN": 6}
    raw = (cfg.get("budget") or {}).get("peak_days")
    if isinstance(raw, str):
        text = raw.strip().upper()
        if text in ("", "MON-FRI", "WEEKDAY", "WEEKDAYS"):
            return set(DEFAULT_PEAK_DAYS)
        if text in ("ALL", "DAILY", "EVERYDAY"):
            return set(range(7))
        if text in ("NONE", "OFF"):
            return set()
        days = {names[text[i:i + 3]] for i in range(0, len(text) - 2, 4)
                if text[i:i + 3] in names}
        if days:
            return days
    elif isinstance(raw, (list, tuple)) and raw:
        days = set()
        for item in raw:
            key = str(item).strip().upper()[:3]
            if key in names:
                days.add(names[key])
            elif str(item).strip().isdigit() and 0 <= int(item) <= 6:
                days.add(int(item))
        if days:
            return days
    return set(DEFAULT_PEAK_DAYS)


def price_band(cfg: dict, when: datetime | None = None) -> str:
    """返回 'peak' 或 'offpeak'（北京时间）。"""
    moment = when or datetime.now()
    if moment.weekday() not in peak_weekdays(cfg):
        return "offpeak"
    for start, end in peak_windows(cfg):
        if start <= moment.hour < end:
            return "peak"
    return "offpeak"


def price_band_label(cfg: dict) -> str:
    """给用户看的口径说明，例如「周一至周五 09:00-12:00、14:00-18:00」。"""
    days = peak_weekdays(cfg)
    if not days:
        day_text = "无（全天空闲）"
    elif days == set(range(7)):
        day_text = "每天"
    elif days == set(DEFAULT_PEAK_DAYS):
        day_text = "周一至周五"
    else:
        zh = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
        day_text = "、".join(zh[d] for d in sorted(days))
    spans = "、".join(f"{s:02d}:00-{e:02d}:00" for s, e in peak_windows(cfg))
    return f"{day_text} {spans}"


def cost_of(cfg: dict, usage: tuple[int, int, int], when: datetime | None = None) -> float:
    """按价格表算这一次任务花了多少钱（元）。时段由 price_band() 判定。"""
    budget = cfg.get("budget") or {}
    price = budget.get("price") or {}
    tin, cached, tout = usage
    miss = max(0, tin - cached)
    multiplier = float(budget.get("peak_multiplier", 2.0)) if price_band(cfg, when) == "peak" else 1.0
    million = 1_000_000
    return (
        cached / million * float(price.get("cache_hit", 0.02)) * multiplier
        + miss / million * float(price.get("cache_miss", 1.0)) * multiplier
        + tout / million * float(price.get("output", 4.0)) * multiplier
    )


def budget_state(cfg: dict, store: Store, now: datetime | None = None) -> dict:
    """今天 / 本周已经花了多少，还能不能接新指令。"""
    moment = now or datetime.now()
    start_of_day = moment.replace(hour=0, minute=0, second=0, microsecond=0)
    start_of_week = start_of_day - timedelta(days=moment.weekday())
    budget = cfg.get("budget") or {}
    today = store.spent_since(start_of_day.timestamp())
    week = store.spent_since(start_of_week.timestamp())
    enabled = bool(budget.get("enabled", True))
    return {
        "enabled": enabled,
        "today": today,
        "week": week,
        "daily_limit": float(budget.get("daily_cny", 0) or 0),
        "weekly_limit": float(budget.get("weekly_cny", 0) or 0),
        "blocked": enabled and (
            today >= float(budget.get("daily_cny", 0) or 0)
            or week >= float(budget.get("weekly_cny", 0) or 0)
        ),
    }


def pick_route(cfg: dict, subject: str) -> tuple[dict | None, str]:
    """按主题前缀选一条**分流线**（2026-10-02）。

    @returns (route 或 None, 去掉前缀后的标题)

    规则（都写在配置 routes 的注释里）：前缀长的先匹配、大小写不敏感、空前缀是兜底。
    找不到任何线 → (None, 原标题)：调用方按老规矩处理（require_prefix 非空时忽略这封邮件）。
    """
    text = str(subject or "").strip()
    # 老配置的保护（重要）：配了 require_prefix 就**必须**带它 —— 否则"兜底线"会把
    # 以前该被忽略的邮件放进来执行。你的配置里 require_prefix 是空的，所以不受影响。
    required = str(cfg.get("require_prefix") or "").strip()
    if required and not text.lower().startswith(required.lower()):
        return None, text
    routes = [r for r in (cfg.get("routes") or []) if isinstance(r, dict)]
    ordered = sorted(routes, key=lambda r: len(str(r.get("prefix") or "")), reverse=True)
    for r in ordered:
        p = str(r.get("prefix") or "")
        if p and text.lower().startswith(p.lower()):
            return r, text[len(p):].strip()
    for r in ordered:                                   # 兜底：空前缀那条
        if not str(r.get("prefix") or "").strip():
            return r, text
    return None, text


def route_of(cfg: dict, task) -> tuple[dict | None, str]:
    """从一条任务（sqlite 行或 dict）上取分流线。"""
    try:
        subject = task["subject"]
    except Exception:                                    # noqa: BLE001
        subject = (task or {}).get("subject") if isinstance(task, dict) else ""
    return pick_route(cfg, subject)


def render_task_prompt(cfg: dict, prompt: str, route: dict | None = None,
                       subject: str = "") -> str:
    """把邮件正文包进任务约束模板里。

    模板来源：**这条分流线的 task_template**（如果配了）> 全局 agent.task_template > 原样。
    模板里可用：`{prompt}`（正文）、`{brief}`（要求汇报的字数）、`{route}`（线名）、
    `{subject}`（去掉前缀后的标题）。
    """
    agent = cfg.get("agent") or {}
    template = ((route or {}).get("task_template") or "").strip() or agent.get("task_template") or "{prompt}"
    try:
        return template.format(prompt=prompt, brief=int(agent.get("brief_chars", 200)),
                              route=str((route or {}).get("label") or (route or {}).get("id") or ""),
                              subject=str(subject or ""))
    except (KeyError, IndexError, ValueError):
        return prompt


def run_agent(cfg: dict, prompt: str, thread_id: str | None, ignore_sync: bool = False,
              route: dict | None = None, subject: str = ""
              ) -> tuple[str, str | None, int, tuple[int, int, int] | None]:
    """返回 (agent 最后一条消息, 新的 thread_id, 退出码, 用量)。"""
    agent_cfg = cfg["agent"]
    workdir = resolve_path(cfg["workdir"])
    workdir.mkdir(parents=True, exist_ok=True)

    protect_auth_state(cfg)
    prompt = render_task_prompt(cfg, prompt, route=route, subject=subject)
    # 开跑之前先记下：这个会话文件里已经有多少条用量记录（跑完只算新增的那几条）
    pre_token_events = len(rollout_token_events(thread_id)) if thread_id else 0
    with tempfile.TemporaryDirectory(prefix="pigeon-") as tmp:
        last_file = Path(tmp) / "last-message.txt"
        # 同步会话优先：绑定之后，每封邮件都追加进同一个 Codex 会话，
        # 于是邮件指令与结果会出现在 Codex 的会话历史里。没绑定时沿用原来的
        # 「同一发件人续接上一轮会话」逻辑。
        # 分流线可以给自己的 Codex 会话（route.session）；没配就沿用全局 sync_thread ——
        # 这样"论文"和"生活"两条线的上下文各走各的，不会互相污染。
        route_session = str((route or {}).get("session") or "").strip()
        sync_thread = "" if ignore_sync else (route_session or str(agent_cfg.get("sync_thread") or "").strip())
        resume_thread = sync_thread or (thread_id or "")
        use_resume = bool(resume_thread) and (bool(sync_thread) or agent_cfg.get("keep_session", True))
        template = agent_cfg["resume_args"] if use_resume else agent_cfg["new_args"]
        argv = [
            token.format(workdir=str(workdir), lastfile=str(last_file), thread=resume_thread)
            for token in template
        ]
        resolved = resolve_agent_command(cfg)
        if resolved:
            argv[0] = resolved
        extras: list[str] = []
        # codex 在工作目录不是 git 仓库、也没被标记为可信目录时会直接拒绝运行。
        # 用户的老配置里 resume_args 常常漏了这个参数，这里统一兜底补上。
        if "codex" in Path(argv[0]).name.lower() and "--skip-git-repo-check" not in argv:
            extras.append("--skip-git-repo-check")
        effort = (cfg["agent"].get("reasoning_effort") or "").strip()
        if effort:
            extras += ["-c", f'model_reasoning_effort="{effort}"']
        if extras:
            if argv and argv[-1] == "-":
                argv = argv[:-1] + extras + ["-"]
            else:
                argv += extras
        LOG.info("执行 agent: %s (cwd=%s)", " ".join(argv[:6]), workdir)
        # 续接之前先看看有没有"锁在、人不在"的僵尸写锁（见函数注释）
        if resume_thread:
            clear_stale_thread_lock(resume_thread)
        # 我们按 UTF-8 把指令写进子进程的 stdin，子进程也必须按 UTF-8 解码它，
        # 否则在中文 Windows 上会退化成乱码甚至报 UnicodeEncodeError。
        # 这条对 Python 写的 agent 命令是必需的，对 codex 这类原生程序无害。
        child_env = dict(os.environ)
        child_env["PYTHONIOENCODING"] = "utf-8"
        child_env["PYTHONUTF8"] = "1"
        # agent.env：让 agent 子进程用它自己那套环境（例如独立的 CODEX_HOME）
        for env_key, env_val in (agent_cfg.get("env") or {}).items():
            if env_val is None:
                continue
            try:
                child_env[str(env_key)] = str(env_val).format(
                    workdir=str(workdir), thread=resume_thread, lastfile=str(last_file))
            except (KeyError, IndexError, ValueError):
                child_env[str(env_key)] = str(env_val)
        try:
            proc = subprocess.run(
                argv,
                input=prompt,
                text=True,
                encoding="utf-8",
                errors="replace",
                cwd=str(workdir),
                env=child_env,
                capture_output=True,
                timeout=int(agent_cfg["timeout_sec"]),
                # 不要在屏幕上弹控制台窗口（agent 可能是 codex.exe 这类控制台程序）
                creationflags=NO_WINDOW_FLAGS,
            )
        except FileNotFoundError as exc:
            raise RuntimeError(
                f"找不到 agent 命令 {argv[0]}：{exc}。"
                "可以在 pigeon.config.json 的 agent.command 里填它的绝对路径，"
                "或运行 python pigeon.py --doctor 看它究竟在哪里找。"
            ) from exc
        except subprocess.TimeoutExpired:
            raise RuntimeError(f"agent 超过 {agent_cfg['timeout_sec']} 秒未完成，已中止")

        stdout, stderr, code = proc.stdout or "", proc.stderr or "", proc.returncode
        protect_auth_state(cfg, restore=True)
        answer = last_file.read_text(encoding="utf-8", errors="replace").strip() if last_file.exists() else ""
        if not answer:
            answer = last_agent_message(stdout)
        if code != 0:
            # 退出码非 0 时，真正的线索通常在被调用程序的 stderr 里
            detail = (stderr or "").strip() or (stdout or "").strip()
            LOG.warning("agent 退出码 %s；末尾输出：%s", code, detail[-600:])
        if not answer:
            answer = (stderr or stdout).strip() if code != 0 else (stdout or stderr).strip()

    new_thread = find_thread_id(stdout) or resume_thread or thread_id
    # 「本次用量」优先从会话文件取（只有那里有 last_token_usage 这种"这一轮"的数字）；
    # 拿不到、且这次是**全新会话**时，才用 stdout 的 turn.completed（那时它等于本次）。
    usage = usage_since_run(new_thread, pre_token_events) if new_thread else None
    if usage is None and not resume_thread:
        usage = parse_usage(stdout)
    return answer, new_thread, code, usage


# ---------------------------------------------------------------- 任务处理


PERMANENT_FAILURES = ("找不到 agent 命令", "超过", "配置")


def cost_footer(cfg: dict, store: Store, usage: tuple[int, int, int] | None,
                cost: float | None, when: datetime) -> str:
    """回信末尾的花费小结。"""
    if usage is None:
        return "\n本次用量：无法读取（不影响结果）"
    state = budget_state(cfg, store, when)
    tin, cached, tout = usage
    band = price_band(cfg, when)
    lines = [
        f"\n本次用量：输入 {tin / 10000:.1f} 万（缓存 {cached / 10000:.1f} 万）"
        f" / 输出 {tout / 10000:.2f} 万",
        f"本次花费：约 ¥{cost:.2f}（{'高峰' if band == 'peak' else '空闲'}时段）",
    ]
    if state["enabled"]:
        lines.append(
            f"今日累计：¥{state['today']:.2f} / ¥{state['daily_limit']:.2f}　"
            f"本周：¥{state['week']:.2f} / ¥{state['weekly_limit']:.2f}"
        )
    limit = float((cfg.get("budget") or {}).get("per_task_cny", 0) or 0)
    if limit and cost and cost > limit:
        lines.append(f"⚠ 超过单封预算 ¥{limit:.2f}——把指令写得更具体、或拆成几步，能明显降下来。")
    return "\n".join(lines)


def build_reply(cfg: dict, task: dict, answer: str, thread_id: str | None,
                seconds: float, exit_code: int, footer: str = "",
                route: dict | None = None) -> tuple[str, str]:
    limit = int(cfg["agent"]["reply_limit_chars"])
    body = answer if len(answer) <= limit else answer[:limit] + f"\n\n[内容过长，已截断，共 {len(answer)} 字]"
    subject = task["subject"] or "(无主题)"
    # 分流线：回信主题带上这条线的标签（`[论文]`），你在邮箱里一眼能看出是那条线、
    # 也能用邮件规则自动归档。
    tag = str((route or {}).get("prefix") or "").strip()
    head = [
        f"{APP_NAME} 执行完成",
        f"状态：退出码 {exit_code}　　用时：{seconds:.0f} 秒",
        f"工作目录：{resolve_path(cfg['workdir'])}",
    ]
    # 收到附件就报一句 —— 用户一眼能确认"文件这次真的进来了"（2026-10-08）
    if (cfg.get("attachments") or {}).get("reply_echo", True):
        received = attachments_of_body(task.get("body") or "")
        if received:
            head.append(f"收到附件：{len(received)} 个（已保存到本机，路径在任务正文里）")
    if route:
        head.append(f"分流线：{route.get('label') or route.get('id') or '(未命名)'}")
    if thread_id:
        head.append(f"会话：{thread_id}（直接回信可以接着这轮继续）")
    head.append(f"原主题：{subject}")
    reply_subject = subject if subject.lower().startswith("re:") else f"Re: {subject}"
    if tag and not reply_subject.lower().startswith(tag.lower()):
        reply_subject = f"{tag} {reply_subject}"
    text = "\n".join(head) + "\n" + "-" * 48 + "\n" + (body or "（agent 没有输出内容）")
    if footer:
        text += "\n" + "-" * 48 + footer
    text += "\n" + "-" * 48 + f"\n本邮件由 {APP_NAME} 自动发送，请勿把授权码或隐私信息留在邮件正文里。"
    return reply_subject, text


def build_error_reply(task: dict, error: str) -> tuple[str, str]:
    subject = task["subject"] or "(无主题)"
    reply_subject = subject if subject.lower().startswith("re:") else f"Re: {subject}"
    text = (
        f"{APP_NAME} 执行失败\n"
        f"原因：{error}\n"
        "-" * 48 + "\n"
        "这封任务没有改动系统状态，也（通常）不会自动重试。修好之后可以直接再发一次。"
    )
    return reply_subject, text


# ---------------------------------------------------------------- 定时作业


def job_occurrence(job: dict, now: datetime | None = None) -> datetime:
    """算出这个作业"最近一次应该跑的时点"。"""
    when = job.get("when") or {}
    weekday = str(when.get("weekday", "SUN")).upper()[:3]
    if weekday not in WEEKDAYS:
        raise ValueError(f"weekday 只能是 {', '.join(WEEKDAYS)}，收到 {weekday!r}")
    # 关键：星期与“是否已过点”必须按**真实当前时刻**判断，不能拿被替换成 16:00 的时刻去比——
    # 旧写法下 occurrence 永远等于“今天的 16:00”，于是 job_due 的 occurrence > last 一直成立，
    # 作业会在轮询里一轮重跑一次（2026-09-20 实测：每 90 秒发一封重复邮件）。
    moment = now or datetime.now()
    stem = moment.replace(
        hour=int(when.get("hour", 8)), minute=int(when.get("minute", 0)), second=0, microsecond=0
    )
    days_back = (moment.weekday() - WEEKDAYS.index(weekday)) % 7
    occurrence = stem - timedelta(days=days_back)
    if occurrence > moment:
        occurrence -= timedelta(days=7)
    return occurrence


def job_due(job: dict, store: Store, now: datetime | None = None) -> tuple[bool, datetime]:
    occurrence = job_occurrence(job, now)
    last = float(store.get_kv(f"job_last:{job.get('name')}") or 0)
    return occurrence.timestamp() > last, occurrence


def fetch_job_data(job: dict, now: datetime | None = None) -> tuple[str, int]:
    """取作业的数据源：只读 SQLite 查询，或直接读一个文本文件。"""
    source = job.get("source") or {}
    kind = (source.get("type") or "file").lower()
    days = int(source.get("days", 7))
    reference = now or datetime.now()

    if kind == "sqlite":
        path = Path(source["path"])
        if not path.exists():
            raise RuntimeError(f"数据源不存在：{path}")
        params: list = []
        for token in source.get("params") or []:
            if token == "since_ms":
                params.append(int((reference - timedelta(days=days)).timestamp() * 1000))
            elif token == "since_iso":
                params.append((reference - timedelta(days=days)).isoformat())
            else:
                params.append(token)
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            cursor = con.execute(source["query"], params)
            columns = [column[0] for column in (cursor.description or [])]
            blocks = []
            for index, row in enumerate(cursor, start=1):
                pairs = [f"{name}：{'' if value is None else value}" for name, value in zip(columns, row)]
                blocks.append(f"[{index}]\n" + "\n".join(pairs))
            return "\n\n".join(blocks), len(blocks)
        finally:
            con.close()

    if kind == "planner":
        # P1-6：改走 Planner 的契约化出口（HTTP → 快照 → SQLite 排障），
        # 不再直接把数据库路径和 SQL 写进配置。旧配置（type=sqlite）仍然照常工作。
        from pigeon.adapters.planner_source import PlannerSource
        query = source.get("query") or {}
        # 离线快照目录可以按作业覆盖（不写就用适配器默认的那个，见 planner_source.DEFAULT_EXPORT）
        extra = {"export_dir": Path(source["export_dir"])} if source.get("export_dir") else {}
        result = PlannerSource(
            allow_sqlite=bool(source.get("allow_sqlite") or source.get("debug_sqlite")),
            max_stale_hours=float(source.get("max_stale_hours", 24)),
            **extra,
        ).fetch(
            source=str(query.get("source") or "arxiv"),
            days=int(query.get("days", days)),
            limit=int(query.get("limit", 40)),
            db_path=Path(source["path"]) if source.get("path") else None,
        )
        LOG.info("作业数据源 planner：通道=%s 条数=%d 过期=%s", result.via, result.count, result.stale)
        for note in result.notes:
            LOG.info("  · %s", note)
        if result.count == 0:
            # 宁可让作业明确失败，也不要因为快照过期而发一封"最近没有新论文"的误导邮件
            reason = "；".join(result.notes) or (result.error or "未知原因")
            raise RuntimeError(f"planner 数据源没有可用数据：{reason}")
        return result.as_text(), result.count

    text = Path(source["path"]).read_text(encoding="utf-8", errors="replace")
    return text, len(text.splitlines())


def run_job(cfg: dict, store: Store, job: dict, dry_run: bool = False) -> dict:
    name = job.get("name") or "未命名作业"
    now = datetime.now()
    # 先"认领"这次作业：万一执行期间又触发一次轮询，不会重复跑
    store.set_kv(f"job_last:{name}", str(now.timestamp()))
    data, count = fetch_job_data(job, now)
    subject = (job.get("subject") or "{name} {date}").format(
        name=name, date=now.strftime("%Y-%m-%d"), count=count)
    to_addr = job.get("to") or (cfg["allow_senders"][0] if cfg["allow_senders"] else cfg["smtp"]["user"])

    if count == 0:
        # 空结果也如实说一声，免得你以为它坏了
        days = int((job.get("source") or {}).get("days", 7))
        body = (f"最近 {days} 天没有符合条件的新论文（候选 0 条）。\n"
                "如果连续几周都是空的，可以考虑放宽关键词或 arXiv 分类。")
        delivery = deliver(cfg, {"msgid": "", "sender": to_addr, "subject": subject},
                           {"reply_subject": subject, "reply_body": body,
                            "status": "execution_done", "execution_status": "done"},
                           dry_run=dry_run)
        store.set_kv(f"job_last:{name}", str(now.timestamp()))
        LOG.info("作业「%s」：最近 %d 天无候选，已发空结果说明", name, days)
        return {"ok": delivery.get("delivery_status") in ("submitted", "confirmed_external", "dry_run"),
                "name": name, "items": 0, "subject": subject, "body": body,
                "status": delivery.get("status"), "execution_status": "done",
                "delivery": delivery}

    min_items = int(job.get("min_items", 1))
    max_items = int(job.get("max_items", 3))
    template = job.get("prompt") or DEFAULT_JOB_PROMPT
    try:
        prompt = template.format(data=data, count=count, date=now.strftime("%Y-%m-%d"),
                                 min_items=min_items, max_items=max_items)
    except (KeyError, IndexError, ValueError):
        prompt = f"{template}\n\n--- 候选清单 ---\n{data}"

    LOG.info("作业「%s」开始：候选 %d 条", name, count)
    answer, _thread, code, usage = run_agent(cfg, prompt, None)
    body = answer or "（agent 没有输出内容）"
    cost = cost_of(cfg, usage, now) if usage else None
    if cost is not None and usage is not None:
        store.add_spend(f"<job-{int(now.timestamp())}@pigeon>", f"作业：{name}", cost,
                        *usage, time.time())
        footer = cost_footer(cfg, store, usage, cost, now)
        if footer:
            body += "\n" + "-" * 48 + footer

    archive = job.get("archive_dir")
    if archive:
        folder = resolve_path(archive)
        folder.mkdir(parents=True, exist_ok=True)
        safe_name = re.sub(r"[^\w\u4e00-\u9fff-]+", "_", name)
        path = folder / f"{now:%Y%m%d}-{safe_name}.md"
        path.write_text(
            f"# {subject}\n\n"
            f"（候选 {count} 条，来自 {job.get('source', {}).get('path', '')}）\n\n"
            f"{body}\n\n"
            "---\n\n## 附录：本次候选清单（供回溯为什么选/没选）\n\n"
            f"{data}\n",
            encoding="utf-8",
        )
        LOG.info("作业归档：%s", path)

    delivery = deliver(cfg, {"msgid": "", "sender": to_addr, "subject": subject},
                       {"reply_subject": subject, "reply_body": body,
                        "status": "execution_done", "execution_status": "done"},
                       dry_run=dry_run)
    store.set_kv(f"job_last:{name}", str(now.timestamp()))
    LOG.info("作业「%s」完成：候选 %d 条，退出码 %s", name, count, code)
    execution_ok = code == 0
    delivery_ok = delivery.get("delivery_status") in ("submitted", "confirmed_external", "dry_run")
    return {"ok": execution_ok and delivery_ok, "name": name, "items": count,
            "subject": subject, "body": body,
            "status": delivery.get("status") if execution_ok else "failed",
            "execution_status": "done" if execution_ok else "failed",
            "delivery": delivery}


def run_due_jobs(cfg: dict, store: Store, dry_run: bool = False) -> int:
    ran = 0
    for job in cfg.get("jobs") or []:
        if not job.get("enabled", True):
            continue
        try:
            due, occurrence = job_due(job, store)
        except Exception as exc:
            LOG.error("作业「%s」时间配置有问题：%s", job.get("name"), exc)
            continue
        if not due:
            continue
        LOG.info("定时作业到期：「%s」（应跑时间 %s）", job.get("name"), occurrence.strftime("%Y-%m-%d %H:%M"))
        try:
            run_job(cfg, store, job, dry_run=dry_run)
            ran += 1
        except Exception as exc:
            LOG.error("作业「%s」失败：%s", job.get("name"), exc)
        finally:
            # 记的是“这一次的应跑时刻”（occurrence），不是执行时刻（now）：
            # 记 now 会让 occurrence > last 在当天 16:00 之前一直成立，作业被反复重跑。
            store.set_kv(f"job_last:{job.get('name')}", str(occurrence.timestamp()))
    return ran


def process_task(cfg: dict, store: Store, task: sqlite3.Row, dry_run: bool = False) -> dict:
    started = time.time()
    sender = task["sender"]
    now = datetime.now()
    # 分流（2026-10-02）：按主题前缀选线 —— 影响任务模板、Codex 会话、回信标签、要不要推手机。
    route, clean_subject = route_of(cfg, task)
    if route is None:
        LOG.warning("这封邮件不属于任何分流线，按老规矩忽略：%s", task["subject"])
        store.finish(task["msgid"], "skipped", None, "没有匹配的分流线")
        return {"msgid": task["msgid"], "status": "skipped", "execution_status": "skipped", "route": None,
                "reply_subject": f"Re: {task['subject'] or '(无主题)'}",
                "reply_body": f"{APP_NAME} 没有执行这封邮件：它的主题不属于任何分流线。\n"
                              "（分流线在 pigeon.config.json 的 routes 里配；留一条空前缀的线就是兜底。）",
                "answer": ""}

    # 花费护栏：当日/本周超预算就拒收（正文写 #强制 可以覆盖）
    state = budget_state(cfg, store, now)
    force = re.search(r"#(强制|force)\b", task["body"] or "", re.I) is not None
    if state["blocked"] and not force:
        reason = []
        if state["today"] >= state["daily_limit"] > 0:
            reason.append(f"今日 ¥{state['today']:.2f} 已达上限 ¥{state['daily_limit']:.2f}")
        if state["week"] >= state["weekly_limit"] > 0:
            reason.append(f"本周 ¥{state['week']:.2f} 已达上限 ¥{state['weekly_limit']:.2f}")
        LOG.warning("预算已满，拒绝执行：%s（%s）", task["subject"], "；".join(reason))
        body = (
            f"{APP_NAME} 暂停执行本次指令\n\n"
            f"原因：{'；'.join(reason)}。\n"
            "你的邮件没有丢，只是没有执行。想强制执行，请在正文里加 #强制；"
            "预算会在明天 00:00（本日）或下周一（本周）自动重置。\n"
        )
        subject = task["subject"] or "(无主题)"
        store.finish(task["msgid"], "skipped", None, "超出预算")
        return {"msgid": task["msgid"], "status": "skipped", "execution_status": "skipped",
                "reply_subject": subject if subject.lower().startswith("re:") else f"Re: {subject}",
                "reply_body": body, "answer": ""}

    # 绑定了「同步会话」时，所有邮件都进同一个 Codex 会话（可通过 #新任务 只清掉
    # 发件人自己的续接记录，但不会脱离同步会话）。
    sync_thread = str((route or {}).get("session") or "").strip() or str(cfg["agent"].get("sync_thread") or "").strip()
    thread_id = store.get_session(sender) if cfg["agent"].get("keep_session", True) else None
    force_new = re.search(r"#(新任务|new)\b", task["body"] or "", re.I) is not None
    if force_new:
        thread_id = None
        store.clear_session(sender)
        LOG.info("发件人主动要求新会话: %s", sender)
    if sync_thread:
        thread_id = sync_thread

    result = {"msgid": task["msgid"], "status": "failed", "thread_id": thread_id, "answer": "",
              "reply_subject": "", "reply_body": "", "route": route}
    synced = bool(sync_thread)
    try:
        answer, new_thread, code, usage = run_agent(cfg, task["body"] or "", thread_id,
                                                    route=route, subject=clean_subject)
        if code != 0 and (sync_thread or thread_id) and is_thread_conflict(answer):
            # 续接失败就别硬撑：会话可能正被 Codex 桌面端开着（两边同时写同一轮会打架），
            # 也可能这个会话根本不在本机的存档里（换了 CODEX_HOME / 别的机器留下的 id）。
            # 这时退回**全新会话**重试一次：指令照旧被执行，只是这一次不续接历史。
            # 只对"会话类"错误这么做（看 is_thread_conflict）—— 任务本身失败不重跑，
            # 免得重复副作用。
            LOG.warning("续接会话 %s 没能执行（冲突），改用新会话重试一次",
                        sync_thread or thread_id or "(未指定)")
            answer, new_thread, code, usage = run_agent(
                cfg, task["body"] or "", None, ignore_sync=True, route=route, subject=clean_subject)
            synced = False
    except Exception as exc:
        error = str(exc)
        LOG.error("任务失败 %s: %s", task["msgid"], error)
        reply_subject, reply_body = build_error_reply(dict(task), error)
        store.finish(task["msgid"], "failed", thread_id, error)
        result.update(status="failed", execution_status="failed",
                      reply_subject=reply_subject, reply_body=reply_body)
        return result

    if new_thread:
        store.set_session(sender, new_thread)
    cost = cost_of(cfg, usage, now) if usage else None
    store.set_usage(task["msgid"], cost, *(usage or (0, 0, 0)), time.time())
    footer = cost_footer(cfg, store, usage, cost or 0.0, now) if usage else ""
    if sync_thread and not synced:
        footer += ("\n⚠ 这一次没能写进同步会话（可能正被 Codex 桌面端占用），"
                   "结果在独立会话里，没有同步到会话历史。")
    reply_subject, reply_body = build_reply(cfg, dict(task), answer, new_thread,
                                            time.time() - started, code, footer, route=route)
    status = "done" if code == 0 else "failed"
    LOG.info("任务结束：%s，耗时 %.0f 秒（退出码 %s）", status, time.time() - started, code)
    store.finish(task["msgid"], status, new_thread, None if code == 0 else f"退出码 {code}")
    result.update(status="execution_done" if code == 0 else "failed",
                  execution_status=status, thread_id=new_thread, answer=answer,
                  reply_subject=reply_subject, reply_body=reply_body, exit_code=code)
    return result


def notify_result(cfg: dict, *, title: str, body: str, ref: str = "", opener=None,
                  route: dict | None = None) -> dict:
    """任务完成 / 失败 → 往手机推一条短句（通知加速通道，2026-10-02 加）。

    三条刻意的做法（路线图 v0.3 那块"仅用于更快知道结果"）：
      * 走**本机 Cairn 的投递口**、而且是 silent 模式：Cairn 只留一条记录、不弹桌面通知
        （手机已经响了，页面上再弹是噪音）；Bark 的 key 在 Cairn 里，Pigeon 不另存凭据；
      * 推送仍然**尊重免打扰**（安静时段不响）—— 那是 Cairn 的既有规则，不在这里绕；
      * **绝不影响主流程**：推送失败只记一行日志，任务该回信照回信。
    """
    conf = cfg.get("notify") or {}
    if conf.get("enabled") is False:
        return {"ok": False, "skipped": "disabled"}
    # 分流线可以自己决定"这条线要不要推手机"（例如"论文"线跑得慢、只想要结果不想要中途打扰）。
    if (route or {}).get("notify") is False:
        return {"ok": False, "skipped": "route-off"}
    limit = max(40, int(conf.get("max_chars") or 140))
    text = str(body or "").strip()
    if len(text) > limit:
        text = text[:limit] + "…"
    try:
        from pigeon.services import notifier         # 延迟导入，跟本文件其它包内导入一致
        r = notifier.notify_all(cfg, title=title, body=text, ref=ref, opener=opener)
        ok_lines = [x for x in (r.get("lines") or []) if x.get("ok")]
        if r.get("ok"):
            LOG.info("已通知（%s）：%s", "、".join(x.get("label") or x.get("kind") for x in ok_lines), title)
        elif r.get("skipped") == "all-off":
            LOG.info("通知线都没开/没配，跳过推送：%s", title)
        else:
            why = "；".join(f"{(x.get('label') or x.get('kind'))}：{x.get('error') or x.get('skipped') or '未知'}"
                            for x in (r.get("lines") or []))
            LOG.warning("所有通知线都没成功（不影响任务）：%s → %s", title, why[:200])
        return r
    except Exception as exc:                                # noqa: BLE001
        LOG.warning("通知出错（不影响任务）：%s", exc)
        return {"ok": False, "error": str(exc)}


def deliver(cfg: dict, task: sqlite3.Row, result: dict, dry_run: bool = False) -> dict:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    name = f"reply-{stamp}-{re.sub(r'[^A-Za-z0-9]+', '_', task['sender'])}.eml"
    header = (
        f"From: {cfg['smtp']['user']}\nTo: {task['sender']}\n"
        f"Subject: {result['reply_subject']}\nX-Pigeon: {APP_VERSION} result\n\n"
    )
    path = save_outbox(cfg, name, header + result["reply_body"])
    if dry_run:
        LOG.info("dry-run：回信已写入 outbox/%s（未发送）", name)
        return {"delivery_status": "dry_run", "status": "dry_run", "outbox": str(path),
                "external_confirmation": "not_attempted", "detail": "dry-run; not sent"}
    try:
        smtp_send(cfg, task["sender"], result["reply_subject"], result["reply_body"],
                  task["msgid"], task["msgid"])
    except Exception as exc:                                   # noqa: BLE001
        from pigeon.adapters.smtp_mailbox import DeliveryUnknownError
        try:
            from pigeon.services.mail_reliability import classify_mail_error
            failure = classify_mail_error(exc, operation="smtp")
        except Exception:
            failure = {"code": "UNKNOWN", "retryable": False,
                       "summary": f"{type(exc).__name__}"}
        # 邮件发不出去（典型：163 风控回 535）→ 走备用通道送到本机 Cairn，
        # 让用户**现在**就能在「通知」页看到这条回信。
        # 注意：**不改邮件状态**（不改名成 .sent）—— retry_outbox 会在邮件恢复后照常补发。
        from pigeon.adapters import local_drop  # 延迟导入：和本文件其它包内导入一致
        fb = local_drop.deliver(
            cfg, title=f"📮 回信（备用通道）｜{result['reply_subject']}",
            body=result["reply_body"], kind="reply", ref=name,
            reason=f"邮件发不出去：{failure['summary']}",
            error_code=failure["code"], retryable=bool(failure["retryable"]),
            next_retry_at="", account_ref="", operation="reply_delivery",
            delivery_state="DELIVERY_UNKNOWN" if isinstance(exc, DeliveryUnknownError) else "FAILED",
        )
        if fb.get("ok"):
            LOG.warning("邮件发不出去（%s）→ 已改投本机 Cairn（%s）；原回信仍留在 outbox，邮件恢复后会补发",
                        exc, "已去重" if fb.get("skipped") == "duplicate" else "已收下")
            notify_result(cfg, title=f"📨 邮件发不出去，已投到本机：{str(task['subject'])[:36]}",
                          body=result["reply_body"], ref=f"fallback-{task['msgid']}",
                          route=result.get("route"))
            delivery_state = "delivery_unknown" if isinstance(exc, DeliveryUnknownError) else "fallback_local"
            return {
                "delivery_status": delivery_state, "status": delivery_state,
                "outbox": str(path), "external_confirmation": "unknown",
                "failure_code": failure["code"], "retryable": bool(failure["retryable"]),
                "detail": f"SMTP failed; delivered to local fallback: {failure['summary']}",
            }
        LOG.error("邮件发不出去（%s），备用通道也没成（%s）；回信留在 outbox 等补发",
                  exc, fb.get("error") or fb.get("skipped") or "未知")
        delivery_status = "delivery_unknown" if isinstance(exc, DeliveryUnknownError) else "failed"
        return {
            "delivery_status": delivery_status,
            "status": "delivery_unknown" if isinstance(exc, DeliveryUnknownError) else "delivery_failed",
            "outbox": str(path), "external_confirmation": "unknown",
            "failure_code": failure["code"], "retryable": bool(failure["retryable"]),
            "detail": f"SMTP failed ({failure['summary']}); local fallback failed "
                      f"({fb.get('error') or fb.get('skipped') or 'unknown'})",
        }
    mark_delivered(path)
    LOG.info("已回信给 %s：%s", task["sender"], result["reply_subject"])
    # SMTP acceptance is a submitted state. It does not prove final delivery to
    # the recipient's mailbox, so external_confirmation remains unknown.
    done = result.get("execution_status") == "done" or result.get("status") in (
        "done", "execution_done")
    notify_result(cfg,
                  title=f"{'✅' if done else '⚠️'} Pigeon：{str(task['subject'])[:36]}",
                  body=result["reply_body"], ref=f"done-{task['msgid']}",
                  route=result.get("route"))
    return {
        "delivery_status": "submitted", "status": "submitted",
        "outbox": str(path), "external_confirmation": "unknown",
        "detail": "SMTP accepted the message; final recipient delivery is not confirmed",
    }


# ---------------------------------------------------------------- 轮询


def imap_recent_uids(client) -> tuple[list[int], int]:
    typ, data = client.uid("search", None, "ALL")
    if typ != "OK":
        return [], 0
    uids = [int(part) for part in (data[0] or b"").split() if part.isdigit()]
    return uids, (max(uids) if uids else 0)


def peek(cfg: dict, count: int = 10) -> int:
    """只看不动：列出最近几封邮件，以及它们会不会被处理。"""
    allow = {addr.lower() for addr in cfg["allow_senders"]}
    prefix = (cfg.get("require_prefix") or "").lower()
    client = imap_connect(cfg, timeout=20)
    try:
        uids, max_uid = imap_recent_uids(client)
        if not uids:
            print("收件箱是空的。")
            return 0
        print(f"收件箱共 {len(uids)} 封，最近 {min(count, len(uids))} 封：\n")
        for uid in uids[-count:]:
            typ, flags_data = client.uid("fetch", str(uid), "(FLAGS)")
            flags = b" ".join(flags_data) if typ == "OK" and flags_data else b""
            seen = b"\\Seen" in flags
            typ, head_data = client.uid(
                "fetch", str(uid), "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])"
            )
            if typ != "OK" or not head_data or not isinstance(head_data[0], tuple):
                continue
            head = email.message_from_bytes(head_data[0][1], policy=email.policy.default)
            sender = email.utils.parseaddr(head.get("From", ""))[1].lower()
            subject = decode_header_value(head.get("Subject"))
            verdict = "会执行" if sender in allow else "忽略（发件人不在白名单）"
            if sender in allow and prefix and not subject.lower().startswith(prefix):
                verdict = f"忽略（主题缺少前缀 {prefix}）"
            print(f"  UID {uid:>5}  [{'已读' if seen else '未读'}]  {sender}")
            print(f"        主题：{subject[:60]}")
            print(f"        判定：{verdict}\n")
    finally:
        try:
            client.logout()
        except Exception:
            pass
    print("提示：peek 只读取，不会标记已读、不会执行任务、不会回信。")
    return 0


def _record_imap_attempt(store: Store, *, started: str, outcome: str,
                         cfg: dict | None = None,
                         exc: BaseException | None = None,
                         failures: int = 1) -> None:
    try:
        from pigeon.services.mail_reliability import (
            RETRY_MAX_ATTEMPTS, MailReceiptStore, classify_mail_error,
            next_retry_at, safe_account_ref,
        )
        info = classify_mail_error(exc, operation="imap") if exc else {
            "code": "", "retryable": False, "summary": "",
        }
        receipt = MailReceiptStore(store.path)
        try:
            receipt.record({
                "receipt_ref": "mailrcpt_" + uuid.uuid4().hex[:16],
                "account_ref": safe_account_ref(
                    ((cfg or {}).get("imap") or {}).get("user")
                ),
                "operation": "imap_sync",
                "message_ref": "",
                "attempt_ref": uuid.uuid4().hex,
                "started_at": started,
                "completed_at": datetime.now(timezone.utc).isoformat(),
                "outcome": outcome,
                "failure_code": info["code"],
                "retryable": info["retryable"],
                "next_retry_at": (
                    next_retry_at(failures=failures)
                    if info["retryable"] and failures < RETRY_MAX_ATTEMPTS else ""
                ),
                "provider_ack_state": "received" if outcome == "succeeded" else "unknown",
                "diagnostic_ref": "mail:redacted",
                "error_summary": info["summary"],
            })
        finally:
            receipt.close()
    except Exception:
        pass


def poll_once(cfg: dict, store: Store, dry_run: bool = False) -> int:
    imap_cfg = cfg["imap"]
    started = datetime.now(timezone.utc).isoformat()
    retry_at = store.get_kv("imap_next_retry_at")
    if retry_at:
        try:
            due = datetime.fromisoformat(retry_at)
            now_moment = datetime.now(due.tzinfo or timezone.utc)
            if due > now_moment:
                LOG.info("IMAP 等待退避重试：%s", retry_at)
                return 0
        except ValueError:
            pass
    client = None
    handled = 0
    try:
        client = MAIL_SESSION.client(cfg)
        uids, max_uid = imap_recent_uids(client)
        # 按 UID 推进，而不是只看"未读"：否则你在手机或网页上先点开了邮件，
        # Pigeon 就永远看不到它了。
        last_uid = int(store.get_kv("last_uid") or 0)
        start = last_uid + 1 if last_uid else max(1, max_uid - 50)
        todo = [uid for uid in uids if uid >= start]
        LOG.info(
            "收件箱共 %d 封，本次检查 UID %d 起的 %d 封（上次处理到 UID %s）",
            len(uids), start, len(todo), last_uid or "无记录",
        )
        allow = {addr.lower() for addr in cfg["allow_senders"]}
        for uid in todo:
            typ, fetched = client.uid("fetch", str(uid), "(BODY.PEEK[])")
            if typ != "OK" or not fetched or not isinstance(fetched[0], tuple):
                raise imaplib.IMAP4.abort(f"IMAP FETCH incomplete for UID {uid}")
            parsed = parse_email(fetched[0][1])
            prefix = cfg.get("require_prefix") or ""
            subject = parsed["subject"]

            if store.seen(parsed["msgid"]):
                store.set_kv("last_uid", str(uid))
                continue
            if parsed["sender"] not in allow:
                LOG.warning("忽略未授权发件人 %s（主题：%s）", parsed["sender"], subject)
                store.add_message(parsed["msgid"], str(uid), parsed["sender"], subject, parsed["body"])
                store.finish(parsed["msgid"], "skipped", None, "发件人不在白名单")
                store.set_kv("last_uid", str(uid))
                continue
            # 分流（2026-10-02）：用 routes 判定这封邮件属于哪条线；一条都没匹配上就忽略。
            # 老配置（只有 require_prefix、没有 routes）会自动当成"一条线"处理，行为不变。
            route, clean_subject = pick_route(cfg, subject)
            if route is None:
                # 兼容老写法：require_prefix 有值 = 只有带这个前缀的邮件才执行
                if prefix and not subject.lower().startswith(prefix.lower()):
                    LOG.info("忽略缺少前缀的邮件：%s", subject)
                    store.set_kv("last_uid", str(uid))
                    continue
                if prefix:
                    route = {"id": "legacy", "label": "（require_prefix）", "prefix": prefix}
                    clean_subject = subject[len(prefix):].strip()
            if route is not None:
                LOG.info("分流：%s → %s", subject or "(无主题)",
                         route.get("label") or route.get("id") or "(未命名)")

            store.add_message(parsed["msgid"], str(uid), parsed["sender"], subject,
                              attach_to_task(cfg, str(uid), parsed))
            LOG.info("收到任务：%s", subject)
            store.set_kv("last_uid", str(uid))
            handled += 1
        store.set_kv("imap_last_success_at", datetime.now(timezone.utc).isoformat())
        store.set_kv("imap_next_retry_at", "")
        store.set_kv("imap_consecutive_failures", "0")
        store.set_kv("imap_retry_state", "")
        _record_imap_attempt(store, started=started, outcome="succeeded", cfg=cfg)
    except Exception:
        try:
            from pigeon.services.mail_reliability import (
                RETRY_MAX_ATTEMPTS, classify_mail_error, next_retry_at,
            )
            failure = classify_mail_error(sys.exc_info()[1], operation="imap")
            failures = int(store.get_kv("imap_consecutive_failures") or 0) + 1
            store.set_kv("imap_last_failure_code", failure["code"])
            store.set_kv("imap_consecutive_failures", str(failures))
            can_retry = failure["retryable"] and failures < RETRY_MAX_ATTEMPTS
            store.set_kv("imap_next_retry_at", next_retry_at(failures=failures) if can_retry else "")
            store.set_kv("imap_retry_state", "SCHEDULED" if can_retry else "MANUAL_REQUIRED")
        except Exception:
            pass
        _record_imap_attempt(store, started=started, outcome="failed",
                             cfg=cfg, exc=sys.exc_info()[1],
                             failures=int(store.get_kv("imap_consecutive_failures") or 1))
        # 连接可能已失效（休眠太久、被服务端断开、超时）：丢弃句柄，下一轮重新登录
        MAIL_SESSION.drop()
        raise
    finally:
        if client is not None and not MAIL_SESSION.reuse:
            try:
                client.logout()
            except Exception:
                pass

    for task in store.pending(int(cfg["max_tasks_per_run"])):
        # C7：执行前先认领成 executing —— 这样"执行到一半掉电"能被看见，
        # 而不是下次启动时被当成没跑过、再跑一遍（at-most-once）。
        if not store.claim(task["msgid"]):
            LOG.warning("跳过（已被认领或状态已变）：%s", task["subject"])
            continue
        LOG.info("开始执行：%s", task["subject"])
        try:
            result = process_task(cfg, store, task, dry_run=dry_run)
        except Exception as exc:
            # process_task 内部会兜住 agent 的失败；能漏到这里的是真异常。
            # 记成 failed（同样不会被自动重跑），免得这条永远停在 executing。
            store.finish(task["msgid"], "failed", None, f"未捕获异常：{exc}")
            LOG.error("任务异常终止（已记 failed，不自动重跑）：%s：%s", task["subject"], exc)
            continue
        try:
            delivery = deliver(cfg, task, result, dry_run=dry_run)
            if task["msgid"] and delivery:
                store.set_delivery(task["msgid"], delivery.get("delivery_status") or "unknown",
                                   delivery.get("detail") or "",
                                   outbox=delivery.get("outbox"),
                                   external_confirmation=delivery.get("external_confirmation"))
        except Exception as exc:
            # 发送失败不影响本轮其它任务；回信留在 outbox，等 retry_outbox 补发
            LOG.error("回信发送失败（已留档待补发）：%s", exc)

    run_due_jobs(cfg, store, dry_run=dry_run)
    retry_outbox(cfg, store, dry_run=dry_run)
    return handled


def write_heartbeat(path: Path, moment: datetime | None = None) -> None:
    """写一次心跳（本地时间，避免跨时区/编码歧义）。"""
    try:
        stamp = (moment or datetime.now()).isoformat(timespec="seconds")
        path.write_text(stamp, encoding="utf-8")
    except OSError:
        pass


class HeartbeatThread(threading.Thread):
    """独立心跳线程：不管主循环在忙什么，心跳都照走。

    2026-09-18 修复：心跳以前只在主循环末尾写，于是两种完全正常的情况都会被
    看护脚本误判成"进程卡死"并杀掉重来——
      ① 电脑休眠/睡眠：心跳停在入睡那一刻，醒来时看护看到的是几百秒前的时间；
      ② 某个邮件任务跑得久（agent.timeout_sec 默认 1800 秒）。
    心跳改由独立线程写之后，"心跳不新鲜"才真正等于"进程出问题"。
    """

    def __init__(self, path: Path, interval: float = 20.0):
        super().__init__(daemon=True, name="pigeon-heartbeat")
        self.path = path
        self.interval = max(5.0, float(interval))
        self._stop = threading.Event()

    def run(self) -> None:
        while not self._stop.is_set():
            try:
                write_heartbeat(self.path)
            except Exception:   # 心跳线程绝不能因为一次写盘失败就退出
                LOG.warning("写心跳失败（忽略本次）", exc_info=True)
            self._stop.wait(self.interval)

    def stop(self) -> None:
        self._stop.set()


def guard_launcher(state: dict) -> None:
    """反向看护：托盘/看护脚本掉了就把它拉回来。

    看护脚本 PigeonLauncher.ps1 负责看住后台进程，但它自己没人看——
    2026-09-18 实测：托盘进程 9/17 18:41 之后再没写过一行日志，后台进程 9/18
    17:09 消失后也再没人拉起，等于整整一天没人收信。这里让后台进程反过来看住托盘。

    - 托盘每隔几秒写 pigeon.launcher.heartbeat，连续 3 分钟没写就认为它没了；
    - 用户在托盘里选「关闭托盘（后台继续）」会写 pigeon.launcher.off，此时不打扰；
    - 同一次运行里最多每 15 分钟试一次，避免反复拉起。
    """
    off = HERE / "pigeon.launcher.off"
    beat = HERE / "pigeon.launcher.heartbeat"
    state_file = HERE / "pigeon.launcher.json"
    starter = HERE / "windows" / "pigeon-start.vbs"
    if off.exists() or not starter.exists():
        return
    if not state_file.exists() and not beat.exists():
        return                      # 从没跑过托盘（例如全新安装）：不代用户决定
    now = time.time()
    if now < float(state.get("graced_until") or 0):
        return                      # 刚睡醒：先给托盘自己恢复的机会
    if now < float(state.get("guard_next_try") or 0):
        return
    if not beat.exists():
        age = 9999.0                # 托盘留下过痕迹，但心跳文件没了
    else:
        try:
            # 托盘用 PowerShell 写这个文件（UTF-8 可能带 BOM），解析失败只当"这次看不清"，
            # 不据此动手，免得把好好的托盘反复拉起来。
            stamp = beat.read_text(encoding="utf-8-sig").strip()
            age = now - datetime.fromisoformat(stamp).timestamp()
        except Exception as exc:
            LOG.warning("托盘心跳读取失败（本轮不处理）：%s", exc)
            return
    if age < 180:
        return
    state["guard_next_try"] = now + 900
    LOG.warning("托盘看护已离线 %.0f 秒，重新拉起 %s", age, starter.name)
    try:
        subprocess.Popen(["wscript.exe", str(starter)], cwd=str(HERE),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as exc:
        LOG.error("拉起托盘失败：%s", exc)


ERROR_THROTTLE_SEC = 600

# C7：执行到一半被打断时写进 error 字段的说明（--status / --requeue 都会看到这句）
ORPHAN_REASON = "执行到一半进程退出（断电 / 被杀 / 系统更新），没有自动重跑"


def log_loop_error(seen: dict, exc: BaseException, window: float = ERROR_THROTTLE_SEC) -> None:
    """主循环出错时记日志，但**按错误类型节流**。

    断网（DNS 解析失败）时每一轮都会抛同一个异常；轮询间隔只有 15 秒，
    照直记就是一天几百条一模一样的 ERROR（2026-10-04 实测 379 条、日志被刷到 5 MB）。
    这里改成：第一次完整记（含栈），之后同一个错误每 window 秒最多summary记一次，
    期间只累计次数；换了一种错误立刻记新的。信号没丢，噪音没了。
    """
    signature = f"{type(exc).__name__}: {exc}"[:200]
    now = time.time()
    record = seen.get(signature)
    if record is None:
        seen[signature] = {"first": now, "last": now, "count": 1}
        LOG.error("本轮出错：%s", exc, exc_info=True)
        return
    record["count"] += 1
    if now - record["last"] >= window:
        LOG.error("本轮出错（同类第 %d 次，首次 %s，日志按 %d 分钟节流）：%s",
                  record["count"],
                  datetime.fromtimestamp(record["first"]).strftime("%m-%d %H:%M:%S"),
                  int(window // 60), exc)
        record["last"] = now


def recover_orphans(cfg: dict, store: Store) -> int:
    """C7（2026-10-04 用户拍板）：把上次"执行到一半"的任务标成 uncertain，**不自动重跑**。

    为什么这么选：Pigeon 的指令会真的改本地文件、真的发外部动作。"停在不确定"的代价，
    远小于"静默重放一个可能已经成功的副作用"。这就是把执行语义从模糊的 retry
    明确成 **at-most-once**（要重跑必须由人点名：`python pigeon.py --requeue`）。
    """
    rows = store.orphaned()
    if not rows:
        return 0
    for row in rows:
        store.mark_uncertain(row["msgid"], ORPHAN_REASON)
        LOG.warning("上次执行被打断（不自动重跑，已标记不确定）：%s（%s）",
                    row["subject"], row["msgid"])
    titles = "；".join((row["subject"] or "(无主题)")[:30] for row in rows[:3])
    notify_result(cfg, title=f"⚠️ Pigeon：{len(rows)} 条指令执行到一半被打断",
                  body=f"{titles}。我没有自动重跑（怕重复副作用）；要重跑就回我一封同样的邮件，"
                       f"或在本机跑 --requeue 点名。",
                  ref="orphan-recovery")
    return len(rows)


def requeue_tasks(cfg: dict, store: Store, target: str = "") -> int:
    """C7 的人工出口：只有被点名的 uncertain 任务才会重新执行。"""
    rows = store.uncertain()
    if not rows:
        print("没有「执行中被打断」的任务。")
        return 0
    if not target:
        print(f"有 {len(rows)} 条任务停在「执行中被打断」（Pigeon 没有自动重跑）：\n")
        for row in rows:
            print(f"  {row['msgid']}  {row['updated_at']}  {(row['subject'] or '')[:44]}")
        print("\n要重跑哪一条：python pigeon.py --requeue <上面那串 ID 的开头几位>")
        return 0
    hits = [row for row in rows
            if row["msgid"].startswith(target) or target in (row["subject"] or "")]
    if not hits:
        print(f"没找到匹配 {target!r} 的任务（`--requeue` 不带参数可以看列表）。")
        return 2
    if len(hits) > 1:
        print(f"{target!r} 匹配到 {len(hits)} 条，请多写几位：")
        for row in hits:
            print(f"  {row['msgid']}  {(row['subject'] or '')[:44]}")
        return 2
    row = hits[0]
    # 放回之前先补齐附件记录（2026-10-15 修）：附件是按 `{uid}_` 落盘的，
    # 只要磁盘上还有，就把它补回正文 —— 否则重跑时 agent 根本不知道有文件。
    if (cfg.get("attachments") or {}).get("enabled", True):
        body = row["body"] or ""
        known = {Path(p).name for p in attachment_paths_of_body(body)}
        extra = [a for a in attachments_for_uid(cfg, row["uid"]) if a["path"].name not in known]
        if extra:
            block = attachment_block(extra)
            store.set_body(row["msgid"], f"{body}\n\n{block}".strip())
            print(f"补记了 {len(extra)} 个附件到任务正文（重跑时 agent 才能看到）")
    store.requeue(row["msgid"], "由用户手动放回队列（--requeue）")
    print(f"已放回队列：{row['subject']}\n下一轮（最多 15 秒）会重新执行一次。")
    return 0


def run_loop(cfg: dict, store: Store) -> None:
    interval = max(10, int(cfg["poll_interval_sec"]))
    heartbeat = resolve_path(cfg["paths"].get("heartbeat", "pigeon.heartbeat"))
    pid_path = resolve_path(cfg["paths"].get("pid", "pigeon.pid"))
    ppid, parent_name = parent_process_info()
    # 单实例：heartbeat 还新鲜 = 已有一个健康的 --loop 在跑，本进程直接退出，
    # 防止多个常驻循环同时轮询（重复收信 / 重复执行 / 状态互相踩）。
    # 这是进程自身的最后一道闸门，不依赖托盘或看护脚本是否正确地只拉起一次。
    try:
        heartbeat_age = time.time() - heartbeat.stat().st_mtime
    except OSError:
        heartbeat_age = None
    if heartbeat_age is not None and heartbeat_age < 60:
        LOG.info("已有另一个 %s --loop 在跑（心跳 %.0f 秒前），本进程不启动以免重复轮询",
                 APP_NAME, heartbeat_age)
        return
    try:
        # 记下进程与代码的时间关系：看护脚本靠它判断"代码是不是比进程新"
        pid_path.write_text(json.dumps({
            "pid": os.getpid(),
            "ppid": ppid,
            "parent": parent_name,
            "started_at": datetime.now().isoformat(timespec="seconds"),
            "script_mtime": Path(__file__).stat().st_mtime,
        }, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    LOG.info("%s v%s 启动（pid %d，父进程 %d %s），轮询间隔 %d 秒，工作目录 %s",
             APP_NAME, APP_VERSION, os.getpid(), ppid, parent_name,
             interval, resolve_path(cfg["workdir"]))
    hb_thread = HeartbeatThread(heartbeat, float(cfg.get("heartbeat_sec") or 20))
    hb_thread.start()
    write_heartbeat(heartbeat)
    # 启动时先收尾：上次"执行到一半"的任务标成 uncertain，**不自动重跑**（C7）。
    recover_orphans(cfg, store)
    # 再自愈一次附件路径（工作区搬过家的话，历史任务里的绝对路径已经失效）。
    repair_attachment_paths(cfg, store)
    state: dict = {}
    last_tick = time.time()
    loop_errors: dict = {}
    try:
        while True:
            try:
                gap = time.time() - last_tick
                last_tick = time.time()
                if gap > interval * 3 + 5:
                    LOG.info("检测到系统休眠 / 长时间挂起约 %d 秒，已恢复；给看护脚本留 3 分钟宽限",
                             int(gap))
                    state["graced_until"] = time.time() + 180
                try:
                    # 每轮重新读一次配置：这样改动 pigeon.config.json 立刻生效，
                    # 不需要重启常驻进程（只有改代码才需要重启）。
                    try:
                        cfg = load_config()
                    except Exception as exc:
                        LOG.warning("配置读取失败，本轮继续沿用上一份：%s", exc)
                    poll_once(cfg, store)
                except KeyboardInterrupt:
                    LOG.info("收到中断，退出")
                    return
                except Exception as exc:
                    log_loop_error(loop_errors, exc)
                write_heartbeat(heartbeat)
                if cfg.get("guard_launcher", True):
                    guard_launcher(state)
                # 自服务重启：谁投了这张"纸条"，就在两轮之间自己退出，
                # 由看护脚本用新代码拉起（不需要任何提权去结束进程）。
                if RESTART_FLAG.exists():
                    try:
                        RESTART_FLAG.unlink()
                    except OSError:
                        pass
                    # 退出前把心跳删掉：否则紧接着被拉起的新进程会以为"还有人在跑"
                    # （单实例闸门看的是心跳 60 秒内的新鲜度），白等一个看护周期
                    # —— 2026-10-15 实测：自服务重启后 Pigeon 空了 7 分钟才起来。
                    try:
                        heartbeat.unlink()
                    except OSError:
                        pass
                    LOG.info("收到自服务重启请求，主动退出；看护脚本会用新代码重新拉起")
                    return
                # 间隔也每轮从最新配置里取，改 pigeon.config.json 后立即生效
                time.sleep(max(10, int(cfg["poll_interval_sec"])))
            except KeyboardInterrupt:
                LOG.info("收到中断，退出")
                return
            except Exception as exc:
                # 兜底：过去这里漏掉的异常会让进程静默消失（pythonw 没有控制台，
                # 栈信息直接丢掉）。现在写进日志，喘口气继续跑。
                LOG.error("主循环异常（已记录并继续）：%s", exc, exc_info=True)
                time.sleep(2)
    finally:
        hb_thread.stop()


# ---------------------------------------------------------------- 自检 / 初始化


STUB_AGENT = '''import json, sys, pathlib
argv = sys.argv[1:]
last = None
if "-o" in argv:
    last = argv[argv.index("-o") + 1]
prompt = sys.stdin.read()
thread = "00000000-0000-4000-8000-000000000001"
print(json.dumps({"type": "thread.started", "thread_id": thread}), flush=True)
answer = "自检通过。收到的指令是：\\n" + prompt.strip()[:200]
if last:
    pathlib.Path(last).write_text(answer, encoding="utf-8")
print(json.dumps({"type": "item.completed", "text": answer}), flush=True)
'''


class FakeIMAP:
    """测试用假收件箱：只实现 poll_once 用到的那几个动作。"""

    def __init__(self, messages: list[tuple[int, bytes]]):
        self.messages = messages

    def uid(self, command, *args):
        if command == "search":
            return "OK", [b" ".join(str(uid).encode() for uid, _ in self.messages)]
        if command == "fetch":
            wanted = int(args[0])
            for uid, raw in self.messages:
                if uid != wanted:
                    continue
                if "FLAGS" in args[1]:
                    return "OK", [b"1 (FLAGS (\\Seen))"]
                return "OK", [(b"1 (BODY[] {%d}" % len(raw), raw)]
        return "OK", [b""]

    def logout(self):
        return "BYE", [b""]


def mail_raw(sender: str, subject: str, body: str, msgid: str) -> bytes:
    return (
        f"From: {sender}\nTo: hub@example.invalid\nSubject: {subject}\n"
        f"Message-ID: <{msgid}>\nContent-Type: text/plain; charset=utf-8\n\n{body}\n"
    ).encode("utf-8")


def selftest() -> int:
    checks_passed = 0

    def report_ok(label: str, detail: str = "") -> None:
        nonlocal checks_passed
        checks_passed += 1
        print(f"  · {label}：OK" + (f"（{detail}）" if detail else ""))

    with tempfile.TemporaryDirectory(prefix="pigeon-selftest-", ignore_cleanup_errors=True) as tmp:
        tmp_path = Path(tmp)
        stub = tmp_path / "stub_agent.py"
        stub.write_text(STUB_AGENT, encoding="utf-8")
        cfg = default_config()
        cfg["workdir"] = str(tmp_path / "workspace")
        # 自检**不推手机**（2026-10-02）：通知加速那条路会真的 POST 到本机 Cairn，
        # 而 Cairn 会真的推 Bark —— 跑一次自检就骚扰一次手机，还违背"自检不联网"的承诺。
        # 通知那条路径在下面的"第四段"里用假 opener 单独验证。
        cfg["notify"] = {"enabled": False}
        cfg["paths"] = {
            "state": str(tmp_path / "state.sqlite3"),
            "log": str(tmp_path / "pigeon.log"),
            "outbox": str(tmp_path / "outbox"),
        }
        cfg["agent"]["new_args"] = [sys.executable, str(stub), "-o", "{lastfile}", "-"]
        cfg["agent"]["resume_args"] = [sys.executable, str(stub), "-o", "{lastfile}", "-"]
        setup_logging(Path(cfg["paths"]["log"]))
        store = Store(Path(cfg["paths"]["state"]))

        raw = (
            "From: tester@example.com\n"
            "To: hub@example.invalid\n"
            "Subject: 帮我写一个脚本\n"
            "Message-ID: <selftest-1@example.com>\n"
            "Content-Type: text/plain; charset=utf-8\n\n"
            "请检查流水线是否通畅。\n\n"
            "在 2026年9月14日 写道：\n> 这是历史引用，应当被剥掉\n"
        ).encode("utf-8")
        parsed = parse_email(raw)
        assert parsed["sender"] == "tester@example.com", parsed["sender"]
        assert "历史引用" not in parsed["body"], parsed["body"]
        assert parsed["body"].startswith("请检查流水线"), parsed["body"]

        # 入站附件（2026-10-08）：带附件的 multipart 邮件必须被解析 → 落盘 → 写进任务正文
        pdf_label = "=?UTF-8?B?" + base64.b64encode("附件样例.pdf".encode()).decode() + "?="
        raw_att = (
            "From: tester@example.com\n"
            "To: hub@example.invalid\n"
            "Subject: 把附件存好\n"
            "Message-ID: <selftest-att@example.com>\n"
            "MIME-Version: 1.0\n"
            'Content-Type: multipart/mixed; boundary="BOUND"\n\n'
            "--BOUND\n"
            "Content-Type: text/plain; charset=utf-8\n\n"
            "把附件存好。\n"
            "--BOUND\n"
            f'Content-Type: application/pdf; name="{pdf_label}"\n'
            "Content-Transfer-Encoding: base64\n"
            f'Content-Disposition: attachment; filename="{pdf_label}"\n\n'
            + base64.b64encode(b"%PDF-1.4 selftest").decode() + "\n"
            "--BOUND--\n"
        ).encode("utf-8")
        parsed_att = parse_email(raw_att)
        assert len(parsed_att["attachments"]) == 1, parsed_att["attachments"]
        saved_att = save_attachments(cfg, "77", parsed_att["attachments"])
        assert saved_att and saved_att[0]["path"].exists(), saved_att
        assert saved_att[0]["name"] == "附件样例.pdf", saved_att[0]["name"]
        assert saved_att[0]["path"].name.endswith(".pdf"), saved_att[0]["path"].name
        block_att = attachment_block(saved_att)
        assert attachments_of_body(block_att) == [
            f"{saved_att[0]['path']}（{saved_att[0]['size'] / 1024:.0f} KB）"], block_att
        task_body_att = attach_to_task(cfg, "77", parsed_att)
        assert str(saved_att[0]["path"]) in task_body_att, task_body_att
        assert safe_filename("../../etc/passwd") == "passwd"
        assert safe_filename("a<b>c:d.pdf") == "abcd.pdf"
        assert safe_filename("") == "attachment.bin"
        # 附件路径自愈（2026-10-15）：正文里记的旧工作区绝对路径要能换算到当前工作区，
        # 否则工作区一搬家，历史任务就"读不到附件"。
        assert saved_att[0].get("rel", "").startswith("inbox_files/"), saved_att[0]
        assert "↳ 工作区相对路径：" in block_att, block_att
        stale = r"[PIGEON_SOURCE_ROOT]\workspace\inbox_files\20260101\stale.pdf"
        target = resolve_path(cfg["workdir"]) / "inbox_files" / "20260101" / "stale.pdf"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"%PDF-1.4 stale")
        assert relocate_path(stale, resolve_path(cfg["workdir"])) == target, "旧工作区路径没换算过来"
        assert resolve_attachment(cfg, stale) == target, "解析不出真实路径"
        store.add_message("<stale-att@example.com>", "999", "tester@example.com", "旧任务",
                          "请检查附件\n\n" + ATTACHMENT_BLOCK_BEGIN
                          + f"\n- {stale}（1 KB）\n" + ATTACHMENT_BLOCK_END)
        assert repair_attachment_paths(cfg, store) == 1, "自愈没改到那条旧路径"
        healed = store.conn.execute(
            "SELECT body FROM messages WHERE msgid = '<stale-att@example.com>'").fetchone()["body"]
        assert str(target) in healed and stale not in healed, healed
        assert repair_attachment_paths(cfg, store) == 0, "自愈应当幂等，第二次不该再改"
        assert [a["name"] for a in attachments_for_uid(cfg, "77")] == ["附件样例.pdf"], \
            attachments_for_uid(cfg, "77")

        store.add_message(parsed["msgid"], "1", parsed["sender"], parsed["subject"], parsed["body"])
        assert store.seen(parsed["msgid"])
        task = store.pending(1)[0]
        result = process_task(cfg, store, task)
        assert result["status"] == "execution_done" and result["execution_status"] == "done", result
        assert "自检通过" in result["reply_body"], result["reply_body"]
        deliver(cfg, task, result, dry_run=True)
        outbox = sorted(Path(cfg["paths"]["outbox"]).glob("*.eml"))
        assert outbox, "回信没有落盘"
        assert store.get_session(parsed["sender"]) == "00000000-0000-4000-8000-000000000001"

        report_ok("解析与去重", parsed["msgid"])
        report_ok("入站附件与路径自愈", "落盘 / 写进正文 / 旧工作区路径换算 / 重跑补记")
        report_ok("入站附件", f"{saved_att[0]['name']} → {saved_att[0]['path'].parent}")
        report_ok("agent 调用", "退出码 0，会话已记录")
        report_ok("回信落盘", str(outbox[0]))

        # ---- 第二段：用假收件箱验证轮询逻辑（仍然不联网） ----
        fake = FakeIMAP([
            (1, mail_raw("notice@example.invalid", "欢迎使用网易邮箱", "广告", "fake-1@example.invalid")),
            (2, mail_raw("tester@example.com", "帮我看看磁盘", "请回复一句话。", "fake-2@example.com")),
        ])
        poll_cfg = default_config()
        poll_cfg["workdir"] = str(tmp_path / "workspace2")
        poll_cfg["notify"] = {"enabled": False}          # 同上：自检不推手机
        poll_cfg["allow_senders"] = ["tester@example.com"]
        poll_cfg["require_prefix"] = ""
        poll_cfg["paths"] = {
            "state": str(tmp_path / "state2.sqlite3"),
            "log": str(tmp_path / "pigeon2.log"),
            "outbox": str(tmp_path / "outbox2"),
            "heartbeat": str(tmp_path / "hb2"),
        }
        poll_cfg["agent"] = dict(cfg["agent"])
        poll_store = Store(Path(poll_cfg["paths"]["state"]))
        sent: list[tuple[str, str]] = []

        original_connect = globals()["imap_connect"]
        original_send = globals()["smtp_send"]

        def fake_connect(_cfg, timeout=30):
            return fake

        def fake_send(_cfg, to_addr, subject, body, *rest):
            sent.append((to_addr, subject))
            return "<fake@example.invalid>"

        globals()["imap_connect"] = fake_connect
        globals()["smtp_send"] = fake_send
        try:
            poll_once(poll_cfg, poll_store)
            assert len(sent) == 1, f"应当只回一封，实际 {sent}"
            assert sent[0][0] == "tester@example.com", sent
            assert poll_store.get_kv("last_uid") == "2", poll_store.get_kv("last_uid")
            skipped = poll_store.conn.execute(
                "SELECT COUNT(*) AS n FROM messages WHERE status = 'skipped'").fetchone()["n"]
            assert skipped == 1, f"未授权发件人应当被记为 skipped，实际 {skipped}"
            # 再跑一遍：同一批邮件不应被重复执行
            poll_once(poll_cfg, poll_store)
            assert len(sent) == 1, f"重复执行了：{sent}"
            # 前缀过滤：开启后，没前缀的忽略、有前缀的照跑
            poll_cfg["require_prefix"] = "[pigeon]"
            fake.messages.append((3, mail_raw("tester@example.com", "没有前缀", "别执行", "fake-3@example.com")))
            fake.messages.append((4, mail_raw("tester@example.com", "[pigeon] 有前缀", "执行我", "fake-4@example.com")))
            poll_once(poll_cfg, poll_store)
            assert len(sent) == 2, f"前缀过滤失效（应只多执行 1 封）：{sent}"
            assert "有前缀" in sent[1][1], sent
        finally:
            globals()["imap_connect"] = original_connect
            globals()["smtp_send"] = original_send

        report_ok("轮询逻辑", "白名单、去重、UID 推进、前缀过滤")

        # ---- 第三段：同步会话（把邮件指令追加进某个已存在的 Codex 会话） ----
        echo_stub = tmp_path / "echo_agent.py"
        echo_stub.write_text(
            "import pathlib, sys\n"
            "argv = sys.argv[1:]\n"
            "sys.stdin.read()\n"
            "last = argv[argv.index('-o') + 1] if '-o' in argv else None\n"
            "if last:\n"
            "    pathlib.Path(last).write_text(' '.join(argv), encoding='utf-8')\n",
            encoding="utf-8",
        )
        sync_thread = "11111111-1111-4111-8111-111111111111"
        sync_cfg = default_config()
        sync_cfg["workdir"] = str(tmp_path / "workspace-sync")
        sync_cfg["notify"] = {"enabled": False}          # 同上：自检不推手机
        sync_cfg["paths"] = {
            "state": str(tmp_path / "state-sync.sqlite3"),
            "log": str(tmp_path / "pigeon-sync.log"),
            "outbox": str(tmp_path / "outbox-sync"),
        }
        sync_cfg["agent"] = dict(cfg["agent"])
        sync_cfg["agent"]["new_args"] = [sys.executable, str(echo_stub), "-o", "{lastfile}", "-"]
        sync_cfg["agent"]["resume_args"] = [
            sys.executable, str(echo_stub), "resume", "{thread}", "-o", "{lastfile}", "-",
        ]
        sync_cfg["agent"]["sync_thread"] = sync_thread
        # 绑定了同步会话时，即使 keep_session 关掉也要走 resume
        sync_cfg["agent"]["keep_session"] = False
        sync_store = Store(Path(sync_cfg["paths"]["state"]))
        parsed_sync = parse_email(mail_raw(
            "tester@example.com", "同步测试", "把这句指令同步进 Codex 会话。", "sync-1@example.com"))
        sync_store.add_message(parsed_sync["msgid"], "9", parsed_sync["sender"],
                               parsed_sync["subject"], parsed_sync["body"])
        sync_result = process_task(sync_cfg, sync_store, sync_store.pending(1)[0])
        assert sync_result["status"] == "execution_done" and sync_result["execution_status"] == "done", sync_result
        assert f"resume {sync_thread}" in sync_result["answer"], sync_result["answer"]
        assert sync_result["thread_id"] == sync_thread, sync_result
        report_ok("同步会话", "邮件指令被追加进指定的 Codex 会话")

        # ---- 第四段（2026-10-02）：通知加速 + outbox 记账（全离线，不联网、不发信） ----
        import json as _json
        from pigeon.adapters import local_drop as _local_drop
        from pigeon.adapters import smtp_mailbox as _smtp_box
        from pigeon.services import mail_service as _mail_service

        captured: dict = {}

        class _FakeResp:
            def __init__(self, payload): self._bytes = _json.dumps(payload).encode("utf-8")
            def read(self): return self._bytes
            def __enter__(self): return self
            def __exit__(self, *exc): return False

        def _fake_opener(req, timeout=None):
            captured["url"] = req.full_url
            captured["payload"] = _json.loads(req.data.decode("utf-8"))
            return _FakeResp({"ok": True, "notification_id": "selftest-notify", "chars": 8})

        notify_cfg = default_config()
        notify_cfg["workdir"] = str(tmp_path / "workspace-notify")
        notify_cfg["paths"] = dict(cfg["paths"])
        # 默认配置里的 smtp.user 是中文占位符（"你的邮箱@example.com"），
        # 造信头时按 ASCII 编码会炸 —— 自检里换成一个正常的 ASCII 地址。
        notify_cfg["smtp"] = dict(notify_cfg["smtp"])
        notify_cfg["smtp"]["user"] = "hub@example.com"
        notify_cfg["smtp"]["from_name"] = "Pigeon"
        nr = notify_result(notify_cfg, title="自检：任务完成", body="回信已发出",
                           ref="selftest-notify", opener=_fake_opener)
        assert nr.get("ok"), nr
        assert captured["url"].endswith("/api/local-drop"), captured["url"]
        assert captured["payload"]["silent"] is True, captured["payload"]
        assert captured["payload"]["push"] is True, captured["payload"]
        assert captured["payload"]["kind"] == "notify", captured["payload"]
        report_ok("通知加速", "silent + push，走本机 Cairn 的投递口")

        def _boom(req, timeout=None):
            raise RuntimeError("连不上本机 Cairn（自检故意）")

        bad = notify_result(notify_cfg, title="自检：打不通", body="x", opener=_boom)
        assert bad.get("ok") is False, bad
        assert (bad.get("lines") or [{}])[0].get("error"), bad     # 失败原因挂在具体那条线上
        report_ok("通知失败隔离", "推不出去只记一行日志，不影响任务")

        original_box_send = _smtp_box.send
        original_post = _local_drop._post
        try:
            # ① 发成功 → 改名成 .eml.sent
            outbox_ok = tmp_path / "outbox-sendmail-ok"
            _smtp_box.send = lambda cfg_, message: None                    # 假装发成功（不发真信）
            ok_res = _mail_service.send_mail(notify_cfg, {
                "schema": "pigeon-mail.v1", "to": ["tester@example.com"],
                "subject": "自检：发成功", "text": "正文",
            }, outbox_override=outbox_ok)
            files = sorted(p.name for p in outbox_ok.iterdir())
            assert ok_res["ok"] and len(files) == 1 and files[0].endswith(".eml.sent"), files
            # ② 发失败 → 保持 .eml + 走备用通道（HTTP 也打桩，保证离线）
            _smtp_box.send = lambda cfg_, message: (_ for _ in ()).throw(
                RuntimeError("535 authentication failed（自检故意）"))
            captured.clear()
            _local_drop._post = lambda url, payload, timeout, opener: (
                captured.update({"payload": payload}),
                {"ok": True, "notification_id": "selftest-sendmail", "chars": len(payload["body"])},
            )[1]
            outbox_fail = tmp_path / "outbox-sendmail-fail"
            fail_res = _mail_service.send_mail(notify_cfg, {
                "schema": "pigeon-mail.v1", "to": ["tester@example.com"],
                "subject": "自检：发失败", "text": "正文",
            }, outbox_override=outbox_fail)
            left = sorted(p.name for p in outbox_fail.iterdir())
            assert fail_res["ok"] is False and fail_res.get("via") == "cairn-local", fail_res
            assert fail_res.get("delivery_status") == "fallback_local", fail_res
            assert fail_res.get("external_confirmation") == "unknown", fail_res
            assert len(left) == 1 and left[0].endswith(".eml"), left      # 没发出去 → 不改名（留着等重试）
            assert captured["payload"]["kind"] == "sendmail", captured["payload"]
            report_ok("outbox 记账", "发成功标 submitted；发失败保持 .eml、改投本机且 ok=false")
        finally:
            _smtp_box.send = original_box_send
            _local_drop._post = original_post

        # ---- 第五段（2026-10-02）：分流线 + 并列通知线（仍全离线） ----
        r_cfg = default_config()
        r_cfg["notify"] = {"enabled": False}
        r_cfg["routes"] = [
            {"id": "paper", "label": "论文", "prefix": "[论文]"},
            {"id": "deep", "label": "论文-深读", "prefix": "[论文][深读]"},
            {"id": "life", "label": "生活", "prefix": "[生活]"},
            {"id": "misc", "label": "杂事", "prefix": ""},
        ]
        rt, clean = pick_route(r_cfg, "[论文][深读] 读一下这篇")
        assert rt["id"] == "deep" and clean == "读一下这篇", (rt, clean)
        rt, clean = pick_route(r_cfg, "[生活] 买菜")
        assert rt["id"] == "life" and clean == "买菜", (rt, clean)
        rt, clean = pick_route(r_cfg, "没有任何前缀的一句话")
        assert rt["id"] == "misc" and clean == "没有任何前缀的一句话", (rt, clean)
        no_catch = dict(r_cfg)
        no_catch["routes"] = [x for x in r_cfg["routes"] if x["prefix"]]
        assert pick_route(no_catch, "没前缀")[0] is None, "没有兜底线时应当返回 None"
        guard = dict(r_cfg)
        guard["require_prefix"] = "[pigeon]"
        assert pick_route(guard, "没带前缀的邮件")[0] is None, "配了 require_prefix 就不能被兜底线放进来"
        assert pick_route(guard, "[pigeon][生活] x")[0]["id"] == "misc", "带了前缀 → 走兜底线"
        report_ok("分流线", "最长前缀优先 / 去掉前缀 / 兜底 / require_prefix 保护")

        # 分流线真的会换模板、换 Codex 会话、回信带标签？（用 echo stub 实跑一遍）
        route_stub = tmp_path / "route_agent.py"
        route_stub.write_text(
            "import pathlib, sys\n"
            "argv = sys.argv[1:]\n"
            "prompt = sys.stdin.read()\n"          # 把"收到的提示词"原样写回，便于断言模板
            "last = argv[argv.index('-o') + 1] if '-o' in argv else None\n"
            "if last:\n"
            "    pathlib.Path(last).write_text(prompt, encoding='utf-8')\n",
            encoding="utf-8",
        )
        route_cfg = default_config()
        route_cfg["workdir"] = str(tmp_path / "workspace-route")
        route_cfg["notify"] = {"enabled": False}
        route_cfg["agent"] = dict(sync_cfg["agent"])
        route_cfg["agent"]["task_template"] = "【默认模板】{prompt}"
        route_cfg["agent"]["new_args"] = [sys.executable, str(route_stub), "-o", "{lastfile}", "-"]
        route_cfg["agent"]["resume_args"] = [
            sys.executable, str(route_stub), "resume", "{thread}", "-o", "{lastfile}", "-",
        ]
        route_cfg["agent"]["keep_session"] = False
        route_cfg["routes"] = [{
            "id": "paper", "label": "论文", "prefix": "[论文]",
            "task_template": "【论文线】{prompt}", "session": "22222222-2222-4222-8222-222222222222",
        }]
        route_store = Store(tmp_path / "state-route.sqlite3")
        route_store.add_message("<route-1@example.com>", "5", "tester@example.com",
                                "[论文] 读一下这篇", "帮我看看这篇论文。")
        route_res = process_task(route_cfg, route_store, route_store.pending(1)[0])
        assert route_res["status"] == "execution_done" and route_res["execution_status"] == "done", route_res
        assert "【论文线】" in route_res["answer"], route_res["answer"][:200]
        assert "【默认模板】" not in route_res["answer"], route_res["answer"][:200]
        assert route_res["reply_subject"].startswith("[论文] "), route_res["reply_subject"]
        assert route_res["thread_id"] == "22222222-2222-4222-8222-222222222222", route_res["thread_id"]
        report_ok("分流执行", "换模板 / 换 Codex 会话 / 回信主题带线标签")
        report_ok("分流跳过", "没有匹配的邮件会被跳过（不执行、只回一句说明）")

        # 并列通知线：三条同时发；一条炸了不影响另外两条
        from pigeon.services import notifier as _notifier
        n_cfg = {"notify": {"lines": [
            {"kind": "cairn", "enabled": True},
            {"kind": "bark", "enabled": True, "key": "self-test-key",
             "server": "https://api.day.app"},
            {"kind": "webhook", "enabled": True, "url": "https://example.com/hook",
             "format": "feishu"},
        ]}}
        tried: list[str] = []

        class _R3:
            def __init__(self, payload): self._b = _json.dumps(payload).encode("utf-8")
            def read(self): return self._b
            def __enter__(self): return self
            def __exit__(self, *exc): return False

        def _multi_opener(req, timeout=None):
            tried.append(req.full_url)
            if "example.com" in req.full_url:
                raise RuntimeError("webhook 挂了（自检故意）")
            return _R3({"ok": True, "code": 200})

        nr = _notifier.notify_all(n_cfg, title="自检：并列通知", body="正文", opener=_multi_opener)
        by_kind = {x.get("kind"): x for x in nr["lines"]}
        assert nr["ok"] is True, nr
        assert by_kind["cairn"]["ok"] and by_kind["bark"]["ok"], nr
        assert by_kind["webhook"]["ok"] is False, nr
        assert any("api.day.app" in u for u in tried) and any("example.com" in u for u in tried), tried
        report_ok("通知线", "并列三条：两条成功 / 一条失败，整体仍算通知到了")

        # 没配/没开时如实说"全关"，不当成失败刷屏
        off = _notifier.notify_all({"notify": {"lines": [{"kind": "bark", "enabled": False}]}},
                                   title="x", body="y", opener=_multi_opener)
        assert off["ok"] is False and off["skipped"] == "all-off", off
        print("  · 通知线：全关时如实记 all-off（不报错、不刷屏）")

        # 参数一致性自检：防止"引用了未定义的命令行参数"这类低级错误
        # 日志节流自检：断网时同一类错误不能一轮一行刷爆日志（2026-10-04 实测一天 379 条）
        captured: list[str] = []

        class _Capture(logging.Handler):
            def emit(self, record) -> None:                      # noqa: D102
                captured.append(record.getMessage())

        cap = _Capture(level=logging.ERROR)
        old_level = LOG.level
        LOG.addHandler(cap)
        LOG.setLevel(logging.ERROR)
        try:
            seen_err: dict = {}
            for _ in range(50):
                log_loop_error(seen_err, OSError("getaddrinfo failed（自检故意）"))
            assert len(captured) == 1, captured[:4]
            assert list(seen_err.values())[0]["count"] == 50, seen_err
            # 窗口过去后要补一行 summary，别把"还在错"这件事彻底吞掉
            seen_err2: dict = {}
            for _ in range(3):
                log_loop_error(seen_err2, OSError("另一个错误（自检故意）"), window=0)
            assert len(captured) == 4, captured[:6]
        finally:
            LOG.removeHandler(cap)
            LOG.setLevel(old_level)
        report_ok("日志节流", "同类错误连发 50 次只记 1 行，过了窗口补 summary，不丢计数")

        # C7 执行语义自检：executing 中间态 / 打断后不自动重跑 / 只能人工放回
        state_db = Store(Path(tmp) / "state-c7.sqlite3")
        c7_id = "<c7-selftest@example.com>"
        state_db.add_message(c7_id, "1", "tester@example.com", "执行语义自检", "正文")
        assert len(state_db.pending(5)) == 1, "刚进来应该是 pending"
        assert state_db.claim(c7_id) is True, "第一次认领应该成功"
        assert state_db.pending(5) == [], "认领后不该再被当成待执行"
        assert state_db.claim(c7_id) is False, "同一条不能认领两次"
        assert len(state_db.orphaned()) == 1, "认领后应该停在 executing"
        for orphan in state_db.orphaned():          # 模拟"重启时收尾"
            state_db.mark_uncertain(orphan["msgid"], "自检：模拟执行中退出")
        assert state_db.pending(5) == [], "被打断的任务不能自动回到队列"
        assert len(state_db.uncertain()) == 1, "应该被标成 uncertain"
        state_db.requeue(c7_id, "自检：人工放回")
        assert len(state_db.pending(5)) == 1, "人工放回后应该重新可执行"
        report_ok("执行语义", "executing 中间态 / 打断后不自动重跑 / 只能人工放回")

        source = Path(__file__).read_text(encoding="utf-8")
        used = set(re.findall(r"args\.([a-z_]{2,})", source))
        defined = {name.replace("-", "_")
                   for name in re.findall(r'add_argument\("--([a-z-]+)"', source)}
        missing = sorted(used - defined)
        assert not missing, f"这些参数被引用但没定义：{missing}"
        report_ok("参数一致性", f"{len(used)} 个参数都已定义")
        assert globals()["imap_connect"] is original_connect
        assert globals()["smtp_send"] is original_send
        report_ok("离线隔离", "网络入口均已用假实现并在测试后恢复")
        print(f"\n自检通过 ✓（{checks_passed} 项检查）")
        for handler in list(LOG.handlers):
            handler.close()
        LOG.handlers.clear()
    return 0


PRESETS = {
    "163": {"imap": ("imap.163.com", 993), "smtp": ("smtp.163.com", 465),
            "note": "163 免费邮箱需要在设置里开启 IMAP/SMTP 并生成授权码"},
    "qq": {"imap": ("imap.qq.com", 993), "smtp": ("smtp.qq.com", 465),
           "note": "QQ 邮箱需要在设置 → 账号里开启 IMAP/SMTP 并生成授权码"},
    "outlook": {"imap": ("outlook.office365.com", 993), "smtp": ("smtp.office365.com", 587),
                "note": "Outlook 需要用应用密码，端口 587 + STARTTLS"},
    "icloud": {"imap": ("imap.mail.me.com", 993), "smtp": ("smtp.mail.me.com", 587),
               "note": "iCloud 邮箱需要应用专用密码"},
}


def interactive_init() -> int:
    if not sys.stdin.isatty():
        print(
            "初始化向导需要交互式终端（要安全地输入授权码）。\n"
            "请在你自己的终端窗口（例如 Codex 应用里的终端面板）中运行：\n"
            f"    python {Path(__file__).name} --init\n"
            f"或者手工编辑 {CONFIG_PATH} 后运行 --doctor 验证。"
        )
        return 2
    print(f"{APP_NAME} v{APP_VERSION} 初始化向导")
    print("这个邮箱是给 agent 专用的中转信箱，建议不要用你的重要邮箱。\n")
    print("可选预设：163 / qq / outlook / icloud / 自定义")
    preset_name = input("预设 [163]: ").strip().lower() or "163"

    cfg = default_config()
    if preset_name in PRESETS:
        preset = PRESETS[preset_name]
        cfg["imap"]["host"], cfg["imap"]["port"] = preset["imap"]
        cfg["smtp"]["host"], cfg["smtp"]["port"] = preset["smtp"]
        if preset_name in ("outlook", "icloud"):
            cfg["smtp"]["use_ssl"] = False
        print(f"提示：{preset['note']}\n")

    address = input("中转邮箱地址：").strip()
    cfg["imap"]["user"] = cfg["smtp"]["user"] = address
    code = getpass.getpass("邮箱授权码（输入时不显示）：").strip()
    cfg["imap"]["password"] = cfg["smtp"]["password"] = code

    senders = input("允许发指令的邮箱（多个用逗号分隔）：").strip()
    cfg["allow_senders"] = [s.strip().lower() for s in senders.split(",") if s.strip()]

    workdir = input(f"agent 工作目录 [{cfg['workdir']}]：").strip()
    if workdir:
        cfg["workdir"] = workdir

    prefix = input("主题前缀（可留空）：").strip()
    cfg["require_prefix"] = prefix

    print("\n正在测试登录……")
    try:
        client = call_with_deadline(lambda: imap_connect(cfg, timeout=10), 20)
        call_with_deadline(client.logout, 10)
        print("  · IMAP 登录成功")

        def smtp_probe() -> None:
            smtp_cfg = cfg["smtp"]
            server = (smtplib.SMTP_SSL(smtp_cfg["host"], int(smtp_cfg["port"]), timeout=10)
                      if smtp_cfg["use_ssl"] else smtplib.SMTP(smtp_cfg["host"], int(smtp_cfg["port"]), timeout=10))
            try:
                if not smtp_cfg["use_ssl"]:
                    server.starttls()
                server.login(smtp_cfg["user"], smtp_cfg["password"])
            finally:
                try:
                    server.quit()
                except Exception:
                    pass

        call_with_deadline(smtp_probe, 20)
        print("  · SMTP 登录成功")
    except Exception as exc:
        print(f"  ! 登录测试失败：{exc}")
        if input("仍然保存配置？[y/N] ").strip().lower() != "y":
            return 1

    save_config(cfg)
    print(f"\n配置已写入 {CONFIG_PATH}")
    print(f"下一步：python {Path(__file__).name} --once   验证一轮收信→执行→回信")
    return 0


def planner_db_candidates() -> list[Path]:
    """在 Documents\\Codex 下列出所有 codex-planner 的数据库（可能有多个副本）。"""
    home = Path(os.environ.get("USERPROFILE") or Path.home())
    root = home / "Documents" / "Codex"
    if not root.is_dir():
        return []
    found: list[Path] = []
    for pattern in ("*/*/outputs/codex-planner/data/codex-planner.db",
                    "*/outputs/codex-planner/data/codex-planner.db",
                    "**/codex-planner/data/codex-planner.db"):
        for path in sorted(root.glob(pattern)):
            if path.is_file() and path not in found:
                found.append(path)
    return found


def inspect_planner_db(path: Path) -> dict:
    """看一个库能不能用：有没有 arxiv 条目、有哪些列。"""
    info = {"path": path, "columns": [], "arxiv_rows": 0, "mtime": 0.0, "error": ""}
    try:
        info["mtime"] = path.stat().st_mtime
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            info["columns"] = [row[1] for row in con.execute("PRAGMA table_info(notifications)")]
            if "source" in info["columns"]:
                info["arxiv_rows"] = con.execute(
                    "SELECT COUNT(*) FROM notifications WHERE source LIKE '%arxiv%'"
                ).fetchone()[0]
        finally:
            con.close()
    except Exception as exc:
        info["error"] = str(exc)
    return info


def pick_planner_db() -> tuple[Path | None, list[dict]]:
    """在有 arxiv 数据的库里挑最合适的一个（没有就看哪个结构最完整、最新）。"""
    reports = [inspect_planner_db(path) for path in planner_db_candidates()]
    if not reports:
        return None, []

    def score(info: dict) -> tuple:
        has_url = 1 if "url" in info["columns"] else 0
        return (info["arxiv_rows"] > 0, has_url, info["arxiv_rows"], info["mtime"])

    usable = [info for info in reports if "title" in info["columns"]]
    best = max(usable or reports, key=score)
    return best["path"], reports


def arxiv_job_query(columns: list[str]) -> str:
    """按目标库里实际存在的列拼查询，兼容新旧版本的 Planner。"""
    wanted = [("title", "标题"), ("message", "详情"), ("url", "链接"), ("trigger_at", "时间")]
    parts = [f"{column} AS {alias}" for column, alias in wanted if column in columns]
    if not parts:
        return ""
    query = f"SELECT {', '.join(parts)} FROM notifications WHERE source LIKE '%arxiv%'"
    if "created_at" in columns:
        query += " AND created_at >= ? ORDER BY created_at DESC LIMIT 40"
    else:
        query += " ORDER BY rowid DESC LIMIT 40"
    return query


def add_arxiv_job(db_override: str | None = None) -> int:
    """把「每周论文精选」作业写进配置（先备份）。

    2026-10-08：改成**契约化数据源**（type=planner）。
    以前这里会去 Documents\\Codex 下翻 Planner 的 SQLite，把库路径与 SQL 一起写进配置 ——
    那等于让 Pigeon 直接读 Cairn 的内部结构，跟"两层之间只走契约"的设计相违背。
    现在取数走本机 Cairn 的 `/api/export/notifications`（planner-notifications.v1），
    Cairn 没在跑时退到它写的离线快照。`--db` 参数保留兼容，但已经不需要。
    """
    cfg = load_config()
    if db_override:
        print("提示：数据源已改成契约（本机 Cairn 的 /api/export/notifications），--db 不再需要。\n")
    to_addr = cfg["allow_senders"][0] if cfg["allow_senders"] else cfg["smtp"]["user"]
    job = {
        "name": "每周论文精选",
        "enabled": True,
        "when": {"weekday": "SUN", "hour": 16, "minute": 0},
        "source": {
            "type": "planner",
            "query": {"source": "arxiv", "days": 7, "limit": 40},
            "max_stale_hours": 24,
        },
        "min_items": 1,
        "max_items": 3,
        "subject": "每周论文精选 {date}（候选 {count} 条）",
        "archive_dir": "digests",
        "to": to_addr,
    }
    jobs = [item for item in (cfg.get("jobs") or []) if item.get("name") != job["name"]]
    jobs.append(job)
    cfg["jobs"] = jobs

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = CONFIG_PATH.with_name(f"{CONFIG_PATH.name}.bak-{stamp}")
    backup.write_text(CONFIG_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    save_config(cfg)

    print(f"{APP_NAME} 已加入定时作业\n")
    print(f"  名称      ：{job['name']}")
    print(f"  时间      ：每周 {job['when']['weekday']} {job['when']['hour']:02d}:{job['when']['minute']:02d}")
    print("  数据源    ：契约（本机 Cairn 的 /api/export/notifications，离线快照兜底）")
    print(f"  精选篇数  ：{job['min_items']}~{job['max_items']} 篇")
    print(f"  收件人    ：{to_addr}")
    print(f"  归档目录  ：{resolve_path(job['archive_dir'])}")
    print(f"\n  原配置已备份：{backup}")
    print(f"\n  想立刻试一次（不等周日）：python {Path(__file__).name} --run-job 每周论文精选")
    return 0


def speedup() -> int:
    """把推荐的加速项写进配置（先备份），并说明还差哪两件事。"""
    cfg = load_config()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = CONFIG_PATH.with_name(f"{CONFIG_PATH.name}.bak-{stamp}")
    backup.write_text(CONFIG_PATH.read_text(encoding="utf-8"), encoding="utf-8")

    changes: list[str] = []
    interval = int(cfg.get("poll_interval_sec", 45))
    if interval > 15:
        cfg["poll_interval_sec"] = 15
        changes.append(f"poll_interval_sec：{interval} → 15（每轮少白等）")
    if not (cfg["agent"].get("reasoning_effort") or "").strip():
        cfg["agent"]["reasoning_effort"] = "low"
        changes.append('agent.reasoning_effort：跟随全局 → "low"（推理更快）')
    if not cfg["agent"].get("task_template"):
        cfg["agent"]["task_template"] = DEFAULT_TASK_TEMPLATE
        changes.append("agent.task_template：启用任务约束模板（少走弯路）")

    if changes:
        save_config(cfg)

    print(f"{APP_NAME} 加速配置\n")
    print(f"  原配置已备份：{backup}")
    if changes:
        for item in changes:
            print(f"  · {item}")
        print(f"\n  已写入 {CONFIG_PATH}")
    else:
        print("  · 三项推荐设置都已是最优，未作改动。")
    print("\n  剩下两件收益最大的事，需要你参与：")
    print("   1) 常驻运行：双击 windows\\start-pigeon.cmd，或 windows\\安装开机自启.cmd")
    print("   2) 把邮件写成明确指令：要什么结果、什么形式、什么边界（这一条最省时间）")
    print("\n  想撤销：把上面那个 .bak 文件改回 pigeon.config.json 即可。")
    return 0


# ---------------------------------------------------------------- 显示层切换
# P0-3（2026-09-18）：--status / --budget / --doctor 这三条**只读**命令改由新包
# `pigeon\` 驱动（ViewModel + 渲染器），旧实现完整保留在 _legacy_* 名下。
# 回退方式：命令行加 `--legacy`，或设环境变量 PIGEON_LEGACY_DISPLAY=1。
# 例外：会改状态的组合（--budget --reset-spend、--doctor --fix）仍走旧实现；
# 新包导入失败时也自动回退，保证这三条命令永远可用。
def _use_legacy_display() -> bool:
    return os.environ.get("PIGEON_LEGACY_DISPLAY") == "1" or "--legacy" in sys.argv[1:]


def _package_renderer():
    """延迟导入新包；任何异常都退回旧实现而不是让命令崩掉。"""
    try:
        from pigeon.__main__ import cmd_budget, cmd_doctor, cmd_status
        from pigeon.render.console import render_console
    except Exception as exc:  # noqa: BLE001
        LOG.warning("新显示层不可用（%s），本次改用旧实现", exc)
        return None
    return cmd_status, cmd_budget, cmd_doctor, render_console


def print_status(cfg: dict, store: Store) -> None:
    """状态面板：新包渲染，输出与旧实现逐字节一致（由 pigeon_parity.py 校验）。"""
    api = None if _use_legacy_display() else _package_renderer()
    if api is None:
        return _legacy_print_status(cfg, store)
    cmd_status, _, _, render_console = api
    print(render_console(cmd_status(cfg, CONFIG_PATH, HERE)))


def print_budget(cfg: dict, store: Store, reset: bool = False) -> int:
    """花费看板：新包渲染；--reset-spend 会改数据，走旧实现。"""
    api = None if (reset or _use_legacy_display()) else _package_renderer()
    if api is None:
        return _legacy_print_budget(cfg, store, reset=reset)
    _, cmd_budget, _, render_console = api
    print(render_console(cmd_budget(cfg, CONFIG_PATH, HERE)))
    return 0


def doctor(cfg: dict, fix: bool = False) -> int:
    """体检：新包渲染；--fix 会写配置，走旧实现。"""
    api = None if (fix or _use_legacy_display()) else _package_renderer()
    if api is None:
        return _legacy_doctor(cfg, fix=fix)
    _, _, cmd_doctor, render_console = api
    vm = cmd_doctor(cfg, CONFIG_PATH, HERE)
    print(render_console(vm))
    return 0 if not (vm.extra or {}).get("problems") else 1


# ---- 以下三个是旧实现（保留用于对照与回退，勿删） ----
def _legacy_print_status(cfg: dict, store: Store) -> None:
    print(f"{APP_NAME} v{APP_VERSION}")
    print(f"配置文件：{CONFIG_PATH}")
    print(f"中转邮箱：{cfg['imap']['user']}")
    print(f"白名单  ：{', '.join(cfg['allow_senders']) or '（空，不接任何指令）'}")
    print(f"工作目录：{resolve_path(cfg['workdir'])}")
    print(f"会话续接：{'开' if cfg['agent'].get('keep_session', True) else '关'}")
    sync_thread = str(cfg["agent"].get("sync_thread") or "").strip()
    if sync_thread:
        title = codex_thread_title(sync_thread) or "（这个会话在 Codex 里已经找不到了）"
        print(f"同步会话：{title}　{sync_thread}")
    else:
        print("同步会话：关（每封邮件各自独立；用 --threads / --bind-thread 打开）")
    rows = store.summary()
    if not rows:
        print("\n还没有任何任务记录。")
        return
    print("\n最近任务：")
    for row in rows:
        print(f"  [{row['status']:>7}] {row['updated_at']}  {row['subject'][:40]:<40} {row['sender']}")


def _legacy_print_budget(cfg: dict, store: Store, reset: bool = False) -> int:
    """看看花了多少、还剩多少。"""
    if reset:
        store.conn.execute("UPDATE messages SET cost_cny = NULL, finished_ts = NULL")
        store.conn.commit()
        print("已清空本机的花费统计（不会影响邮件和任务记录）。")
        return 0

    state = budget_state(cfg, store)
    budget = cfg.get("budget") or {}
    price = budget.get("price") or {}
    print(f"{APP_NAME} 花费看板\n")
    print(f"  单价（元/百万 tokens）：缓存命中 {price.get('cache_hit')}、"
          f"未命中 {price.get('cache_miss')}、输出 {price.get('output')}"
          f"　高峰时段 ×{budget.get('peak_multiplier', 2)}")
    print(f"  高峰时段：{price_band_label(cfg)}（北京时间，其余时间为空闲、价格 ×1）")
    print()
    if state["enabled"]:
        print(f"  今日：¥{state['today']:.2f} / ¥{state['daily_limit']:.2f}")
        print(f"  本周：¥{state['week']:.2f} / ¥{state['weekly_limit']:.2f}")
        print(f"  状态：{'已暂停接单（超预算）' if state['blocked'] else '正常接单'}")
    else:
        print("  预算护栏：已关闭")
    rows = store.recent_spend(10)
    if rows:
        print("\n  最近 10 笔：")
        for row in rows:
            cost = row["cost_cny"]
            print(f"    ¥{cost:.3f}" if cost is not None else "    ¥  -  ",
                  f" 输入 {(row['tokens_in'] or 0) / 10000:>8.1f} 万"
                  f" / 输出 {(row['tokens_out'] or 0) / 10000:>6.2f} 万  {(row['subject'] or '')[:34]}")
    return 0


def _legacy_doctor(cfg: dict, fix: bool = False) -> int:
    """上线前的体检：把最常见的坑一次性查出来。"""
    problems = 0
    try:
        from pigeon.services.status_service import classify_mail_error, record_mail_probe
        from pigeon.services.redaction import redact_text
    except ImportError:  # frozen single-file copy may not ship the package
        classify_mail_error = record_mail_probe = None
        redact_text = lambda value: str(value)

    def report(ok: bool, label: str, detail: str = "", fatal: bool = False) -> None:
        nonlocal problems
        mark = "✓" if ok else ("✗" if fatal else "!")
        print(f"  {mark} {label}" + (f"：{redact_text(detail)}" if detail else ""))
        if not ok and fatal:
            problems += 1

    print(f"{APP_NAME} v{APP_VERSION} 体检\n")
    report(True, "配置文件", str(CONFIG_PATH))

    workdir = resolve_path(cfg["workdir"])
    try:
        workdir.mkdir(parents=True, exist_ok=True)
        probe = workdir / ".pigeon-write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        report(True, "工作目录可写", str(workdir))
    except OSError as exc:
        report(False, "工作目录不可写", str(exc), fatal=True)

    argv0 = cfg["agent"]["new_args"][0]
    resolved = resolve_agent_command(cfg)
    if resolved:
        report(True, f"agent 命令 {argv0}", resolved)
        if fix and (cfg["agent"].get("command") or "") != resolved:
            cfg["agent"]["command"] = resolved
            save_config(cfg)
            print(f"      · 已把绝对路径写入配置（agent.command），以后不依赖 PATH")
    else:
        searched = [str(path) for path in candidate_agent_paths()]
        detail = "没找到。查过 PATH"
        detail += ("、" + "、".join(searched)) if searched else "，以及 %LOCALAPPDATA%\\OpenAI\\Codex\\bin 下各版本目录"
        report(False, f"agent 命令 {argv0}", detail, fatal=True)

    config_toml = codex_home() / "config.toml"
    if config_toml.exists():
        text = config_toml.read_text(encoding="utf-8", errors="replace")
        forced = re.search(r'^\s*forced_login_method\s*=\s*"([^"]+)"', text, re.M)
        if forced and forced.group(1) == "api":
            report(
                False,
                "config.toml 里有 forced_login_method = \"api\"",
                "CLI 会尝试登出 ChatGPT 账号。Pigeon 已默认加 -c forced_login_method=\"chatgpt\" 规避，"
                "但你自己手动跑 codex exec 时要注意",
            )
        elif forced:
            report(True, "登录方式", f"forced_login_method = {forced.group(1)!r}")
        else:
            report(True, "登录方式", "未强制指定")
    auth = codex_home() / "auth.json"
    if auth.exists():
        try:
            mode = json.loads(auth.read_text(encoding="utf-8")).get("auth_mode", "未知")
        except Exception:
            mode = "无法解析"
        report(True, "登录态", f"{auth}（auth_mode = {mode}）")
    else:
        report(False, "登录态", f"找不到 {auth}", fatal=True)

    if not cfg["allow_senders"]:
        report(False, "发件人白名单为空", "任何邮件都不会被执行（这是安全默认值）")
    else:
        report(True, "发件人白名单", ", ".join(cfg["allow_senders"]))

    sync_thread = str(cfg["agent"].get("sync_thread") or "").strip()
    if sync_thread:
        title = codex_thread_title(sync_thread)
        if title:
            report(True, "同步会话", f"{title}（{sync_thread}）")
        else:
            report(False, "同步会话",
                   f"配置里的 {sync_thread} 在 Codex 里找不到。"
                   "用 --threads 重新挑一个，或 --bind-thread off 关闭同步")

    # 分流线（2026-10-02）：与 pigeon/__main__.py 里的新实现**逐字一致**（parity 会比对）。
    routes = [r for r in (cfg.get("routes") or []) if isinstance(r, dict)]
    if routes:
        detail = f"{len(routes)} 条：" + " · ".join(
            f"{r.get('label') or r.get('id') or '(未命名)'}"
            f"{r.get('prefix') or '(兜底)'}"
            + (f"→{r['session']}" if str(r.get("session") or "").strip() else "")
            + ("" if r.get("notify", True) else "(不推手机)")
            for r in routes)
        report(True, "分流线", detail)
    else:
        report(True, "分流线", "没配（所有邮件都走同一条默认线）")

    # 通知线（2026-10-02）：并列几条，谁成功都算通知到了。措辞与 pigeon/services/notifier.py 一致。
    line_kinds = {"cairn": "本机 Cairn", "bark": "Bark 直推", "webhook": "Webhook"}
    lines_cfg = (cfg.get("notify") or {}).get("lines") or NOTIFY_DEFAULT_LINES
    parts = []
    for idx, ln in enumerate(lines_cfg, 1):
        kind = str((ln or {}).get("kind") or "")
        label = line_kinds.get(kind, kind)
        if (ln or {}).get("enabled") is False:
            state = "✗（关着）"
        elif kind == "bark" and not str(ln.get("key") or "").strip():
            state = "✗（还没填 key）"
        elif kind == "webhook" and not str(ln.get("url") or "").strip():
            state = "✗（还没填 url）"
        else:
            state = "✓"
        parts.append(f"线{idx} {label}{state}")
    report(True, "通知线", " · ".join(parts))

    print("\n  正在测试邮箱连接（最多各 15 秒）……")
    imap_ok = False
    smtp_ok = False
    imap_error = None
    smtp_error = None
    try:
        client = call_with_deadline(lambda: imap_connect(cfg, timeout=10), 20)
        call_with_deadline(client.logout, 10)
        imap_ok = True
        report(True, "IMAP 登录", f"{cfg['imap']['host']}")
    except Exception as exc:
        if classify_mail_error:
            imap_error = classify_mail_error(exc, "imap")
        report(False, "IMAP 登录", f"{exc}", fatal=True)

    def smtp_probe() -> None:
        smtp_cfg = cfg["smtp"]
        server = (smtplib.SMTP_SSL(smtp_cfg["host"], int(smtp_cfg["port"]), timeout=10)
                  if smtp_cfg["use_ssl"] else smtplib.SMTP(smtp_cfg["host"], int(smtp_cfg["port"]), timeout=10))
        try:
            if not smtp_cfg["use_ssl"]:
                server.starttls()
            server.login(smtp_cfg["user"], smtp_cfg["password"])
        finally:
            try:
                server.quit()
            except Exception:
                pass

    try:
        call_with_deadline(smtp_probe, 20)
        smtp_ok = True
        report(True, "SMTP 登录", f"{cfg['smtp']['host']}")
    except Exception as exc:
        if classify_mail_error:
            smtp_error = classify_mail_error(exc, "smtp")
        report(False, "SMTP 登录", f"{exc}", fatal=True)

    if record_mail_probe:
        try:
            record_mail_probe(
                cfg, HERE, ok=imap_ok and smtp_ok,
                error_category=imap_error or smtp_error,
                source="doctor-legacy",
                components={
                    "imap": {"result": "ok" if imap_ok else "error",
                             "error_category": imap_error},
                    "smtp": {"result": "ok" if smtp_ok else "error",
                             "error_category": smtp_error},
                },
            )
        except (OSError, sqlite3.Error):
            pass

    # 备用通道（2026-10-01）：邮件发不出去时内容改投本机 Cairn，所以这条也要体检。
    # 刻意**不** import pigeon.adapters：冻结副本目录里只有 pigeon.py（没有同名包），
    # 那里 import 会失败；十几行 urllib 反而更稳。措辞与新版（pigeon/__main__.py）保持一致，
    # 这样"新旧输出逐字比对"这条测试照样成立。
    fb = cfg.get("fallback") or {}
    fb_url = str(fb.get("url") or "http://127.0.0.1:3210/api/local-drop")
    if fb.get("enabled") is False:
        report(False, "备用通道（本机 Cairn）",
               "配置里 fallback.enabled = false：邮件一发不出去就真的没有兜底了")
    else:
        try:
            import urllib.request as _urllib_request
            import urllib.error as _urllib_error  # noqa: F401  （只为异常类型完整）
            with _urllib_request.urlopen(fb_url, timeout=float(fb.get("timeout_sec") or 5)) as _resp:
                _data = json.loads(_resp.read().decode("utf-8", "replace") or "{}")
            if _data.get("ok"):
                report(True, "备用通道（本机 Cairn）", fb_url)
            else:
                report(False, "备用通道（本机 Cairn）",
                       f"{fb_url} 不可达（{_data}） —— 邮件坏了就没有兜底，检查 Cairn 是否在跑")
        except Exception as exc:  # noqa: BLE001
            report(False, "备用通道（本机 Cairn）",
                   f"{fb_url} 不可达（{type(exc).__name__}: {exc}）"
                   " —— 邮件坏了就没有兜底，检查 Cairn 是否在跑")

    print(f"\n体检结束：{'全部通过 ✓' if problems == 0 else f'{problems} 项需要处理 ✗'}")
    return 0 if problems == 0 else 1


def dry_run_file(cfg: dict, store: Store, path: Path) -> int:
    parsed = parse_email(path.read_bytes())
    print(f"发件人：{parsed['sender']}\n主题：{parsed['subject']}\n正文：\n{parsed['body']}\n")
    allow = {addr.lower() for addr in cfg["allow_senders"]}
    if parsed["sender"] not in allow:
        print(f"发件人不在白名单，会按 skipped 处理（加进 allow_senders 才会执行）。")
    store.add_message(parsed["msgid"], "dry", parsed["sender"], parsed["subject"],
                      attach_to_task(cfg, "dry", parsed))
    task = store.pending(1)
    if not task:
        print("该邮件此前已处理过（按 Message-ID 去重）。")
        return 0
    result = process_task(cfg, store, task[0], dry_run=True)
    deliver(cfg, task[0], result, dry_run=True)
    print(f"\n状态：{result['status']}\n回信正文：\n{result['reply_body'][:2000]}")
    return 0


def main() -> int:
    setup_console()
    parser = argparse.ArgumentParser(description=f"{APP_NAME} —— 邮件版本地 agent 桥")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--init", action="store_true", help="交互式生成配置")
    group.add_argument("--speedup", action="store_true", help="一键写入推荐的加速配置（会先备份）")
    group.add_argument("--add-arxiv-job", action="store_true",
                       help="把「每周论文精选」作业写进配置（数据源自动指向 Planner）")
    group.add_argument("--run-job", metavar="NAME", help="立刻运行指定作业，忽略时间表")
    parser.add_argument("--db", metavar="PATH",
                        help="配合 --add-arxiv-job：手工指定 Planner 的 codex-planner.db")
    group.add_argument("--selftest", action="store_true", help="离线自检整条流水线")
    group.add_argument("--once", action="store_true", help="跑一轮收信与执行")
    group.add_argument("--doctor", action="store_true", help="上线前体检：配置、登录态、邮箱连通性")
    group.add_argument("--peek", nargs="?", const=10, type=int, metavar="N",
                       help="只看不动：列出最近 N 封邮件及其判定结果（默认 10）")
    group.add_argument("--loop", action="store_true", help="常驻轮询")
    group.add_argument("--status", action="store_true", help="查看配置与最近任务")
    group.add_argument("--requeue", nargs="?", const="", metavar="消息ID",
                       help="列出/放回「执行中被打断」的任务（默认不自动重跑，只能人工点名）")
    group.add_argument("--threads", action="store_true",
                       help="列出可同步的 Codex 会话（邮件指令可以追加进其中之一）")
    group.add_argument("--bind-thread", metavar="会话",
                       help="把邮件指令同步进指定 Codex 会话（序号/ID/标题片段，off 解除）")
    group.add_argument("--budget", action="store_true", help="查看今日/本周花费与剩余预算")
    group.add_argument("--dry-run", metavar="EML", help="处理一个本地 eml 副本，只写回信不发送")
    parser.add_argument("--legacy", action="store_true",
                        help="用旧版显示实现（对照与回退用；等价于 PIGEON_LEGACY_DISPLAY=1）")
    parser.add_argument("--fix", action="store_true",
                        help="配合 --doctor：把自动找到的 agent 绝对路径直接写进配置")
    parser.add_argument("--reset-spend", action="store_true",
                        help="配合 --budget：清空本机的花费统计")
    args = parser.parse_args()

    if args.init:
        return interactive_init()
    if args.speedup:
        return speedup()
    if args.add_arxiv_job:
        return add_arxiv_job(args.db)
    if args.selftest:
        return selftest()

    try:
        cfg = load_config()
    except ConfigError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    setup_logging(resolve_path(cfg["paths"]["log"]))
    install_crash_logging(resolve_path(cfg["paths"]["log"]))
    store = Store(resolve_path(cfg["paths"]["state"]))

    if args.status:
        print_status(cfg, store)
        return 0
    if args.threads:
        return print_threads()
    if args.bind_thread:
        return bind_thread(cfg, args.bind_thread)
    if args.budget:
        return print_budget(cfg, store, reset=args.reset_spend)
    if args.doctor:
        return doctor(cfg, fix=args.fix)
    if args.peek:
        return peek(cfg, args.peek)
    if args.dry_run:
        return dry_run_file(cfg, store, Path(args.dry_run))
    if args.run_job:
        job = next((item for item in (cfg.get("jobs") or [])
                    if item.get("name") == args.run_job), None)
        if job is None:
            names = [item.get("name") for item in (cfg.get("jobs") or [])]
            print(f"配置里没有名为 {args.run_job!r} 的作业。现有：{names or '（空）'}")
            return 2
        result = run_job(cfg, store, job)
        print(f"\n作业完成：{result['subject']}（候选 {result['items']} 条）\n")
        print(result["body"])
        return 0
    if args.once:
        recover_orphans(cfg, store)
        repair_attachment_paths(cfg, store)
        poll_once(cfg, store)
        return 0
    if args.requeue is not None:
        return requeue_tasks(cfg, store, args.requeue)
    run_loop(cfg, store)
    return 0


if __name__ == "__main__":
    sys.exit(main())
