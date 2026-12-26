from __future__ import annotations

import asyncio
import math
import re
import uuid
from datetime import datetime, timedelta
from typing import Any

from core.database import Database, fts_join_column
from core.lecture_book import (
    _get_doc_pages,
    _pack_pages_text,
    extract_book_structure_offline,
    extract_keywords_offline,
    extract_salient_quotes,
    extract_scriptures,
    needs_v2_reparse,
    run_ai_json_task,
    strip_indesign_slugs,
)
from core.lecture_store import (
    BLOCK_TYPES,
    LectureStore,
    normalize_blocks,
    strip_private_blocks,
)
from core.quality_rubric import (
    ANTI_AI_STYLE_CHARTER,
    polish_korean_prose,
    recursive_refine_lecture_blocks,
)

LECTURE_MODES: list[dict[str, str]] = [
    {
        "id": "discipleship",
        "label": "삶 시리즈 양육형",
        "desc": "도입 마음 열기 · 원문 핵심 탐구 · 소그룹 토의 · 빈칸 학습지 · 7일 생활 적용 중심",
    },
    {
        "id": "expository",
        "label": "성경·교리 강해형",
        "desc": "본문 주해 · 저자 논지 전개 추적 · 신학적 핵심/오해 교정 · 강단 PPTX 슬라이드 중심",
    },
    {
        "id": "sermon_special",
        "label": "설교·특강형",
        "desc": "문제 제기(후크) · 핵심 메시지 · 책 속 생생한 비유/예화 · 적용과 결단 중심",
    },
    {
        "id": "freeform",
        "label": "자유 구성형",
        "desc": "고정 틀 없이 강사가 직접 7종 블록을 조립하고 필요할 때만 AI를 부분 호출",
    },
]

DENSITY_MODES: list[dict[str, str]] = [
    {"id": "outline", "label": "핵심 개요형", "desc": "슬라이드·핵심 요점 중심의 간결한 불릿 구성"},
    {"id": "pulpit_spoken", "label": "구어체 강단 원고형", "desc": "강단에서 자연스럽게 읽을 수 있는 따뜻한 구어체 문장"},
    {"id": "group_leader", "label": "소그룹 인도자형", "desc": "토의 질문·진행 팁·짝나눔 안내가 풍부한 인도자 가이드"},
]

GENERATION_MODES: list[dict[str, str]] = [
    {"id": "fast_draft", "label": "빠른 초안", "desc": "단원 전 구간을 압축 정독해 핵심 블록 초안을 빠르게 작성"},
    {"id": "deep_write", "label": "심층 집필", "desc": "20쪽 단위 분할 Map-Reduce 정독 후 깊이 있는 강의안 집필"},
]

# Legacy alias retained cleanly for older UI/clients that still pass prep_mode
PREP_MODES = GENERATION_MODES

AUDIENCE_PRESETS: list[dict[str, str]] = [
    {"id": "discipleship", "label": "행복아카데미 · 제자대학", "tone": "체계적이고 따뜻한 양육 톤, 원리와 구체적 순종 과제 강조"},
    {"id": "newcomer", "label": "새가족 · 초신자", "tone": "어려운 신학 용어를 피하고 일상 언어와 공감 비유로 안내"},
    {"id": "cell_leader", "label": "셀지기 · 중직자", "tone": "목양 현장 중심, 공동체 돌봄과 리더십 본보기에 초점"},
    {"id": "youth_newlywed", "label": "청년 · 신혼교구", "tone": "직장·관계·가정·가치관 고민에 공감하는 대화형·실천적 톤"},
    {"id": "adult_senior", "label": "장년 · 어르신", "tone": "명료하고 정중한 존댓말, 삶의 회고와 위로·감사 중심"},
    {"id": "next_gen", "label": "청소년 · 주일학교", "tone": "짧고 명쾌한 호흡, 흥미로운 비유·참여형 질문 중심"},
    {"id": "pastor_seminar", "label": "교역자 · 리더 세미나", "tone": "원문 논지·신학적 배경·목회 현장 적용까지 심층 분석"},
]

EXPORT_THEMES: dict[str, list[dict[str, str]]] = {
    "pptx": [
        {"id": "sanctuary_dark", "label": "모던 생츄어리 (본당 빔 고대비 · 기본)"},
        {"id": "editorial_warm", "label": "에디토리얼 웜페이퍼 (밝은 세미나실)"},
        {"id": "academy_grid", "label": "클린 아카데미 (딥 네이비 구조형)"},
    ],
    "handout": [
        {"id": "academy_workbook", "label": "클린 아카데미 2열 워크북 (기본)"},
        {"id": "bw_copier", "label": "초고대비 흑백 복사 절약형"},
    ],
    "summary": [
        {"id": "academy_quadrant", "label": "클린 아카데미 2x2 사분면 (기본)"},
        {"id": "sanctuary_card", "label": "모던 생츄어리 다크 카드"},
    ],
    "lectern": [
        {"id": "editorial_warm", "label": "에디토리얼 웜페이퍼 (밝은 공간)"},
        {"id": "sanctuary_dark", "label": "저눈부심 다크 텔레프롬프터 (본당/아이패드)"},
    ],
}

LECTURE_MODE_BY_ID = {m["id"]: m for m in LECTURE_MODES}
DENSITY_BY_ID = {m["id"]: m for m in DENSITY_MODES}
AUDIENCE_BY_ID = {a["id"]: a for a in AUDIENCE_PRESETS}


def _norm_for_match(text: str) -> str:
    return re.sub(r"[^0-9a-zA-Z가-힣]+", "", (text or "").lower())


def _sample_pages_evenly(pages: list[dict[str, Any]], max_pages: int = 16) -> list[dict[str, Any]]:
    if len(pages) <= max_pages:
        return pages
    indices = sorted(set(int(round(i * (len(pages) - 1) / (max_pages - 1))) for i in range(max_pages)))
    return [pages[i] for i in indices]


def _make_blank_sentence(sentence: str, keyword: str) -> tuple[str, str]:
    kw = (keyword or "").strip()
    s = (sentence or "").strip()
    # 1. Explicit pastor [[정답]] marker takes highest priority
    m_explicit = re.search(r"\[\[([^\[\]]{1,24})\]\]", s)
    if m_explicit:
        ans = m_explicit.group(1).strip()
        replaced = s[: m_explicit.start()] + "(          )" + s[m_explicit.end() :]
        replaced = re.sub(r"\[\[([^\[\]]{1,24})\]\]", r"\1", replaced)
        return replaced, ans
    # 2. Keyword match
    if kw and kw in s and 2 <= len(kw) <= 14:
        return s.replace(kw, "(          )", 1), kw
    # 3. Fallback avoiding verb endings / polite filler phrases
    bad_stops = (
        "그리고", "그러나", "하지만", "우리는", "것입니다", "있으며", "합니다", "입니다", "위하여", "대하여",
        "생각해", "실천해", "있도록", "하도록", "바랍니다", "드립니다", "주십니다",
    )
    bad_suffixes = ("습니다", "합니다", "됩니다", "하세요", "봅시다", "입니다", "바랍니다", "해야", "하도록", "있도록", "보시기", "해봅시다")
    words = [
        w for w in re.findall(r"[가-힣]{2,7}", s)
        if w not in bad_stops and not w.endswith(bad_suffixes)
    ]
    if words:
        target = max(words, key=len)
        return s.replace(target, "(          )", 1), target
    return f"{s} → 핵심어: (          )", kw or "핵심 개념"


def cross_search_books(
    db: Database,
    doc_ids: list[str],
    query: str,
    top_k: int = 8,
    exclude_doc_range: tuple[str, int, int] | None = None,
) -> list[dict[str, Any]]:
    """Search across multiple bound books in SQLite pages (cleaned of InDesign slugs)."""
    clean_ids = [d for d in dict.fromkeys(str(x).strip() for x in (doc_ids or []) if str(x).strip())]
    q = (query or "").strip()
    if not clean_ids or not q:
        return []

    tokens = [t.lower() for t in re.findall(r"[가-힣A-Za-z0-9]{2,}", q) if t not in ("그리고", "대한", "위해")]
    if not tokens:
        tokens = [q.lower()]

    doc_titles: dict[str, str] = {}
    for did in clean_ids:
        d = db.get_document(did)
        if d:
            doc_titles[did] = str(d.get("title") or did)

    placeholders = ",".join("?" for _ in clean_ids)
    # Stage 1: Use Kiwi FTS5 index (fast, zero full-book RAM load)
    fts_tokens = [re.sub(r'["\'()*^:]', "", t) for t in tokens[:10]]
    fts_tokens = [t for t in fts_tokens if t]
    candidate_pages: list[dict[str, Any]] = []
    with db.connect() as conn:
        join_col = fts_join_column(conn)
        if fts_tokens:
            match_expr = " OR ".join(dict.fromkeys(f'"{t}"*' for t in fts_tokens))
            try:
                fts_rows = conn.execute(
                    f"""
                    SELECT c.doc_id, c.page_start AS page_no, c.content AS text
                    FROM chunks_fts
                    JOIN chunks c ON c.id = chunks_fts.{join_col}
                    WHERE chunks_fts MATCH ? AND c.doc_id IN ({placeholders})
                    ORDER BY bm25(chunks_fts, 1.0, 2.5, 1.5) ASC
                    LIMIT 60
                    """,
                    [match_expr, *clean_ids],
                ).fetchall()
                candidate_pages = [dict(r) for r in fts_rows]
            except Exception:
                candidate_pages = []
        if not candidate_pages:
            rows = conn.execute(
                f"SELECT doc_id, page_no, text FROM pages WHERE doc_id IN ({placeholders})",
                tuple(clean_ids),
            ).fetchall()
            candidate_pages = [dict(r) for r in rows]

    scored: list[tuple[float, dict[str, Any]]] = []
    for r in candidate_pages:
        did = str(r["doc_id"])
        pno = int(r["page_no"])
        if exclude_doc_range and did == exclude_doc_range[0] and exclude_doc_range[1] <= pno <= exclude_doc_range[2]:
            continue
        raw = strip_indesign_slugs(str(r["text"] or ""))
        if not raw or len(raw) < 30:
            continue
        low = raw.lower()
        score = 0.0
        first_pos = -1
        for tk in tokens:
            cnt = low.count(tk)
            if cnt > 0:
                score += min(5, cnt) * (2.5 if len(tk) >= 3 else 1.5)
                pos = low.find(tk)
                if first_pos == -1 or (0 <= pos < first_pos):
                    first_pos = pos
        if score <= 0:
            continue
        if q.lower() in low:
            score += 4.0
        start = max(0, first_pos - 60) if first_pos >= 0 else 0
        snippet = re.sub(r"\s+", " ", raw[start : start + 240]).strip()
        if start > 0:
            snippet = "…" + snippet
        if start + 240 < len(raw):
            snippet = snippet + "…"
        scored.append(
            (
                score,
                {
                    "doc_id": did,
                    "book_title": doc_titles.get(did, did),
                    "page": pno,
                    "snippet": snippet,
                    "score": round(score, 2),
                },
            )
        )

    scored.sort(key=lambda x: (-x[0], x[1]["page"]))
    out: list[dict[str, Any]] = []
    seen_pages: set[tuple[str, int]] = set()
    for _, item in scored:
        key = (item["doc_id"], item["page"])
        if key in seen_pages:
            continue
        seen_pages.add(key)
        out.append(item)
        if len(out) >= max(1, min(30, int(top_k or 8))):
            break
    return out


def _excerpt_matches_page(excerpt_raw: str, page_norm: str) -> bool:
    needle = _norm_for_match(excerpt_raw)
    if not needle or not page_norm:
        return False
    if len(needle) <= 24:
        return needle in page_norm
    if needle[:40] in page_norm:
        return True
    # Guard against prefix-copy + fabricated-tail hallucinations
    head = needle[:16]
    tail = needle[-12:]
    if head in page_norm and tail in page_norm:
        return True
    # Fallback: 4-gram overlap >= 65%
    grams = [needle[i : i + 4] for i in range(0, min(len(needle) - 3, 120))]
    if not grams:
        return False
    hit = sum(1 for g in grams if g in page_norm)
    return (hit / len(grams)) >= 0.65


def verify_block_citations(
    db: Database,
    blocks: list[dict[str, Any]],
    bound_doc_ids: list[str],
    default_doc_id: str = "",
) -> list[dict[str, Any]]:
    """Verify each block's citations strictly against targeted SQLite pages (±2) to block hallucinations."""
    norm_blocks = normalize_blocks(blocks)
    needed_pages: dict[str, set[int]] = {}
    for b in norm_blocks:
        for c in b.get("citations") or []:
            did = c.get("doc_id") or default_doc_id
            if not did:
                continue
            pno = int(c.get("page") or 1)
            pset = needed_pages.setdefault(did, set())
            for dlt in range(-2, 3):
                if pno + dlt >= 1:
                    pset.add(pno + dlt)

    page_cache: dict[str, dict[int, str]] = {}
    title_cache: dict[str, str] = {}
    with db.connect() as conn:
        for did, pset in needed_pages.items():
            doc = db.get_document(did)
            if doc:
                title_cache[did] = str(doc.get("title") or did)
            if not pset:
                page_cache[did] = {}
                continue
            plist = sorted(pset)
            ph = ",".join("?" for _ in plist)
            rows = conn.execute(
                f"SELECT page_no, text FROM pages WHERE doc_id = ? AND page_no IN ({ph})",
                [did, *plist],
            ).fetchall()
            page_cache[did] = {int(r["page_no"]): _norm_for_match(strip_indesign_slugs(str(r["text"] or ""))) for r in rows}

    out: list[dict[str, Any]] = []
    for b in norm_blocks:
        new_cites: list[dict[str, Any]] = []
        for c in b.get("citations") or []:
            did = c.get("doc_id") or default_doc_id
            if not did:
                new_cites.append({**c, "verified": False})
                continue
            pmap = page_cache.get(did, {})
            pno = int(c.get("page") or 1)
            excerpt = str(c.get("excerpt") or b.get("quote") or "").strip()

            verified = False
            matched_page = pno
            if excerpt and pno in pmap:
                if _excerpt_matches_page(excerpt, pmap[pno]):
                    verified = True
                else:
                    for delta in (-1, 1, -2, 2):
                        cand = pno + delta
                        if cand in pmap and _excerpt_matches_page(excerpt, pmap[cand]):
                            verified = True
                            matched_page = cand
                            break
            new_cites.append(
                {
                    "doc_id": did,
                    "book_title": c.get("book_title") or title_cache.get(did, ""),
                    "page": matched_page,
                    "excerpt": excerpt[:220],
                    "verified": verified,
                }
            )
        b["citations"] = new_cites
        out.append(b)
    return out


def detect_and_heal_plan_citations(
    db: Database,
    store: LectureStore,
    plan_id: str,
    auto_heal: bool = True,
) -> dict[str, Any]:
    """Detect citation drift after source PDF replacement and optionally auto-heal page numbers.

    Sets drift_status on lecture_plans to 'verified' | 'shifted' | 'missing'.
    """
    plan = store.get_plan(plan_id)
    if not plan:
        raise ValueError("강의안을 찾을 수 없습니다.")

    blocks = normalize_blocks(plan.get("blocks") or [])
    default_doc_id = str(plan.get("doc_id") or "")
    doc_ids = {default_doc_id} if default_doc_id else set()
    for b in blocks:
        for c in b.get("citations") or []:
            did = str(c.get("doc_id") or default_doc_id).strip()
            if did:
                doc_ids.add(did)

    # Load normalized page maps for involved docs
    doc_pages: dict[str, dict[int, str]] = {}
    doc_exists: dict[str, bool] = {}
    with db.connect() as conn:
        for did in doc_ids:
            doc = db.get_document(did)
            doc_exists[did] = doc is not None
            if doc is None:
                doc_pages[did] = {}
                continue
            rows = conn.execute(
                "SELECT page_no, text FROM pages WHERE doc_id = ? ORDER BY page_no ASC",
                (did,),
            ).fetchall()
            doc_pages[did] = {
                int(r["page_no"]): _norm_for_match(strip_indesign_slugs(str(r["text"] or "")))
                for r in rows
            }

    shifted: list[dict[str, Any]] = []
    missing: list[dict[str, Any]] = []
    healed_count = 0
    total_cites = 0

    for b in blocks:
        new_cites: list[dict[str, Any]] = []
        for c in b.get("citations") or []:
            total_cites += 1
            did = str(c.get("doc_id") or default_doc_id).strip()
            pno = max(1, int(c.get("page") or 1))
            excerpt = str(c.get("excerpt") or b.get("quote") or "").strip()

            if not did or not doc_exists.get(did):
                missing.append({"block_id": b["id"], "doc_id": did, "page": pno, "reason": "document_missing"})
                new_cites.append({**c, "verified": False})
                continue

            pmap = doc_pages.get(did, {})
            if not excerpt:
                if pno in pmap:
                    new_cites.append({**c, "verified": True})
                else:
                    missing.append({"block_id": b["id"], "doc_id": did, "page": pno, "reason": "page_out_of_range"})
                    new_cites.append({**c, "verified": False})
                continue

            if pno in pmap and _excerpt_matches_page(excerpt, pmap[pno]):
                new_cites.append({**c, "verified": True})
                continue

            # Search nearby pages first, then full document for shifted quote
            found_page: int | None = None
            candidate_pages = sorted(pmap.keys(), key=lambda kp: (abs(kp - pno), kp))
            for cand in candidate_pages:
                if _excerpt_matches_page(excerpt, pmap[cand]):
                    found_page = cand
                    break

            if found_page is not None:
                shifted.append({"block_id": b["id"], "doc_id": did, "old_page": pno, "new_page": found_page})
                if auto_heal:
                    new_cites.append({**c, "page": found_page, "verified": True})
                    healed_count += 1
                else:
                    new_cites.append({**c, "verified": False})
            else:
                missing.append({"block_id": b["id"], "doc_id": did, "page": pno, "reason": "excerpt_not_found"})
                new_cites.append({**c, "verified": False})
        b["citations"] = new_cites

    if missing:
        drift_status = "missing"
    elif shifted and not auto_heal:
        drift_status = "shifted"
    else:
        drift_status = "verified"

    updates: dict[str, Any] = {"drift_status": drift_status}
    if healed_count > 0:
        updates["blocks"] = blocks
        updates.update(derive_aux_from_blocks({**plan, "blocks": blocks}))
    updated_plan = store.update_plan(plan_id, updates)
    return {
        "plan": updated_plan,
        "drift_status": drift_status,
        "total_citations": total_cites,
        "healed_count": healed_count,
        "shifted_citations": shifted,
        "missing_citations": missing,
    }


def build_kakao_notice_v2(plan: dict[str, Any]) -> dict[str, str]:
    """Generate clean KakaoTalk pre/post notices strictly from non-private blocks (zero hymn bloat)."""
    safe_blocks = strip_private_blocks(plan.get("blocks") or [])
    title = str(plan.get("title") or "강의 안내").strip()
    dur = int(plan.get("duration_minutes") or 50)
    mode_lbl = LECTURE_MODE_BY_ID.get(str(plan.get("lecture_mode") or ""), {}).get("label", "강의")

    thesis = next((b for b in safe_blocks if b["type"] == "thesis"), None)
    scripture = next((b for b in safe_blocks if b["type"] == "scripture"), None)
    app_blk = next((b for b in safe_blocks if b["type"] == "application"), None)
    disc_blk = next((b for b in safe_blocks if b["type"] == "discussion"), None)

    summary_line = (thesis["body"].splitlines()[0] if thesis and thesis.get("body") else f"'{title}'의 핵심 내용을 함께 나눕니다.")[:120]
    verse_line = (scripture["title"] if scripture else "") or ""
    action_lines = [ln.strip() for ln in (app_blk["body"] if app_blk else "").splitlines() if ln.strip()][:3]
    action_str = "\n".join(f"• {ln.lstrip('•☐- ')}" for ln in action_lines) or "• 오늘 배운 핵심 진리를 이번 주 삶의 한 자리에서 실천해 봅시다."
    q_line = (disc_blk["body"].splitlines()[0][:100] if disc_blk and disc_blk.get("body") else "오늘 강의에서 가장 마음에 와닿은 한 문장을 나눠 주세요.")

    pre_notice = polish_korean_prose(
        f"[{title} · 예습 안내]\n"
        f"• 진행: {mode_lbl} ({dur}분)\n"
        + (f"• 본문: {verse_line}\n" if verse_line else "")
        + f"• 핵심 주제: {summary_line}\n"
        "• 준비: 교재 해당 범위를 한 번 읽어 오시면 나눔이 깊어집니다.",
        kind="kakao",
    )
    post_review = polish_korean_prose(
        f"[{title} · 복습 및 실천]\n"
        f"• 핵심 정리: {summary_line}\n"
        f"• 이번 주 실천:\n{action_str}\n"
        f"• 나눔 질문: {q_line}",
        kind="kakao",
    )
    return {"pre_notice": pre_notice, "post_review": post_review}


def derive_aux_from_blocks(plan: dict[str, Any]) -> dict[str, Any]:
    """Derive clean worksheet, summary_3lines, kakao_cards, and infographic strictly from non-private blocks."""
    safe_blocks = strip_private_blocks(plan.get("blocks") or [])
    for sb in safe_blocks:
        for k in ("title", "body", "quote"):
            if "[비공개]" in str(sb.get(k) or ""):
                sb[k] = re.sub(r"\[비공개\][^\n]*", "", str(sb.get(k) or "")).strip()
    title = str(plan.get("title") or "강의안")
    quotes_pool = [b for b in safe_blocks if b.get("quote") or b["type"] in ("quote", "thesis")]
    keywords = extract_keywords_offline(" ".join(f"{b.get('title','')} {b.get('body','')} {b.get('quote','')}" for b in safe_blocks), top_k=10)

    summary_3 = [
        re.sub(r"\s+", " ", (b.get("title") or b.get("body") or "")).strip()[:110]
        for b in safe_blocks[:3]
        if (b.get("title") or b.get("body"))
    ]

    ws_items: list[dict[str, Any]] = []
    for idx, b in enumerate(quotes_pool[:6], start=1):
        src = (b.get("quote") or b.get("body") or "").strip()
        src = re.sub(r"\s+", " ", src).splitlines()[0][:150] if src else ""
        if len(src) < 12:
            continue
        kw = keywords[(idx - 1) % len(keywords)] if keywords else ""
        prompt_blank, ans = _make_blank_sentence(src, kw)
        page_ref = (b["citations"][0]["page"] if b.get("citations") else int(plan.get("page_start") or 1))
        ws_items.append(
            {
                "no": len(ws_items) + 1,
                "prompt_with_blank": prompt_blank,
                "answer": ans,
                "page_ref": page_ref,
                "source_basis": "book_quote" if b.get("quote") else "lecture_block",
            }
        )
        if len(ws_items) >= 5:
            break

    reflections = [
        re.sub(r"\s+", " ", b.get("body") or b.get("title") or "").strip()[:180]
        for b in safe_blocks
        if b["type"] == "discussion" and (b.get("body") or b.get("title"))
    ][:4]
    if not reflections:
        reflections = [
            f"오늘 '{title}' 내용 중 내 마음에 가장 깊이 와닿은 문장은 무엇인가요?",
            "이번 주 가정·일터·공동체에서 실천할 구체적인 순종 1가지를 적어 봅시다.",
        ]

    app_blocks = [b for b in safe_blocks if b["type"] == "application"]
    actions = []
    for b in app_blocks:
        for ln in (b.get("body") or "").splitlines():
            clean = ln.strip().lstrip("•☐- ")
            if len(clean) >= 4:
                actions.append(clean[:140])
    if not actions:
        actions = ["오늘 강의에서 밑줄 친 핵심 문장을 하루 한 번 다시 묵상하기", "작은 순종 한 가지를 주중에 실천하고 기록하기"]

    scripture_blk = next((b for b in safe_blocks if b["type"] == "scripture"), None)
    key_verse = (scripture_blk.get("quote") or scripture_blk.get("title") or "") if scripture_blk else ""

    nodes = [
        {
            "step": f"0{i + 1}",
            "title": (b.get("title") or f"핵심 {i + 1}")[:40],
            "body": re.sub(r"\s+", " ", (b.get("body") or b.get("quote") or "")).strip()[:120],
            "badge": f"p.{b['citations'][0]['page']}" if b.get("citations") else f"{b.get('minutes', 0)}분",
        }
        for i, b in enumerate(safe_blocks[:4])
    ]

    existing_ig = plan.get("infographic") or {}
    existing_illust = str(existing_ig.get("illustration_data_uri") or "").strip()
    next_ig: dict[str, Any] = {
        "template": str(existing_ig.get("template") or "academy_quadrant"),
        "headline": title,
        "subhead": str(plan.get("subtitle") or plan.get("doc_title") or ""),
        "key_verse": key_verse,
        "author_core": summary_3[0] if summary_3 else title,
        "nodes": nodes,
        "takeaways": summary_3[:4],
        "weekly_action": actions[:4],
    }
    if existing_illust:
        next_ig["illustration_data_uri"] = existing_illust

    return {
        "core_summary_3lines": summary_3,
        "worksheet": {
            "title": f"{title} — 수강생 핵심 학습지",
            "instructions": "강의를 들으며 빈칸을 채우고, 소그룹 나눔과 한 주간 실천을 기록해 보세요.",
            "items": ws_items,
            "reflection_questions": reflections,
        },
        "homework": {
            "theme": "한 주간 생활 적용",
            "memory_verse": key_verse,
            "daily_missions": actions[:5],
            "next_week_share_prompt": "지난 한 주 실천하며 경험한 변화나 기도제목을 짧게 나눠 주세요.",
        },
        "infographic": next_ig,
        "kakao_cards": build_kakao_notice_v2({**plan, "blocks": safe_blocks}),
    }


def _build_offline_skeleton_blocks(
    doc: dict[str, Any],
    chapter_title: str,
    target_pages: list[dict[str, Any]],
    cross_hits: list[dict[str, Any]],
    duration_minutes: int,
    lecture_mode: str,
) -> list[dict[str, Any]]:
    """Honest offline fallback: build editable skeleton strictly from real book quotes & scriptures."""
    p_s = int(target_pages[0]["page_no"]) if target_pages else 1
    p_e = int(target_pages[-1]["page_no"]) if target_pages else p_s
    full_text = "\n".join(p["text"] for p in target_pages)
    scriptures = extract_scriptures(full_text, limit=8)
    quotes = extract_salient_quotes(target_pages, max_quotes=4)
    keywords = extract_keywords_offline(full_text, top_k=6)

    blocks: list[dict[str, Any]] = []
    blocks.append(
        {
            "id": f"blk_{uuid.uuid4().hex[:10]}",
            "type": "thesis",
            "order": len(blocks),
            "title": f"단원 개요 · {chapter_title}",
            "body": (
                f"본 단원은 {doc['title']} (p.{p_s}~{p_e}) 원문을 근거로 핵심 개념을 단계별로 다룹니다.\n"
                f"주요 키워드: {', '.join(keywords[:5]) or '본문 주제'}\n"
                "원문 인용과 근거 페이지를 확인하며 논지의 흐름을 따라가십시오."
            ),
            "quote": "",
            "minutes": max(5, duration_minutes // 5),
            "citations": [{"doc_id": doc["id"], "book_title": doc["title"], "page": p_s, "excerpt": "", "verified": True}],
            "origin": "book_quote",
            "locked_by_human": False,
            "private": False,
        }
    )

    if scriptures:
        blocks.append(
            {
                "id": f"blk_{uuid.uuid4().hex[:10]}",
                "type": "scripture",
                "order": len(blocks),
                "title": f"핵심 성경구절 · {', '.join(scriptures[:3])}",
                "body": f"이 단원에서 언급된 성경구절: {', '.join(scriptures)}\n(교재에 전문이 실리지 않은 구절은 필요 시 원문을 직접 붙여넣어 주세요.)",
                "quote": "",
                "minutes": 5,
                "citations": [{"doc_id": doc["id"], "book_title": doc["title"], "page": p_s, "excerpt": "", "verified": True}],
                "origin": "book_quote",
                "locked_by_human": False,
                "private": False,
            }
        )

    for idx, q in enumerate(quotes[:3], start=1):
        blocks.append(
            {
                "id": f"blk_{uuid.uuid4().hex[:10]}",
                "type": "quote",
                "order": len(blocks),
                "title": f"원문 핵심 발췌 {idx} ({doc['title']} p.{q['page']})",
                "body": f"원문 p.{q['page']}의 핵심 문장입니다. 앞뒤 문맥을 대조하며 저자의 주장을 확인하고, 현장 적용 사례와 연결해 설명하십시오.",
                "quote": q["quote"],
                "minutes": max(6, duration_minutes // 5),
                "citations": [{"doc_id": doc["id"], "book_title": doc["title"], "page": int(q["page"]), "excerpt": q["quote"][:220], "verified": True}],
                "origin": "book_quote",
                "locked_by_human": False,
                "private": False,
            }
        )

    for hit in cross_hits[:2]:
        blocks.append(
            {
                "id": f"blk_{uuid.uuid4().hex[:10]}",
                "type": "quote",
                "order": len(blocks),
                "title": f"연결 교재 참고 · {hit['book_title']} (p.{hit['page']})",
                "body": "다중 교재 교차 검색으로 자동 연결된 참고 근거입니다.",
                "quote": hit["snippet"],
                "minutes": 4,
                "citations": [{"doc_id": hit["doc_id"], "book_title": hit["book_title"], "page": hit["page"], "excerpt": hit["snippet"][:200], "verified": True}],
                "origin": "book_quote",
                "locked_by_human": False,
                "private": False,
            }
        )

    if lecture_mode in ("discipleship", "freeform"):
        blocks.append(
            {
                "id": f"blk_{uuid.uuid4().hex[:10]}",
                "type": "discussion",
                "order": len(blocks),
                "title": "소그룹 나눔 질문",
                "body": f"Q1. 오늘 읽은 '{chapter_title}' 원문 중 가장 마음에 걸리거나 와닿은 문장은 무엇입니까?\nQ2. 이번 주 일상에서 적용할 수 있는 작은 변화는 무엇일까요?",
                "quote": "",
                "minutes": 8,
                "citations": [],
                "origin": "book_quote",
                "locked_by_human": False,
                "private": False,
            }
        )

    blocks.append(
        {
            "id": f"blk_{uuid.uuid4().hex[:10]}",
            "type": "application",
            "order": len(blocks),
            "title": "한 주간 실천 · 결단",
            "body": "☐ 오늘 발췌한 핵심 문장 하루 1회 묵상하기\n☐ 이번 주 결단한 작은 순종 1가지 실천하기",
            "quote": "",
            "minutes": 5,
            "citations": [],
            "origin": "book_quote",
            "locked_by_human": False,
            "private": False,
        }
    )
    return normalize_blocks(blocks)


async def generate_lecture_plan(
    db: Database,
    store: LectureStore,
    doc_id: str,
    chapter_index: int | None = None,
    page_start: int | None = None,
    page_end: int | None = None,
    prep_mode: str = "fast_draft",
    lecture_mode: str = "expository",
    density: str = "pulpit_spoken",
    generation_mode: str | None = None,
    bound_doc_ids: list[str] | None = None,
    audience_preset: str = "discipleship",
    duration_minutes: int = 50,
    custom_focus: str = "",
    course_id: str = "",
    week_no: int = 1,
    group_id: str = "",
    is_shared: bool = False,
    owner_id: str = "",
    owner_label: str = "교역자",
    use_ai: bool = True,
) -> dict[str, Any]:
    """Generate a v2 block-based lecture plan with 2-stage deep synthesis & multi-book grounding."""
    gen_mode = generation_mode or ("deep_write" if prep_mode == "deep" else "fast_draft")
    if lecture_mode not in LECTURE_MODE_BY_ID:
        lecture_mode = "expository"
    if density not in DENSITY_BY_ID:
        density = "pulpit_spoken"

    doc, pages = _get_doc_pages(db, doc_id)
    blueprint = store.get_blueprint_by_doc(doc_id)
    if needs_v2_reparse(blueprint):
        blueprint = store.upsert_blueprint(extract_book_structure_offline(db, doc_id))

    chapters = (blueprint or {}).get("chapters") or []
    selected_ch = next((c for c in chapters if chapter_index is not None and int(c.get("index") or 0) == int(chapter_index)), None)
    if selected_ch:
        p_s = int(page_start or selected_ch["page_start"])
        p_e = int(page_end or selected_ch["page_end"])
        ch_title = str(selected_ch["title"])
    else:
        p_s = max(1, int(page_start or 1))
        p_e = max(p_s, int(page_end or min(len(pages), p_s + 20)))
        ch_title = f"p.{p_s}~{p_e} 집중 강의"

    page_map = {p["page_no"]: p for p in pages}
    target_pages = [page_map[p] for p in range(p_s, p_e + 1) if p in page_map]
    if not target_pages:
        target_pages = pages[: min(12, len(pages))]

    # Normalize bound_docs (primary first)
    all_bound_ids = list(dict.fromkeys([doc_id, *(bound_doc_ids or [])]))
    bound_docs: list[dict[str, str]] = []
    for bid in all_bound_ids:
        bd = db.get_document(bid)
        if bd:
            bound_docs.append({"doc_id": bid, "title": str(bd.get("title") or bid)})

    # Automatic cross-book retrieval (top 3 for fast_draft, top 5 for deep_write) from secondary books
    secondary_ids = [b["doc_id"] for b in bound_docs if b["doc_id"] != doc_id]
    cross_query = f"{ch_title} {' '.join(extract_keywords_offline(' '.join(p['text'] for p in target_pages[:6]), top_k=4))}"
    cross_hits = cross_search_books(
        db,
        secondary_ids,
        cross_query,
        top_k=(5 if gen_mode == "deep_write" else 3),
        exclude_doc_range=(doc_id, p_s, p_e),
    ) if secondary_ids else []

    # Previous week recap context for series courses
    prev_week_note = ""
    if course_id and int(week_no) > 1:
        course = store.get_course(course_id)
        if course:
            prev_wk = next((w for w in course.get("curriculum") or [] if int(w.get("week_no") or 0) == int(week_no) - 1), None)
            if prev_wk and prev_wk.get("plan_id"):
                prev_plan = store.get_plan(str(prev_wk["plan_id"]))
                if prev_plan:
                    p_sum = " / ".join((prev_plan.get("core_summary_3lines") or [])[:2])
                    prev_week_note = f"- 직전 {int(week_no) - 1}주차({prev_plan.get('title', '')}) 핵심 요약: {p_sum}\n"

    # Build honest offline skeleton first (always guaranteed)
    blocks = _build_offline_skeleton_blocks(doc, ch_title, target_pages, cross_hits, duration_minutes, lecture_mode)
    ai_engine = "offline"
    title_out = f"{doc['title']} — {ch_title}"
    subtitle_out = f"{LECTURE_MODE_BY_ID[lecture_mode]['label']} · {DENSITY_BY_ID[density]['label']} · p.{p_s}~{p_e}"
    intent_out = str((blueprint or {}).get("author_intent") or "")

    if use_ai:
        mode_info = LECTURE_MODE_BY_ID[lecture_mode]
        dens_info = DENSITY_BY_ID[density]
        aud = AUDIENCE_BY_ID.get(audience_preset, AUDIENCE_PRESETS[0])

        # Stage 1 (Map) for deep_write on long chapters (parallel Semaphore(3) + db.get_page_range)
        evidence_map_text = ""
        if gen_mode == "deep_write" and len(target_pages) > 14:
            chunk_size = 18
            chunks: list[list[dict[str, Any]]] = [
                target_pages[i : i + chunk_size] for i in range(0, len(target_pages), chunk_size)
            ]
            sem = asyncio.Semaphore(3)

            async def _map_chunk(chunk: list[dict[str, Any]]) -> tuple[int, str, str]:
                c_ps, c_pe = chunk[0]["page_no"], chunk[-1]["page_no"]
                # Read fresh range via db.get_page_range when available
                try:
                    fresh = await asyncio.to_thread(db.get_page_range, doc_id, c_ps, c_pe)
                    use_chunk = fresh if fresh else chunk
                except Exception:
                    use_chunk = chunk
                packed = _pack_pages_text(_sample_pages_evenly(use_chunk, 12), max_chars=13000)
                m_prompt = f"""당신은 신학·목회 도서 정독 연구위원입니다.
아래 원문 구간(p.{c_ps}~{c_pe})의 실제 논지 전개, 비유/예화, 실제 수록된 성경구절, 대표 인용구(정확한 쪽수)만 JSON으로 추출하세요.
[도서명] {doc['title']}
{packed}
[출력 JSON]
{{"flow": "구간 논지 전개 3문장", "metaphors": ["책 속 비유/사례"], "quotes": [{{"quote": "실제 원문 문장", "page": {c_ps}}}], "scriptures": ["장:절"]}}"""
                async with sem:
                    m_obj, m_eng = await run_ai_json_task(db, m_prompt, timeout_sec=90)
                if not m_obj:
                    return c_ps, "", ""
                qs = " / ".join(
                    f"[p.{q.get('page')}] {q.get('quote')}"
                    for q in (m_obj.get("quotes") or [])[:3]
                    if isinstance(q, dict)
                )
                txt = (
                    f"▶ p.{c_ps}~{c_pe} 논지: {m_obj.get('flow', '')}\n"
                    f"  비유: {', '.join(str(x) for x in (m_obj.get('metaphors') or [])[:3])}\n"
                    f"  근거 인용: {qs}"
                )
                return c_ps, txt, m_eng

            mapped = await asyncio.gather(*(_map_chunk(ch) for ch in chunks))
            map_summaries: list[str] = []
            for _, m_txt, m_eng in sorted(mapped, key=lambda x: x[0]):
                if m_txt:
                    map_summaries.append(m_txt)
                    if m_eng:
                        ai_engine = m_eng
            if map_summaries:
                evidence_map_text = "\n\n".join(map_summaries)

        source_context = (
            evidence_map_text
            if evidence_map_text
            else _pack_pages_text(_sample_pages_evenly(target_pages, 16), max_chars=18000)
        )
        cross_context = "\n".join(
            f"- [{h['book_title']} p.{h['page']}] {h['snippet']}" for h in cross_hits
        ) or "(연결된 보조 교재 추가 근거 없음)"

        synth_prompt = f"""당신은 한국 교회 최고 수준의 목회·양육 강의 집필가입니다.
오직 **강의 본문 블록의 깊이와 원문 충실도(원문 80% + 교수법 보강 20%)**에만 집중하여 순수 JSON으로 출력하세요.
학습지·인포그래픽·찬양 등은 절대 포함하지 마세요.

[절대 원칙]
1. 모든 `quote`와 `citations[].page`는 반드시 아래 원문의 실제 문장과 실제 쪽수에서만 가져오세요.
2. 교재에 장·절 번호만 언급된 성경구절은 번역본 전문을 기억으로 지어내지 말고, `scripture` 블록에 `[장:절]`과 문맥 해설만 적으세요.
3. 인터넷 상투어("마음이 따뜻해집니다", "함께 힘내봅시다" 등)를 금지하고 저자 고유의 논증·비유·대조를 살리세요.
4. 블록 `type`은 `thesis`, `quote`, `scripture`, `discussion`, `illustration`, `application` 6종만 사용하세요(강사 메모는 비워 둠).

{ANTI_AI_STYLE_CHARTER}

[강의 설정]
- 주 교재: {doc['title']} · 단원: {ch_title} (p.{p_s}~{p_e})
- 강의 유형: {mode_info['label']} ({mode_info['desc']})
- 출력 밀도: {dens_info['label']} ({dens_info['desc']})
- 대상 청중: {aud['label']} ({aud['tone']})
- 총 시간: {duration_minutes}분
- 강사 추가 요청: {custom_focus or '(없음)'}
{prev_week_note}

[주 교재 원문 / 정독 근거 지도]
{source_context}

[연결 보조 교재 교차 근거 (상위 {len(cross_hits)}건)]
{cross_context}

[출력 JSON — 순수 JSON 객체만]
{{
  "title": "명확하고 깊이 있는 강의 제목",
  "subtitle": "핵심 메시지 1줄 부제",
  "author_intent_note": "이 단원에서 저자가 말하려는 핵심 의도와 논지 흐름 (2~3문장)",
  "blocks": [
    {{
      "type": "thesis",
      "title": "단락 제목",
      "body": "선택된 출력 밀도에 맞춘 깊이 있는 본문",
      "quote": "실제 원문 핵심 인용 (선택)",
      "minutes": 10,
      "citations": [{{"book_title": "{doc['title']}", "page": {p_s}, "excerpt": "인용 문장 핵심"}}]
    }}
  ]
}}"""
        ai_obj, eng = await run_ai_json_task(db, synth_prompt, timeout_sec=140)
        if ai_obj and isinstance(ai_obj.get("blocks"), list) and ai_obj["blocks"]:
            ai_engine = eng
            title_out = str(ai_obj.get("title") or title_out).strip()
            subtitle_out = str(ai_obj.get("subtitle") or subtitle_out).strip()
            intent_out = str(ai_obj.get("author_intent_note") or intent_out).strip()
            title_to_id = {b["title"]: b["doc_id"] for b in bound_docs}
            raw_ai_blocks = []
            for idx, b in enumerate(ai_obj["blocks"][:14]):
                if not isinstance(b, dict):
                    continue
                btype = str(b.get("type") or "thesis")
                if btype not in BLOCK_TYPES or btype == "private_note":
                    btype = "thesis"
                cites = []
                for c in (b.get("citations") or []):
                    if isinstance(c, dict):
                        bt = str(c.get("book_title") or doc["title"])
                        cites.append(
                            {
                                "doc_id": title_to_id.get(bt, doc_id),
                                "book_title": bt,
                                "page": int(c.get("page") or p_s),
                                "excerpt": str(c.get("excerpt") or b.get("quote") or ""),
                                "verified": False,
                            }
                        )
                raw_ai_blocks.append(
                    {
                        "id": f"blk_{uuid.uuid4().hex[:10]}",
                        "type": btype,
                        "order": idx,
                        "title": str(b.get("title") or f"단락 {idx + 1}"),
                        "body": str(b.get("body") or ""),
                        "quote": str(b.get("quote") or ""),
                        "minutes": max(0, int(b.get("minutes") or 6)),
                        "citations": cites,
                        "origin": "ai_draft",
                        "locked_by_human": False,
                        "private": False,
                    }
                )
            if raw_ai_blocks:
                blocks = verify_block_citations(db, raw_ai_blocks, [b["doc_id"] for b in bound_docs], default_doc_id=doc_id)

    plan_draft: dict[str, Any] = {
        "course_id": course_id,
        "week_no": week_no,
        "doc_id": doc["id"],
        "doc_title": doc["title"],
        "bound_docs": bound_docs,
        "title": title_out,
        "subtitle": subtitle_out,
        "prep_mode": gen_mode,
        "lecture_mode": lecture_mode,
        "density": density,
        "audience_preset": audience_preset,
        "duration_minutes": duration_minutes,
        "page_start": p_s,
        "page_end": p_e,
        "chapter_title": ch_title,
        "author_intent_note": intent_out,
        "blocks": blocks,
        "hymns": [],
        "status": "draft",
        "group_id": group_id,
        "is_shared": is_shared,
        "owner_id": owner_id,
        "owner_label": owner_label,
        "ai_engine": ai_engine,
    }
    refined_blocks, quality_report = await recursive_refine_lecture_blocks(
        db,
        plan_draft,
        target_score=95.0,
        max_rounds=2,
        use_ai=use_ai,
    )
    plan_draft["blocks"] = refined_blocks
    plan_draft["quality_report"] = quality_report
    aux = derive_aux_from_blocks(plan_draft)
    plan_draft.update(aux)
    return store.create_plan(plan_draft)


async def refine_lecture_block(
    db: Database,
    plan: dict[str, Any],
    block_id: str,
    action: str = "custom",  # deepen_source | pulpit_tone | add_questions | condense | custom
    instruction: str = "",
    page_start: int | None = None,
    page_end: int | None = None,
    use_ai: bool = True,
) -> dict[str, Any]:
    """Return a non-destructive AI refinement diff for a single block (replace / append / cancel)."""
    blocks = normalize_blocks(plan.get("blocks") or [])
    blk = next((b for b in blocks if b["id"] == block_id), None)
    if not blk:
        raise ValueError("선택한 블록을 찾을 수 없습니다.")

    doc_id = str(plan.get("doc_id") or "")
    doc_title = str(plan.get("doc_title") or "")
    p_s = int(page_start or (blk["citations"][0]["page"] if blk.get("citations") else plan.get("page_start") or 1))
    p_e = int(page_end or min(p_s + 6, int(plan.get("page_end") or p_s + 4)))

    excerpt = ""
    target_doc_pages: list[dict[str, Any]] = []
    if doc_id:
        try:
            target_doc_pages = await asyncio.to_thread(db.get_page_range, doc_id, p_s, p_e)
            excerpt = _pack_pages_text(target_doc_pages[:8], max_chars=7000)
        except Exception:
            pass

    action_labels = {
        "deepen_source": "원문 근거 보강",
        "pulpit_tone": "구어체 강단 톤",
        "add_questions": "토의 질문 2개 추가",
        "condense": "간결하게 압축",
        "custom": instruction.strip() or "내용 다듬기",
    }
    goal = action_labels.get(action, instruction.strip() or "내용 다듬기")
    orig_body = blk["body"]
    orig_title = blk["title"]
    orig_quote = blk.get("quote", "")

    if use_ai:
        prompt = f"""당신은 강의 공동 집필 편집자입니다. 아래 **단 1개의 블록**만 요청에 맞게 다듬어 순수 JSON으로 제안하세요.
원문 인용이 필요하면 반드시 아래 발췌문의 실제 문장과 [p.XX] 쪽수만 사용하세요.

{ANTI_AI_STYLE_CHARTER}

[요청 작업] {goal}
[강의 밀도] {DENSITY_BY_ID.get(str(plan.get('density')), DENSITY_MODES[1])['label']}
[현재 블록 제목] {orig_title}
[현재 블록 본문]
{orig_body}

[참조 원문 ({doc_title} p.{p_s}~{p_e})]
{excerpt}

[출력 JSON — 순수 JSON만]
{{
  "title": "다듬은 제목",
  "body": "다듬은 본문",
  "quote": "추가/유지할 실제 원문 인용구 (없으면 빈 문자열)",
  "page": {p_s},
  "summary": "변경 핵심 1줄 요약"
}}"""
        ai_obj, eng = await run_ai_json_task(db, prompt, timeout_sec=75)
        if ai_obj and ai_obj.get("body"):
            cites = list(blk.get("citations") or [])
            if ai_obj.get("quote") and doc_id:
                cites.append(
                    {
                        "doc_id": doc_id,
                        "book_title": doc_title,
                        "page": int(ai_obj.get("page") or p_s),
                        "excerpt": str(ai_obj["quote"])[:200],
                        "verified": False,
                    }
                )
            verified_tmp = verify_block_citations(
                db, [{**blk, "citations": cites, "quote": str(ai_obj.get("quote") or orig_quote)}],
                [b["doc_id"] for b in (plan.get("bound_docs") or []) if b.get("doc_id")],
                default_doc_id=doc_id,
            )[0]
            return {
                "block_id": block_id,
                "action": action,
                "original_title": orig_title,
                "original_body": orig_body,
                "proposed_title": str(ai_obj.get("title") or orig_title),
                "proposed_body": polish_korean_prose(str(ai_obj.get("body") or orig_body), kind="lecture"),
                "proposed_quote": str(ai_obj.get("quote") or orig_quote),
                "proposed_citations": verified_tmp["citations"],
                "summary": str(ai_obj.get("summary") or f"'{goal}' 제안이 준비되었습니다."),
                "ai_engine": eng,
            }

    # Deterministic offline suggestion (honest, never hallucinates fake quotes)
    if action == "add_questions":
        new_body = (
            orig_body.rstrip()
            + f"\n\nQ1. 오늘 본문({doc_title} p.{p_s}~{p_e})에서 내 현실과 가장 맞닿은 지점은 무엇입니까?\n"
            "Q2. 이번 주 내가 실천할 구체적인 순종 1가지는 무엇입니까?"
        )
        new_quote = orig_quote
    elif action == "condense":
        first_sent = re.split(r"(?<=[.?!다요])\s+", re.sub(r"\s+", " ", orig_body).strip())[0]
        new_body = f"• 핵심 요점: {first_sent[:140]}"
        new_quote = orig_quote
    elif action == "pulpit_tone":
        clean_lines = [ln.lstrip("•- ").strip() for ln in orig_body.splitlines() if ln.strip()]
        new_body = "여러분, 함께 생각해 보시기 바랍니다. " + " ".join(clean_lines)
        new_quote = orig_quote
    elif action == "deepen_source" and target_doc_pages:
        qs = extract_salient_quotes(target_doc_pages, max_quotes=1)
        new_quote = qs[0]["quote"] if qs else orig_quote
        pg = qs[0]["page"] if qs else p_s
        new_body = orig_body.rstrip() + f"\n\n[{doc_title} p.{pg} 원문 보강] 위 발췌 문장이 보여주는 핵심 강조점을 본문 흐름에 연결해 설명하세요."
    else:
        new_body = orig_body.rstrip() + (f"\n\n[요청 메모 반영: {goal}]" if goal else "")
        new_quote = orig_quote

    return {
        "block_id": block_id,
        "action": action,
        "original_title": orig_title,
        "original_body": orig_body,
        "proposed_title": orig_title,
        "proposed_body": polish_korean_prose(new_body, kind="lecture"),
        "proposed_quote": new_quote,
        "proposed_citations": blk.get("citations") or [],
        "summary": f"오프라인 원문 기반 '{goal}' 제안입니다. [교체] 또는 [아래에 덧붙이기]를 선택하세요.",
        "ai_engine": "offline",
    }


async def transform_plan_density(
    db: Database,
    store: LectureStore,
    plan_id: str,
    target_density: str,
    include_locked: bool = False,
    use_ai: bool = True,
) -> dict[str, Any]:
    """Safely convert plan density while auto-snapshotting and protecting locked_by_human & private_note blocks."""
    plan = store.get_plan(plan_id)
    if not plan:
        raise ValueError("강의안을 찾을 수 없습니다.")
    if target_density not in DENSITY_BY_ID:
        raise ValueError("지원하지 않는 밀도 모드입니다.")

    # Always snapshot before density transform
    snap = store.create_snapshot(
        plan_id,
        label=f"밀도 전환 전 자동 백업 ({DENSITY_BY_ID.get(plan.get('density',''), {}).get('label', '')})",
        trigger_kind="pre_density_transform",
    )
    blocks = normalize_blocks(plan.get("blocks") or [])
    new_blocks: list[dict[str, Any]] = list(blocks)
    protected_count = 0
    changed_count = 0
    pending_jobs: list[tuple[int, dict[str, Any], str]] = []

    for idx, b in enumerate(blocks):
        if b["type"] == "private_note" or b.get("private"):
            protected_count += 1
            continue
        if b.get("locked_by_human") and not include_locked:
            protected_count += 1
            continue
        action = "condense" if target_density == "outline" else ("add_questions" if target_density == "group_leader" else "pulpit_tone")
        pending_jobs.append((idx, b, action))

    if pending_jobs:
        sem = asyncio.Semaphore(3)
        plan_ctx = {**plan, "density": target_density}

        async def _transform_one(i: int, blk: dict[str, Any], act: str) -> tuple[int, dict[str, Any]]:
            async with sem:
                diff = await refine_lecture_block(db, plan_ctx, blk["id"], action=act, use_ai=use_ai)
            updated_b = dict(blk)
            updated_b["body"] = polish_korean_prose(diff["proposed_body"], kind="lecture")
            updated_b["title"] = diff["proposed_title"]
            return i, updated_b

        results = await asyncio.gather(*(_transform_one(i, b, a) for i, b, a in pending_jobs))
        for i, updated_b in results:
            new_blocks[i] = updated_b
            changed_count += 1

    updated_plan = store.update_plan(
        plan_id,
        {
            "density": target_density,
            "blocks": new_blocks,
            "bump_version": True,
            **derive_aux_from_blocks({**plan, "blocks": new_blocks}),
        },
    )
    return {
        "plan": updated_plan,
        "snapshot": snap,
        "protected_count": protected_count,
        "changed_count": changed_count,
    }


async def generate_series_curriculum(
    db: Database,
    store: LectureStore,
    doc_id: str = "",
    doc_ids: list[str] | None = None,
    title: str = "",
    total_weeks: int = 8,
    lecture_mode: str = "discipleship",
    audience_preset: str = "discipleship",
    duration_minutes: int = 60,
    start_date: str = "",
    group_id: str = "",
    is_shared: bool = False,
    owner_id: str = "",
    owner_label: str = "교역자",
    use_ai: bool = True,
) -> dict[str, Any]:
    """Build a multi-book N-week series curriculum with optional +7 day scheduling."""
    ids = list(dict.fromkeys([x for x in [*(doc_ids or []), doc_id] if str(x).strip()]))
    if not ids:
        raise ValueError("최소 1권의 교재를 선택하세요.")

    bound_docs: list[dict[str, str]] = []
    combined_chapters: list[dict[str, Any]] = []
    for did in ids:
        doc = db.get_document(did)
        if not doc:
            continue
        bound_docs.append({"doc_id": did, "title": str(doc["title"])})
        bp = store.get_blueprint_by_doc(did)
        if needs_v2_reparse(bp):
            bp = store.upsert_blueprint(extract_book_structure_offline(db, did))
        for ch in (bp or {}).get("chapters") or []:
            combined_chapters.append(
                {
                    "doc_id": did,
                    "book_title": str(doc["title"]),
                    "chapter_index": int(ch.get("index") or 1),
                    "title": str(ch.get("title") or ""),
                    "page_start": int(ch.get("page_start") or 1),
                    "page_end": int(ch.get("page_end") or 1),
                    "summary": str(ch.get("summary") or ""),
                }
            )

    if not bound_docs:
        raise ValueError("유효한 교재를 찾을 수 없습니다.")

    weeks = max(1, min(52, int(total_weeks or len(combined_chapters) or 8)))
    start_dt: datetime | None = None
    if start_date:
        try:
            start_dt = datetime.strptime(start_date[:10], "%Y-%m-%d")
        except ValueError:
            start_dt = None

    curriculum: list[dict[str, Any]] = []
    if combined_chapters:
        n_ch = len(combined_chapters)
        for w in range(weeks):
            i_start = int(math.floor(w * n_ch / weeks))
            i_end = max(i_start + 1, int(math.floor((w + 1) * n_ch / weeks)))
            chunk = combined_chapters[i_start : min(n_ch, i_end)] or [combined_chapters[min(w, n_ch - 1)]]
            first = chunk[0]
            sched = (start_dt + timedelta(days=7 * w)).strftime("%Y-%m-%d") if start_dt else ""
            curriculum.append(
                {
                    "week_no": w + 1,
                    "title": f"{w + 1}주차: {first['title']}" + (f" 외 {len(chunk) - 1}단원" if len(chunk) > 1 else ""),
                    "status": "unwritten",
                    "scheduled_date": sched,
                    "chapter_refs": [
                        {
                            "doc_id": c["doc_id"],
                            "book_title": c["book_title"],
                            "chapter_index": c["chapter_index"],
                            "title": c["title"],
                            "page_start": c["page_start"],
                            "page_end": c["page_end"],
                        }
                        for c in chunk
                    ],
                    "page_start": first["page_start"],
                    "page_end": chunk[-1]["page_end"],
                    "core_goal": first.get("summary", "")[:140],
                    "prev_recap": "첫 모임: 참여 기대와 기도제목을 나눕니다." if w == 0 else f"{w}주차 실천 과제 나눔",
                    "next_preview": "수료 및 적용 계획 축복" if w == weeks - 1 else f"다음 {w + 2}주차 예습 안내",
                    "plan_id": "",
                }
            )

    primary_doc = bound_docs[0]
    course_title = title.strip() or (
        f"{primary_doc['title']} 외 {len(bound_docs) - 1}권 · {weeks}주 과정"
        if len(bound_docs) > 1
        else f"{primary_doc['title']} {weeks}주 과정"
    )
    desc = f"{', '.join(b['title'] for b in bound_docs)} 기반 {weeks}주 시리즈 ({duration_minutes}분/회)"

    return store.create_course(
        {
            "title": course_title,
            "doc_id": primary_doc["doc_id"],
            "doc_title": primary_doc["title"],
            "bound_docs": bound_docs,
            "course_type": "series" if weeks > 1 else "single",
            "lecture_mode": lecture_mode if lecture_mode in LECTURE_MODE_BY_ID else "discipleship",
            "audience_preset": audience_preset,
            "total_weeks": weeks,
            "duration_minutes": duration_minutes,
            "start_date": start_date[:10] if start_dt else "",
            "description": desc,
            "curriculum": curriculum,
            "group_id": group_id,
            "is_shared": is_shared,
            "owner_id": owner_id,
            "owner_label": owner_label,
        }
    )
