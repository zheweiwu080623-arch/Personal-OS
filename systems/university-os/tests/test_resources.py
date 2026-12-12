"""Phase 7 —— Resource Layer 的测试（离线；真实站点只出现为"要不要抓"的提示）。

这一层最重要的不是"能搜到资源"，而是三条不变量：
  1. **不持有凭据**（构造函数带 password 直接报错；不自己发请求）；
  2. **不自动下载**（下载只返回选项 + 门槛，`auto_download=false`）；
  3. **不假装有**（没有新鲜抓取时如实抛 ProviderUnavailable，并告诉你去打开哪个页面）。
"""
from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config                                          # noqa: E402
from university_os.resources import (LocalBridge, ProviderRegistry,        # noqa: E402
                                    ProviderUnavailable, Resource)
from university_os.resources.providers import (LocalLibraryProvider,       # noqa: E402
                                              SJTUGrapeProvider)

FIXTURES = pathlib.Path(__file__).resolve().parent / "fixtures"


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


class ResourceBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-res-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.bridge = LocalBridge(self.dir)
        self.grape = SJTUGrapeProvider(self.bridge)


# ============================================================ Schema（字段与默认值）
class TestSchema(ResourceBase):
    def test_defaults_are_unknown_not_optimistic(self):
        r = Resource(id="1", provider="p", title="x")
        self.assertEqual(r.authorization_status, "unknown")
        self.assertEqual(r.copyright_status, "unknown")
        self.assertFalse(r.download_available)

    def test_unknown_category_falls_back(self):
        r = Resource(id="1", provider="p", title="x", category="盗版电影")
        self.assertEqual(r.category, "other")

    def test_only_authorized_plus_open_license_skips_confirmation(self):
        ok = Resource(id="1", provider="p", title="x", download_available=True,
                      authorization_status="authorized", copyright_status="open_license")
        self.assertTrue(ok.is_downloadable_without_confirmation)
        risky = Resource(id="2", provider="p", title="x", download_available=True,
                         authorization_status="authorized", copyright_status="unknown")
        self.assertFalse(risky.is_downloadable_without_confirmation)


# ============================================================ 不变量 ①②③
class TestInvariants(ResourceBase):
    def test_provider_refuses_credentials(self):
        for key in ("password", "passwd", "token", "cookie", "credential"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                SJTUGrapeProvider(self.bridge, config={key: "hunter2"})

    def test_no_capture_means_honest_refusal_with_action(self):
        with self.assertRaises(ProviderUnavailable) as ctx:
            self.grape.search("python")
        msg = str(ctx.exception)
        self.assertIn("torrents.php", msg)
        self.assertIn("不会自己去登录", msg)

    def test_health_check_reports_need_for_capture(self):
        health = self.grape.health_check()
        self.assertFalse(health["ok"])
        self.assertIn("bridge-captures", health["mode"])
        self.assertIn("torrents.php", health["detail"])

    def test_download_options_never_download(self):
        opts = self.grape.get_download_options("254178")
        self.assertFalse(opts["auto_download"])
        self.assertEqual(opts["authorization_status"], "requires_user_confirmation")
        self.assertEqual(opts["copyright_status"], "unknown")
        self.assertTrue(all(o["executed"] is False for o in opts["options"]))
        for gate in ("newcomer_test", "client_whitelist", "dht", "concurrent_downloads",
                     "ratio_risk"):
            self.assertIn(gate, opts["gates"])
        self.assertIn("Free", opts["gates"]["ratio_risk"])
        self.assertIn("不等于版权许可", opts["note"])

    def test_provider_never_opens_a_connection(self):
        """把 urllib 换成"一用就炸"，证明 Provider 只读桥、不发请求。"""
        import university_os.resources.providers.sjtu_grape as mod
        real = mod.__dict__.get("urllib")
        mod.urllib = type("Boom", (), {"request": property(lambda self: (_ for _ in ()).throw(
            AssertionError("Provider 不该自己发网络请求")))})
        try:
            self.assertFalse(self.grape.health_check()["ok"])
            with self.assertRaises(ProviderUnavailable):
                self.grape.search("x")
        finally:
            if real is None:
                mod.__dict__.pop("urllib", None)
            else:
                mod.urllib = real


# ============================================================ NexusPHP 解析（用 fixture）
class TestGrapeParsing(ResourceBase):
    def ingest(self, kind: str, name: str, url: str) -> dict:
        return self.bridge.ingest(url=url, kind=kind, html=fixture(name),
                                  session_label="fixture", note="离线夹具")

    def test_list_parsing_fields_are_right(self):
        self.ingest("torrents", "grape_torrents.html",
                    "https://pt.sjtu.edu.cn/torrents.php?search=")
        resources = self.grape.search("", {})
        self.assertEqual(len(resources), 4)
        by_id = {r.id: r for r in resources}
        mit = by_id["243901"]
        self.assertIn("MIT 18.06", mit.title)
        self.assertEqual(mit.size, "5.98 GB")
        self.assertEqual(mit.seeders, 41, "种子数不能取错（日期里的数字不算）")
        self.assertEqual(mit.leechers, 7)
        self.assertEqual(mit.published_at, "2026-09-28 09:02:11")
        self.assertEqual(mit.category, "course")
        self.assertTrue(mit.resource_url.endswith("details.php?id=243901"))

    def test_category_mapping_from_site_category(self):
        self.ingest("torrents", "grape_torrents.html", "https://pt.sjtu.edu.cn/torrents.php")
        by_id = {r.id: r for r in self.grape.search("", {})}
        self.assertEqual(by_id["255013"].category, "anime")     # cat406 动画
        self.assertEqual(by_id["250001"].category, "software")  # cat434 软件
        self.assertEqual(by_id["254178"].category, "book")      # cat435 学习 + 标题里有 pdf

    def test_search_filters_by_keyword(self):
        self.ingest("torrents", "grape_torrents.html", "https://pt.sjtu.edu.cn/torrents.php")
        hits = self.grape.search("linear algebra", {})
        self.assertEqual([r.id for r in hits], ["243901"])

    def test_search_with_no_match_returns_empty_not_whole_page(self):
        self.ingest("torrents", "grape_torrents.html", "https://pt.sjtu.edu.cn/torrents.php")
        self.assertEqual(self.grape.search("definitely-no-such-title", {}), [])

    def test_detail_page_parse_and_metadata(self):
        self.ingest("details", "grape_detail.html",
                    "https://pt.sjtu.edu.cn/details.php?id=254178")
        resource = self.grape.get_resource("254178")
        self.assertIsNotNone(resource)
        self.assertEqual(resource.size, "22.30 MB")
        self.assertEqual(resource.codec, "PDF")
        self.assertIn("中文", resource.subtitle)
        meta = self.grape.get_metadata("254178")
        self.assertEqual(meta["source"], "bridge-capture")
        self.assertIn("INFERRED", meta["fields_basis"])

    def test_account_status_parse(self):
        self.ingest("usercp", "grape_usercp.html", "https://pt.sjtu.edu.cn/usercp.php")
        status = self.grape.get_account_status()
        self.assertTrue(status["ok"])
        account = status["account"]
        self.assertEqual(account.get("等级"), "User")
        self.assertEqual(account.get("分享率"), "---")
        self.assertTrue(account.get("加入日期", "").startswith("2026-08-08"),
                        "日期应原样保留（含时间），不截断")
        self.assertIn("caveat", status)

    def test_account_status_without_capture_says_what_to_open(self):
        status = self.grape.get_account_status()
        self.assertFalse(status["ok"])
        self.assertIn("usercp.php", status["need_capture"])

    def test_search_url_follows_the_observed_opensearch_template(self):
        url = self.grape.search_url("linear algebra", {"cat_ids": ["435"]})
        self.assertTrue(url.startswith("https://pt.sjtu.edu.cn/torrents.php?"))
        self.assertIn("search=linear%20algebra", url)
        self.assertIn("cat435=1", url)


# ============================================================ 桥的新鲜度
class TestBridgeFreshness(ResourceBase):
    def test_stale_capture_is_not_used(self):
        self.bridge.ingest(url="https://pt.sjtu.edu.cn/torrents.php", kind="torrents",
                           html=fixture("grape_torrents.html"),
                           captured_at="2020-01-01T00:00:00+00:00")
        self.assertIsNone(self.bridge.find(kind="torrents", url_contains="torrents.php"))
        with self.assertRaises(ProviderUnavailable):
            self.grape.search("", {})

    def test_old_capture_can_be_used_explicitly(self):
        rec = self.bridge.ingest(url="https://pt.sjtu.edu.cn/torrents.php", kind="torrents",
                                 html=fixture("grape_torrents.html"),
                                 captured_at="2020-01-01T00:00:00+00:00")
        find = self.bridge.find(kind="torrents", url_contains="torrents.php", fresh=False)
        self.assertIsNotNone(find)
        self.assertEqual(find["id"], rec["id"])

    def test_short_capture_is_rejected(self):
        with self.assertRaises(ValueError):
            self.bridge.ingest(url="https://pt.sjtu.edu.cn/", kind="torrents", html="<html>x")

    def test_unknown_kind_is_rejected(self):
        with self.assertRaises(ValueError):
            self.bridge.ingest(url="u", kind="cookies", html="x" * 80)

    def test_bridge_never_stores_credentials(self):
        """桥只收页面正文；就算调用方多塞字段也进不去（这里验证记录结构本身）。"""
        rec = self.bridge.ingest(url="u", kind="page", html="<html>" + "y" * 80 + "</html>")
        stored = self.bridge.all()[0]
        for forbidden in ("cookie", "password", "authorization", "token"):
            self.assertNotIn(forbidden, stored)
        self.assertNotIn("cookie", rec)


# ============================================================ 本地媒体库
class TestLocalLibrary(ResourceBase):
    def setUp(self):
        super().setUp()
        self.music = self.dir / "音乐"
        self.music.mkdir()
        (self.music / "方大同 - 才二十三.flac").write_bytes(b"x" * 2048)
        (self.music / "D'Angelo - Untitled.m4a").write_bytes(b"x" * 1024)
        books = self.dir / "电子书"
        books.mkdir()
        (books / "算法导论 第3版.pdf").write_bytes(b"x" * 4096)
        junk = self.dir / "__pycache__"
        junk.mkdir()
        (junk / "ignored.pdf").write_bytes(b"x" * 10)
        self.lib = LocalLibraryProvider([self.dir])

    def test_scan_and_classify(self):
        all_items = self.lib.search("")
        names = {r.title for r in all_items}
        self.assertIn("方大同 - 才二十三", names)
        self.assertIn("算法导论 第3版", names)
        self.assertNotIn("ignored", names, "__pycache__ 应该被排除")
        by_name = {r.title: r for r in all_items}
        self.assertEqual(by_name["方大同 - 才二十三"].category, "music")
        self.assertEqual(by_name["算法导论 第3版"].category, "book")

    def test_search_by_keyword_and_filter(self):
        self.assertEqual([r.title for r in self.lib.search("算法")], ["算法导论 第3版"])
        self.assertEqual(len(self.lib.search("", {"category": "music"})), 2)
        self.assertEqual(len(self.lib.search("", {"media": "book"})), 1)

    def test_search_matches_folder_name(self):
        """按主题找东西时，关键词常常只出现在文件夹名里 —— 不能给出假否定。"""
        hits = {r.title for r in self.lib.search("电子书")}
        self.assertEqual(hits, {"算法导论 第3版"})
        self.assertEqual([r.title for r in self.lib.search("音乐")], 
                         ["D'Angelo - Untitled", "方大同 - 才二十三"])

    def test_search_is_not_absurdly_broad(self):
        """带上目录不等于命中一切：不相关的词仍然应该 0 命中。"""
        self.assertEqual(self.lib.search("zzz-绝对不存在的词"), [])

    def test_account_status_is_library_stats(self):
        status = self.lib.get_account_status()
        self.assertTrue(status["ok"])
        self.assertEqual(status["files"], 3)
        self.assertIn("不是账号", status["note"])

    def test_download_options_for_local_file(self):
        target = next(r for r in self.lib.search("算法"))
        opts = self.lib.get_download_options(target.id)
        self.assertFalse(opts["auto_download"])
        self.assertTrue(opts["download_available"])
        self.assertEqual(opts["copyright_status"], "unknown",
                         "本地文件也不替用户判版权")
        self.assertIn("本地已有", opts["options"][0]["note"])

    def test_no_roots_is_reported(self):
        lib = LocalLibraryProvider([])
        self.assertFalse(lib.health_check()["ok"])
        with self.assertRaises(ProviderUnavailable):
            lib.search("x")


# ============================================================ 注册表（跨 provider）
class TestRegistry(ResourceBase):
    def test_registry_search_keeps_failures_visible(self):
        registry = ProviderRegistry()
        registry.register(self.grape)                      # 没有抓取 → 会失败
        registry.register(LocalLibraryProvider([]))         # 没有目录 → 会失败
        out = registry.search("x")
        self.assertEqual(out["count"], 0)
        self.assertEqual(len(out["errors"]), 2)
        self.assertTrue(all("reason" in e for e in out["errors"]))

    def test_registry_search_across_providers(self):
        media = self.dir / "m"
        media.mkdir()
        (media / "kessoku band - 青春コンプレックス.flac").write_bytes(b"x" * 900)
        self.bridge.ingest(url="https://pt.sjtu.edu.cn/torrents.php", kind="torrents",
                           html=fixture("grape_torrents.html"))
        registry = ProviderRegistry()
        registry.register(self.grape)
        registry.register(LocalLibraryProvider([media]))
        out = registry.search("")
        self.assertEqual(out["count"], 5)                   # 4 条站内 + 1 条本地
        self.assertEqual(out["errors"], [])
        providers = {r.provider for r in out["resources"]}
        self.assertEqual(providers, {"sjtu_grape", "local_library"})

    def test_registry_health_all_never_raises(self):
        class Boom(SJTUGrapeProvider):
            def health_check(self):
                raise RuntimeError("炸了")

        registry = ProviderRegistry()
        registry.register(Boom(self.bridge))
        health = registry.health_all()
        self.assertFalse(health[0]["ok"])
        self.assertIn("炸了", health[0]["detail"])

    def test_unknown_provider_raises(self):
        with self.assertRaises(KeyError):
            ProviderRegistry().get("nope")


if __name__ == "__main__":
    unittest.main(verbosity=2)
