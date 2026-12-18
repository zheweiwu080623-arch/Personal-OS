"""JSON-stdin owner/transaction API for Task 2 Phase 1.

Relay uses this process boundary instead of opening University OS private
files. The API exposes typed owner commands and the Transaction Domain facade.
"""

from __future__ import annotations

import argparse
import json
import sys

from .learning import LearningError, LearningWorkspace
from .learning_portfolio import LearningPortfolio
from .task2_contracts import Task2Error
from .task2_transactions import Task2TransactionDomain


def _dispatch(domain: Task2TransactionDomain, request: dict) -> dict:
    command = str(request.get("command") or "").strip()
    payload = request.get("input") if isinstance(request.get("input"), dict) else {}
    if command == "submit_source_event":
        return domain.submit_source_event(payload)
    if command == "decide_approval":
        return domain.decide_approval(
            str(payload.get("change_set_id") or ""),
            str(payload.get("decision") or ""),
            actor=str(payload.get("actor") or "user"),
            reason=str(payload.get("reason") or ""),
        )
    if command == "execute":
        return domain.execute(
            str(payload.get("change_set_id") or ""),
            revision_overrides=payload.get("revision_overrides") or {},
            actor=str(payload.get("actor") or "transaction-domain"),
        )
    if command == "read_change_set":
        data = domain.read_change_set(str(payload.get("change_set_id") or ""))
        return {"ok": data is not None, "transaction": data}
    if command == "owner_command":
        owner_command = payload.get("command") if isinstance(payload.get("command"), dict) else {}
        if owner_command.get("owner") == "uos.learning":
            return domain.learning.apply_command(owner_command)
        if owner_command.get("owner") == "uos.calendar":
            return domain.calendar.apply_command(owner_command)
        raise Task2Error("unsupported direct owner command", code="OWNER_UNAVAILABLE")
    if command == "get_assignment":
        return {"ok": True, "data": domain.learning.read_assignment(str(payload.get("assignment_id") or ""))}
    if command == "get_examination":
        return {"ok": True, "data": domain.learning.read_examination(str(payload.get("examination_id") or ""))}
    if command == "get_calendar_event":
        return {"ok": True, "data": domain.calendar.get_event(str(payload.get("event_id") or ""))}
    if command == "find_calendar_event":
        return {
            "ok": True,
            "data": domain.calendar.find_external_event(
                str(payload.get("source_system") or "canvas"),
                str(payload.get("external_id") or ""),
                str(payload.get("kind") or "examination"),
            ),
        }
    if command == "list_calendar_events":
        return {"ok": True, "data": domain.calendar.list_events(
            include_cancelled=bool(payload.get("include_cancelled", True))
        )}
    if command == "list_learning_assessments":
        return {
            "ok": True,
            "data": {
                "assignments": domain.learning.list_assignments(
                    course_offering_id=str(payload.get("course_offering_id") or "")
                ),
                "examinations": domain.learning.list_examinations(
                    course_offering_id=str(payload.get("course_offering_id") or "")
                ),
            },
        }
    if command == "bootstrap_learning_course":
        portfolio = LearningPortfolio(domain.learning_workspace)
        portfolio.bootstrap()
        created = portfolio.add_course({
            "course_code": str(payload.get("course_code") or "TASK2-101"),
            "name": str(payload.get("name") or "Task 2 Integration Course"),
            "semester": str(payload.get("semester") or "FA26"),
        })
        return {"ok": True, "data": created}
    if command == "ping":
        return {"ok": True, "data": {"owner": "uos.task2", "ready": True}}
    raise Task2Error(f"unsupported command: {command or '(empty)'}", code="UNSUPPORTED_COMMAND")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="university-os-task2-api")
    parser.add_argument("--data-dir", required=True)
    args = parser.parse_args(argv)
    domain = Task2TransactionDomain(args.data_dir)
    try:
        request = json.loads(sys.stdin.read() or "{}")
        if not isinstance(request, dict):
            raise Task2Error("request must be a JSON object", code="INVALID_REQUEST")
        result = _dispatch(domain, request)
        print(json.dumps({"ok": result.get("ok", True), **result}, ensure_ascii=False))
        return 0 if result.get("ok", True) else 1
    except (Task2Error, LearningError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({
            "ok": False,
            "error": str(exc),
            "code": str(getattr(exc, "code", type(exc).__name__)),
        }, ensure_ascii=False))
        return 1
    finally:
        domain.close()


if __name__ == "__main__":
    raise SystemExit(main())
