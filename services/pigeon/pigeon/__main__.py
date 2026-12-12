"""`python -m pigeon <status|budget|doctor|send-mail> [--json]`

Day-1 entry point for the new package. It deliberately mirrors the legacy
commands' *console text* (verified against captured golden output) while
building the same data as a `viewmodel.v1` object, so `--json`, email and
markdown are one line away instead of one rewrite away.

Nothing calls this from the legacy path yet; `pigeon.py` is untouched.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import os
import shutil
import smtplib
import sqlite3
import sys
from pathlib import Path

from . import __version__
from .adapters.config_store import ConfigError, StateReader, load_config, pigeon_root, resolve_path
from .adapters.codex_state import codex_home, sync_thread_line, thread_title
from .adapters.planner_source import PlannerSource
from .core.budget import budget_state, rule_label
from .core.price import band_for
from .render.console import render_console
from .render.email import render_email
from .render.json_out import render_json
from .render.markdown import render_markdown
from .render.viewmodels import build_budget, build_doctor, build_status
from .services.status_service import (
    build_app_status,
    classify_mail_error,
    record_mail_probe,
)
from .services.mail_service import send_mail

APP_NAME = "Pigeon"
APP_VERSION = "0.1.0"
LOG = logging.getLogger("pigeon")


# ------------------------------------------------------------------ doctor bits

def candidate_agent_paths() -> list[Path]:
    candidates: list[Path] = []
    env_path = os.environ.get("CODEX_CLI_PATH")
    if env_path:
        candidates.append(Path(env_path))
    local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    for base in (Path(local) / "OpenAI" / "Codex" / "bin", Path(local) / "OpenAI" / "Codex"):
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
    configured = (cfg["agent"].get("command") or "").strip()
    if configured:
        if Path(configured).is_file():
            return configured
        found = shutil.which(configured)
        if found:
            return found
        # 与 pigeon.py 保持同样的诊断输出：配置里的路径失效时说明一句再自动查找。
        # 只在调用方已经配置过 logging 时才输出（pigeon.py 会配；直接跑
        # `python -m pigeon` 时不往 stderr 丢杂音）。
        if LOG.hasHandlers():
            LOG.warning("配置里的 agent.command 已失效：%s（改为自动查找）", configured)
    argv0 = cfg["agent"]["new_args"][0]
    if Path(argv0).is_file():
        return argv0
    found = shutil.which(argv0)
    if found:
        return found
    for candidate in candidate_agent_paths():
        if candidate.is_file():
            return str(candidate)
    return None


def doctor_checks(cfg: dict, config_path: Path, root: Path, *, probe_mail: bool = True) -> list[dict]:
    checks: list[dict] = []
    checks.append({"ok": True, "label": "配置文件", "detail": str(config_path)})

    workdir = resolve_path(cfg["workdir"], root)
    try:
        workdir.mkdir(parents=True, exist_ok=True)
        probe = workdir / ".pigeon-write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        checks.append({"ok": True, "label": "工作目录可写", "detail": str(workdir)})
    except OSError as exc:
        checks.append({"ok": False, "fatal": True, "label": "工作目录不可写", "detail": str(exc)})

    argv0 = cfg["agent"]["new_args"][0]
    resolved = resolve_agent_command(cfg)
    if resolved:
        checks.append({"ok": True, "label": f"agent 命令 {argv0}", "detail": resolved})
    else:
        searched = [str(p) for p in candidate_agent_paths()]
        detail = "没找到。查过 PATH"
        detail += ("、" + "、".join(searched)) if searched else "，以及 %LOCALAPPDATA%\\OpenAI\\Codex\\bin 下各版本目录"
        checks.append({"ok": False, "fatal": True, "label": f"agent 命令 {argv0}", "detail": detail})

    config_toml = codex_home() / "config.toml"
    if config_toml.exists():
        text = config_toml.read_text(encoding="utf-8", errors="replace")
        forced = None
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("forced_login_method"):
                parts = stripped.split("=", 1)
                if len(parts) == 2:
                    forced = parts[1].strip().strip('"').strip("'")
                break
        if forced == "api":
            checks.append({
                "ok": False, "label": 'config.toml 里有 forced_login_method = "api"',
                "detail": 'CLI 会尝试登出 ChatGPT 账号。Pigeon 已默认加 -c forced_login_method="chatgpt" 规避，'
                          '但你自己手动跑 codex exec 时要注意',
            })
        elif forced:
            checks.append({"ok": True, "label": "登录方式", "detail": f"forced_login_method = {forced!r}"})
        else:
            checks.append({"ok": True, "label": "登录方式", "detail": "未强制指定"})

    auth = codex_home() / "auth.json"
    if auth.exists():
        try:
            mode = json.loads(auth.read_text(encoding="utf-8")).get("auth_mode", "未知")
        except Exception:
            mode = "无法解析"
        checks.append({"ok": True, "label": "登录态", "detail": f"{auth}（auth_mode = {mode}）"})
    else:
        checks.append({"ok": False, "fatal": True, "label": "登录态", "detail": f"找不到 {auth}"})

    if not cfg["allow_senders"]:
        checks.append({"ok": False, "label": "发件人白名单为空", "detail": "任何邮件都不会被执行（这是安全默认值）"})
    else:
        checks.append({"ok": True, "label": "发件人白名单", "detail": ", ".join(cfg["allow_senders"])})

    sync = str(((cfg.get("agent") or {}).get("sync_thread") or "")).strip()
    if sync:
        title = thread_title(sync)
        if title:
            checks.append({"ok": True, "label": "同步会话", "detail": f"{title}（{sync}）"})
        else:
            checks.append({
                "ok": False, "label": "同步会话",
                "detail": f"配置里的 {sync} 在 Codex 里找不到。"
                          "用 --threads 重新挑一个，或 --bind-thread off 关闭同步",
            })

    # 分流线（2026-10-02）：按主题前缀把邮件分到不同的线（各自的模板 / Codex 会话 / 是否推手机）。
    routes = [r for r in (cfg.get("routes") or []) if isinstance(r, dict)]
    if routes:
        detail = f"{len(routes)} 条：" + " · ".join(
            f"{r.get('label') or r.get('id') or '(未命名)'}"
            f"{r.get('prefix') or '(兜底)'}"
            + (f"→{r['session']}" if str(r.get("session") or "").strip() else "")
            + ("" if r.get("notify", True) else "(不推手机)")
            for r in routes)
        checks.append({"ok": True, "label": "分流线", "detail": detail})
    else:
        checks.append({"ok": True, "label": "分流线", "detail": "没配（所有邮件都走同一条默认线）"})

    # 通知线（2026-10-02）：并列几条（本机 Cairn / Bark 直推 / webhook），谁成功都算通知到了。
    try:
        from .services import notifier
        checks.append({"ok": True, "label": "通知线", "detail": notifier.describe_lines(cfg)})
    except Exception as exc:                                    # noqa: BLE001
        checks.append({"ok": False, "label": "通知线", "detail": f"读不出来：{exc}"})

    if not probe_mail:
        return checks

    checks.append({"raw": True, "label": ""})
    checks.append({"raw": True, "label": "  正在测试邮箱连接（最多各 15 秒）……"})

    imap_ok = False
    smtp_ok = False
    imap_error = None
    smtp_error = None
    try:
        import imaplib
        ssl_client = imaplib.IMAP4_SSL(cfg["imap"]["host"], int(cfg["imap"]["port"]), timeout=10)
        try:
            ssl_client.login(cfg["imap"]["user"], cfg["imap"]["password"])
        finally:
            try:
                ssl_client.logout()
            except Exception:
                pass
        imap_ok = True
        checks.append({"ok": True, "label": "IMAP 登录", "detail": cfg["imap"]["host"]})
    except Exception as exc:  # noqa: BLE001 - report anything the probe hits
        imap_error = classify_mail_error(exc, "imap")
        checks.append({"ok": False, "fatal": True, "label": "IMAP 登录", "detail": str(exc)})

    try:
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
        smtp_ok = True
        checks.append({"ok": True, "label": "SMTP 登录", "detail": smtp_cfg["host"]})
    except Exception as exc:  # noqa: BLE001
        smtp_error = classify_mail_error(exc, "smtp")
        checks.append({"ok": False, "fatal": True, "label": "SMTP 登录", "detail": str(exc)})

    try:
        record_mail_probe(
            cfg, root, ok=imap_ok and smtp_ok,
            error_category=imap_error or smtp_error,
            source="doctor",
            components={
                "imap": {"result": "ok" if imap_ok else "error",
                         "error_category": imap_error},
                "smtp": {"result": "ok" if smtp_ok else "error",
                         "error_category": smtp_error},
            },
        )
    except (OSError, sqlite3.Error) as exc:
        checks.append({"ok": False, "label": "邮箱探测缓存",
                       "detail": f"无法写入状态库：{exc}"})

    # 备用通道（2026-10-01）：邮件发不出去时，内容改投本机 Cairn —— 所以这条也得体检。
    # 它不是"可选项"，而是"邮件坏了时的兜底"，因此不可达时按不通过报出来。
    try:
        from .adapters import local_drop
        probe = local_drop.probe(cfg)
        if probe.get("skipped") == "disabled":
            checks.append({"ok": False, "label": "备用通道（本机 Cairn）",
                           "detail": "配置里 fallback.enabled = false：邮件一发不出去就真的没有兜底了"})
        elif probe.get("ok"):
            checks.append({"ok": True, "label": "备用通道（本机 Cairn）", "detail": probe.get("url")})
        else:
            checks.append({"ok": False, "label": "备用通道（本机 Cairn）",
                           "detail": f"{probe.get('url')} 不可达（{probe.get('error') or '未知'}）"
                                     " —— 邮件坏了就没有兜底，检查 Cairn 是否在跑"})
    except Exception as exc:  # noqa: BLE001
        checks.append({"ok": False, "label": "备用通道（本机 Cairn）", "detail": f"探测失败：{exc}"})

    return checks


# ------------------------------------------------------------------ commands

def cmd_status(cfg: dict, config_path: Path, root: Path):
    with StateReader(resolve_path(cfg["paths"]["state"], root)) as state:
        rows = state.summary()
    return build_status(
        app_name=APP_NAME, app_version=APP_VERSION, config_path=str(config_path),
        config=cfg, workdir=str(resolve_path(cfg["workdir"], root)),
        task_rows=rows, sync_thread_line=sync_thread_line(cfg), resolve_workdir=resolve_path,
    )


def cmd_budget(cfg: dict, config_path: Path, root: Path):
    with StateReader(resolve_path(cfg["paths"]["state"], root)) as state:
        spend_rows = state.recent_spend(10)
        st = budget_state(cfg, state.spent_since)
    budget = cfg.get("budget") or {}
    return build_budget(
        app_name=APP_NAME, state=st, budget=budget, spend_rows=spend_rows,
        band_label=rule_label(cfg),
    )


def cmd_doctor(cfg: dict, config_path: Path, root: Path, probe_mail: bool = True):
    checks = doctor_checks(cfg, config_path, root, probe_mail=probe_mail)
    return build_doctor(app_name=APP_NAME, app_version=APP_VERSION, checks=checks)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m pigeon", description="Pigeon 模块化显示层（Day 1）")
    parser.add_argument("command",
                        choices=["status", "budget", "doctor", "send-mail", "source", "app-status", "restart-self"])
    parser.add_argument("action", nargs="?", help="source 的子动作，例如 export")
    parser.add_argument("--json", action="store_true", help="输出 viewmodel.v1 JSON，而不是控制台文本")
    parser.add_argument("--markdown", action="store_true", help="输出 Markdown")
    parser.add_argument("--email", action="store_true", help="输出邮件主题与正文")
    parser.add_argument("--root", help="Pigeon 根目录（默认取本包所在目录的上级）")
    parser.add_argument("--no-mail-probe", action="store_true", help="doctor：跳过 IMAP/SMTP 连接测试")
    parser.add_argument("--json-stdin", action="store_true",
                        help="send-mail：从标准输入读 pigeon-mail.v1 请求")
    parser.add_argument("--outbox", help="send-mail：把 .eml 写到指定目录（默认取配置里的 outbox）")
    parser.add_argument("--source", default="arxiv", help="source export：数据来源过滤（如 arxiv）")
    parser.add_argument("--days", type=int, default=7, help="source export：最近多少天")
    parser.add_argument("--limit", type=int, default=40, help="source export：最多取多少条")
    parser.add_argument("--via", choices=["auto", "http", "snapshot", "sqlite"], default="auto",
                        help="source export：强制走某个通道（默认 auto = HTTP → 快照 → SQLite）")
    parser.add_argument("--allow-sqlite", action="store_true",
                        help="source export：显式打开 SQLite 排障通道")
    parser.add_argument("--allow-stale", action="store_true",
                        help="source export：允许拿过期快照（默认也会拿，只是会标记 stale）")
    parser.add_argument("--db", help="source export：SQLite 排障通道使用的数据库路径")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve() if args.root else pigeon_root()
    config_path = root / "pigeon.config.json"
    try:
        cfg = load_config(config_path)
    except ConfigError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    if args.command == "send-mail":
        # Machine protocol: one JSON object on stdout, per pigeon-mail-result.v1.
        if not args.json_stdin:
            print("错误：send-mail 需要 --json-stdin（从标准输入读请求）", file=sys.stderr)
            return 2
        try:
            request = json.loads(sys.stdin.read() or "{}")
        except json.JSONDecodeError as exc:
            print(json.dumps({"schema": "pigeon-mail-result.v1", "ok": False,
                              "error": f"请求不是合法 JSON：{exc}"}, ensure_ascii=False))
            return 1
        if request.get("schema") and request["schema"] != "pigeon-mail.v1":
            print(json.dumps({"schema": "pigeon-mail-result.v1", "ok": False,
                              "error": f"不支持的 schema：{request['schema']}"}, ensure_ascii=False))
            return 1
        result = send_mail(cfg, request, Path(args.outbox) if args.outbox else None)
        print(json.dumps(result, ensure_ascii=False))
        return 0 if result["ok"] else 1

    if args.command == "source":
        if args.action != "export":
            print("用法：python -m pigeon source export --source arxiv --days 7 [--json]", file=sys.stderr)
            return 2
        result = PlannerSource(allow_sqlite=args.allow_sqlite,
                               allow_stale=args.allow_stale).fetch(
            source=args.source, days=args.days, limit=args.limit,
            prefer=None if args.via == "auto" else args.via,
            db_path=Path(args.db) if args.db else None,
        )
        if args.json:
            print(json.dumps(result.as_dict(), ensure_ascii=False, indent=2))
        else:
            print(f"通道={result.via}  条数={result.count}  过期={result.stale}  "
                  f"导出时间={result.exported_at or '（无）'}")
            for note in result.notes:
                print(f"  · {note}")
            if result.error:
                print(f"  ! {result.error}")
            text = result.as_text()
            if text:
                print()
                print(text)
        return 0 if result.items else 1

    if args.command == "app-status":
        # 机器契约：只输出 app-status.v1 JSON（供 windows\status.ps1 等消费）。
        # 放在 doctor 之前，避免为了一个状态查询去跑一遍邮箱连通性测试。
        print(json.dumps(build_app_status(cfg, root), ensure_ascii=False, indent=2))
        return 0

    if args.command == "restart-self":
        # 自服务重启：投一张"纸条"，常驻循环下一轮（≤ poll_interval）自己退出，
        # 看护脚本随即用新代码拉起。全程不需要提权，也不需要结束任何进程。
        flag = root / "pigeon.restart"
        try:
            flag.write_text(dt.datetime.now().isoformat(timespec="seconds"), encoding="utf-8")
        except OSError as exc:
            print(json.dumps({"ok": False, "error": f"写重启标记失败：{exc}"}, ensure_ascii=False))
            return 1
        print(json.dumps({
            "ok": True, "flag": str(flag),
            "note": "常驻进程会在下一轮（最多 15 秒）自己退出；看护脚本随后用新代码拉起",
        }, ensure_ascii=False))
        return 0

    if args.command == "status":
        vm = cmd_status(cfg, config_path, root)
    elif args.command == "budget":
        vm = cmd_budget(cfg, config_path, root)
    else:
        vm = cmd_doctor(cfg, config_path, root, probe_mail=not args.no_mail_probe)

    if args.json:
        print(render_json(vm))
    elif args.markdown:
        print(render_markdown(vm), end="")
    elif args.email:
        subject, body = render_email(vm)
        print(f"Subject: {subject}\n\n{body}", end="")
    else:
        print(render_console(vm))
    # 体检结果要反映在**退出码**上（2026-10-04 修）：
    # 以前这里一律 `return 0`，而旧实现（pigeon.py --doctor）有问题会返回 1 ——
    # 于是"脚本里判 doctor 过没过"这件事在新旧实现下答案不同（pigeon_switch_test 抓到的正是它）。
    # 现在两条路一致：有问题 → 1。
    if args.command == "doctor":
        return 0 if int((vm.extra or {}).get("problems") or 0) == 0 else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
