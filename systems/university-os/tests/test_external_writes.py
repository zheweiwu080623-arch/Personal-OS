"""Prompt 5 的**对外写入**一半（第 5、6 步）：计划自动出，执行必须人点头。

这一套测试全部围绕"**不许自己动起来**"：

  ① 下载策略默认全关，而且 Agent 改不动（只有 `by="user"` 行）；
  ② 没批准 → 只申请批准，不动手；
  ③ 批准了但没凭据 → 如实报"缺凭据"，**不假装成功**；
  ④ 有凭据但没客户端 → 也如实报，仍然不动手；
  ⑤ 默认**不联网**：客户端不会被调用，只给预演请求；
  ⑥ 一次批准只能执行一次，而且**绑死在那份计划上**（换计划就拒）；
  ⑦ 令牌值**永远不出现在输出里**。
"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config, external_writes as ew                    # noqa: E402
from university_os.media_library import MediaLibrary                       # noqa: E402
from university_os.orchestrator import build_services                      # noqa: E402


class _FakeAppleClient:
    """假的 Apple Music 客户端：只记"有没有被调用过"。"""

    def __init__(self, ok: bool = True):
        self.calls: list[dict] = []
        self.ok = ok

    def prepared_request(self, plan: dict) -> dict:
        return {"method": "POST", "url": "https://api.music.apple.com/v1/me/library/playlists",
                "body": {"attributes": {"name": plan.get("target")},
                         "tracks": len(plan.get("payload", {}).get("tracks") or [])},
                "note": "预演：没有发出去"}

    def create_playlist(self, plan: dict) -> dict:
        self.calls.append(plan)
        return {"ok": self.ok, "reason": "已建歌单（假客户端）" if self.ok else "假客户端失败"}


class WriteBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-wr-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.svc = build_services(self.dir, with_adapters=False)
        self.store = ew.WritePlanStore(self.dir)
        self.library = MediaLibrary(self.dir)

    def seed_music(self, n: int = 2, status: str = "待审阅", authorization: str = "unknown"):
        for i in range(n):
            self.library.add(title=f"曲目{i}", kind="music", artist="某人",
                             source="本地文件", reason="测试", status=status,
                             authorization=authorization)

    def make_plan(self, n: int = 2, **kw) -> dict:
        self.seed_music(n, **kw)
        out = ew.plan_playlist(self.svc)
        self.assertTrue(out["ok"], out.get("reason"))
        return out["plan"]

    def approve_once(self, plan_id: str) -> tuple[str, dict]:
        """第一次 execute 只申请批准；第二次带上批准去执行。"""
        first = ew.execute(self.svc, plan_id)
        self.assertTrue(first.get("need_approval"), first)
        req = first["request_id"]
        self.svc.gate.approve(req, by="user")
        return req, first


# ====================================================== ① 策略
class TestDownloadPolicy(WriteBase):
    def test_defaults_are_all_off(self):
        policy = ew.DownloadPolicy(self.dir).get()
        self.assertFalse(policy["auto_download"])
        self.assertEqual(policy["network"], "off")
        self.assertEqual(policy["max_size_mb"], 0)
        self.assertTrue(policy["require_clear_authorization"])

    def test_agent_cannot_open_the_door(self):
        policy = ew.DownloadPolicy(self.dir)
        with self.assertRaises(PermissionError):
            policy.set(by="agent", auto_download=True)
        self.assertFalse(policy.get()["auto_download"], "被拒之后也不能偷偷生效")

    def test_bad_field_and_bad_network_are_refused(self):
        policy = ew.DownloadPolicy(self.dir)
        with self.assertRaises(ValueError):
            policy.set(by="user", 偷偷加字段=True)
        with self.assertRaises(ValueError):
            policy.set(by="user", network="有时候")

    def test_human_can_open_it_and_it_sticks(self):
        ew.DownloadPolicy(self.dir).set(by="user", auto_download=True, network="on")
        again = ew.DownloadPolicy(self.dir).get()
        self.assertTrue(again["auto_download"])
        self.assertEqual(again["network"], "on")

    def test_download_plan_says_why_it_does_nothing(self):
        self.seed_music(1)
        out = ew.plan_downloads(self.svc)
        self.assertFalse(out["executable"])
        self.assertIn("auto_download", out["reason"])
        self.assertTrue(out["candidates"], "候选可以列，但要明说没下载")


# ====================================================== ② 计划
class TestPlans(WriteBase):
    def test_no_music_means_no_plan(self):
        out = ew.plan_playlist(self.svc)
        self.assertFalse(out["ok"])
        self.assertIn("recommend", out["reason"])

    def test_plan_is_red_and_not_executed(self):
        plan = self.make_plan()
        self.assertEqual(plan["approval"], "red")
        self.assertFalse(plan["executed"])
        self.assertEqual(plan["status"], "待授权")
        self.assertEqual(plan["payload"]["track_count"], 2)

    def test_same_plan_is_not_registered_twice(self):
        plan = self.make_plan()
        again = ew.plan_playlist(self.svc)
        self.assertTrue(again.get("plan", {}).get("duplicate"))
        self.assertEqual(len(self.store.all()), 1)

    def test_unverified_source_is_skipped_not_laundered(self):
        self.seed_music(1)
        self.library.add(title="葡萄来的东西", kind="music", status="待审阅",
                         authorization="待验证来源")
        out = ew.plan_playlist(self.svc)
        titles = [t["title"] for t in out["plan"]["payload"]["tracks"]]
        self.assertNotIn("葡萄来的东西", titles, "来源没确认的东西不许进歌单")
        self.assertTrue(out["skipped"])

    def test_ignored_items_do_not_enter_the_playlist(self):
        self.seed_music(1, status="已忽略")
        self.assertFalse(ew.plan_playlist(self.svc)["ok"])


# ====================================================== ③ 三重闸门
class TestExecute(WriteBase):
    def test_without_approval_it_only_asks(self):
        plan = self.make_plan()
        out = ew.execute(self.svc, plan["id"])
        self.assertTrue(out["need_approval"])
        self.assertFalse(out["ok"])
        self.assertEqual(len(self.svc.gate.pending()), 1, "要真的排进待批准队列")
        self.assertFalse(self.store.get(plan["id"])["executed"])

    def test_approved_but_no_credentials_is_reported_honestly(self):
        plan = self.make_plan()
        req, _ = self.approve_once(plan["id"])
        with mock.patch.dict("os.environ",
                             {key: "" for key in ew.APPLE_TOKEN_ENVS}):
            out = ew.execute(self.svc, plan["id"], approval_id=req)
        self.assertTrue(out["need_credentials"])
        self.assertFalse(out["ok"])
        self.assertEqual(self.store.get(plan["id"])["status"], "未配置")
        self.assertFalse(self.store.get(plan["id"])["executed"])

    def test_with_credentials_but_no_client_it_still_refuses(self):
        plan = self.make_plan()
        req, _ = self.approve_once(plan["id"])
        (self.dir / "secrets").mkdir(exist_ok=True)
        (self.dir / ew.APPLE_SECRET_FILE).write_text(
            json.dumps({"user_token": "TOKEN-VALUE-SHOULD-NEVER-BE-PRINTED"}),
            encoding="utf-8")
        out = ew.execute(self.svc, plan["id"], approval_id=req)
        self.assertTrue(out["need_client"])
        self.assertIn("不假装成功", out["reason"])

    def test_network_is_off_by_default_client_never_called(self):
        plan = self.make_plan()
        req, _ = self.approve_once(plan["id"])
        (self.dir / ew.APPLE_SECRET_FILE).parent.mkdir(exist_ok=True)
        (self.dir / ew.APPLE_SECRET_FILE).write_text('{"user_token": "x"}', encoding="utf-8")
        client = _FakeAppleClient()
        out = ew.execute(self.svc, plan["id"], approval_id=req, client=client)
        self.assertTrue(out["need_network"])
        self.assertEqual(client.calls, [], "默认不联网：客户端一次都不许被调用")
        self.assertIn("body", out["prepared_request"])

    def test_full_path_executes_only_when_everything_is_open(self):
        plan = self.make_plan()
        req, _ = self.approve_once(plan["id"])
        (self.dir / ew.APPLE_SECRET_FILE).parent.mkdir(exist_ok=True)
        (self.dir / ew.APPLE_SECRET_FILE).write_text('{"user_token": "x"}', encoding="utf-8")
        client = _FakeAppleClient()
        out = ew.execute(self.svc, plan["id"], approval_id=req, client=client,
                         allow_network=True)
        self.assertTrue(out["ok"])
        self.assertEqual(len(client.calls), 1)
        row = self.store.get(plan["id"])
        self.assertEqual(row["status"], "已完成")
        self.assertTrue(row["executed"])

    def test_one_approval_is_used_once(self):
        plan = self.make_plan()
        req, _ = self.approve_once(plan["id"])
        (self.dir / ew.APPLE_SECRET_FILE).parent.mkdir(exist_ok=True)
        (self.dir / ew.APPLE_SECRET_FILE).write_text('{"user_token": "x"}', encoding="utf-8")
        ew.execute(self.svc, plan["id"], approval_id=req, client=_FakeAppleClient(),
                   allow_network=True)
        again = ew.execute(self.svc, plan["id"], approval_id=req, client=_FakeAppleClient(),
                           allow_network=True)
        self.assertFalse(again["ok"])
        self.assertIn("用过", again["reason"])

    def test_a_refused_attempt_does_not_burn_the_approval(self):
        """实测踩到的坑：把批准消费放在凭据检查之前，"没配令牌"这种**什么都没做**
        的尝试也会烧掉一次批准，用户得重新批准。现在只在真要发出去时才消费。"""
        plan = self.make_plan()
        req, _ = self.approve_once(plan["id"])
        with mock.patch.dict("os.environ",
                             {key: "" for key in ew.APPLE_TOKEN_ENVS}):
            refused = ew.execute(self.svc, plan["id"], approval_id=req)
        self.assertTrue(refused["need_credentials"])
        # 配好令牌后，**同一次批准**应该还能用
        (self.dir / ew.APPLE_SECRET_FILE).parent.mkdir(exist_ok=True)
        (self.dir / ew.APPLE_SECRET_FILE).write_text('{"user_token": "x"}', encoding="utf-8")
        client = _FakeAppleClient()
        out = ew.execute(self.svc, plan["id"], approval_id=req, client=client,
                         allow_network=True)
        self.assertTrue(out["ok"], out.get("reason"))
        self.assertEqual(len(client.calls), 1)

    def test_approval_is_bound_to_that_exact_plan(self):
        first = self.make_plan(1)
        req, _ = self.approve_once(first["id"])
        self.library.add(title="另一首", kind="music", artist="别人", status="待审阅",
                         authorization="unknown")
        second = self.plan_for_new()
        out = ew.execute(self.svc, second["id"], approval_id=req)
        self.assertFalse(out["ok"])
        self.assertIn("另一个动作", out["reason"])

    def plan_for_new(self) -> dict:
        # 直接登记第二份计划（payload 不同 → 指纹不同）
        store = ew.WritePlanStore(self.dir)
        return store.plan("apple_music_playlist", target="另一个歌单",
                          payload={"playlist_name": "另一个歌单",
                                   "tracks": [{"title": "另一首"}], "track_count": 1})


# ====================================================== ④ 凭据
class TestCredentials(WriteBase):
    def test_token_value_never_appears_in_the_report(self):
        marker = "SECRET-TOKEN-VALUE-12345"
        with mock.patch.dict("os.environ",
                             {"UNIVERSITY_OS_APPLE_MUSIC_USER_TOKEN": marker}):
            creds = ew.apple_music_credentials(self.dir)
        blob = json.dumps(creds, ensure_ascii=False)
        self.assertTrue(creds["ok"])
        self.assertNotIn(marker, blob, "令牌本身绝不许出现在返回值 / 日志 / 报告里")
        self.assertIn("UNIVERSITY_OS_APPLE_MUSIC_USER_TOKEN", blob)

    def test_missing_credentials_explain_where_to_put_them(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            creds = ew.apple_music_credentials(self.dir)
        self.assertFalse(creds["ok"])
        self.assertIn("secrets", creds["detail"])

    def test_no_network_anywhere_in_planning(self):
        import urllib.request
        self.seed_music(1)
        with mock.patch.object(urllib.request, "urlopen",
                              side_effect=AssertionError("规划阶段不许联网")):
            ew.plan_playlist(self.svc)
            ew.plan_downloads(self.svc)


if __name__ == "__main__":
    unittest.main()
