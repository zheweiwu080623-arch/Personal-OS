"""Phase 6 —— 多设备（Device → Local Event → Queue → Sync → Evidence → Canonical State）。

构建指令 §9 的十项验收，逐个落地：
  1 PC 完成 Task · 2 Tablet 加 Note · 3 Phone 建 Event · 4 Tablet offline · 5 reconnect ·
  6 duplicate event · 7 conflicting event · 8 permission denied · 9 Pigeon remote execution ·
  10 result returned

外加这一阶段的结构性断言：设备**不保存** Canonical State、可重放安全、每台设备独立身份/权限/撤销/审计。
"""
from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config                                     # noqa: E402
from university_os.evidence import conflicts as cf                   # noqa: E402
from university_os.orchestrator import build_services                # noqa: E402


class DeviceBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-dev-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.svc = build_services(self.dir, with_adapters=False)

    # ---- 设备侧 ----
    def add_device(self, device_id, dtype, **kw):
        self.svc.devices.register(device_id, dtype=dtype, **kw)
        token = self.svc.devices.issue_token(device_id)
        self.svc.devices.heartbeat(device_id)
        return token

    def push(self, device_id, channel, *, token="", event="", at="", **data):
        return self.svc.device_queue.append(device_id, channel=channel, event=event,
                                            data=data, at=at, token=token)

    def connect(self, device_id):
        src = f"device-inbox:{device_id}"
        if not self.svc.sources.get(src):
            self.svc.sources.register(src, source_type="DEVICE", adapter="device-inbox",
                                      scope={"devices": [device_id]}, device=device_id,
                                      note="设备离线队列")
        return src

    def sync_device(self, device_id):
        src = self.connect(device_id)
        summary = self.svc.sync.sync([src])
        return next(r for r in summary["sources"] if r["source_id"] == src)

    def evidence_of(self, device_id):
        return [
            r for r in self.svc.evidence.all()
            if (r.get("provenance") or {}).get("device") == device_id
        ]


class FakePigeon:
    """假的 Pigeon：只提供 send_plan（真发送是 RED，永远不在这里做）。"""

    name = "fake-pigeon"

    def __init__(self):
        self.calls = []

    def send_plan(self, to, subject, body):
        self.calls.append({"to": to, "subject": subject, "body": body})
        return {"planned": True, "to": to, "subject": subject, "body_chars": len(str(body)),
                "note": "发送属于 RED：只出计划"}


class TestDeviceRegistry(DeviceBase):
    def test_device_records_required_fields(self):
        self.add_device("device:tablet", "TABLET")
        rec = self.svc.devices.get("device:tablet")
        for field in ("id", "type", "capabilities", "status", "last_seen", "permission_scope"):
            self.assertIn(field, rec)
        self.assertEqual(rec["type"], "TABLET")

    def test_tablet_first_phase_channels_only(self):
        self.add_device("device:tablet", "TABLET")
        channels = self.svc.devices.scope_of("device:tablet")["channels"]
        self.assertEqual(sorted(channels), ["notes", "reading_notes", "task_inbox"])
        for forbidden in ("photos", "downloads", "browser", "documents"):
            ok, why = self.svc.devices.is_allowed("device:tablet", channel=forbidden)
            self.assertFalse(ok, f"{forbidden} 不该被允许")

    def test_device_does_not_hold_canonical_state(self):
        """设备只产生本地事件；Canonical State 只在 OS 侧推导。"""
        token = self.add_device("device:tablet", "TABLET")
        state = self.svc.state.get()
        self.assertNotIn("tablet", str(state.get("pending_tasks")))
        self.push("device:tablet", "notes", token=token, title="线性代数第 3 章笔记")
        self.sync_device("device:tablet")
        state2 = self.svc.state.get()
        # 设备只出现在"设备"那一栏（状态/在线），不会变成任务的副本
        self.assertTrue(any(d["id"] == "device:tablet" for d in state2["devices"]))
        self.assertEqual(state2["pending_tasks"], state["pending_tasks"])


class TestAcceptanceScenarios(DeviceBase):
    def test_1_pc_completes_task(self):
        task = self.svc.plan.add_task("PC 上写的任务")["id"]
        token = self.add_device("device:pc", "PC")
        self.push("device:pc", "task_inbox", token=token, task_id=task, state="done")
        row = self.sync_device("device:pc")
        self.assertEqual(row["status"], "ok")
        ev = next(r for r in self.evidence_of("device:pc") if r["event"] == "task_checked")
        self.assertEqual(ev["family"], 1)
        self.assertEqual(ev["related_task"], task)
        self.assertEqual(ev["confidence"], "MEDIUM")

    def test_2_tablet_note_becomes_evidence(self):
        token = self.add_device("device:tablet", "TABLET")
        self.push("device:tablet", "notes", token=token, title="冰菓 笔记",
                  course="ENGL1000J")
        self.sync_device("device:tablet")
        ev = next(r for r in self.evidence_of("device:tablet") if r["event"] == "note_created")
        self.assertIn("冰菓 笔记", ev["subject"])
        self.assertEqual(ev["source"], "device-inbox:device:tablet")
        self.assertEqual(ev["data"]["channel"], "notes")
        self.assertEqual(ev["provenance"]["device"], "device:tablet")

    def test_3_phone_creates_calendar_event(self):
        token = self.add_device("device:phone", "PHONE")
        self.push("device:phone", "calendar", token=token, title="组会", date="2026-10-14")
        self.sync_device("device:phone")
        ev = next(r for r in self.evidence_of("device:phone") if r["event"] == "event_created")
        self.assertEqual(ev["family"], 0, "设备建的日历事件也是中性的")

    def test_4_and_5_offline_then_reconnect(self):
        token = self.add_device("device:tablet", "TABLET")
        self.push("device:tablet", "notes", token=token, title="离线时写的笔记")
        # 掉线：心跳停留在过去 → sweep 标 offline → 同步跳过它的来源
        self.svc.devices.heartbeat("device:tablet", at="2020-01-01T00:00:00+00:00")
        self.svc.devices.sweep()
        row = self.sync_device("device:tablet")
        self.assertEqual(row["status"], "offline")
        self.assertEqual(self.evidence_of("device:tablet"), [], "离线时不该拉取")
        self.assertEqual(self.svc.device_queue.pending("device:tablet"), 1, "事件还在队列里")

        # 重连：心跳回来 → 再同步 → 队列排空
        self.svc.devices.heartbeat("device:tablet")
        row2 = self.sync_device("device:tablet")
        self.assertEqual(row2["status"], "ok")
        self.assertEqual(len(self.evidence_of("device:tablet")), 1)
        self.assertEqual(self.svc.device_queue.pending("device:tablet"), 0)
        self.assertIn("已确认消费", row2["detail"])

    def test_6_duplicate_event_is_deduplicated(self):
        token = self.add_device("device:tablet", "TABLET")
        line = self.push("device:tablet", "notes", token=token, title="同一条笔记")
        self.sync_device("device:tablet")
        # 设备把同一条事件 id 再报一次（重连后常见的重复投递）
        self.svc.device_queue.append("device:tablet", channel="notes",
                                     event_id=line["id"], token=token,
                                     data={"title": "同一条笔记"})
        row = self.sync_device("device:tablet")
        self.assertEqual(row["duplicates"], 1)
        self.assertEqual(len(self.evidence_of("device:tablet")), 1)

    def test_6b_replay_is_safe(self):
        """没确认消费就重放：证据不会重复（去重键 = 设备事件 id）。"""
        token = self.add_device("device:tablet", "TABLET")
        self.push("device:tablet", "notes", token=token, title="会被重放的笔记")
        # 手工模拟"读到了但没确认消费"
        adapter_src = self.connect("device:tablet")
        from university_os.evidence.adapters import build_adapter
        rec = self.svc.sources.get(adapter_src)
        adapter = build_adapter(rec, context={"data_dir": self.dir, "devices": self.svc.devices})
        first = [self.svc.evidence.add(ev) for ev in adapter.emit_evidence()]
        again = [self.svc.evidence.add(ev) for ev in adapter.emit_evidence()]
        self.assertEqual(len(self.svc.evidence.all()), 1)
        self.assertTrue(all(r.get("duplicate") for r in again))
        self.assertEqual(self.svc.device_queue.pending("device:tablet"), 1,
                         "没走 after_commit，所以还没确认消费")

    def test_7_conflicting_device_claims(self):
        """PC 说 pending、平板说 done → 不许静默覆盖。"""
        task = self.svc.plan.add_task("两边说法不一致的任务")["id"]
        pc = self.add_device("device:pc", "PC")
        tab = self.add_device("device:tablet", "TABLET")
        self.push("device:pc", "task_inbox", token=pc, task_id=task, state="pending")
        self.push("device:tablet", "task_inbox", token=tab, task_id=task, state="done")
        self.sync_device("device:pc")
        self.sync_device("device:tablet")
        conflicts = self.svc.evidence.conflicts()
        self.assertEqual(len(conflicts), 2, "两条说法都该被标成 CONFLICTED")
        self.assertEqual(self.svc.plan.col("tasks").get(task)["status"], "open",
                         "冲突期间任务状态不动")
        groups = cf.groups(self.svc)
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]["subject"], f"task:{task}")
        note = cf.render(groups)
        self.assertIn("未裁决冲突", note)

    def test_7b_resolve_by_timestamp_and_evidence(self):
        task = self.svc.plan.add_task("裁决任务")["id"]
        pc = self.add_device("device:pc", "PC")
        tab = self.add_device("device:tablet", "TABLET")
        self.push("device:pc", "task_inbox", token=pc, task_id=task, state="pending",
                  at="2026-10-12T08:00:00+00:00")
        self.push("device:tablet", "task_inbox", token=tab, task_id=task, state="done",
                  at="2026-10-12T09:00:00+00:00")
        self.sync_device("device:pc")
        self.sync_device("device:tablet")
        out = cf.resolve(self.svc, f"task:{task}", strategy="timestamp")
        self.assertTrue(out["resolved"])
        self.assertEqual(out["winner"]["event"], "task_checked", "按时间：后来报的算数")
        self.assertEqual(len(out["rejected"]), 1)
        self.assertEqual(self.svc.evidence.conflicts(), [], "裁决后不再有未决冲突")

    def test_7c_resolve_by_user_choice(self):
        task = self.svc.plan.add_task("用户裁决任务")["id"]
        pc = self.add_device("device:pc", "PC")
        tab = self.add_device("device:tablet", "TABLET")
        self.push("device:pc", "task_inbox", token=pc, task_id=task, state="pending")
        self.push("device:tablet", "task_inbox", token=tab, task_id=task, state="done")
        self.sync_device("device:pc")
        self.sync_device("device:tablet")
        pending = self.svc.evidence.conflicts()
        chosen = next(r for r in pending if r["event"] == "task_unchecked")["id"]
        out = cf.resolve(self.svc, f"task:{task}", strategy="user", chosen_id=chosen,
                         note="我还没做")
        self.assertEqual(out["winner"]["id"], chosen)
        self.assertIn("用户指定", out["basis"])

    def test_8_permission_denied_channel(self):
        token = self.add_device("device:tablet", "TABLET")
        self.push("device:tablet", "documents", token=token, path="C:/x.docx")
        row = self.sync_device("device:tablet")
        self.assertEqual(row["status"], "ok", "来源本身可用，是这一条事件被拒")
        denied = [r for r in self.evidence_of("device:tablet")
                  if r["event"] == "permission_denied"]
        self.assertEqual(len(denied), 1)
        self.assertIn("权限范围不含通道", denied[0]["data"]["reason"])
        self.assertEqual(self.svc.device_queue.pending("device:tablet"), 1,
                         "被拒的事件不算消费（还能人工处理）")

    def test_8b_wrong_token_is_rejected(self):
        self.add_device("device:tablet", "TABLET")
        self.push("device:tablet", "notes", token="devtok_forged", title="伪造的身份")
        self.sync_device("device:tablet")
        denied = [r for r in self.evidence_of("device:tablet")
                  if r["event"] == "permission_denied"]
        self.assertTrue(denied)
        self.assertIn("令牌不匹配", denied[0]["data"]["reason"])
        self.assertEqual([r for r in self.evidence_of("device:tablet")
                          if r["event"] == "note_created"], [])

    def test_8c_one_device_cannot_push_as_another(self):
        tab = self.add_device("device:tablet", "TABLET")
        self.add_device("device:phone", "PHONE")
        # 平板拿到自己的令牌，却往手机的名义下推（用手机的队列文件 + 平板的令牌）
        self.svc.device_queue.append("device:phone", channel="notes", token=tab,
                                     data={"title": "冒充手机"})
        self.sync_device("device:phone")
        self.assertEqual([r for r in self.evidence_of("device:phone")
                          if r["event"] == "note_created"], [])
        denied = [r for r in self.evidence_of("device:phone")
                  if r["event"] == "permission_denied"]
        self.assertTrue(denied)

    def test_8d_revoked_device_stops_working(self):
        token = self.add_device("device:tablet", "TABLET")
        self.svc.devices.revoke("device:tablet", reason="平板丢了")
        self.push("device:tablet", "notes", token=token, title="丢了以后写的")
        row = self.sync_device("device:tablet")
        self.assertEqual(row["status"], "unavailable")
        self.assertIn("撤销", row["detail"])
        self.assertEqual(self.evidence_of("device:tablet"), [])
        ok, why = self.svc.devices.is_allowed("device:tablet", channel="notes")
        self.assertFalse(ok)
        # 历史证据保留
        self.assertEqual(self.svc.devices.get("device:tablet")["status"], "revoked")

    def test_9_10_pigeon_remote_execution_round_trip(self):
        """OS → Agent → Pigeon → Tablet → Action → Result → Evidence。"""
        self.add_device("device:tablet", "TABLET")
        fake = FakePigeon()
        self.svc.pigeon = fake          # 接上（假的）Pigeon：真发送仍然是 RED
        # 平板默认 may_execute=false → 先被权限拦住
        blocked = self.svc.remote.execute("device:tablet", "open_note", {"id": "n1"})
        self.assertEqual(blocked["status"], "denied")
        self.svc.devices.set_scope("device:tablet", {"may_execute": True})

        # 演练：不发送、不执行、不产生证据
        plan = self.svc.remote.execute("device:tablet", "open_note", {"id": "n1"})
        self.assertEqual(plan["status"], "planned")
        self.assertEqual(self.svc.evidence.all(), [])

        # 真跑（需要 approved）：Pigeon 只出计划；结果回传成证据
        out = self.svc.remote.execute("device:tablet", "open_note", {"id": "n1"},
                                      dry_run=False, approved=True)
        self.assertEqual(out["status"], "ok")
        self.assertIsNotNone(out["plan"], "Pigeon 参与其中（只返回计划，不真发信）")
        self.assertTrue(fake.calls, "Pigeon 确实被调用了")
        self.assertIn("RED", out["plan"]["note"])
        ev = self.svc.evidence.get(out["evidence"])
        self.assertEqual(ev["event"], "remote_result")
        self.assertEqual(ev["family"], 0, "远程执行结果不直接改状态")
        self.assertEqual(ev["data"]["device"], "device:tablet")
        self.assertEqual(len(self.svc.remote.jobs_of("device:tablet")), 2)
        kinds = [e["event_type"] for e in self.svc.events.all()]
        self.assertIn("remote_executed", kinds)

    def test_remote_result_does_not_complete_a_task(self):
        self.add_device("device:pc", "PC")
        task = self.svc.plan.add_task("远程执行的任务")["id"]
        self.svc.criteria.set(task, [{"kind": "evidence", "event": "remote_result"}])
        self.svc.remote.execute("device:pc", "write_note", {"task_id": task},
                                dry_run=False, approved=True)
        res = self.svc.evaluator.evaluate(task)
        self.assertEqual(res["verdict"], "UNKNOWN")
        self.assertEqual(self.svc.plan.col("tasks").get(task)["status"], "open")


class TestSecurityAndAudit(DeviceBase):
    def test_each_device_has_its_own_scope_and_token(self):
        t1 = self.add_device("device:pc", "PC")
        t2 = self.add_device("device:tablet", "TABLET")
        self.assertNotEqual(t1, t2)
        self.assertTrue(self.svc.devices.verify_token("device:pc", t1)[0])
        self.assertFalse(self.svc.devices.verify_token("device:pc", t2)[0])
        self.assertNotEqual(self.svc.devices.scope_of("device:pc"),
                            self.svc.devices.scope_of("device:tablet"))

    def test_device_events_are_auditable_per_device(self):
        token = self.add_device("device:tablet", "TABLET")
        self.push("device:tablet", "notes", token=token, title="可审计的笔记")
        self.sync_device("device:tablet")
        per_device = [e for e in self.svc.events.all()
                      if str(e.get("source")).startswith("device:")]
        self.assertTrue(per_device)
        ev = self.evidence_of("device:tablet")[0]
        self.assertEqual(ev["provenance"]["device"], "device:tablet")
        self.assertTrue(ev["provenance"]["device_event_id"])

    def test_scope_can_be_narrowed(self):
        self.add_device("device:tablet", "TABLET")
        self.svc.devices.set_scope("device:tablet", {"channels": ["notes"], "may_push": True})
        self.assertTrue(self.svc.devices.is_allowed("device:tablet", channel="notes")[0])
        self.assertFalse(self.svc.devices.is_allowed("device:tablet", channel="task_inbox")[0])
        self.svc.devices.set_scope("device:tablet", {"may_push": False})
        self.assertFalse(self.svc.devices.is_allowed("device:tablet", channel="notes")[0])

    def test_queue_is_scoped_per_device(self):
        t1 = self.add_device("device:pc", "PC")
        t2 = self.add_device("device:tablet", "TABLET")
        self.push("device:pc", "task_inbox", token=t1, task_id="t", state="done")
        self.sync_device("device:tablet")
        self.assertEqual(self.evidence_of("device:tablet"), [])
        self.assertEqual(self.svc.device_queue.pending("device:pc"), 1)
        self.assertEqual(self.svc.device_queue.pending("device:tablet"), 0)
        self.assertNotEqual(self.svc.device_queue.path("device:pc"),
                            self.svc.device_queue.path("device:tablet"))


if __name__ == "__main__":
    unittest.main(verbosity=2)

