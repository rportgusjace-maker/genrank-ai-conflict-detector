# -*- coding: utf-8 -*-
"""GenRank.com API 응답을 "AI 의견충돌" 관점으로 계산하는 순수 함수 모음.

용어를 정확히 지키기 위해, 화면에서 말하는 "AI별 1위"는
`/categories/{key}/matrix` 의 4주 언급 수(각 AI 서비스의 답변 중 그 브랜드를
언급한 답변 수)가 가장 많은 브랜드를 뜻한다. GenRank.com 공식 "AI별 순위"가
아니며, 품질·판매 순위도 아니다. 이 정의를 화면과 README 에 그대로 적는다.
"""
from __future__ import annotations

from collections import Counter, OrderedDict
from datetime import date, datetime, timedelta

TYPE_LABELS = {
    "portal": "포털",
    "social": "소셜",
    "community": "커뮤니티",
    "directory": "리뷰·중개",
    "shopping": "쇼핑",
    "media": "언론",
    "reference": "참고자료",
    "public": "공공",
    "other": "그 외",
}


def week_label(week_start: str | None) -> str:
    """'2026-12-13' -> '2026-51' (GenRank.com 주차 표기 방식: 1월 1일이 든 주가 1주)."""
    if not week_start:
        return ""
    try:
        d = date.fromisoformat(week_start)
    except ValueError:
        return ""
    jan1 = date(d.year, 1, 1)
    # Sunday on or before Jan 1 (Python weekday: Mon=0 .. Sun=6)
    days_since_sunday = (jan1.weekday() + 1) % 7
    anchor = jan1 - timedelta(days=days_since_sunday)
    if d < anchor:  # week belongs to the previous year's last week
        prev_jan1 = date(d.year - 1, 1, 1)
        anchor = prev_jan1 - timedelta(days=(prev_jan1.weekday() + 1) % 7)
    return f"{d.year}-{((d - anchor).days // 7) + 1:02d}"


def short_surface_label(name: str) -> str:
    """좁은 휴대폰 화면용 짧은 이름. 모르는 서비스는 8자로 자른다.

    스냅샷(한글 이름)과 라이브 API(영문 서비스 이름: GPT-6 Luna, Naver AI Briefing 등)
    둘 다 같은 짧은 이름으로 맞춘다.
    """
    n = (name or "").strip()
    if not n:
        return ""
    low = n.lower()
    if "네이버" in n and "브리핑" in n:
        return "네이버 브리핑"
    if "briefing" in low:
        return "네이버 브리핑"
    if "브리핑" in n:
        return n
    if "개요" in n:
        return "구글 AI 개요" if "구글" in n else n
    if "overview" in low:
        return "구글 AI 개요" if ("google" in low or "구글" in n) else n
    if "탭" in n:
        return "네이버 AI탭" if "네이버" in n else n
    if "ai tab" in low or "ai mode" in low:
        return "네이버 AI탭" if ("naver" in low or "네이버" in n) else n
    if low.startswith("chatgpt"):
        return "ChatGPT"
    if low.startswith("gpt-") or low.startswith("gpt "):
        return n.split()[0]          # "GPT-6 Luna" -> "GPT-6"
    if low.startswith("claude"):
        return "Claude"
    if low.startswith("gemini"):
        return "Gemini"
    return n if len(n) <= 8 else n[:8] + "…"


def _round_score(value):
    """라이브 API 점수(예: 77.3641)를 화면 표기처럼 소수 첫째 자리로 맞춘다."""
    try:
        return round(float(value), 1)
    except (TypeError, ValueError):
        return value


def _num(v, default=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def object_particle(word: str) -> str:
    """목적격 조사 '을/를'을 앞말의 받침에 맞춰 고른다."""
    return "을" if _has_final_consonant(word) else "를"


def topic_particle(word: str) -> str:
    """주제 조사 '은/는'을 앞말의 받침에 맞춰 고른다."""
    return "은" if _has_final_consonant(word) else "는"


def _has_final_consonant(word: str) -> bool:
    if not word:
        return False
    ch = word[-1]
    if "가" <= ch <= "힣":
        return (ord(ch) - 0xAC00) % 28 != 0
    if ch.isdigit():
        return ch in "013678"
    return False


def _cells_by_model(row: dict) -> dict:
    return {c.get("model_id"): c for c in (row.get("cells") or [])}


def _rank_order_from_rankings(rankings_body: dict | None) -> dict:
    order = {}
    for r in ((rankings_body or {}).get("rankings") or []):
        name = r.get("name")
        if name and name not in order:
            order[name] = _num(r.get("rank"), 999)
    return order


def _rank_order_from_category(cat: dict | None) -> dict:
    order = {}
    for i, ld in enumerate((cat or {}).get("leaders") or []):
        if ld.get("name") and ld["name"] not in order:
            order[ld["name"]] = i + 1
    return order


def analyze(key: str, cat: dict | None, *, rankings_body: dict | None,
            matrix_body: dict | None, citations_body: dict | None = None) -> dict:
    """카테고리 하나를 상세 화면이 쓸 수 있는 사전으로 바꾼다."""
    cat = cat or {}
    matrix_body = matrix_body or {}
    rankings_body = rankings_body or {}
    citations_body = citations_body or {}

    surfaces_raw = matrix_body.get("surfaces") or []
    rows_raw = matrix_body.get("rows") or []
    rankings = rankings_body.get("rankings") or []
    rank_order = _rank_order_from_rankings(rankings_body) or _rank_order_from_category(cat)

    week_start = (rankings_body.get("week_start") or
                  (matrix_body.get("meta") or {}).get("week_start") or
                  (cat.get("week_start") if isinstance(cat, dict) else None))
    window = matrix_body.get("window") or {}
    if not window and matrix_body.get("meta"):
        ws = (matrix_body.get("meta") or {}).get("week_start")
        if ws:
            window = {"from_week": ws, "to_week": ws}

    # ---- surfaces ---------------------------------------------------------
    surfaces = []
    for i, s in enumerate(surfaces_raw):
        name = s.get("name") or s.get("model_id") or ""
        weight = s.get("weight")
        try:
            weight = float(weight) if weight is not None else None
        except (TypeError, ValueError):
            weight = None
        # 라이브 matrix 응답은 가중치를 퍼센트 정수(25)로, 스냅샷·테스트는 소수(0.25)로 준다.
        if weight is not None and weight > 1:
            weight = weight / 100.0
        surfaces.append({
            "index": i,
            "model_id": s.get("model_id") or name,
            "name": name,
            "label": short_surface_label(name),
            "role": s.get("role") or "scored",
            "weight": weight,
            "weight_pct": round(weight * 100) if weight is not None else None,
        })
    surface_index = {s["model_id"]: s for s in surfaces}
    model_ids = [s["model_id"] for s in surfaces]

    # ---- rows / heatmap ---------------------------------------------------
    max_cell = 1
    for r in rows_raw:
        for mid in model_ids:
            c = _cells_by_model(r).get(mid) or {}
            max_cell = max(max_cell, _num(c.get("mentions")))
    rows = []
    for r in rows_raw:
        cells_map = _cells_by_model(r)
        cells = []
        total_mentions = 0
        for mid in model_ids:
            c = cells_map.get(mid) or {}
            m = _num(c.get("mentions"))
            total_mentions += m
            cells.append({"model_id": mid, "mentions": m, "trials": _num(c.get("trials")),
                          "intensity": round(m / max_cell, 3)})
        rows.append({
            "name": r.get("name") or "",
            "rank": r.get("rank"),
            "cells": cells,
            "total_mentions": total_mentions,
            "overall_rank": rank_order.get(r.get("name"), r.get("rank") or 999),
        })

    # ---- per-surface top (most-mentioned brand) --------------------------
    picks = []
    for s in surfaces:
        mid = s["model_id"]
        mentions = []
        trials = 0
        for r in rows:
            for c in r["cells"]:
                if c["model_id"] == mid:
                    mentions.append((r["name"], c["mentions"], r["overall_rank"]))
                    trials = max(trials, c["trials"])
        if not mentions:
            picks.append({**s, "empty": True, "max_mentions": 0, "trials": 0, "leaders": [],
                          "lead": None, "lead_name": None, "tied": False, "share_pct": 0,
                          "second_mentions": 0, "margin": 0})
            continue
        top_m = max(m for _, m, _ in mentions)
        leader_rows = [(n, m, rk) for n, m, rk in mentions if m == top_m and top_m > 0]
        leader_rows.sort(key=lambda t: (t[2] if t[2] is not None else 999, t[0]))
        second_m = max([m for _, m, _ in mentions if m < top_m], default=0)
        lead_name = leader_rows[0][0] if leader_rows else None
        picks.append({
            **s,
            "empty": top_m <= 0,
            "trials": trials,
            "max_mentions": top_m,
            "share_pct": round(100 * top_m / trials) if trials else 0,
            "leaders": [{"name": n, "mentions": m} for n, m, _ in leader_rows],
            "lead": {"name": lead_name, "mentions": top_m,
                     "rank": next((r["rank"] for r in rows if r["name"] == lead_name), None)},
            "lead_name": lead_name,
            "tied": len(leader_rows) > 1,
            "second_mentions": second_m,
            "margin": top_m - second_m,
        })

    # ---- conflict summary -------------------------------------------------
    pick_by_model = {p["model_id"]: p for p in picks}
    for r in rows:
        for c in r["cells"]:
            p = pick_by_model.get(c["model_id"])
            c["is_top"] = bool(p and not p.get("empty") and c["mentions"] == p.get("max_mentions") and c["mentions"] > 0)

    valid = [p for p in picks if not p["empty"] and p["lead_name"]]
    groups = Counter(p["lead_name"] for p in valid)
    n_valid = len(valid)
    agree_n = max(groups.values()) if groups else 0
    agree_brand = groups.most_common(1)[0][0] if groups else None
    distinct = len(groups)
    conflict_score = round((1 - agree_n / n_valid) * 100) if n_valid else 0
    has_clash = distinct >= 2
    if conflict_score >= 60:
        level = "심한 충돌"
    elif conflict_score >= 30:
        level = "엇갈림"
    elif conflict_score >= 1:
        level = "약한 엇갈림"
    else:
        level = "의견 일치"

    parts = []
    last_brand = None
    for brand, count in groups.most_common():
        if count > 1:
            parts.append(f"{count}곳은 {brand}")
            last_brand = brand
    for brand, count in groups.most_common():
        if count == 1:
            who = [p["label"] for p in valid if p["lead_name"] == brand]
            parts.append(f"{who[0]}{topic_particle(who[0])} {brand}")
            last_brand = brand
    if n_valid and parts:
        summary = ", ".join(parts) + object_particle(last_brand or "") + " 가장 많이 언급했어요."
    else:
        summary = "이 카테고리는 아직 AI별 언급 데이터가 없어요."

    tied_count = sum(1 for p in valid if p["tied"])
    conflict = {
        "score": conflict_score, "level": level, "has_clash": has_clash,
        "distinct": distinct, "n_surfaces": n_valid, "agree_n": agree_n,
        "agree_brand": agree_brand, "groups": [{"brand": b, "count": c} for b, c in groups.most_common()],
        "summary": summary, "tied_count": tied_count,
    }

    # ---- overall ranking --------------------------------------------------
    overall = None
    movers = []
    if rankings:
        first = rankings[0]
        prev = first.get("previous_rank")
        overall = {
            "rank": first.get("rank"), "name": first.get("name"), "score": _round_score(first.get("score")),
            "previous_rank": prev,
            "delta": (prev - first.get("rank")) if prev is not None and first.get("rank") is not None else None,
        }
        for r in rankings[:10]:
            pr = r.get("previous_rank")
            rk = r.get("rank")
            delta = (pr - rk) if pr is not None and rk is not None else None
            movers.append({"rank": rk, "name": r.get("name"), "score": _round_score(r.get("score")),
                           "previous_rank": pr, "delta": delta})
    elif cat.get("leaders"):
        ld = cat["leaders"][0]
        overall = {"rank": 1, "name": ld.get("name"), "score": _round_score(ld.get("score")),
                   "previous_rank": None, "delta": None}

    # ---- citations (source differences per AI) ---------------------------
    surfaces_by_id = {s["model_id"]: s for s in surfaces}
    domains_by_model = {mid: [] for mid in model_ids}
    types_by_model = {mid: [] for mid in model_ids}
    for d in citations_body.get("domains") or []:
        d_type = d.get("type") or "other"
        for bm in d.get("by_model") or []:
            mid = bm.get("model_id")
            resp = _num(bm.get("responses"))
            if mid in domains_by_model and resp > 0:
                domains_by_model[mid].append({
                    "domain": d.get("domain") or "", "type": d_type,
                    "type_label": TYPE_LABELS.get(d_type, d_type),
                    "responses": resp, "questions": _num(bm.get("questions")),
                })
    for t in citations_body.get("types") or []:
        t_type = t.get("type") or "other"
        for bm in t.get("by_model") or []:
            mid = bm.get("model_id")
            resp = _num(bm.get("responses"))
            if mid in types_by_model and resp > 0:
                types_by_model[mid].append({"type": t_type,
                                            "label": TYPE_LABELS.get(t_type, t_type),
                                            "responses": resp})
    sources_by_ai = []
    for s in surfaces:
        mid = s["model_id"]
        doms = sorted(domains_by_model.get(mid, []), key=lambda x: -x["responses"])
        typs = sorted(types_by_model.get(mid, []), key=lambda x: -x["responses"])
        sources_by_ai.append({
            "model_id": mid, "name": s["name"], "label": s["label"],
            "top_domains": doms[:3], "total_domains": len(doms),
            "top_types": typs[:2],
        })
    with_sources = [x for x in sources_by_ai if x["top_domains"]]
    top_domains = [x["top_domains"][0]["domain"] for x in with_sources]
    sources = {
        "available": bool(with_sources),
        "week_start": citations_body.get("week_start"),
        "by_ai": sources_by_ai,
        "distinct_top_domains": len(set(top_domains)),
        "summary": None,
    }
    if with_sources:
        sources["summary"] = " · ".join(
            f"{x['label']}→{x['top_domains'][0]['domain']}" for x in with_sources)

    return {
        "key": key,
        "name": cat.get("name_ko") or matrix_body.get("category", {}).get("name_ko") or key,
        "name_en": cat.get("name_en") or matrix_body.get("category", {}).get("name_en") or "",
        "questions": cat.get("questions"),
        "brands": cat.get("brands"),
        "week_start": week_start,
        "week_label": week_label(week_start),
        "previous_week": rankings_body.get("previous_week"),
        "methodology_version": rankings_body.get("methodology_version") or (matrix_body.get("meta") or {}).get("methodology_version"),
        "window": window,
        "window_label": window_label(window),
        "surfaces": surfaces,
        "picks": picks,
        "conflict": conflict,
        "overall": overall,
        "movers": movers,
        "rows": rows,
        "sources": sources,
        "trials": max((p["trials"] for p in picks), default=0),
    }


def window_label(window: dict) -> str:
    if not window:
        return ""
    f, t = window.get("from_week"), window.get("to_week")
    if f and t:
        return f"{week_label(f)}~{week_label(t)} ({f}~{t})"
    return t or f or ""


def index_item(result: dict) -> dict:
    """상세 결과에서 홈 화면 카드에 필요한 요약만 뽑는다."""
    return {
        "key": result["key"],
        "name": result["name"],
        "name_en": result["name_en"],
        "week_start": result["week_start"],
        "week_label": result["week_label"],
        "conflict": result["conflict"],
        "overall": result["overall"],
        "picks": [{
            "model_id": p["model_id"], "name": p["name"], "label": p["label"],
            "lead_name": p["lead_name"], "max_mentions": p["max_mentions"],
            "trials": p["trials"], "tied": p["tied"],
            "leaders": p["leaders"], "share_pct": p["share_pct"],
        } for p in result["picks"]],
        "questions": result.get("questions"),
        "brands": result.get("brands"),
        "window": result.get("window"),
    }


def sort_collisions(items: list[dict]) -> list[dict]:
    """충돌 점수가 높은 순, 서로 다른 1위 수가 많은 순, 데이터가 풍부한 순."""
    return sorted(
        items,
        key=lambda x: (-(x.get("conflict") or {}).get("score", 0),
                       -(x.get("conflict") or {}).get("distinct", 0),
                       -(x.get("questions") or 0), x.get("name") or ""),
    )
