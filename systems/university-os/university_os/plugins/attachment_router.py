"""插件：附件自动归档（按文件名放进对应文件夹）。

解决的问题：平板/手机把邮件附件发给中转邮箱（或通过数据线回传），附件落到本机某个
收件目录里，然后**按名称**自动放进它该去的文件夹 —— 不用再手动一个个拖。

数据从哪来（两条路，都走同一个引擎）：
  * Pigeon 邮件通道：`[PIGEON_SOURCE_ROOT]\\workspace\\inbox_files\\<YYYYMMDD>\\<uid>_<原名>`
    （Pigeon 已经在做这一步，本插件只负责"按名字归位"）
  * 数据线（平板）：平板把附件存到固定目录 → ADB 拉回 `平板回传\\mail-inbox\\`

三条安全底线：
  1. **只往"允许的根目录"里放**（`allowed_roots` 之外一律拒绝）——防止规则写错把文件扔到系统目录；
  2. **不覆盖、不删除**：同名先比内容哈希，一样就跳过；不一样就加 ` (2)`；默认只复制；
  3. **拿不准就不动**：没匹配到规则的文件进 `pending`，等人一句话，绝不猜。

"自动"的含义：**在规则预授权范围内自动**。规则里写清了目标目录 = 你事先同意了。
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import pathlib
import re
import shutil

from .. import config
from ..store import JsonlLog, now_iso, uid

NAME = "attachment-router"

# 课程代码：MATH1860J / ENGR1010J / STAT1000J / CS101 …
# 前后用 lookaround 而不是 \b：文件名里常见 `xx_STAT1000J` 这种写法，而下划线是
# "词字符"，用 \b 会在下划线后面判不出边界（这个坑测试里踩到过）。
COURSE_CODE_RE = re.compile(
    r"(?<![A-Za-z0-9])([A-Za-z]{2,5})[\s_-]?(\d{3,4})[\s_-]?([A-Za-z]?)(?![A-Za-z0-9])")

# 默认规则里直接复用同一个模式字符串（避免两处各写一遍、日后跑偏）
COURSE_CODE_PATTERN = COURSE_CODE_RE.pattern

# Pigeon 落盘时的前缀：<uid>_<原名>；uid 是纯数字
UID_PREFIX_RE = re.compile(r"^\d{6,}_")

# 我们自己加过的学期 / Week 段（改名要幂等，不能滚雪球）
SELF_PREFIX_RE = re.compile(r"^(?:\s*FA\d{2}[\s_-]*)+", re.I)
SELF_WEEK_RE = re.compile(r"(?:^|[\s_-]*)Week\s*\d+(?=[\s_-]|$)", re.I)
# 文件里本来就带着的学期标记：FA26 / 26FA（两种写法都有人用）
SEMESTER_MARK_RE = re.compile(r"(?<![A-Za-z0-9])(?:FA|SP|SU)\d{2}(?![A-Za-z0-9])"
                              r"|(?<![A-Za-z0-9])\d{2}(?:FA|SP|SU)(?![A-Za-z0-9])", re.I)

# 关键词 → 目标子目录（可在规则文件里覆盖）
DEFAULT_SUBDIRS = {
    "作业": ["assignment", "homework", "hw", "作业", "problem set", "ps"],
    "讲义": ["lecture", "lec", "slide", "讲义", "课件", "handout"],
    "考试": ["quiz", "exam", "midterm", "final", "考试", "测验", "试卷"],
    "大纲": ["syllabus", "outline", "大纲", "教学大纲"],
    "实验": ["lab", "实验", "report"],
}


def _sha256(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def original_name(filename: str) -> str:
    """把 Pigeon 加的 `<uid>_` 前缀去掉，还原对方发来的原名。"""
    return UID_PREFIX_RE.sub("", str(filename or ""))


def course_code(text: str) -> str:
    """从文件名里认课程代码，返回规范化形式（如 `MATH1860J`）。"""
    m = COURSE_CODE_RE.search(str(text or ""))
    if not m:
        return ""
    return (m.group(1) + m.group(2) + m.group(3)).upper()


def semester_week(when: dt.date, *, start: dt.date, max_weeks: int = 20) -> int:
    """第几周：以开学日（默认 FA26 = 2026-09-14，第 1 周）为基准。"""
    days = (when - start).days
    if days < 0:
        return 1
    return max(1, min(max_weeks, days // 7 + 1))


def clean_stem(stem: str, code: str = "") -> str:
    """清掉我们自己加过的前缀 / Week 段，反复归档也不会越改越长。"""
    s = SELF_PREFIX_RE.sub("", str(stem or ""))
    s = SELF_WEEK_RE.sub("", s)
    s = SEMESTER_MARK_RE.sub(" ", s)
    if code:
        s = re.sub(re.escape(code), "", s, flags=re.I)
    s = re.sub(r"[\s_-]{2,}", " ", s).strip(" _-.")
    return s or "untitled"


def build_filename(template: str, *, semester: str, code: str, week: int, stem: str,
                   ext: str) -> str:
    """按模板拼目标文件名。默认就是他们的老规矩：FA26_<课程代码>_Week<n>_<原名>。"""
    out = (template or "{semester}_{course}_Week{week}_{stem}{ext}").format(
        semester=semester, course=code or "UNKNOWN", week=week, stem=stem, ext=ext)
    return re.sub(r'[<>:"/\\|?*]', "_", out)      # 文件系统不允许的字符


def _unique_target(folder: pathlib.Path, name: str, *, sha: str) -> tuple[pathlib.Path, str]:
    """不覆盖：内容相同 → 视为已归档；不同 → 加 ` (2)`。"""
    candidate = folder / name
    if not candidate.exists():
        return candidate, "new"
    try:
        if _sha256(candidate) == sha:
            return candidate, "same-content"
    except OSError:
        pass
    stem, dot, ext = name.rpartition(".")
    base, suffix = (stem, "." + ext) if dot else (name, "")
    n = 2
    while True:
        alt = folder / f"{base} ({n}){suffix}"
        if not alt.exists():
            return alt, "renamed"
        n += 1


class AttachmentRouter:
    def __init__(self, data_dir=None, *, audit=None, evidence=None):
        base = pathlib.Path(data_dir) if data_dir else config.data_dir()
        self.dir = base / "attachments"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.rules_path = self.dir / "rules.json"
        self.ledger = JsonlLog(self.dir / "ledger.jsonl")
        self.pending_log = JsonlLog(self.dir / "pending.jsonl")
        self.audit = audit
        self.evidence = evidence

    # ---------------------------------------------------------------- 规则
    def load_rules(self) -> dict:
        if not self.rules_path.exists():
            return self.default_rules()
        try:
            data = json.loads(self.rules_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return self.default_rules()
        data.setdefault("rules", [])
        data.setdefault("sources", [])
        data.setdefault("allowed_roots", [])
        return data

    def save_rules(self, data: dict) -> dict:
        self.rules_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                                   encoding="utf-8")
        return data

    def default_rules(self) -> dict:
        """默认规则：只覆盖"本机真实存在的那几个目的地"，语义窄、可读。"""
        home = pathlib.Path.home()
        inbox = home / "pigeon" / "workspace" / "inbox_files" if (home / "pigeon").exists() \
            else home / "pigeon-inbox_files"
        return {
            "_readme": ("附件归档规则。match.pattern 是正则（对**原名**匹配）；"
                        "target 必须在 allowed_roots 里。"),
            "semester_tag": "FA26",
            "semester_start": "2026-09-14",
            "filename_template": "{semester}_{course}_Week{week}_{stem}{ext}",
            "sources": [
                {"path": str(inbox), "note": "Pigeon 邮件附件（按日期子目录）"},
                {"path": str(home / "Documents" / "平板回传" / "mail-inbox"),
                 "note": "数据线回传的邮件附件"},
            ],
            "allowed_roots": [
                str(home / "Desktop" / "FA26课程资料"),
                str(home / "Desktop" / "学习资源_CS与托福"),
            ],
            "rules": [
                {"id": "fa26-course", "enabled": True, "priority": 50,
                 "pattern": COURSE_CODE_PATTERN,
                 "target": str(home / "Desktop" / "FA26课程资料" / "{course}"),
                 "subdir_by_keyword": True,
                 "note": "带课程代码 → 放进该课程目录（作业/讲义/考试/大纲 自动分文件夹）"},
            ],
        }

    def init_rules(self, *, overwrite: bool = False) -> pathlib.Path:
        if self.rules_path.exists() and not overwrite:
            return self.rules_path
        self.save_rules(self.default_rules())
        return self.rules_path

    # ---------------------------------------------------------------- 扫描
    def scan(self, source_override: str | pathlib.Path | None = None,
             limit: int = 0) -> list[dict]:
        rules = self.load_rules()
        sources = [source_override] if source_override else [s.get("path") for s in rules["sources"]]
        out: list[dict] = []
        for src in sources:
            if not src:
                continue
            root = pathlib.Path(str(src)).expanduser()
            if not root.exists():
                continue
            for path in sorted(root.rglob("*")):
                if not path.is_file() or path.name.startswith("."):
                    continue
                out.append({"path": path, "source": str(root)})
                if limit and len(out) >= limit:
                    return out
        return out

    # ---------------------------------------------------------------- 决定
    def decide(self, path: pathlib.Path, rules: dict | None = None,
               *, when: dt.date | None = None) -> dict:
        """一个文件 → 去哪（或"拿不准"）。**只算，不动盘。**"""
        rules = rules or self.load_rules()
        name = original_name(path.name)
        ext = path.suffix.lower()
        matched = []
        for rule in sorted(rules.get("rules") or [], key=lambda r: -(r.get("priority") or 0)):
            if not rule.get("enabled", True):
                continue
            exts = [str(e).lower() for e in (rule.get("extensions") or [])]
            if exts and ext not in exts:
                continue
            try:
                if not re.search(str(rule.get("pattern") or ""), name):
                    continue
            except re.error:
                continue
            matched.append(rule)
        if not matched:
            return {"status": "unmatched", "source_name": name, "reason": "没有规则匹配这个文件名"}
        rule = matched[0]
        code = course_code(name)
        if not code:
            return {"status": "unmatched", "source_name": name, "rule": rule["id"],
                    "reason": "规则匹配上了，但文件名里认不出课程代码"}
        day = when or _date_of(path)
        week = semester_week(day, start=_parse_day(rules.get("semester_start"), "2026-09-14"))
        folder = str(rule.get("target") or "").format(course=code,
                                                      semester=rules.get("semester_tag") or "")
        sub = _subdir_for(name, rules) if rule.get("subdir_by_keyword", True) else ""
        if sub:
            folder = str(pathlib.Path(folder) / sub)
        # stem 要从**还原后的原名**取，否则会把 Pigeon 加的 <uid>_ 也写进目标文件名
        target_name = build_filename(
            rules.get("filename_template") or "",
            semester=rules.get("semester_tag") or "", code=code, week=week,
            stem=clean_stem(pathlib.Path(name).stem, code), ext=path.suffix)
        allowed, why = _within_allowed(folder, rules.get("allowed_roots") or [])
        return {"status": "ok" if allowed else "refused",
                "rule": rule["id"], "source_name": name, "course": code, "week": week,
                "folder": folder, "target_name": target_name,
                "mode": rule.get("mode") or "copy", "subdir": sub, "date": day.isoformat(),
                "reason": "" if allowed else why}

    # ---------------------------------------------------------------- 执行
    def run(self, *, apply: bool = False, source: str | pathlib.Path | None = None,
            limit: int = 0, emit_evidence: bool = False) -> dict:
        rules = self.load_rules()
        files = self.scan(source, limit=limit)
        plan, filed, pending, refused, duplicates = [], [], [], [], []
        for item in files:
            path: pathlib.Path = item["path"]
            decision = self.decide(path, rules)
            decision["path"] = str(path)
            plan.append(decision)
            if decision["status"] == "unmatched":
                pending.append(decision)
                if apply:
                    self.pending_log.append({"at": now_iso(), "id": uid("pend"), "path": str(path),
                                             "source_name": decision["source_name"],
                                             "reason": decision.get("reason")})
                continue
            if decision["status"] == "refused":
                refused.append(decision)
                self._audit(decision, path, ok=False, note=decision.get("reason", ""))
                if apply:
                    self.pending_log.append({"at": now_iso(), "id": uid("pend"), "path": str(path),
                                             "source_name": decision["source_name"],
                                             "reason": "目标目录越界：" + decision.get("reason", "")})
                continue
            if not apply:
                continue
            sha = _sha256(path)
            folder = pathlib.Path(decision["folder"])
            folder.mkdir(parents=True, exist_ok=True)
            target, how = _unique_target(folder, decision["target_name"], sha=sha)
            if how == "same-content":
                duplicates.append({**decision, "dest": str(target)})
                self.ledger.append({"at": now_iso(), "action": "skip-same-content", "src": str(path),
                                    "dest": str(target), "sha256": sha, "rule": decision["rule"]})
                continue
            if decision["mode"] == "move":
                shutil.move(str(path), str(target))
            else:
                shutil.copy2(str(path), str(target))
            self.ledger.append({"at": now_iso(), "action": "filed", "mode": decision["mode"],
                                "src": str(path), "dest": str(target), "sha256": sha,
                                "rule": decision["rule"], "renamed": how == "renamed",
                                "week": decision["week"], "course": decision["course"]})
            filed.append({**decision, "dest": str(target), "renamed": how == "renamed"})
            self._audit(decision, path, ok=True, note=str(target))
            if emit_evidence and self.evidence is not None:
                from ..evidence.model import Evidence
                self.evidence.add(Evidence(
                    source="attachment-router", source_type="FILESYSTEM",
                    subject=str(target), event="file_exists",
                    data={"path": str(target), "size": target.stat().st_size,
                          "course": decision["course"], "week": decision["week"]},
                    timestamp=now_iso(),
                    provenance={"adapter": NAME, "token": sha, "rule": decision["rule"]}),
                    record_event=True)
        return {"applied": bool(apply), "scanned": len(files), "plan": plan,
                "filed": filed, "pending": pending, "refused": refused, "duplicates": duplicates,
                "totals": {"scanned": len(files), "filed": len(filed), "pending": len(pending),
                           "refused": len(refused), "duplicate": len(duplicates)}}

    def resolve(self, pending_id: str, *, target_dir: str, name: str = "") -> dict:
        """把一条"拿不准"的记录放进人指定的目录（人给的那句话就是授权）。"""
        items = [r for r in self.pending_log.tail(10 ** 6) if r.get("id") == pending_id]
        if not items:
            return {"ok": False, "error": f"没有这条待确认记录：{pending_id}"}
        src = pathlib.Path(items[-1]["path"])
        if not src.exists():
            return {"ok": False, "error": f"原文件不在了：{src}"}
        rules = self.load_rules()
        allowed, why = _within_allowed(target_dir, rules.get("allowed_roots") or [])
        if not allowed:
            return {"ok": False, "error": why}
        folder = pathlib.Path(target_dir)
        folder.mkdir(parents=True, exist_ok=True)
        target, how = _unique_target(folder, name or original_name(src.name), sha=_sha256(src))
        if how == "same-content":
            return {"ok": True, "skipped": "内容相同的文件已经在目标里", "dest": str(target)}
        shutil.copy2(str(src), str(target))
        self.ledger.append({"at": now_iso(), "action": "filed-by-hand", "src": str(src),
                            "dest": str(target), "pending_id": pending_id})
        return {"ok": True, "dest": str(target), "renamed": how == "renamed"}

    # ---------------------------------------------------------------- 查询 / 辅助
    def pending(self) -> list[dict]:
        """待确认：同一条路径只显示最新一次。"""
        latest: dict[str, dict] = {}
        for rec in self.pending_log.tail(10 ** 6):
            latest[rec.get("path", "")] = rec
        return sorted(latest.values(), key=lambda r: r.get("at") or "", reverse=True)

    def ledger_tail(self, n: int = 20) -> list[dict]:
        return self.ledger.tail(n)

    def _audit(self, decision: dict, path: pathlib.Path, *, ok: bool, note: str = "") -> None:
        if self.audit is None:
            return
        self.audit.record(
            agent=f"plugin:{NAME}",
            request=f"归档附件 {decision.get('source_name') or path.name}",
            decision="filed" if ok else "blocked",
            context_used=(f"rule={decision.get('rule')} course={decision.get('course')} "
                          f"week={decision.get('week')}"),
            tool="plugin.attachment-router", tool_input={"src": str(path)},
            tool_output={"dest": note},
            permission=f"YELLOW(规则 {decision.get('rule')} 预授权)", result=note or "no-op")

    def render(self, result: dict) -> str:
        t = result["totals"]
        lines = ["# 附件归档（已执行）" if result["applied"] else "# 附件归档（预演，什么都没动）",
                 "",
                 f"- 扫到 {t['scanned']} 个文件：归位 {t['filed']}、待确认 {t['pending']}、"
                 f"内容重复跳过 {t['duplicate']}、越界拒绝 {t['refused']}"]
        if result["filed"]:
            lines += ["", "## 已归位"]
            lines += [f"- {f['source_name']}  →  {f['dest']}"
                      + ("（同名，加了序号）" if f.get("renamed") else "")
                      for f in result["filed"]]
        if result["duplicates"]:
            lines += ["", "## 已经在目标里（内容一致，跳过）"]
            lines += [f"- {d['source_name']}  →  {d['dest']}" for d in result["duplicates"]]
        if result["pending"]:
            lines += ["", "## 拿不准（**没有动**，等你一句话）"]
            lines += [f"- {p['source_name']}：{p.get('reason')}" for p in result["pending"]]
        if result["refused"]:
            lines += ["", "## 被安全底线挡住"]
            lines += [f"- {r['source_name']}：{r.get('reason')}" for r in result["refused"]]
        if not result["applied"]:
            lines += ["", "要真的执行：`python run.py attach apply`"]
        return "\n".join(lines)


def _date_of(path: pathlib.Path) -> dt.date:
    """文件日期：优先看它所在的 `YYYYMMDD` 目录名（Pigeon 就是这么存的），否则用 mtime。"""
    for parent in (path.parent, path.parent.parent):
        m = re.fullmatch(r"(\d{4})(\d{2})(\d{2})", parent.name or "")
        if m:
            try:
                return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            except ValueError:
                break
    try:
        return dt.datetime.fromtimestamp(path.stat().st_mtime).date()
    except OSError:
        return dt.date.today()


def _parse_day(value, fallback: str) -> dt.date:
    try:
        return dt.date.fromisoformat(str(value or fallback))
    except ValueError:
        return dt.date.fromisoformat(fallback)


def _subdir_for(name: str, rules: dict) -> str:
    mapping = rules.get("subdir_keywords") or DEFAULT_SUBDIRS
    low = str(name).lower()
    for folder, keys in mapping.items():
        if any(str(k).lower() in low for k in keys):
            return folder
    return ""


def _within_allowed(target: str, allowed_roots: list[str]) -> tuple[bool, str]:
    """目标必须在 allowed_roots 之内 —— 这是防"规则写错把文件扔到系统目录"的那道闸。"""
    if not allowed_roots:
        return False, "规则文件里没有 allowed_roots —— 一个都不许写（安全默认）"
    t = pathlib.Path(str(target)).expanduser()
    for root in allowed_roots:
        r = pathlib.Path(str(root)).expanduser()
        try:
            t.resolve().relative_to(r.resolve())
            return True, ""
        except (ValueError, OSError):
            continue
    return False, (f"目标 {t} 不在这几个允许的根里："
                   + "、".join(str(x) for x in allowed_roots))

