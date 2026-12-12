"""Official QQ Bot intake boundary owned by Pigeon.

The module does not automate an ordinary QQ account. It accepts normalized
events from an officially authenticated transport, verifies the paired sender,
deduplicates events, stages attachments, and hands the bytes to Cairn.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import secrets
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE_ROOT = Path(os.environ.get("PIGEON_QQ_STATE_ROOT") or ROOT / "state")
STAGING_ROOT = Path(os.environ.get("PIGEON_QQ_STAGING_ROOT") or ROOT / "staging" / "qq_official")
STATE_PATH = STATE_ROOT / "qq_official.json"
ENV_PATH = ROOT / ".env"
CONFIG_PATH = ROOT / "pigeon.config.json"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_env_file() -> None:
    if not ENV_PATH.is_file():
        return
    for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip("'").strip('"')
        if key and key not in os.environ:
            os.environ[key] = value


def _state() -> dict:
    if not STATE_PATH.is_file():
        return {
            "schema": "pigeon.qq-official-state.v1",
            "paired": False,
            "owner_openid": "",
            "pair_challenge": None,
            "seen_events": [],
            "receipts": [],
        }
    return json.loads(STATE_PATH.read_text(encoding="utf-8"))


def _save_state(value: dict) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    staging = STATE_PATH.with_suffix(".json.tmp")
    staging.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(staging, STATE_PATH)


def _write_env_secret(app_id: str, app_secret: str = "") -> None:
    lines = []
    replaced_id = False
    replaced_secret = False
    if ENV_PATH.is_file():
        lines = ENV_PATH.read_text(encoding="utf-8").splitlines()
    output = []
    for line in lines:
        if line.startswith("PIGEON_QQ_APP_ID="):
            output.append(f"PIGEON_QQ_APP_ID={app_id}")
            replaced_id = True
        elif line.startswith("PIGEON_QQ_APP_SECRET="):
            if app_secret:
                output.append(f"PIGEON_QQ_APP_SECRET={app_secret}")
                replaced_secret = True
            else:
                output.append(line)
                replaced_secret = True
        else:
            output.append(line)
    if not replaced_id:
        output.append(f"PIGEON_QQ_APP_ID={app_id}")
    if app_secret and not replaced_secret:
        output.append(f"PIGEON_QQ_APP_SECRET={app_secret}")
    staging = ENV_PATH.with_suffix(".env.tmp")
    staging.write_text("\n".join(output) + "\n", encoding="utf-8")
    os.replace(staging, ENV_PATH)


def status() -> dict:
    _load_env_file()
    state = _state()
    return {
        "schema": "pigeon.qq-official-status.v1",
        "transport": "official_qq_bot",
        "configured": bool(
            os.environ.get("PIGEON_QQ_APP_ID")
            and os.environ.get("PIGEON_QQ_APP_SECRET")
        ),
        "app_id_present": bool(os.environ.get("PIGEON_QQ_APP_ID")),
        "app_secret_present": bool(os.environ.get("PIGEON_QQ_APP_SECRET")),
        "paired": bool(state.get("paired")),
        "owner_openid_present": bool(state.get("owner_openid")),
        "live_socket_connected": False,
        "live_socket_note": "No official QQ credentials/scenario are configured; live WebSocket is not started.",
        "platform_requirements": {
            "personal_developer_default": ["QQ频道"],
            "personal_developer_group": "暂不开放",
            "personal_developer_message_list_c2c": "暂不开放；单聊仅定向邀请",
            "enterprise_developer_default": ["QQ频道", "QQ群"],
            "enterprise_message_list_c2c": "申请后可开发",
        },
        "supported_inbound_files": ["pdf", "doc", "txt"],
        "capability_source": "https://github.com/tencent-connect/bot-docs",
        "checked_at": _now(),
    }


def setup(app_id: str, app_secret: str = "", scenario: str = "channel") -> dict:
    app_id = str(app_id or "").strip()
    if not app_id:
        raise ValueError("AppID is required")
    scenario = str(scenario or "channel").strip().lower()
    if scenario not in {"channel", "group", "c2c"}:
        raise ValueError("scenario must be channel, group or c2c")
    _load_env_file()
    if not app_secret and not os.environ.get("PIGEON_QQ_APP_SECRET"):
        raise ValueError("AppSecret is required the first time")
    _write_env_secret(app_id, app_secret=app_secret)
    cfg = {}
    if CONFIG_PATH.is_file():
        cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    section = cfg.get("qq_official") if isinstance(cfg.get("qq_official"), dict) else {}
    section.update({
        "enabled": False,
        "scenario": scenario,
        "developer_type": section.get("developer_type") or "UNKNOWN",
        "credential_source": ".env",
        "updated_at": _now(),
    })
    cfg["qq_official"] = section
    staging = CONFIG_PATH.with_suffix(".json.tmp")
    staging.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(staging, CONFIG_PATH)
    return status()


def pair_start(ttl_seconds: int = 600) -> dict:
    code = f"{secrets.randbelow(900000) + 100000}"
    state = _state()
    state["pair_challenge"] = {
        "code_hash": hashlib.sha256(code.encode("utf-8")).hexdigest(),
        "expires_at": time.time() + max(60, min(1800, int(ttl_seconds))),
        "created_at": _now(),
    }
    _save_state(state)
    return {
        "schema": "pigeon.qq-pair-challenge.v1",
        "challenge": code,
        "expires_in_seconds": max(60, min(1800, int(ttl_seconds))),
        "instruction": "Send `/pair <challenge>` to the official bot from the owner QQ identity.",
    }


def pair_confirm(openid: str, challenge: str) -> dict:
    openid = str(openid or "").strip()
    challenge = str(challenge or "").strip()
    if not openid or not challenge:
        raise ValueError("openid and challenge are required")
    state = _state()
    pending = state.get("pair_challenge") or {}
    if float(pending.get("expires_at") or 0) < time.time():
        raise ValueError("pairing challenge expired")
    actual = hashlib.sha256(challenge.encode("utf-8")).hexdigest()
    if not secrets.compare_digest(str(pending.get("code_hash") or ""), actual):
        raise ValueError("pairing challenge is invalid")
    state["paired"] = True
    state["owner_openid"] = openid
    state["paired_at"] = _now()
    state["pair_challenge"] = None
    _save_state(state)
    return status()


def _event_identity(event: dict) -> str:
    author = event.get("author") if isinstance(event.get("author"), dict) else {}
    return str(
        author.get("user_openid")
        or author.get("member_openid")
        or author.get("id")
        or ""
    )


def _receipt_ref(event_id: str, attachment_id: str) -> str:
    value = f"{event_id}|{attachment_id}".encode("utf-8")
    return "qqrcpt_" + hashlib.sha256(value).hexdigest()[:16]


def _post_cairn(payload: dict, base_url: str, timeout: int = 30) -> dict:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        base_url.rstrip("/") + "/api/learning/materials/intake",
        data=data,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            return json.loads(exc.read().decode("utf-8"))
        except Exception:
            return {"ok": False, "error": f"Cairn HTTP {exc.code}"}
    except Exception as exc:
        return {"ok": False, "error": f"Cairn unavailable: {type(exc).__name__}"}


def accept_event(event: dict, *, cairn_base_url: str = "http://127.0.0.1:3210") -> dict:
    event_type = str(event.get("t") or event.get("event_type") or "").strip()
    if event_type not in {
        "C2C_MESSAGE_CREATE",
        "GROUP_AT_MESSAGE_CREATE",
        "DIRECT_MESSAGE_CREATE",
        "AT_MESSAGE_CREATE",
    }:
        return {"ok": False, "code": "UNSUPPORTED_EVENT", "error": "unsupported QQ event type"}
    state = _state()
    if not state.get("paired") or not state.get("owner_openid"):
        return {"ok": False, "code": "PAIRING_REQUIRED", "error": "owner pairing is required"}
    identity = _event_identity(event)
    if not identity or not secrets.compare_digest(identity, str(state.get("owner_openid"))):
        return {"ok": False, "code": "UNAUTHORIZED_SENDER", "error": "sender is not the paired owner"}
    event_id = str(event.get("id") or "")
    if not event_id:
        return {"ok": False, "code": "VALIDATION_ERROR", "error": "event id is required"}
    seen = set(state.get("seen_events") or [])
    if event_id in seen:
        return {"ok": True, "deduplicated": True, "event_id": event_id}
    attachments = event.get("attachments") if isinstance(event.get("attachments"), list) else []
    if not attachments:
        return {"ok": False, "code": "NO_ATTACHMENT", "error": "event has no attachment"}
    receipts = []
    for index, attachment in enumerate(attachments):
        if not isinstance(attachment, dict):
            continue
        filename = str(attachment.get("filename") or f"attachment-{index}.bin")
        local_path = Path(str(attachment.get("local_path") or ""))
        if not local_path.is_file():
            receipts.append({
                "ok": False,
                "code": "STAGING_FILE_MISSING",
                "filename": filename,
                "error": "normalized event did not provide a staged attachment file",
            })
            continue
        content = local_path.read_bytes()
        if len(content) > 10 * 1024 * 1024:
            receipts.append({"ok": False, "code": "FILE_TOO_LARGE", "filename": filename})
            continue
        attachment_id = str(
            attachment.get("id")
            or attachment.get("attachment_id")
            or hashlib.sha256(content).hexdigest()[:20]
        )
        receipt_ref = _receipt_ref(event_id, attachment_id)
        result = _post_cairn({
            "source": "qq_official",
            "sender_ref": identity,
            "event_id": event_id,
            "message_id": event_id,
            "attachment_id": attachment_id,
            "original_filename": filename,
            "accompanying_text": str(event.get("content") or ""),
            "source_conversation": str(
                event.get("group_openid")
                or event.get("channel_id")
                or "direct"
            ),
            "transport_receipt_ref": receipt_ref,
            "content_base64": base64.b64encode(content).decode("ascii"),
        }, cairn_base_url)
        receipts.append({
            "ok": bool(result.get("ok")),
            "receipt_ref": receipt_ref,
            "filename": filename,
            "cairn_ref": result.get("cairn_ref", ""),
            "pending_material_id": (result.get("pending_material") or {}).get("id", ""),
            "error": result.get("error", ""),
        })
    state["seen_events"] = list(dict.fromkeys(list(state.get("seen_events") or []) + [event_id]))[-500:]
    state["receipts"] = (state.get("receipts") or [])[-200:] + [{
        "at": _now(),
        "event_id": event_id,
        "event_type": event_type,
        "sender_ref": identity,
        "attachments": receipts,
    }]
    _save_state(state)
    return {
        "ok": bool(receipts) and all(item.get("ok") for item in receipts),
        "deduplicated": False,
        "event_id": event_id,
        "receipts": receipts,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Pigeon official QQ intake boundary")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    setup_parser = sub.add_parser("setup")
    setup_parser.add_argument("--json-stdin", action="store_true")
    pair = sub.add_parser("pair-start")
    pair.add_argument("--ttl", type=int, default=600)
    confirm = sub.add_parser("pair-confirm")
    confirm.add_argument("--openid", required=True)
    confirm.add_argument("--challenge", required=True)
    mock = sub.add_parser("mock-receive")
    mock.add_argument("--event", required=True, help="JSON file, or - for stdin")
    mock.add_argument("--cairn", default="http://127.0.0.1:3210")
    args = parser.parse_args(argv)
    try:
        if args.command == "status":
            result = status()
        elif args.command == "setup":
            if not args.json_stdin:
                raise ValueError("setup requires --json-stdin so secrets are not visible in argv")
            raw = json.loads(sys.stdin.read())
            result = setup(
                raw.get("app_id", ""),
                raw.get("app_secret", ""),
                raw.get("scenario", "channel"),
            )
        elif args.command == "pair-start":
            result = pair_start(args.ttl)
        elif args.command == "pair-confirm":
            result = pair_confirm(args.openid, args.challenge)
        else:
            raw = sys.stdin.read() if args.event == "-" else Path(args.event).read_text(encoding="utf-8")
            result = accept_event(json.loads(raw), cairn_base_url=args.cairn)
    except Exception as exc:
        print(json.dumps({
            "ok": False,
            "code": "QQ_OFFICIAL_ERROR",
            "error": str(exc),
        }, ensure_ascii=False))
        return 1
    print(json.dumps({"ok": True, **result}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
