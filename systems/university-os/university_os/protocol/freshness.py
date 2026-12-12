"""State Freshness + Sync Policy —— Agent 必须先知道"我手上的信息有多旧"。

构建指令 §4 要的输出：

    State:    fresh
    Git:      synced 10 min ago
    Calendar: synced 2 hours ago
    Cairn:    offline
    Email:    not registered

§5 要的策略：

    SYNC_NEVER        不问外部，只用现有数据
    SYNC_IF_STALE     只在"旧了/从来没拉过"时同步（**默认**）
    SYNC_REQUIRED     必须同步（例如"看看 Pigeon 有没有新任务"）
    SYNC_AFTER_ACTION 动作完成后再同步一次（把结果收回来）

判定用**每个来源自己的时间**（`last_pull`），而不是"状态文件什么时候写的"。
"""
from __future__ import annotations

import datetime as dt

SYNC_NEVER = "SYNC_NEVER"
SYNC_IF_STALE = "SYNC_IF_STALE"
SYNC_REQUIRED = "SYNC_REQUIRED"
SYNC_AFTER_ACTION = "SYNC_AFTER_ACTION"
POLICIES = (SYNC_NEVER, SYNC_IF_STALE, SYNC_REQUIRED, SYNC_AFTER_ACTION)

FRESH = "fresh"
STALE = "stale"
NEVER = "never"
UNKNOWN = "unknown"
# 构建指令 §7 的五个状态 + 两个"如实描述"的补充：
#   fresh / stale / offline / permission_denied / error
#   + never（从没拉过）+ disabled（用户自己关的，不是出错）+ unknown（无法判断）
PERMISSION_DENIED = "permission_denied"
ERROR = "error"
DISABLED = "disabled"

# 每个来源类型"多久算旧"（分钟）。USER 永远不旧（那是"有没有说过"，不是"取数"）。
STALE_AFTER_MIN = {
    "USER": None,
    "AGENT": 24 * 60,
    "FILESYSTEM": 24 * 60,
    "GIT": 24 * 60,
    "GITHUB": 24 * 60,
    "EMAIL": 6 * 60,
    "CALENDAR": 6 * 60,
    "DEVICE": 60,
    "EXTERNAL_API": 24 * 60,
    "BROWSER": 24 * 60,
}
DEFAULT_STALE_AFTER_MIN = 24 * 60


def _age_minutes(iso_ts: str | None) -> float | None:
    if not iso_ts:
        return None
    try:
        then = dt.datetime.fromisoformat(str(iso_ts).replace("Z", "+00:00"))
    except ValueError:
        return None
    if then.tzinfo is None:
        then = then.replace(tzinfo=dt.timezone.utc)
    return round((dt.datetime.now(dt.timezone.utc) - then).total_seconds() / 60.0, 1)


def _phrase(minutes: float | None) -> str:
    if minutes is None:
        return "never"
    if minutes < 1:
        return "just now"
    if minutes < 60:
        return f"synced {int(minutes)} min ago"
    if minutes < 60 * 48:
        return f"synced {int(minutes // 60)} hours ago"
    return f"synced {int(minutes // (60 * 24))} days ago"


def source_freshness(svc, *, source_ids: list[str] | None = None) -> dict:
    """逐个来源：上次拉取多久前、算不算旧、现在可不可用。"""
    rows = []
    registry = getattr(svc, "sources", None)
    devices = getattr(svc, "devices", None)
    records = [r for r in (registry.all() if registry else [])
               if not source_ids or r.get("id") in source_ids]
    last_new: dict[str, str] = {}
    try:
        from ..observations import ObservationStore
        for obs in ObservationStore(getattr(svc, "data_dir", None)).all():
            source = str(obs.get("source") or "")
            observed = str(
                obs.get("last_seen_at")
                or obs.get("last_changed_at")
                or obs.get("observed_at")
                or ""
            )
            if source and observed > str(last_new.get(source) or ""):
                last_new[source] = observed
    except Exception:  # noqa: BLE001 - freshness must remain readable if observations are damaged
        last_new = {}
    for rec in records:
        stype = rec.get("source_type") or "EXTERNAL_API"
        age = _age_minutes(rec.get("last_pull"))
        limit = STALE_AFTER_MIN.get(stype, DEFAULT_STALE_AFTER_MIN)
        last_status = rec.get("last_status") or ""
        device = _source_device(rec)
        offline = bool(device and devices and devices.is_offline(device))
        # 优先级：用户关掉 > 设备离线 > 上次被拒 / 报错 > 从没拉过 > 旧了 > 新鲜
        if not rec.get("enabled"):
            state = DISABLED
        elif offline:
            state = "offline"
        elif last_status == "offline":
            state = "offline"
        elif last_status == "permission_denied":
            state = PERMISSION_DENIED
        elif last_status == "error":
            state = ERROR
        elif last_status == "unavailable":
            state = "unavailable"          # 来源在，但现在够不到（没装 gh / 目录不存在 / 服务没跑）
        elif last_status == STALE:
            state = STALE
        elif last_status == UNKNOWN:
            state = UNKNOWN
        elif limit is None:
            state = FRESH
        elif age is None:
            state = NEVER
        elif age > limit:
            state = STALE
        else:
            state = FRESH
        new_at = last_new.get(str(rec.get("id") or ""), "")
        content_age = _age_minutes(new_at)
        if not rec.get("enabled") or state in (NEVER, UNKNOWN, "unavailable", "offline",
                                                ERROR, PERMISSION_DENIED):
            content_state = "UNKNOWN"
        elif not new_at:
            content_state = "NO_NEW_CONTENT"
        elif limit is not None and content_age is not None and content_age > limit:
            content_state = STALE.upper()
        else:
            content_state = FRESH.upper()
        rows.append({
            "source": rec.get("id"), "source_type": stype,
            "enabled": bool(rec.get("enabled")),
            "last_pull": rec.get("last_pull") or None,
            "last_successful_pull": rec.get("last_success_at")
            or rec.get("last_pull") or None,
            "last_new_content": new_at or None,
            "last_attempt_at": (
                rec.get("last_attempt_at") or None
                if rec.get("enabled") and not offline else None
            ),
            "cursor": rec.get("cursor") or rec.get("last_success_at") or None,
            "age_minutes": age, "phrase": _phrase(age),
            "stale_after_minutes": limit, "freshness": state,
            "transport_status": last_status or "UNKNOWN",
            "content_freshness": content_state,
            "completeness": (
                "UNKNOWN" if state in (NEVER, UNKNOWN, "unavailable", "offline",
                                        DISABLED, ERROR, PERMISSION_DENIED)
                else "BOUNDED_TO_REGISTERED_SCOPE"
            ),
            "device": device, "device_offline": offline,
            "last_result": rec.get("last_result") or "",
            "last_status": last_status,
            "last_error": rec.get("last_error") or "",
        })
    return {"sources": rows,
            "checked_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}


COVERAGE_CATEGORIES = ("canvas", "email", "calendar", "feishu", "devices", "local_files")


def source_coverage(svc) -> dict:
    """Report registered-source coverage without inventing unregistered sources."""
    fresh = source_freshness(svc)["sources"]
    categories = []
    for category in COVERAGE_CATEGORIES:
        registered = [row for row in fresh if _coverage_category(row) == category]
        if not registered:
            categories.append({
                "category": category,
                "registered": False,
                "coverage": "UNREGISTERED",
                "completeness": "UNKNOWN",
                "sources": [],
            })
            continue
        states = {str(row.get("freshness") or "") for row in registered}
        if states and states <= {FRESH}:
            coverage = "COVERED_WITHIN_REGISTERED_SCOPE"
            completeness = "BOUNDED_TO_REGISTERED_SCOPE"
        elif states & {"unavailable", "offline", DISABLED, ERROR, PERMISSION_DENIED,
                       UNKNOWN}:
            coverage = "UNAVAILABLE_OR_PARTIAL"
            completeness = "UNKNOWN"
        else:
            coverage = "STALE_OR_NEVER"
            completeness = "UNKNOWN"
        categories.append({
            "category": category,
            "registered": True,
            "coverage": coverage,
            "completeness": completeness,
            "sources": [{
                key: row.get(key) for key in (
                    "source", "source_type", "enabled", "freshness",
                    "transport_status", "content_freshness", "completeness",
                    "last_successful_pull", "last_new_content", "last_attempt_at",
                )
            } for row in registered],
        })
    return {
        "schema": "uos.source_coverage.v1",
        "checked_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "categories": categories,
        "notes": [
            "UNREGISTERED means no source was inventoried; it does not mean zero content.",
            "BOUNDED_TO_REGISTERED_SCOPE does not prove the external source is exhaustive.",
        ],
    }


def _source_device(rec: dict) -> str:
    scope = rec.get("scope") or {}
    return str(
        rec.get("device")
        or scope.get("device")
        or next(iter(scope.get("devices") or []), "")
        or ""
    )


def _coverage_category(row: dict) -> str:
    source = str(row.get("source") or "").lower()
    source_type = str(row.get("source_type") or "").upper()
    if "canvas" in source:
        return "canvas"
    if "feishu" in source or "lark" in source:
        return "feishu"
    if source_type == "EMAIL":
        return "email"
    if source_type == "CALENDAR":
        return "calendar"
    if source_type == "DEVICE" or source.startswith("device"):
        return "devices"
    if source_type == "FILESYSTEM":
        return "local_files"
    return "other"


def state_freshness(svc) -> dict:
    """§4 要的那张表：状态本身 + 每个来源。"""
    state = svc.state.get()
    state_age = _age_minutes(state.get("updated_at"))
    src = source_freshness(svc)
    stale = [r["source"] for r in src["sources"] if r["freshness"] in (STALE, NEVER)]
    unavailable = [r["source"] for r in src["sources"]
                   if r["freshness"] in ("unavailable", "offline", "disabled")]
    if stale or unavailable:
        overall = STALE
    elif src["sources"]:
        overall = FRESH
    else:
        overall = NEVER
    return {
        "state": overall,
        "last_rebuilt": state.get("updated_at"),
        "state_age_minutes": state_age,
        "state_phrase": _phrase(state_age),
        "evidence_total": (state.get("evidence_summary") or {}).get("total"),
        "events_last": state.get("last_sync"),
        "source_freshness": src["sources"],
        "stale_sources": stale,
        "unavailable_sources": unavailable,
        "checked_at": src["checked_at"],
    }


def render(fr: dict) -> str:
    lines = [f"State:    {fr['state']}",
             f"  last rebuilt: {fr.get('last_rebuilt')}  ({fr.get('state_phrase')})"]
    label = {"fresh": "fresh", "stale": "STALE", "never": "never synced",
             "disabled": "disabled", "offline": "device offline",
             "permission_denied": "PERMISSION DENIED", "error": "ERROR"}
    for row in fr["source_freshness"]:
        lines.append(f"  {row['source']} [{row['source_type']}]: "
                     f"{label.get(row['freshness'], row['freshness'])} — {row['phrase']}")
    if fr["stale_sources"]:
        lines.append(f"  stale: {', '.join(fr['stale_sources'])}")
    return "\n".join(lines)


# ---------------------------------------------------------------- 同步策略
def decide_sync(svc, policy: str = SYNC_IF_STALE, *, sources: list[str] | None = None,
                after_action_sources: list[str] | None = None) -> dict:
    """按策略决定"这一次到底要同步哪些来源"。**只做决定，不执行。**"""
    policy = (policy or SYNC_IF_STALE).upper()
    if policy not in POLICIES:
        raise ValueError(f"未知同步策略：{policy}（允许：{', '.join(POLICIES)}）")
    fr = source_freshness(svc)
    enabled = [r for r in fr["sources"] if r["enabled"]]
    if sources:
        enabled = [r for r in enabled if r["source"] in sources]
    if policy == SYNC_NEVER:
        return {"policy": policy, "will_sync": [],
                "reason": "策略要求不问外部 —— 只用现有数据",
                "skipped": [r["source"] for r in enabled]}
    if policy == SYNC_REQUIRED:
        return {"policy": policy, "will_sync": [r["source"] for r in enabled],
                "reason": "策略要求必须同步（会真的去拉）", "skipped": []}
    if policy == SYNC_AFTER_ACTION:
        target = set(after_action_sources or sources or [])
        will = [r["source"] for r in enabled if not target or r["source"] in target]
        return {"policy": policy, "will_sync": will,
                "reason": "动作刚做完 —— 把相关来源再拉一次，确认结果", "skipped": []}
    will = [r["source"] for r in enabled if r["freshness"] in (STALE, NEVER)]
    skipped = [r["source"] for r in enabled if r["source"] not in will]
    return {"policy": policy, "will_sync": will,
            "reason": ("这些来源旧了或从没拉过，需要更新" if will else "现有数据都还新鲜，不必同步"),
            "skipped": skipped}

