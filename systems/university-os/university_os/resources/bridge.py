"""LocalBridge —— 浏览器桥（构建指令的 Option A，也是本项目推荐的那条）。

    浏览器（已登录）
        ↓ 扩展抓当前页面
    LocalBridge（本机文件 / 本机 HTTP）
        ↓ 只读
    University-OS → ResourceProvider

为什么是这条：站点**没有 JSON API**（实测 `/ajax.php`、`/api.php` 都是 404），
唯一的登录态在浏览器里。让"用户的浏览器"去抓页面，OS 就**永远不需要**用户名/密码，
也不会把凭据送进任何 prompt。**反面正是要避免的：**

    LLM → username/password → 站点        ← 绝不允许

桥的最小实现就是"一个目录 + 一条约定的记录"：扩展把 `{url, kind, html, captured_at}`
写进 `personal/resources/captures/`，OS 侧只读、只认**新鲜的**（默认 15 分钟）。
"""
from __future__ import annotations

import hashlib
import json
import pathlib

from .. import config
from ..store import now_iso, uid

DEFAULT_FRESH_MINUTES = 15
CAPTURE_KINDS = ("torrents", "details", "usercp", "page")


class LocalBridge:
    def __init__(self, data_dir=None, *, fresh_minutes: int = DEFAULT_FRESH_MINUTES):
        # 允许传字符串或 Path（和项目里其它地方一致），别让调用方踩类型坑
        base = pathlib.Path(data_dir).expanduser() if data_dir else config.data_dir()
        self.dir = base / "resources" / "captures"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.fresh_minutes = int(fresh_minutes or DEFAULT_FRESH_MINUTES)

    # ---- 扩展侧：写 ----
    def ingest(self, *, url: str, kind: str, html: str, captured_at: str = "",
               session_label: str = "", note: str = "") -> dict:
        """浏览器扩展把一页交进来。**只收页面内容**，不收 cookie、不收密码。"""
        if kind not in CAPTURE_KINDS:
            raise ValueError(f"未知的 capture 类型：{kind}（允许：{', '.join(CAPTURE_KINDS)}）")
        if not html or len(html) < 40:
            raise ValueError("抓到的页面太短，像是失败的抓取（拒绝入库）")
        rec = {
            "id": uid("cap"),
            "url": str(url),
            "kind": str(kind),
            "captured_at": captured_at or now_iso(),
            "recorded_at": now_iso(),
            "session_label": session_label,
            "note": note,
            "bytes": len(html),
            "sha256": hashlib.sha256(html.encode("utf-8", "replace")).hexdigest()[:16],
            "html": html,
        }
        path = self.dir / f"{rec['id']}.json"
        path.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
        return {k: v for k, v in rec.items() if k != "html"}

    # ---- OS 侧：读 ----
    def all(self, *, limit: int = 50) -> list[dict]:
        out = []
        for path in sorted(self.dir.glob("cap_*.json")):
            try:
                out.append(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError):
                continue
        out.sort(key=lambda r: str(r.get("captured_at") or ""), reverse=True)
        return out[:limit]

    def age_minutes(self, rec: dict, now_iso_value: str = "") -> float | None:
        import datetime as dt
        ts = str(rec.get("captured_at") or "")
        if not ts:
            return None
        try:
            then = dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))
        except ValueError:
            return None
        if then.tzinfo is None:
            then = then.replace(tzinfo=dt.timezone.utc)
        if now_iso_value:
            now = dt.datetime.fromisoformat(now_iso_value.replace("Z", "+00:00"))
        else:
            now = dt.datetime.now(dt.timezone.utc)
        return round((now - then).total_seconds() / 60.0, 1)

    def find(self, *, kind: str = "", url_contains: str = "", fresh: bool = True,
             max_age_minutes: int | None = None) -> dict | None:
        """找一份可用的抓取。默认只要**新鲜**的（超过 15 分钟就当没有）。"""
        limit = self.fresh_minutes if max_age_minutes is None else int(max_age_minutes)
        for rec in self.all():
            if kind and rec.get("kind") != kind:
                continue
            if url_contains and url_contains not in str(rec.get("url") or ""):
                continue
            if fresh:
                age = self.age_minutes(rec)
                if age is None or age > limit:
                    continue
            return rec
        return None

    def render(self) -> str:
        recs = self.all(limit=20)
        if not recs:
            return ("（桥里还没有任何抓取。用法：在已登录的浏览器里打开目标页面，"
                    "让扩展把页面交给桥 —— OS 不接触你的登录凭据。）")
        lines = [f"最近 {len(recs)} 份抓取（新鲜窗口 {self.fresh_minutes} 分钟）："]
        for rec in recs:
            age = self.age_minutes(rec)
            flag = "新鲜" if age is not None and age <= self.fresh_minutes else "过期"
            lines.append(f"  - [{rec.get('captured_at')}] {rec.get('kind')} · {flag}"
                         f"（{age} 分钟前）· {rec.get('bytes')}B · {rec.get('url')}")
        return "\n".join(lines)

