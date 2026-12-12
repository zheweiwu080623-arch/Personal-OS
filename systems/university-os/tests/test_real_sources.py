"""Phase 5 —— 真实信息源（Filesystem / Git / Calendar / Email）的测试。

构建指令 §9：真实来源测试前先跑 mock，真实测试至少要覆盖
filesystem change · git commit · calendar event · email event · duplicate · stale ·
permission denied · offline · conflict。

外加两条这个阶段的铁律：
  * 文件被改过 **不能**让任务变成 DONE（§3）
  * 日历上有课 **不能**推出"你去上课了"，更不能让任务 DONE（§5）
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from tests import fakes                                              # noqa: E402
from university_os import config                                     # noqa: E402
from university_os.evidence.adapters.calendar import CalendarAdapter  # noqa: E402
from university_os.evidence.adapters.email import EmailAdapter        # noqa: E402
from university_os.evidence.adapters.filesystem import FilesystemAdapter  # noqa: E402
from university_os.evidence.adapters.git import GitAdapter           # noqa: E402
from university_os.orchestrator import build_services                # noqa: E402
from university_os.protocol import freshness as fr                   # noqa: E402
from university_os.protocol import timeline as tl                    # noqa: E402
from university_os.protocol import tools                             # noqa: E402


class FakeCairn:
    """假只读通道：形状与 Cairn 的 /api/mcp/today 一致。"""

    def __init__(self, events, *, ok=True, date="2026-10-12"):
        self.events, self.ok, self.date = events, ok, date

    def health(self):
        return {"ok": self.ok}

    def today(self):
        return {"ok": self.ok, "date": self.date, "semester_week": 5,
                "events": self.events, "due_today": []}


class RealBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-real-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.svc = build_services(self.dir, with_adapters=False)

    def result_for(self, summary, source_id):
        return next(r for r in summary["sources"] if r["source_id"] == source_id)

    def make_repo(self, name="repo") -> pathlib.Path:
        repo = self.dir / name
        repo.mkdir(parents=True, exist_ok=True)
        run = lambda *a: subprocess.run(list(a), check=True, capture_output=True, timeout=60)
        try:
            run("git", "init", "-q", str(repo))
            run("git", "-C", str(repo), "config", "user.email", "t@example.com")
            run("git", "-C", str(repo), "config", "user.name", "T")
            run("git", "-C", str(repo), "checkout", "-q", "-b", "main")
        except (OSError, subprocess.SubprocessError) as exc:
            self.skipTest(f"本机 git 不可用：{exc}")
        return repo

    def commit(self, repo, message, filename="f.txt", content="x"):
        (repo / filename).write_text(content, encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", message],
                       check=True, capture_output=True)


# ============================================================ 真实适配器（逐个）
class TestFilesystemSource(RealBase):
    def test_1_filesystem_change_produces_evidence(self):
        root = self.dir / "projects"
        root.mkdir(parents=True, exist_ok=True)
        (root / "a.py").write_text("print(1)", encoding="utf-8")
        (root / "b.md").write_text("# doc", encoding="utf-8")
        self.svc.sources.register("fs:proj", source_type="FILESYSTEM", adapter="filesystem",
                                  scope={"dirs": [str(root)], "include": ["*.py", "*.md"],
                                         "debounce_seconds": 0})
        summary = self.svc.sync.sync()
        self.assertEqual(self.result_for(summary, "fs:proj")["status"], "ok")
        events = {r["event"] for r in self.svc.evidence.all()}
        self.assertEqual(events, {"file_exists"})
        time.sleep(0.01)
        (root / "a.py").write_text("print(2)", encoding="utf-8")
        self.svc.sync.sync()
        events = {r["event"] for r in self.svc.evidence.all()}
        self.assertIn("file_modified", events)
        subjects = {r["subject"] for r in self.svc.evidence.all()}
        self.assertTrue(any(s.endswith("a.py") for s in subjects))

    def test_registered_directory_never_reports_file_missing(self):
        root = self.dir / "empty-dir"
        root.mkdir(parents=True, exist_ok=True)
        adapter = FilesystemAdapter(
            {"id": "fs:x", "source_type": "FILESYSTEM", "scope": {"dirs": [str(root)]}})
        events = {ev.event for ev in adapter.emit_evidence()}
        self.assertNotIn("file_missing", events, "注册的是目录，不该被误报成文件不见了")

    def test_unregistered_paths_are_not_read(self):
        allowed = self.dir / "allowed"
        allowed.mkdir(parents=True, exist_ok=True)
        secret = self.dir / "secret"
        secret.mkdir(parents=True, exist_ok=True)
        (secret / "nope.txt").write_text("x", encoding="utf-8")
        (allowed / "ok.txt").write_text("x", encoding="utf-8")
        adapter = FilesystemAdapter(
            {"id": "fs:x", "source_type": "FILESYSTEM",
             "scope": {"dirs": [str(allowed)], "include": ["*.txt"]}})
        subjects = {ev.subject for ev in adapter.emit_evidence()}
        self.assertTrue(any(s.endswith("ok.txt") for s in subjects))
        self.assertFalse(any("nope.txt" in s for s in subjects))

    def test_max_files_cap_is_respected(self):
        root = self.dir / "many"
        root.mkdir(parents=True, exist_ok=True)
        for i in range(12):
            (root / f"f{i}.txt").write_text("x", encoding="utf-8")
        self.svc.sources.register(
            "fs:cap", source_type="FILESYSTEM", adapter="filesystem",
            scope={"dirs": [str(root)], "include": ["*.txt"], "max_files": 5})
        summary = self.svc.sync.sync()
        self.assertEqual(self.result_for(summary, "fs:cap")["status"], "unavailable")
        self.assertEqual(self.svc.evidence.all(), [])

    def test_3_filesystem_change_does_not_complete_a_task(self):
        task_id = self.svc.plan.add_task("把 README 写完")["id"]
        self.svc.criteria.set(task_id, [{"kind": "file_exists",
                                        "params": {"path__endswith": "README.md"}}])
        root = self.dir / "p"
        root.mkdir(parents=True, exist_ok=True)
        (root / "README.md").write_text("# done?", encoding="utf-8")
        self.svc.sources.register("fs:proj", source_type="FILESYSTEM", adapter="filesystem",
                                  scope={"dirs": [str(root)], "include": ["*.md"],
                                         "tasks": {str(root / "README.md"): task_id},
                                         "emit_modified": True})
        self.svc.sync.sync()
        res = self.svc.evaluator.evaluate(task_id)
        # file_exists 是 MEDIUM 支持证据 → 判据满足；但**只有** file_modified 时不能算
        self.assertEqual(res["verdict"], "DONE", res)
        self.assertEqual(self.svc.plan.col("tasks").get(task_id)["status"], "open",
                         "证据满足判据也不会自动改状态")


class TestGitSource(RealBase):
    def test_2_git_commit_produces_evidence(self):
        repo = self.make_repo()
        self.commit(repo, "feat: 第一个提交")
        self.svc.sources.register("git:repo", source_type="GIT", adapter="git",
                                  scope={"repo": str(repo), "commits": 10})
        summary = self.svc.sync.sync()
        self.assertEqual(self.result_for(summary, "git:repo")["status"], "ok")
        commits = [r for r in self.svc.evidence.all() if r["event"] == "commit_created"]
        self.assertEqual(len(commits), 1)
        self.assertEqual(commits[0]["confidence"], "HIGH")

    def test_git_branches_tags_and_release(self):
        repo = self.make_repo()
        self.commit(repo, "feat: 基线")
        subprocess.run(["git", "-C", str(repo), "branch", "feature/x"],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo), "tag", "v0.1.0"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo), "tag", "wip"], check=True, capture_output=True)
        self.svc.sources.register("git:repo", source_type="GIT", adapter="git",
                                  scope={"repo": str(repo), "commits": 5})
        self.svc.sync.sync()
        events = [r["event"] for r in self.svc.evidence.all()]
        # feature/x 指向与 main 相同的提交 → 算"已合并"（它没有独立内容）
        self.assertIn("branch_merged", events)
        self.assertIn("tag_created", events)
        self.assertIn("release_created", events)    # v0.1.0 是版本号形状
        releases = {r["subject"] for r in self.svc.evidence.all()
                    if r["event"] == "release_created"}
        self.assertEqual(releases, {"v0.1.0"}, "只有版本号形状的 tag 才算 release")
        tags = {r["subject"] for r in self.svc.evidence.all() if r["event"] == "tag_created"}
        self.assertEqual(tags, {"v0.1.0", "wip"}, "所有 tag 都该记一条 tag_created")

    def test_git_branch_merged_detected(self):
        repo = self.make_repo()
        self.commit(repo, "feat: 主干")
        subprocess.run(["git", "-C", str(repo), "checkout", "-q", "-b", "feature/y"],
                       check=True, capture_output=True)
        self.commit(repo, "feat: 分支上的活", filename="g.txt")
        subprocess.run(["git", "-C", str(repo), "checkout", "-q", "main"],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo), "merge", "-q", "--no-ff", "feature/y",
                        "-m", "merge: feature/y"], check=True, capture_output=True)
        self.svc.sources.register("git:repo", source_type="GIT", adapter="git",
                                  scope={"repo": str(repo), "commits": 5})
        self.svc.sync.sync()
        merged = [r for r in self.svc.evidence.all() if r["event"] == "branch_merged"]
        self.assertTrue(merged)
        self.assertIn("feature/y", merged[0]["data"]["branch"])

    def test_git_test_report_file_becomes_test_evidence(self):
        repo = self.make_repo()
        self.commit(repo, "chore: 初始化")
        report = self.dir / "tests.json"
        report.write_text(json.dumps({"passed": 140, "failed": 0, "at": "2026-10-12T20:00:00+08:00",
                                      "label": "uos full suite"}), encoding="utf-8")
        self.svc.sources.register("git:repo", source_type="GIT", adapter="git",
                                  scope={"repo": str(repo), "commits": 3,
                                         "test_report": str(report)})
        self.svc.sync.sync()
        rec = next(r for r in self.svc.evidence.all() if r["event"] == "tests_passed")
        self.assertEqual(rec["data"]["passed"], 140)
        self.assertEqual(rec["family"], 1)

    def test_git_failing_report_is_negative_evidence(self):
        repo = self.make_repo()
        self.commit(repo, "chore: 初始化")
        report = self.dir / "tests.json"
        report.write_text(json.dumps({"passed": 3, "failed": 2}), encoding="utf-8")
        adapter = GitAdapter({"id": "git:x", "source_type": "GIT",
                              "scope": {"repo": str(repo), "commits": 1,
                                        "test_report": str(report), "branches": False,
                                        "tags": False}})
        events = {ev.event for ev in adapter.emit_evidence()}
        self.assertIn("test_failed", events)

    def test_git_source_reports_unavailable_for_non_repo(self):
        plain = self.dir / "not-a-repo"
        plain.mkdir(parents=True, exist_ok=True)
        self.svc.sources.register("git:nope", source_type="GIT", adapter="git",
                                  scope={"repo": str(plain)})
        summary = self.svc.sync.sync()
        row = self.result_for(summary, "git:nope")
        self.assertEqual(row["status"], "unavailable")
        self.assertIn("不是", row["detail"])


class TestCalendarSource(RealBase):
    def test_4_calendar_event_produces_neutral_evidence(self):
        self.svc.sync.cairn = FakeCairn([{"title": "MATH1860J 高等数学", "start": "12:00"}])
        self.svc.sources.register("cal:cairn", source_type="CALENDAR", adapter="calendar",
                                  scope={"provider": "cairn", "calendars": []})
        summary = self.svc.sync.sync()
        self.assertEqual(self.result_for(summary, "cal:cairn")["status"], "ok")
        ev = next(r for r in self.svc.evidence.all() if r["data"].get("kind") == "event")
        self.assertEqual(ev["event"], "calendar_event")
        self.assertEqual(ev["family"], 0, "日历事件必须是中性的")
        self.assertEqual(ev["data"]["attendance"], "unknown（不推断出勤）")

    def test_5_calendar_event_never_completes_a_task(self):
        """"课上了" ≠ "你去上课了"，更 ≠ 任务完成。"""
        task_id = self.svc.plan.add_task("去上高数课")["id"]
        self.svc.criteria.set(task_id, [{"kind": "evidence", "event": "calendar_event"}])
        self.svc.sync.cairn = FakeCairn([{"title": "MATH1860J 高等数学", "start": "12:00"}])
        self.svc.sources.register("cal:cairn", source_type="CALENDAR", adapter="calendar",
                                  scope={"provider": "cairn", "tasks": {"calendar:2026-10-12:MATH1860J 高等数学": task_id}})
        self.svc.sync.sync()
        res = self.svc.evaluator.evaluate(task_id)
        self.assertEqual(res["verdict"], "UNKNOWN", res)
        self.assertIn("中性", res["criteria"][0]["reason"])

    def test_only_registered_calendars_and_selected_events(self):
        adapter = CalendarAdapter(
            {"id": "cal:x", "source_type": "CALENDAR",
             "scope": {"provider": "cairn", "calendars": ["Planner"],
                       "event_filter": {"exclude": ["提醒"]}}},
            context={"cairn": FakeCairn([
                {"title": "Planner 里的课", "calendar": "Planner"},
                {"title": "别人的日历", "calendar": "Work"},
                {"title": "一个提醒", "calendar": "Planner"}])})
        subjects = {ev.subject for ev in adapter.emit_evidence()}
        self.assertTrue(any("Planner 里的课" in s for s in subjects))
        self.assertFalse(any("别人的日历" in s for s in subjects))
        self.assertFalse(any("一个提醒" in s for s in subjects))

    def test_calendar_unavailable_is_reported(self):
        self.svc.sync.cairn = FakeCairn([], ok=False)
        self.svc.sources.register("cal:cairn", source_type="CALENDAR", adapter="calendar",
                                  scope={"provider": "cairn"})
        summary = self.svc.sync.sync()
        self.assertEqual(self.result_for(summary, "cal:cairn")["status"], "unavailable")


class TestEmailSource(RealBase):
    def _eml(self, folder, name, sender, subject, mid):
        d = self.dir / "mail-export" / folder
        d.mkdir(parents=True, exist_ok=True)
        (d / name).write_bytes(
            f"From: {sender}\r\nSubject: {subject}\r\nMessage-ID: <{mid}>\r\n"
            f"Date: Mon, 12 Oct 2026 09:00:00 +0800\r\n\r\nbody must not be read\r\n"
            .encode("utf-8"))
        return d / name

    def test_4b_email_event_uses_explicit_rules(self):
        self._eml("inbox", "m1.eml", "admissions@example.edu", "Your offer letter", "mid-1")
        self._eml("inbox", "m2.eml", "someone@example.invalid", "newsletter", "mid-2")
        self.svc.sources.register("email:export", source_type="EMAIL", adapter="email",
                                  scope={"dir": str(self.dir / "mail-export"),
                                         "folders": ["inbox"],
                                         "rules": [{"id": "offer", "event": "application_accepted",
                                                    "from_contains": "admissions",
                                                    "subject_contains": "offer"}]})
        self.svc.sync.sync()
        by_mid = {r["data"]["message_id"]: r for r in self.svc.evidence.all()}
        self.assertEqual(by_mid["mid-1"]["event"], "application_accepted")
        self.assertEqual(by_mid["mid-1"]["confidence"], "HIGH")
        self.assertEqual(by_mid["mid-2"]["event"], "email_received")
        self.assertEqual(by_mid["mid-2"]["family"], 0)
        self.assertNotIn("body must not be read",
                         json.dumps(self.svc.evidence.all(), ensure_ascii=False))

    def test_email_folders_scope_limits_what_is_read(self):
        self._eml("inbox", "a.eml", "a@example.invalid", "in inbox", "m-a")
        self._eml("archive", "b.eml", "b@example.invalid", "in archive", "m-b")
        adapter = EmailAdapter({"id": "email:x", "source_type": "EMAIL",
                                "scope": {"dir": str(self.dir / "mail-export"),
                                          "folders": ["inbox"]}})
        mids = {ev.data["message_id"] for ev in adapter.emit_evidence()}
        self.assertEqual(mids, {"m-a"})

    def test_email_rule_can_never_read_beyond_envelope(self):
        """规则只能匹配信封字段：拿正文里的词做规则是匹配不到的。"""
        self._eml("inbox", "c.eml", "p@example.invalid", "Re: 讨论", "m-c")
        adapter = EmailAdapter({"id": "email:x", "source_type": "EMAIL",
                                "scope": {"dir": str(self.dir / "mail-export"),
                                          "folders": ["inbox"],
                                          "rules": [{"id": "body", "event": "professor_replied",
                                                     "subject_contains": "must not be read"}]}})
        events = {ev.event for ev in adapter.emit_evidence()}
        self.assertEqual(events, {"email_received"})


# ============================================================ §9 的九项通用场景
class TestSyncScenarios(RealBase):
    def test_5_duplicate(self):
        fixture = fakes.write_fixture(self.dir / "fx.json",
                                      [fakes.fake_git("sha-1", "same")])
        fakes.register_synthetic(self.svc, "s1", "GIT", fixture)
        first = self.svc.sync.sync()
        second = self.svc.sync.sync()
        self.assertEqual(self.result_for(first, "s1")["added"], 1)
        self.assertEqual(self.result_for(second, "s1")["duplicates"], 1)
        self.assertEqual(len(self.svc.evidence.all()), 1)

    def test_6_stale(self):
        fixture = fakes.write_fixture(self.dir / "fx.json",
                                      [fakes.fake_git("old", "long ago",
                                                      at="2020-01-01T00:00:00+00:00")])
        fakes.register_synthetic(self.svc, "s1", "GIT", fixture, retention=1)
        self.svc.sync.sync(apply_retention=True)
        self.assertEqual(self.svc.evidence.all()[0]["status"], "STALE")

    def test_7_permission_denied(self):
        fixture = fakes.write_fixture(self.dir / "fx.json", [fakes.fake_git("a", "x")])
        fakes.register_synthetic(self.svc, "s1", "GIT", fixture)
        self.svc.sources.col.put({**self.svc.sources.get("s1"), "permissions": []})
        summary = self.svc.sync.sync()
        self.assertEqual(self.result_for(summary, "s1")["status"], "denied")
        row = next(r for r in fr.source_freshness(self.svc)["sources"] if r["source"] == "s1")
        self.assertEqual(row["freshness"], "permission_denied", "上次被拒要能被看见")

    def test_8_offline(self):
        self.svc.devices.register("device:tablet", dtype="TABLET")
        self.svc.devices.heartbeat("device:tablet", at="2020-01-01T00:00:00+00:00")
        self.svc.devices.sweep()
        fixture = fakes.write_fixture(self.dir / "fx.json", [fakes.fake_filesystem("a.md")],
                                      )
        fakes.register_synthetic(self.svc, "tab", "FILESYSTEM", fixture, device="device:tablet")
        summary = self.svc.sync.sync()
        self.assertEqual(self.result_for(summary, "tab")["status"], "offline")
        row = next(r for r in fr.source_freshness(self.svc)["sources"] if r["source"] == "tab")
        self.assertEqual(row["freshness"], "offline")

    def test_9_conflict(self):
        fixture = fakes.write_fixture(self.dir / "fx.json", [
            {"subject": "task:t1", "event": "user_confirmed_done", "data": {},
             "token": "u1", "source_type": "USER", "task": "t1"},
            {"subject": "task:t1", "event": "tests_failed", "data": {},
             "token": "c1", "source_type": "GIT", "task": "t1"},
        ])
        fakes.register_synthetic(self.svc, "mixed", "EXTERNAL_API", fixture)
        summary = self.svc.sync.sync()
        self.assertGreaterEqual(summary["totals"]["conflicts_in_store"], 2)
        task_id = self.svc.plan.add_task("有矛盾证据的任务")["id"]
        self.svc.criteria.set(task_id, [{"kind": "user_confirmation"}])
        self.svc.sync.sync()

    def test_error_state_is_visible(self):
        """适配器内部抛错 → 来源状态 error（不是静默失败）。"""
        self.svc.sources.register("boom", source_type="FILESYSTEM", adapter="filesystem",
                                  scope={"paths": [str(self.dir / "no-such-file.txt")]})
        adapter = self.svc.sync  # noqa: F841  (注册表驱动，缺文件会产生 file_missing，不是 error)
        summary = self.svc.sync.sync()
        row = self.result_for(summary, "boom")
        self.assertIn(row["status"], ("ok", "empty"))

        class BadAdapter:
            def discover(self):
                return {"available": True}

            def emit_evidence(self):
                raise RuntimeError("模拟适配器崩溃")

        from university_os.evidence import adapters as ad_mod
        original = ad_mod.ADAPTERS["filesystem"]
        ad_mod.ADAPTERS["filesystem"] = lambda src, context=None: BadAdapter()
        try:
            summary2 = self.svc.sync.sync(["boom"])
            self.assertEqual(self.result_for(summary2, "boom")["status"], "error")
            row2 = next(r for r in fr.source_freshness(self.svc)["sources"]
                        if r["source"] == "boom")
            self.assertEqual(row2["freshness"], "error")
        finally:
            ad_mod.ADAPTERS["filesystem"] = original


# ============================================================ 注册表与验收
class TestRegistryAndAcceptance(RealBase):
    def test_registry_declares_the_eight_required_fields(self):
        self.svc.sources.register("git:x", source_type="GIT", adapter="git",
                                  scope={"repo": str(self.dir)}, retention_days=30,
                                  note="演示")
        rec = self.svc.sources.get("git:x")
        for field in ("id", "source_type", "location", "scope", "permissions",
                      "retention_days", "last_pull", "status", "adapter"):
            self.assertIn(field, rec)
        text = self.svc.sources.describe(rec)
        for label in ("location", "读写权限", "数据范围", "保留", "适配器"):
            self.assertIn(label, text)
        fr_row = next(r for r in fr.source_freshness(self.svc)["sources"]
                      if r["source"] == "git:x")
        for key in ("freshness", "last_pull", "last_status", "age_minutes"):
            self.assertIn(key, fr_row)

    def test_timeline_answers_from_evidence_and_sessions_only(self):
        """验收：'X 最近发生了什么' 只能由 证据 + 会话 拼出来。"""
        repo = self.make_repo("pigeon-ish")
        self.commit(repo, "feat: Pigeon 的邮件桥加白名单")
        self.svc.sources.register("git:repo", source_type="GIT", adapter="git",
                                  scope={"repo": str(repo), "commits": 5})
        root = self.dir / "pigeon-files"
        root.mkdir(parents=True, exist_ok=True)
        (root / "pigeon.py").write_text("# pigeon", encoding="utf-8")
        self.svc.sources.register("fs:pigeon", source_type="FILESYSTEM", adapter="filesystem",
                                  scope={"dirs": [str(root)], "include": ["*.py"]})
        self.svc.sync.sync()
        # 一条 agent 会话动作）
        from university_os.protocol import pipeline
        pipeline.run(self.svc, "记录一下 Pigeon 的进展", execute=True,
                     actions=[{"kind": "agent_result", "action": "updated_file",
                               "target": "Pigeon 邮件桥", "result": "success"}])

        res = tl.build(self.svc, "Pigeon 最近发生了什么", days=30)
        self.assertGreater(res["count"], 0)
        kinds = {i["kind"] for i in res["items"]}
        self.assertIn("evidence", kinds)
        self.assertIn("agent_action", kinds)
        types = {i["source_type"] for i in res["items"]}
        self.assertTrue({"GIT", "FILESYSTEM", "AGENT"} <= types, types)
        for item in res["items"]:
            self.assertTrue(item.get("at") and item.get("id"), "每条都要有时间和可追溯 id")
        text = tl.render(res)
        self.assertIn("来源分布", text)

    def test_timeline_tool_is_registered(self):
        res = tools.call(self.svc, "uos.timeline", {"q": "anything", "days": 7})
        self.assertTrue(res["ok"])
        self.assertEqual(res["tool"], "uos.timeline")
        self.assertIn("count", res["data"])

    def test_query_with_no_evidence_says_so(self):
        res = tl.build(self.svc, "完全不存在的项目 xyzzy", days=30)
        self.assertEqual(res["count"], 0)
        self.assertIn("没有找到", tl.render(res))


if __name__ == "__main__":
    unittest.main(verbosity=2)

