"""多线通知（2026-10-02）：任务完成 / 邮件发不出去时，**并列**走几条互不依赖的线。

为什么要有"多条线"：线 1（经本机 Cairn）虽然好用（内容进通知页、Bark key 也归 Cairn 管），
但它有个天然的单点 —— **Cairn 没在跑，这条线就哑了**。所以加一条与它**并列**的线：

    线 1  cairn    ：POST 127.0.0.1:3210/api/local-drop  → 内容进「通知」页 + Cairn 推 Bark
    线 2  bark     ：Pigeon 自己直推 Bark（需要把 Bark 的 key 填进配置）—— **与 Cairn 解耦**
    线 3  webhook  ：任意 webhook（飞书机器人 / 自建小服务都行）

三条刻意的地方：
  * **并列，不互相等待**：几条线同时发（线程池），谁成功都算"通知到了"，互不阻塞；
  * **一条失败不影响别的**：每条线自己的 try/except，只记一行日志；
  * **不新增依赖**：只用标准库（urllib + concurrent.futures）。
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from ..adapters import local_drop
from .redaction import redact_text

DEFAULT_LINES = [
    {"kind": "cairn", "enabled": True},
    {"kind": "bark", "enabled": False, "key": "", "server": "https://api.day.app", "level": "active"},
    {"kind": "webhook", "enabled": False, "url": "", "format": "plain"},
]

KIND_LABELS = {"cairn": "本机 Cairn", "bark": "Bark 直推", "webhook": "Webhook"}


def notify_lines(cfg: dict) -> list[dict]:
    """归一化通知线配置：没写 lines 就用默认（线1开、线2/3关）。"""
    notify = cfg.get("notify") or {}
    raw = notify.get("lines")
    if not isinstance(raw, list) or not raw:
        return [dict(x) for x in DEFAULT_LINES]
    out = []
    for item in raw:
        if isinstance(item, dict) and item.get("kind"):
            out.append(dict(item))
    return out or [dict(x) for x in DEFAULT_LINES]


def line_state(line: dict) -> tuple[bool, str]:
    """这条线现在能不能用？返回 (enabled, 说明)。"""
    kind = str(line.get("kind") or "")
    if line.get("enabled") is False:
        return False, "关着"
    if kind == "bark":
        if not str(line.get("key") or "").strip():
            return False, "还没填 key"
        return True, "就绪"
    if kind == "webhook":
        if not str(line.get("url") or "").strip():
            return False, "还没填 url"
        return True, "就绪"
    if kind == "cairn":
        return True, "就绪"
    return False, f"不认识：{kind}"


def describe_lines(cfg: dict) -> str:
    """给 --doctor 用的一句话（脚本与包两边输出必须逐字一致）。"""
    parts = []
    for i, line in enumerate(notify_lines(cfg), 1):
        ok, why = line_state(line)
        label = KIND_LABELS.get(str(line.get("kind")), str(line.get("kind")))
        parts.append(f"线{i} {label}{'✓' if ok else f'✗（{why}）'}")
    return " · ".join(parts)


def _post_json(url: str, payload: dict, opener=None, timeout: float = 8.0) -> dict:
    req = urllib.request.Request(url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                 method="POST",
                                 headers={"Content-Type": "application/json; charset=utf-8"})
    open_fn = opener or urllib.request.urlopen
    with open_fn(req, timeout=timeout) as resp:
        text = resp.read().decode("utf-8", "replace")
    try:
        return json.loads(text) if text.strip().startswith(("{", "[")) else {"ok": True, "raw": text[:120]}
    except json.JSONDecodeError:
        return {"ok": True, "raw": text[:120]}


def send_one(cfg: dict, line: dict, *, title: str, body: str, ref: str = "",
             opener=None) -> dict:
    """发一条线（不抛异常）。"""
    kind = str(line.get("kind") or "")
    label = KIND_LABELS.get(kind, kind)
    enabled, why = line_state(line)
    if not enabled:
        return {"kind": kind, "label": label, "ok": False, "skipped": why}
    try:
        if kind == "cairn":
            r = local_drop.notify(cfg, title=title, body=body, ref=ref, opener=opener)
            return {"kind": kind, "label": label, "ok": bool(r.get("ok")),
                    "skipped": r.get("skipped"), "error": r.get("error")}
        if kind == "bark":
            server = str(line.get("server") or "https://api.day.app").rstrip("/")
            payload = {"device_key": str(line.get("key") or "").strip(), "title": title,
                       "body": body, "level": str(line.get("level") or "active")}
            r = _post_json(f"{server}/push", payload, opener=opener)
            ok = bool(r.get("code") in (200, 0) or r.get("ok"))
            return {"kind": kind, "label": label, "ok": ok,
                    "error": None if ok else str(r.get("message") or r.get("raw") or r)[:120]}
        if kind == "webhook":
            url = str(line.get("url") or "").strip()
            if str(line.get("format") or "plain") == "feishu":
                payload = {"msg_type": "text", "content": {"text": f"{title}\n{body}"}}
            else:
                payload = {"title": title, "body": body, "ref": ref}
            r = _post_json(url, payload, opener=opener)
            ok = bool(r.get("ok", True)) and r.get("code") in (None, 0, 200) or bool(r.get("StatusCode") == 0)
            return {"kind": kind, "label": label, "ok": ok,
                    "error": None if ok else str(r.get("msg") or r.get("message") or r)[:120]}
        return {"kind": kind, "label": label, "ok": False, "error": f"不认识的通知线：{redact_text(kind)}"}
    except urllib.error.URLError as exc:
        return {"kind": kind, "label": label, "ok": False, "error": redact_text(f"连不上（{exc.reason}）")}
    except Exception as exc:                                  # noqa: BLE001
        return {"kind": kind, "label": label, "ok": False,
                "error": redact_text(f"{type(exc).__name__}: {exc}")}


def notify_all(cfg: dict, *, title: str, body: str, ref: str = "", opener=None,
               lines: list[dict] | None = None) -> dict:
    """**并列**把这条通知走所有能用的线；返回每一条的结果。

    `ok` = 至少有一条线成功（都失败才算失败）。`skipped` = 一条都没开/都没配。
    """
    use = lines if lines is not None else notify_lines(cfg)
    usable = [x for x in use if line_state(x)[0]]
    if not usable:
        return {"ok": False, "skipped": "all-off", "lines": [
            {"kind": str(x.get("kind")), "label": KIND_LABELS.get(str(x.get("kind")), ""),
             "ok": False, "skipped": line_state(x)[1]} for x in use]}
    results: list[dict] = []
    with ThreadPoolExecutor(max_workers=max(1, len(usable))) as pool:
        futures = [pool.submit(send_one, cfg, line, title=title, body=body, ref=ref, opener=opener)
                   for line in usable]
        for f in futures:
            try:
                results.append(f.result(timeout=15))
            except Exception as exc:                          # noqa: BLE001
                results.append({"kind": "?", "ok": False, "error": f"{type(exc).__name__}: {exc}"})
    return {"ok": any(r.get("ok") for r in results), "lines": results}
