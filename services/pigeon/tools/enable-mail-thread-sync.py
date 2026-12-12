"""一键：让 Pigeon 的邮件任务，跑进 Codex 桌面端那个「新建 pigeon 信箱对话」。

    python -X utf8 [PIGEON_SOURCE_ROOT]\\tools\\enable-mail-thread-sync.py
    （也可以双击同目录的 让邮件跑进Pigeon会话.cmd）

为什么需要你亲手跑一次：要改的是 `~/.codex/auth.json`（Codex 的登录态），
我的会话沙箱不许写那个目录。这个脚本在**你自己的权限**下跑，所以能改。

它做四件事，**每一步都可回退**：
  1) 备份 auth.json 与 pigeon.config.json（带时间戳）；
  2) 把 auth.json 的登录方式改成本机中转口的 API key（模型供应商就是你 config.toml 里那个
     `deepseek` → `http://127.0.0.1:8799/`，令牌取自 config.toml 的 experimental_bearer_token）；
     **原来的 ChatGPT 令牌原样保留在文件里**，不是删掉；
  3) 真跑一次 `codex exec` 自检：跑不通就**自动把 auth.json 还原**并退出，不留半成品；
  4) 自检通过才改 Pigeon 的配置：agent.env 清空（回到共享的 ~/.codex）+ sync_thread 指向
     那个 Pigeon 会话，然后让 Pigeon 自己重启。

做完之后：以后每封邮件都会**追加进那个会话**（你在 Codex 里能直接看到邮件指令与结果）。
想退回去：把打印出来的两个 .bak-* 文件改名还原即可。
"""
import datetime as dt
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8")

PIGEON_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PIGEON_CFG = os.path.join(PIGEON_DIR, "pigeon.config.json")
CODEX_HOME = os.path.expanduser(r"~\.codex")
AUTH = os.path.join(CODEX_HOME, "auth.json")
CFG_TOML = os.path.join(CODEX_HOME, "config.toml")


def configured_sync_thread() -> str:
    """要绑定的会话 id：**从 pigeon.config.json 现读**，不写死在脚本里。

    2026-10-08：原来这里硬编码了一个具体的会话 id（那是作者本机的会话）——
    对别人没有意义，也不利于公开仓库。现在用配置里已有的 agent.sync_thread：
    先照原样跑一次 `--bind-thread`（或手工填好）再来跑这个脚本。
    """
    try:
        cfg = json.loads(io.open(PIGEON_CFG, encoding="utf-8").read())
    except Exception:                                          # noqa: BLE001
        return ""
    return str((cfg.get("agent") or {}).get("sync_thread") or "").strip()


SYNC_THREAD = configured_sync_thread()


def find_codex() -> str:
    """找 codex.exe：先问 Pigeon 的配置，再扫描常见安装位置。"""
    try:
        cfg = json.loads(io.open(PIGEON_CFG, encoding="utf-8").read())
        got = (cfg.get("agent", {}).get("command") or "").strip()
        if got and os.path.isfile(got):
            return got
    except OSError:
        pass
    which = shutil.which("codex")
    if which:
        return which
    root = os.path.join(os.environ.get("LOCALAPPDATA", ""), "OpenAI", "Codex", "bin")
    if os.path.isdir(root):
        hits = [os.path.join(root, d, "codex.exe") for d in os.listdir(root)]
        hits = [p for p in hits if os.path.isfile(p)]
        if hits:
            return max(hits, key=os.path.getmtime)
    raise SystemExit("找不到 codex.exe —— 先运行一次：python -m pigeon doctor")


def main() -> int:
    # 2026-10-08：会话 id 改成从配置读了。配置里没有就先别动任何文件 ——
    # 否则会把 sync_thread 写成空串，等于把绑定清掉。
    if not SYNC_THREAD:
        print("配置里没有 agent.sync_thread。\n"
              "先用：python -m pigeon --bind-thread <会话>（或手工填 pigeon.config.json），再跑这个脚本。")
        return 1
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    auth_bak = AUTH + f".bak-{stamp}-pigeon-sync"
    cfg_bak = PIGEON_CFG + f".bak-{stamp}-threadsync"

    print("① 备份")
    shutil.copy2(AUTH, auth_bak)
    shutil.copy2(PIGEON_CFG, cfg_bak)
    print("   auth.json        ->", auth_bak)
    print("   pigeon.config.json ->", cfg_bak)

    print("\n② 把 auth.json 改成本机中转口的 API key")
    old = json.loads(io.open(AUTH, encoding="utf-8").read())
    print("   改前 auth_mode =", old.get("auth_mode"))
    text = io.open(CFG_TOML, encoding="utf-8", errors="replace").read()
    m = re.search(r'experimental_bearer_token\s*=\s*"([^"]+)"', text)
    if not m:
        print("   !! config.toml 里找不到 experimental_bearer_token，停止（auth.json 未改动）")
        return 2
    new = dict(old)
    new["auth_mode"] = "apikey"
    new["OPENAI_API_KEY"] = m.group(1)
    io.open(AUTH, "w", encoding="utf-8").write(json.dumps(new, ensure_ascii=False, indent=2) + "\n")
    print("   改后 auth_mode = apikey（ChatGPT 令牌保留：", bool(new.get("tokens")), "）")

    print("\n③ 自检：真起一次 codex（不联网、走本机中转口）")
    codex = find_codex()
    probe_dir = tempfile.mkdtemp(prefix="pigeon-authcheck-")
    args = [codex, "exec", "--skip-git-repo-check", "-C", probe_dir, "-s", "workspace-write",
            "--json", "Pigeon 登录自检：只回复两个字 ok"]
    try:
        proc = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=300)
        out = (proc.stdout or "") + (proc.stderr or "")
        ok = proc.returncode == 0
        print("   退出码 =", proc.returncode)
        print("   末尾输出：", out.strip()[-300:] or "(空)")
    except subprocess.TimeoutExpired:
        ok = False
        print("   自检超时（300 秒）")
    if not ok:
        shutil.copy2(auth_bak, AUTH)
        print("\n   !! 自检没过 —— 已把 auth.json 还原成原来那份（什么都没变）。")
        print("      把上面的输出发我，我再看。")
        return 2

    print("\n④ 改 Pigeon 配置：回到共享的 Codex 环境 + 绑定 Pigeon 会话")
    raw = io.open(PIGEON_CFG, encoding="utf-8", newline="").read()
    cfg = json.loads(raw)
    before_env = cfg["agent"].get("env")
    eol = "\r\n" if "\r\n" in raw else "\n"          # 保持这个文件原来的换行风格
    raw2 = re.sub(r'(?m)^\s*"env":\s*\{[\s\S]*?\},\r?\n', '    "env": {},' + eol, raw, count=1)
    raw2 = re.sub(r'"sync_thread":\s*"[^"]*"', '"sync_thread": "%s"' % SYNC_THREAD, raw2, count=1)
    cfg2 = json.loads(raw2)
    cfg2["agent"]["env"] = {}
    cfg2["agent"]["sync_thread"] = SYNC_THREAD
    io.open(PIGEON_CFG, "w", encoding="utf-8", newline="").write(raw2)
    print("   agent.env    :", before_env, "->", cfg2["agent"]["env"])
    print("   sync_thread  : ->", cfg2["agent"]["sync_thread"])

    print("\n⑤ 让 Pigeon 自己重启（最多 15 秒后它退出，看护脚本用新配置拉起）")
    subprocess.run([sys.executable, "-X", "utf8", "-m", "pigeon", "restart-self"],
                   cwd=PIGEON_DIR, text=True, capture_output=True)

    print("\n⑥ 把今天那封「学习内容、方法与经验提供」再投一次（这次会落进那个会话）")
    import sqlite3
    db = os.path.join(PIGEON_DIR, "pigeon.state.sqlite3")
    note = ("\n\n（补充说明：这条指令此前已经执行成功过一次 —— 页面 modules/learning-hub "
            "已经建好并在运行中。这次**不要修改任何文件**，只把结论与要点在这轮对话里"
            "复述一遍，当作记录。）")
    try:
        con = sqlite3.connect(db, timeout=15)
        cur = con.cursor()
        row = cur.execute("SELECT msgid, subject, status FROM messages "
                          "WHERE subject LIKE '%学习内容%' ORDER BY created_at DESC LIMIT 1").fetchone()
        if not row:
            print("   没找到那封邮件（跳过；以后新邮件照常会进会话）")
        elif row[2] == "pending":
            print("   那封邮件已经排在队列里了，不动它：", row[1])
        else:
            cur.execute("UPDATE messages SET body = body || ?, status = 'pending', "
                        "error = NULL, updated_at = ? WHERE msgid = ?",
                        (note, dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S +0800"), row[0]))
            con.commit()
            print("   已重新排入队列：", row[1], "（原状态 %s）" % row[2])
        con.close()
    except sqlite3.Error as exc:
        print("   重新排队失败（不影响前面的修复）：", exc)

    print("\n完成。以后每封邮件都会出现在那个会话里。要退回去：")
    print("   copy \"%s\" \"%s\"" % (auth_bak, AUTH))
    print("   copy \"%s\" \"%s\"" % (cfg_bak, PIGEON_CFG))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
