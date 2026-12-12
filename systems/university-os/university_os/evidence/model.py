"""Evidence Model —— 一条"现实世界里发生了什么"的记录。

为什么要有它：状态**不该**被"某人说完成了"或"文件被改过"直接驱动。
证据是一条**中立的观察**；它能不能影响状态，要另外经过完成判据（completion.py）。

字段与构建指令 §2 一致：
    id / source / source_type / timestamp / subject / event / data / confidence /
    status / related_task / related_project / related_goal / provenance
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field

from ..store import now_iso, uid

# ---- 来源类型（构建指令 §2 的十个） ----
SOURCE_TYPES = (
    "USER",         # 用户自己说的 / 手填的
    "AGENT",        # 本系统或其它 agent 的动作
    "FILESYSTEM",   # 文件系统
    "GIT",          # 本地 Git 仓库
    "GITHUB",       # 远端仓库 / release / PR
    "EMAIL",        # 邮件（只读注册过的范围）
    "CALENDAR",     # 日历
    "BROWSER",      # 浏览器（**本阶段不接**，只保留类型位）
    "DEVICE",       # 设备（平板 / 手机 / 另一台电脑）
    "EXTERNAL_API", # 其它外部服务
)

# ---- 置信度（构建指令 §3 的五档） ----
CONFIRMED = "CONFIRMED"
HIGH = "HIGH"
MEDIUM = "MEDIUM"
LOW = "LOW"
CONFLICTED = "CONFLICTED"
CONFIDENCE_LEVELS = (CONFIRMED, HIGH, MEDIUM, LOW, CONFLICTED)

# 排序用（CONFLICTED 不参与比较，单独处理）
_RANK = {CONFIRMED: 4, HIGH: 3, MEDIUM: 2, LOW: 1}

# ---- 证据自身的状态（与"置信度"是两件事） ----
ACTIVE = "ACTIVE"            # 有效
SUPERSEDED = "SUPERSEDED"    # 被同源同主题的更新观察取代
STALE = "STALE"              # 太旧，不再作为判断依据（保留记录，不删）
REJECTED = "REJECTED"        # 被人明确否掉
EVIDENCE_STATUS = (ACTIVE, SUPERSEDED, STALE, REJECTED)

# ---- 事件族：用来判断"这条证据是在说好话还是坏话" ----
# +1 = 支持完成，-1 = 反对/回退，0 = 中性（只是"发生了什么"）
EVENT_FAMILIES = {
    # 支持
    "task_completed": +1,
    "user_confirmed_done": +1,
    "commit_created": +1,
    "release_published": +1,
    "file_exists": +1,
    "file_filed": +1,
    "tests_passed": +1,
    "sections_present": +1,
    "pull_request_merged": +1,
    "branch_merged": +1,
    "release_created": +1,
    "application_accepted": +1,
    "note_created": +1,          # 设备侧：一份笔记被创建（是"做了事"，但不是完成判据的万能钥匙）
    "task_checked": +1,          # 设备侧：某台设备说这个任务完成了
    # 反对
    "task_reopened": -1,
    "user_says_not_done": -1,
    "tests_failed": -1,
    "file_missing": -1,
    "commit_reverted": -1,
    "release_deleted": -1,
    "test_failed": -1,
    "task_unchecked": -1,        # 设备侧：某台设备说这个任务还没完成（与 task_checked 冲突）
    # 中性（"发生了一件事"，需要判据才知道算不算数）
    "file_modified": 0,
    "file_moved": 0,
    "working_tree_dirty": 0,
    "email_received": 0,
    "message_received": 0,
    "calendar_event": 0,
    "agent_action": 0,
    "execution_receipt": 0,   # 执行方回执：说明"执行过"，能不能算完成要由判据决定
    "device_seen": 0,
    "device_offline": 0,
    "source_unavailable": 0,
    "permission_denied": 0,
    "tag_created": 0,
    "professor_replied": 0,
    "deadline_changed": 0,
    "dir_snapshot": 0,
    "document_modified": 0,
    "artifact_imported": 0,
    "task_state": 0,
    "event_created": 0,
    "remote_result": 0,
    "note": 0,
    "canvas_assignment_seen": 0,
    "canvas_assignment_changed": 0,
    "canvas_submission_changed": 0,
}
DEFAULT_FAMILY = 0


def event_family(event: str) -> int:
    return EVENT_FAMILIES.get(str(event or ""), DEFAULT_FAMILY)


# ---- 默认置信度策略（构建指令 §3 的例子直接落在这张表里） ----
def default_confidence(source_type: str, event: str) -> str:
    """来源 + 事件 → 默认置信度。**保守**：拿不准就给低的。"""
    st = str(source_type or "").upper()
    ev = str(event or "")
    if st == "USER":
        return CONFIRMED                       # 用户明确说的事，最高
    if st == "GITHUB":
        return HIGH if ev in ("release_published", "release_created", "commit_created",
                              "pull_request_merged", "branch_merged",
                              "release_deleted") else MEDIUM
    if st == "GIT":
        return HIGH if ev in ("commit_created", "commit_reverted") else MEDIUM
    if st == "CALENDAR":
        return HIGH                            # 日历是排期的权威来源
    if st == "FILESYSTEM":
        return MEDIUM if ev in ("file_exists", "file_filed", "file_missing",
                                "sections_present", "tests_passed", "test_failed") else LOW
    if st == "DEVICE":
        if ev in ("device_seen", "device_offline"):
            return HIGH
        if ev in ("note_created", "task_checked", "task_unchecked", "document_modified",
                  "event_created"):
            return MEDIUM               # 设备自己报的本地事件：可信但不是最高
        return LOW
    if st == "EMAIL":
        if ev == "application_accepted":
            return HIGH                     # 正式的录用/通过信，比"收到一封邮件"强得多
        return MEDIUM if ev in ("email_received", "professor_replied",
                                "deadline_changed") else LOW
    if st == "AGENT":
        # agent 自己的判断/动作，永远是低置信度 —— 这正是"机器不该给自己发奖状"
        return LOW
    if st == "EXTERNAL_API":
        return MEDIUM
    if st == "BROWSER":
        return LOW
    return LOW


def confidence_at_least(level: str, floor: str) -> bool:
    """level >= floor ？CONFLICTED 一律算不满足（不能拿冲突当依据）。"""
    if level == CONFLICTED or floor == CONFLICTED:
        return level == floor == CONFLICTED
    return _RANK.get(level, 0) >= _RANK.get(floor, 0)


@dataclass
class Evidence:
    source: str                      # 注册过的来源 id，例如 "git:cairn"
    source_type: str                 # SOURCE_TYPES 之一
    subject: str                     # 这条证据"关于什么"
    event: str                       # 发生了什么
    data: dict = field(default_factory=dict)
    timestamp: str = ""              # **来源侧**的时间（ISO8601）
    confidence: str = ""             # 留空 → 按 default_confidence 推导
    status: str = ACTIVE
    related_task: str = ""
    related_project: str = ""
    related_goal: str = ""
    provenance: dict = field(default_factory=dict)
    id: str = ""
    created_at: str = ""             # 进入本系统的时间

    def finalize(self) -> "Evidence":
        st = str(self.source_type or "").upper()
        if st not in SOURCE_TYPES:
            raise ValueError(f"未知 source_type：{self.source_type}（允许：{', '.join(SOURCE_TYPES)}）")
        self.source_type = st
        if not str(self.subject or "").strip():
            raise ValueError("evidence 必须说明 subject（这条证据是关于什么的）")
        if not str(self.event or "").strip():
            raise ValueError("evidence 必须说明 event（发生了什么）")
        if not self.confidence:
            self.confidence = default_confidence(st, self.event)
        if self.confidence not in CONFIDENCE_LEVELS:
            raise ValueError(f"未知置信度：{self.confidence}")
        if self.status not in EVIDENCE_STATUS:
            raise ValueError(f"未知证据状态：{self.status}")
        self.id = self.id or uid("ev")
        observed = now_iso()
        self.created_at = self.created_at or observed
        self.timestamp = self.timestamp or observed
        self.provenance = dict(self.provenance or {})
        self.provenance.setdefault("observed_at", observed)
        self.provenance.setdefault("source", self.source)
        return self

    # ---- 去重 / 冲突用 ----
    @property
    def dedup_key(self) -> str:
        """同一来源、同一主题、同一事件、同一 token → 同一条证据。

        token 由适配器给（commit sha / message-id / 文件 path+mtime+size）；
        没给就退化成"对 data 里稳定的那部分做哈希"。
        """
        token = self.provenance.get("token")
        if not token:
            stable = {k: v for k, v in sorted((self.data or {}).items())
                      if k not in ("observed_at", "mtime_iso", "scanned_at")}
            token = hashlib.sha256(
                json.dumps(stable, ensure_ascii=False, sort_keys=True).encode("utf-8")
            ).hexdigest()[:16]
        return f"{self.source}|{self.subject}|{self.event}|{token}"

    @property
    def family(self) -> int:
        return event_family(self.event)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict) -> "Evidence":
        known = {f for f in cls.__dataclass_fields__}          # noqa: SLF001
        return cls(**{k: v for k, v in (raw or {}).items() if k in known})

