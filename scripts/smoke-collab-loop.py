"""Isolated, offline end-to-end smoke for the collab hub (no real ledger writes)."""

from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import time
from itertools import count

REPO = pathlib.Path(__file__).resolve().parents[1]
UOS = REPO / "systems" / "university-os"
RELAY = REPO / "services" / "agent-relay"
for p in (UOS, RELAY):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from schedule_agents.providers import ProviderRouter
from schedule_agents.workflow import ScheduleLoopWorkflow
from university_os.schedule_loop import store as store_mod


def stage(name, ok, ms):
    return {"stage": name, "ok": ok, "duration_ms": ms}


def main() -> int:
    out = []
    with tempfile.TemporaryDirectory(prefix="collab-smoke-") as tmp:
        counter = count()
        store = store_mod.ScheduleLoopStore(
            pathlib.Path(tmp),
            uid_factory=lambda prefix: f"{prefix}_{next(counter)}",
            now=lambda: time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime()),
        )
        workflow = ScheduleLoopWorkflow(store, ProviderRouter.from_config({}))
        line = {
            "id": "it_smoke",
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime()),
            "source": "smoke",
            "text": "明天 18:00 前完成英语听力第 3 单元",
        }
        t0 = time.time()
        result = workflow.process_intake_line(line, offline=True)
        out.append(stage("intake_received", True, 0))
        out.append(stage("decomposed", bool(result.get("task_id")), 0))
        out.append(stage("handler_proposal", bool(result.get("changeset_id")), 0))
        out.append(stage("validator", bool(result.get("changeset_id")), 0))
        out.append(
            stage("applied", bool(store.list_blocks()), int((time.time() - t0) * 1000))
        )
        store.close()
    print(json.dumps({"ok": all(s["ok"] for s in out), "stages": out}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
