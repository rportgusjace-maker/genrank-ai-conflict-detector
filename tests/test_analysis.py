# -*- coding: utf-8 -*-
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from genrank.analysis import (  # noqa: E402
    analyze, index_item, object_particle, short_surface_label, sort_collisions,
    topic_particle, week_label,
)
from genrank.fixture_client import FixtureClient  # noqa: E402
from genrank.service import Service, DEFAULT_CANDIDATES  # noqa: E402

MODEL_IDS = ["m1", "m2", "m3"]


def _matrix(rows, surfaces=None, week="2026-12-13"):
    surfaces = surfaces or [
        {"model_id": "m1", "name": "ChatGPT", "weight": 0.4, "role": "scored"},
        {"model_id": "m2", "name": "네이버 AI 브리핑", "weight": 0.35, "role": "scored"},
        {"model_id": "m3", "name": "구글 AI 개요", "weight": 0.25, "role": "scored"},
    ]
    out_rows = []
    for i, (name, mentions, trials) in enumerate(rows, start=1):
        out_rows.append({
            "id": f"id-{i}", "slug": f"s-{i}", "name": name, "rank": i, "pinned": False,
            "cells": [{"model_id": m, "trials": trials, "mentions": v}
                      for m, v in zip(MODEL_IDS, mentions)],
            "total": {"trials": trials * len(MODEL_IDS), "mentions": sum(mentions)},
        })
    return {"meta": {"week_start": week, "methodology_version": "7.1"},
            "category": {"key": "x", "name_ko": "테스트", "name_en": "Test"},
            "window": {"from_week": "2026-11-22", "to_week": week},
            "surfaces": surfaces, "rows": out_rows}


def _rankings(names):
    return {"week_start": "2026-12-13", "previous_week": "2026-12-06",
            "methodology_version": "7.1", "total": len(names), "offset": 0,
            "rankings": [{"name": n, "rank": i + 1, "score": 100 - i, "previous_rank": i}
                         for i, n in enumerate(names)]}


class TestHelpers(unittest.TestCase):
    def test_week_label(self):
        self.assertEqual(week_label("2026-12-13"), "2026-51")
        self.assertEqual(week_label("2026-12-06"), "2026-50")
        self.assertEqual(week_label("2026-12-20"), "2026-52")
        # 1월 1일이 든 주가 1주: 2027-01-03 은 2027년 2주차
        self.assertEqual(week_label("2027-01-03"), "2027-02")
        self.assertEqual(week_label(None), "")

    def test_surface_short_labels(self):
        self.assertEqual(short_surface_label("ChatGPT"), "ChatGPT")
        self.assertEqual(short_surface_label("네이버 AI 브리핑"), "네이버 브리핑")
        self.assertEqual(short_surface_label("구글 AI 개요"), "구글 AI 개요")
        self.assertEqual(short_surface_label("네이버 AI탭"), "네이버 AI탭")
        self.assertEqual(short_surface_label("Claude"), "Claude")
        # 2026-52 라이브 API의 영문 패널 이름
        self.assertEqual(short_surface_label("GPT-6 Luna"), "GPT-6")
        self.assertEqual(short_surface_label("Naver AI Briefing"), "네이버 브리핑")
        self.assertEqual(short_surface_label("Claude Haiku 5.5"), "Claude")
        self.assertEqual(short_surface_label("Gemini 3.5 Flash-Lite"), "Gemini")
        self.assertEqual(short_surface_label("Google AI Overviews"), "구글 AI 개요")
        self.assertEqual(short_surface_label("Naver AI Tab"), "네이버 AI탭")

    def test_live_weight_percent_is_normalized(self):
        # 라이브 matrix 응답의 가중치는 퍼센트 정수(25)다.
        surfaces = [
            {"model_id": "m1", "name": "GPT-6 Luna", "weight": 25, "role": "scored"},
            {"model_id": "m2", "name": "Claude Haiku 5.5", "weight": 19, "role": "scored"},
            {"model_id": "m3", "name": "Gemini 3.5 Flash-Lite", "weight": 16, "role": "scored"},
        ]
        res = analyze("x", {}, rankings_body=_rankings(["A", "B"]),
                      matrix_body=_matrix([("A", [10, 4, 12], 20)], surfaces=surfaces))
        self.assertEqual([p["weight_pct"] for p in res["picks"]], [25, 19, 16])
        self.assertAlmostEqual(res["picks"][0]["weight"], 0.25)
        self.assertEqual([p["label"] for p in res["picks"]], ["GPT-6", "Claude", "Gemini"])
        # 라이브 점수는 소수 첫째 자리로 맞춘다.
        r2 = {"week_start": "2026-12-20", "rankings": [
            {"name": "A", "rank": 1, "score": 77.3641, "previous_rank": 2}]}
        res2 = analyze("x", {}, rankings_body=r2,
                       matrix_body=_matrix([("A", [10, 4, 12], 20)], surfaces=surfaces))
        self.assertEqual(res2["overall"]["score"], 77.4)
        self.assertEqual(res2["movers"][0]["score"], 77.4)
        self.assertEqual(res2["week_label"], "2026-52")

    def test_josa(self):
        self.assertEqual(object_particle("Tinder"), "를")
        self.assertEqual(object_particle("CJ대한통운"), "을")
        self.assertEqual(object_particle("골드스푼"), "을")
        self.assertEqual(topic_particle("구글 AI 개요"), "는")
        self.assertEqual(topic_particle("네이버 AI탭"), "은")


class TestAnalyze(unittest.TestCase):
    def test_clash_detection_and_scores(self):
        rows = [
            ("브랜드A", [10, 4, 12], 20),
            ("브랜드B", [5, 9, 3], 20),
        ]
        res = analyze("x", {"name_ko": "테스트"}, rankings_body=_rankings(["브랜드A", "브랜드B"]),
                      matrix_body=_matrix(rows), citations_body=None)
        self.assertTrue(res["conflict"]["has_clash"])
        # m1 A, m2 B, m3 A -> 2:1 -> conflict 33
        self.assertEqual(res["conflict"]["distinct"], 2)
        self.assertEqual(res["conflict"]["agree_n"], 2)
        self.assertEqual(res["conflict"]["score"], 33)
        self.assertIn("2곳은 브랜드A", res["conflict"]["summary"])
        self.assertIn("네이버 브리핑은 브랜드B", res["conflict"]["summary"])
        self.assertTrue(res["conflict"]["summary"].endswith("를 가장 많이 언급했어요.")
                        or res["conflict"]["summary"].endswith("을 가장 많이 언급했어요."))
        self.assertEqual(res["week_label"], "2026-51")
        self.assertEqual(res["picks"][0]["lead_name"], "브랜드A")
        self.assertFalse(res["picks"][0]["tied"])
        self.assertEqual(res["overall"]["name"], "브랜드A")
        self.assertFalse(res["sources"]["available"])

    def test_consensus_and_tie(self):
        rows = [
            ("브랜드A", [10, 7, 6], 10),
            ("브랜드B", [10, 4, 6], 10),
        ]
        res = analyze("x", {"name_ko": "테스트"}, rankings_body=_rankings(["브랜드A", "브랜드B"]),
                      matrix_body=_matrix(rows))
        # m1 tie (A,B) -> 대표 A (합산 1위). m2 A. m3 tie (A,B) -> A. 모두 A -> consensus
        self.assertEqual(res["conflict"]["score"], 0)
        self.assertFalse(res["conflict"]["has_clash"])
        self.assertEqual(res["conflict"]["level"], "의견 일치")
        self.assertEqual(res["conflict"]["tied_count"], 2)
        self.assertTrue(res["picks"][0]["tied"])
        self.assertEqual([l["name"] for l in res["picks"][0]["leaders"]], ["브랜드A", "브랜드B"])
        self.assertTrue(res["conflict"]["summary"].startswith("3곳은 브랜드A"))

    def test_heatmap_top_flags(self):
        rows = [("A", [10, 4, 12], 20), ("B", [5, 9, 3], 20)]
        res = analyze("x", {}, rankings_body=_rankings(["A", "B"]), matrix_body=_matrix(rows))
        cell = res["rows"][0]["cells"][0]
        self.assertTrue(cell["is_top"])
        self.assertEqual(cell["mentions"], 10)
        self.assertAlmostEqual(cell["intensity"], 10 / 12, places=2)

    def test_sources_by_model(self):
        cites = {
            "week_start": "2026-12-13",
            "answers": [{"model_id": "m1", "asked": 5, "answers": 5, "cited_answers": 4}],
            "types": [{"type": "portal", "by_model": [
                {"model_id": "m1", "responses": 3, "questions": 1, "answers": 4},
                {"model_id": "m2", "responses": 0, "questions": 0, "answers": 4}]}],
            "domains": [
                {"domain": "blog.naver.com", "type": "portal", "by_model": [
                    {"model_id": "m1", "responses": 2, "questions": 1, "answers": 4},
                    {"model_id": "m2", "responses": 5, "questions": 2, "answers": 4},
                    {"model_id": "m3", "responses": 0, "questions": 0, "answers": 4}]},
                {"domain": "wiseapp.co.kr", "type": "reference", "by_model": [
                    {"model_id": "m1", "responses": 1, "questions": 1, "answers": 4},
                    {"model_id": "m2", "responses": 0, "questions": 0, "answers": 4},
                    {"model_id": "m3", "responses": 4, "questions": 2, "answers": 4}]},
            ],
        }
        res = analyze("x", {}, rankings_body=_rankings(["A", "B"]),
                      matrix_body=_matrix([("A", [1, 1, 1], 3)]), citations_body=cites)
        src = res["sources"]
        self.assertTrue(src["available"])
        self.assertEqual(src["by_ai"][0]["top_domains"][0]["domain"], "blog.naver.com")
        self.assertEqual(src["by_ai"][1]["top_domains"][0]["domain"], "blog.naver.com")
        self.assertEqual(src["by_ai"][2]["top_domains"][0]["domain"], "wiseapp.co.kr")
        self.assertEqual(src["by_ai"][0]["top_types"][0]["label"], "포털")
        self.assertEqual(src["distinct_top_domains"], 2)


class TestFixtureService(unittest.TestCase):
    def setUp(self):
        self.client = FixtureClient()
        self.service = Service(self.client, candidates_path=DEFAULT_CANDIDATES, index_path="/tmp/unused.json")

    def test_fixture_index(self):
        idx = self.service.load_index()
        self.assertEqual(idx["week_start"], "2026-12-13")
        self.assertEqual(idx["week_label"], "2026-51")
        clash_names = [i["name"] for i in idx["clashes"]]
        self.assertEqual(clash_names[0], "유튜브 채널")
        self.assertEqual(set(clash_names), {"유튜브 채널", "영상 스트리밍 앱", "데이팅 앱"})
        scores = [i["conflict"]["score"] for i in idx["clashes"]]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertEqual(idx["consensus"][0]["name"], "택배 및 퀵서비스")
        self.assertEqual(idx["consensus"][0]["conflict"]["agree_brand"], "CJ대한통운")

    def test_fixture_detail(self):
        d = self.service.detail("software-social-dating")
        self.assertEqual(d["name"], "데이팅 앱")
        self.assertEqual(d["conflict"]["distinct"], 3)
        picks = {p["name"]: p["lead_name"] for p in d["picks"]}
        self.assertEqual(picks["Claude"], "Hinge")
        self.assertEqual(picks["구글 AI 개요"], "골드스푼")
        self.assertEqual(d["overall"]["name"], "Tinder")
        self.assertEqual(d["overall"]["delta"], 0)
        self.assertFalse(d["sources"]["available"])

    def test_fixture_detail_sources(self):
        d = self.service.detail("software-entertainment-videostreaming")
        self.assertTrue(d["sources"]["available"])
        top = {s["label"]: s["top_domains"][0]["domain"] for s in d["sources"]["by_ai"]}
        self.assertEqual(top["ChatGPT"], "help.netflix.com")
        self.assertEqual(top["Claude"], "runfreetools.com")
        self.assertEqual(top["네이버 브리핑"], "blog.naver.com")

    def test_missing_category(self):
        from genrank.errors import GenRankNotFound, FixtureMissing
        with self.assertRaises(GenRankNotFound):
            self.service.detail("does-not-exist")
        with self.assertRaises(FixtureMissing):
            self.service.detail("products-baby-nursery")

    def test_sort_collisions(self):
        items = [{"name": "A", "conflict": {"score": 33, "distinct": 2}, "questions": 5},
                 {"name": "B", "conflict": {"score": 67, "distinct": 4}, "questions": 1},
                 {"name": "C", "conflict": {"score": 50, "distinct": 3}, "questions": 2}]
        self.assertEqual([i["name"] for i in sort_collisions(items)], ["B", "C", "A"])


if __name__ == "__main__":
    unittest.main()
