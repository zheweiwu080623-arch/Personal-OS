"""Create deterministic, sanitized Day 3 receipts from a disposable service."""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config, workflow_runner  # noqa: E402
from university_os.orchestrator import build_services  # noqa: E402
from university_os.workflow_runtime import WorkflowRuntimeStore  # noqa: E402


def main(out_path: str) -> int:
    with tempfile.TemporaryDirectory(prefix="uos-day3-receipts-",
                                     dir=str(config.scratch_dir())) as tmp:
        svc = build_services(pathlib.Path(tmp), with_adapters=False)
        original = workflow_runner.WORKFLOWS["world_observation_loop"]
        state = {"fail": True}

        def fixture(svc, *, date=""):
            if state["fail"]:
                raise ConnectionError("transient fixture dependency unavailable")
            return {"report_path": "", "markdown": "", "data": {},
                    "actions_proposed": []}

        workflow_runner.WORKFLOWS["world_observation_loop"] = fixture
        try:
            for minute in (0, 1, 2):
                workflow_runner.run(
                    svc, "world_observation_loop",
                    scheduled_at=f"2026-11-18T12:{minute:02d}:00+08:00",
                    managed=True,
                )
            state["fail"] = False
            workflow_runner.run(
                svc, "world_observation_loop",
                scheduled_at="2026-11-18T12:03:00+08:00",
                managed=True, manual_recovery=True,
                recovery_reason="Day 3 deterministic recovery receipt",
                principal="day3-test",
            )
            runtime = WorkflowRuntimeStore(svc.data_dir)
            receipts = runtime.receipts_tail("world_observation_loop", 10)
            payload = {
                "schema": "uos.day3.sanitized_receipts.v1",
                "scope": "disposable fixture; no personal data",
                "receipts": receipts,
                "final_projection": runtime.projection(
                    "world_observation_loop", read_only=True
                ),
            }
        finally:
            workflow_runner.WORKFLOWS["world_observation_loop"] = original
    path = pathlib.Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"ok": True, "receipts": len(receipts), "path": str(path)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
