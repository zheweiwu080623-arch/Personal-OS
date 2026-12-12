"""Bangumi 官方 API 客户端（离线：注入假 transport）。

实机注意：2026-10-13 实测这台机器 **bgm.tv 解析不了**（DNS✗），
所以这个模块的联网路径暂时验不了；但**解析与降级逻辑**可以离线验穿。
"""
from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import bangumi_api as api, config, yici   # noqa: E402

SUBJECT = {"id": 37137, "name": "Example Series", "name_cn": "", "date": "2012-07-01",
           "platform": "TV", "total_episodes": 13,
           "rating": {"score": 7.1, "rank": 2100}}
EPISODES = {"data": [{"id": 1, "sort": 1, "name": "第1話", "name_cn": "", "airdate": "2012-07-01"},
                     {"id": 2, "sort": 2, "name": "第2話", "name_cn": "", "airdate": "2012-07-08"}],
            "total": 2}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-bgm-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.seen: list[dict] = []

    def transport(self, routes):
        def call(method, url, headers, body, timeout):
            self.seen.append({"method": method, "url": url, "headers": dict(headers),
                              "body": body})
            for needle, response in routes.items():
                if needle in url:
                    return response
            return 404, {"error": "not found"}
        return call


class TestSubject(Base):
    def test_parses_the_fields_we_need(self):
        out = api.subject(37137, transport=self.transport({"/v0/subjects/37137": (200, SUBJECT)}))
        self.assertTrue(out["ok"])
        self.assertEqual(out["eps"], 13)
        self.assertEqual(out["air_date"], "2012-07-01")
        self.assertEqual(out["score"], 7.1)

    def test_sends_a_user_agent(self):
        api.subject(37137, transport=self.transport({"/v0/subjects/37137": (200, SUBJECT)}))
        self.assertIn("User-Agent", self.seen[0]["headers"])
        self.assertIn("University-OS", self.seen[0]["headers"]["User-Agent"])

    def test_errors_are_translated(self):
        for status, want in ((404, "没有这个条目"), (403, "User-Agent"), (429, "频繁")):
            with self.subTest(status=status):
                out = api.subject(1, transport=self.transport({"/v0/subjects/1": (status, {})}))
                self.assertFalse(out["ok"])
                self.assertIn(want, out["reason"])

    def test_network_failure_is_reported_not_guessed(self):
        out = api.subject(1, transport=lambda *a, **kw: (0, {"error": "gaierror"}))
        self.assertFalse(out["ok"])
        self.assertIn("连不上", out["reason"])


class TestEpisodes(Base):
    def test_lists_episodes(self):
        out = api.episodes(37137, transport=self.transport({"/v0/episodes": (200, EPISODES)}))
        self.assertTrue(out["ok"])
        self.assertEqual(out["count"], 2)
        self.assertEqual(out["items"][0]["sort"], 1)

    def test_partial_rows_are_kept_when_a_later_page_fails(self):
        calls = {"n": 0}

        def transport(method, url, headers, body, timeout):
            calls["n"] += 1
            if calls["n"] == 1:
                return 200, {"data": [{"id": i, "sort": i} for i in range(100)], "total": 150}
            return 500, {"error": "boom"}

        out = api.episodes(37137, transport=transport)
        self.assertTrue(out["ok"], "已经拿到的分页不该被丢掉")
        self.assertEqual(out["count"], 100)


class TestEnrich(Base):
    def test_enrich_writes_episode_counts_back_to_the_store(self):
        out_dir = self.dir / "outputs"
        out_dir.mkdir()
        (out_dir / "每周推荐_2026-10-04.md").write_text(
            "# 本周推荐 · 2026-10-04\n\n## 📺 二、本周动画\n\n"
            "### ✅ 本周就看这部\n**《命运石之门》(STEINS;GATE，2011)**\n\n"
            "### 📌 其余「想看」备选\n星际牛仔、混沌武士、Example Series\n", encoding="utf-8")
        yici.import_dir(self.dir, str(out_dir))
        routes = {"/v0/subjects/999": (200, dict(SUBJECT, id=999, total_episodes=24)),
                  "/v0/subjects/37137": (200, SUBJECT)}
        # 命运石之门走搜索；Example Series 走搜索也一样（本地没有 Bangumi 记录时）
        routes["/v0/search/subjects"] = (200, {"data": [{"id": 999, "name": "STEINS;GATE"}]})
        res = api.enrich_demand(self.dir, transport=self.transport(routes))
        self.assertTrue(res["ok"])
        self.assertTrue(res["enriched"], "至少补上一条")
        stored = [r for r in yici.YiCiStore(self.dir).by_kind("anime")
                  if r.get("eps")]
        self.assertTrue(stored, "集数要写回条目")
        self.assertTrue(stored[0]["bangumi_id"])

    def test_unmatched_titles_stay_unknown(self):
        out_dir = self.dir / "outputs"
        out_dir.mkdir()
        (out_dir / "每周推荐_2026-10-04.md").write_text(
            "# 本周推荐 · 2026-10-04\n\n## 📺 二、本周动画\n\n"
            "### 📌 其余「想看」备选\n"
            "完全不存在的作品名A、完全不存在的作品名B、完全不存在的作品名C\n",
            encoding="utf-8")
        yici.import_dir(self.dir, str(out_dir))
        res = api.enrich_demand(self.dir, transport=self.transport({}))
        self.assertTrue(res["ok"])
        self.assertEqual(res["enriched"], [])
        self.assertTrue(res["unknown"], "查不到要如实记下来")


if __name__ == "__main__":
    unittest.main()
