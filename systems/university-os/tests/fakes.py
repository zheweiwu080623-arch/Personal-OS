"""Synthetic Sources —— 测试与演练用的"假现实"（构建指令 §14）。

六种假来源在这里统一写：**Fake Git / Fake Filesystem / Fake Email / Fake Calendar /
Fake Device / Fake User**。它们和真来源走同一条链路（注册 → pull → normalize →
去重 → 冲突 → 判据 → 状态），区别只在数据来自 fixture 文件。

每个 fixture 的每条事实都可以指定：
    subject / event / data / timestamp / token / task / source_type / confidence
"""
from __future__ import annotations

import json
import pathlib


def write_fixture(path, facts: list[dict], *, note: str = "") -> str:
    p = pathlib.Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"note": note, "facts": facts}, ensure_ascii=False, indent=2),
                 encoding="utf-8")
    return str(p)


def register_synthetic(svc, source_id: str, source_type: str, fixture: str,
                       *, task: str = "", enabled: bool = True, retention: int = 90,
                       device: str = "") -> dict:
    return svc.sources.register(source_id, source_type=source_type, adapter="synthetic",
                                scope={"fixture": fixture, "task": task},
                                retention_days=retention, enabled=enabled, device=device,
                                note="SYNTHETIC（测试用假来源）")


# ---- 六个现成的 Fake Source：各自往 fixture 里塞"像真的"的事实 ----
def fake_git(sha: str, subject: str, *, task: str = "", at: str = "2026-10-12T01:00:00+00:00",
             repo: str = "fake/repo") -> dict:
    return {"subject": subject, "event": "commit_created",
            "data": {"sha": sha, "subject": subject, "repo": repo},
            "timestamp": at, "token": sha, "task": task, "source_type": "GIT"}


def fake_filesystem(path: str, *, event: str = "file_exists", task: str = "",
                    at: str = "2026-10-12T01:00:00+00:00", size: int = 1234) -> dict:
    return {"subject": path, "event": event, "data": {"path": path, "size": size},
            "timestamp": at, "token": f"{path}-{event}-{size}", "task": task,
            "source_type": "FILESYSTEM"}


def fake_email(message_id: str, subject: str, *, task: str = "",
               at: str = "2026-10-12T01:00:00+00:00", sender: str = "someone@example.edu") -> dict:
    return {"subject": subject, "event": "email_received",
            "data": {"message_id": message_id, "from": sender, "subject": subject},
            "timestamp": at, "token": message_id, "task": task, "source_type": "EMAIL"}


def fake_calendar(title: str, *, task: str = "", at: str = "2026-10-12T01:00:00+00:00",
                  date: str = "2026-10-12") -> dict:
    return {"subject": f"calendar:{date}:{title}", "event": "calendar_event",
            "data": {"title": title, "date": date}, "timestamp": at,
            "token": f"{date}-{title}", "task": task, "source_type": "CALENDAR"}


def fake_device(device: str, *, at: str = "2026-10-12T01:00:00+00:00",
                event: str = "device_seen") -> dict:
    return {"subject": f"device:{device}", "event": event,
            "data": {"device": device}, "timestamp": at,
            "token": f"{device}-{at}", "source_type": "DEVICE"}


def fake_user(subject: str, event: str = "user_confirmed_done", *, task: str = "",
              at: str = "2026-10-12T01:00:00+00:00", note: str = "") -> dict:
    return {"subject": subject, "event": event, "data": {"note": note},
            "timestamp": at, "token": f"{subject}-{event}-{at}", "task": task,
            "source_type": "USER"}


def fake_github_release(tag: str, *, task: str = "", at: str = "2026-10-12T01:00:00+00:00") -> dict:
    return {"subject": tag, "event": "release_published",
            "data": {"tag": tag, "repo": "fake/repo"}, "timestamp": at,
            "token": tag, "task": task, "source_type": "GITHUB"}


# ---- 成本来源的替身（Phase 9 §七：测试不得读运行者本机的 ~/.codex/sessions） ----
class FakeCostProvider:
    """可注入的假成本来源：三种状态都能造出来，且完全不碰本机。"""

    name = "fake-cost"

    def __init__(self, *, cost_cny: float = 0.0, available: bool = True,
                 reason: str = "假提供者（测试用）", over_limit: bool | None = None):
        self.cost_cny = float(cost_cny)
        self.available = bool(available)
        self.reason = reason
        self._over_limit = over_limit
        self.calls: list[float] = []

    def report(self, *, limit_cny: float = 35.0, **_ignored) -> dict:
        self.calls.append(limit_cny)
        if not self.available:
            return {"status": "unavailable", "available": False, "reason": self.reason,
                    "limit_cny": limit_cny, "over_limit": None, "provider": self.name}
        over = (self.cost_cny > limit_cny) if self._over_limit is None else bool(self._over_limit)
        return {"status": "over_limit" if over else "ok", "available": True,
                "session_file": "(fake)", "provider": self.name,
                "band_at_last_call": "offpeak",
                "cost_cny_actual_band": self.cost_cny, "cost_cny_if_all_peak": self.cost_cny,
                "tokens": {"input": 0, "cached_input": 0, "uncached_input": 0, "output": 0},
                "limit_cny": limit_cny, "remaining_cny": round(limit_cny - self.cost_cny, 6),
                "over_limit": over, "reason": self.reason}

