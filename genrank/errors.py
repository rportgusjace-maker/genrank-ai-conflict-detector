# -*- coding: utf-8 -*-
"""GenRank API 오류를 화면에서 다루기 쉬운 형태로 감싼 예외들."""


class GenRankError(Exception):
    """모든 GenRank 호출 오류의 부모. status/code/retry_after 를 보존한다."""

    def __init__(self, message, *, status=None, code=None, retry_after=None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code
        self.retry_after = retry_after

    def to_dict(self):
        return {"error": self.message, "code": self.code or "ERROR",
                "status": self.status, "retry_after": self.retry_after}


class GenRankAuthError(GenRankError):
    """401 UNAUTHORIZED / 403 FORBIDDEN — 키가 없거나 거부되었다."""


class GenRankNotFound(GenRankError):
    """404 NOT_FOUND, 404 WEEK_NOT_MEASURED, 410 GONE."""


class GenRankBadRequest(GenRankError):
    """400 VALIDATION_ERROR / UNKNOWN_REGION."""


class GenRankRateLimited(GenRankError):
    """429 RATE_LIMITED — 분당 한도 초과. 잠시 뒤 다시 시도한다."""


class GenRankQuotaExceeded(GenRankError):
    """429 QUOTA_EXCEEDED 또는 로컬 일일·월간 예약분 보호."""


class GenRankUnavailable(GenRankError):
    """503 UNAVAILABLE, 타임아웃, 네트워크 오류."""


class FixtureMissing(GenRankNotFound):
    """오프라인 스냅샷에 없는 카테고리를 요청했다."""
