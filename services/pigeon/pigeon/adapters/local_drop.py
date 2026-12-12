"""本机备用投递口 —— 邮件发不出去时，把同一条内容送到本机 Cairn。

为什么要它（2026-10-01 实测）：邮件桥用的 163 账号会因为服务商风控偶发拒绝 SMTP 认证
（`535 Error: authentication failed`）。那段时间里**收信正常**，但发信发不出去 ——
回信、课程材料邮件全卡在 outbox 里等人。于是给发信加一条**不依赖外网、不需要新凭据**的
备用通道：

    发信失败 → POST http://127.0.0.1:3210/api/local-drop → Cairn 写进「通知」页
                                                            （可选再推一条 Bark 到手机）

三条刻意的边界：
  * **只走本机**（127.0.0.1）；Cairn 那边也只接受 loopback 来的请求；
  * **不假装邮件发出去了**：原消息仍留在 outbox，邮件恢复后照旧补发（用户会看到两次，
    这比"以为发出去了其实没有"好）；
  * 这一条只负责"把内容送到你看得见的地方"，不改任何邮件状态。

将来加第二条备用通道（Bark / 飞书机器人）时，照这个文件的形状写就行：
调用方只认 `deliver()` 的返回值（`ok` / `error` / `via`）。
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from pigeon.services.redaction import redact_exception

DEFAULT_URL = "http://127.0.0.1:3210/api/local-drop"


def fallback_config(cfg: dict) -> dict:
    """从配置里取备用通道设置（缺省 = 开着、指向本机 Cairn、5 秒超时、允许推手机）。"""
    fb = cfg.get("fallback") or {}
    return {
        "enabled": bool(fb.get("enabled", True)),
        "url": str(fb.get("url") or DEFAULT_URL),
        "timeout": float(fb.get("timeout_sec") or 5),
        "push": bool(fb.get("push", True)),
    }


def _post(url: str, payload: dict, timeout: float, opener) -> dict:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST",
                                headers={"Content-Type": "application/json; charset=utf-8"})
    open_fn = opener or urllib.request.urlopen
    with open_fn(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", "replace")
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {"ok": False, "error": f"返回的不是 JSON：{raw[:120]}"}


def deliver(cfg: dict, *, title: str, body: str, kind: str = "reply", ref: str = "",
            reason: str = "", push: bool | None = None, silent: bool = False,
            error_code: str = "", retryable: bool = False, next_retry_at: str = "",
            account_ref: str = "", operation: str = "", receipt_ref: str = "",
            delivery_state: str = "", opener=None) -> dict:
    """把一条内容投到本机 Cairn。**不抛异常**，一律用返回值表达成败。

    @returns {ok, via, skipped, error, chars, response}
    """
    out = {"ok": False, "via": "cairn-local", "skipped": None, "error": None,
           "chars": len(body or ""), "response": None}
    conf = fallback_config(cfg)
    if not conf["enabled"]:
        out["skipped"] = "disabled"
        return out
    payload = {
        "title": str(title or "Pigeon 备用通道")[:200],
        "body": str(body or ""),
        "kind": str(kind or "reply"),
        "ref": str(ref or ""),
        "reason": str(reason or "")[:200],
        "push": conf["push"] if push is None else bool(push),
        "silent": bool(silent),
        "error_code": str(error_code or "")[:80],
        "retryable": bool(retryable),
        "next_retry_at": str(next_retry_at or "")[:80],
        "account_ref": str(account_ref or "")[:120],
        "operation": str(operation or kind or "")[:80],
        "receipt_ref": str(receipt_ref or "")[:120],
        "delivery_state": str(delivery_state or "")[:40],
    }
    try:
        res = _post(conf["url"], payload, conf["timeout"], opener)
        out["response"] = res
        out["ok"] = bool(res.get("ok"))
        out["skipped"] = res.get("skipped")
        if not out["ok"]:
            out["error"] = res.get("error") or "投递没成功"
    except urllib.error.URLError as exc:
        out["error"] = f"本机 Cairn 连不上（{redact_exception(exc)}）"
    except Exception as exc:  # noqa: BLE001 - 备用通道失败绝不能让主流程炸掉
        out["error"] = redact_exception(exc)
    return out


def probe(cfg: dict, opener=None) -> dict:
    """就绪探测（给 --doctor 用）：GET 一下投递口，确认 Cairn 在跑。"""
    conf = fallback_config(cfg)
    if not conf["enabled"]:
        return {"ok": False, "skipped": "disabled", "url": conf["url"]}
    open_fn = opener or urllib.request.urlopen
    try:
        with open_fn(conf["url"], timeout=conf["timeout"]) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace") or "{}")
        return {"ok": bool(data.get("ok")), "url": conf["url"], "response": data}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "url": conf["url"], "error": f"{type(exc).__name__}: {exc}"}


def notify(cfg: dict, *, title: str, body: str, ref: str = "", opener=None) -> dict:
    """**只推手机**的短消息（不走邮件、也不弹桌面上那条）：任务完成 / 失败这种"知道一下就好"的事。

    为什么走同一条通道：手机推送要 Bark 的 key，而 key 在本机 Cairn 里（加密存着）——
    Pigeon 不该再存一份凭据。于是"我要推一条"就投给 Cairn，由它去推：
      * `silent: true` → Cairn 只留一条记录、**不弹**系统通知（手机已经响了，页面上再弹是噪音）；
      * 推送本身仍然尊重免打扰（安静时段不响）—— 这是 Cairn 那边的既有规则。
    """
    return deliver(cfg, title=title, body=body, kind="notify", ref=ref,
                   reason="Pigeon 通知（不是故障）", push=True, silent=True, opener=opener)
