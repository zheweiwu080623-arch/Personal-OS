"""命名规则 —— 与 Cairn 的 `lib/naming.mjs` **同一套口径**（同一句模板、同一套清理规则）。

为什么在 Python 侧再实现一遍：这个插件要在没有 Node 的情况下也能跑。
为了不产生"两个真相"，模板串、学期代号、开学日、周数上限**全部来自个人数据里的规则文件**，
代码里只留默认值与语义 —— 想让两边一致，只需要把同一个模板串写进两处。

默认模板：`{学期}_{课程号}_Week{周次}_{原名}`  → `FA26_MATH1860J_Week5_lec_1.pdf`
"""
from __future__ import annotations

import datetime as dt
import os
import re

DEFAULT_TEMPLATE = "{学期}_{课程号}_Week{周次}_{原名}"

COURSE_CODE_RE = re.compile(r"([A-Za-z]{2,6}\d{3,5}[A-Za-z]?)")
VAR_RE = re.compile(r"\{([^{}]*)\}")


def sanitize_file_base(text: str) -> str:
    """Windows 上不能进文件名的字符 + 结尾的点/空格。"""
    s = re.sub(r'[\\/:*?"<>|\r\n\t]', "_", str(text if text is not None else ""))
    s = re.sub(r"\s+", " ", s).strip()
    return re.sub(r"[. ]+$", "", s)


def extract_course_code(text: str, *, college_code: str = "学院文件",
                        college_hints=("undergraduate", "学院", "教务处")) -> str:
    m = COURSE_CODE_RE.search(str(text or ""))
    if m:
        return m.group(1).upper()
    low = str(text or "").lower()
    if any(h in low for h in college_hints):
        return college_code
    return ""


def course_code_variants(code: str) -> list[str]:
    """MATH1860J → ['math1860j','math1860','math186']（含用户常用的简写，与 Cairn 一致）。"""
    c = str(code or "").upper()
    m = re.match(r"^([A-Z]{2,6})(\d{3,5})([A-Z]?)$", c)
    if not m:
        return [c.lower()] if c and c != "学院文件" else []
    letters, digits = m.group(1), m.group(2)
    out = {c.lower(), (letters + digits).lower()}
    if len(digits) >= 4:
        out.add((letters + digits[:3]).lower())
    if len(digits) == 5:
        out.add((letters + digits[:4]).lower())
    return sorted(out)


def clean_stem(stem: str, code: str = "", *, semester_tag: str = "FA26",
               college_code: str = "学院文件") -> str:
    """去掉重复的课程号 / 学期标记 / 我们自己加过的 Week 段 —— 反复处理不会滚雪球。"""
    s = str(stem or "")
    s = re.sub(rf"^(?:\s*{re.escape(semester_tag)}[\s_-]*)+", "", s, flags=re.I)
    s = re.sub(rf"^(?:{re.escape(college_code)}[\s_-]*)+", "", s)
    s = re.sub(r"[\s_-]*Week\d+(?![0-9])", " ", s, flags=re.I)
    c = extract_course_code(code or "", college_code=college_code)
    if c and c != college_code:
        s = re.sub(rf"^(?:\s*{re.escape(c)}[\s_-]*)+", "", s, flags=re.I)
        for v in course_code_variants(c):
            s = re.sub(rf"[\s_-]*{re.escape(v)}(?![0-9a-z])", " ", s, flags=re.I)
    s = re.sub(rf"(^|[\s_\-(\[])({re.escape(semester_tag)}|26FA)(?=[\s_\-)\]]|$)", r"\1", s,
               flags=re.I)
    s = re.sub(r"\s{2,}", " ", s)
    s = re.sub(r"_{2,}", "_", s)
    s = re.sub(r"^[\s_\-]+|[\s_\-]+$", "", s)
    s = re.sub(r"^\.+|\.+$", "", s)
    return s or "未命名"


def to_date(value):
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        try:
            return dt.datetime.fromtimestamp(float(value)).date()
        except (OSError, OverflowError, ValueError):
            return None
    s = str(value).strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        try:
            return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    if re.match(r"^\d{8}$", s):
        try:
            return dt.date(int(s[:4]), int(s[4:6]), int(s[6:8]))
        except ValueError:
            return None
    if re.match(r"^\d{4}/\d{2}/\d{2}", s):
        y, mo, d = s[:10].split("/")
        try:
            return dt.date(int(y), int(mo), int(d))
        except ValueError:
            return None
    return None


def semester_week(date_like, *, start: str = "2026-09-14", weeks: int = 14):
    """这是本学期的第几周（与 Cairn 同口径；认不出日期返回 None → 不加 Week 段）。"""
    d, s = to_date(date_like), to_date(start)
    if d is None or s is None:
        return None
    n = (d - s).days // 7 + 1
    if n < 1:
        return 1
    return min(n, int(weeks or 14))


def date_tag(date_like) -> str:
    d = to_date(date_like)
    return d.strftime("%Y%m%d") if d else ""


def render_template(template: str, variables: dict) -> str:
    """把模板拼成名字。规则与 Cairn 一致：

    * 模板按分隔符（`_ - 空格`）切段；**一段里的变量全是空值 → 整段连同分隔符一起不要**
      （所以"没有周次"时 `Week{周次}` 整段消失，而不是留下孤零零的 `Week`）；
    * 没有变量的段原样保留；段与段之间用**用户自己写的**那个分隔符拼回去。
    """
    tpl = str(template or "").strip() or DEFAULT_TEMPLATE
    table = {k: ("" if v is None else str(v)) for k, v in (variables or {}).items()}
    parts = re.split(r"([\s_\-]+)", tpl)
    segs, seps = [], [""]
    for part in parts:
        if part == "":
            continue
        if re.fullmatch(r"[\s_\-]+", part):
            seps[len(segs)] = part
        else:
            segs.append(part)
    out: list[str] = []
    for i, seg in enumerate(segs):
        keys = VAR_RE.findall(seg)
        if keys and all(not table.get(k, "") for k in keys):
            continue
        if out:
            out.append(seps[i] or "")
        out.append(VAR_RE.sub(lambda m: table.get(m.group(1), ""), seg))
    return sanitize_file_base("".join(out))


def build_file_name(*, original: str, course_code: str = "", course: str = "",
                    date_like=None, template: str = DEFAULT_TEMPLATE,
                    semester_tag: str = "FA26", weeks: int = 14,
                    semester_start: str = "2026-09-14", college_code: str = "学院文件",
                    seq=None) -> str:
    """按模板生成规范文件名（不含目录）。认不出课程号时按"学院文件"处理。"""
    raw = os.path.basename(str(original or ""))
    suffix = os.path.splitext(raw)[1]
    stem_raw = raw[: len(raw) - len(suffix)] if suffix else raw
    code = extract_course_code(course_code or raw, college_code=college_code) or college_code
    stem = clean_stem(stem_raw, code, semester_tag=semester_tag, college_code=college_code)
    week = None if code == college_code else semester_week(date_like, start=semester_start,
                                                          weeks=weeks)
    variables = {
        "学期": semester_tag,
        "课程号": code,
        "课程名": (clean_stem(course, code, semester_tag=semester_tag, college_code=college_code)
                   if course else ""),
        "周次": "" if week is None else str(week),
        "原名": stem,
        "日期": date_tag(date_like),
        "类型": suffix.lstrip("."),
        "序号": "" if seq in (None, "") else f"{int(seq):02d}",
    }
    return (render_template(template, variables) or stem) + suffix


def is_canonical(filename: str, *, semester_tag: str = "FA26", college_code: str = "学院文件") -> bool:
    """名字是否已经是规范形式（`FA26_<课程号>_[Week<n>_]<原名>`）。"""
    name = str(filename or "")
    if re.match(rf"^{re.escape(semester_tag)}_[A-Za-z]{{2,6}}\d{{3,5}}[A-Za-z]?_", name):
        return True
    return name.startswith(f"{semester_tag}_{college_code}_")

