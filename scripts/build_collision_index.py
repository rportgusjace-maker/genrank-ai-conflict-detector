#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""GenRank.com API 키로 'AI 의견충돌' 인덱스를 지금 바로 만든다.

사용:
    cd documents/genrank-2026/app
    GENRANK_API_KEY=grk_... python scripts/build_collision_index.py
    python scripts/build_collision_index.py --fixture       # 키 없이 스냅샷으로 동작 확인
    GENRANK_API_KEY=grk_... python scripts/build_collision_index.py --check  # 키/패널/한도만 확인

리포트 결과는 data/collision-index.json 에 저장된다(라이브 모드).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))

from genrank.client import GenRankClient  # noqa: E402
from genrank.errors import GenRankError  # noqa: E402
from genrank.fixture_client import FixtureClient, DEFAULT_FIXTURE  # noqa: E402
from genrank.service import Service  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="AI 의견충돌 인덱스 빌드")
    ap.add_argument("--fixture", action="store_true", help="오프라인 스냅샷으로만 계산(파일 저장 안 함)")
    ap.add_argument("--check", action="store_true", help="키·패널·한도만 확인하고 종료")
    ap.add_argument("--max-scan", type=int, default=int(os.environ.get("GENRANK_SCAN_LIMIT") or 40))
    ap.add_argument("--index-path", default=os.environ.get("GENRANK_INDEX_PATH")
                    or str(APP_DIR / "data" / "collision-index.json"))
    args = ap.parse_args()

    key = (os.environ.get("GENRANK_API_KEY") or "").strip()
    if args.fixture:
        client = FixtureClient(DEFAULT_FIXTURE)
    else:
        if not key:
            print("GENRANK_API_KEY 환경 변수가 없습니다. 2026-12-21 등록 후 https://www.genrank.com/api-key 에서 발급받으세요.")
            print("키 없이 동작만 확인하려면: python scripts/build_collision_index.py --fixture")
            return 2
        client = GenRankClient(key, cache_dir=APP_DIR / "data" / "cache")

    service = Service(client, index_path=args.index_path, max_scan=args.max_scan)

    if args.check:
        try:
            models = client.models("ko").body
            cats = client.categories("ko").body
        except GenRankError as exc:
            print("확인 실패:", exc.to_dict())
            return 1
        print("모드:", "fixture" if args.fixture else "live")
        print("패널:", ", ".join(f"{m['name']} {round((m.get('weight') or 0) * 100)}%"
                                for m in models.get("models", [])))
        print("카테고리:", len(cats.get("categories", [])), "개 · 측정 주:",
              (cats.get("meta") or {}).get("week_start"))
        if hasattr(client, "quota_state"):
            print("남은 한도:", json.dumps(client.quota_state(), ensure_ascii=False))
        return 0

    try:
        index = service.build_index(max_scan=args.max_scan)
    except GenRankError as exc:
        print("빌드 실패:", exc.to_dict())
        return 1

    print("모드:", service.mode)
    print("측정 주:", index.get("week_label"), index.get("week_start"),
          "· 방법론", index.get("methodology_version"))
    print("탐지:", index.get("scanned"), "개 카테고리 · 건너뜀", len(index.get("skipped") or []),
          "· 오류", len(index.get("errors") or []))
    print("의견충돌:", len(index.get("clashes") or []), "개 / 의견일치:", len(index.get("consensus") or []), "개")
    for i, it in enumerate(index.get("clashes") or [], start=1):
        c = it["conflict"]
        print(f"  {i}. {it['name']} — {c['level']} {c['score']} ({c['summary']})")
    if index.get("errors"):
        print("오류 목록:", json.dumps(index["errors"], ensure_ascii=False)[:800])
    if service.mode == "live":
        print("저장:", args.index_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
