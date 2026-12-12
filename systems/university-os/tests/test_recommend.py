"""Prompt 5 的**只读 + 只提案**一半：兴趣标签、资料库、候选、每周上限。

这一套测试盯的是**不许越界**，而不是"推荐得好不好"：

  ① 文件名的解析要诚实 —— `01. heart notes` 不能被读成艺人 `01`，
     `Mr. Brightside` 不能被腰斩成 `Mr`（2026-10-12 实测踩到的两个真 bug）；
  ② 宽泛标签不许靠一个单字母撞车（`R&B` 的 `b` 命中了 `そういう目B`）——
     **假命中比没有命中更糟**；
  ③ 没有 Apple Music 授权 → 只给**官方搜索链接**，并明说这是链接不是 API 结果；
  ④ 本阶段**不下载任何东西**、不发任何网络请求；
  ⑤ 去重与每周上限真的生效，重复运行不会把资料库撑成两份。
"""
from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config, recommend as rec, workflow_runner       # noqa: E402
from university_os.interests import InterestStore                         # noqa: E402
from university_os.media_library import MediaLibrary, fingerprint         # noqa: E402
from university_os.orchestrator import build_services                     # noqa: E402


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-rec-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.media = self.dir / "media"
        self.svc = build_services(self.dir, with_adapters=False)
        self.interests = InterestStore(self.dir)
        self.library = MediaLibrary(self.dir)
        # 只注册这一棵**临时**目录 —— 测试绝不扫真实磁盘
        (self.dir / "integrations.json").write_text(
            '{"library_dirs": ["' + str(self.media).replace("\\", "\\\\") + '"]}',
            encoding="utf-8")

    def make(self, rel: str, size: int = 1024) -> pathlib.Path:
        path = self.media / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"\0" * size)
        return path


# ====================================================== ① 文件名解析
class TestFilenameParsing(unittest.TestCase):
    """这两个 bug 都是真踩过的，所以钉死在测试里。"""

    CASES = (
        ("01. heart notes", "", "heart notes"),
        ("01. DADDY! DADDY! DO! feat.鈴木愛理", "", "DADDY! DADDY! DO! feat.鈴木愛理"),
        ("07. Mr. Brightside", "", "Mr. Brightside"),
        ("01. Love is Show( feat.高城れに)", "", "Love is Show( feat.高城れに)"),
        ("12 - そういう目B", "", "そういう目B"),
        ("宇多田ヒカル - First Love", "宇多田ヒカル", "First Love"),
        ("track03", "", "track03"),
    )

    def test_titles_with_periods_survive(self):
        for raw, artist, title in self.CASES:
            with self.subTest(raw=raw):
                self.assertEqual(rec._split_artist(raw), (artist, title))

    def test_track_number_is_never_an_artist(self):
        """"01" 是音轨号，不是歌手 —— 宁可留空。"""
        artist, _ = rec._split_artist("01. heart notes")
        self.assertEqual(artist, "")

    def test_media_extension_is_stripped_once(self):
        self.assertEqual(rec._strip_media_ext("01. heart notes.flac"), "01. heart notes")
        self.assertEqual(rec._strip_media_ext("Show 01 [BDRip].mkv"), "Show 01 [BDRip]")
        # 不是媒体后缀 → 原样返回（不能像 Path.stem 那样腰斩）
        self.assertEqual(rec._strip_media_ext("01. heart notes"), "01. heart notes")

    def test_single_letter_tokens_are_dropped(self):
        """`R&B` 不能贡献 `b`/`r` 这种会撞车的词，但 `ai`/`llm` 要留着。"""
        toks = rec._interest_tokens("Example Genre / R&B / Groove")
        self.assertNotIn("b", toks)
        self.assertNotIn("r", toks)
        self.assertIn("groove", toks)
        self.assertIn("ai", rec._interest_tokens("创作与 AI Agent 研究"))

    def test_haystack_includes_parent_folders(self):
        """"辉夜大小姐" 只在上层文件夹里，所以检索文本必须带目录。"""
        root = pathlib.Path(r"D:\media")
        res = type("R", (), {"id": str(root / "某番剧 S1" / "CD1" / "01. 曲名.flac")})()
        hay = rec._haystack(res, [root])
        self.assertIn("某番剧 S1", hay)
        self.assertIn("01. 曲名.flac", hay)


# ====================================================== ② 兴趣标签
class TestInterests(_Base):
    def test_seed_writes_the_reference_tags_once(self):
        first = self.interests.seed_if_empty()
        self.assertEqual(len(first), 8)
        self.assertEqual(self.interests.seed_if_empty(), [], "第二次不该再写")

    def test_duplicate_label_is_rejected(self):
        self.interests.add("Example Artist A", kind="artist")
        with self.assertRaises(ValueError):
            self.interests.add("Example Artist A", kind="music")

    def test_mute_keeps_the_tag_but_takes_it_out_of_recommendation(self):
        tag = self.interests.add("Example Artist B", kind="artist")
        self.interests.set_status(tag["id"], "muted")
        self.assertEqual([t["label"] for t in self.interests.active()], [])
        self.assertEqual(len(self.interests.all()), 1, "关掉 ≠ 删掉，要能回来")
        self.interests.set_status(tag["id"], "active")
        self.assertEqual([t["label"] for t in self.interests.active()], ["Example Artist B"])

    def test_bad_kind_and_bad_status_are_refused(self):
        with self.assertRaises(ValueError):
            self.interests.add("随便", kind="随便")
        tag = self.interests.add("游戏", kind="game")
        with self.assertRaises(ValueError):
            self.interests.set_status(tag["id"], "deleted")


# ====================================================== ③ 资料库
class TestLibrary(_Base):
    def test_fingerprint_ignores_punctuation_and_spacing(self):
        self.assertEqual(fingerprint("First Love", "宇多田ヒカル"),
                         fingerprint("first  love!", "  宇多田ヒカル "))

    def test_duplicate_title_returns_the_existing_row(self):
        a = self.library.add(title="heart notes", kind="music")
        b = self.library.add(title="Heart Notes!", kind="music")
        self.assertTrue(b.get("duplicate"))
        self.assertEqual(a["id"], b["id"])
        self.assertEqual(len(self.library.all()), 1)

    def test_same_url_is_also_deduped(self):
        url = str(self.media / "x.flac")
        self.library.add(title="甲", kind="music", url=url)
        second = self.library.add(title="乙", kind="music", url=url)
        self.assertTrue(second.get("duplicate"))
        self.assertEqual(len(self.library.all()), 1)

    def test_status_change_keeps_history(self):
        rec0 = self.library.add(title="heart notes", kind="music")
        self.library.set_status(rec0["id"], "已收藏", note="喜欢")
        row = self.library.get(rec0["id"])
        self.assertEqual(row["status"], "已收藏")
        self.assertEqual(row["history"][0]["from"], "待审阅")
        with self.assertRaises(ValueError):
            self.library.set_status(rec0["id"], "下载中")

    def test_local_availability_never_claims_a_download(self):
        rec0 = self.library.add(title="heart notes", kind="music",
                                availability="本地已有（5.6 MB）")
        self.assertIn("本地已有", rec0["availability"])
        self.assertNotIn("已下载", rec0["availability"])


# ====================================================== ④ 候选
class TestCandidates(_Base):
    def test_generic_tag_does_not_collide_on_one_letter(self):
        """回归：`12. そういう目B.flac` 曾被 `R&B` 的 `b` 判成命中。"""
        self.make("Music/12. そういう目B.flac")
        self.interests.add("Example Genre / R&B / Groove", kind="music")
        out = rec.music_candidates(self.svc, self.interests)
        self.assertEqual(out["from_local"], [], "宽泛标签不该靠单字母撞上任何文件")
        self.assertEqual(out["scanned"], 1, "但要说清楚它扫到了几个文件")

    def test_specific_tag_finds_local_files_with_clean_titles(self):
        self.make("MAD素材/[VCB] Example Anime/01. heart notes.flac")
        self.interests.add("Example Anime", kind="artist")
        out = rec.music_candidates(self.svc, self.interests)
        self.assertEqual(len(out["from_local"]), 1)
        row = out["from_local"][0]
        self.assertEqual(row["title"], "heart notes", "音轨号不能被当成标题或艺人")
        self.assertEqual(row["artist"], "")
        self.assertEqual(row["source"], "本地文件")
        self.assertTrue(pathlib.Path(row["url"]).exists())

    def test_apple_music_is_a_search_link_and_says_so(self):
        self.interests.add("Example Artist A", kind="artist")
        out = rec.music_candidates(self.svc, self.interests)
        self.assertEqual(len(out["apple_links"]), 1)
        link = out["apple_links"][0]
        self.assertTrue(link["url"].startswith(rec.APPLE_SEARCH))
        self.assertIn("不是 API 结果", link["why"])
        self.assertEqual(out["from_local"], [], "没授权就不该凭空产出曲目")

    def test_no_registered_dir_is_reported_not_faked(self):
        (self.dir / "integrations.json").unlink()
        self.interests.add("Example Artist A", kind="artist")
        out = rec.music_candidates(self.svc, self.interests)
        self.assertEqual(out["scanned"], 0)
        self.assertTrue(out["unavailable"], "没有注册目录要明说，不能装作找过了")

    def test_video_matches_by_folder_and_lists_grape_as_unverified(self):
        self.make("MAD素材/[VCB] Example Anime/[01][BDRip][1080p].mkv", size=2048)
        self.interests.add("Example Anime", kind="anime")

        class _Grape:
            def health_check(self):
                return {"ok": False, "detail": "没有新鲜的种子列表抓取"}

        class _Res:
            def get(self, key):
                return _Grape() if key == "sjtu_grape" else None

        self.svc.resources = _Res()
        out = rec.video_candidates(self.svc, self.interests)
        self.assertEqual(len(out["from_local"]), 1)
        self.assertNotIn(".mkv", out["from_local"][0]["title"])
        # 葡萄是"待验证来源"：没有下载链接，只有一句待决策
        self.assertTrue(out["needs_review"])
        self.assertEqual(out["needs_review"][0]["source"], "sjtu_grape")
        self.assertEqual(out["needs_review"][0]["ok"], False)


# ====================================================== ⑤ 每周汇总
class TestWeekly(_Base):
    def _seed_two(self):
        self.make("MAD素材/Example Anime/01. heart notes.flac")
        self.make("MAD素材/Example Anime/02. Love is Show.flac")
        self.interests.add("Example Anime", kind="artist")

    def test_write_false_touches_nothing(self):
        self._seed_two()
        res = rec.weekly(self.svc, write=False)
        self.assertEqual(res["schema"], "uos.weekly_interest.v1")
        self.assertFalse(res["data"]["writes_performed"])
        self.assertEqual(self.library.all(), [], "预览不许写库")
        self.assertEqual(len(res["data"]["music"]["from_local"]), 2)

    def test_write_true_lands_in_library_as_pending_review(self):
        self._seed_two()
        rec.weekly(self.svc, write=True)
        rows = self.library.all()
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["status"] == "待审阅" for r in rows))
        # 第二次跑：同样的候选必须被去重，而不是再来两条
        second = rec.weekly(self.svc, write=True)
        self.assertEqual(len(self.library.all()), 2)
        self.assertEqual(second["data"]["music"]["kept"], 0)
        self.assertTrue(second["data"]["duplicates"], "重复要说出来")

    def test_weekly_cap_is_enforced(self):
        for i in range(5):
            self.make(f"MAD素材/Example Anime/{i + 1:02d}. 曲目{i}.flac")
        self.interests.add("Example Anime", kind="artist")
        res = rec.weekly(self.svc, music_cap=2, write=True)
        self.assertEqual(len(self.library.all()), 2)
        self.assertEqual(len(res["data"]["capped"]), 3)

    def test_zero_hits_explains_itself_instead_of_looking_broken(self):
        self.make("Music/01. heart notes.flac")
        self.interests.add("Example Genre / R&B / Groove", kind="music")
        res = rec.weekly(self.svc, write=False)
        joined = " ".join(res["unknowns"])
        self.assertIn("扫到 1 个音乐文件", joined)
        self.assertIn("interests add", joined, "要说清怎么才能有命中")

    def test_no_network_call_happens_anywhere_in_this_path(self):
        """本阶段不联网：任何 HTTP 尝试都必须让测试炸掉。"""
        self._seed_two()
        import urllib.request
        with mock.patch.object(urllib.request, "urlopen",
                              side_effect=AssertionError("这一阶段不许联网")):
            self.assertFalse(rec.weekly(self.svc, write=False).get("network_used"))

    def test_render_marks_the_boundary_and_the_unknowns(self):
        self.interests.add("Example Artist A", kind="artist")
        text = rec.render(rec.weekly(self.svc, write=False))
        self.assertIn("不是 API 结果", text)
        self.assertIn("本阶段不下载任何东西", text)
        self.assertIn("## 不知道的事", text)
        self.assertIn("未授权", text)


# ====================================================== ⑥ 工作流
class TestWorkflow(_Base):
    def test_run_is_idempotent_and_proposes_only(self):
        self.make("MAD素材/Example Anime/01. heart notes.flac")
        self.interests.add("Example Anime", kind="artist")
        first = workflow_runner.run(self.svc, "weekly_interest_recommendation",
                                    scheduled_at="2026-10-12T09:00:00+08:00")
        self.assertEqual(first["status"], "done")
        self.assertTrue(first.get("report_path"))
        # 工作流会把提案收进**自己的**资料库（状态=待审阅），这是允许的内部写入
        self.assertEqual(len(self.library.all()), 1)
        self.assertEqual(self.library.all()[0]["status"], "待审阅")

        kinds = {a["kind"]: a for a in first.get("actions_proposed") or []}
        self.assertIn("apple_music_playlist", kinds, "建歌单要作为**提案**列出来")
        self.assertEqual(kinds["apple_music_playlist"]["approval"], "red")
        self.assertFalse(kinds["apple_music_playlist"]["executed"],
                         "第 5 步没授权 → 只能提案，绝不能已执行")

        again = workflow_runner.run(self.svc, "weekly_interest_recommendation",
                                    scheduled_at="2026-10-12T09:30:00+08:00")
        self.assertTrue(again.get("duplicate"), "同一档不许跑两次")

    def test_workflow_is_listed_as_runnable(self):
        self.assertIn("weekly_interest_recommendation", workflow_runner.WORKFLOWS)


if __name__ == "__main__":
    unittest.main()
