"""常设授权（standing grant）—— 让"自动执行"不必绕过 RED 闸门。

核心矛盾：Prompt 5 的第 5/6 步要"自动"，而项目的硬规矩是"对外写入必须逐次人工确认"。
两边都要满足，只能引入**一次授权、多次受控执行**：

    grant = 人写下的一张**有范围、有上限、会过期、可随时撤销**的许可

       kind        这类动作（apple_music_playlist / resource_download）
       target      只对哪个目标有效（歌单名 / 来源名）—— 不写就是"所有目标"
       weekly_cap  一周最多自动执行几次（**超了就退回"等人批"**）
       expires_at  到期自动失效（ISO 时间；空 = 不过期）
       by          **只有人能写**（`by="user"`），Agent 只能读

于是：有授权 → 该范围内的动作可以直接跑，每次都留证据与审计；
没有授权 / 超上限 / 过期 / 已撤销 → **退回原来的 RED 提案**，一个字都不会偷偷发出去。
"""
from __future__ import annotations

import datetime as dt
import pathlib

from . import config
from .store import Collection, now_iso, uid

KINDS = ("apple_music_playlist", "resource_download")
TZ = dt.timezone(dt.timedelta(hours=8))


class GrantStore:
    def __init__(self, data_dir=None):
        base = pathlib.Path(data_dir) if data_dir else config.data_dir()
        self.col = Collection(base / "store" / "grants.json")

    # ---- 读 ----
    def all(self) -> list[dict]:
        return sorted(self.col.all(), key=lambda r: str(r.get("created_at") or ""), reverse=True)

    def get(self, grant_id: str) -> dict | None:
        return self.col.get(grant_id)

    def active(self) -> list[dict]:
        return [r for r in self.all() if not r.get("revoked_at")]

    # ---- 写（只有人） ----
    def create(self, kind: str, *, target: str = "", weekly_cap: int = 1,
               expires_at: str = "", by: str = "user", note: str = "") -> dict:
        if by != "user":
            raise PermissionError("常设授权只有人能写（Agent 不许给自己放权）")
        if kind not in KINDS:
            raise ValueError(f"kind 只能是 {', '.join(KINDS)}")
        if int(weekly_cap) < 1:
            raise ValueError("weekly_cap 至少是 1（0 授权等于没授权，请直接不建）")
        if expires_at:
            dt.datetime.fromisoformat(expires_at)          # 形状不对就直接报错
        rec = {"id": uid("grant"), "kind": kind, "target": str(target or ""),
               "weekly_cap": int(weekly_cap), "expires_at": expires_at or "",
               "by": by, "note": note, "created_at": now_iso(), "revoked_at": "",
               "uses": [], "history": []}
        return self.col.put(rec)

    def revoke(self, grant_id: str, *, by: str = "user", note: str = "") -> dict | None:
        if by != "user":
            raise PermissionError("只有人能撤销授权")
        rec = self.col.get(grant_id)
        if not rec:
            return None
        if rec.get("revoked_at"):
            return rec
        rec["revoked_at"] = now_iso()
        rec.setdefault("history", []).append(
            {"at": rec["revoked_at"], "to": "revoked", "note": note})
        return self.col.put(rec)

    # ---- 判定 ----
    def uses_this_week(self, grant_id: str, *, now: dt.datetime | None = None) -> int:
        rec = self.col.get(grant_id) or {}
        moment = now or dt.datetime.now(TZ)
        year, week, _ = moment.isocalendar()
        return sum(1 for u in rec.get("uses") or []
                   if _same_week(str(u.get("at") or ""), year, week))

    def may_execute(self, kind: str, *, target: str = "",
                    now: dt.datetime | None = None) -> dict:
        """能不能**自动**执行这一类动作？（不能就如实说不能，并说清为什么）"""
        moment = now or dt.datetime.now(TZ)
        candidates = [r for r in self.active() if r.get("kind") == kind]
        if target:
            exact = [r for r in candidates if r.get("target") == target]
            wildcard = [r for r in candidates if not r.get("target")]
            candidates = exact or wildcard
        if not candidates:
            return {"ok": False, "reason": "没有覆盖这个动作的常设授权 → 按 RED 走，等你批一次",
                    "grant_id": ""}
        for rec in candidates:
            expires = rec.get("expires_at") or ""
            if expires:
                try:
                    if dt.datetime.fromisoformat(expires) < moment:
                        continue
                except ValueError:
                    continue
            used = self.uses_this_week(rec["id"], now=moment)
            cap = int(rec.get("weekly_cap") or 0)
            if used >= cap:
                continue
            return {"ok": True, "grant_id": rec["id"], "used": used, "cap": cap,
                    "target": rec.get("target") or "", 
                    "reason": f"常设授权允许（本周已用 {used}/{cap}）"}
        return {"ok": False, "grant_id": "",
                "reason": "有授权但都用完了 / 都过期了 → 退回等你批一次"}

    def record_use(self, grant_id: str, *, note: str = "",
                   now: dt.datetime | None = None) -> dict | None:
        rec = self.col.get(grant_id)
        if not rec:
            return None
        moment = now or dt.datetime.now(TZ)
        rec.setdefault("uses", []).append({"at": moment.isoformat(), "note": note})
        return self.col.put(rec)


def _same_week(stamp: str, year: int, week: int) -> bool:
    if not stamp:
        return False
    try:
        moment = dt.datetime.fromisoformat(stamp)
    except ValueError:
        return False
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=TZ)
    iso = moment.astimezone(TZ).isocalendar()
    return iso[0] == year and iso[1] == week
