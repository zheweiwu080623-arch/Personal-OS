"""Phase 16 —— Evidence & Synchronization Layer 的测试。

覆盖构建指令 §14 点名的十项：task completion / partial / conflicting / duplicate /
stale / offline device / missing source / permission denied / state rebuild / event replay。

全部离线：假来源走 `tests/fakes.py`，不联网、不碰 Cairn/Pigeon、不读真实个人数据。
"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from tests import fakes                                              # noqa: E402
from university_os import config                                     # noqa: E402
from university_os.evidence import model                             # noqa: E402
from university_os.evidence.completion import (BLOCKED, DONE, PARTIAL,    # noqa: E402
                                               VERDICT_UNKNOWN)
from university_os.evidence.model import Evidence                    # noqa: E402
from university_os.evidence.sync import DENIED, EMPTY, OFFLINE, OK, UNAVAILABLE  # noqa: E402
from university_os.orchestrator import build_services                # noqa: E402


class EvidenceBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-ev-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.svc = build_services(self.dir, with_adapters=False)

    # ---- 便捷方法 ----
    def task(self, title="完成 Pigeon README 的整理"):
        return self.svc.plan.add_task(title)["id"]

    def synthetic(self, source_id: str, source_type: str, facts: list[dict], *,
                  task_id: str = "", **kw) -> str:
        fixture = fakes.write_fixture(self.dir / "fixtures" / f"{source_id}.json", facts)
        fakes.register_synthetic(self.svc, source_id, source_type, fixture, task=task_id, **kw)
        return fixture

    def sync(self, sources=None, **kw):
        return self.svc.sync.sync(sources, **kw)

    def result_for(self, summary: dict, source_id: str) -> dict:
        return next(r for r in summary["sources"] if r["source_id"] == source_id)


# ============================================================ 证据模型本身
class TestEvidenceModel(unittest.TestCase):
    def test_confidence_policy_matches_spec(self):
        # 构建指令 §3 的四个例子
        self.assertEqual(model.default_confidence("USER", "user_confirmed_done"), "CONFIRMED")
        self.assertEqual(model.default_confidence("GITHUB", "release_published"), "HIGH")
        self.assertEqual(model.default_confidence("FILESYSTEM", "file_exists"), "MEDIUM")
        self.assertEqual(model.default_confidence("AGENT", "agent_action"), "LOW")

    def test_confidence_ordering(self):
        self.assertTrue(model.confidence_at_least("HIGH", "MEDIUM"))
        self.assertFalse(model.confidence_at_least("LOW", "MEDIUM"))
        self.assertFalse(model.confidence_at_least("CONFLICTED", "LOW"))

    def test_event_family_signs(self):
        self.assertEqual(model.event_family("file_exists"), 1)
        self.assertEqual(model.event_family("tests_failed"), -1)
        self.assertEqual(model.event_family("file_modified"), 0)   # 中性：改过 ≠ 完成

    def test_invalid_source_type_rejected(self):
        with self.assertRaises(ValueError):
            Evidence(source="x", source_type="TELEPATHY", subject="s", event="e").finalize()

    def test_dedup_key_is_stable_and_token_sensitive(self):
        a = Evidence(source="s1", source_type="GIT", subject="sub", event="commit_created",
                     data={"sha": "abc"}, provenance={"token": "abc"}).finalize()
        b = Evidence(source="s1", source_type="GIT", subject="sub", event="commit_created",
                     data={"sha": "abc"}, provenance={"token": "abc"}).finalize()
        c = Evidence(source="s1", source_type="GIT", subject="sub", event="commit_created",
                     data={"sha": "def"}, provenance={"token": "def"}).finalize()
        self.assertEqual(a.dedup_key, b.dedup_key)
        self.assertNotEqual(a.dedup_key, c.dedup_key)

    def test_subject_and_event_are_required(self):
        with self.assertRaises(ValueError):
            Evidence(source="s", source_type="GIT", subject="", event="e").finalize()
        with self.assertRaises(ValueError):
            Evidence(source="s", source_type="GIT", subject="x", event="").finalize()


# ============================================================ 隐私边界与注册
class TestSourceRegistry(EvidenceBase):
    def test_unregistered_source_is_refused(self):
        summary = self.sync(["ghost-source"])
        row = self.result_for(summary, "ghost-source")
        self.assertEqual(row["status"], DENIED)
        self.assertIn("未注册", row["detail"])
        types = [e["event_type"] for e in self.svc.events.all()]
        self.assertIn("source_not_registered", types)

    def test_scope_is_mandatory(self):
        with self.assertRaises(ValueError):
            self.svc.sources.register("no-scope", source_type="GIT", adapter="git", scope={})

    def test_only_read_permission_allowed(self):
        with self.assertRaises(ValueError):
            self.svc.sources.register("writer", source_type="GIT", adapter="git",
                                      scope={"repo": "x"}, permissions=["write"])

    def test_disabled_source_is_unavailable_without_an_attempt(self):
        self.synthetic("s1", "GIT", [fakes.fake_git("a1", "init")])
        self.svc.sources.set_enabled("s1", False)
        before = self.svc.sources.get("s1")
        summary = self.sync()
        row = self.result_for(summary, "s1")
        after = self.svc.sources.get("s1")
        self.assertEqual(row["status"], UNAVAILABLE)
        self.assertIn("已停用", row["detail"])
        self.assertFalse(row["attempted"])
        self.assertEqual(after["last_attempt_at"], before["last_attempt_at"])
        self.assertNotIn("source_denied", {
            event.get("event_type") for event in self.svc.events.all()
        })

    def test_default_registration_is_narrow(self):
        from university_os.evidence.bootstrap import bootstrap_defaults
        bootstrap_defaults(self.svc)
        ids = {r["id"] for r in self.svc.sources.all()}
        self.assertIn("agent-actions", ids)
        self.assertIn("user-input", ids)
        # 外部来源绝不能被默认打开
        for forbidden in ("git:cairn", "filesystem:anything", "email:mailbox", "github:repo"):
            self.assertNotIn(forbidden, ids)


# ============================================================ 场景 1 / 2：完成与部分完成
class TestCompletion(EvidenceBase):
    def _pigeon_task(self) -> str:
        """构建指令 §5 的例子：README 存在 + 章节齐全 + 测试通过 + 有提交。"""
        task_id = self.task()
        self.svc.criteria.set(task_id, [
            {"kind": "file_exists", "params": {"path": "README.md"}, "description": "README 存在"},
            {"kind": "sections_present", "params": {"sections": "Install,Usage"},
             "description": "必需章节齐全"},
            {"kind": "tests_passed", "description": "测试通过"},
            {"kind": "commit_exists", "description": "存在一次提交"},
        ])
        return task_id

    def test_1_task_completion_with_full_evidence(self):
        task_id = self._pigeon_task()
        self.synthetic("fs1", "FILESYSTEM", [
            fakes.fake_filesystem("README.md", task=task_id),
            {**fakes.fake_filesystem("README.md", task=task_id), "event": "sections_present",
             "data": {"path": "README.md", "sections": "Install,Usage"}, "token": "sections-1"},
        ], task_id=task_id)
        self.synthetic("git1", "GIT", [fakes.fake_git("sha1", "add README", task=task_id)],
                       task_id=task_id)
        self.synthetic("test1", "AGENT", [
            {"subject": "pytest", "event": "tests_passed", "data": {"passed": 41},
             "token": "run-1", "task": task_id, "source_type": "AGENT", "confidence": "HIGH"},
        ], task_id=task_id)

        summary = self.sync()
        self.assertEqual(summary["overall"], OK, summary["sources"])
        res = self.svc.evaluator.evaluate(task_id)
        self.assertEqual(res["verdict"], DONE, res)
        self.assertEqual(len(res["evidence"]), 4)
        self.assertIn("git1", res["sources"])
        self.assertIn("FILESYSTEM", res["source_types"])
        # 任务**没有**被自动改状态
        self.assertEqual(self.svc.plan.col("tasks").get(task_id)["status"], "open")
        # 显式应用后才变
        self.svc.evaluator.apply(task_id)
        task = self.svc.plan.col("tasks").get(task_id)
        self.assertEqual(task["status"], "done")
        self.assertEqual(len(task["status_evidence"]), 4)

    def test_2_partial_completion(self):
        task_id = self._pigeon_task()
        self.synthetic("fs1", "FILESYSTEM", [fakes.fake_filesystem("README.md", task=task_id)],
                       task_id=task_id)
        self.sync()
        res = self.svc.evaluator.evaluate(task_id)
        self.assertEqual(res["verdict"], PARTIAL, res)
        self.assertTrue(any(c["verdict"] == "UNKNOWN" for c in res["criteria"]))

    def test_file_modified_alone_is_not_completion(self):
        """构建指令 §4 的核心：'README 被改过'不能等于'任务完成'。"""
        task_id = self.task()
        self.svc.criteria.set(task_id, [{"kind": "file_exists", "params": {"path": "README.md"}}])
        self.synthetic("fs1", "FILESYSTEM",
                       [fakes.fake_filesystem("README.md", event="file_modified", task=task_id)],
                       task_id=task_id)
        self.sync()
        res = self.svc.evaluator.evaluate(task_id)
        self.assertNotEqual(res["verdict"], DONE)
        self.assertEqual(res["verdict"], VERDICT_UNKNOWN)
        self.assertIn("中性证据", res["criteria"][0]["reason"])

    def test_negative_evidence_blocks(self):
        task_id = self.task()
        self.svc.criteria.set(task_id, [{"kind": "tests_passed"}])
        self.synthetic("t1", "AGENT", [
            {"subject": "pytest", "event": "tests_failed", "data": {"failed": 3},
             "token": "run-1", "task": task_id, "source_type": "AGENT", "confidence": "HIGH"},
        ], task_id=task_id)
        self.sync()
        res = self.svc.evaluator.evaluate(task_id)
        self.assertEqual(res["verdict"], BLOCKED)

    def test_no_criteria_means_no_verdict(self):
        task_id = self.task("没有判据的任务")
        res = self.svc.evaluator.evaluate(task_id)
        self.assertEqual(res["verdict"], VERDICT_UNKNOWN)
        self.assertIn("判据", res["why"])

    def test_why_explains_with_evidence_and_sources(self):
        task_id = self._pigeon_task()
        self.synthetic("fs1", "FILESYSTEM", [
            fakes.fake_filesystem("README.md", task=task_id),
            {**fakes.fake_filesystem("README.md", task=task_id), "event": "sections_present",
             "data": {"path": "README.md", "sections": "Install,Usage"}, "token": "s2"},
        ], task_id=task_id)
        self.synthetic("git1", "GIT", [fakes.fake_git("sha9", "docs: readme", task=task_id)],
                       task_id=task_id)
        self.sync()
        text = self.svc.evaluator.render(self.svc.evaluator.evaluate(task_id))
        self.assertIn("为什么这个任务是这样的状态", text)
        self.assertIn("用到的证据", text)
        self.assertIn("git1", text)

    def test_params_support_explicit_match_operators(self):
        """路径形式不该靠猜：判据可以用显式操作符（后缀 / 包含 / 忽略大小写包含）。"""
        task_id = self.task("路径匹配的任务")
        self.svc.criteria.set(task_id, [
            {"kind": "file_exists", "params": {"path__endswith": "README.md"}},
            {"kind": "sections_present", "params": {"sections__icontains": "install"}},
        ])
        self.synthetic("fs1", "FILESYSTEM", [
            # subject/data.path 故意写成带盘符的绝对路径
            {"subject": "C:/proj/README.md", "event": "file_exists",
             "data": {"path": "C:\\proj\\README.md"}, "token": "p1",
             "task": task_id, "source_type": "FILESYSTEM"},
            {"subject": "C:/proj/README.md", "event": "sections_present",
             "data": {"path": "C:\\proj\\README.md", "sections": "Install, Usage"},
             "token": "p2", "task": task_id, "source_type": "FILESYSTEM"},
        ], task_id=task_id)
        self.sync()
        res = self.svc.evaluator.evaluate(task_id)
        self.assertEqual(res["verdict"], DONE, res)

    def test_evidence_must_be_explicitly_linked_to_the_task(self):
        """没挂到任务上的证据**不会**被当成这个任务的依据（不做隐式假设）。"""
        task_id = self.task("没有链接证据的任务")
        self.svc.criteria.set(task_id, [{"kind": "file_exists",
                                         "params": {"path__endswith": "README.md"}}])
        self.synthetic("fs1", "FILESYSTEM",
                       [fakes.fake_filesystem("README.md")],   # 刻意不传 task
                       task_id="")
        self.sync()
        self.assertEqual(len(self.svc.evidence.all()), 1)
        res = self.svc.evaluator.evaluate(task_id)
        self.assertEqual(res["verdict"], VERDICT_UNKNOWN, res)
        self.assertEqual(res["criteria"][0]["verdict"], "UNKNOWN")


# ============================================================ 场景 3 / 4 / 5：冲突 / 重复 / 陈旧
class TestSyncRules(EvidenceBase):
    def test_3_conflicting_evidence_is_flagged_not_resolved(self):
        task_id = self.task("有矛盾证据的任务")
        self.svc.criteria.set(task_id, [{"kind": "user_confirmation"}])
        self.synthetic("user1", "USER", [fakes.fake_user(f"task:{task_id}", task=task_id)],
                       task_id=task_id)
        self.synthetic("agent1", "AGENT", [
            {"subject": f"task:{task_id}", "event": "user_says_not_done",
             "data": {"note": "agent 观察到没做完"}, "token": "not-done-1",
             "task": task_id, "source_type": "AGENT"},
        ], task_id=task_id)
        summary = self.sync()
        self.assertGreaterEqual(summary["totals"]["conflicted"], 1)
        self.assertEqual(summary["totals"]["conflicts_in_store"], 2)
        conflicts = self.svc.evidence.conflicts()
        self.assertEqual(len(conflicts), 2)
        res = self.svc.evaluator.evaluate(task_id)
        self.assertEqual(res["verdict"], VERDICT_UNKNOWN)
        self.assertTrue(res["conflicts"])
        self.assertIn("矛盾", res["why"])
        self.assertEqual(self.svc.plan.col("tasks").get(task_id)["status"], "open")

    def test_4_duplicate_evidence_is_collapsed(self):
        fact = fakes.fake_git("sha-dup", "same commit")
        self.synthetic("git1", "GIT", [fact])
        first = self.sync()
        self.assertEqual(self.result_for(first, "git1")["added"], 1)
        second = self.sync()
        row = self.result_for(second, "git1")
        self.assertEqual(row["duplicates"], 1)
        self.assertEqual(row["added"], 0)
        self.assertEqual(len(self.svc.evidence.all()), 1)
        self.assertEqual(
            self.svc.evidence.all()[0]["seen_count"], 1,
            "an identical replay is idempotent rather than a new observation",
        )

    def test_outdated_event_is_superseded_not_deleted(self):
        self.synthetic("git1", "GIT", [
            fakes.fake_git("old", "release notes", at="2026-10-01T00:00:00+00:00"),
            fakes.fake_git("new", "release notes", at="2026-10-12T00:00:00+00:00"),
        ])
        self.sync()
        recs = {r["data"].get("sha"): r for r in self.svc.evidence.all()}
        self.assertEqual(recs["old"]["status"], "SUPERSEDED")
        self.assertEqual(recs["new"]["status"], "ACTIVE")
        self.assertEqual(len(self.svc.evidence.all()), 2, "被取代的证据必须保留在历史里")

    def test_5_stale_evidence_is_excluded_but_kept(self):
        task_id = self.task("过期证据的任务")
        self.svc.criteria.set(task_id, [{"kind": "commit_exists"}])
        self.synthetic("git1", "GIT",
                       [fakes.fake_git("oldsha", "long ago", task=task_id,
                                       at="2020-01-01T00:00:00+00:00")],
                       task_id=task_id, retention=1)
        self.sync(apply_retention=True)
        rec = self.svc.evidence.all()[0]
        self.assertEqual(rec["status"], "STALE")
        res = self.svc.evaluator.evaluate(task_id)
        self.assertEqual(res["verdict"], VERDICT_UNKNOWN, "过期证据不能支撑完成")
        self.assertEqual(len(self.svc.evidence.all()), 1, "过期 ≠ 删除")

    def test_clock_skew_is_recorded(self):
        future = "2030-01-01T00:00:00+00:00"
        self.synthetic("git1", "GIT", [fakes.fake_git("skew", "from the future", at=future)])
        self.sync()
        self.assertIn("clock_skew", [e["event_type"] for e in self.svc.events.all()])

    def test_partial_sync_when_one_source_fails(self):
        self.synthetic("good", "GIT", [fakes.fake_git("ok1", "fine")])
        self.svc.sources.register("bad", source_type="GIT", adapter="synthetic",
                                  scope={"fixture": str(self.dir / "missing.json")})
        summary = self.sync()
        self.assertEqual(summary["overall"], "partial")
        self.assertEqual(self.result_for(summary, "good")["status"], OK)
        self.assertIn(self.result_for(summary, "bad")["status"], (UNAVAILABLE,))

    def test_6_offline_device_skips_its_sources(self):
        self.svc.devices.register("device:tablet", dtype="TABLET")
        self.svc.devices.heartbeat("device:tablet", at="2020-01-01T00:00:00+00:00")
        self.svc.devices.sweep()
        self.assertEqual(self.svc.devices.get("device:tablet")["status"], "offline")
        self.synthetic("tablet-files", "FILESYSTEM", [fakes.fake_filesystem("note.md")],
                       device="device:tablet")
        summary = self.sync()
        row = self.result_for(summary, "tablet-files")
        self.assertEqual(row["status"], OFFLINE)
        self.assertIn("离线", row["detail"])
        self.assertIn("source_skipped_device_offline",
                      [e["event_type"] for e in self.svc.events.all()])

    def test_7_missing_source_is_reported_not_fatal(self):
        self.svc.sources.register("gone", source_type="GITHUB", adapter="github",
                                  scope={"repo": "me/repo"})       # 本机没有 gh → 不可用
        summary = self.sync()
        row = self.result_for(summary, "gone")
        self.assertEqual(row["status"], UNAVAILABLE)
        self.assertIn("gh", row["detail"])
        self.assertIn("source_unavailable", [e["event_type"] for e in self.svc.events.all()])

    def test_8_permission_denied_is_a_distinct_outcome(self):
        self.synthetic("p1", "GIT", [fakes.fake_git("a", "x")])
        self.svc.sources.col.put({**self.svc.sources.get("p1"), "permissions": []})
        summary = self.sync()
        row = self.result_for(summary, "p1")
        self.assertEqual(row["status"], DENIED)
        self.assertIn("权限", row["detail"])


# ============================================================ 场景 9 / 10：重建与重放
class TestStateRebuildAndReplay(EvidenceBase):
    def test_9_state_can_be_rebuilt_after_corruption(self):
        task_id = self.task("会被重建的任务")
        self.svc.plan.add_goal("目标 A")
        self.synthetic("git1", "GIT", [fakes.fake_git("sha1", "work", task=task_id)],
                       task_id=task_id)
        self.sync()
        good = self.svc.state.rebuild_full()
        self.assertTrue(self.svc.state.verify()["ok"])

        # 模拟状态文件损坏
        corrupt = dict(good)
        corrupt["semester"] = "被写坏了"
        corrupt["active_goals"] = []
        corrupt["pending_tasks"] = []
        self.svc.state.col.put(corrupt)
        check = self.svc.state.verify()
        self.assertFalse(check["ok"])
        self.assertIn("active_goals", check["differs"])

        out = self.svc.state.repair()
        self.assertTrue(out["repaired"])
        after = self.svc.state.get()
        self.assertEqual(after["semester"], good["semester"])
        self.assertEqual(len(after["active_goals"]), len(good["active_goals"]))
        self.assertTrue(self.svc.state.verify()["ok"])

    def test_10_event_replay_reconstructs_facts(self):
        self.synthetic("git1", "GIT", [fakes.fake_git("s1", "one"), fakes.fake_git("s2", "two")])
        self.sync()
        stats = self.svc.events.stats()
        self.assertGreaterEqual(stats["count"], 3)     # 2 条 evidence:* + 1 条 sync_run
        replay = self.svc.events.replay()
        self.assertIn("git1", replay["by_source"])
        self.assertEqual(len(replay["evidence_ids"]), 2)
        full = self.svc.state.rebuild_full()
        self.assertIn("event_replay", full)
        self.assertEqual(full["event_replay"]["event_count"], stats["count"])

    def test_event_log_is_append_only(self):
        before = len(self.svc.events.all())
        self.svc.events.append(source="test", event_type="probe", payload={"a": 1})
        after = self.svc.events.all()
        self.assertEqual(len(after), before + 1)
        self.assertEqual(after[-1]["event_type"], "probe")
        # 没有 update / delete 接口 —— 只有 append
        self.assertFalse(hasattr(self.svc.events, "update"))
        self.assertFalse(hasattr(self.svc.events, "delete"))

    def test_state_exposes_evidence_and_devices(self):
        self.synthetic("git1", "GIT", [fakes.fake_git("s1", "one")])
        self.svc.devices.register("device:pc", dtype="PC")
        self.sync()
        state = self.svc.state.rebuild()
        self.assertEqual(state["evidence_summary"]["total"], 1)
        self.assertEqual(state["devices"][0]["id"], "device:pc")
        self.assertIn("tasks_awaiting_evidence", state)


# ============================================================ 真实适配器
class TestRealAdapters(EvidenceBase):
    def test_filesystem_adapter_reads_only_registered_paths(self):
        target = self.dir / "docs" / "readme.md"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("# hi", encoding="utf-8")
        self.svc.sources.register("fs-local", source_type="FILESYSTEM", adapter="filesystem",
                                  scope={"paths": [str(target)], "emit_modified": True})
        summary = self.sync()
        row = self.result_for(summary, "fs-local")
        self.assertEqual(row["status"], OK)
        events = {r["event"] for r in self.svc.evidence.all()}
        self.assertIn("file_exists", events)
        self.assertNotIn("file_missing", events)
        self.assertTrue(row["cursor"])

    def test_filesystem_reports_missing_file_as_evidence(self):
        ghost = self.dir / "not-there.md"
        self.svc.sources.register("fs-local", source_type="FILESYSTEM", adapter="filesystem",
                                  scope={"paths": [str(ghost)]})
        self.sync()
        rec = self.svc.evidence.all()[0]
        self.assertEqual(rec["event"], "file_missing")
        self.assertEqual(rec["family"], -1)

    def test_email_adapter_reads_only_headers_from_export_dir(self):
        maildir = self.dir / "mail-export"
        maildir.mkdir(parents=True, exist_ok=True)
        # .eml 是字节文件：用 write_bytes 避免文本模式把 \r\n 变成 \r\r\n
        (maildir / "m1.eml").write_bytes(
            "From: a@example.edu\r\nSubject: about research\r\nMessage-ID: <mid-1>\r\n"
            "Date: Mon, 12 Oct 2026 09:00:00 +0800\r\n\r\nbody must not be read\r\n"
            .encode("utf-8"))
        self.svc.sources.register("email-export", source_type="EMAIL", adapter="email",
                                  scope={"dir": str(maildir), "mailbox": "saved"})
        self.sync()
        rec = self.svc.evidence.all()[0]
        self.assertEqual(rec["event"], "email_received")
        self.assertEqual(rec["data"]["message_id"], "mid-1")
        self.assertNotIn("body must not be read",
                         json.dumps(self.svc.evidence.all(), ensure_ascii=False))

    def test_git_adapter_works_on_a_real_repo(self):
        repo = self.dir / "repo"
        repo.mkdir(parents=True, exist_ok=True)
        import subprocess
        try:
            subprocess.run(["git", "init", "-q", str(repo)], check=True, timeout=60)
            subprocess.run(["git", "-C", str(repo), "config", "user.email", "t@example.com"],
                           check=True, timeout=30)
            subprocess.run(["git", "-C", str(repo), "config", "user.name", "T"], check=True,
                           timeout=30)
            (repo / "README.md").write_text("# x", encoding="utf-8")
            subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, timeout=30)
            subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "feat: init"],
                           check=True, timeout=30)
        except (OSError, subprocess.SubprocessError) as exc:
            self.skipTest(f"本机 git 不可用：{exc}")
        self.svc.sources.register("git-repo", source_type="GIT", adapter="git",
                                  scope={"repo": str(repo), "commits": 5})
        summary = self.sync()
        self.assertEqual(self.result_for(summary, "git-repo")["status"], OK)
        events = {r["event"] for r in self.svc.evidence.all()}
        self.assertIn("commit_created", events)

    def test_calendar_without_channel_is_unavailable_not_crash(self):
        self.svc.sources.register("cal", source_type="CALENDAR", adapter="calendar",
                                  scope={"provider": "cairn"})
        summary = self.sync()
        row = self.result_for(summary, "cal")
        self.assertEqual(row["status"], UNAVAILABLE)
        self.assertIn("日历", row["detail"])

    def test_user_input_inbox_is_the_only_confirmed_source(self):
        inbox = self.dir / "inbox"
        inbox.mkdir(parents=True, exist_ok=True)
        (inbox / "user_input.jsonl").write_text(
            json.dumps({"subject": "task:abc", "event": "user_confirmed_done",
                        "task": "abc", "id": "u-1",
                        "at": "2026-10-12T09:00:00+08:00"}, ensure_ascii=False) + "\n",
            encoding="utf-8")
        self.svc.sources.register("user-input", source_type="USER", adapter="user-input",
                                  scope={"inbox_file": str(inbox / "user_input.jsonl")})
        self.sync()
        rec = self.svc.evidence.all()[0]
        self.assertEqual(rec["confidence"], "CONFIRMED")
        self.assertEqual(rec["related_task"], "abc")


# ============================================================ 端到端：从证据到状态
class TestEndToEnd(EvidenceBase):
    def test_full_chain_evidence_to_state(self):
        task_id = self.task("把 Pigeon README 整理完")
        self.svc.criteria.set(task_id, [
            {"kind": "file_exists", "params": {"path": "README.md"}},
            {"kind": "user_confirmation"},
        ])
        self.synthetic("fs1", "FILESYSTEM", [fakes.fake_filesystem("README.md", task=task_id)],
                       task_id=task_id)
        self.sync()
        self.assertEqual(self.svc.evaluator.evaluate(task_id)["verdict"], PARTIAL)

        # 用户亲口确认 → 补齐最后一条判据
        inbox = self.dir / "inbox"
        inbox.mkdir(parents=True, exist_ok=True)
        (inbox / "user_input.jsonl").write_text(
            json.dumps({"subject": f"task:{task_id}", "event": "user_confirmed_done",
                        "task": task_id, "id": "u-9"}, ensure_ascii=False) + "\n",
            encoding="utf-8")
        self.svc.sources.register("user-input", source_type="USER", adapter="user-input",
                                  scope={"inbox_file": str(inbox / "user_input.jsonl")})
        self.sync()
        res = self.svc.evaluator.evaluate(task_id)
        self.assertEqual(res["verdict"], DONE, res)
        self.assertEqual(res["evidence_confidence"], "MEDIUM")

        self.svc.evaluator.apply(task_id)
        state = self.svc.state.rebuild_full()
        self.assertEqual(state["pending_tasks"], [])
        self.assertEqual(state["evidence_summary"]["total"], 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)

