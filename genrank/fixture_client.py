# -*- coding: utf-8 -*-
"""API 키 발급 전(2026-12-21 이전) 로컬 개발·테스트용 오프라인 스냅샷 클라이언트.

Live 클라이언트(GenRankClient)와 같은 `get(path, params)` 인터페이스를 제공한다.
스냅샷은 공개 페이지에서 손으로 옮긴 2026-51주 4개 카테고리만 담고 있으며,
화면에는 항상 "샘플 스냅샷" 배지가 붙는다. GENRANK_API_KEY 가 설정되면
서비스 계층은 이 클라이언트를 쓰지 않는다.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

from .client import ApiResponse
from .errors import FixtureMissing

DEFAULT_FIXTURE = Path(__file__).resolve().parent.parent / "data" / "fixtures" / "snapshot-ko-2026-51.json"


class FixtureClient:
    is_fixture = True
    source = "fixture"
    def __init__(self, snapshot_path: os.PathLike | str = DEFAULT_FIXTURE):
        self.path = Path(snapshot_path)
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self._meta = data.get("_meta", {})
        self._responses = data.get("responses", {})
        self.calls_made = 0
        self.cache_hits = 0

    @property
    def meta(self) -> dict:
        return self._meta

    @property
    def week_start(self) -> Optional[str]:
        return self._meta.get("week_start")

    def get(self, path: str, params: Optional[dict] = None, *, refresh: bool = False) -> ApiResponse:
        self.cache_hits += 1
        key = f"GET {path}"
        # A fixture may also be keyed with a specific week (e.g. ?week=2026-12-06).
        if params and params.get("week"):
            week_key = f"{key}?week={params['week']}"
            if week_key in self._responses:
                key = week_key
        if key not in self._responses:
            raise FixtureMissing(
                "샘플 스냅샷에는 이 카테고리 데이터가 아직 없어요. GenRank API 키를 연결하면 바로 분석합니다.",
                status=404, code="FIXTURE_MISSING")
        body = self._responses[key]
        week = (body.get("meta") or {}).get("week_start") or body.get("week_start") or self.week_start
        return ApiResponse(body=body, path=path, params=params or {}, source="fixture",
                           from_cache=True, fetched_at=self._meta.get("snapshot_taken", ""),
                           etag=None, week_start=week)

    def categories(self, language="ko"):
        return self.get("/categories", {"language": language})

    def category(self, key: str, language="ko"):
        return self.get(f"/categories/{key}", {"language": language})

    def rankings(self, key: str, language="ko", *, limit: int = 15):
        return self.get(f"/categories/{key}/rankings", {"language": language, "limit": limit})

    def matrix(self, key: str, language="ko", *, limit: int = 15):
        return self.get(f"/categories/{key}/matrix", {"language": language, "limit": limit})

    def citations(self, key: str, language="ko", *, limit: int = 20, urls: int = 0):
        return self.get(f"/categories/{key}/citations", {"language": language, "limit": limit, "urls": urls})

    def questions(self, key: str, language="ko", *, limit: int = 50):
        return self.get(f"/categories/{key}/questions", {"language": language, "limit": limit})

    def models(self, language="ko"):
        return self.get("/models", {"language": language})

    def runs(self, language="ko", *, weeks: int = 4):
        return self.get("/runs", {"language": language, "weeks": weeks})

    def quota_state(self) -> dict:
        return {}

    def quota_summary(self) -> dict:
        return {"mode": "fixture", "note": "오프라인 스냅샷이라 API 한도를 쓰지 않습니다."}

