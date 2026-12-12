"""自动执行这一层：Apple Music 客户端 / 常设授权 / 下载通道 / 自动执行入口。

全部**离线**：HTTP 层注入假 transport，下载注入假 runner。
盯的还是那件事 —— **该拒绝的时候必须拒绝，而且要说清为什么**：

  ① 没凭据 → 不连网、不假装；
  ② 没常设授权 → 退回"等你批一次"，一个字都不发；
  ③ 有授权但超了每周上限 / 过期 / 已撤销 → 同样退回；
  ④ 下载：非 https、来源不在白名单、授权含糊、超大小、目标目录跑到注册目录外面 → 都不下；
  ⑤ 令牌本体**永不**出现在任何返回值里。
"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import (apple_music as am, config, downloaders as dl,   # noqa: E402
                           external_writes as ew, grants as gr)
from university_os.media_library import MediaLibrary                      # noqa: E402
from university_os.orchestrator import build_services                     # noqa: E402

TOKEN = "DEV-TOKEN-SECRET"
USER_TOKEN = "USER-TOKEN-SECRET"


class FakeTransport:
    """假 HTTP：按 (method, path) 返回事先写好的响应，并把请求记下来。"""

    def __init__(self, routes: dict):
        self.routes = routes
        self.seen: list[dict] = []

    def __call__(self, method, url, headers, body, timeout):
        path = url.split("api.music.apple.com")[-1].split("?")[0]
        self.seen.append({"method": method, "url": url, "path": path,
                          "headers": dict(headers),
                          "body": json.loads(body) if body else None})
        route = self.routes.get((method.upper(), path))
        if route is None:
            return 404, {"errors": [{"detail": "没有这条路由（测试里）"}]}
        return route


def creds(**over):
    base = {"ok": True, "developer_token": TOKEN, "user_token": USER_TOKEN,
            "storefront": "us", "path": "/tmp/secrets.json", "reason": ""}
    base.update(over)
    return base


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-auto-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.media = self.dir / "media"
        self.media.mkdir(exist_ok=True)
        self.svc = build_services(self.dir, with_adapters=False)
        (self.dir / "integrations.json").write_text(
            json.dumps({"library_dirs": [str(self.media)]}), encoding="utf-8")
        self.library = MediaLibrary(self.dir)
        self.plans = ew.WritePlanStore(self.dir)
        self.grants = gr.GrantStore(self.dir)


# ====================================================== Apple Music 客户端
class TestAppleMusic(Base):
    def test_missing_credentials_never_touch_the_network(self):
        transport = FakeTransport({})
        client = am.MusicKitClient(creds(ok=False, developer_token="", user_token=""),
                                  transport=transport)
        out = client.verify()
        self.assertTrue(out["need_credentials"])
        self.assertEqual(transport.seen, [], "没凭据就连一次都不许连")

    def test_verify_reports_the_real_storefront(self):
        transport = FakeTransport({("GET", "/v1/me/storefront"): (200, {"data": [{"id": "cn"}]})})
        client = am.MusicKitClient(creds(), transport=transport)
        out = client.verify()
        self.assertTrue(out["ok"])
        self.assertEqual(out["storefront"], "cn")
        self.assertEqual(transport.seen[0]["headers"]["Music-User-Token"], USER_TOKEN)

    def test_search_uses_catalog_endpoint_without_user_token(self):
        transport = FakeTransport({("GET", "/v1/catalog/us/search"): (
            200, {"results": {"songs": {"data": [
                {"id": "42", "attributes": {"name": "First Love", "artistName": "宇多田ヒカル",
                                            "durationInMillis": 241000}}]}}})})
        client = am.MusicKitClient(creds(), transport=transport)
        out = client.search_songs("First Love", limit=3)
        self.assertTrue(out["ok"])
        self.assertEqual(out["items"][0]["id"], "42")
        # 目录搜索是**公开**接口：那一次请求里不该带用户令牌。
        # （别假设它是第 0 个请求 —— 客户端可能先问一次账号店面。）
        catalog = [c for c in transport.seen if "/v1/catalog/" in c["url"]]
        self.assertTrue(catalog, "应该真的调了目录接口")
        self.assertNotIn("Music-User-Token", catalog[0]["headers"],
                         "目录搜索不该带用户令牌")
        self.assertIn("limit=3", catalog[0]["url"])
        self.assertEqual(catalog[0]["headers"].get("Origin"), "https://music.apple.com",
                         "带 root_https_origin 的令牌必须带来源头，否则 401")

    def test_error_codes_are_translated_not_swallowed(self):
        for status, want in ((401, "过期"), (403, "授权"), (429, "频繁")):
            client = am.MusicKitClient(creds(), transport=FakeTransport(
                {("GET", "/v1/me/storefront"): (status, {"errors": [{"detail": "x"}]})}))
            out = client.verify()
            self.assertFalse(out["ok"])
            self.assertIn(want, out["reason"])

    def test_tokens_never_appear_in_any_returned_value(self):
        transport = FakeTransport({
            ("GET", "/v1/me/storefront"): (200, {"data": [{"id": "us"}]}),
            ("GET", "/v1/me/library/playlists"): (200, {"data": []}),
            ("POST", "/v1/me/library/playlists"): (201, {"data": [{"id": "p.1"}]}),
            ("POST", "/v1/me/library/playlists/p.1/tracks"): (204, {}),
            ("GET", "/v1/catalog/us/search"): (200, {"results": {"songs": {"data": [
                {"id": "42", "attributes": {"name": "heart notes", "artistName": "鈴木愛理"}}]}}}),
        })
        client = am.MusicKitClient(creds(), transport=transport)
        plan = {"target": "University OS", "reason": "测试",
                "payload": {"tracks": [{"title": "heart notes", "artist": "鈴木愛理"}]}}
        blob = json.dumps([client.verify(), client.find_playlist("University OS"),
                           client.prepared_request(plan), client.create_playlist(plan)],
                          ensure_ascii=False)
        self.assertNotIn(TOKEN, blob)
        self.assertNotIn(USER_TOKEN, blob)

    def test_create_playlist_makes_it_then_appends_resolved_tracks(self):
        transport = FakeTransport({
            ("GET", "/v1/me/library/playlists"): (200, {"data": []}),
            ("POST", "/v1/me/library/playlists"): (201, {"data": [{"id": "p.7"}]}),
            ("POST", "/v1/me/library/playlists/p.7/tracks"): (204, {}),
            ("GET", "/v1/catalog/us/search"): (200, {"results": {"songs": {"data": [
                {"id": "9", "attributes": {"name": "heart notes", "artistName": "鈴木愛理"}}]}}}),
        })
        client = am.MusicKitClient(creds(), transport=transport)
        out = client.create_playlist({"target": "本周", "reason": "r", "payload": {
            "tracks": [{"title": "heart notes", "artist": "鈴木愛理"}]}})
        self.assertTrue(out["ok"], out)
        self.assertTrue(out["created"])
        self.assertEqual(out["added"], 1)
        tracks_call = [c for c in transport.seen if c["path"].endswith("/tracks")][0]
        self.assertEqual(tracks_call["body"], {"data": [{"id": "9", "type": "songs"}]})

    def test_existing_playlist_is_reused_not_duplicated(self):
        transport = FakeTransport({
            ("GET", "/v1/me/library/playlists"): (
                200, {"data": [{"id": "p.9", "attributes": {"name": "本周"}}]}),
            ("POST", "/v1/me/library/playlists/p.9/tracks"): (204, {}),
            ("GET", "/v1/catalog/us/search"): (200, {"results": {"songs": {"data": [
                {"id": "9", "attributes": {"name": "heart notes", "artistName": "鈴木愛理"}}]}}}),
        })
        client = am.MusicKitClient(creds(), transport=transport)
        out = client.create_playlist({"target": "本周", "reason": "", "payload": {
            "tracks": [{"title": "heart notes", "artist": "鈴木愛理"}]}})
        self.assertTrue(out["ok"])
        self.assertFalse(out["created"], "同名歌单要沿用，不许又建一个")
        self.assertFalse([c for c in transport.seen
                          if c["path"] == "/v1/me/library/playlists" and c["method"] == "POST"])

    def test_weak_match_is_not_added(self):
        """搜到的不是同一首 → **不收**（宁可少一首，也不往你账号里塞错歌）。"""
        transport = FakeTransport({
            ("GET", "/v1/me/library/playlists"): (200, {"data": []}),
            ("POST", "/v1/me/library/playlists"): (201, {"data": [{"id": "p.1"}]}),
            ("GET", "/v1/catalog/us/search"): (200, {"results": {"songs": {"data": [
                {"id": "1", "attributes": {"name": "完全不同的另一首", "artistName": "别人"}}]}}}),
        })
        client = am.MusicKitClient(creds(), transport=transport)
        out = client.create_playlist({"target": "本周", "reason": "", "payload": {
            "tracks": [{"title": "heart notes", "artist": "鈴木愛理"}]}})
        self.assertFalse(out["ok"])
        self.assertTrue(out["no_tracks"])
        self.assertEqual(len(out["unresolved"]), 1)
        self.assertFalse([c for c in transport.seen if c["path"].endswith("/tracks")])
        # **不许只因为"想建"就往账号里塞一个空歌单**（2026-10-13 实测踩到）
        self.assertFalse([c for c in transport.seen
                          if c["path"] == "/v1/me/library/playlists" and c["method"] == "POST"])


# ====================================================== 常设授权
class TestGrants(Base):
    def test_only_a_human_can_create_or_revoke(self):
        with self.assertRaises(PermissionError):
            self.grants.create("apple_music_playlist", by="agent")
        rec = self.grants.create("apple_music_playlist", target="本周")
        with self.assertRaises(PermissionError):
            self.grants.revoke(rec["id"], by="agent")

    def test_wildcard_and_exact_target(self):
        self.grants.create("apple_music_playlist", target="")
        self.assertTrue(self.grants.may_execute("apple_music_playlist", target="随便")["ok"])
        self.assertFalse(self.grants.may_execute("resource_download")["ok"], "kind 不通用")

    def test_weekly_cap_is_enforced(self):
        rec = self.grants.create("apple_music_playlist", weekly_cap=2)
        self.assertTrue(self.grants.may_execute("apple_music_playlist")["ok"])
        self.grants.record_use(rec["id"])
        self.grants.record_use(rec["id"])
        out = self.grants.may_execute("apple_music_playlist")
        self.assertFalse(out["ok"])
        self.assertIn("用完", out["reason"])

    def test_expiry_and_revocation(self):
        old = self.grants.create("resource_download", expires_at="2026-10-01T00:00:00+08:00")
        self.assertFalse(self.grants.may_execute("resource_download")["ok"])
        fresh = self.grants.create("resource_download", expires_at="2027-01-01T00:00:00+08:00")
        self.assertTrue(self.grants.may_execute("resource_download")["ok"])
        self.grants.revoke(fresh["id"], note="测试")
        self.assertFalse(self.grants.may_execute("resource_download")["ok"])
        self.assertTrue(old["id"])

    def test_bad_input_is_refused(self):
        with self.assertRaises(ValueError):
            self.grants.create("随便")
        with self.assertRaises(ValueError):
            self.grants.create("resource_download", weekly_cap=0)


# ====================================================== 下载校验
class TestDownloadValidation(Base):
    def policy(self, **over):
        base = {"auto_download": True, "allowed_sources": ["example.org"], "max_size_mb": 100,
                "network": "on", "require_clear_authorization": True,
                "backend": "direct_http", "target_dir": str(self.media)}
        base.update(over)
        return base

    def test_happy_path(self):
        out = dl.validate_item({"url": "https://example.org/a.mp3", "authorization": "authorized"},
                               self.policy(), library_dirs=[self.media])
        self.assertTrue(out["ok"])

    def test_refusals_are_specific(self):
        cases = [
            ({"url": "http://example.org/a.mp3", "authorization": "authorized"}, "https"),
            ({"url": "https://evil.example.net/a.mp3", "authorization": "authorized"}, "白名单"),
            ({"url": "https://example.org/a.mp3", "authorization": "待验证来源"}, "authorized"),
            ({"url": "https://example.org/big.mkv", "authorization": "authorized",
              "size_mb": 5000}, "上限"),
        ]
        for item, want in cases:
            with self.subTest(item=item):
                out = dl.validate_item(item, self.policy(), library_dirs=[self.media])
                self.assertFalse(out["ok"])
                self.assertIn(want, out["reason"])

    def test_target_dir_must_be_inside_registered_dirs(self):
        outside = self.dir / "别处"
        out = dl.validate_item({"url": "https://example.org/a.mp3", "authorization": "authorized"},
                               self.policy(target_dir=str(outside)), library_dirs=[self.media])
        self.assertFalse(out["ok"])
        self.assertIn("注册", out["reason"])


# ====================================================== 下载执行
class TestDownloadRun(Base):
    def _candidate(self, **over):
        item = {"title": "某素材", "url": "https://example.org/a.mp3",
                "authorization": "authorized"}
        item.update(over)
        return item

    def _policy(self, **over):
        base = {"auto_download": True, "allowed_sources": ["example.org"], "max_size_mb": 100,
                "network": "on", "require_clear_authorization": True,
                "backend": "direct_http", "target_dir": str(self.media)}
        base.update(over)
        ew.DownloadPolicy(self.dir).set(by="user", **base)
        return base

    def test_policy_off_means_nothing_happens(self):
        out = dl.run(self.svc, [self._candidate()], dry_run=False)
        self.assertFalse(out["done"])
        self.assertIn("auto_download", out["reason"])

    def test_dry_run_never_executes(self):
        self._policy()
        self.grants.create("resource_download")
        out = dl.run(self.svc, [self._candidate()], dry_run=True)
        self.assertEqual(out["done"], [])
        self.assertIn("dry_run", out["reason"])

    def test_without_grant_it_refuses_even_when_policy_is_open(self):
        self._policy()
        out = dl.run(self.svc, [self._candidate()], dry_run=False)
        self.assertTrue(out.get("need_grant"))
        self.assertEqual(out["done"], [])

    def test_real_run_downloads_records_evidence_and_audit(self):
        self._policy()
        rec = self.grants.create("resource_download", weekly_cap=1)

        class FakeResponse:
            """像真的 HTTP 响应一样：读一次给一块，读完返回空（否则会无限循环）。"""

            def __init__(self, payload):
                self.payload = payload
                self.done = False

            def read(self, _n=None):
                if self.done:
                    return b""
                self.done = True
                return self.payload

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def opener(url, timeout=None):
            return FakeResponse(b"abc" * 10)

        import university_os.downloaders as mod
        original = mod._direct_http
        mod._direct_http = lambda url, dest, **kw: original(url, dest, opener=opener, **kw)
        self.addCleanup(setattr, mod, "_direct_http", original)
        before_ev = len(self.svc.evidence.all())
        out = dl.run(self.svc, [self._candidate()], dry_run=False)
        self.assertTrue(out["done"][0]["ok"], out["done"][0])
        self.assertTrue(pathlib.Path(out["done"][0]["path"]).is_file())
        self.assertGreater(len(self.svc.evidence.all()), before_ev, "下载结果要落成证据")
        self.assertEqual(self.grants.uses_this_week(rec["id"]), 1, "用掉一次授权")
        self.assertTrue(self.svc.audit.tail(3), "审计里要能看到")

    def test_yt_dlp_argv_is_single_item_and_no_playlist(self):
        calls = []

        class Proc:
            returncode = 0
            stderr = ""

        def runner(argv):
            calls.append(argv)
            return Proc()

        out = dl._yt_dlp("https://example.org/v", self.media, runner=runner,
                         which=lambda name: r"C:\fake\yt-dlp.exe" if name == "yt-dlp" else None)
        self.assertTrue(out["ok"])
        argv = calls[0]
        self.assertIn("--no-playlist", argv)
        self.assertEqual(argv[-1], "https://example.org/v")
        self.assertNotIn("--yes-playlist", argv)
        self.assertIn(str(self.media), argv[argv.index("-o") + 1])

    def test_yt_dlp_missing_is_reported_not_crashed(self):
        """没装 yt-dlp 时 _yt_dlp 要返回 need_backend，而不是抛异常。"""
        out = dl._yt_dlp("https://example.org/v", self.media, which=lambda name: None)
        self.assertFalse(out["ok"])
        self.assertTrue(out["need_backend"])
        self.assertIn("没装", out["reason"])

    def test_qbittorrent_says_it_is_not_running(self):
        """WebUI 没开就如实说 —— **注入探测结果**，不看这台机器上恰好开着什么。"""
        not_running = {"exe": "x.exe", "config": "", "port": None, "running": False,
                       "detail": "装了 qBittorrent，但 WebUI 没开（或应用没在跑）"}
        with mock.patch.object(dl, "qbittorrent_state", return_value=not_running):
            out = dl._qbittorrent_webui("magnet:?xt=urn:btih:abc", self.media)
        self.assertFalse(out["ok"])
        self.assertTrue(out["need_backend"])

    def test_backends_are_reported_truthfully(self):
        rows = {r["id"]: r for r in dl.detect_backends(
            which=lambda name: r"C:\fake\yt-dlp.exe" if name == "yt-dlp" else None,
            qb_state={"exe": "x.exe", "config": "", "port": None, "running": False,
                      "detail": "装了 qBittorrent，但 WebUI 没开"})}
        self.assertTrue(rows["direct_http"]["available"])
        self.assertIn("qBittorrent", rows["qbittorrent_webui"]["detail"])
        self.assertFalse(rows["qbittorrent_webui"]["available"])
        self.assertTrue(rows["yt_dlp"]["available"])

    def test_backends_without_yt_dlp_say_so(self):
        """这台机器没装 yt-dlp 时也要**如实说不可用**（而不是假装有）。"""
        rows = {r["id"]: r for r in dl.detect_backends(
            which=lambda name: None,
            qb_state={"exe": "", "config": "", "port": 8080, "running": True,
                      "detail": "WebUI 在 127.0.0.1:8080 上开着"})}
        self.assertFalse(rows["yt_dlp"]["available"])
        self.assertIn("没装", rows["yt_dlp"]["detail"])
        self.assertTrue(rows["qbittorrent_webui"]["available"])

    def test_a_server_that_never_stops_is_cut_off_by_the_size_cap(self):
        """真踩到的场景：服务端一直发数据 → 必须被大小上限掐断，且不留半成品。"""

        class Endless:
            def read(self, _n=None):
                return b"x" * (1024 * 1024)

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        out = dl._direct_http("https://example.org/big.bin", self.media, max_mb=2,
                              opener=lambda url, timeout=None: Endless())
        self.assertFalse(out["ok"])
        self.assertIn("上限", out["reason"])
        self.assertEqual([p for p in self.media.iterdir() if p.suffix == ".part"], [],
                         "半成品必须删掉")


# ====================================================== 自动执行入口
class TestCatalogPath(Base):
    """`兴趣推荐连接 AM` 的关键一环：**风格/艺人标签在本地没有文件**，
    所以必须能走官方目录把它们变成真实曲目 —— 而且不许编。"""

    def _client(self, data=None):
        return am.MusicKitClient(creds(), transport=FakeTransport({
            ("GET", "/v1/catalog/us/search"): (200, {"results": {"songs": {"data": data or [
                {"id": "9", "attributes": {"name": "Slow Dancing in a Burning Room",
                                           "artistName": "Example Artist A",
                                           "url": "https://music.apple.com/song/9"}}]}}}),
        }))

    def test_without_credentials_it_says_so_and_invents_nothing(self):
        from university_os.interests import InterestStore
        from university_os import recommend as rec
        store = InterestStore(self.dir)
        store.add("Example Artist A", kind="artist")
        out = rec.apple_catalog_candidates(store, client=None)
        self.assertEqual(out["items"], [], "没凭据就不许有曲目")
        self.assertTrue(out["unavailable"])
        self.assertIn("凭据", out["unavailable"][0])

    def test_catalog_tracks_become_library_rows_and_reach_the_playlist(self):
        from university_os.interests import InterestStore
        from university_os import recommend as rec
        store = InterestStore(self.dir)
        store.add("Example Artist A", kind="artist")
        result = rec.weekly(self.svc, write=True, catalog=self._client())
        rows = self.library.all()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source"], "Apple Music 目录")
        self.assertEqual(rows[0]["status"], "待审阅")
        self.assertIn("只在线上", rows[0]["availability"])
        plan = ew.plan_playlist(self.svc)
        self.assertTrue(plan["ok"])
        self.assertEqual(plan["plan"]["payload"]["tracks"][0]["title"],
                         "Slow Dancing in a Burning Room")

    def test_a_failed_search_is_reported_not_faked(self):
        from university_os.interests import InterestStore
        from university_os import recommend as rec
        store = InterestStore(self.dir)
        store.add("Example Artist B", kind="artist")
        bad = am.MusicKitClient(creds(), transport=FakeTransport(
            {("GET", "/v1/catalog/us/search"): (429, {"errors": [{"detail": "slow down"}]})}))
        out = rec.apple_catalog_candidates(store, client=bad)
        self.assertEqual(out["items"], [])
        self.assertIn("频繁", " ".join(out["unavailable"]))

    def test_render_shows_the_catalog_section(self):
        from university_os.interests import InterestStore
        from university_os import recommend as rec
        store = InterestStore(self.dir)
        store.add("Example Artist A", kind="artist")
        text = rec.render(rec.weekly(self.svc, write=False, catalog=self._client()))
        self.assertIn("Apple Music 目录里的真实曲目", text)
        self.assertIn("Slow Dancing in a Burning Room", text)


class TestExecuteAuto(Base):
    def _plan(self, n=1):
        for i in range(n):
            self.library.add(title=f"曲目{i}", kind="music", artist="某人",
                             status="待审阅", authorization="authorized")
        out = ew.plan_playlist(self.svc)
        self.assertTrue(out["ok"], out.get("reason"))
        return out["plan"]

    def test_no_grant_falls_back_to_manual_approval(self):
        plan = self._plan()
        out = ew.execute_auto(self.svc, plan["id"])
        self.assertFalse(out.get("auto"))
        self.assertTrue(out["need_approval"], "没有常设授权 → 退回等人批")
        self.assertEqual(len(self.svc.gate.pending()), 1)

    def test_grant_but_no_credentials_is_honest_and_keeps_the_grant(self):
        plan = self._plan()
        rec = self.grants.create("apple_music_playlist", weekly_cap=3)
        with mock.patch.dict("os.environ", {
                "UNIVERSITY_OS_APPLE_MUSIC_DEV_TOKEN": "",
                "UNIVERSITY_OS_APPLE_MUSIC_USER_TOKEN": ""}):
            out = ew.execute_auto(self.svc, plan["id"])
        self.assertTrue(out["auto"])
        self.assertTrue(out["need_credentials"])
        self.assertEqual(self.grants.uses_this_week(rec["id"]), 0,
                         "什么都没做 → 不该消耗授权次数")

    def test_full_auto_run_records_evidence_audit_and_grant_use(self):
        plan = self._plan()
        rec = self.grants.create("apple_music_playlist", target=plan["target"], weekly_cap=1)
        (self.dir / "secrets").mkdir(exist_ok=True)
        (self.dir / ew.APPLE_SECRET_FILE).write_text(
            json.dumps({"user_token": "x"}), encoding="utf-8")

        class FakeClient:
            def prepared_request(self, pl):
                return {"method": "POST", "url": "…", "note": "预演"}

            def create_playlist(self, pl):
                return {"ok": True, "added": 1, "unresolved": [], "reason": "假客户端完成"}

        before_ev = len(self.svc.evidence.all())
        out = ew.execute_auto(self.svc, plan["id"], allow_network=True, client=FakeClient())
        self.assertTrue(out["ok"], out)
        self.assertTrue(out["auto"])
        self.assertEqual(self.grants.uses_this_week(rec["id"]), 1)
        self.assertTrue(self.plans.get(plan["id"])["executed"])
        self.assertGreater(len(self.svc.evidence.all()), before_ev)

        again = ew.execute_auto(self.svc, plan["id"], allow_network=True, client=FakeClient())
        self.assertFalse(again.get("auto") and again.get("ok"),
                         "同一周用满了上限 → 退回等人批")


if __name__ == "__main__":
    unittest.main()
