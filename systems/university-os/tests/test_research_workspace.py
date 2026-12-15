from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config  # noqa: E402
from university_os.research import (  # noqa: E402
    DATASET_APPROVAL_TOKEN,
    ResearchValidationError,
    ResearchWorkspace,
)


class ResearchWorkspaceTests(unittest.TestCase):
    def setUp(self):
        config.scratch_dir().mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(
            prefix="uos-g2r0-research-",
            dir=str(config.scratch_dir()),
        )
        self.addCleanup(self.tmp.cleanup)
        self.workspace = ResearchWorkspace(pathlib.Path(self.tmp.name))
        self.workspace.initialize()
        self.project = self.workspace.create_project({
            "title": "Agent Memory & Context Continuity",
            "research_area": "LLM agent memory",
            "motivation": "Explore evidence-backed context continuity.",
            "stage": "EXPLORATION",
            "next_action": "Inspect at least three relevant papers.",
        })

    def paper(self, **overrides):
        row = {
            "project_id": self.project["id"],
            "title": "LongMemEval: Benchmarking Chat Assistants on Long-Term Interactive Memory",
            "authors": ["Di Wu", "Hongwei Wang"],
            "publication_date": "2024-10-14",
            "year": 2024,
            "arxiv_id": "2410.10813",
            "arxiv_version": "v2",
            "url": "https://arxiv.org/abs/2410.10813v2",
            "source_state": "INSPECTED",
            "license_or_access": "arXiv public preprint",
        }
        row.update(overrides)
        return row

    def test_project_persists_and_home_exposes_idea_maturity(self):
        reopened = ResearchWorkspace(pathlib.Path(self.tmp.name))
        detail = reopened.project_detail(self.project["id"])
        self.assertEqual(detail["project"]["title"], "Agent Memory & Context Continuity")
        self.assertEqual(detail["project"]["maturity"], "IDEA_ONLY")
        self.assertEqual(reopened.home()["counts"]["projects"], 1)

    def test_literature_deduplicates_arxiv_versions_and_title(self):
        first = self.workspace.add_literature(self.paper())
        second = self.workspace.add_literature(self.paper(
            arxiv_version="v3",
            source_state="FULL_TEXT_RETRIEVED",
        ))
        by_title = self.workspace.add_literature(self.paper(
            arxiv_id="",
            title="LongMemEval — Benchmarking Chat Assistants on Long Term Interactive Memory!",
            arxiv_version="",
        ))
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(first["id"], by_title["id"])
        detail = self.workspace.project_detail(self.project["id"])
        self.assertEqual(len(detail["literature"]), 1)
        self.assertGreaterEqual(len(detail["literature"][0]["versions"]), 2)

    def test_search_candidates_do_not_count_as_imported_or_inspected(self):
        candidates = self.workspace.add_literature_candidates({
            "project_id": self.project["id"],
            "source_trace": {"query": "agent memory", "matched": 2},
            "candidates": [
                {
                    "title": "Harness the Memory",
                    "arxiv_id": "2608.15008",
                    "arxiv_version": "v2",
                    "url": "https://arxiv.org/abs/2608.15008",
                    "abstract": "",
                },
                {
                    "title": "Evaluating Memory Structure in LLM Agents",
                    "arxiv_id": "2602.11243",
                    "arxiv_version": "v4",
                    "url": "https://arxiv.org/abs/2602.11243",
                },
            ],
        })
        self.assertEqual(len(candidates), 2)
        counts = self.workspace.home()["counts"]
        self.assertEqual(counts["literature"], 0)
        self.assertEqual(counts["literature_candidates"], 2)
        self.assertEqual(counts["literature_candidates_imported"], 0)
        self.assertEqual(counts["metadata_only_literature"], 0)
        self.assertEqual(counts["inspected_literature"], 0)

        imported = self.workspace.add_literature(self.paper(
            title="Harness the Memory",
            arxiv_id="2608.15008",
            arxiv_version="v2",
            url="https://arxiv.org/abs/2608.15008",
            source_state="METADATA_RETRIEVED",
        ))
        counts = self.workspace.home()["counts"]
        self.assertEqual(counts["literature"], 1)
        self.assertEqual(counts["literature_candidates"], 2)
        self.assertEqual(counts["literature_candidates_imported"], 1)
        self.assertEqual(counts["metadata_only_literature"], 1)
        self.assertEqual(counts["inspected_literature"], 0)
        detail = self.workspace.project_detail(self.project["id"])
        linked = next(
            row for row in detail["literature_candidates"]
            if row["arxiv_id"] == imported["arxiv_id"]
        )
        self.assertEqual(linked["imported_literature_id"], imported["id"])

    def test_structured_notes_require_page_or_section_evidence(self):
        paper = self.workspace.add_literature(self.paper())
        with self.assertRaises(ResearchValidationError):
            self.workspace.record_literature_notes(paper["id"], {
                "notes": {"problem": "Long-term memory"}
            })
        noted = self.workspace.record_literature_notes(paper["id"], {
            "notes": {
                "problem": "Long-term memory is underexplored.",
                "main_contribution": "Five memory abilities and a benchmark.",
                "method": "Index, retrieval and reading framework.",
                "main_findings": "Commercial assistants lose accuracy over time.",
                "limitations": ["Benchmark questions are curated rather than observed."],
                "page_section_refs": [{
                    "location": "pp. 1-2, Abstract / Introduction",
                    "note": "States five abilities and the benchmark contribution.",
                }],
            }
        })
        self.assertEqual(noted["source_state"], "NOTES_CREATED")
        self.assertEqual(noted["notes"]["page_section_refs"][0]["location"], "pp. 1-2, Abstract / Introduction")

    def test_question_versions_and_user_decision_are_preserved(self):
        question = self.workspace.create_question({
            "project_id": self.project["id"],
            "text": "Does evidence-aware retrieval improve temporal memory accuracy?",
            "candidate_gap": "Temporal evidence continuity is not isolated.",
            "importance": "HIGH",
            "feasibility": "MEDIUM",
        })
        updated = self.workspace.update_question(question["id"], {
            "text": "Does evidence-aware retrieval improve temporal memory accuracy under fixed token budget?",
            "status": "LITERATURE_SUPPORTED",
        })
        decision = self.workspace.decide({
            "target_type": "QUESTION",
            "target_id": question["id"],
            "decision": "ACCEPTED",
            "reason": "A public benchmark and bounded pilot are available.",
        })
        detail = self.workspace.project_detail(self.project["id"])
        self.assertEqual(updated["version"], 2)
        self.assertEqual(decision["decision"], "ACCEPTED")
        self.assertEqual(detail["questions"][0]["status"], "USER_APPROVED")
        self.assertEqual(len(detail["questions"][0]["version_history"]), 1)

    def test_ready_protocol_requires_real_dataset(self):
        question = self.workspace.create_question({
            "project_id": self.project["id"],
            "text": "Pilot question",
        })
        hypothesis = self.workspace.create_hypothesis({
            "project_id": self.project["id"],
            "question_id": question["id"],
            "statement": "Evidence-aware retrieval improves temporal accuracy.",
            "expected_outcome": "Higher accuracy at comparable token cost.",
            "falsification_condition": "No improvement or worse accuracy.",
        })
        with self.assertRaises(ResearchValidationError):
            self.workspace.create_protocol({
                "project_id": self.project["id"],
                "question_id": question["id"],
                "hypothesis_id": hypothesis["id"],
                "objective": "Pilot",
                "status": "READY",
            })
        dataset = self.workspace.create_dataset({
            "project_id": self.project["id"],
            "title": "LongMemEval",
            "source_url": "https://github.com/xiaowu0162/LongMemEval",
            "license": "UNKNOWN",
            "source_state": "DISCOVERED",
            "privacy_classification": "PUBLIC",
        })
        protocol = self.workspace.create_protocol({
            "project_id": self.project["id"],
            "question_id": question["id"],
            "hypothesis_id": hypothesis["id"],
            "objective": "Pilot",
            "dataset_ref": dataset["id"],
            "dataset_version": "UNKNOWN",
            "dataset_license": "UNKNOWN",
            "baselines": ["full-context"],
            "proposed_methods": ["evidence-aware retrieval"],
            "metrics": ["accuracy"],
            "status": "BLOCKED",
        })
        self.assertEqual(protocol["status"], "BLOCKED")
        with self.assertRaises(ResearchValidationError):
            self.workspace.update_protocol(protocol["id"], {"status": "READY"})
        self.workspace.decide({
            "target_type": "PROTOCOL",
            "target_id": protocol["id"],
            "decision": "ACCEPTED",
            "reason": "User reviewed the protocol and dataset.",
        })
        ready = self.workspace.update_protocol(protocol["id"], {"status": "READY"})
        self.assertEqual(ready["status"], "READY")
        self.assertEqual(ready["version"], 2)

    def test_dataset_benchmark_role_is_versioned(self):
        dataset = self.workspace.create_dataset({
            "project_id": self.project["id"],
            "title": "LongMemEval oracle",
            "source_url": "https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned",
            "license": "MIT",
            "version": "2025-09-cleaned",
            "sha256": "A" * 64,
            "source_state": "PARSED",
            "privacy_classification": "PUBLIC",
            "benchmark_role": "DIAGNOSTIC_ORACLE",
            "record_count": 500,
            "size_bytes": 15388478,
        })
        updated = self.workspace.update_dataset(dataset["id"], {
            "assessment_status": "SUITABLE_SECONDARY",
            "assessment_reason": "Oracle history reveals evidence sessions and cannot model full-history retrieval.",
            "limitations": ["Not a substitute for LongMemEval-S."],
        })
        self.assertEqual(updated["record_version"], 2)
        self.assertEqual(updated["benchmark_role"], "DIAGNOSTIC_ORACLE")
        self.assertEqual(updated["assessment_status"], "SUITABLE_SECONDARY")
        self.assertEqual(len(updated["version_history"]), 1)

    def test_gap_and_hypothesis_updates_preserve_versions(self):
        question = self.workspace.create_question({
            "project_id": self.project["id"],
            "text": "Candidate question",
        })
        gap = self.workspace.create_gap({
            "project_id": self.project["id"],
            "question_id": question["id"],
            "statement": "Initial candidate gap",
            "what_papers_accomplished": "Multiple memory substrates evaluated.",
            "observed_limitation": "Routing remains uncertain.",
        })
        updated_gap = self.workspace.update_gap(gap["id"], {
            "status": "INSUFFICIENT_EVIDENCE",
            "contradicting_evidence": ["Harness evaluates a query-level router."],
        })
        hypothesis = self.workspace.create_hypothesis({
            "project_id": self.project["id"],
            "question_id": question["id"],
            "statement": "Question features can improve substrate routing.",
            "expected_outcome": "Higher retrieval recall at fixed budget.",
            "falsification_condition": "No improvement over both fixed baselines.",
        })
        updated_hypothesis = self.workspace.update_hypothesis(hypothesis["id"], {
            "resource_feasibility": "MEDIUM",
            "status": "LITERATURE_SUPPORTED",
        })
        self.assertEqual(updated_gap["version"], 2)
        self.assertEqual(updated_hypothesis["version"], 2)
        self.assertEqual(len(updated_gap["version_history"]), 1)
        self.assertEqual(len(updated_hypothesis["version_history"]), 1)

    def test_run_records_are_append_only_and_complete_runs_need_logs(self):
        question = self.workspace.create_question({
            "project_id": self.project["id"],
            "text": "Protocol question",
        })
        protocol = self.workspace.create_protocol({
            "project_id": self.project["id"],
            "question_id": question["id"],
            "objective": "Bounded pilot",
            "status": "BLOCKED",
        })
        with self.assertRaises(ResearchValidationError):
            self.workspace.record_run({
                "project_id": self.project["id"],
                "protocol_id": protocol["id"],
                "status": "COMPLETED",
            })
        first = self.workspace.record_run({
            "project_id": self.project["id"],
            "protocol_id": protocol["id"],
            "status": "BLOCKED",
            "deviations": ["dataset license is unresolved"],
        })
        second = self.workspace.record_run({
            "project_id": self.project["id"],
            "protocol_id": protocol["id"],
            "status": "BLOCKED",
            "reproduction_of": first["id"],
        })
        detail = self.workspace.project_detail(self.project["id"])
        self.assertEqual(len(detail["runs"]), 2)
        self.assertNotEqual(first["id"], second["id"])

    def test_memo_is_versioned_and_publication_keeps_hash(self):
        paper = self.workspace.add_literature(self.paper())
        self.workspace.record_literature_notes(paper["id"], {
            "notes": {
                "problem": "Long-term memory",
                "main_findings": "Accuracy drops over sustained interaction.",
                "page_section_refs": [{"location": "p. 1", "note": "Abstract"}],
            }
        })
        self.workspace.create_claim({
            "project_id": self.project["id"],
            "text": "Long-term memory needs explicit evaluation.",
            "supporting_literature_refs": [paper["id"]],
            "evidence_quality": "MEDIUM",
            "confidence": "MEDIUM",
        })
        memo1 = self.workspace.generate_memo(self.project["id"], {
            "memo_type": "RESEARCH_EXPLORATION",
        })
        memo2 = self.workspace.generate_memo(self.project["id"], {
            "memo_type": "RESEARCH_EXPLORATION",
        })
        publication = self.workspace.record_publication({
            "memo_id": memo2["id"],
            "file_name": "agent-memory.pdf",
            "file_sha256": "A" * 64,
            "size_bytes": 12345,
        })
        self.assertEqual((memo1["version"], memo2["version"]), (1, 2))
        self.assertEqual(publication["memo_version"], 2)
        self.assertEqual(publication["status"], "PUBLISHED")
        self.assertIn("## Literature evidence", memo2["markdown"])
        self.assertIn("No experiment run exists", memo2["markdown"])

    def test_decision_brief_renders_scorecard_and_dataset_roles(self):
        question = self.workspace.create_question({
            "project_id": self.project["id"],
            "text": "Which bounded pilot should be run?",
            "scorecard": {
                "importance": 4,
                "gap_support": 3,
                "feasibility": 5,
                "dataset": 4,
                "baseline": 4,
                "validity": 3,
                "cost": 1,
                "execution_risk": 2,
            },
            "score_rationale": "Cheapest pilot with real retrieval labels.",
            "recommended": True,
        })
        self.workspace.create_dataset({
            "project_id": self.project["id"],
            "title": "LongMemEval-S",
            "source_url": "https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned",
            "license": "MIT",
            "version": "2025-09-cleaned",
            "sha256": "B" * 64,
            "source_state": "METADATA_RETRIEVED",
            "privacy_classification": "PUBLIC",
            "benchmark_role": "PRIMARY",
            "assessment_status": "SUITABLE_LIMITED_PILOT",
            "assessment_reason": "Requires user approval for a 277 MB download.",
        })
        memo = self.workspace.generate_memo(self.project["id"], {
            "memo_type": "RESEARCH_DECISION_BRIEF",
            "decision_brief": {
                "field_map": {
                    "Representation": "Substrate choice is regime-dependent.",
                },
                "recommendation": "Run a retrieval-only routing pilot after download approval.",
                "user_decision": ["Approve LongMemEval-S download."],
            },
        })
        self.assertEqual(memo["memo_type"], "RESEARCH_DECISION_BRIEF")
        self.assertIn("### Candidate scorecard", memo["markdown"])
        self.assertIn(question["id"], {
            row["id"] for row in self.workspace.project_detail(self.project["id"])["questions"]
        })
        self.assertIn("SUITABLE_LIMITED_PILOT", memo["markdown"])
        self.assertIn("Updated research field map", memo["markdown"])
        self.assertEqual(
            memo["decision_brief"]["user_decision"],
            ["Approve LongMemEval-S download."],
        )

    def test_reading_card_requires_stored_page_reference_and_preserves_user_notes(self):
        paper = self.workspace.add_literature(self.paper())
        self.workspace.record_literature_notes(paper["id"], {
            "notes": {
                "page_section_refs": [{
                    "location": "p. 9, Section 5.3",
                    "note": "Retrieval analysis.",
                }],
            },
        })
        with self.assertRaises(ResearchValidationError):
            self.workspace.update_literature_reading(paper["id"], {
                "status": "TO_READ",
                "priority": "TIER_A",
                "reading_sections": [{"location": "p. 99"}],
            })
        reading = self.workspace.update_literature_reading(paper["id"], {
            "status": "READING",
            "priority": "TIER_A",
            "chinese_summary": "中文导读。",
            "reading_sections": [{
                "location": "p. 9, Section 5.3",
                "why_it_matters": "理解检索证据。",
                "questions": ["是否使用同一 token budget？"],
                "affects_question_refs": [],
            }],
            "user_notes": "我的笔记。",
        })
        self.assertEqual(reading["reading"]["status"], "READING")
        self.assertEqual(reading["reading"]["user_notes"], "我的笔记。")
        self.assertEqual(
            reading["reading"]["reading_sections"][0]["location"],
            "p. 9, Section 5.3",
        )

    def test_candidate_idea_is_separate_and_versioned(self):
        idea = self.workspace.create_research_idea({
            "title": "Task-Adaptive Evaluation for Agent Analysis",
            "summary": "Compare fixed and adaptive rubrics.",
            "status": "QUESTION_CANDIDATE",
        })
        duplicate = self.workspace.create_research_idea({
            "title": "Task Adaptive Evaluation for Agent Analysis",
            "summary": "duplicate should not create a project",
        })
        updated = self.workspace.update_research_idea(idea["id"], {
            "next_action": "Review the brief.",
        })
        detail = self.workspace.project_detail(self.project["id"])
        self.assertEqual(idea["id"], duplicate["id"])
        self.assertEqual(updated["version"], 2)
        self.assertEqual(len(self.workspace.state()["projects"]), 1)
        self.assertEqual(detail["research_ideas"][0]["title"], idea["title"])

    def test_v3_run_plan_is_current_and_old_planned_run_is_kept(self):
        question = self.workspace.create_question({
            "project_id": self.project["id"],
            "text": "Can a deterministic router improve retrieval?",
            "status": "LITERATURE_SUPPORTED",
            "recommended": True,
        })
        dataset = self.workspace.create_dataset({
            "project_id": self.project["id"],
            "title": "LongMemEval-S",
            "source_url": "https://example.test/longmemeval-s",
            "license": "MIT",
            "version": "frozen",
            "sha256": "D6F21EA9D60A0D56F34A05B609C79C88A451D2AE03597821EA3D5A9678C3A442",
            "source_state": "METADATA_RETRIEVED",
            "privacy_classification": "PUBLIC",
            "benchmark_role": "PRIMARY",
        })
        protocol = self.workspace.create_protocol({
            "project_id": self.project["id"],
            "question_id": question["id"],
            "objective": "RQ3 retrieval pilot",
            "dataset_ref": dataset["id"],
            "protocol_hash": "C" * 64,
            "status": "DRAFT",
        })
        old_run = self.workspace.record_run({
            "project_id": self.project["id"],
            "protocol_id": protocol["id"],
            "status": "PLANNED",
            "configuration": {"memory_strategies": ["old"]},
        })
        self.workspace.update_protocol(protocol["id"], {"objective": "RQ3 retrieval pilot v2"})
        protocol_v3 = self.workspace.update_protocol(
            protocol["id"],
            {"objective": "RQ3 retrieval pilot v3"},
        )
        current = self.workspace.prepare_retrieval_run_plan(protocol_v3["id"])
        repeated = self.workspace.prepare_retrieval_run_plan(protocol_v3["id"])
        detail = self.workspace.project_detail(self.project["id"])
        self.assertEqual(protocol_v3["version"], 3)
        self.assertEqual(current["id"], repeated["id"])
        self.assertEqual(current["status"], "WAITING_FOR_APPROVAL")
        self.assertEqual(current["configuration"]["plan_class"], "CURRENT_V3")
        self.assertEqual(current["protocol_hash"], protocol_v3["protocol_hash"])
        self.assertEqual(old_run["status"], "PLANNED")
        self.assertEqual(detail["startup"]["selected_question"]["id"], question["id"])
        self.assertEqual(detail["run_monitor"]["status"], "WAITING_FOR_APPROVAL")
        self.assertFalse(detail["results_viewer"]["has_results"])

    def test_dataset_download_approval_requires_exact_token_and_does_not_run(self):
        dataset = self.workspace.create_dataset({
            "project_id": self.project["id"],
            "title": "LongMemEval-S",
            "source_url": "https://example.test/longmemeval-s",
            "license": "MIT",
            "sha256": "D6F21EA9D60A0D56F34A05B609C79C88A451D2AE03597821EA3D5A9678C3A442",
            "source_state": "METADATA_RETRIEVED",
            "privacy_classification": "PUBLIC",
        })
        with self.assertRaises(ResearchValidationError):
            self.workspace.decide({
                "target_type": "DATASET",
                "target_id": dataset["id"],
                "decision": "ACCEPTED",
                "reason": "approve",
                "approval_token": "WRONG",
            })
        decision = self.workspace.decide({
            "target_type": "DATASET",
            "target_id": dataset["id"],
            "decision": "ACCEPTED",
            "reason": "approve exact snapshot",
            "approval_token": DATASET_APPROVAL_TOKEN,
        })
        state = self.workspace.state()
        stored = next(row for row in state["datasets"] if row["id"] == dataset["id"])
        self.assertEqual(decision["approval_token_kind"], "DATASET_SHA256")
        self.assertEqual(stored["download_gate"], "DOWNLOAD_APPROVED")
        self.assertFalse(any(row.get("status") == "RUNNING" for row in state["runs"]))

    def test_events_are_append_only(self):
        self.workspace.add_literature(self.paper())
        events = self.workspace.events(project_id=self.project["id"], limit=50)
        self.assertTrue(any(row["event_type"] == "research.literature.upserted" for row in events))


class ResearchTopicsTests(unittest.TestCase):
    def setUp(self):
        config.scratch_dir().mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(
            prefix="uos-research-topics-",
            dir=str(config.scratch_dir()),
        )
        self.addCleanup(self.tmp.cleanup)
        self.workspace = ResearchWorkspace(pathlib.Path(self.tmp.name))
        self.workspace.initialize()

    def test_create_topic_adds_project_question_tags_and_seed_literature(self):
        created = self.workspace.create_topic({
            "title": "RAG for Personal Knowledge",
            "research_area": "Retrieval augmented generation",
            "tags": ["RAG", "rag", " personal-kb ", "evaluation"],
            "research_question": "Does hybrid retrieval improve evidence recall?",
            "seed_literature": [
                {"title": "Seed Paper One", "arxiv_id": "2410.10813", "year": 2024},
                {"title": "Seed Paper Two", "url": "https://example.org/paper-two"},
            ],
        })
        project = created["project"]
        self.assertEqual(project["tags"], ["RAG", "personal-kb", "evaluation"])
        self.assertEqual(created["question"]["text"], "Does hybrid retrieval improve evidence recall?")
        self.assertEqual(len(created["literature"]), 2)
        self.assertEqual(created["seed_errors"], [])
        for row in created["literature"]:
            self.assertEqual(row["project_id"], project["id"])
            self.assertEqual(row["source_state"], "METADATA_RETRIEVED")
        home = self.workspace.home()
        self.assertIn("projects", home)
        self.assertEqual(home["projects"][0]["id"], project["id"])
        self.assertEqual(home["projects"][0]["tags"], ["RAG", "personal-kb", "evaluation"])
        self.assertEqual(home["projects"][0]["counts"]["literature"], 2)

    def test_multiple_topics_are_isolated_and_home_lists_all(self):
        first = self.workspace.create_topic({
            "title": "Topic A",
            "research_area": "Area A",
            "research_question": "Question A",
            "seed_literature": ["Paper A"],
        })
        second = self.workspace.create_topic({
            "title": "Topic B",
            "research_area": "Area B",
            "tags": "b, second",
            "research_question": "Question B",
            "seed_literature": ["Paper B"],
        })
        home = self.workspace.home()
        self.assertEqual(len(home["projects"]), 2)
        ids = {row["id"] for row in home["projects"]}
        self.assertEqual(ids, {first["project"]["id"], second["project"]["id"]})
        detail_a = self.workspace.project_detail(first["project"]["id"])
        detail_b = self.workspace.project_detail(second["project"]["id"])
        self.assertEqual([row["title"] for row in detail_a["literature"]], ["Paper A"])
        self.assertEqual([row["title"] for row in detail_b["literature"]], ["Paper B"])
        self.assertEqual(detail_a["project"]["tags"], [])
        self.assertEqual(detail_b["project"]["tags"], ["b", "second"])
        with self.assertRaises(ResearchValidationError):
            self.workspace.create_topic({"title": "Too many", "research_area": "x", "tags": ["t1", "t2", "t3", "t4", "t5", "t6", "t7", "t8", "t9"]})

    def test_literature_inbox_lists_unread_and_skips_read_items(self):
        created = self.workspace.create_topic({
            "title": "Inbox Topic",
            "research_area": "Systems",
            "seed_literature": ["Unread Paper", "Already Read Paper"],
        })
        unread, read_row = created["literature"]
        self.workspace.update_literature_reading(
            read_row["id"], {"status": "READ"}
        )
        inbox = self.workspace.literature_inbox(limit=10)
        ids = [row["id"] for row in inbox["items"]]
        self.assertIn(unread["id"], ids)
        self.assertNotIn(read_row["id"], ids)
        self.assertEqual(inbox["items"][0]["project_id"], created["project"]["id"])
        limited = self.workspace.literature_inbox(limit=1)
        self.assertLessEqual(len(limited["items"]), 1)
        from university_os.research import api_dispatch
        home_dispatch = api_dispatch(self.workspace, "research_literature_inbox", {"limit": 5})
        self.assertIn("items", home_dispatch)
        topic_dispatch = api_dispatch(self.workspace, "create_research_topic", {"title": "Via dispatch", "research_area": "X"})
        self.assertTrue(topic_dispatch["project"]["id"].startswith("rproj_"))


if __name__ == "__main__":
    unittest.main()
