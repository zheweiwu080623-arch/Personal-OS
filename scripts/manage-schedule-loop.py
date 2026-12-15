"""Schedule Loop 一键常驻管理（Windows / 跨平台）。

用法：
  python scripts/manage-schedule-loop.py start   # 拉起守护：Cairn 桥接 + run_loop --watch
  python scripts/manage-schedule-loop.py status  # 进程健康 / 待处理队列 / 审批单数量
  python scripts/manage-schedule-loop.py stop    # 只停本脚本拉起的进程，不动托盘 Cairn
  python scripts/manage-schedule-loop.py smoke   # 端到端冒烟：注入 1 条模拟通知并自动清理

进程与日志：PID 文件与 stdout/stderr 日志都写在 <repo>/artifacts/logs/（已被 .gitignore 覆盖）。
循环数据目录：<repo>/apps/cairn/data/schedule-loop/（intake.jsonl / ledger / 状态文件）。
"""

from __future__ import annotations

import argparse
import ctypes
import datetime as dt
import json
import os
import pathlib
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request

REPO = pathlib.Path(__file__).resolve().parents[1]
CAIRN_DIR = REPO / "apps" / "cairn"
CAIRN_DATA = CAIRN_DIR / "data"
LOOP_ROOT = CAIRN_DATA / "schedule-loop"
INTAKE_PATH = LOOP_ROOT / "intake.jsonl"
INBOX_DIR = CAIRN_DATA / "schedule-loop-inbox"
LEDGER_DIR = LOOP_ROOT / "ledger"
CURSOR_PATH = LEDGER_DIR / "intake.cursor"


def resolve_writeback_dir(repo: pathlib.Path = REPO, env: dict | None = None) -> pathlib.Path:
    """Resolve the UOS data directory shared with the running instance.

    Priority: UNIVERSITY_OS_DATA -> UOS_DATA_DIR -> SCHEDULE_LOOP_WRITEBACK_DIR
    -> runtime workspace ``university-os/personal`` (if present) -> repo default.
    """
    env = env if env is not None else os.environ
    for key in ("UNIVERSITY_OS_DATA", "UOS_DATA_DIR", "SCHEDULE_LOOP_WRITEBACK_DIR"):
        value = str(env.get(key) or "").strip()
        if value:
            return pathlib.Path(value).expanduser()
    # REPO lives at <workspace>/work/monorepo-staging/Personal-OS; the tray
    # runtime's University OS data dir is <workspace>/university-os/personal.
    try:
        runtime_default = repo.parents[2] / "university-os" / "personal"
    except IndexError:
        runtime_default = None
    if runtime_default is not None and runtime_default.exists():
        return runtime_default
    return repo / "systems" / "university-os" / "personal"


WRITEBACK_DIR = resolve_writeback_dir()
PROJECTION_PATH = WRITEBACK_DIR / "schedule_loop" / "proposal_view.json"
BLOCKS_PATH = WRITEBACK_DIR / "schedule_loop" / "schedule_loop_blocks.json"
BRIDGE_STATE_PATH = LOOP_ROOT / "bridge-state.json"
LOGS_DIR = REPO / "artifacts" / "logs"
PID_RUNNER = LOGS_DIR / "run-loop.pid"
PID_SIDECAR = LOGS_DIR / "bridge-sidecar.pid"
PID_CAIRN = LOGS_DIR / "cairn-bridge.pid"
CAIRN_URL = os.environ.get("CAIRN_URL", "http://127.0.0.1:3210")
CAIRN_HEALTH = f"{CAIRN_URL}/api/health"
SIDECAR_SCRIPT = CAIRN_DIR / "scripts" / "schedule-loop-bridge-sidecar.mjs"
DEEPSEEK_KEY_FILE = REPO / "scripts" / ".deepseek-api-key"
SMOKE_MARKER = "【冒烟测试】"

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def deepseek_ready() -> bool:
    return bool(os.environ.get("DEEPSEEK_API_KEY")) or DEEPSEEK_KEY_FILE.exists()


def llm_command() -> str:
    return f'"{sys.executable}" -X utf8 "{REPO / "scripts" / "deepseek-call.py"}"'


def run_python(args, *, cwd, extra_env=None, hidden=True) -> subprocess.CompletedProcess:
    env = {**os.environ, **(extra_env or {})}
    kwargs = {
        "cwd": str(cwd),
        "env": env,
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
    }
    if hidden and CREATE_NO_WINDOW:
        kwargs["creationflags"] = CREATE_NO_WINDOW
    return subprocess.run([sys.executable, "-X", "utf8", *args], **kwargs)


def _launch_hidden(cmd: list[str], *, cwd, env, log_path: pathlib.Path) -> subprocess.Popen:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_handle = log_path.open("ab")
    kwargs = {
        "cwd": str(cwd),
        "env": env,
        "stdout": log_handle,
        "stderr": subprocess.STDOUT,
        "stdin": subprocess.DEVNULL,
    }
    if CREATE_NO_WINDOW:
        kwargs["creationflags"] = CREATE_NO_WINDOW
    return subprocess.Popen(cmd, **kwargs)


def write_pid(path: pathlib.Path, pid: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(pid), encoding="utf-8")


def read_pid(path: pathlib.Path) -> int | None:
    try:
        return int(path.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


def pid_alive(pid: int | None) -> bool:
    if not pid or pid <= 0:
        return False
    if os.name == "nt":
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        handle = ctypes.windll.kernel32.OpenProcess(
            PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid)
        )
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            ok = ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
            return bool(ok) and code.value == STILL_ACTIVE
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def kill_pid(pid: int) -> bool:
    if not pid_alive(pid):
        return False
    result = subprocess.run(
        ["taskkill", "/PID", str(pid), "/F"],
        capture_output=True, text=True, errors="replace",
    )
    return result.returncode == 0


def http_get_json(url: str, timeout: float = 4.0):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8", errors="replace"))
    except (urllib.error.URLError, OSError, ValueError):
        return None


def cairn_health():
    return http_get_json(CAIRN_HEALTH)


def health_pid(health) -> str | None:
    if not health or not isinstance(health, dict):
        return None
    pid = health.get("pid")
    if pid:
        return str(pid)
    app = health.get("app")
    if isinstance(app, dict) and app.get("pid"):
        return str(app["pid"])
    return None


def runner_env(mode: str) -> dict:
    env = {
        "SCHEDULE_LOOP_DATA_DIR": str(LEDGER_DIR),
        "SCHEDULE_LOOP_INTAKE_PATH": str(INTAKE_PATH),
        "SCHEDULE_LOOP_INBOX_DIR": str(INBOX_DIR),
        "SCHEDULE_LOOP_WRITEBACK_DIR": str(WRITEBACK_DIR),
        "UNIVERSITY_OS_DATA": str(WRITEBACK_DIR),
        "UOS_DATA_DIR": str(WRITEBACK_DIR),
        "SCHEDULE_LOOP_PROJECTION_PATH": str(PROJECTION_PATH),
    }
    if mode == "live":
        env["SCHEDULE_LOOP_LLM_CMD"] = llm_command()
    return env


def resolve_mode(requested: str) -> tuple[str, str]:
    if requested == "live":
        return "live", "live（真实模型）"
    if requested == "offline":
        return "offline", "offline（确定性兜底）"
    if deepseek_ready():
        return "live", "live（检测到 DeepSeek key）"
    return "offline", "offline（未检测到 DeepSeek key，优雅降级；配置后重跑 start 即切 live）"


def start_runner(mode: str) -> None:
    existing = read_pid(PID_RUNNER)
    if pid_alive(existing):
        print(f"run_loop 已在运行（pid {existing}），跳过启动")
        return
    log_path = LOGS_DIR / "run-loop.out.log"
    env = {**os.environ, **runner_env(mode)}
    proc = _launch_hidden(
        [sys.executable, "-X", "utf8", "-m", "schedule_agents.run_loop", "--watch", "--mode", mode],
        cwd=REPO / "services" / "agent-relay",
        env=env,
        log_path=log_path,
    )
    write_pid(PID_RUNNER, proc.pid)
    print(f"run_loop 已启动（pid {proc.pid}，mode={mode}），日志：{log_path}")


def start_sidecar() -> None:
    existing = read_pid(PID_SIDECAR)
    if pid_alive(existing):
        print(f"sidecar 桥接已在运行（pid {existing}），跳过启动")
        return
    log_path = LOGS_DIR / "bridge-sidecar.out.log"
    env = {
        **os.environ,
        "CAIRN_URL": CAIRN_URL,
        "SCHEDULE_LOOP_INTAKE_PATH": str(INTAKE_PATH),
        "SCHEDULE_LOOP_BRIDGE_CURSOR": str(LOOP_ROOT / "bridge-cursor.json"),
        "SCHEDULE_LOOP_BRIDGE_STATE": str(BRIDGE_STATE_PATH),
    }
    node = os.environ.get("SCHEDULE_LOOP_NODE") or "node"
    proc = _launch_hidden(
        [node, str(SIDECAR_SCRIPT)],
        cwd=CAIRN_DIR,
        env=env,
        log_path=log_path,
    )
    write_pid(PID_SIDECAR, proc.pid)
    print(f"sidecar 桥接已启动（pid {proc.pid}），日志：{log_path}")


def start_cairn() -> None:
    existing = read_pid(PID_CAIRN)
    if pid_alive(existing):
        print(f"桥接版 Cairn 已在运行（pid {existing}），跳过启动")
        return
    log_path = LOGS_DIR / "cairn-bridge.out.log"
    env = {**os.environ, "SCHEDULE_LOOP_BRIDGE": "on", "OPEN": "0"}
    node = os.environ.get("SCHEDULE_LOOP_NODE") or "node"
    proc = _launch_hidden(
        [node, "server.mjs"],
        cwd=CAIRN_DIR,
        env=env,
        log_path=log_path,
    )
    write_pid(PID_CAIRN, proc.pid)
    print(f"桥接版 Cairn 已启动（pid {proc.pid}），日志：{log_path}")


def cmd_start(args) -> int:
    LOOP_ROOT.mkdir(parents=True, exist_ok=True)
    INBOX_DIR.mkdir(parents=True, exist_ok=True)
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    mode, mode_note = resolve_mode(args.mode)
    health = cairn_health()
    if health:
        cpid = health_pid(health)
        print(
            f"检测到已在运行的 Cairn（pid {cpid}）：它是托盘守护的实例，"
            "本次不重启它，改用只读 sidecar 桥接。"
        )
        start_sidecar()
        print(
            "提示：进程内桥接（SCHEDULE_LOOP_BRIDGE=on）已实装，等下次用本仓库代码重启 "
            "Cairn 后自动生效；sidecar 停机前先跑 stop。"
        )
    else:
        print("未检测到运行中的 Cairn：用本仓库代码带 SCHEDULE_LOOP_BRIDGE=on 启动。")
        start_cairn()
        time.sleep(2)
    start_runner(mode)
    print(f"模型模式：{mode_note}")
    print(f"Loop 数据目录：{LOOP_ROOT}")
    print(f"写回目标（University OS 投影）：{WRITEBACK_DIR}")
    print("启动完成。随时用 `status` 查看健康与队列。")
    return 0


def pending_intake_count() -> int:
    if not INTAKE_PATH.exists():
        return 0
    try:
        cursor = int(CURSOR_PATH.read_text(encoding="utf-8").strip() or "0")
    except (OSError, ValueError):
        cursor = 0
    count = 0
    with INTAKE_PATH.open("rb") as handle:
        handle.seek(max(0, cursor))
        for raw in handle:
            if raw.strip():
                count += 1
    return count


def read_json(path: pathlib.Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def cmd_status(_args) -> int:
    health = cairn_health()
    runner_pid = read_pid(PID_RUNNER)
    sidecar_pid = read_pid(PID_SIDECAR)
    cairn_pid = read_pid(PID_CAIRN)
    projection = read_json(PROJECTION_PATH, {}) or {}
    bridge = read_json(BRIDGE_STATE_PATH, {}) or {}
    inbox_files = list(INBOX_DIR.glob("*.json")) if INBOX_DIR.exists() else []
    print("== Schedule Loop 状态 ==")
    print(f"Cairn：{'运行中 pid=' + str(health_pid(health)) if health else '未运行'}"
          f"（{CAIRN_URL}）")
    print(f"桥接：{'sidecar pid=' + str(sidecar_pid) + (' 存活' if pid_alive(sidecar_pid) else ' 已停') if sidecar_pid else '未启动'}"
          f" | 状态文件={bridge.get('mode', '无')} 累计={bridge.get('pushed_count', 0)}")
    print(f"run_loop：{'pid=' + str(runner_pid) + (' 存活' if pid_alive(runner_pid) else ' 已停') if runner_pid else '未启动'}"
          f"（watch 模式，5s 一轮）")
    print(f"循环台账：revision={projection.get('revision')} state={projection.get('state')}"
          f" 任务={len(projection.get('tasks') or [])} 日程块={len(projection.get('blocks') or [])}")
    pending = projection.get("pending_changesets") or []
    print(f"待审批变更：{len(pending)} 单" + ("".join(f"\n  - {c.get('changeset_id')} risk={c.get('risk_level')} by={c.get('proposed_by')}" for c in pending[:10])))
    print(f"决策收件箱：{len(inbox_files)} 个待消费文件")
    print(f"intake 待处理：{pending_intake_count()} 行（已消费游标 {read_json(CURSOR_PATH, 0)})")
    blocks = read_json(BLOCKS_PATH, {}) or {}
    print(f"University OS 写回投影：revision={blocks.get('revision')} 块={len(blocks.get('blocks') or [])}")
    if deepseek_ready():
        print("DeepSeek：key 已配置（值不显示）；runner 可切 live（重新 start）")
    else:
        print("DeepSeek：未配置 key —— 把 key 写入 scripts/.deepseek-api-key 后重新 start 即切 live")
    print(f"日志目录：{LOGS_DIR}")
    print(f"Cairn 访问入口：{CAIRN_URL}")
    return 0


def cmd_stop(_args) -> int:
    stopped = []
    for label, pid_path in (
        ("run_loop", PID_RUNNER),
        ("sidecar 桥接", PID_SIDECAR),
        ("本脚本启动的 Cairn", PID_CAIRN),
    ):
        pid = read_pid(pid_path)
        if pid_alive(pid):
            if kill_pid(pid):
                stopped.append(f"{label}（pid {pid}）")
        try:
            pid_path.unlink()
        except OSError:
            pass
    if stopped:
        print("已停止：" + "、".join(stopped))
    else:
        print("没有本脚本拉起的进程在运行（托盘 Cairn 不会被停止）。")
    return 0


def _review_cli(subcommand: list[str]) -> dict | None:
    result = run_python(
        ["-m", "university_os.schedule_loop.review_cli", "--data-dir", str(LEDGER_DIR),
         "--writeback-dir", str(WRITEBACK_DIR), *subcommand],
        cwd=REPO / "systems" / "university-os",
    )
    text = (result.stdout or "").strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


def _projection_wait(predicate, timeout_s: float = 60.0):
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        view = read_json(PROJECTION_PATH, {}) or {}
        if predicate(view):
            return view
        time.sleep(2)
    return None


def _cleanup_smoke(snapshot_id: str | None, cairn_notif_id: str | None) -> None:
    if snapshot_id:
        result = _review_cli(["rollback", snapshot_id])
        print(f"台账回滚：{result}")
    if cairn_notif_id:
        request = urllib.request.Request(
            f"{CAIRN_URL}/api/notifications/{cairn_notif_id}", method="DELETE"
        )
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                response.read()
            print("已删除冒烟测试通知（Cairn）。")
        except (urllib.error.URLError, OSError):
            print("清理 Cairn 冒烟通知失败（可手动删）。")
    try:
        lines = INTAKE_PATH.read_text(encoding="utf-8").splitlines()
        kept = [line for line in lines if SMOKE_MARKER not in line]
        INTAKE_PATH.write_text("\n".join(kept) + ("\n" if kept else ""), encoding="utf-8")
        print("已从 intake.jsonl 移除冒烟行。")
    except OSError:
        pass
    db_path = LEDGER_DIR / "schedule_loop.sqlite3"
    if db_path.exists():
        try:
            conn = sqlite3.connect(str(db_path))
            conn.execute("DELETE FROM checkpoints WHERE reason LIKE 'smoke-before-%'")
            conn.commit()
            conn.close()
            print("已移除冒烟检查点记录。")
        except sqlite3.Error:
            pass
    candidates = WRITEBACK_DIR / "schedule_loop_memory_candidates.json"
    if candidates.exists():
        try:
            payload = json.loads(candidates.read_text(encoding="utf-8"))
            payload["candidates"] = [
                c for c in payload.get("candidates", [])
                if SMOKE_MARKER not in json.dumps(c, ensure_ascii=False)
            ]
            candidates.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except (OSError, ValueError):
            pass


def cmd_smoke(_args) -> int:
    runner_pid = read_pid(PID_RUNNER)
    if not pid_alive(runner_pid):
        print("run_loop 未运行，先执行 start …")
        cmd_start(argparse.Namespace(mode="auto"))
    health = cairn_health()
    before = read_json(PROJECTION_PATH, {}) or {}
    before_tasks = before.get("tasks") or []
    snapshot = _review_cli(["checkpoint", "--reason", f"smoke-before-{int(time.time())}"])
    snapshot_id = (snapshot or {}).get("snapshot_id")
    text = f"{SMOKE_MARKER}明天上午 10:00 前完成英语听力练习第 3 单元"
    cairn_notif_id = None
    if health:
        body = json.dumps(
            {
                "title": text,
                "message": "冒烟测试：验证 Cairn 通知 → intake → run_loop → University OS 投影。",
                "trigger_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                "repeat": "none",
                "source": "ddl",
                "priority": 0,
            }
        ).encode("utf-8")
        request = urllib.request.Request(
            f"{CAIRN_URL}/api/notifications",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=6) as response:
                created = json.loads(response.read().decode("utf-8"))
            cairn_notif_id = created.get("id")
            print(f"已通过 Cairn API 注入模拟通知（id={cairn_notif_id}）。")
        except (urllib.error.URLError, OSError, ValueError) as exc:
            print(f"Cairn 注入失败（{exc}），改为直接写 intake 行。")
    if not cairn_notif_id:
        with INTAKE_PATH.open("a", encoding="utf-8") as handle:
            handle.write(
                json.dumps(
                    {
                        "schema": "personal-os.schedule-loop.intake.v1",
                        "id": "it_smoke_" + str(int(time.time())),
                        "ts": utc_now(),
                        "source": "smoke",
                        "text": text,
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
        print("已直接写入 intake 行（sidecar 未在跑或 Cairn 不在线）。")

    def _seen(view):
        return any(SMOKE_MARKER in str(t.get("title") or "") for t in (view.get("tasks") or []))

    view = _projection_wait(_seen, timeout_s=75)
    ok = False
    if view:
        task = next(t for t in view.get("tasks") or [] if SMOKE_MARKER in str(t.get("title") or ""))
        blocks = read_json(BLOCKS_PATH, {}) or {}
        matched_blocks = [
            b for b in blocks.get("blocks") or []
            if SMOKE_MARKER in str(b.get("task_title") or "")
        ]
        ok = bool(matched_blocks)
        print(
            f"端到端流转：任务={task.get('task_id')} 执行状态={task.get('execution_status')} "
            f"日程块={len(matched_blocks)} 台账 revision={view.get('revision')}"
        )
        print("University OS 写回投影：" + ("已出现冒烟任务对应日程块 ✓" if ok else "未出现 ✗"))
    else:
        print("等待超时：run_loop 未在 75s 内处理冒烟输入（检查 artifacts/logs/run-loop.out.log）。")
    try:
        _cleanup_smoke(snapshot_id, cairn_notif_id)
    finally:
        after = read_json(PROJECTION_PATH, {}) or {}
        residue = any(
            SMOKE_MARKER in str(t.get("title") or "") for t in (after.get("tasks") or [])
        )
        print(f"清理后残留冒烟任务：{'有 ✗' if residue else '无 ✓'}")
        print(f"冒烟结论：{'PASS' if ok and not residue else 'FAIL'}")
    return 0 if ok else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="manage-schedule-loop")
    sub = parser.add_subparsers(dest="command", required=True)
    start_p = sub.add_parser("start", help="启动守护进程")
    start_p.add_argument("--mode", choices=["auto", "live", "offline"], default="auto")
    sub.add_parser("status", help="查看状态与队列")
    sub.add_parser("stop", help="停止本脚本拉起的进程")
    sub.add_parser("smoke", help="端到端冒烟验证（注入并自动清理）")
    args = parser.parse_args(argv)
    handlers = {"start": cmd_start, "status": cmd_status, "stop": cmd_stop, "smoke": cmd_smoke}
    return handlers[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
