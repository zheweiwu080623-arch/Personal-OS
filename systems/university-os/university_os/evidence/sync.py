"""Sync Engine —— 把现实拉进来，并且**只做该做的事**。

流水线（构建指令 §11）：

    pull → normalize → deduplicate → conflict detection → store evidence → update state

它必须扛住这些情况（构建指令 §11 点名的七种）：

    重复事件        同一 dedup_key → 只留一条，追加"又见到一次"
    过期事件        同来源同主题同事件、但更旧 → SUPERSEDED
    来源冲突        同一 subject 上方向相反 → 双方 CONFLICTED，状态不动
    来源缺失        注册了但拿不到 → 记 source_unavailable，**不让整轮失败**
    时间戳差异      来源时间可能比本机快/慢 → 记 clock_skew，按来源时间排序
    设备离线        设备掉线 → 记 device_offline，跳过它的来源
    部分同步        每个来源单独记结果，整体标 partial

一条底线：**同步只产生证据，不直接改任务状态**。
状态要变，必须再走 completion.TaskEvaluator（证据 + 判据）。
"""
from __future__ import annotations

import datetime as dt
from dataclasses import asdict, dataclass, field

from ..store import now_iso
from .adapters import AdapterUnavailable, build_adapter
from .model import ACTIVE, CONFLICTED, SUPERSEDED

OK = "ok"
EMPTY = "empty"
UNAVAILABLE = "unavailable"
DENIED = "denied"
OFFLINE = "offline"
ERROR = "error"

# 同步结果 → 注册表里的"上次结果"（freshness 与体检读它）
_REGISTRY_STATUS = {
    OK: "ok", EMPTY: "empty", UNAVAILABLE: "unavailable",
    DENIED: "permission_denied", OFFLINE: "offline", ERROR: "error",
}

CLOCK_SKEW_MINUTES = 10          # 来源时间比本机快超过这个数，就记一笔"时钟可能不准"


@dataclass
class SourceResult:
    source_id: str
    source_type: str = ""
    status: str = OK
    detail: str = ""
    pulled: int = 0
    added: int = 0
    duplicates: int = 0
    superseded: int = 0
    conflicted: int = 0
    evidence_ids: list[str] = field(default_factory=list)
    cursor: str = ""
    attempted: bool = True

    def to_dict(self) -> dict:
        return asdict(self)


class SyncEngine:
    def __init__(self, *, registry, evidence, events=None, devices=None, state=None,
                 data_dir=None, cairn=None):
        self.registry = registry
        self.evidence = evidence
        self.events = events
        self.devices = devices
        self.state = state
        self.data_dir = data_dir
        self.cairn = cairn

    # ---------------------------------------------------------------- 主流程
    def sync(self, source_ids: list[str] | None = None, *, dry_run: bool = False,
             apply_retention: bool = False) -> dict:
        started = now_iso()
        t0 = dt.datetime.now(dt.timezone.utc)
        records = [r for r in self.registry.all()
                   if source_ids is None or r.get("id") in source_ids]
        missing = [s for s in (source_ids or []) if not self.registry.get(s)]

        results: list[SourceResult] = []
        for rec in records:
            results.append(self._sync_one(rec, dry_run=dry_run))
        for sid in missing:
            results.append(SourceResult(source_id=sid, status=DENIED,
                                        detail="未注册的来源 —— 系统只接受显式注册的 source"))
            self._event(sid, "source_not_registered", {"source": sid})

        if self.devices is not None and not dry_run:
            for changed in self.devices.sweep():
                self._event(f"device:{changed['id']}", "device_status_changed",
                            {"device": changed["id"], "status": changed["status"]})

        staled = []
        if apply_retention and not dry_run:
            for rec in records:
                days = int(rec.get("retention_days") or 0)
                if days:
                    staled.extend(self.evidence.apply_retention(days))

        ok_count = sum(1 for r in results if r.status in (OK, EMPTY))
        problems = [r for r in results if r.status not in (OK, EMPTY)]
        overall = OK
        if results and problems and ok_count:
            overall = "partial"
        elif results and problems and not ok_count:
            overall = "failed"
        elif not results:
            overall = EMPTY

        summary = {
            "started_at": started, "finished_at": now_iso(),
            "overall": overall,
            "dry_run": bool(dry_run),
            "sources": [r.to_dict() for r in results],
            "totals": {
                "sources": len(results),
                "ok": ok_count,
                "problems": len(problems),
                "pulled": sum(r.pulled for r in results),
                "added": sum(r.added for r in results),
                "duplicates": sum(r.duplicates for r in results),
                "superseded": sum(r.superseded for r in results),
                "conflicted": sum(r.conflicted for r in results),
                "classified": sum(r.added + r.duplicates for r in results),
                "new_unique": sum(
                    r.added - r.superseded - r.conflicted for r in results),
                "staled": len(staled),
            },
            "duration_ms": int((dt.datetime.now(dt.timezone.utc) - t0).total_seconds() * 1000),
            "evidence_summary": self.evidence.summary(),
        }
        summary["totals"]["conflicts_in_store"] = summary["evidence_summary"]["conflicted"]
        if not dry_run:
            self._event("system", "sync_run", {"overall": overall, "totals": summary["totals"]})
            if self.state is not None:
                summary["state"] = {
                    "rebuilt": True,
                    "updated_at": self.state.rebuild().get("updated_at"),
                }
        return summary

    # ---------------------------------------------------------------- 单个来源
    def _sync_one(self, rec: dict, *, dry_run: bool) -> SourceResult:
        sid = rec.get("id")
        res = SourceResult(source_id=sid, source_type=rec.get("source_type", ""))

        if not rec.get("enabled"):
            res.status = UNAVAILABLE
            res.detail = f"来源已停用：{sid}"
            res.attempted = False
            # A disabled source is configuration state, not a failed poll.  Do
            # not advance last_attempt_at or emit a denial event on every cycle.
            return self._finish(res, touch=False)

        allowed, why = self.registry.is_allowed(sid)
        if not allowed:
            res.status, res.detail = DENIED, why
            self._event(sid, "source_denied", {"reason": why})
            return self._finish(res)

        device = _source_device(rec)
        if device and self.devices is not None and self.devices.is_offline(
                device, after_min=int((rec.get("scope") or {}).get("offline_after_min") or 30)):
            res.status = OFFLINE
            res.detail = f"设备 {device} 现在离线（太久没有心跳）—— 跳过，等它回来再拉"
            res.attempted = False
            if rec.get("last_status") != "offline":
                self._event(sid, "source_skipped_device_offline", {"device": device})
            return self._finish(res)

        try:
            adapter = build_adapter(rec, context={"data_dir": self.data_dir,
                                                  "cairn": self.cairn,
                                                  "devices": self.devices})
            info = adapter.discover()
            if not info.get("available"):
                res.status, res.detail = UNAVAILABLE, info.get("detail") or "来源当前不可用"
                self._event(sid, "source_unavailable", {"detail": res.detail})
                return self._finish(res)
            evidence_items = adapter.emit_evidence()
        except AdapterUnavailable as exc:
            res.status, res.detail = UNAVAILABLE, str(exc)
            self._event(sid, "source_unavailable", {"detail": res.detail})
            return self._finish(res)
        except PermissionError as exc:
            res.status, res.detail = DENIED, f"读取被拒绝：{exc}"
            self._event(sid, "permission_denied", {"detail": res.detail})
            return self._finish(res)
        except Exception as exc:                                  # noqa: BLE001
            res.status, res.detail = ERROR, f"{type(exc).__name__}: {exc}"
            self._event(sid, "source_error", {"detail": res.detail})
            return self._finish(res)

        res.pulled = len(evidence_items)
        if not evidence_items:
            res.status = EMPTY
            res.detail = "这个来源现在没有新事实"
            return self._finish(res)

        if dry_run:
            res.detail = f"演练：本会写入 {len(evidence_items)} 条证据"
            return self._finish(res, touch=False)

        committed = self.evidence.add_many(evidence_items)
        for rec_out in committed:
            res.evidence_ids.append(rec_out["id"])
            if rec_out.get("duplicate"):
                res.duplicates += 1
            elif rec_out.get("confidence") == CONFLICTED:
                res.conflicted += 1
                res.added += 1
            elif rec_out.get("status") == SUPERSEDED:
                res.superseded += 1
                res.added += 1
            else:
                res.added += 1
            skew = _skew_minutes(
                rec_out.get("timestamp"),
                observed_at=(rec_out.get("provenance") or {}).get("collected_at")
                or rec_out.get("created_at"),
            )
            if (not rec_out.get("duplicate") and skew is not None
                    and skew > CLOCK_SKEW_MINUTES):
                self._event(sid, "clock_skew", {"evidence": rec_out["id"], "skew_minutes": skew})

        res.detail = (f"拉取 {res.pulled}：新增 {res.added}（重复 {res.duplicates}、"
                      f"被取代 {res.superseded}、冲突 {res.conflicted}）")
        # 证据真正入库之后才确认消费（离线队列的 replay safety 靠这一步）
        hook = getattr(adapter, "after_commit", None)
        if callable(hook):
            try:
                info = hook(committed) or {}
                if info.get("consumed"):
                    res.detail += "；已确认消费：" + ", ".join(
                        f"{k} {v}" for k, v in info["consumed"].items())
            except Exception as exc:                                  # noqa: BLE001
                self._event(sid, "queue_commit_failed", {"error": str(exc)})
                res.detail += f"；确认消费失败：{exc}"
                # Evidence may already be committed, but an explicit cursor hook
                # failing means the source boundary is not safe to advance.
                res.status = ERROR
        return self._finish(res)

    def _finish(self, res: SourceResult, *, touch: bool = True) -> SourceResult:
        """把这次结果写回注册表 —— 这样"它现在能不能用"不用重新拉一次就知道。"""
        if touch:
            rec = self.registry.touch(
                res.source_id, res.detail,
                status=_REGISTRY_STATUS.get(res.status, res.status),
                error=res.detail if res.status not in (OK, EMPTY) else "",
                success=res.status in (OK, EMPTY),
                attempt=res.attempted,
            )
            res.cursor = str((rec or {}).get("last_success_at") or "")
        return res

    # ---------------------------------------------------------------- 体检
    def status(self) -> dict:
        rows = []
        for rec in self.registry.all():
            sid = rec.get("id")
            allowed, why = self.registry.is_allowed(sid)
            row = {"source": sid, "source_type": rec.get("source_type"),
                   "enabled": rec.get("enabled"), "allowed": allowed, "reason": why,
                   "device": rec.get("device") or "", "device_offline": False}
            if rec.get("device") and self.devices is not None:
                row["device_offline"] = self.devices.is_offline(rec["device"])
            if allowed:
                disabled = not rec.get("enabled")
                if disabled:
                    row["available"] = False
                    row["detail"] = f"来源已停用：{sid}"
                    rows.append(row)
                    continue
                device = _source_device(rec)
                row["device"] = device
                row["device_offline"] = bool(
                    device and self.devices is not None
                    and self.devices.is_offline(
                        device,
                        after_min=int((rec.get("scope") or {}).get("offline_after_min") or 30),
                    )
                )
                try:
                    adapter = build_adapter(rec, context={"data_dir": self.data_dir,
                                                          "cairn": self.cairn,
                                                          "devices": self.devices})
                    info = adapter.discover()
                    row["available"] = bool(info.get("available"))
                    row["detail"] = info.get("detail") or ""
                except Exception as exc:                          # noqa: BLE001
                    row["available"] = False
                    row["detail"] = f"{type(exc).__name__}: {exc}"
            else:
                row["available"] = False
                row["detail"] = why
            rows.append(row)
        return {"sources": rows,
                "evidence": self.evidence.summary(),
                "events": self.events.stats() if self.events is not None else None}

    def _event(self, source: str, event_type: str, payload: dict) -> None:
        if self.events is not None:
            self.events.append(source=source, event_type=event_type, payload=payload,
                               actor="adapter")

    # ---------------------------------------------------------------- 展示
    @staticmethod
    def render(summary: dict) -> str:
        lines = [f"# 同步结果（{summary.get('overall')}）",
                 f"（{'演练，未写入' if summary.get('dry_run') else '已写入'} · "
                 f"{summary.get('duration_ms')} ms）", "", "## 每个来源"]
        mark = {OK: "✅", EMPTY: "·", UNAVAILABLE: "⚠️", DENIED: "⛔",
                OFFLINE: "📴", ERROR: "❌"}
        for r in summary.get("sources") or []:
            lines.append(f"- {mark.get(r['status'], '?')} {r['source_id']} [{r['status']}] "
                         f"{r.get('detail') or ''}")
        t = summary.get("totals") or {}
        lines += ["", "## 合计",
                  f"- 来源 {t.get('sources')}（正常 {t.get('ok')} / 有问题 {t.get('problems')}）",
                  f"- 拉取 {t.get('pulled')} → 新增 {t.get('added')}（重复 {t.get('duplicates')}、"
                  f"被取代 {t.get('superseded')}、冲突 {t.get('conflicted')}）",
                  f"- 证据总量：{summary.get('evidence_summary', {}).get('total')}"]
        return "\n".join(lines)


def _skew_minutes(ts: str, *, observed_at: str | None = None) -> float | None:
    """Return source-clock lead over collection time.

    Historical event timestamps and replay duplicates are not clock errors.  A
    negative difference simply means the source item is older than collection.
    """
    if not ts:
        return None
    try:
        then = dt.datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        reference = dt.datetime.fromisoformat(
            str(observed_at or now_iso()).replace("Z", "+00:00"))
    except ValueError:
        return None
    if then.tzinfo is None:
        then = then.replace(tzinfo=dt.timezone.utc)
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=dt.timezone.utc)
    return (then - reference).total_seconds() / 60.0


def _source_device(rec: dict) -> str:
    scope = rec.get("scope") or {}
    return str(
        rec.get("device")
        or scope.get("device")
        or next(iter(scope.get("devices") or []), "")
        or ""
    )

