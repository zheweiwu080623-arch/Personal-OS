from __future__ import annotations

import datetime as dt
import pathlib
import sys
import tempfile
import unittest
from types import SimpleNamespace

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config, observations
from university_os.evidence.adapters.filesystem import FilesystemAdapter
from university_os.integration import attention_inputs
from university_os.orchestrator import build_services
from university_os.protocol import context_packet, external_tasks
from university_os.scheduling import (
    EXPIRED, PENDING, ScheduleProposalStore,
)

TZ = dt.timezone(dt.timedelta(hours=8))


class P0OperationalTruthTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="uos-p0-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)

    def test_external_tasks_keep_total_and_page_separate(self):
        class FakeCairn:
            def tasks(self, status="open", q="", limit=30):
                return {"ok": True, "data": {
                    "schema": "mcp.tasks.v1", "at": "2026-11-03T00:00:00Z",
                    "total_count": 176, "returned_count": 10, "page_size": 10,
                    "truncated": True, "count": 176,
                    "tasks": [{"id": f"id-{i}", "title": f"task {i}",
                               "status": "todo", "priority": 2} for i in range(10)],
                }}

        view = external_tasks.cairn_tasks(SimpleNamespace(cairn=FakeCairn()), limit=10)
        self.assertTrue(view["available"])
        self.assertEqual(view["count"], 176)
        self.assertEqual(view["total_count"], 176)
        self.assertEqual(view["returned_count"], 10)
        self.assertEqual(view["shown"], 10)
        self.assertTrue(view["truncated"])
        self.assertTrue(all(item["external_id"] for item in view["items"]))

    def test_missing_filesystem_root_is_not_available(self):
        missing = self.dir / "does-not-exist"
        adapter = FilesystemAdapter({
            "id": "fs:test", "scope": {"dirs": [str(missing)]},
        })
        info = adapter.discover()
        self.assertFalse(info["available"])
        self.assertIn("目录不存在", info["detail"])

    def test_schedule_proposal_expires_without_becoming_a_user_commitment(self):
        store = ScheduleProposalStore(self.dir)
        store.put({
            "id": "sch_old", "schema": "uos.schedule_proposal.v1",
            "task_ref": "ext:cairn:task:1", "title": "old",
            "authority": "SYSTEM_PROPOSED", "status": PENDING,
            "proposed_date": "2000-01-01", "proposed_window": "09:00-09:45",
            "created_at": "2000-01-01T00:00:00+08:00", "history": [],
        })
        row = store.get("sch_old")
        self.assertEqual(row["status"], EXPIRED)
        self.assertTrue(row["expires_at"].endswith("+08:00"))
        with self.assertRaises(ValueError):
            store.confirm("sch_old", by="user")
        summary = store.summary()
        self.assertEqual(summary["expired"], 1)

    def test_low_relevance_is_advisory_and_visible_to_cairn(self):
        svc = build_services(self.dir, with_adapters=False)
        store = observations.ObservationStore(self.dir)
        row = store.ingest_evidence({
            "id": "ev_low", "source": "mail:test", "source_type": "EMAIL",
            "subject": "今天中午吃什么", "event": "mail_received",
            "confidence": "LOW", "timestamp": "2026-11-03T00:00:00+08:00",
            "created_at": "2026-11-03T00:00:00+08:00", "data": {},
        })
        self.assertEqual(row["status"], observations.ACTIVE)
        self.assertEqual(row["relevance_role"], "advisory")
        self.assertEqual(row["cognitive_assessment_owner"], "Cairn")
        feed = attention_inputs(svc)
        self.assertTrue(any(item["id"] == row["id"] for item in feed["data"]["items"]))

    def test_context_packet_exposes_data_quality_and_ownership(self):
        svc = build_services(self.dir, with_adapters=False)
        svc.sources.register(
            "fs:missing", source_type="FILESYSTEM", adapter="filesystem",
            scope={"dirs": [str(self.dir / "missing-root")]})
        svc.sources.touch(
            "fs:missing", "missing root", status="unavailable",
            error="missing root", success=False)
        packet = context_packet.build(svc, "看一下我的状态", allow_sync=False)
        self.assertIn("actual", packet["data_quality"])
        self.assertIn("stale", packet["data_quality"])
        self.assertIn("unknown", packet["data_quality"])
        self.assertEqual(packet["data_quality"]["stale"], [])
        unavailable = packet["data_quality"]["unavailable"]
        self.assertEqual([row["source_id"] for row in unavailable], ["fs:missing"])
        self.assertEqual(unavailable[0]["status"], "unavailable")
        self.assertEqual(unavailable[0]["reason"], "missing root")
        self.assertTrue(any("fs:missing" in item for item in packet["unknowns"]))
        self.assertEqual(packet["state_ownership"]["goals"]["canonical_owner"],
                         "University OS / User")
        self.assertEqual(packet["state_ownership"]["projects"]["canonical_owner"],
                         "University OS / User")
        self.assertIn("Cairn", packet["state_ownership"]["tasks"]["canonical_owner"])

    def _register_freshness_source(self, svc, source_id, *, status="ok", age_days=0,
                                   reason=""):
        svc.sources.register(
            source_id, source_type="GIT", adapter="git",
            scope={"repo": str(self.dir / source_id)})
        rec = svc.sources.get(source_id)
        observed = (dt.datetime.now(dt.timezone.utc)
                    - dt.timedelta(days=age_days)).isoformat(timespec="seconds")
        rec.update({
            "last_pull": observed if status in ("ok", "empty", "stale") else "",
            "last_success_at": observed if status in ("ok", "empty", "stale") else "",
            "last_attempt_at": observed,
            "last_status": status,
            "last_result": reason,
            "last_error": reason if status not in ("ok", "empty", "stale") else "",
        })
        svc.sources.col.put(rec)

    def test_data_quality_stale_is_structured_and_never_marks_fresh_source_stale(self):
        svc = build_services(self.dir, with_adapters=False)
        self._register_freshness_source(
            svc, "git:stale", age_days=2, reason="last successful import")
        self._register_freshness_source(svc, "git:fresh")

        packet = context_packet.build(svc, "看一下我的状态", allow_sync=False)

        self.assertEqual(
            packet["data_quality"]["stale"],
            [{
                "source_id": "git:stale",
                "status": "stale",
                "time": svc.sources.get("git:stale")["last_pull"],
                "reason": "last successful import",
            }],
        )
        self.assertEqual(packet["data_quality"]["actual"][2]["fresh_count"], 1)
        self.assertNotIn(
            "git:fresh",
            [row["source_id"] for row in packet["data_quality"]["stale"]],
        )

    def test_data_quality_stale_is_explicitly_empty_without_stale_sources(self):
        svc = build_services(self.dir, with_adapters=False)
        self._register_freshness_source(svc, "git:fresh")

        packet = context_packet.build(svc, "看一下我的状态", allow_sync=False)

        self.assertEqual(packet["data_quality"]["stale"], [])
        self.assertEqual(packet["data_quality"]["actual"][2]["fresh_count"], 1)

    def test_data_quality_preserves_unavailable_offline_disabled_error_and_unknown(self):
        svc = build_services(self.dir, with_adapters=False)
        cases = {
            "git:unavailable": "unavailable",
            "git:offline": "offline",
            "git:error": "error",
            "git:unknown": "unknown",
        }
        for source_id, status in cases.items():
            self._register_freshness_source(
                svc, source_id, status=status, reason=f"{status} reason")
        self._register_freshness_source(
            svc, "git:disabled", status="ok", reason="disabled reason")
        svc.sources.set_enabled("git:disabled", False)
        self._register_freshness_source(svc, "git:stale", age_days=2)

        packet = context_packet.build(svc, "看一下我的状态", allow_sync=False)
        quality = packet["data_quality"]

        self.assertEqual([row["source_id"] for row in quality["stale"]], ["git:stale"])
        unavailable = {row["source_id"]: row["status"] for row in quality["unavailable"]}
        self.assertEqual(unavailable, {
            "git:unavailable": "unavailable",
            "git:offline": "offline",
            "git:disabled": "disabled",
            "git:error": "error",
        })
        self.assertNotIn("git:unknown", unavailable)
        self.assertTrue(any("git:unknown" in item for item in quality["unknown"]))
        self.assertNotIn("git:stale", unavailable)


if __name__ == "__main__":
    unittest.main()
