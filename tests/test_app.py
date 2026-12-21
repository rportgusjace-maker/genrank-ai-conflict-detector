# -*- coding: utf-8 -*-
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app  # noqa: E402
from genrank.client import ApiResponse  # noqa: E402
from genrank.errors import GenRankNotFound, GenRankQuotaExceeded, GenRankUnavailable  # noqa: E402
from genrank.fixture_client import FixtureClient  # noqa: E402
from genrank.service import APP_DIR, DEFAULT_CANDIDATES, Service  # noqa: E402


class TestFixtureApp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app(client=FixtureClient())
        cls.app.testing = True
        cls.client = cls.app.test_client()

    def test_home(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        html = r.get_data(as_text=True)
        self.assertIn("이번 주 의견충돌 TOP", html)
        self.assertIn("유튜브 채널", html)
        self.assertIn("영상 스트리밍 앱", html)
        self.assertIn("데이팅 앱", html)
        self.assertIn("택배 및 퀵서비스", html)
        self.assertIn("출처: GenRank.com", html)
        self.assertIn("2026-51", html)
        self.assertIn("샘플 스냅샷 모드", html)
        self.assertIn("충돌지수 67", html)

    def test_detail_dating(self):
        r = self.client.get("/c/software-social-dating")
        self.assertEqual(r.status_code, 200)
        html = r.get_data(as_text=True)
        for text in ["데이팅 앱", "Hinge", "골드스푼", "Tinder", "충돌지수", "측정 주", "2026-51",
                     "출처: GenRank.com", "합산 1위", "AI별 언급 히트맵", "이 데이터를 읽는 법"]:
            self.assertIn(text, html)

    def test_detail_sources(self):
        r = self.client.get("/c/software-entertainment-videostreaming")
        html = r.get_data(as_text=True)
        self.assertIn("왜 갈렸을까", html)
        self.assertIn("help.netflix.com", html)
        self.assertIn("runfreetools.com", html)
        self.assertIn("공동 최다", html)

    def test_search_and_api_categories(self):
        r = self.client.get("/search?q=데이팅")
        self.assertEqual(r.status_code, 200)
        self.assertIn("데이팅 앱", r.get_data(as_text=True))
        j = self.client.get("/api/categories?q=데이팅").get_json()
        self.assertEqual(j["count"], 1)
        self.assertEqual(j["categories"][0]["key"], "software-social-dating")
        j2 = self.client.get("/api/categories?q=zzzz").get_json()
        self.assertEqual(j2["count"], 0)

    def test_health_and_collisions_api(self):
        j = self.client.get("/api/health").get_json()
        self.assertTrue(j["ok"])
        self.assertEqual(j["mode"], "fixture")
        self.assertEqual(j["week_label"], "2026-51")
        self.assertEqual(j["clashes"], 3)
        self.assertEqual(j["consensus"], 1)
        c = self.client.get("/api/collisions").get_json()
        self.assertEqual(c["source"], "GenRank.com")
        self.assertEqual(len(c["clashes"]), 3)
        d = self.client.get("/api/category/software-social-dating").get_json()
        self.assertEqual(d["conflict"]["distinct"], 3)

    def test_404s(self):
        r = self.client.get("/c/products-baby-nursery")
        self.assertEqual(r.status_code, 404)
        self.assertIn("아직 샘플에 없는 카테고리예요", r.get_data(as_text=True))
        r2 = self.client.get("/c/does-not-exist")
        self.assertEqual(r2.status_code, 404)
        self.assertIn("카테고리를 찾지 못했어요", r2.get_data(as_text=True))
        r3 = self.client.get("/no-such-page")
        self.assertEqual(r3.status_code, 404)

    def test_about(self):
        r = self.client.get("/about")
        self.assertEqual(r.status_code, 200)
        html = r.get_data(as_text=True)
        self.assertIn("출처: GenRank.com", html)
        self.assertIn("AI 코딩 도구", html)
        self.assertIn("If-None-Match", html)

    def test_refresh_post_fixture(self):
        r = self.client.post("/api/refresh")
        self.assertEqual(r.status_code, 200)
        j = r.get_json()
        self.assertTrue(j["rebuilt"])
        self.assertEqual(j["clashes"], 3)


class FakeLiveClient(FixtureClient):
    """실제 API 대신 스냅샷 응답을 주면서 live 모드처럼 동작하는 테스트용 클라이언트."""
    is_fixture = False
    source = "live"

    def __init__(self, cache_dir=None):
        super().__init__()
        self.cache_dir = cache_dir
        self.calls = []

    def get(self, path, params=None, *, refresh=False):
        self.calls.append(path)
        body = self._responses.get("GET " + path)
        if body is None:
            raise GenRankNotFound("no such category", status=404, code="NOT_FOUND")
        return ApiResponse(body=body, path=path, params=params or {}, source="live",
                           week_start=(body.get("meta") or {}).get("week_start"))

    def quota_state(self):
        return {}


class TestLiveModeApp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="genrank-app-")
        self.index_path = os.path.join(self.tmp, "collision-index.json")
        self.cache_dir = os.path.join(self.tmp, "cache")
        os.makedirs(self.cache_dir, exist_ok=True)
        os.environ["GENRANK_INDEX_PATH"] = self.index_path
        self.fake = FakeLiveClient(self.cache_dir)
        self.app = create_app(client=self.fake, app_dir=APP_DIR)
        self.app.testing = True
        self.client = self.app.test_client()

    def tearDown(self):
        os.environ.pop("GENRANK_INDEX_PATH", None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_build_index_writes_file_and_home_uses_it(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        html = r.get_data(as_text=True)
        # 첫 요청: 인덱스가 없어 백그라운드 빌드가 시작된다. (스레드가 매우 빠르면 이미 결과가 보일 수도 있다)
        self.assertTrue("이번 주 의견충돌을 찾는 중이에요" in html or "이번 주 의견충돌 TOP" in html)
        for _ in range(80):
            if os.path.exists(self.index_path):
                break
            time.sleep(0.05)
        self.assertTrue(os.path.exists(self.index_path), "background build did not write index")
        r2 = self.client.get("/")
        html2 = r2.get_data(as_text=True)
        self.assertIn("이번 주 의견충돌 TOP", html2)
        self.assertIn("데이팅 앱", html2)
        self.assertNotIn("샘플 스냅샷 모드", html2)

    def test_detail_partial_error_on_citations(self):
        original = self.fake.get

        def flaky(path, params=None, *, refresh=False):
            if path.endswith("/citations"):
                raise GenRankUnavailable("timed out", status=503, code="UNAVAILABLE")
            return original(path, params=params, refresh=refresh)

        self.fake.get = flaky
        r = self.client.get("/c/software-social-dating")
        self.assertEqual(r.status_code, 200)
        html = r.get_data(as_text=True)
        self.assertIn("일부 데이터를 불러오지 못했어요", html)
        self.assertIn("citations UNAVAILABLE", html)
        self.assertIn("이 카테고리의 AI별 출처 데이터는 아직 없어요", html)

    def test_detail_quota_exceeded_page(self):
        original = self.fake.get

        def limited(path, params=None, *, refresh=False):
            if path.endswith("/matrix"):
                raise GenRankQuotaExceeded("daily quota over", status=429, code="QUOTA_EXCEEDED")
            return original(path, params=params, refresh=refresh)

        self.fake.get = limited
        r = self.client.get("/c/software-social-dating")
        self.assertEqual(r.status_code, 429)
        self.assertIn("오늘 API 호출 한도를 다 썼어요", r.get_data(as_text=True))

    def test_health_live(self):
        self.client.get("/")  # trigger background build
        for _ in range(80):
            if os.path.exists(self.index_path):
                break
            time.sleep(0.05)
        j = self.client.get("/api/health").get_json()
        self.assertTrue(j["ok"])
        self.assertEqual(j["mode"], "live")
        self.assertFalse(j["index_empty"])


if __name__ == "__main__":
    unittest.main()
