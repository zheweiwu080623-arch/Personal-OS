from __future__ import annotations

import json
import math
import pathlib
import sys
import tempfile
import threading
import unittest
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config  # noqa: E402
from university_os.research_retrieval.dataset import load_longmemeval  # noqa: E402
from university_os.research_retrieval.download import (  # noqa: E402
    _download_once,
    download_longmemeval_s,
    download_preflight,
    verify_downloaded_file,
)
from university_os.research_retrieval.folds import build_fold_manifest  # noqa: E402
from university_os.research_retrieval.indexes import (  # noqa: E402
    BM25Retriever,
    FixedHybridRetriever,
    StructureEventRetriever,
    enforce_token_budget,
)
from university_os.research_retrieval.metrics import (  # noqa: E402
    binary_ndcg_at_k,
    cluster_bootstrap_mean_ci,
    evidence_recall_at_k,
)
from university_os.research_retrieval.router import (  # noqa: E402
    DeterministicQueryRouter,
    choose_strategy,
    extract_query_features,
)
from university_os.research_retrieval.runner import (  # noqa: E402
    build_preflight,
    record_completed_research_run,
    run_experiment,
)
from university_os.research import ResearchWorkspace  # noqa: E402


FIXTURE = (
    pathlib.Path(__file__).resolve().parent
    / "fixtures"
    / "research_retrieval"
    / "test_only_synthetic_longmemeval_s.json"
)
ORACLE = (
    pathlib.Path(__file__).resolve().parent.parent.parent
    / "cairn"
    / "data"
    / "research-datasets"
    / "longmemeval-oracle"
    / "longmemeval_oracle.json"
)


class ResearchRetrievalTests(unittest.TestCase):
    def setUp(self):
        config.scratch_dir().mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(
            prefix="uos-g2r2-retrieval-",
            dir=str(config.scratch_dir()),
        )
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.dataset = load_longmemeval(FIXTURE)

    def query(self, question_id: str):
        return next(row for row in self.dataset.instances if row.question_id == question_id)

    def test_fixture_is_explicitly_test_only_and_preserves_original_text(self):
        self.assertEqual(
            self.dataset.fixture_status,
            "TEST_ONLY_SYNTHETIC_FIXTURE",
        )
        self.assertEqual(len(self.dataset.instances), 8)
        self.assertEqual(len(self.dataset.abstentions), 1)
        query = self.query("q_update_address")
        self.assertEqual(query.evidence_session_ids, ("s_address_new",))
        self.assertIn("moved from Tokyo to Seattle", query.turns[2].text)
        self.assertEqual(len({turn.turn_id for turn in query.turns}), len(query.turns))

    def test_bm25_is_lossless_and_retrieves_expected_session(self):
        query = self.query("q_sprint_deadline")
        retriever = BM25Retriever()
        retriever.build(query)
        output = retriever.retrieve(query.question, budget=8192)
        self.assertIn("s_sprint_update", output.retrieved_session_ids[:2])
        self.assertTrue(all(item.text for item in output.evidence))
        self.assertTrue(all(item.text in [turn.text for turn in query.turns] for item in output.evidence))

    def test_structure_records_keep_exact_source_span_and_deterministic_metadata(self):
        query = self.query("q_halo_identifier")
        retriever = StructureEventRetriever()
        retriever.build(query)
        output = retriever.retrieve(query.question, budget=8192)
        record = retriever.extract_record(query.turns[0])
        self.assertEqual(
            record["event_id"],
            retriever.extract_record(query.turns[0])["event_id"],
        )
        self.assertEqual(record["source_session_id"], "s_code_anchor")
        self.assertEqual(record["exact_source_text"], query.turns[0].text)
        self.assertIn("HALO-17", record["exact_source_text"])
        self.assertIn("s_code_anchor", output.retrieved_session_ids[:2])

    def test_hybrid_rrf_deduplicates_sessions_and_breaks_ties_deterministically(self):
        query = self.query("q_project_budget")
        retriever = FixedHybridRetriever()
        retriever.build(query)
        first = retriever.retrieve(query.question, budget=8192)
        second = retriever.retrieve(query.question, budget=8192)
        self.assertEqual(first.retrieved_session_ids, second.retrieved_session_ids)
        self.assertEqual(
            len(first.retrieved_session_ids),
            len(set(first.retrieved_session_ids)),
        )

    def test_router_is_deterministic_and_uses_only_query_features(self):
        query = self.query("q_manager_relation")
        first = DeterministicQueryRouter()
        second = DeterministicQueryRouter()
        first.build(query)
        second.build(query)
        output1, trace1 = first.route(query.question)
        output2, trace2 = second.route(query.question)
        self.assertEqual(output1.retrieved_session_ids, output2.retrieved_session_ids)
        self.assertEqual(trace1.to_dict(), trace2.to_dict())
        self.assertEqual(trace1.forbidden_inputs_used, ())
        self.assertEqual(trace1.selected_strategy, "structure")
        exact = extract_query_features('What does code "HALO-17" refer to?')
        self.assertGreaterEqual(exact.quoted_anchor_count, 1)
        self.assertEqual(choose_strategy(exact)[0], "bm25")

    def test_shared_token_budget_and_no_partial_truncation(self):
        query = self.query("q_project_budget")
        for cls in (BM25Retriever, StructureEventRetriever, FixedHybridRetriever):
            retriever = cls()
            retriever.build(query)
            output = retriever.retrieve(query.question, budget=120)
            self.assertLessEqual(output.retrieved_evidence_tokens, 120)
            self.assertEqual(
                output.retrieved_evidence_tokens,
                sum(item.token_count for item in output.evidence),
            )
        ranked = BM25Retriever()
        ranked.build(query)
        compact = enforce_token_budget(
            ranked.retrieve(query.question, budget=8192).ranked_spans,
            method="test",
            budget=1,
            index_build_time_ms=0.0,
            index_storage_size_bytes=0,
        )
        self.assertEqual(compact.evidence, [])
        self.assertIsNotNone(compact.truncated_at_rank)

    def test_binary_ndcg_and_recall_definitions(self):
        relevant = ["a", "c"]
        retrieved = ["a", "b", "c", "c"]
        dcg = 1.0 + 1.0 / math.log2(4)
        idcg = 1.0 + 1.0 / math.log2(3)
        self.assertAlmostEqual(binary_ndcg_at_k(retrieved, relevant), dcg / idcg)
        self.assertEqual(evidence_recall_at_k(retrieved, relevant, 3), 1.0)
        self.assertEqual(evidence_recall_at_k(retrieved, relevant, 1), 0.5)

    def test_grouped_stratified_folds_keep_history_groups_together(self):
        manifest = build_fold_manifest(self.dataset.instances, fold_count=5)
        group_folds = {}
        for row in manifest["records"]:
            group_folds.setdefault(row["history_group_id"], set()).add(row["fold_id"])
        self.assertTrue(all(len(folds) == 1 for folds in group_folds.values()))
        abstention = next(row for row in manifest["records"] if row["question_id"].endswith("_abs"))
        self.assertEqual(abstention["stratum"], "abstention")
        self.assertFalse(abstention["scoreable"])

    def test_cluster_bootstrap_is_deterministic_and_group_aware(self):
        groups = {"g1": [0.1, 0.2], "g2": [0.3], "g3": [0.0, 0.4]}
        first = cluster_bootstrap_mean_ci(groups, replicates=200, seed=17)
        second = cluster_bootstrap_mean_ci(groups, replicates=200, seed=17)
        self.assertEqual(first, second)
        self.assertEqual(first["resampling_unit"], "history_group_id")
        self.assertLessEqual(first["ci_low"], first["estimate"])
        self.assertGreaterEqual(first["ci_high"], first["estimate"])

    def test_fixture_runner_produces_immutable_run_with_manifest_hashes(self):
        result = run_experiment(
            dataset_path=FIXTURE,
            output_root=self.root,
            fixture=True,
            command="unit-test fixture",
        )
        run_dir = pathlib.Path(result["run_dir"])
        self.assertTrue((run_dir / "RUN_RESULT.json").is_file())
        self.assertTrue((run_dir / "per_question.jsonl").is_file())
        self.assertTrue((run_dir / "FOLD_MANIFEST.json").is_file())
        manifest = json.loads((run_dir / "RUN_MANIFEST.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["fixture_status"], "TEST_ONLY_SYNTHETIC_FIXTURE")
        self.assertEqual(manifest["exit_status"], "COMPLETED")
        self.assertTrue(manifest["artifact_hashes"])
        self.assertEqual(result["result_status"], "INCONCLUSIVE")
        second = run_experiment(
            dataset_path=FIXTURE,
            output_root=self.root,
            fixture=True,
            command="unit-test fixture",
        )
        self.assertNotEqual(run_dir, pathlib.Path(second["run_dir"]))

    def test_failed_run_is_preserved(self):
        with mock.patch(
            "university_os.research_retrieval.runner.evaluate_dataset",
            side_effect=RuntimeError("synthetic test failure"),
        ):
            with self.assertRaises(RuntimeError):
                run_experiment(
                    dataset_path=FIXTURE,
                    output_root=self.root,
                    fixture=True,
                    command="unit-test failure",
                )
        run_dirs = sorted(self.root.glob("TEST_ONLY_synthetic_*"))
        self.assertEqual(len(run_dirs), 1)
        self.assertTrue((run_dirs[0] / "RUN_FAILED.json").is_file())
        manifest = json.loads((run_dirs[0] / "RUN_MANIFEST.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["exit_status"], "FAILED")

    def test_preflight_and_download_gate_do_not_download(self):
        preflight = build_preflight(
            dataset_path=None,
            output_path=self.root / "preflight.json",
        )
        self.assertEqual(preflight["dataset_gate"], "WAITING_FOR_DATASET_APPROVAL")
        plan = download_preflight(self.root)
        self.assertEqual(plan["expected_bytes"], 277383467)
        self.assertEqual(
            plan["expected_sha256"],
            "D6F21EA9D60A0D56F34A05B609C79C88A451D2AE03597821EA3D5A9678C3A442",
        )
        with self.assertRaises(PermissionError):
            download_longmemeval_s(self.root, approval_token="not-approved")
        self.assertFalse((self.root / "longmemeval_s_cleaned.json").exists())
        with self.assertRaises(PermissionError):
            run_experiment(
                dataset_path=self.root / "missing-real-dataset.json",
                output_root=self.root,
                fixture=False,
                approval_token="not-approved",
            )

    def test_resumable_download_and_integrity_verification_with_local_server(self):
        payload = b"TEST_ONLY_RESUMABLE_DATASET\n" * 200

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                range_header = self.headers.get("Range") or ""
                start = 0
                if range_header.startswith("bytes="):
                    start = int(range_header.split("=", 1)[1].split("-", 1)[0])
                body = payload[start:]
                self.send_response(206 if start else 200)
                self.send_header("Content-Length", str(len(body)))
                if start:
                    self.send_header(
                        "Content-Range",
                        f"bytes {start}-{len(payload) - 1}/{len(payload)}",
                    )
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_args):
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        part = self.root / "resume.bin.part"
        part.write_bytes(payload[:137])
        url = f"http://127.0.0.1:{server.server_port}/dataset"
        _download_once(url, part, len(payload))
        self.assertEqual(part.read_bytes(), payload)
        digest = __import__("hashlib").sha256(payload).hexdigest().upper()
        self.assertEqual(
            digest,
            __import__("hashlib").sha256(part.read_bytes()).hexdigest().upper(),
        )
        self.assertEqual(
            verify_downloaded_file(part, expected_size=len(payload), expected_sha256=digest)["bytes"],
            len(payload),
        )
        with self.assertRaises(ValueError):
            verify_downloaded_file(part, expected_size=len(payload), expected_sha256="0" * 64)

    def test_completed_real_run_can_be_recorded_without_overwriting(self):
        workspace = ResearchWorkspace(self.root / "uos")
        workspace.initialize()
        project = workspace.create_project({
            "title": "Agent Memory & Context Continuity",
            "research_area": "retrieval",
        })
        dataset = workspace.create_dataset({
            "project_id": project["id"],
            "title": "LongMemEval-S",
            "source_url": "https://example.invalid",
            "license": "MIT",
            "version": "v1",
            "sha256": "A" * 64,
            "privacy_classification": "PUBLIC",
            "source_state": "METADATA_RETRIEVED",
        })
        protocol = workspace.create_protocol({
            "project_id": project["id"],
            "objective": "Fixture integration test",
            "dataset_ref": dataset["id"],
            "status": "DRAFT",
        })
        fixture_result = run_experiment(
            dataset_path=FIXTURE,
            output_root=self.root / "fixture-run",
            fixture=True,
            command="fixture integration test",
        )
        recorded = record_completed_research_run(
            workspace,
            project_id=project["id"],
            protocol_id=protocol["id"],
            result=fixture_result,
        )
        self.assertEqual(recorded["status"], "COMPLETED")
        self.assertEqual(len(workspace.state()["runs"]), 1)
        self.assertEqual(
            len(workspace.state()["runs"][0]["artifact_hashes"]),
            4,
        )

    def test_longmemeval_oracle_schema_only_when_available(self):
        if not ORACLE.is_file():
            self.skipTest("Oracle snapshot is not installed")
        oracle = load_longmemeval(ORACLE)
        self.assertEqual(len(oracle.instances), 500)
        self.assertEqual(len(oracle.abstentions), 30)
        self.assertEqual(oracle.schema_report["records"], 500)
        self.assertEqual(oracle.schema_report["answerable_records"], 470)


if __name__ == "__main__":
    unittest.main()
