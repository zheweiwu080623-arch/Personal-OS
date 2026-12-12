"""三个验收指标的底层：Apple Music 库导出 / Bangumi / 歌单监测 / 《每周推荐》解析。

全部离线：CSV 与 JSON 都用 fixture 造，不读你真实文件、不联网。
盯的是"**不许编**"：解析不出就说解析不出、没有 id 就不假装有、有变化才留证据。
"""
from __future__ import annotations

import os
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import bangumi, config, music_library, watchers, yici   # noqa: E402
from university_os.orchestrator import build_services                      # noqa: E402

CSV = (
    "Track name,Artist name,Album,Playlist name,Type,ISRC,Apple - id\n"
    "和你,余佳运,幸福三部曲 - Single,Example Playlist,Playlist,FR2X42235995,1614398753\n"
    "Shiki no Uta,MINMI,Departure,Example Playlist,Playlist,JPVI00405950,1721843015\n"
    "才二十三,方大同,梦想家,2026 音乐回忆,Playlist,TWAA12400001,1111111111\n"
)
BGM = [
    {"collection_type": 1, "ep_status": 0, "rate": 0, "subject_type": 2,
     "subject": {"id": 37137, "name": "Example Series", "name_cn": "", "date": "2012-07-01"}},
    {"collection_type": 2, "ep_status": 0, "rate": 0, "subject_type": 2,
     "subject": {"id": 1234, "name": "白箱", "name_cn": "SHIROBAKO", "date": "2014-10-09"}},
]
WEEK = """# 本周推荐 · 2026-10-04

> 本周主题：**从本地库各挖一首**

## 🎵 一、本周音乐（本地库精选）

### 本周主打
**《苏丽珍》** — 方大同 · 2006 · 专辑《爱爱爱》
👀 搜：`苏丽珍 方大同`

| 歌曲 | 歌手 | 年份 | 为什么推荐 |
|---|---|---|---|
| 小镇姑娘 | 陶喆 | 2001 | 经典 |

## 📺 二、本周动画（从「想看」清单推进 1 部）

### ✅ 本周就看这部
**《命运石之门》(STEINS;GATE，2011)**

### 📌 其余「想看」备选（仍是本地清单）
星际牛仔、混沌武士、Example Series、花开伊吕波

### 🔥 当季跟进
- **我推的孩子 第三季**（2026）：OP ちゃんみな《TEST ME》很好听
- **强烈推荐先补第一季。**
"""


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-src-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.svc = build_services(self.dir, with_adapters=False)


class TestMusicLibrary(Base):
    def setUp(self):
        super().setUp()
        self.csv = self.dir / "My Apple Music Library.csv"
        self.csv.write_text(CSV, encoding="utf-8")

    def test_playlists_are_grouped(self):
        loaded = music_library.load(str(self.csv))
        self.assertTrue(loaded["ok"])
        self.assertEqual(len(loaded["playlists"]["Example Playlist"]), 2)
        self.assertEqual(loaded["count"], 3)

    def test_markdown_lists_every_song_and_never_truncates_silently(self):
        text = music_library.to_markdown("Example Playlist", path=str(self.csv))
        self.assertIn("共 **2** 首", text)
        self.assertIn("和你", text)
        self.assertIn("1614398753", text, "Apple id 要写出来（后面建歌单就靠它）")

    def test_unknown_playlist_is_reported_with_a_hint(self):
        text = music_library.to_markdown("不存在的榜单", path=str(self.csv))
        self.assertIn("没有这个歌单", text)
        self.assertIn("可用的歌单", text)

    def test_missing_file_is_reported_not_faked(self):
        loaded = music_library.load(str(self.dir / "没有这个.csv"))
        self.assertFalse(loaded["ok"])
        self.assertEqual(loaded["tracks"], [])

    def test_resolve_gives_the_apple_id(self):
        hit = music_library.resolve("和你", "余佳运", path=str(self.csv))
        self.assertEqual(hit["apple_id"], "1614398753")
        self.assertIsNone(music_library.resolve("没这首歌", path=str(self.csv)))

    def test_export_writes_the_file(self):
        out = self.dir / "out" / "Example Playlist.md"
        res = music_library.export_markdown("Example Playlist", str(out), path=str(self.csv))
        self.assertTrue(res["ok"])
        self.assertTrue(out.is_file())


class TestBangumi(Base):
    def test_import_and_lookup(self):
        path = self.dir / "bgm.json"
        path.write_text(__import__("json").dumps(BGM, ensure_ascii=False), encoding="utf-8")
        res = bangumi.import_json(self.dir, str(path))
        self.assertTrue(res["ok"])
        self.assertEqual(res["by_status"]["在看"], 1)
        store = bangumi.BangumiStore(self.dir)
        hit = store.find("Example Series")
        self.assertEqual(hit["subject_id"], 37137)
        self.assertEqual(hit["status"], "在看")
        self.assertIn("Example Series", bangumi.render(hit))

    def test_import_is_idempotent(self):
        import json
        path = self.dir / "bgm.json"
        path.write_text(json.dumps(BGM, ensure_ascii=False), encoding="utf-8")
        bangumi.import_json(self.dir, str(path))
        bangumi.import_json(self.dir, str(path))
        self.assertEqual(len(bangumi.BangumiStore(self.dir).all()), 2, "重复导入不该翻倍")

    def test_unknown_title_returns_none(self):
        self.assertIsNone(bangumi.BangumiStore(self.dir).find("没这部番"))


class TestYiCiParsing(Base):
    def test_parse_picks_music_and_anime_without_songs(self):
        parsed = yici.parse_week(WEEK, source="fixture.md")
        self.assertEqual(parsed["date"], "2026-10-04")
        titles = [r["title"] for r in parsed["music"]]
        self.assertIn("小镇姑娘", titles)
        self.assertIn("苏丽珍", titles)
        anime = [r["title"] for r in parsed["anime"]]
        self.assertIn("命运石之门", anime)
        self.assertIn("Example Series", anime, "「想看」备选里短英文名也算作品")
        self.assertIn("我推的孩子 第三季", anime)
        self.assertNotIn("TEST ME", anime, "OP 里的歌名不是番剧")
        self.assertNotIn("强烈推荐先补第一季", anime, "散文不是作品名")
        self.assertNotIn("苏丽珍", anime)

    def test_collapse_merges_season_variants(self):
        merged = {"a": {"title": "我推的孩子", "weeks": ["2026-09-06"], "wanted": False,
                        "why": "", "kind": "anime"},
                  "b": {"title": "我推的孩子 第四季", "weeks": ["2026-09-20"],
                        "wanted": True, "why": "", "kind": "anime"}}
        rows = yici.collapse(merged)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "我推的孩子")
        self.assertEqual(rows[0]["variants"], ["我推的孩子 第四季"])
        self.assertTrue(rows[0]["wanted"])

    def test_import_dir_is_idempotent(self):
        out = self.dir / "outputs"
        out.mkdir()
        (out / "每周推荐_2026-10-04.md").write_text(WEEK, encoding="utf-8")
        first = yici.import_dir(self.dir, str(out))
        again = yici.import_dir(self.dir, str(out))
        self.assertEqual(first["counts"], again["counts"])
        store = yici.YiCiStore(self.dir)
        self.assertEqual(len(store.all()), first["counts"]["music"] + first["counts"]["anime"])

    def test_playlist_uses_local_ids_and_counts_the_rest(self):
        out = self.dir / "outputs"
        out.mkdir()
        (out / "每周推荐_2026-10-04.md").write_text(WEEK, encoding="utf-8")
        (self.dir / "lib.csv").write_text(CSV, encoding="utf-8")
        yici.import_dir(self.dir, str(out))
        # 导出文件的位置属于个人配置：测试里用环境变量注入，不碰真实文件
        os.environ["UNIVERSITY_OS_MUSIC_EXPORT_CSV"] = str(self.dir / "lib.csv")
        self.addCleanup(os.environ.pop, "UNIVERSITY_OS_MUSIC_EXPORT_CSV", None)
        data = yici.music_playlist(self.dir, week="2026-10-04")
        self.assertTrue(data["ok"])
        self.assertEqual(data["playlist_name"], "每周推荐 2026-10-04")
        by_title = {t["title"]: t for t in data["tracks"]}
        self.assertEqual(by_title["小镇姑娘"]["song_id"], "", "本地导出里没有 → 留空等搜")
        self.assertIn("需要", by_title["小镇姑娘"]["id_how"])

    def test_attach_source_requires_a_human_and_a_url(self):
        out = self.dir / "outputs"
        out.mkdir()
        (out / "每周推荐_2026-10-04.md").write_text(WEEK, encoding="utf-8")
        yici.import_dir(self.dir, str(out))
        with self.assertRaises(PermissionError):
            yici.attach_source(self.dir, title="Example Series", url="https://x/y.mkv", by="agent")
        with self.assertRaises(ValueError):
            yici.attach_source(self.dir, title="Example Series", url="not-a-url")
        res = yici.attach_source(self.dir, title="Example Series", url="https://x/y.mkv")
        self.assertTrue(res["ok"])
        items = yici.download_items(self.dir)
        hit = [i for i in items if i["title"] == "Example Series"]
        self.assertTrue(hit)
        self.assertEqual(hit[0]["url"], "https://x/y.mkv")


class TestWatchers(Base):
    def test_add_is_human_only_and_no_duplicates(self):
        store = watchers.WatchStore(self.dir)
        with self.assertRaises(PermissionError):
            store.add("Example Playlist", by="agent")
        store.add("Example Playlist")
        with self.assertRaises(ValueError):
            store.add("Example Playlist")

    def test_diff_reports_added_and_removed(self):
        before = [{"id": "1", "title": "和你", "artist": "余佳运"}]
        after = [{"id": "1", "title": "和你", "artist": "余佳运"},
                 {"id": "2", "title": "小镇姑娘", "artist": "陶喆"}]
        change = watchers.diff(before, after)
        self.assertTrue(change["changed"])
        self.assertEqual([t["title"] for t in change["added"]], ["小镇姑娘"])
        self.assertEqual(change["removed"], [])

    def test_unchanged_snapshot_leaves_no_evidence(self):
        store = watchers.WatchStore(self.dir)
        rec = store.add("Example Playlist")

        class FakeClient:
            def find_playlist(self, name):
                return {"ok": True, "found": True, "playlist_id": "p.1"}

            def playlist_tracks(self, pid, source="library", limit=200):
                return {"ok": True, "tracks": [{"id": "1", "title": "和你", "artist": "余佳运"}],
                        "playlist_name": "Example Playlist"}

        first = watchers.check(self.svc, rec["id"], client=FakeClient())
        self.assertTrue(first["changed"], "第一次是建立基线")
        before = len(self.svc.evidence.all())
        second = watchers.check(self.svc, rec["id"], client=FakeClient())
        self.assertFalse(second["changed"])
        self.assertEqual(len(self.svc.evidence.all()), before, "没变化不该产生证据")

    def test_missing_credentials_is_reported(self):
        store = watchers.WatchStore(self.dir)
        rec = store.add("Example Playlist")
        out = watchers.check(self.svc, rec["id"], client=None)
        self.assertFalse(out["ok"])
        self.assertTrue(out["need_credentials"])


if __name__ == "__main__":
    unittest.main()
