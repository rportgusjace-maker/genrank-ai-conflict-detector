# -*- coding: utf-8 -*-
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from genrank.client import GenRankClient, next_refresh_time  # noqa: E402
from genrank.errors import (  # noqa: E402
    GenRankAuthError, GenRankNotFound, GenRankQuotaExceeded, GenRankRateLimited,
    GenRankUnavailable,
)

KST = timezone(timedelta(hours=9))


class FakeResponse:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code = status
        self._body = body if body is not None else {}
        self.headers = headers or {}

    def json(self):
        if isinstance(self._body, Exception):
            raise self._body
        return self._body


class FakeSession:
    def __init__(self, queue):
        self.queue = list(queue)
        self.calls = []

    def get(self, url, headers=None, timeout=None):
        self.calls.append({"url": url, "headers": dict(headers or {}), "timeout": timeout})
        if not self.queue:
            raise AssertionError("unexpected extra HTTP call: " + url)
        item = self.queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class Clock:
    def __init__(self, dt):
        self.now = dt


def _body(week="2026-12-13", name="테스트"):
    return {"meta": {"week_start": week, "methodology_version": "7.1"},
            "category": {"key": "cat", "name_ko": name}, "rows": []}


class TestClientCache(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="genrank-cache-")
        self.clock = Clock(datetime(2026, 12, 19, 12, 0, tzinfo=KST))

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def make(self, queue, **kw):
        session = FakeSession(queue)
        client = GenRankClient("grk_test_key", cache_dir=self.dir, session=session,
                               now_fn=lambda: self.clock.now, sleep_fn=lambda s: None, **kw)
        return client, session

    def test_fetch_then_cache_hit(self):
        client, session = self.make([FakeResponse(200, _body(), {"ETag": '"e1"',
                                    "X-Quota-Limit": "100", "X-Quota-Remaining": "99",
                                    "X-Quota-Month-Limit": "1000", "X-Quota-Month-Remaining": "999"})])
        r1 = client.get("/categories/cat/matrix", {"language": "ko", "limit": 15})
        self.assertFalse(r1.from_cache)
        self.assertEqual(r1.body["category"]["name_ko"], "테스트")
        self.assertEqual(r1.etag, '"e1"')
        self.assertEqual(r1.week_start, "2026-12-13")
        self.assertEqual(len(session.calls), 1)
        self.assertIn("Authorization", session.calls[0]["headers"])
        self.assertEqual(session.calls[0]["headers"]["Authorization"], "Bearer grk_test_key")
        self.assertIn("language=ko", session.calls[0]["url"])
        self.assertIn("limit=15", session.calls[0]["url"])

        r2 = client.get("/categories/cat/matrix", {"language": "ko", "limit": 15})
        self.assertTrue(r2.from_cache)
        self.assertEqual(len(session.calls), 1)  # no second HTTP call
        self.assertEqual(client.cache_hits, 1)

        # quota state persisted
        st = client.quota_state()
        self.assertEqual(st["day_remaining"], 99)
        self.assertEqual(st["month_remaining"], 999)

    def test_week_flip_revalidates_with_etag_304(self):
        client, session = self.make([
            FakeResponse(200, _body(), {"ETag": '"e1"'}),
            FakeResponse(304, {}, {"ETag": '"e1"'}),
        ])
        client.get("/categories/cat/matrix", {"language": "ko"})
        self.clock.now = datetime(2026, 12, 20, 7, 0, tzinfo=KST)  # Sunday after 06:00 KST
        r = client.get("/categories/cat/matrix", {"language": "ko"})
        self.assertTrue(r.from_cache)
        self.assertTrue(r.revalidated)
        self.assertFalse(r.stale)
        self.assertEqual(len(session.calls), 2)
        self.assertEqual(session.calls[1]["headers"].get("If-None-Match"), '"e1"')
        self.assertEqual(r.body["meta"]["week_start"], "2026-12-13")

    def test_week_flip_200_replaces_body(self):
        client, session = self.make([
            FakeResponse(200, _body("2026-12-13", "옛것"), {"ETag": '"e1"'}),
            FakeResponse(200, _body("2026-12-20", "새것"), {"ETag": '"e2"'}),
        ])
        client.get("/categories/cat/matrix", {"language": "ko"})
        self.clock.now = datetime(2026, 12, 20, 7, 0, tzinfo=KST)
        r = client.get("/categories/cat/matrix", {"language": "ko"})
        self.assertFalse(r.from_cache)
        self.assertEqual(r.body["category"]["name_ko"], "새것")
        self.assertEqual(r.etag, '"e2"')
        # cached for the new week
        r3 = client.get("/categories/cat/matrix", {"language": "ko"})
        self.assertTrue(r3.from_cache)
        self.assertEqual(r3.body["category"]["name_ko"], "새것")
        self.assertEqual(len(session.calls), 2)

    def test_quota_reserve_stops_calls(self):
        client, session = self.make([
            FakeResponse(200, _body(), {"X-Quota-Limit": "100", "X-Quota-Remaining": "2",
                                        "X-Quota-Month-Limit": "1000", "X-Quota-Month-Remaining": "500"}),
        ])
        client.get("/categories/cat/matrix", {"language": "ko"})
        with self.assertRaises(GenRankQuotaExceeded) as ctx:
            client.get("/categories/other/matrix", {"language": "ko"})
        self.assertEqual(ctx.exception.code, "LOCAL_DAY_BUDGET")
        self.assertEqual(len(session.calls), 1)  # blocked before HTTP

    def test_error_mapping(self):
        client, _ = self.make([
            FakeResponse(401, {"error": "bad key", "code": "UNAUTHORIZED"}),
        ])
        with self.assertRaises(GenRankAuthError):
            client.get("/categories", {"language": "ko"})

        client, _ = self.make([FakeResponse(404, {"error": "nope", "code": "NOT_FOUND"})])
        with self.assertRaises(GenRankNotFound):
            client.get("/categories/nope", {"language": "ko"})

        client, _ = self.make([FakeResponse(429, {"error": "quota", "code": "QUOTA_EXCEEDED"},
                                            {"Retry-After": "3600"})])
        with self.assertRaises(GenRankQuotaExceeded):
            client.get("/categories", {"language": "ko"})

        client, _ = self.make([FakeResponse(429, {"error": "slow", "code": "RATE_LIMITED"},
                                            {"Retry-After": "30"})])
        with self.assertRaises(GenRankRateLimited):
            client.get("/categories", {"language": "ko"})

        client, _ = self.make([FakeResponse(503, {"error": "down", "code": "UNAVAILABLE"},
                                            {"Retry-After": "30"})])
        with self.assertRaises(GenRankUnavailable):
            client.get("/categories", {"language": "ko"})

    def test_network_error_serves_stale_cache(self):
        client, session = self.make([
            FakeResponse(200, _body(), {"ETag": '"e1"'}),
            requests.ConnectionError("boom"),
            requests.ConnectionError("boom"),
        ])
        client.get("/categories/cat/matrix", {"language": "ko"})
        r = client.get("/categories/cat/matrix", {"language": "ko"}, refresh=True)
        self.assertTrue(r.from_cache)
        self.assertTrue(r.stale)
        self.assertEqual(r.body["category"]["name_ko"], "테스트")

    def test_next_refresh_time(self):
        now = datetime(2026, 12, 19, 12, 0, tzinfo=KST)
        self.assertEqual(next_refresh_time("2026-12-13", now),
                         datetime(2026, 12, 20, 6, 0, tzinfo=KST))
        later = datetime(2026, 12, 20, 7, 0, tzinfo=KST)
        self.assertEqual(next_refresh_time("2026-12-13", later), later + timedelta(minutes=30))

    def test_runs_short_ttl(self):
        client, session = self.make([
            FakeResponse(200, {"meta": {"week_start": "2026-12-13"}, "runs": []}),
            FakeResponse(200, {"meta": {"week_start": "2026-12-13"}, "runs": []}),
        ])
        client.get("/runs", {"language": "ko", "weeks": 4})
        client.get("/runs", {"language": "ko", "weeks": 4})  # still fresh (60s)
        self.assertEqual(len(session.calls), 1)
        self.clock.now = self.clock.now + timedelta(seconds=61)
        client.get("/runs", {"language": "ko", "weeks": 4})
        self.assertEqual(len(session.calls), 2)


if __name__ == "__main__":
    unittest.main()
