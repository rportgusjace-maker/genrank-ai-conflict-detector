# -*- coding: utf-8 -*-
"""AI 의견충돌 감지기 — GenRank.com API v2 를 엮는 서버 패키지."""
from .analysis import analyze, week_label, short_surface_label  # noqa: F401
from .client import GenRankClient, ApiResponse, now_kst  # noqa: F401
from .errors import GenRankError  # noqa: F401

__all__ = ["analyze", "week_label", "short_surface_label", "GenRankClient", "ApiResponse",
           "now_kst", "GenRankError"]
__version__ = "1.0.0"
