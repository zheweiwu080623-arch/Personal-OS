"""Create a synthetic file + Canvas change and emit the read-only attention feed."""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import integration, observations  # noqa: E402
from university_os.orchestrator import build_services  # noqa: E402


class FakeCanvasCairn:
    title = "MATH1860J · E2E Assignment"

    def __init__(self):
        self.state = "unsubmitted"

    def health(self):
        return {"ok": True}

    def connector_data(self, connector_id):
        return {
            "ok": True,
            "data": [{
                "kind": "task",
                "external_id": "97780-2299",
                "title": self.title,
                "due_at": "2026-10-24T20:00:00+08:00",
                "url": "https://canvas.example/assignments/2299",
                "payload": {"course": "MATH1860J", "submit_state": self.state},
                "is_deleted": 0,
            }],
        }

    def tasks_full(self, limit=300):
        return {"ok": True, "data": {"tasks": [{
            "id": "e2e-cairn-task",
            "title": self.title,
            "source": "connector:canvas",
        }]}}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    data_dir = pathlib.Path(args.data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    svc = build_services(data_dir, with_adapters=False)
    cairn = FakeCanvasCairn()
    svc.sync.cairn = cairn
    course = data_dir / "e2e-course"
    course.mkdir()
    report = course / "report.md"
    report.write_text("# synthetic progress", encoding="utf-8")
    local_task = svc.plan.add_task("E2E file-backed task")
    svc.sources.register(
        "fs:e2e", source_type="FILESYSTEM", adapter="filesystem",
        scope={"paths": [str(report)], "debounce_seconds": 0,
               "tasks": {str(report): local_task["id"]}},
    )
    svc.sources.register(
        "cairn:canvas", source_type="EXTERNAL_API", adapter="cairn-canvas",
        scope={"connectors": ["canvas"], "max_assignments": 10},
    )
    first = observations.observe(svc)
    time.sleep(0.02)
    report.write_text("# synthetic progress, now submitted", encoding="utf-8")
    cairn.state = "submitted"
    second = observations.observe(svc)
    feed = integration.build(svc, "attention_inputs", limit=50)
    rows = feed["data"]["items"]
    canvas = next(row for row in rows
                  if row.get("canonical_item_id") == "canvas:97780-2299")
    filesystem = next(row for row in rows
                      if str(row.get("canonical_item_id") or "").startswith("filesystem:"))
    payload = {
        "schema": "uos.world_observation_e2e.v1",
        "fixture": {
            "canvas_title": cairn.title,
            "canvas_external_id": "97780-2299",
            "file_task_id": local_task["id"],
        },
        "runs": [first["run_id"], second["run_id"]],
        "feed": feed,
    }
    pathlib.Path(args.out).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "ok": canvas["status"] == "RESOLVED"
              and len(canvas["evidence_refs"]) >= 2
              and filesystem["change_type"] == "modified",
        "canvas_canonical_id": canvas["canonical_item_id"],
        "canvas_evidence_refs": canvas["evidence_refs"],
        "filesystem_canonical_id": filesystem["canonical_item_id"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
