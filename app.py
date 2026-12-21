# -*- coding: utf-8 -*-
"""AI 의견충돌 감지기 — Flask 진입점.

로컬 실행:
    python app.py                 # GENRANK_API_KEY 가 없으면 샘플 스냅샷(2026-51, 4개 카테고리)으로 동작
    GENRANK_API_KEY=grk_... python app.py   # GenRank.com API v2 라이브 모드
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

from flask import Flask, jsonify, render_template, request, url_for

from genrank.errors import (
    FixtureMissing,
    GenRankAuthError,
    GenRankError,
    GenRankNotFound,
    GenRankQuotaExceeded,
    GenRankRateLimited,
    GenRankUnavailable,
)
from genrank.service import APP_DIR, DEFAULT_CANDIDATES, DEFAULT_INDEX, Service, client_from_env

SOURCE_LINE = "출처: GenRank.com"


def create_app(client=None, *, service: Optional[Service] = None, app_dir: Path = APP_DIR) -> Flask:
    app = Flask(__name__, template_folder=str(app_dir / "templates"), static_folder=str(app_dir / "static"))
    app.json.ensure_ascii = False
    app.config["APP_DIR"] = app_dir

    if service is None:
        if client is None:
            client = client_from_env(app_dir)
        index_path = Path(os.environ.get("GENRANK_INDEX_PATH") or (app_dir / "data" / "collision-index.json"))
        max_scan = int(os.environ.get("GENRANK_SCAN_LIMIT") or 40)
        service = Service(client, candidates_path=app_dir / "config" / "candidates.json",
                          index_path=index_path, max_scan=max_scan)
    app.config["SERVICE"] = service

    def fixture_meta() -> dict:
        if service.mode == "fixture":
            return getattr(service.client, "meta", {}) or {}
        return {}

    def expected_week() -> Optional[str]:
        try:
            return (service.categories_body().get("meta") or {}).get("week_start")
        except GenRankError:
            return None

    @app.context_processor
    def inject_globals():
        fm = fixture_meta()
        detailed = []
        if service.mode == "fixture":
            try:
                by_key = {c.get("key"): c for c in service.categories()}
                for key in fm.get("detailed_categories") or []:
                    if key in by_key:
                        detailed.append({"key": key, "name": by_key[key].get("name_ko") or key})
            except GenRankError:
                detailed = []
        return {
            "source_line": SOURCE_LINE,
            "service_mode": service.mode,
            "fixture_meta": fm,
            "is_fixture": service.mode == "fixture",
            "fixture_detailed": detailed,
        }

    # ------------------------------------------------------------------ pages
    @app.route("/")
    def home():
        index = service.load_index()
        week_now = expected_week()
        stale_week = bool(index.get("week_start") and week_now and index["week_start"] != week_now)
        building = service.is_building()
        if service.mode == "live" and (index.get("empty") or stale_week):
            if service.start_background_build() or service.is_building():
                building = True
                # 아주 빠르게 끝난 경우(테스트 등)엔 이번 응답부터 새 결과를 보여 준다.
                if not service.is_building():
                    fresh = service.load_index()
                    if not fresh.get("empty"):
                        index, building = fresh, False
                        stale_week = bool(week_now and index.get("week_start") != week_now)
        return render_template(
            "index.html",
            index=index,
            week_now=week_now,
            stale_week=stale_week,
            building=building,
            fixture_meta=fixture_meta(),
        )

    @app.route("/c/<key>")
    def category_detail(key: str):
        try:
            res = service.detail(key)
        except FixtureMissing as exc:
            return render_template("error.html", heading="아직 샘플에 없는 카테고리예요",
                                   message=str(exc),
                                   hint="GENRANK_API_KEY 를 연결하면 모든 카테고리를 분석할 수 있어요.",
                                   status=404), 404
        except GenRankNotFound as exc:
            return render_template("error.html", heading="카테고리를 찾지 못했어요",
                                   message=str(exc), hint="카테고리 이름이나 주소를 확인해 주세요.",
                                   status=404), 404
        except GenRankQuotaExceeded as exc:
            return render_template("error.html", heading="오늘 API 호출 한도를 다 썼어요",
                                   message=str(exc),
                                   hint="이미 받아 둔 다른 카테고리는 계속 볼 수 있고, 한도는 자정(KST)에 다시 채워져요.",
                                   status=429), 429
        except GenRankRateLimited as exc:
            return render_template("error.html", heading="잠깐만요, 요청이 몰렸어요",
                                   message=str(exc), hint="몇 초 뒤에 다시 눌러 주세요.",
                                   status=429), 429
        except GenRankAuthError as exc:
            return render_template("error.html", heading="GenRank API 키가 거부됐어요",
                                   message=str(exc),
                                   hint="배포 환경 변수 GENRANK_API_KEY 를 확인해 주세요.",
                                   status=401), 401
        except GenRankUnavailable as exc:
            return render_template("error.html", heading="GenRank.com API가 잠시 응답하지 않아요",
                                   message=str(exc), hint="잠시 뒤 다시 시도해 주세요.",
                                   status=503), 503
        except GenRankError as exc:
            return render_template("error.html", heading="데이터를 불러오지 못했어요",
                                   message=str(exc), hint="잠시 뒤 다시 시도해 주세요.",
                                   status=502), 502
        return render_template("category.html", d=res, week_now=expected_week())

    @app.route("/search")
    def search():
        q = (request.args.get("q") or "").strip()
        try:
            results = service.search_categories(q, limit=40)
            error = None
        except GenRankError as exc:
            results, error = [], str(exc)
        return render_template("search.html", q=q, results=results, error=error)

    @app.route("/about")
    def about():
        return render_template("about.html")

    # -------------------------------------------------------------------- api
    @app.route("/api/health")
    def api_health():
        try:
            return jsonify(service.health())
        except GenRankError as exc:
            return jsonify({"ok": False, **exc.to_dict()}), 502

    @app.route("/api/collisions")
    def api_collisions():
        index = service.load_index()
        return jsonify({k: index.get(k) for k in
                        ("source", "language", "generated_at", "week_start", "week_label",
                         "scanned", "clashes", "consensus")})

    @app.route("/api/categories")
    def api_categories():
        q = (request.args.get("q") or "").strip()
        try:
            results = service.search_categories(q, limit=int(request.args.get("limit") or 20))
        except GenRankError as exc:
            return jsonify(exc.to_dict()), 502
        return jsonify({"q": q, "count": len(results), "categories": results})

    @app.route("/api/category/<key>")
    def api_category(key: str):
        try:
            res = service.detail(key)
        except GenRankError as exc:
            status = exc.status if exc.status and 400 <= exc.status < 600 else 502
            return jsonify(exc.to_dict()), status
        public = {k: v for k, v in res.items() if k != "category"}
        return jsonify(public)

    @app.route("/api/refresh", methods=["POST"])
    def api_refresh():
        token = os.environ.get("GENRANK_REFRESH_TOKEN")
        if token and request.headers.get("X-Refresh-Token") != token:
            return jsonify({"error": "invalid refresh token", "code": "FORBIDDEN"}), 403
        if service.mode == "fixture":
            try:
                idx = service.build_index()
            except GenRankError as exc:
                return jsonify(exc.to_dict()), 429
            return jsonify({"started": False, "rebuilt": True, "week_start": idx.get("week_start"),
                            "clashes": len(idx.get("clashes") or []),
                            "consensus": len(idx.get("consensus") or [])})
        started = service.start_background_build()
        return jsonify({"started": started, "building": service.is_building(),
                        "week_start": service.load_index().get("week_start")}), 202

    # ----------------------------------------------------------------- errors
    @app.errorhandler(404)
    def not_found(_):
        return render_template("error.html", heading="페이지를 찾지 못했어요",
                               message="주소가 바뀌었거나 없는 페이지예요.", hint="",
                               status=404), 404

    @app.errorhandler(500)
    def server_error(_):
        return render_template("error.html", heading="잠시 문제가 생겼어요",
                               message="다시 시도해 주세요.", hint="", status=500), 500

    return app


app = create_app()


if __name__ == "__main__":
    port = int(os.environ.get("PORT") or 8000)
    app.run(host="0.0.0.0", port=port, debug=bool(os.environ.get("FLASK_DEBUG")))
