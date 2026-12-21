# -*- coding: utf-8 -*-
"""GenRank.com API v2 클라이언트.

- 모든 호출은 서버(이 프로세스)에서만 일어난다. 키는 브라우저로 내려가지 않는다.
- 응답은 디스크 캐시(data/cache/<hash>.json)에 ETag 와 함께 저장하고,
  한국어 지수의 측정 주가 끝나는 다음 일요일 06:00 KST 전까지는 재사용한다.
- 캐시가 오래되면 If-None-Match 로 재검증하고 304 면 본문을 그대로 쓴다.
- 호출할 때마다 남은 한도 헤더(X-RateLimit-*, X-Quota-*)를 읽어
  한도가 바닥에 가까우면 호출을 멈춘다(로컬 예약분 보호).
- 호출 기록은 data/cache/_api-calls.jsonl 에 남긴다(키는 기록하지 않는다).
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import urlencode

import requests

from .errors import (
    GenRankAuthError,
    GenRankBadRequest,
    GenRankError,
    GenRankNotFound,
    GenRankQuotaExceeded,
    GenRankRateLimited,
    GenRankUnavailable,
)

KST = timezone(timedelta(hours=9))
DEFAULT_BASE_URL = "https://www.genrank.com/api/v2"
DEFAULT_LANGUAGE = "ko"


def now_kst() -> datetime:
    return datetime.now(KST)


@dataclass
class ApiResponse:
    """클라이언트가 돌려주는 한 번의 조회 결과."""

    body: dict
    path: str
    params: dict
    source: str = "live"          # live | fixture
    from_cache: bool = False
    stale: bool = False           # 오래된 캐시를 네트워크 장애로 대신 쓴 경우
    revalidated: bool = False     # ETag 304 로 갱신한 경우
    fetched_at: str = ""
    etag: Optional[str] = None
    week_start: Optional[str] = None

    @property
    def meta(self) -> dict:
        return self.body.get("meta") or {}


def _sha1(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def _iso(dt: datetime) -> str:
    return dt.astimezone(KST).isoformat(timespec="seconds")


def _parse_iso(text: str) -> Optional[datetime]:
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=KST)
    return dt.astimezone(KST)


def next_refresh_time(week_start: Optional[str], now: datetime) -> datetime:
    """측정 주가 바뀌는 다음 일요일 06:00 KST 이후에 다시 확인한다.

    week_start 는 그 주의 일요일 날짜(YYYY-MM-DD)다. 새 에디션 측정은 일요일
    00:00 KST 에 시작해 몇 시간 뒤 끝나므로 06:00 KST 를 여유로 둔다.
    이미 그 시각을 지났으면 30분 뒤에 다시 확인한다.
    """
    if week_start:
        try:
            wk = datetime.strptime(week_start, "%Y-%m-%d").replace(tzinfo=KST)
            next_flip = wk + timedelta(days=7, hours=6)
            if next_flip > now:
                return next_flip
        except ValueError:
            pass
    return now + timedelta(minutes=30)


class GenRankClient:
    """실제 GenRank.com API v2 클라이언트 (서버 전용)."""

    is_fixture = False
    source = "live"

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = DEFAULT_BASE_URL,
        cache_dir: os.PathLike | str,
        timeout: float = 20.0,
        session: Optional[requests.Session] = None,
        now_fn: Callable[[], datetime] = now_kst,
        sleep_fn: Callable[[float], None] = time.sleep,
        day_reserve: int = 2,
        month_reserve: int = 5,
        max_retry: int = 1,
    ):
        if not api_key:
            raise GenRankAuthError("GenRank API 키가 없습니다.", status=401, code="NO_KEY")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.timeout = timeout
        self.session = session or requests.Session()
        self.now_fn = now_fn
        self.sleep_fn = sleep_fn
        self.day_reserve = day_reserve
        self.month_reserve = month_reserve
        self.max_retry = max_retry
        self._lock = threading.RLock()
        self.calls_made = 0
        self.cache_hits = 0

    # ------------------------------------------------------------------ paths
    def categories(self, language: str = DEFAULT_LANGUAGE) -> ApiResponse:
        return self.get("/categories", {"language": language})

    def category(self, key: str, language: str = DEFAULT_LANGUAGE) -> ApiResponse:
        return self.get(f"/categories/{key}", {"language": language})

    def rankings(self, key: str, language: str = DEFAULT_LANGUAGE, *, limit: int = 15) -> ApiResponse:
        return self.get(f"/categories/{key}/rankings", {"language": language, "limit": limit})

    def matrix(self, key: str, language: str = DEFAULT_LANGUAGE, *, limit: int = 15) -> ApiResponse:
        return self.get(f"/categories/{key}/matrix", {"language": language, "limit": limit})

    def citations(self, key: str, language: str = DEFAULT_LANGUAGE, *, limit: int = 20, urls: int = 0) -> ApiResponse:
        return self.get(f"/categories/{key}/citations",
                        {"language": language, "limit": limit, "urls": urls})

    def questions(self, key: str, language: str = DEFAULT_LANGUAGE, *, limit: int = 50) -> ApiResponse:
        return self.get(f"/categories/{key}/questions", {"language": language, "limit": limit})

    def models(self, language: str = DEFAULT_LANGUAGE) -> ApiResponse:
        return self.get("/models", {"language": language})

    def runs(self, language: str = DEFAULT_LANGUAGE, *, weeks: int = 4) -> ApiResponse:
        return self.get("/runs", {"language": language, "weeks": weeks})

    # ------------------------------------------------------------------- core
    def get(self, path: str, params: Optional[dict] = None, *, refresh: bool = False) -> ApiResponse:
        params = {k: v for k, v in (params or {}).items() if v is not None}
        cache_key = self._cache_key(path, params)
        entry_file = self.cache_dir / f"{cache_key}.json"
        now = self.now_fn()
        with self._lock:
            entry = self._read_entry(entry_file)
            if entry and not refresh:
                refresh_after = _parse_iso(entry.get("refresh_after", ""))
                if refresh_after and now < refresh_after:
                    self.cache_hits += 1
                    return ApiResponse(
                        body=entry["body"], path=path, params=params,
                        from_cache=True, fetched_at=entry.get("fetched_at", ""),
                        etag=entry.get("etag"), week_start=entry.get("week_start"),
                    )
            return self._fetch(path, params, entry, entry_file, cache_key)

    # --------------------------------------------------------------- internals
    @staticmethod
    def _cache_key(path: str, params: dict) -> str:
        query = urlencode(sorted(params.items()))
        return _sha1(f"v2|{path}?{query}")

    def _read_entry(self, file: Path) -> Optional[dict]:
        try:
            return json.loads(file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def _write_entry(self, file: Path, entry: dict) -> None:
        tmp = file.with_suffix(".tmp")
        tmp.write_text(json.dumps(entry, ensure_ascii=False), encoding="utf-8")
        tmp.replace(file)

    # --- quota state file (shared across requests of this process/user) -----
    @property
    def quota_file(self) -> Path:
        return self.cache_dir / "_quota.json"

    def quota_state(self) -> dict:
        try:
            return json.loads(self.quota_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _update_quota(self, headers: dict, now: datetime) -> None:
        state = self.quota_state()
        day = now.astimezone(KST).strftime("%Y-%m-%d")
        month = now.astimezone(KST).strftime("%Y-%m")

        def num(name):
            raw = headers.get(name)
            if raw is None:
                return None
            try:
                return int(raw)
            except (TypeError, ValueError):
                return None

        if headers.get("X-RateLimit-Remaining") is not None:
            state["minute_limit"] = num("X-RateLimit-Limit")
            state["minute_remaining"] = num("X-RateLimit-Remaining")
            reset = num("X-RateLimit-Reset")
            state["minute_reset"] = reset
        if headers.get("X-Quota-Remaining") is not None:
            state["day_limit"] = num("X-Quota-Limit")
            state["day_remaining"] = num("X-Quota-Remaining")
            state["day"] = day
        if headers.get("X-Quota-Month-Remaining") is not None:
            state["month_limit"] = num("X-Quota-Month-Limit")
            state["month_remaining"] = num("X-Quota-Month-Remaining")
            state["month"] = month
        state["updated_at"] = _iso(now)
        try:
            tmp = self.quota_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.quota_file)
        except OSError:
            pass

    def _check_budget(self, now: datetime) -> None:
        """알려진 남은 한도가 바닥에 가까우면 호출 전에 멈춘다."""
        state = self.quota_state()
        now_k = now.astimezone(KST)
        if state.get("day") == now_k.strftime("%Y-%m-%d"):
            remaining = state.get("day_remaining")
            if remaining is not None and remaining <= self.day_reserve:
                raise GenRankQuotaExceeded(
                    "오늘 API 호출 한도가 거의 다 찼어요. 내일 자정(KST) 이후에 다시 시도해 주세요.",
                    status=429, code="LOCAL_DAY_BUDGET")
        if state.get("month") == now_k.strftime("%Y-%m"):
            remaining = state.get("month_remaining")
            if remaining is not None and remaining <= self.month_reserve:
                raise GenRankQuotaExceeded(
                    "이번 달 API 호출 한도가 거의 다 찼어요. 다음 달에 다시 시도해 주세요.",
                    status=429, code="LOCAL_MONTH_BUDGET")

    def _log_call(self, record: dict) -> None:
        try:
            with (self.cache_dir / "_api-calls.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def _fetch(self, path: str, params: dict, entry: Optional[dict], entry_file: Path,
               cache_key: str) -> ApiResponse:
        now = self.now_fn()
        self._check_budget(now)

        url = f"{self.base_url}{path}?{urlencode(sorted(params.items()))}"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "application/json",
            "User-Agent": "AI-Uigyeonchungdol-Detector/1.0 (GenRank contest 2027 entry)",
        }
        if entry and entry.get("etag"):
            headers["If-None-Match"] = entry["etag"]

        last_error: Optional[GenRankError] = None
        for attempt in range(self.max_retry + 1):
            started = time.time()
            try:
                resp = self.session.get(url, headers=headers, timeout=self.timeout)
            except requests.RequestException as exc:
                last_error = GenRankUnavailable(
                    "GenRank.com API에 연결하지 못했어요.", status=None, code="NETWORK")
                self._log_call({"at": _iso(now), "path": path, "params": params, "status": None,
                                "error": type(exc).__name__, "ms": int((time.time() - started) * 1000)})
                break

            elapsed_ms = int((time.time() - started) * 1000)
            self._update_quota(dict(resp.headers), now)

            if resp.status_code == 304 and entry:
                self.cache_hits += 1
                entry["fetched_at"] = _iso(now)
                entry["refresh_after"] = _iso(next_refresh_time(entry.get("week_start"), now))
                entry["etag"] = resp.headers.get("ETag") or entry.get("etag")
                self._write_entry(entry_file, entry)
                self._log_call({"at": _iso(now), "path": path, "params": params, "status": 304,
                                "ms": elapsed_ms, "quota_remaining": resp.headers.get("X-Quota-Remaining")})
                return ApiResponse(body=entry["body"], path=path, params=params, from_cache=True,
                                   revalidated=True, fetched_at=entry["fetched_at"],
                                   etag=entry.get("etag"), week_start=entry.get("week_start"))

            if resp.status_code == 200:
                self.calls_made += 1
                try:
                    body = resp.json()
                except ValueError:
                    raise GenRankUnavailable("GenRank.com API가 JSON이 아닌 응답을 보냈어요.",
                                             status=502, code="BAD_RESPONSE")
                week_start = (body.get("meta") or {}).get("week_start") or body.get("week_start")
                refresh_after = next_refresh_time(week_start, now)
                if path == "/runs":
                    refresh_after = now + timedelta(seconds=60)
                new_entry = {
                    "path": path, "params": params, "etag": resp.headers.get("ETag"),
                    "fetched_at": _iso(now), "refresh_after": _iso(refresh_after),
                    "week_start": week_start, "body": body,
                }
                self._write_entry(entry_file, new_entry)
                self._log_call({"at": _iso(now), "path": path, "params": params, "status": 200,
                                "ms": elapsed_ms,
                                "quota_remaining": resp.headers.get("X-Quota-Remaining"),
                                "quota_month_remaining": resp.headers.get("X-Quota-Month-Remaining"),
                                "stale_header": resp.headers.get("X-GenRank-Stale")})
                return ApiResponse(body=body, path=path, params=params, from_cache=False,
                                   fetched_at=new_entry["fetched_at"], etag=new_entry["etag"],
                                   week_start=week_start,
                                   stale=bool(resp.headers.get("X-GenRank-Stale")))

            # error statuses
            try:
                payload = resp.json()
            except ValueError:
                payload = {}
            code = payload.get("code") or f"HTTP_{resp.status_code}"
            message = payload.get("error") or f"GenRank.com API 오류 ({resp.status_code})"
            retry_after = _retry_after(resp.headers.get("Retry-After"))
            self._log_call({"at": _iso(now), "path": path, "params": params,
                            "status": resp.status_code, "code": code, "ms": elapsed_ms})

            if resp.status_code in (401, 403):
                raise GenRankAuthError(message, status=resp.status_code, code=code)
            if resp.status_code in (404, 410):
                raise GenRankNotFound(message, status=resp.status_code, code=code)
            if resp.status_code == 400:
                raise GenRankBadRequest(message, status=400, code=code)
            if resp.status_code == 429:
                if code == "QUOTA_EXCEEDED":
                    raise GenRankQuotaExceeded(message, status=429, code=code, retry_after=retry_after)
                last_error = GenRankRateLimited(message, status=429, code=code, retry_after=retry_after)
                if attempt < self.max_retry and (retry_after or 1) <= 2:
                    self.sleep_fn(min(retry_after or 1, 2))
                    continue
                raise last_error
            if resp.status_code in (500, 503):
                last_error = GenRankUnavailable(message, status=resp.status_code, code=code,
                                                retry_after=retry_after)
                if attempt < self.max_retry and (retry_after or 1) <= 2:
                    self.sleep_fn(min(retry_after or 1, 2))
                    continue
                break
            last_error = GenRankError(message, status=resp.status_code, code=code)
            break

        # network / 5xx: keep serving the last good answer if we have one
        if entry and last_error is not None:
            self.cache_hits += 1
            return ApiResponse(body=entry["body"], path=path, params=params, from_cache=True,
                               stale=True, fetched_at=entry.get("fetched_at", ""),
                               etag=entry.get("etag"), week_start=entry.get("week_start"))
        if last_error is not None:
            raise last_error
        raise GenRankUnavailable("GenRank.com API를 부를 수 없었어요.", code="UNKNOWN")


def _retry_after(raw: Optional[str]) -> Optional[int]:
    if raw is None:
        return None
    try:
        return max(0, int(float(raw)))
    except (TypeError, ValueError):
        return None
