"""Relay coordinator for Task 2.

This module has no University OS storage imports and performs no filesystem
writes. It coordinates only by submitting typed JSON commands to the
University OS Task 2 owner/transaction API process.
"""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import argparse


class Task2ApiError(RuntimeError):
    def __init__(self, message: str, *, code: str = "OWNER_API_ERROR", detail=None):
        super().__init__(message)
        self.code = code
        self.detail = detail


class Task2UosClient:
    """Process-boundary client for the public UOS Task 2 API."""

    def __init__(self, data_dir, *, python_executable=None, uos_root=None, timeout=60):
        self.data_dir = str(pathlib.Path(data_dir).resolve())
        self.python = python_executable or sys.executable
        self.uos_root = str(
            pathlib.Path(uos_root)
            if uos_root
            else pathlib.Path(__file__).resolve().parents[3] / "systems" / "university-os"
        )
        self.timeout = int(timeout)

    def _env(self) -> dict:
        env = dict(os.environ)
        for key in list(env):
            if key.startswith("SCHEDULE_LOOP") or key in {
                "COLLAB_CONFIG_PATH",
                "UNIVERSITY_OS_DATA",
                "UOS_DATA_DIR",
            }:
                env.pop(key, None)
        existing = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = self.uos_root + (os.pathsep + existing if existing else "")
        return env

    def call(self, command: str, input_payload: dict | None = None) -> dict:
        request = {
            "command": str(command),
            "input": input_payload if isinstance(input_payload, dict) else {},
        }
        proc = subprocess.run(
            [
                self.python,
                "-X",
                "utf8",
                "-m",
                "university_os.task2_api",
                "--data-dir",
                self.data_dir,
            ],
            input=json.dumps(request, ensure_ascii=False),
            text=True,
            capture_output=True,
            encoding="utf-8",
            cwd=self.uos_root,
            env=self._env(),
            timeout=self.timeout,
        )
        try:
            payload = json.loads((proc.stdout or "").strip() or "{}")
        except json.JSONDecodeError as exc:
            raise Task2ApiError(
                "University OS Task 2 API returned invalid JSON",
                code="INVALID_OWNER_RESPONSE",
                detail={"exit_code": proc.returncode, "stderr": (proc.stderr or "")[-500:]},
            ) from exc
        if proc.returncode != 0 or payload.get("ok") is False:
            raise Task2ApiError(
                str(payload.get("error") or "University OS Task 2 API failed"),
                code=str(payload.get("code") or "OWNER_API_ERROR"),
                detail={k: v for k, v in payload.items() if k not in {"ok", "error", "code"}},
            )
        return payload


class CairnTask2Client:
    """Process-boundary client for Cairn's public external-source owner API."""

    def __init__(self, data_dir, *, node_executable=None, cairn_root=None, timeout=30):
        self.data_dir = str(pathlib.Path(data_dir).resolve())
        self.node = node_executable or "node"
        self.cairn_root = str(
            pathlib.Path(cairn_root)
            if cairn_root
            else pathlib.Path(__file__).resolve().parents[3] / "apps" / "cairn"
        )
        self.timeout = int(timeout)

    def _env(self) -> dict:
        env = dict(os.environ)
        for key in list(env):
            if key.startswith("SCHEDULE_LOOP") or key in {
                "COLLAB_CONFIG_PATH", "UNIVERSITY_OS_DATA", "UOS_DATA_DIR",
            }:
                env.pop(key, None)
        env["PLANNER_DATA_DIR"] = self.data_dir
        return env

    def call(self, command: str, input_payload: dict | None = None) -> dict:
        proc = subprocess.run(
            [self.node, str(pathlib.Path(self.cairn_root) / "bin" / "task2-owner.mjs")],
            input=json.dumps({
                "command": str(command),
                "input": input_payload if isinstance(input_payload, dict) else {},
            }, ensure_ascii=False),
            text=True,
            capture_output=True,
            encoding="utf-8",
            cwd=self.cairn_root,
            env=self._env(),
            timeout=self.timeout,
        )
        try:
            payload = json.loads((proc.stdout or "").strip() or "{}")
        except json.JSONDecodeError as exc:
            raise Task2ApiError(
                "Cairn Task 2 owner API returned invalid JSON",
                code="INVALID_CAIRN_RESPONSE",
                detail={"exit_code": proc.returncode, "stderr": (proc.stderr or "")[-500:]},
            ) from exc
        if proc.returncode != 0 or payload.get("ok") is False:
            raise Task2ApiError(
                str(payload.get("error") or "Cairn Task 2 owner API failed"),
                code=str(payload.get("code") or "CAIRN_OWNER_ERROR"),
            )
        return payload.get("data")


class Task2RelayCoordinator:
    """Coordinates one external SourceEvent through the UOS transaction facade."""

    def __init__(self, uos_client: Task2UosClient, cairn_client: CairnTask2Client | None = None):
        self.uos = uos_client
        self.cairn = cairn_client

    def coordinate_source(
        self,
        source_event_id: str,
        *,
        approval_decision: str = "",
        approval_reason: str = "",
        revision_overrides: dict | None = None,
    ) -> dict:
        if self.cairn is None:
            raise Task2ApiError("Cairn owner client is not configured", code="CAIRN_CLIENT_MISSING")
        context = self.cairn.call("get_resolution_context", {"source_event_id": source_event_id})
        if not isinstance(context, dict):
            raise Task2ApiError("Cairn resolution context is unavailable", code="CONTEXT_NOT_FOUND")
        return self.coordinate(
            context["source_event"],
            context.get("resolution") or {},
            correlation_id=str(context.get("correlation_id") or ""),
            approval_decision=approval_decision,
            approval_reason=approval_reason,
            revision_overrides=revision_overrides,
        )

    def coordinate(
        self,
        source_event: dict,
        resolution: dict | None = None,
        *,
        correlation_id: str = "",
        approval_decision: str = "",
        approval_reason: str = "",
        revision_overrides: dict | None = None,
    ) -> dict:
        submitted = self.uos.call("submit_source_event", {
            "source_event": source_event,
            "resolution": resolution or {},
            **({"correlation_id": correlation_id} if correlation_id else {}),
        })
        result = submitted.get("data") if isinstance(submitted.get("data"), dict) else submitted
        # The API's submit response is the result object itself; tolerate either
        # envelope while keeping all state reads on the API boundary.
        if result is submitted:
            result = submitted
        change = result.get("change_set")
        if not isinstance(change, dict):
            raise Task2ApiError("Task 2 API omitted change_set", code="INVALID_OWNER_RESPONSE")
        change_set_id = change["change_set_id"]
        if change["status"] == "AWAITING_APPROVAL":
            if not approval_decision:
                return {
                    "ok": True,
                    "status": "AWAITING_APPROVAL",
                    "change_set": change,
                    "correlation_id": change["correlation_id"],
                }
            decided = self.uos.call("decide_approval", {
                "change_set_id": change_set_id,
                "decision": approval_decision,
                "actor": "relay-coordinator",
                "reason": approval_reason,
            })
            change = decided["change_set"]
            if change["status"] == "REJECTED":
                return {
                    "ok": True,
                    "status": "REJECTED",
                    "change_set": change,
                    "correlation_id": change["correlation_id"],
                }
        if change["status"] in {"NEEDS_CONTEXT", "REJECTED", "CANCELLED"}:
            return {
                "ok": True,
                "status": change["status"],
                "change_set": change,
                "correlation_id": change["correlation_id"],
            }
        executed = self.uos.call("execute", {
            "change_set_id": change_set_id,
            "revision_overrides": revision_overrides or {},
            "actor": "relay-coordinator",
        })
        final = executed["change_set"]
        return {
            "ok": True,
            "status": final["status"],
            "change_set": final,
            "receipts": executed.get("receipts") or [],
            "verifications": executed.get("verifications") or [],
            "correlation_id": final["correlation_id"],
        }

    def resume(self, change_set_id: str, *, revision_overrides: dict | None = None) -> dict:
        executed = self.uos.call("execute", {
            "change_set_id": change_set_id,
            "revision_overrides": revision_overrides or {},
            "actor": "relay-coordinator",
        })
        return {
            "ok": True,
            "status": executed["change_set"]["status"],
            "change_set": executed["change_set"],
            "receipts": executed.get("receipts") or [],
            "verifications": executed.get("verifications") or [],
            "correlation_id": executed["change_set"]["correlation_id"],
        }

    def read(self, change_set_id: str) -> dict:
        return self.uos.call("read_change_set", {"change_set_id": change_set_id})


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="task2-relay-coordinator")
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--python", default="")
    parser.add_argument("--cairn-data-dir", default="")
    parser.add_argument("--node", default="node")
    args = parser.parse_args(argv)
    request = json.loads(sys.stdin.read() or "{}")
    action = str(request.get("action") or "coordinate")
    client = Task2UosClient(
        args.data_dir,
        python_executable=args.python or sys.executable,
    )
    cairn_client = (
        CairnTask2Client(args.cairn_data_dir, node_executable=args.node)
        if args.cairn_data_dir else None
    )
    coordinator = Task2RelayCoordinator(client, cairn_client)
    try:
        if action == "coordinate_source":
            result = coordinator.coordinate_source(
                str(request.get("source_event_id") or ""),
                approval_decision=str(request.get("approval_decision") or ""),
                approval_reason=str(request.get("approval_reason") or ""),
                revision_overrides=request.get("revision_overrides") or {},
            )
        elif action == "coordinate":
            result = coordinator.coordinate(
                request.get("source_event") or {},
                request.get("resolution") or {},
                correlation_id=str(request.get("correlation_id") or ""),
                approval_decision=str(request.get("approval_decision") or ""),
                approval_reason=str(request.get("approval_reason") or ""),
                revision_overrides=request.get("revision_overrides") or {},
            )
        elif action == "resume":
            result = coordinator.resume(
                str(request.get("change_set_id") or ""),
                revision_overrides=request.get("revision_overrides") or {},
            )
        elif action == "read":
            result = coordinator.read(str(request.get("change_set_id") or ""))
        else:
            raise Task2ApiError(f"unsupported coordinator action: {action}", code="UNSUPPORTED_ACTION")
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except Task2ApiError as exc:
        print(json.dumps({
            "ok": False,
            "code": exc.code,
            "error": str(exc),
            "detail": exc.detail,
        }, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
