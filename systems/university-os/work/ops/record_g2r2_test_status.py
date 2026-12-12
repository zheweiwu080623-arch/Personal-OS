"""Record the final G2-R2 offline-test count without changing protocol v3."""
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from university_os.research import ResearchWorkspace  # noqa: E402


DATA_DIR = REPO / "personal"
PROTOCOL_ID = "rprot_51102a7ff0d9"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", default=str(DATA_DIR))
    parser.add_argument("--protocol-id", default=PROTOCOL_ID)
    parser.add_argument("--total", type=int, default=15)
    args = parser.parse_args()
    if args.total < 1:
        raise SystemExit("--total must be positive")

    workspace = ResearchWorkspace(Path(args.data_dir))
    current = next(
        (
            row
            for row in workspace.state()["protocols"]
            if row["id"] == args.protocol_id
        ),
        None,
    )
    if current is None:
        raise SystemExit(f"protocol not found: {args.protocol_id}")
    metadata = copy.deepcopy(current.get("implementation_metadata") or {})
    offline = metadata.get("offline_tests") or {}
    if (
        offline.get("status") == "PASS"
        and int(offline.get("total") or 0) == args.total
        and offline.get("scientific_result") is False
    ):
        print(
            json.dumps(
                {
                    "changed": False,
                    "protocol_id": args.protocol_id,
                    "protocol_version": current["version"],
                    "offline_tests": offline,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    before_version = int(current["version"])

    def mutate(state):
        protocol = next(
            row
            for row in state["protocols"]
            if row["id"] == args.protocol_id
        )
        implementation_metadata = copy.deepcopy(
            protocol.get("implementation_metadata") or {}
        )
        implementation_metadata["offline_tests"] = {
            "status": "PASS",
            "total": args.total,
            "scientific_result": False,
        }
        protocol["implementation_metadata"] = implementation_metadata
        return copy.deepcopy(protocol)

    updated, _ = workspace.storage.mutate(
        mutate,
        lambda row, _state: {
            "event_type": "research.protocol.test_status.updated",
            "project_id": row["project_id"],
            "payload": {
                "protocol_id": args.protocol_id,
                "protocol_version": row["version"],
                "offline_tests": row["implementation_metadata"]["offline_tests"],
            },
        },
    )
    if int(updated["version"]) != before_version:
        raise SystemExit("protocol version changed unexpectedly")
    print(
        json.dumps(
            {
                "changed": True,
                "protocol_id": updated["id"],
                "protocol_version": updated["version"],
                "offline_tests": updated["implementation_metadata"]["offline_tests"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
