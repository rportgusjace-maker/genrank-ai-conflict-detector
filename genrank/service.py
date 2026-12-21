# -*- coding: utf-8 -*-
"""화면이 쓰는 고수준 서비스: 카테고리 목록, 충돌 인덱스, 카테고리 상세."""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime
from pathlib import Path
from typing import Optional

from .analysis import analyze, index_item, sort_collisions, week_label, window_label
from .client import GenRankClient, now_kst
from .errors import (
    GenRankAuthError,
    GenRankError,
    GenRankNotFound,
    GenRankQuotaExceeded,
    GenRankRateLimited,
)

APP_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CANDIDATES = APP_DIR / "config" / "candidates.json"
DEFAULT_INDEX = APP_DIR / "data" / "collision-index.json"
DEFAULT_CACHE_DIR = APP_DIR / "data" / "cache"


class Service:
    def __init__(self, client, *, candidates_path: os.PathLike | str = DEFAULT_CANDIDATES,
                 index_path: os.PathLike | str = DEFAULT_INDEX,
                 max_scan: int = 40):
        self.client = client
        self.mode = "fixture" if getattr(client, "is_fixture", False) else "live"
        self.candidates_path = Path(candidates_path)
        self.index_path = Path(index_path)
        self.max_scan = max_scan
        self._lock = threading.RLock()
        self._building = False
        self._cats_body: Optional[dict] = None
        self._fixture_index: Optional[dict] = None
        self.last_build_error: Optional[str] = None

    # ------------------------------------------------------------- candidates
    def candidate_keys(self) -> list[str]:
        try:
            data = json.loads(self.candidates_path.read_text(encoding="utf-8"))
            keys = data.get("keys") or []
        except (OSError, ValueError):
            keys = []
        return [k for k in keys if isinstance(k, str) and k]

    # ------------------------------------------------------------- categories
    def categories_body(self) -> dict:
        with self._lock:
            if self._cats_body is None:
                resp = self.client.categories("ko")
                self._cats_body = resp.body
            return self._cats_body

    def categories(self) -> list[dict]:
        return list(self.categories_body().get("categories") or [])

    def category_meta(self, key: str) -> dict:
        for c in self.categories():
            if c.get("key") == key:
                return c
        raise GenRankNotFound("그런 카테고리를 찾지 못했어요. 철자를 확인해 주세요.",
                              status=404, code="CATEGORY_NOT_FOUND")

    def search_categories(self, q: str = "", limit: int = 30) -> list[dict]:
        q = (q or "").strip().lower()
        cats = self.categories()
        if q:
            def hit(c):
                name_ko = (c.get("name_ko") or "").lower()
                name_en = (c.get("name_en") or "").lower()
                key = (c.get("key") or "").lower()
                return q in name_ko or q in name_en or q in key
            cats = [c for c in cats if hit(c)]
        cats.sort(key=lambda c: (-(c.get("questions") or 0), -(c.get("brands") or 0), c.get("name_ko") or ""))
        out = []
        for c in cats[:limit]:
            leaders = [ld.get("name") for ld in (c.get("leaders") or []) if ld.get("name")]
            out.append({
                "key": c.get("key"), "name": c.get("name_ko") or c.get("key"),
                "name_en": c.get("name_en") or "", "questions": c.get("questions") or 0,
                "brands": c.get("brands") or 0, "leaders": leaders,
            })
        return out

    # ------------------------------------------------------------- collision index
    def _build_index(self, max_scan: Optional[int] = None) -> dict:
        cats = self.categories()
        by_key = {c.get("key"): c for c in cats}
        wanted = self.candidate_keys()
        keys = [k for k in wanted if k in by_key]
        if not keys:
            # API 가 준 전체 목록에서 질문이 많은 잎 카테고리를 고른다(후보 목록이 모두 사라진 경우).
            leaves = [c for c in cats if c.get("questions") and (c.get("level") or 0) >= 3]
            leaves.sort(key=lambda c: (-(c.get("questions") or 0), -(c.get("brands") or 0)))
            keys = [c["key"] for c in leaves]
        limit = max_scan or self.max_scan
        keys = keys[:limit]

        clashes, consensus, skipped, errors = [], [], [], []
        week_start = None
        methodology_version = None
        window = None
        for key in keys:
            meta = by_key.get(key) or {}
            try:
                mresp = self._matrix_with_wait(key)
            except GenRankNotFound:
                skipped.append(key)
                continue
            except (GenRankQuotaExceeded, GenRankRateLimited, GenRankAuthError) as exc:
                errors.append({"key": key, "code": getattr(exc, "code", "ERROR"), "message": str(exc)})
                break
            except GenRankError as exc:
                errors.append({"key": key, "code": getattr(exc, "code", "ERROR"), "message": str(exc)})
                continue
            res = analyze(key, meta, rankings_body=None, matrix_body=mresp.body, citations_body=None)
            week_start = week_start or res["week_start"]
            methodology_version = methodology_version or res.get("methodology_version")
            window = window or res.get("window") or None
            item = index_item(res)
            if item["conflict"]["has_clash"]:
                clashes.append(item)
            elif item["conflict"]["n_surfaces"] > 0:
                consensus.append(item)

        index = {
            "source": "GenRank.com",
            "language": "ko",
            "generated_at": now_kst().isoformat(timespec="seconds"),
            "week_start": week_start,
            "week_label": week_label(week_start),
            "methodology_version": methodology_version,
            "window": window,
            "window_label": window_label(window) if window else "",
            "scanned": len(keys) - len(skipped),
            "skipped": skipped,
            "errors": errors,
            "clashes": sort_collisions(clashes),
            "consensus": sorted(consensus, key=lambda x: (
                -(x.get("conflict") or {}).get("agree_n", 0), -(x.get("questions") or 0),
                x.get("name") or "")),
        }
        return index

    def _matrix_with_wait(self, key: str):
        """matrix 호출 한 건. 분당 한도(429 RATE_LIMITED)에 걸리면 Retry-After 만큼 쉬고 다시 시도한다.

        라이브 API는 분당 30건 한도를 두는데, 첫 탐지는 후보 34개를 연달아 부르므로
        한 번에 4건 안팎이 거절될 수 있다. 거절된 호출은 일·월 한도를 쓰지 않으므로
        안내된 초만큼 기다리면 이어서 받을 수 있다. (테스트용 클라이언트에는 sleep_fn 이 없어 바로 올린다.)
        """
        sleep_fn = getattr(self.client, "sleep_fn", None)
        for attempt in range(3):
            try:
                return self.client.matrix(key, limit=15)
            except GenRankRateLimited as exc:
                if not callable(sleep_fn) or attempt >= 2:
                    raise
                wait = getattr(exc, "retry_after", None) or 20
                sleep_fn(min(max(int(wait) + 1, 1), 65))
        raise GenRankRateLimited("matrix 호출 재시도 한도를 넘었어요.", code="RATE_LIMITED")

    def build_index(self, max_scan: Optional[int] = None) -> dict:
        with self._lock:
            if self._building:
                raise GenRankRateLimited("이미 이번 주 탐지를 다시 돌리는 중이에요. 잠시만 기다려 주세요.",
                                         code="BUILD_IN_PROGRESS")
            self._building = True
        try:
            index = self._build_index(max_scan=max_scan)
            if self.mode == "live":
                self.index_path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.index_path.with_suffix(".tmp")
                tmp.write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
                tmp.replace(self.index_path)
            else:
                self._fixture_index = index
            self.last_build_error = None
            return index
        except GenRankError as exc:
            self.last_build_error = str(exc)
            raise
        finally:
            with self._lock:
                self._building = False

    def load_index(self) -> dict:
        """현재 주의 충돌 인덱스를 돌려준다.

        fixture 모드: 스냅샷에서 즉시 계산(메모리 캐시).
        live 모드: 저장된 인덱스 파일을 읽는다. 없으면 빈 껍데기를 돌려주고
        app 이 백그라운드 빌드를 시작한다.
        """
        if self.mode == "fixture":
            with self._lock:
                if self._fixture_index is None:
                    self._fixture_index = self._build_index()
                return self._fixture_index
        try:
            data = json.loads(self.index_path.read_text(encoding="utf-8"))
            return data
        except (OSError, ValueError):
            return {"source": "GenRank.com", "language": "ko", "empty": True,
                    "week_start": None, "week_label": "", "scanned": 0,
                    "clashes": [], "consensus": [], "errors": [], "skipped": []}

    def is_building(self) -> bool:
        return self._building

    def start_background_build(self) -> bool:
        """live 모드에서 인덱스가 없거나 지난주 것이면 백그라운드로 다시 만든다."""
        if self.mode != "live" or self._building:
            return False
        with self._lock:
            if self._building:
                return False
            self._building = True

        def run():
            try:
                index = self._build_index()
                self.index_path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.index_path.with_suffix(".tmp")
                tmp.write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
                tmp.replace(self.index_path)
                self.last_build_error = None
            except Exception as exc:  # noqa: BLE001 - background thread must not die silently
                self.last_build_error = str(exc)
            finally:
                with self._lock:
                    self._building = False

        threading.Thread(target=run, name="genrank-index-build", daemon=True).start()
        return True

    # ------------------------------------------------------------- detail
    def detail(self, key: str) -> dict:
        meta = self.category_meta(key)
        partial_errors = []
        rankings_body = None
        matrix_resp = self.client.matrix(key, limit=15)
        try:
            rankings_resp = self.client.rankings(key, limit=15)
            rankings_body = rankings_resp.body
        except GenRankError as exc:
            if isinstance(exc, (GenRankAuthError,)):
                raise
            partial_errors.append({"part": "rankings", "code": getattr(exc, "code", "ERROR"),
                                   "message": str(exc)})
        citations_body = None
        try:
            citations_body = self.client.citations(key, limit=20, urls=0).body
        except GenRankError as exc:
            if isinstance(exc, GenRankAuthError):
                raise
            partial_errors.append({"part": "citations", "code": getattr(exc, "code", "ERROR"),
                                   "message": str(exc)})
        res = analyze(key, meta, rankings_body=rankings_body, matrix_body=matrix_resp.body,
                      citations_body=citations_body)
        res["partial_errors"] = partial_errors
        res["category"] = meta
        res["source_mode"] = self.mode
        if matrix_resp.stale:
            res["stale_cache"] = True
        return res

    # ------------------------------------------------------------- health
    def health(self) -> dict:
        quota = {}
        try:
            if hasattr(self.client, "quota_state"):
                quota = self.client.quota_state() or {}
        except Exception:  # noqa: BLE001
            quota = {}
        cache_dir = getattr(self.client, "cache_dir", None)
        cache_files = 0
        calls_today = 0
        if cache_dir and Path(cache_dir).exists():
            cache_files = len([p for p in Path(cache_dir).glob("*.json") if not p.name.startswith("_")])
            log = Path(cache_dir) / "_api-calls.jsonl"
            today = now_kst().strftime("%Y-%m-%d")
            if log.exists():
                for line in log.read_text(encoding="utf-8").splitlines():
                    if today in line and '"status": 200' in line:
                        calls_today += 1
        idx = self.load_index()
        return {
            "ok": True,
            "mode": self.mode,
            "week_start": idx.get("week_start"),
            "week_label": idx.get("week_label"),
            "index_empty": bool(idx.get("empty")),
            "index_generated_at": idx.get("generated_at"),
            "building": self._building,
            "scanned": idx.get("scanned"),
            "clashes": len(idx.get("clashes") or []),
            "consensus": len(idx.get("consensus") or []),
            "cache_files": cache_files,
            "api_calls_today": calls_today,
            "quota": quota,
            "last_build_error": self.last_build_error,
            "source": "GenRank.com",
        }


def client_from_env(app_dir: Path = APP_DIR):
    """환경 변수에 따라 Live 또는 Fixture 클라이언트를 만든다."""
    api_key = (os.environ.get("GENRANK_API_KEY") or "").strip()
    mode = (os.environ.get("GENRANK_MODE") or "auto").strip().lower()
    cache_dir = Path(os.environ.get("GENRANK_CACHE_DIR") or (app_dir / "data" / "cache"))
    fixture_path = Path(os.environ.get("GENRANK_FIXTURE") or
                        (app_dir / "data" / "fixtures" / "snapshot-ko-2026-51.json"))
    if mode == "fixture" or (mode == "auto" and not api_key):
        from .fixture_client import FixtureClient
        return FixtureClient(fixture_path)
    return GenRankClient(
        api_key,
        base_url=os.environ.get("GENRANK_BASE_URL") or "https://www.genrank.com/api/v2",
        cache_dir=cache_dir,
        timeout=float(os.environ.get("GENRANK_TIMEOUT") or 20),
        day_reserve=int(os.environ.get("GENRANK_DAY_RESERVE") or 2),
        month_reserve=int(os.environ.get("GENRANK_MONTH_RESERVE") or 5),
    )
