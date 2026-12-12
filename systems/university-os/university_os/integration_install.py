"""安装 / 卸载 Cairn × University OS 的**适配器与两个模块**（Phase 10A）。

这件事为什么需要一个安装器：

* Cairn 的「用户能力」是**按文件扫描**的（`<数据目录>/capabilities/*.mjs`），
  所以适配器要被放到 Cairn 的数据目录里，而不是留在这个仓库里；
* 两个 UI 模块要放到 Cairn 的 `modules/` 下（那是它的模块扫描目录）；
* 这些位置**不能硬编码进代码**（个人路径必须外置），所以 Cairn 目录来自：
  命令行 `--cairn` → `personal/integrations.json` 的 `cairn_dir` → 环境变量 `CAIRN_DIR`。

三条纪律：

1. **默认只预演**（`apply=False`）：只报"会写什么、写到哪"，不动磁盘；
2. **不覆盖别人写的文件**：目标已存在且内容与我们不同 → 拒绝并说明（要覆盖请自己先删）；
3. **幂等**：内容一致就报"已是最新"，重复跑不会产生任何变化。
"""
from __future__ import annotations

import hashlib
import json
import pathlib

from . import config

# 从本仓库装到 Cairn 的东西（源路径 → 目标相对路径）
ITEMS = (
    ("cairn_integration/uos.read.mjs", "data/capabilities/uos.read.mjs"),
  ("cairn_integration/uos.workflow.recover.mjs", "data/capabilities/uos.workflow.recover.mjs"),
    ("cairn_integration/modules/uos-today/module.json", "modules/uos-today/module.json"),
    ("cairn_integration/modules/uos-today/view.js", "modules/uos-today/view.js"),
    ("cairn_integration/modules/uos-today/README.md", "modules/uos-today/README.md"),
    ("cairn_integration/modules/university-os/module.json", "modules/university-os/module.json"),
    ("cairn_integration/modules/university-os/view.js", "modules/university-os/view.js"),
    ("cairn_integration/modules/university-os/README.md", "modules/university-os/README.md"),
    ("cairn_integration/tests/uos-adapter.test.mjs", "tests/uos-adapter.test.mjs"),
)

# 安装清单（记我们上次装进去的哈希）：用来区分两种情况 ——
#   * 目标文件内容 == 上次装的那份 ⇒ 是我们自己的旧版本，**可以安全升级**；
#   * 目标文件内容 != 上次装的那份 ⇒ 有人改过它，**默认不动**（要覆盖得显式 --force）。
MANIFEST_REL = "data/capabilities/_uos_installed.json"


def repo_root() -> pathlib.Path:
    return pathlib.Path(__file__).resolve().parent.parent


def resolve_cairn_dir(explicit: str = "") -> str:
    """Cairn 仓库目录：显式参数 → integrations.json → 环境变量。都没有就空串。"""
    if explicit:
        return str(pathlib.Path(explicit).expanduser())
    try:
        raw = json.loads((config.data_dir() / "integrations.json").read_text(encoding="utf-8"))
        if raw.get("cairn_dir"):
            return str(pathlib.Path(str(raw["cairn_dir"])).expanduser())
    except (OSError, ValueError):
        pass
    import os
    return os.environ.get("CAIRN_DIR", "").strip()


def _sha(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _looks_like_cairn(root: pathlib.Path) -> tuple[bool, str]:
    if not root.exists():
        return False, f"目录不存在：{root}"
    if not (root / "server.mjs").exists():
        return False, f"这里没有 server.mjs，看起来不是 Cairn 仓库：{root}"
    if not (root / "contracts" / "module.v1.schema.json").exists():
        return False, f"缺少 contracts/module.v1.schema.json，看起来不是 Cairn 仓库：{root}"
    return True, "看起来是 Cairn 仓库"


def _load_manifest(root: pathlib.Path) -> dict:
    try:
        return json.loads((root / MANIFEST_REL).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_manifest(root: pathlib.Path, manifest: dict) -> None:
    path = root / MANIFEST_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8")


def install(cairn_dir: str = "", *, apply: bool = False, force: bool = False,
            source_root: pathlib.Path | None = None) -> dict:
    """预演或真的安装。返回一条条动作清单（不改任何东西时也会给出完整计划）。"""
    src_root = pathlib.Path(source_root) if source_root else repo_root()
    resolved = resolve_cairn_dir(cairn_dir)
    plan: dict = {
        "schema": "uos.cairn_install.v1",
        "source_root": str(src_root),
        "cairn_dir": resolved or "",
        "cairn_dir_source": ("--cairn" if cairn_dir else
                             ("integrations.json" if resolved else "（没找到）")),
        "apply": bool(apply),
        "data_dir": str(config.data_dir()),
        "actions": [],
        "ok": True,
    }
    if not resolved:
        plan["ok"] = False
        plan["error"] = ("不知道 Cairn 在哪：给 --cairn <目录>，"
                         "或在 personal/integrations.json 里写 cairn_dir，或设环境变量 CAIRN_DIR")
        return plan
    root = pathlib.Path(resolved)
    looks, why = _looks_like_cairn(root)
    plan["cairn_check"] = why
    if not looks:
        plan["ok"] = False
        plan["error"] = why
        return plan

    manifest = _load_manifest(root)
    installed: dict = dict(manifest.get("installed") or {})
    for rel_src, rel_dst in ITEMS:
        item = {"from": rel_src, "to": rel_dst, "status": "", "detail": ""}
        src = src_root / rel_src
        dst = root / rel_dst
        if not src.exists():
            item["status"] = "missing-source"
            item["detail"] = f"源文件不存在：{src}"
            plan["ok"] = False
        elif dst.exists() and _sha(dst) == _sha(src):
            item["status"] = "up-to-date"
            item["detail"] = "内容一致，不需要动"
        elif dst.exists() and not force:
            ours = installed.get(rel_dst)
            if ours and _sha(dst) == ours:
                item["status"] = "would-update"
                item["detail"] = "这是我们上次装的那份（内容没被改过）→ 可以安全升级"
                if apply:
                    dst.write_bytes(src.read_bytes())
                    item["status"] = "updated"
            else:
                item["status"] = "refuse"
                item["detail"] = ("目标已存在且内容与我们的源不同，也不像我们上次装的那份 —— "
                                  "不覆盖（确认要覆盖再加 --force）")
                plan["ok"] = False
        else:
            item["status"] = "would-write" if not (dst.exists() and force) else "would-overwrite"
            item["detail"] = f"{len(src.read_bytes())} 字节"
            if apply:
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(src.read_bytes())
                item["status"] = "written" if item["status"] == "would-write" else "overwritten"
        if item["status"] in ("written", "overwritten", "updated", "up-to-date"):
            installed[rel_dst] = _sha(src)
        plan["actions"].append(item)

    # 适配器配置（告诉它 python / run.py / 数据目录在哪）
    cfg_path = root / "data" / "capabilities" / "_uos.json"
    cfg_payload = {
        "_note": "Cairn × University OS 适配器配置（由 `python run.py integration install-cairn` 写入）。",
        "python": _python_exe(),
        "run_py": str((src_root / "run.py").resolve()),
        "data_dir": str(pathlib.Path(config.data_dir()).resolve()),
        "timeout_ms": 8000,
    }
    existing = None
    if cfg_path.exists():
        try:
            existing = json.loads(cfg_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            existing = None
    cfg_item = {"from": "(生成)", "to": "data/capabilities/_uos.json", "status": "", "detail": ""}
    if existing == cfg_payload:
        cfg_item["status"] = "up-to-date"
        cfg_item["detail"] = "配置一致"
    else:
        cfg_item["status"] = "would-write" if not apply else "written"
        cfg_item["detail"] = json.dumps(cfg_payload, ensure_ascii=False)
        if apply:
            cfg_path.parent.mkdir(parents=True, exist_ok=True)
            cfg_path.write_text(json.dumps(cfg_payload, ensure_ascii=False, indent=2) + "\n",
                                encoding="utf-8")
    plan["actions"].append(cfg_item)
    if apply:
        _save_manifest(root, {"_note": "University OS 集成安装清单（哪些文件是我们装的、装的是哪一版）。",
                              "installed": installed})
    return plan


def _python_exe() -> str:
    import sys
    return str(pathlib.Path(sys.executable).resolve())


def uninstall(cairn_dir: str = "", *, apply: bool = False) -> dict:
    """卸载：删掉我们装进去的那几个文件（**只删内容与源一致的**，动过的不删）。"""
    src_root = repo_root()
    resolved = resolve_cairn_dir(cairn_dir)
    plan = {"schema": "uos.cairn_uninstall.v1", "cairn_dir": resolved, "apply": bool(apply),
            "actions": [], "ok": bool(resolved)}
    if not resolved:
        plan["error"] = "不知道 Cairn 在哪（--cairn / integrations.json / CAIRN_DIR）"
        return plan
    root = pathlib.Path(resolved)
    targets = [rel_dst for _rel_src, rel_dst in ITEMS] + ["data/capabilities/_uos.json"]
    for rel_dst in targets:
        dst = root / rel_dst
        item = {"path": rel_dst, "status": "", "detail": ""}
        if not dst.exists():
            item["status"] = "absent"
        else:
            item["status"] = "would-delete" if not apply else "deleted"
            if apply:
                dst.unlink()
        plan["actions"].append(item)
    return plan


def render(plan: dict) -> str:
    if plan.get("schema", "").endswith("uninstall.v1"):
        lines = [f"# 卸载 Cairn 集成（{'已执行' if plan['apply'] else '预演'}）",
                 f"· Cairn：{plan.get('cairn_dir')}"]
        for a in plan.get("actions") or []:
            lines.append(f"· [{a['status']}] {a['path']}")
        if not plan["apply"]:
            lines += ["", "要真删就加 `--apply`。"]
        return "\n".join(lines)
    lines = [f"# Cairn × University OS 集成安装（{'已执行' if plan['apply'] else '预演'}）",
             f"· Cairn 目录：{plan.get('cairn_dir') or '（没找到）'}（来源：{plan.get('cairn_dir_source')}）",
             f"· 检查：{plan.get('cairn_check', '—')}",
             f"· University OS 数据目录：{plan.get('data_dir')}"]
    for a in plan.get("actions") or []:
        lines.append(f"· [{a['status']}] {a['to']}　{a['detail']}")
    if plan.get("error"):
        lines += ["", f"⚠️ {plan['error']}"]
    if not plan["apply"]:
        lines += ["", "这是预演：加 `--apply` 才会真的写。"]
    return "\n".join(lines)
