"""qBittorrent 控制面 —— 把"下载器"这一环真正接上（葡萄的 `.torrent` 最终交给它）。

## 踩过的坑（2026-10-13 实测，都写进代码里了）

1. **WebUI 偏好读的是 `qBittorrent.ini`，不是 `qBittorrent.conf`**。
   把 `WebUI\\Enabled/Port/Username/Password_PBKDF2` 写进 `.conf`（斜杠或反斜杠都一样）
   时：程序能起、日志正常、**只开 BT 端口，WebUI 一个端口都不开**；
   写进 `.ini` 之后 8080 立刻应答。这条是这次唯一真正卡住的地方。
2. **强杀会留下 `lockfile`**：下一个实例以为"已有实例在运行"直接退出，
   表现是"启动了但什么都没监听" —— 排查时必须先确认没有残留进程 + 清锁。
3. **`--help` 会长出一个 GUI 进程**（它是 Qt 应用，帮助走的是弹窗），别拿它探参数；
   可用开关从 exe 字符串里读：`--profile` / `--no-splash` / `--confirm-legal-notice`
   / `--webui-port`（其中 `--confirm-legal-notice` 是必须的，否则卡在对话框不联网）。
4. **登录拿到的 SID 必须复用**（cookie jar），否则 `torrents/add` 被 403 拒。

口令只存在**本地文件**里（默认独立 profile 的 `secrets.txt`，或
`personal/secrets/qbittorrent.json`），本模块只回形状、不打印内容。
"""
from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import os
import pathlib
import re
import subprocess
import time

from . import config

EXE_CANDIDATES = (r"C:\Program Files\qBittorrent\qbittorrent.exe",
                  r"C:\Program Files (x86)\qBittorrent\qbittorrent.exe")
CANDIDATE_PORTS = (8080, 8081, 8082, 8085, 8090, 9090, 9091)
DEFAULT_SECRETS = "secrets/qbittorrent.json"


# ------------------------------------------------------------------ 配置
def secret_path(data_dir=None) -> pathlib.Path:
    base = pathlib.Path(data_dir) if data_dir else config.data_dir()
    return base / DEFAULT_SECRETS


def settings(data_dir=None) -> dict:
    """读本机配置（**不含口令内容**的上层视图）。口令只在 `load_credentials` 里出现。"""
    path = secret_path(data_dir)
    raw = {}
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8")) or {}
        except (OSError, ValueError):
            raw = {}
    profile = raw.get("profile") or _default_profile_root(data_dir)
    return {"profile": profile, "config_dir": str(pathlib.Path(profile) / "qBittorrent"
                                                  / "config"),
            "port": int(raw.get("port") or 8080),
            "save_path": raw.get("save_path") or "",
            "exe": raw.get("exe") or _find_exe(),
            "secrets_file": str(path),
            "configured": path.is_file()}


def _default_profile_root(data_dir=None) -> str:
    """默认 profile 放在**传进来的那个数据目录**里。

    2026-10-13 测试暴露的 bug：这里原来写死 `config.data_dir()`，于是
    "给定 data_dir 但还没配凭据"时会去读**全局**目录下的 profile，
    在测试里表现为"凭空读到真实环境的口令"。
    """
    base = pathlib.Path(data_dir) if data_dir else config.data_dir()
    return str(base / "qbittorrent-profile")


def _find_exe() -> str:
    for candidate in EXE_CANDIDATES:
        if pathlib.Path(candidate).is_file():
            return candidate
    return ""


def load_credentials(data_dir=None) -> dict:
    """口令（本地文件）。返回 `{ok, username, password, api_key, source}`。"""
    path = secret_path(data_dir)
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8")) or {}
        except (OSError, ValueError):
            raw = {}
        if raw.get("password") or raw.get("api_key"):
            return {"ok": True, "username": raw.get("username") or "admin",
                    "password": raw.get("password") or "",
                    "api_key": raw.get("api_key") or "", "source": str(path)}
    # 退一步：独立 profile 里我们自己写的 secrets.txt
    profiles = pathlib.Path(settings(data_dir)["profile"]) / "secrets.txt"
    if profiles.is_file():
        fields = {}
        for line in profiles.read_text(encoding="utf-8", errors="replace").splitlines():
            if "=" in line:
                key, _, value = line.partition("=")
                fields[key.strip()] = value.strip()
        if fields.get("password"):
            return {"ok": True, "username": fields.get("username") or "admin",
                    "password": fields["password"], "api_key": fields.get("api_key") or "",
                    "source": str(profiles)}
    return {"ok": False, "username": "", "password": "", "api_key": "", "source": str(path),
            "reason": f"没有 qBittorrent 口令：在 {path} 里写 "
                      '{"username": "...", "password": "...", "port": 8080}'}


def pbkdf2_field(password: str) -> str:
    """qBittorrent 的口令字段：`@ByteArray(<b64 salt>:<iterations>:<b64 hash>)`（PBKDF2-SHA512）。"""
    salt = os.urandom(16)
    iterations = 100000
    digest = hashlib.pbkdf2_hmac("sha512", password.encode(), salt, iterations, dklen=64)
    return ("@ByteArray(" + base64.b64encode(salt).decode() + ":" + str(iterations) + ":"
            + base64.b64encode(digest).decode() + ")")


def write_profile_config(profile: str, *, port: int = 8080, username: str = "uos",
                         password: str = "", save_path: str = "", exe: str = "") -> dict:
    """写一份**能真的起 WebUI** 的配置（含独立 profile 的口令文件）。

    关键：WebUI 那几行写在 **`qBittorrent.ini`** 里（见模块开头的坑 #1）。
    """
    root = pathlib.Path(profile)
    conf_dir = root / "qBittorrent" / "config"
    conf_dir.mkdir(parents=True, exist_ok=True)
    secret = password or base64.urlsafe_b64encode(os.urandom(12)).decode().rstrip("=")
    save = save_path or ""
    webui_keys = (f"WebUI\\Enabled=true\nWebUI\\Address=127.0.0.1\nWebUI\\Port={int(port)}\n"
                  f"WebUI\\Username={username}\nWebUI\\Password_PBKDF2={pbkdf2_field(secret)}\n"
                  f"WebUI\\LocalHostAuth=false\n")
    (conf_dir / "qBittorrent.conf").write_text(
        f"[LegalNotice]\nAccepted=true\n{save_line(save)}", encoding="utf-8")
    (conf_dir / "qBittorrent.ini").write_text(
        f"[LegalNotice]\nAccepted=true\n\n[Preferences]\n{webui_keys}"
        + (f"\n[BitTorrent]\nSession\\DefaultSavePath={save}\n" if save else ""),
        encoding="utf-8")
    (root / "secrets.txt").write_text(
        f"username={username}\npassword={secret}\nport={int(port)}\nprofile={profile}\n"
        f"exe={exe or _find_exe()}\n", encoding="utf-8")
    return {"ok": True, "config_dir": str(conf_dir), "port": int(port),
            "secrets": str(root / "secrets.txt"), "password_generated": not bool(password)}


def save_line(save_path: str) -> str:
    return f"\n[Preferences]\nDownloads\\SavePath={save_path}\n" if save_path else ""


def write_secrets(data_dir=None, *, username: str = "uos", password: str = "",
                  port: int = 8080, profile: str = "", save_path: str = "") -> dict:
    """把口令/端口写进 `personal/secrets/qbittorrent.json`（本系统自己的位置）。"""
    path = secret_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"username": username, "password": password, "port": int(port)}
    if profile:
        payload["profile"] = profile
    if save_path:
        payload["save_path"] = save_path
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "path": str(path), "port": int(port)}


# ------------------------------------------------------------------ 进程
def _ps(command: str) -> str:
    try:
        return subprocess.run(["powershell", "-NoProfile", "-Command", command],
                              capture_output=True, text=True, errors="replace").stdout.strip()
    except Exception:                                               # noqa: BLE001
        return ""


def app_pids() -> list[int]:
    raw = _ps("(Get-Process qbittorrent -ErrorAction SilentlyContinue).Id")
    return [int(x) for x in re.findall(r"\d+", raw)]


def is_running() -> bool:
    return bool(app_pids())


def listening_ports(pid_list=None) -> list[int]:
    """进程在听的端口（**用 PowerShell 取 pid，别用 tasklist 解析 —— 那个不可靠**）。"""
    pids = {str(p) for p in (pid_list if pid_list is not None else app_pids())}
    if not pids:
        return []
    out = _ps("netstat -ano | Select-String LISTENING")
    ports = set()
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[-1] in pids:
            match = re.search(r":(\d+)$", parts[1])
            if match:
                ports.add(int(match.group(1)))
    return sorted(ports)


def clear_lock(profile: str) -> bool:
    """清掉强杀留下的锁文件（否则新实例直接退出，看起来像"启动失败"）。"""
    lock = pathlib.Path(profile) / "qBittorrent" / "config" / "lockfile"
    try:
        lock.unlink(missing_ok=True)
        return True
    except (PermissionError, OSError):
        return False


def start(data_dir=None, *, wait_seconds: int = 25, port: int = 0) -> dict:
    """（重新）启动 qBittorrent 并等 WebUI 就绪。**会先确保没有残留实例。**"""
    conf = settings(data_dir)
    exe = conf["exe"]
    if not exe:
        return {"ok": False, "reason": "找不到 qbittorrent.exe（在配置里用 `exe` 指定）"}
    if is_running():
        _ps("Stop-Process -Name qbittorrent -Force -ErrorAction SilentlyContinue")
        time.sleep(3)
    clear_lock(conf["profile"])
    if not pathlib.Path(conf["config_dir"], "qBittorrent.ini").is_file():
        write_profile_config(conf["profile"], port=conf["port"], save_path=conf["save_path"])
    # **必须让它脱离父进程**（2026-10-13 实测踩到）：用 CREATE_NO_WINDOW 起的子进程
    # 会跟着调用它的那次命令一起被收走 —— "启动成功、端口就绪"，但命令一结束进程就没了，
    # 下一次调用看到的是"连不上 WebUI"（还会被错报成"口令不对"）。
    # 用 DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP + 三个 DEVNULL，它才活得下去。
    flags = 0x00000008 | 0x00000200          # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([exe, f"--profile={conf['profile']}", "--no-splash",
                      "--confirm-legal-notice"],
                     creationflags=flags, close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL)
    deadline = time.time() + max(5, int(wait_seconds))
    while time.time() < deadline:
        time.sleep(1)
        found = webui_port()
        if found:
            return {"ok": True, "port": found, "profile": conf["profile"],
                    "ports": listening_ports()}
    return {"ok": False, "reason": "起来了但 WebUI 端口没应答（看 profile 里的日志）",
            "ports": listening_ports(), "pid": app_pids()}


def webui_port(candidates=None, *, timeout: float = 2.0) -> int:
    """认出 WebUI 端口：对候选端口发一次 HTTP，看它是不是 qBittorrent 的 API。

    不写死端口 —— 端口可能被改（实测还遇到过动态端口）。

    **判据分强弱**：回一个像版本号的 200 是强证据；401/403 只在"进程确实在跑"时才当证据
    （否则本机上任何别的服务回个 403 都会被误认成 WebUI）。
    """
    import urllib.error
    import urllib.request
    conf = settings()
    pool = list(dict.fromkeys([*(candidates or []), conf["port"], *CANDIDATE_PORTS,
                              *listening_ports()]))
    running = is_running()
    for port in pool:
        try:
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/api/v2/app/version", timeout=timeout) as resp:
                body = resp.read().decode("utf-8", "replace").strip()
            if re.match(r"^v?\d+\.\d+", body):
                return port
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403) and running:
                return port
        except Exception:                                           # noqa: BLE001
            continue
    return 0
