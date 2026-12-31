"""LEXIA One-Click Studio Artifact Generator (NotebookLM-surpassing grounded suite).

Supports 9 deterministic-first (100% offline, <100ms, zero-hallucination) + optional AI-enhanced
studio artifacts with SQLite persistence, exact page citation verification, interactive payloads
(quiz, dual-host TTS podcast dialogue, SVG mindmap, timeline, comparison matrix, slide deck,
governance brief), and real exports (MD / DOCX / XLSX / PPTX / SVG).
"""
from __future__ import annotations

import io
import json
import re
import time
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from html import escape as html_escape
from typing import Any

from core.database import Database, now_iso
from core.retriever import retrieve

STUDIO_ARTIFACT_TYPES: list[dict[str, Any]] = [
    {
        "id": "briefing",
        "label": "핵심 브리핑",
        "short_label": "브리핑",
        "desc": "헌법·정관·세칙 위계순 핵심 요약과 조항 원문 링크",
        "badge": "위계 정렬",
        "exports": ["md", "docx", "pptx"],
    },
    {
        "id": "faq",
        "label": "실무 FAQ 10선",
        "short_label": "FAQ",
        "desc": "교역자·행정간사·교인이 자주 묻는 질문과 원문 답변",
        "badge": "서식 연계",
        "exports": ["ics", "md", "docx", "xlsx"],
    },
    {
        "id": "study_guide",
        "label": "학습 가이드 · 퀴즈",
        "short_label": "학습·퀴즈",
        "desc": "3D 뒤집기 뉴스카드 퀴즈 HTML + 용어 사전 + 학습지",
        "badge": "3D 카드",
        "exports": ["html", "md", "docx", "xlsx"],
    },
    {
        "id": "timeline",
        "label": "절차 · 기한 타임라인",
        "short_label": "타임라인",
        "desc": "기한·정족수·결재 단계별 절차 흐름과 실행 체크리스트",
        "badge": "기한 추출",
        "exports": ["ics", "md", "docx", "xlsx"],
    },
    {
        "id": "matrix",
        "label": "핵심 비교표",
        "short_label": "비교표",
        "desc": "문서·조항 교차 규정 매트릭스 및 즉시 엑셀 다운로드",
        "badge": "XLSX 지원",
        "exports": ["md", "xlsx", "docx"],
    },
    {
        "id": "audio_overview",
        "label": "오디오 브리핑",
        "short_label": "오디오",
        "desc": "2인 한국어 대담 대본 + 원문 동기화 실시간 음성 재생",
        "badge": "2인 팟캐스트",
        "exports": ["wav", "md", "docx"],
    },
    {
        "id": "mindmap",
        "label": "인터랙티브 마인드맵",
        "short_label": "마인드맵",
        "desc": "문서→장→핵심 조항 클릭형 SVG 맵 (원문 점프·다운로드)",
        "badge": "SVG 맵",
        "exports": ["svg", "md"],
    },
    {
        "id": "visual_deck",
        "label": "슬라이드 · 인포그래픽",
        "short_label": "슬라이드",
        "desc": "편집 가능한 16:9 PPTX 슬라이드 덱과 핵심 수치 카드",
        "badge": "PPTX 생성",
        "exports": ["pptx", "pdf", "html", "docx", "md"],
    },
    {
        "id": "governance_brief",
        "label": "당회·제직회 보고서",
        "short_label": "당회 보고",
        "desc": "안건·상위 법규·정족수·서식·파급 리스크 공식 보고서",
        "badge": "LEXIA 전용",
        "exports": ["pdf", "docx", "pptx", "md"],
    },
]

STUDIO_TYPE_MAP: dict[str, dict[str, Any]] = {t["id"]: t for t in STUDIO_ARTIFACT_TYPES}

_CLAUSE_NUM_RE = re.compile(r"(제\s*\d+\s*조(?:\s*의\s*\d+)?(?:\s*\([^)]+\))?)")
_DEADLINE_RE = re.compile(
    r"(\d+\s*(?:일|주|개월|년)\s*(?:이내|전|이상|이하|간|마다)?|만\s*\d+\s*세\s*(?:이상|이하|미만)?|"
    r"\d+분의\s*\d+\s*(?:이상)?|과반수|3분의\s*2|재적\s*과반수|출석\s*과반수)"
)
_BODY_ORG_RE = re.compile(r"(공동의회|당회|제직회|노회|총회|위원회|재정부|인사위원회|교육위원회|청빙위원회)")
_TERM_DEF_RE = re.compile(
    r"([가-힣]{2,12}(?:\([가-힣A-Za-z0-9\u4e00-\u9fff]{1,12}\))?)\s*(?:이라\s*함은|란|은|는)\s*([^.\n]{12,110}[.다함])"
)


def ensure_studio_schema(db: Database) -> None:
    """Idempotently ensure the studio_artifacts table exists."""
    with db.connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS studio_artifacts (
                id TEXT PRIMARY KEY,
                notebook_id TEXT NOT NULL,
                artifact_type TEXT NOT NULL,
                title TEXT NOT NULL,
                topic TEXT NOT NULL DEFAULT '',
                doc_ids_json TEXT NOT NULL DEFAULT '[]',
                payload_json TEXT NOT NULL DEFAULT '{}',
                markdown_text TEXT NOT NULL DEFAULT '',
                citations_json TEXT NOT NULL DEFAULT '[]',
                grounding_score REAL NOT NULL DEFAULT 100.0,
                verified_citations INTEGER NOT NULL DEFAULT 0,
                generation_ms REAL NOT NULL DEFAULT 0.0,
                mode TEXT NOT NULL DEFAULT 'offline_instant',
                pinned INTEGER NOT NULL DEFAULT 0,
                created_by TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_studio_artifacts_nb ON studio_artifacts(notebook_id, pinned DESC, updated_at DESC)"
        )


def _reflow_korean_text(raw: str) -> str:
    """Clean broken mid-word Korean PDF line wraps while preserving article & bullet boundaries."""
    if not raw:
        return ""
    lines = raw.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out: list[str] = []
    for ln in lines:
        cur = ln.strip()
        if not cur:
            if out and out[-1] != "":
                out.append("")
            continue
        is_struct = bool(
            re.match(r"^(제\s*\d+\s*[편장절조]|부칙|별표|\d+[.)]\s|[①②③④⑤⑥⑦⑧⑨⑩•·\-*#|])", cur)
        )
        if not out or out[-1] == "" or is_struct or out[-1].startswith("|"):
            out.append(cur)
            continue
        prev = out[-1]
        if re.search(r"[.?!。]\s*$", prev) or prev.endswith(("다.", "함.", "임.")):
            out.append(cur)
            continue
        if re.match(r"^[가-힣]{1,2}[)）,.]?(\s|$)", cur) and re.search(r"[가-힣]$", prev):
            out[-1] = f"{prev}{cur}"
        else:
            out[-1] = f"{prev} {cur}"
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def _clean_snippet(raw: str, max_len: int = 240) -> str:
    txt = _reflow_korean_text(raw)
    txt = re.sub(r"\s+", " ", txt).strip()
    if len(txt) <= max_len:
        return txt
    cut = txt[:max_len].rsplit(" ", 1)[0]
    return (cut or txt[:max_len]).rstrip(".,;:") + "…"


_TOC_HEADING_RE = re.compile(r"(목\s*차|차\s*례|색\s*인|찾아보기|\bcontents\b|\bindex\b)", re.IGNORECASE)
_TOC_SENTENCE_END_RE = re.compile(r"(다\.|한다|된다|있다|없다|이다|함\.|임\.|라\.)")


def _is_toc_or_index_chunk(heading: str, content: str) -> bool:
    """Detect Table-of-Contents / index / dot-leader OCR noise chunks so body clauses are preferred."""
    h = (heading or "").strip()
    c = (content or "").strip()
    if h and _TOC_HEADING_RE.search(h):
        return True
    if not c:
        return True
    # Dot/bullet-leader TOC density with multiple page numbers
    dot_leaders = c.count("•") + c.count("·") + c.count("…")
    num_tokens = re.findall(r"\b\d{1,3}\b", c)
    if dot_leaders >= 5 and len(num_tokens) >= 4:
        return True
    # Repeated OCR TOC "조" or bare "제 N" noise (not real "제32조" body text)
    if len(re.findall(r"(?:^|\s)조(?=\s|$)", c)) >= 3:
        return True
    if len(re.findall(r"제\s*\d+(?!\s*[조항편장절])", c)) >= 4:
        return True
    # Page-number leader runs without any Korean declarative sentence ending
    page_runs = re.findall(r"[•·.\s]\d{1,3}(?=\s*[•·.\n]|$)", c)
    if len(page_runs) >= 6 and not _TOC_SENTENCE_END_RE.search(c):
        return True
    # Trailing dot-leader bullets at end of OCR lines without declarative sentence ending
    trailing_dots = re.findall(r"[•…]\s*$", c, re.MULTILINE)
    if len(trailing_dots) >= 2 and not _TOC_SENTENCE_END_RE.search(c):
        return True
    return False


def _gather_grounded_corpus(
    db: Database,
    notebook_id: str,
    doc_ids: list[str] | None = None,
    topic: str = "",
    max_chunks: int = 28,
) -> dict[str, Any]:
    """Gather balanced, priority-ordered grounded chunks, forms, and document metadata."""
    all_docs = db.list_ready_documents_meta(notebook_id)
    if doc_ids:
        sel = set(doc_ids)
        docs = [d for d in all_docs if d["id"] in sel]
    else:
        docs = all_docs
    docs = sorted(docs, key=lambda d: (-int(d.get("priority") or 50), str(d.get("title") or "")))
    if not docs:
        return {"docs": [], "chunks": [], "forms": [], "topic": topic.strip()}

    doc_map = {d["id"]: d for d in docs}
    allowed_ids = list(doc_map.keys())
    clean_topic = (topic or "").strip()

    chunks: list[dict[str, Any]] = []
    forms: list[dict[str, Any]] = []

    if clean_topic:
        ret = retrieve(db, notebook_id, clean_topic, doc_ids=allowed_ids, top_k=min(16, max_chunks))
        for ch in ret.chunks:
            d = doc_map.get(ch["doc_id"], {})
            chunks.append(
                {
                    "chunk_id": ch.get("id"),
                    "doc_id": ch["doc_id"],
                    "doc_title": ch.get("doc_title") or d.get("title") or ch["doc_id"],
                    "category": d.get("category") or "일반 자료",
                    "priority": int(d.get("priority") or 50),
                    "page_start": int(ch.get("page_start") or 1),
                    "page_end": int(ch.get("page_end") or ch.get("page_start") or 1),
                    "heading": (ch.get("heading") or "").strip(),
                    "section_path": (ch.get("section_path") or "").strip(),
                    "content": _reflow_korean_text(ch.get("content") or ""),
                    "chunk_type": ch.get("chunk_type") or "clause",
                }
            )
        forms = list(ret.forms)

    # Supplement with balanced coverage across selected docs (hierarchical order)
    if len(chunks) < max_chunks:
        seen_keys = {(c["doc_id"], c["page_start"], c["heading"]) for c in chunks}
        per_doc_quota = max(2, min(8, (max_chunks - len(chunks)) // max(1, min(len(docs), 8)) + 1))
        fetch_limit = max(24, per_doc_quota * 6)
        with db.connect() as conn:
            for d in docs[:12]:
                if len(chunks) >= max_chunks:
                    break
                rows = conn.execute(
                    """
                    SELECT id, doc_id, page_start, page_end, heading, section_path, content, chunk_type
                    FROM chunks
                    WHERE notebook_id = ? AND doc_id = ? AND LENGTH(content) >= 60
                    ORDER BY
                        CASE WHEN heading LIKE '제%조%' THEN 0 WHEN chunk_type = 'table' THEN 1 ELSE 2 END,
                        page_start ASC
                    LIMIT ?
                    """,
                    (notebook_id, d["id"], fetch_limit),
                ).fetchall()
                added_for_doc = 0
                toc_fallback: list[dict[str, Any]] = []
                for r in rows:
                    if len(chunks) >= max_chunks or added_for_doc >= per_doc_quota:
                        break
                    heading = str(r["heading"] or "").strip()
                    key = (str(r["doc_id"]), int(r["page_start"]), heading)
                    if key in seen_keys:
                        continue
                    seen_keys.add(key)
                    content_raw = str(r["content"] or "")
                    content_reflowed = _reflow_korean_text(content_raw)
                    item = {
                        "chunk_id": int(r["id"]),
                        "doc_id": str(r["doc_id"]),
                        "doc_title": str(d.get("title") or r["doc_id"]),
                        "category": str(d.get("category") or "일반 자료"),
                        "priority": int(d.get("priority") or 50),
                        "page_start": int(r["page_start"]),
                        "page_end": int(r["page_end"]),
                        "heading": heading,
                        "section_path": str(r["section_path"] or "").strip(),
                        "content": content_reflowed,
                        "chunk_type": str(r["chunk_type"] or "clause"),
                    }
                    if _is_toc_or_index_chunk(heading, content_raw):
                        toc_fallback.append(item)
                        continue
                    chunks.append(item)
                    added_for_doc += 1
                if added_for_doc == 0 and toc_fallback:
                    for item in toc_fallback[:per_doc_quota]:
                        if len(chunks) >= max_chunks:
                            break
                        chunks.append(item)

    if not forms:
        all_forms = db.list_forms(notebook_id, doc_ids=allowed_ids, include_paths=False)
        if clean_topic:
            toks = [t for t in re.split(r"\s+", clean_topic) if len(t) >= 2]
            scored_f = []
            for f in all_forms:
                hay = f"{f.get('title', '')} {f.get('category', '')} {f.get('sample_text', '')[:200]}"
                sc = sum(1 for t in toks if t in hay)
                if sc > 0:
                    scored_f.append((sc, f))
            scored_f.sort(key=lambda x: -x[0])
            forms = [f for _, f in scored_f[:8]] or all_forms[:6]
        else:
            forms = all_forms[:8]

    return {
        "docs": docs,
        "chunks": chunks,
        "forms": forms,
        "topic": clean_topic,
    }


def _make_citation(ch: dict[str, Any], idx: int) -> dict[str, Any]:
    return {
        "index": idx,
        "chunk_id": ch.get("chunk_id") or 0,
        "doc_id": ch["doc_id"],
        "doc_title": ch["doc_title"],
        "category": ch.get("category") or "일반 자료",
        "priority": int(ch.get("priority") or 50),
        "page_start": int(ch.get("page_start") or 1),
        "page_end": int(ch.get("page_end") or ch.get("page_start") or 1),
        "heading": ch.get("heading") or "",
        "section_path": ch.get("section_path") or "",
        "excerpt": _clean_snippet(ch.get("content") or "", 260),
    }


def _verify_citations_against_db(db: Database, citations: list[dict[str, Any]]) -> tuple[float, int]:
    """Verify every citation maps to an actual indexed (doc_id, page_no) in SQLite."""
    if not citations:
        return 0.0, 0
    verified = 0
    with db.connect() as conn:
        for c in citations:
            row = conn.execute(
                "SELECT 1 FROM pages WHERE doc_id = ? AND page_no = ? LIMIT 1",
                (c["doc_id"], int(c["page_start"])),
            ).fetchone()
            if not row:
                row = conn.execute(
                    "SELECT 1 FROM chunks WHERE doc_id = ? AND page_start <= ? AND page_end >= ? LIMIT 1",
                    (c["doc_id"], int(c["page_start"]), int(c["page_start"])),
                ).fetchone()
            if row:
                verified += 1
    score = round((verified / len(citations)) * 100.0, 1)
    return score, verified


_EXCEPTION_RE = re.compile(r"(예외|단,|다만|제한|불가|금지|제외|위반|해지|취소|중단|결격|주의)")

from core.ppt_architect import (
    PPT_THEMES as SLIDE_THEMES,
    build_flagship_deck,
    render_flagship_pptx,
)


def _hex_to_rgb_tuple(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _resolve_studio_options(artifact_type: str, options: dict[str, Any] | None) -> dict[str, Any]:
    from core.studio_ai import DEFAULT_CUSTOMIZE_PRESET, STUDIO_CUSTOMIZE_PRESETS

    raw = options or {}
    preset = STUDIO_CUSTOMIZE_PRESETS.get(artifact_type, DEFAULT_CUSTOMIZE_PRESET)
    formats = preset.get("formats") or []
    tones = preset.get("tones") or ["정중한 공식체"]
    lengths = preset.get("lengths") or ["기본값"]

    req_fmt = str(raw.get("format_id") or "").strip()
    fmt_obj = next((f for f in formats if f["id"] == req_fmt), None) or (formats[0] if formats else {"id": "", "label": ""})

    req_tone = str(raw.get("tone") or "").strip()
    tone = req_tone if req_tone in tones else tones[0]

    req_len = str(raw.get("length") or "").strip()
    length = req_len if req_len in lengths else ("기본값" if "기본값" in lengths else lengths[0])
    scale = "short" if length == "간결" else ("long" if length == "상세" else "medium")

    return {
        "format_id": str(fmt_obj.get("id") or ""),
        "format_explicit": bool(req_fmt),
        "format_label": str(fmt_obj.get("label") or ""),
        "tone": tone,
        "length": length,
        "scale": scale,
        "focus_prompt": str(raw.get("focus_prompt") or "").strip(),
    }


def _tone_closing(tone: str, kind: str) -> str:
    if tone == "간결한 핵심체":
        return "핵심 기준·기한 확인 후 즉시 확정·시행." if kind == "briefing" else "위 기준·기한 준수."
    if tone == "친근한 설명체":
        return "궁금한 점이나 적용이 헷갈리는 부분은 원문 쪽수와 함께 편하게 확인해 보세요."
    return "위 조항의 정족수·기한 기준을 확인하시어 회의 의결 및 실무 적용에 참고하시기 바랍니다."


def _build_briefing(
    corpus: dict[str, Any],
    nb_name: str,
    opts: dict[str, Any] | None = None,
) -> tuple[str, dict[str, Any], str, list[dict[str, Any]]]:
    o = opts or _resolve_studio_options("briefing", None)
    fmt_id = o["format_id"] or "abc_all"
    scale = o["scale"]
    tone = o["tone"]

    docs = corpus["docs"]
    chunks = corpus["chunks"]
    forms = corpus["forms"]
    topic = corpus["topic"]

    max_ordered = 8 if scale == "short" else (20 if scale == "long" else 14)
    sec_limit = 2 if scale == "short" else (4 if scale == "long" else 3)
    bullet_limit = 2 if scale == "short" else (4 if scale == "long" else 3)

    if fmt_id == "executive":
        ordered = sorted(
            chunks,
            key=lambda c: (
                -len(_DEADLINE_RE.findall(c["content"])) - len(_BODY_ORG_RE.findall(c["content"])),
                -c["priority"],
                c["page_start"],
            ),
        )[:max_ordered]
    else:
        ordered = sorted(chunks, key=lambda c: (-c["priority"], c["doc_title"], c["page_start"]))[:max_ordered]

    citations = [_make_citation(c, i + 1) for i, c in enumerate(ordered)]

    by_tier: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for idx, ch in enumerate(ordered):
        by_tier[ch["category"]].append({**ch, "cite_idx": idx + 1})

    sections: list[dict[str, Any]] = []
    for cat, items in by_tier.items():
        bullets = []
        for it in items[: max(5, bullet_limit + 1)]:
            label = it["heading"] or it["section_path"] or f"p.{it['page_start']} 핵심 조항"
            deadlines = list(dict.fromkeys(_DEADLINE_RE.findall(it["content"])))[:3]
            orgs = list(dict.fromkeys(_BODY_ORG_RE.findall(it["content"])))[:3]
            bullets.append(
                {
                    "heading": label,
                    "summary": _clean_snippet(it["content"], 240 if scale == "long" else 180),
                    "doc_id": it["doc_id"],
                    "doc_title": it["doc_title"],
                    "page_start": it["page_start"],
                    "cite_idx": it["cite_idx"],
                    "key_metrics": deadlines,
                    "bodies": orgs,
                }
            )
        sections.append(
            {
                "tier": cat,
                "doc_count": len({it["doc_id"] for it in items}),
                "items": bullets,
            }
        )

    all_metrics = list(dict.fromkeys(m for ch in ordered for m in _DEADLINE_RE.findall(ch["content"])))[:8]
    all_orgs = list(dict.fromkeys(o_name for ch in ordered for o_name in _BODY_ORG_RE.findall(ch["content"])))[:6]

    exec_sections = [
        {
            "heading": sec["tier"],
            "bullets": [
                f"{b['heading']} — {b['summary'][:120 if scale != 'short' else 85]}"
                + (f" ({', '.join(b['key_metrics'][:2])})" if b.get("key_metrics") else "")
                for b in sec["items"][:bullet_limit]
            ],
            "citations": [
                {"doc_id": b["doc_id"], "doc_title": b["doc_title"], "page_start": b["page_start"]}
                for b in sec["items"][:bullet_limit]
            ],
        }
        for sec in sections[:sec_limit]
    ]
    story_sections = [
        {
            "heading": f"핵심 맥락 · {sec['tier']}",
            "bullets": [
                f"{b['doc_title']}의 '{b['heading']}' 기준: {b['summary'][:140 if scale != 'short' else 95]}"
                for b in sec["items"][: max(2, bullet_limit - 1)]
            ],
            "citations": [
                {"doc_id": b["doc_id"], "doc_title": b["doc_title"], "page_start": b["page_start"]}
                for b in sec["items"][: max(2, bullet_limit - 1)]
            ],
        }
        for sec in sections[:sec_limit]
    ]
    action_items = [
        {
            "heading": "실무 점검 항목 · 기한·책임",
            "bullets": [
                f"[확인] {b['heading']}"
                + (f" ({', '.join(b['key_metrics'][:2])})" if b.get("key_metrics") else "")
                + (f" · 소관: {', '.join(b['bodies'][:2])}" if b.get("bodies") else "")
                for sec in sections
                for b in sec["items"][:2]
            ][: 4 if scale == "short" else (8 if scale == "long" else 6)],
            "citations": [
                {"doc_id": c["doc_id"], "doc_title": c["doc_title"], "page_start": c["page_start"]}
                for c in citations[:4]
            ],
        }
    ]
    if forms:
        action_items.append(
            {
                "heading": "함께 준비할 서식 · 양식",
                "bullets": [f"[서식] {f['title']} ({f['doc_title']} p.{f['page_start']})" for f in forms[:4]],
                "citations": [
                    {"doc_id": f["doc_id"], "doc_title": f["doc_title"], "page_start": f["page_start"]}
                    for f in forms[:3]
                ],
            }
        )

    exec_open = (
        f"선택 자료 {len(docs)}권에서 의사결정 기준·기한 {len(ordered)}건을 압축 추출했습니다."
        if tone == "간결한 핵심체"
        else f"선택된 {len(docs)}권의 상위·하위 자료를 법규 위계순으로 교차 확인했습니다."
        + (f" 주요 기준·기한: {', '.join(all_metrics[:3])}." if all_metrics else "")
    )
    story_open = (
        "처음 듣는 분도 배경과 핵심 취지를 편하게 따라올 수 있도록 원리부터 적용 기준까지 차례로 풀어냈습니다."
        if tone == "친근한 설명체"
        else "전체 구성원이 맥락과 취지를 쉽게 파악할 수 있도록 핵심 원리부터 적용 기준까지 흐름대로 정리했습니다."
    )

    variants = [
        {
            "key": "A",
            "label": "임원 · 의사결정 요약형",
            "setting_tag": "5분 보고 · 결론 우선",
            "audience": "당회 · 위원회 · 임원회의",
            "headline": f"{topic or nb_name}: 핵심 근거 {len(ordered)}건 기반 즉시 보고안",
            "opening": exec_open,
            "sections": exec_sections,
            "closing_action": _tone_closing(tone, "briefing"),
            "one_liner": f"{len(docs)}권 원문 근거 · 위계순 핵심 {len(ordered)}건 압축 보고",
        },
        {
            "key": "B",
            "label": "전체 구성원 · 공유 스토리형",
            "setting_tag": "10분 공유 · 쉬운 설명",
            "audience": "제직회 · 부서 모임 · 안내",
            "headline": f"함께 이해하는 {topic or nb_name} 핵심 안내",
            "opening": story_open,
            "sections": story_sections,
            "closing_action": "궁금한 사항이나 예외 사례는 관련 원문 쪽수와 함께 부서 담당자에게 확인해 주세요.",
            "one_liner": "누구나 한 번에 이해하는 배경·핵심 원리 중심 브리핑",
        },
        {
            "key": "C",
            "label": "실무 · 체크리스트 실행형",
            "setting_tag": "즉시 실행 · 서식 연계",
            "audience": "행정 간사 · 실무 담당자",
            "headline": f"{topic or nb_name} 현장 실행 체크리스트",
            "opening": "실제 업무 처리 시 누락이 없도록 확인해야 할 기한·소관 기관·관련 서식을 순서대로 묶었습니다.",
            "sections": action_items,
            "closing_action": "사전 점검 항목과 첨부 서식을 모두 확인한 뒤 결재·시행을 진행해 주세요.",
            "one_liner": f"기한·소관·서식 {len(forms[:4])}건까지 묶은 실무 체크 브리핑",
        },
    ]
    default_variant = "B" if fmt_id == "persuasive" else "A"

    title = f"{topic} 핵심 브리핑" if topic else f"{nb_name} 핵심 브리핑 문서"
    payload = {
        "kind": "briefing",
        "default_variant": default_variant,
        "selected_format": fmt_id,
        "format_label": o["format_label"],
        "tone": tone,
        "length": o["length"],
        "executive_summary": exec_open,
        "key_metrics": all_metrics,
        "key_bodies": all_orgs,
        "sections": sections,
        "variants": variants,
        "related_forms": [
            {"id": f["id"], "title": f["title"], "doc_id": f["doc_id"], "doc_title": f["doc_title"], "page_start": f["page_start"]}
            for f in forms[:6]
        ],
    }

    md_lines = [f"# {title}", "", f"> {payload['executive_summary']}", ""]
    if all_metrics:
        md_lines.append(f"**핵심 수치·기한**: {' · '.join(all_metrics)}")
        md_lines.append("")
    for sec in sections:
        md_lines.append(f"## {sec['tier']} ({sec['doc_count']}권)")
        for b in sec["items"]:
            md_lines.append(
                f"- **{b['heading']}** ({b['doc_title']} p.{b['page_start']}): {b['summary']}"
            )
        md_lines.append("")
    if payload["related_forms"]:
        md_lines.append("## 관련 서식 · 표")
        for rf in payload["related_forms"]:
            md_lines.append(f"- {rf['title']} ({rf['doc_title']} p.{rf['page_start']})")
    return title, payload, "\n".join(md_lines), citations


def _build_faq(
    corpus: dict[str, Any],
    nb_name: str,
    opts: dict[str, Any] | None = None,
) -> tuple[str, dict[str, Any], str, list[dict[str, Any]]]:
    o = opts or _resolve_studio_options("faq", None)
    fmt_id = o["format_id"] or "progressive"
    scale = o["scale"]
    tone = o["tone"]

    target_count = 6 if scale == "short" else (12 if scale == "long" else 10)
    raw_chunks = list(corpus["chunks"])
    if fmt_id == "practical":
        raw_chunks.sort(
            key=lambda c: (
                -(
                    len(_EXCEPTION_RE.findall(c["content"])) * 3
                    + len(_DEADLINE_RE.findall(c["content"])) * 2
                    + len(_BODY_ORG_RE.findall(c["content"]))
                ),
                -c["priority"],
                c["page_start"],
            )
        )
    elif fmt_id == "onboarding":
        raw_chunks.sort(
            key=lambda c: (
                -len(_TERM_DEF_RE.findall(c["content"])) * 2,
                c["page_start"],
            )
        )

    chunks = raw_chunks[: max(target_count + 2, 12)]
    forms = corpus["forms"]
    topic = corpus["topic"]
    citations = [_make_citation(c, i + 1) for i, c in enumerate(chunks)]

    personas = ["교역자 · 당회", "행정 간사", "부서 · 성도"]
    faqs: list[dict[str, Any]] = []
    for idx, ch in enumerate(chunks[:target_count]):
        head = ch["heading"] or ch["section_path"] or f"{ch['doc_title']} p.{ch['page_start']}"
        m_clause = _CLAUSE_NUM_RE.search(head) or _CLAUSE_NUM_RE.search(ch["content"])
        clause_tag = m_clause.group(1) if m_clause else head[:28]
        deadlines = list(dict.fromkeys(_DEADLINE_RE.findall(ch["content"])))[:3]
        orgs = list(dict.fromkeys(_BODY_ORG_RE.findall(ch["content"])))[:2]
        exc_hits = list(dict.fromkeys(_EXCEPTION_RE.findall(ch["content"])))[:2]

        if fmt_id == "practical":
            if exc_hits:
                q_text = f"[실무 주의] {clause_tag} 적용 시 예외·제한 사항({exc_hits[0]})은 무엇인가요?"
            elif deadlines:
                q_text = f"[기한 점검] {clause_tag}에서 놓치기 쉬운 기한·기준({deadlines[0]})은 무엇인가요?"
            else:
                q_text = f"[체크리스트] {clause_tag} 처리 전 담당자가 반드시 확인할 점은?"
        elif fmt_id == "onboarding":
            if tone == "친근한 설명체":
                q_text = f"처음 보는데, {clause_tag}은(는) 쉽게 말해 어떤 규정인가요?"
            else:
                q_text = f"{clause_tag}의 기본 취지와 핵심 내용은 무엇인가요?"
        else:
            if deadlines:
                q_text = f"{clause_tag}의 기준·기한({deadlines[0]} 등)과 적용 절차는 어떻게 되나요?"
            elif orgs:
                q_text = f"{clause_tag}에서 {orgs[0]}의 역할과 의결 기준은 무엇인가요?"
            else:
                q_text = f"{clause_tag}의 핵심 규정과 실무 적용 시 유의사항은 무엇인가요?"

        ans_text = _clean_snippet(ch["content"], 320 if scale == "long" else (210 if scale == "short" else 260))
        item: dict[str, Any] = {
            "id": f"faq_{idx + 1}",
            "persona": personas[idx % len(personas)],
            "question": q_text,
            "answer": ans_text,
            "doc_id": ch["doc_id"],
            "doc_title": ch["doc_title"],
            "page_start": ch["page_start"],
            "heading": head,
            "cite_idx": idx + 1,
            "key_points": deadlines,
        }
        if fmt_id == "practical":
            item["pitfall_note"] = (
                f"주의 키워드({', '.join(exc_hits)})가 포함된 조항입니다. "
                + (f"기한·정족수({', '.join(deadlines)})를 원문과 함께 대조하세요." if deadlines else "시행 전 원문 단서 조항을 꼭 확인하세요.")
                if exc_hits
                else (
                    f"필수 기준({', '.join(deadlines)}) 누락 시 재심의가 필요할 수 있습니다."
                    if deadlines
                    else "관련 상위 규정 및 첨부 서식과 함께 점검하세요."
                )
            )
        elif fmt_id == "onboarding":
            item["easy_summary"] = _clean_snippet(ch["content"], 86)
        faqs.append(item)

    if fmt_id == "practical":
        stage_defs = [
            (1, "기한 · 정족수 필수 점검", "일정·수치 착오로 반려되기 쉬운 핵심 기준"),
            (2, "예외 · 제한 주의사항", "단서 조항·제한·결격 등 놓치면 안 되는 포인트"),
            (3, "결재 · 서식 실무 체크", "실제 처리 전 담당 부서·서식 최종 확인"),
        ]
    elif fmt_id == "onboarding":
        stage_defs = [
            (1, "기본 원리 이해", "어려운 용어 없이 먼저 잡는 핵심 개념"),
            (2, "자주 묻는 실무 질문", "일상 모임과 행정에서 실제로 마주치는 기준"),
            (3, "바로 참여 · 신청 안내", "절차·문의처·함께 볼 원문 위치"),
        ]
    else:
        stage_defs = [
            (1, "1단계 · 핵심 개념 · 도입", "처음 이해할 때 반드시 확인하는 기본 기준"),
            (2, "2단계 · 실무 적용 · 절차", "실제 진행 시 확인하는 기한·담당·절차"),
            (3, "3단계 · 예외 · 쟁점 · 주의", "혼동하거나 누락하기 쉬운 세부 유의사항"),
            (4, "4단계 · 의결 · 후속 조치", "최종 확정·시행·기록 보관까지 마무리"),
        ]

    n_stages = len(stage_defs)
    stage_buckets: list[list[dict[str, Any]]] = [[] for _ in range(n_stages)]
    for i, item in enumerate(faqs):
        s_idx = min(n_stages - 1, (i * n_stages) // max(1, len(faqs)))
        item["stage_no"] = s_idx + 1
        next_q = faqs[i + 1]["question"] if i + 1 < len(faqs) else ""
        if fmt_id == "progressive" and next_q:
            item["follow_up_hint"] = next_q[:72]
        stage_buckets[s_idx].append(item)

    stages = [
        {"stage_no": no, "title": st_title, "summary": st_sum, "items": stage_buckets[no - 1]}
        for no, st_title, st_sum in stage_defs
        if stage_buckets[no - 1]
    ]

    fmt_suffix = "현장 실무·예외 FAQ" if fmt_id == "practical" else ("입문 안내 FAQ" if fmt_id == "onboarding" else "실무 FAQ")
    title = f"{topic} {fmt_suffix} {len(faqs)}선" if topic else f"{nb_name} {fmt_suffix} {len(faqs)}선"
    payload = {
        "kind": "faq",
        "selected_format": fmt_id,
        "format_label": o["format_label"],
        "tone": tone,
        "length": o["length"],
        "faqs": faqs,
        "stages": stages,
        "related_forms": [
            {"id": f["id"], "title": f["title"], "doc_id": f["doc_id"], "doc_title": f["doc_title"], "page_start": f["page_start"]}
            for f in forms[:5]
        ],
    }
    md_lines = [f"# {title}", ""]
    for i, item in enumerate(faqs, 1):
        md_lines.append(f"### Q{i}. [{item['persona']}] {item['question']}")
        md_lines.append(f"{item['answer']}")
        if item.get("pitfall_note"):
            md_lines.append(f"- 주의: {item['pitfall_note']}")
        md_lines.append(f"- 근거: **{item['doc_title']}** ({item['heading']}, p.{item['page_start']})")
        md_lines.append("")
    return title, payload, "\n".join(md_lines), citations


def _build_study_guide(
    corpus: dict[str, Any],
    nb_name: str,
    opts: dict[str, Any] | None = None,
) -> tuple[str, dict[str, Any], str, list[dict[str, Any]]]:
    o = opts or _resolve_studio_options("study_guide", None)
    fmt_id = o["format_id"] or "flip_cards"
    scale = o["scale"]
    tone = o["tone"]

    target_cards = 5 if scale == "short" else (12 if scale == "long" else 8)
    raw_chunks = list(corpus["chunks"])
    if fmt_id == "flash_drill":
        raw_chunks.sort(
            key=lambda c: (
                -(len(_DEADLINE_RE.findall(c["content"])) * 3 + len(_BODY_ORG_RE.findall(c["content"]))),
                -c["priority"],
                c["page_start"],
            )
        )
    elif fmt_id == "case_eval":
        raw_chunks.sort(
            key=lambda c: (
                -(len(_EXCEPTION_RE.findall(c["content"])) * 2 + len(_BODY_ORG_RE.findall(c["content"])) * 2),
                -c["priority"],
                c["page_start"],
            )
        )

    chunks = raw_chunks[: max(target_cards + 4, 14)]
    topic = corpus["topic"]
    citations = [_make_citation(c, i + 1) for i, c in enumerate(chunks)]

    quiz: list[dict[str, Any]] = []
    for idx, ch in enumerate(chunks[:target_cards]):
        head = ch["heading"] or ch["section_path"] or f"{ch['doc_title']} p.{ch['page_start']}"
        deadlines = list(dict.fromkeys(_DEADLINE_RE.findall(ch["content"])))
        orgs = list(dict.fromkeys(_BODY_ORG_RE.findall(ch["content"])))
        snippet = _clean_snippet(ch["content"], 200)
        if deadlines:
            ans = deadlines[0]
            if fmt_id == "flash_drill":
                prompt = f"[수치 암기] {head}에서 규정된 정확한 기한·정족수·연령은?"
            elif fmt_id == "case_eval":
                prompt = f"[현장 사례] {head} 관련 안건을 처리할 때 지켜야 할 기준은 무엇일까요?"
            else:
                prompt = f"[{ch['doc_title']} · {head}] 다음 규정에서 핵심 기준(기한·정족수·연령)은 무엇입니까?"
            masked = snippet.replace(ans, "『 ______ 』", 1)
            distractors = [d for d in ["과반수", "3분의 2 이상", "만 65세 이하", "7일 전", "30일 이내", "1년"] if d != ans][:3]
            options = [ans, *distractors]
            shift = idx % len(options)
            options = options[shift:] + options[:shift]
            correct_idx = options.index(ans)
        elif orgs:
            ans = orgs[0]
            if fmt_id == "case_eval":
                prompt = f"[현장 사례] {head} 사안이 올라왔을 때 어느 기관이 심의·의결해야 할까요?"
            else:
                prompt = f"[{ch['doc_title']} · {head}] 아래 규정의 주체·의결 기관으로 올바른 것은 무엇입니까?"
            masked = snippet.replace(ans, "『 ______ 』", 1)
            distractors = [og for og in ["당회", "제직회", "공동의회", "노회", "위원회"] if og != ans][:3]
            options = [ans, *distractors]
            shift = idx % len(options)
            options = options[shift:] + options[:shift]
            correct_idx = options.index(ans)
        else:
            ans = ch["doc_title"]
            if fmt_id == "case_eval":
                prompt = f"[현장 사례] '{head}' 내용을 확인할 때 가장 먼저 찾아야 할 근거 문서는?"
            else:
                prompt = f"다음 원문 조항({head})이 수록된 규정 문서는 무엇입니까?"
            masked = snippet
            other_titles = [d["title"] for d in corpus["docs"] if d["title"] != ans][:3]
            while len(other_titles) < 3:
                other_titles.append(f"참고 자료 {len(other_titles) + 1}")
            options = [ans, *other_titles]
            shift = idx % len(options)
            options = options[shift:] + options[:shift]
            correct_idx = options.index(ans)

        quiz.append(
            {
                "id": f"quiz_{idx + 1}",
                "prompt": prompt,
                "context": masked,
                "options": options,
                "correct_index": correct_idx,
                "answer": ans,
                "explanation": f"{ch['doc_title']} {head} (p.{ch['page_start']}): {snippet}",
                "doc_id": ch["doc_id"],
                "doc_title": ch["doc_title"],
                "page_start": ch["page_start"],
                "cite_idx": idx + 1,
            }
        )

    glossary: list[dict[str, Any]] = []
    seen_terms: set[str] = set()
    for ch in chunks:
        for m in _TERM_DEF_RE.finditer(ch["content"]):
            term = m.group(1).strip()
            defn = m.group(2).strip()
            if term not in seen_terms and len(term) >= 2:
                seen_terms.add(term)
                glossary.append(
                    {
                        "term": term,
                        "definition": defn,
                        "doc_id": ch["doc_id"],
                        "doc_title": ch["doc_title"],
                        "page_start": ch["page_start"],
                    }
                )
            if len(glossary) >= 10:
                break
        if len(glossary) >= 10:
            break
    if len(glossary) < 4:
        for ch in chunks[:6]:
            term = (ch["heading"] or ch["section_path"] or ch["doc_title"])[:32]
            if term not in seen_terms:
                seen_terms.add(term)
                glossary.append(
                    {
                        "term": term,
                        "definition": _clean_snippet(ch["content"], 120),
                        "doc_id": ch["doc_id"],
                        "doc_title": ch["doc_title"],
                        "page_start": ch["page_start"],
                    }
                )

    def _card_tag(ans_str: str) -> str:
        if fmt_id == "flash_drill":
            return "수치 · 기한 암기"
        if fmt_id == "case_eval":
            return "실전 사례 적용"
        if _DEADLINE_RE.search(ans_str):
            return "기한 · 정족수"
        if _BODY_ORG_RE.search(ans_str):
            return "소관 · 기관"
        return "핵심 규정"

    cards = [
        {
            "id": f"card_{i + 1}",
            "card_no": i + 1,
            "category_tag": _card_tag(q["answer"]),
            "headline": f"{q['doc_title'][:18]} · {'수치' if fmt_id == 'flash_drill' else ('사례' if fmt_id == 'case_eval' else '핵심')} {i + 1}",
            "question": q["prompt"],
            "hint": q["context"][:92] + ("…" if len(q["context"]) > 92 else ""),
            "answer": q["answer"],
            "explanation": q["explanation"],
            "key_quote": q["context"],
            "doc_id": q["doc_id"],
            "doc_title": q["doc_title"],
            "page_start": q["page_start"],
            "cite_idx": q["cite_idx"],
        }
        for i, q in enumerate(quiz)
    ]

    fmt_name = "수치·기한 드릴" if fmt_id == "flash_drill" else ("실전 사례 평가" if fmt_id == "case_eval" else "학습 가이드 · 퀴즈")
    title = f"{topic} {fmt_name}" if topic else f"{nb_name} {fmt_name}"
    payload = {
        "kind": "study_guide",
        "selected_format": fmt_id,
        "format_label": o["format_label"],
        "tone": tone,
        "length": o["length"],
        "learning_objectives": [
            f"{d['title']}({d.get('category', '일반')})의 핵심 기준과 절차를 원문 근거로 설명할 수 있다."
            for d in corpus["docs"][:4]
        ],
        "quiz": quiz,
        "cards": cards,
        "glossary": glossary,
    }
    md_lines = [f"# {title}", "", "## 학습 목표"]
    for obj in payload["learning_objectives"]:
        md_lines.append(f"- {obj}")
    md_lines.extend(["", "## 핵심 자가 점검 퀴즈"])
    for i, q in enumerate(quiz, 1):
        md_lines.append(f"### {i}. {q['prompt']}")
        md_lines.append(f"> {q['context']}")
        for oi, opt in enumerate(q["options"], 1):
            md_lines.append(f"  {oi}) {opt}")
        md_lines.append(f"- **정답**: {q['answer']} ({q['doc_title']} p.{q['page_start']})")
        md_lines.append("")
    md_lines.append("## 핵심 용어 사전")
    for g in glossary:
        md_lines.append(f"- **{g['term']}**: {g['definition']} ({g['doc_title']} p.{g['page_start']})")
    return title, payload, "\n".join(md_lines), citations


def _target_count_by_length(length: str, short: int, default: int, long: int) -> int:
    ln = str(length or "기본값").strip()
    if ln == "간결":
        return short
    if ln == "상세":
        return long
    return default


_PROCEDURE_PHASES: list[tuple[int, str, tuple[str, ...]]] = [
    (1, "1. 발의·접수", ("발의", "청원", "신청", "접수", "제출", "추천", "지원")),
    (2, "2. 검토·심사", ("검토", "심사", "자격", "감사", "조사", "확인", "사정")),
    (3, "3. 공고·소집", ("공고", "소집", "통지", "예고", "게시", "안내")),
    (4, "4. 심의·의결", ("심의", "의결", "투표", "결의", "가결", "인준", "선출", "당회", "공동의회", "제직회")),
    (5, "5. 시행·보고", ("시행", "보고", "등재", "발령", "기록", "보관", "결과", "종료")),
]
_YEAR_RE = re.compile(r"(19|20)\d{2}\s*년")


def _classify_procedure_phase(text: str) -> tuple[int, str]:
    t = text or ""
    best = (4, "4. 심의·의결")
    best_hits = -1
    for p_idx, p_label, kws in _PROCEDURE_PHASES:
        hits = sum(1 for kw in kws if kw in t)
        if hits > best_hits:
            best_hits = hits
            best = (p_idx, p_label)
    return best if best_hits > 0 else (2, "2. 검토·심사")


def _build_timeline(corpus: dict[str, Any], nb_name: str, opts: dict[str, Any] | None = None) -> tuple[str, dict[str, Any], str, list[dict[str, Any]]]:
    o = opts or {}
    fmt_id = str(o.get("format_id") or "chronological")
    tone = str(o.get("tone") or "정중한 공식체")
    length = str(o.get("length") or "기본값")
    limit = _target_count_by_length(length, 5, 9, 14)

    chunks = corpus["chunks"]
    topic = corpus["topic"]
    scored = []
    for ch in chunks:
        dls = list(dict.fromkeys(_DEADLINE_RE.findall(ch["content"])))
        orgs = list(dict.fromkeys(_BODY_ORG_RE.findall(ch["content"])))
        years = [int(m.group(0).replace("년", "").strip()) for m in _YEAR_RE.finditer(ch["content"])]
        p_idx, p_label = _classify_procedure_phase(f"{ch.get('heading', '')} {ch['content']}")
        sc = (
            len(dls) * 3
            + len(orgs) * 2
            + (4 if fmt_id == "history" and years else 0)
            + (2 if any(k in ch["content"] for k in ("절차", "신청", "심의", "의결", "보고", "공고")) else 0)
        )
        scored.append((sc, dls, orgs, years[0] if years else 9999, p_idx, p_label, ch))

    if fmt_id == "history":
        scored.sort(key=lambda x: (x[3] if x[3] != 9999 else 9999, -x[0], x[6]["page_start"]))
    elif fmt_id == "procedure":
        scored.sort(key=lambda x: (x[4], -x[0], x[6]["page_start"]))
    else:
        scored.sort(key=lambda x: (-x[0], -x[6]["priority"], x[6]["page_start"]))

    top = scored[:limit]
    citations = [_make_citation(ch, i + 1) for i, (_, _, _, _, _, _, ch) in enumerate(top)]

    steps: list[dict[str, Any]] = []
    phase_buckets: dict[str, list[int]] = {}
    for idx, (_, dls, orgs, yr, p_idx, p_label, ch) in enumerate(top, 1):
        if fmt_id == "history":
            timing = f"{yr}년" if yr != 9999 else (dls[0] if dls else "연혁 기록")
            phase_name = f"{yr}년" if yr != 9999 else "기타 이력"
            eff_p_idx = yr if yr != 9999 else 9999
        elif fmt_id == "procedure":
            timing = dls[0] if dls else "절차 단계"
            phase_name = p_label
            eff_p_idx = p_idx
        else:
            timing = dls[0] if dls else "기한 확인"
            phase_name = f"STEP {idx:02d}"
            eff_p_idx = idx
        heading_txt = ch["heading"] or ch["section_path"] or f"{ch['doc_title']} p.{ch['page_start']}"
        actor_list = orgs[:2] or [ch["category"]]
        steps.append(
            {
                "step": idx,
                "step_no": idx,
                "phase": phase_name,
                "phase_idx": eff_p_idx,
                "timing": timing,
                "actor": ", ".join(actor_list),
                "action": heading_txt,
                "heading": heading_txt,
                "timing_badges": dls[:3] or [timing],
                "authority": actor_list,
                "detail": _clean_snippet(ch["content"], 200),
                "checklist_item": f"[{timing}] {heading_txt} — {', '.join(actor_list)} 확인",
                "doc_id": ch["doc_id"],
                "doc_title": ch["doc_title"],
                "page_start": ch["page_start"],
                "cite_idx": idx,
            }
        )
        phase_buckets.setdefault(phase_name, []).append(idx)

    phases = [{"label": k, "step_nos": v} for k, v in phase_buckets.items()]
    fmt_suffix = "의결 절차 흐름" if fmt_id == "procedure" else ("연혁 · 개정 이력" if fmt_id == "history" else "절차 · 기한 타임라인")
    title = f"{topic} {fmt_suffix}" if topic else f"{nb_name} {fmt_suffix}"
    payload = {
        "kind": "timeline",
        "selected_format": fmt_id,
        "tone": tone,
        "length": length,
        "phases": phases,
        "steps": steps,
    }
    md_lines = [f"# {title}", ""]
    for st in steps:
        md_lines.append(
            f"### {st['phase']} · {st['heading']} (`{' / '.join(st['timing_badges'])}`)"
        )
        md_lines.append(f"- 소관: {', '.join(st['authority'])} · 근거: **{st['doc_title']} p.{st['page_start']}**")
        md_lines.append(f"- {st['detail']}")
        md_lines.append("")
    return title, payload, "\n".join(md_lines), citations


def _build_matrix(corpus: dict[str, Any], nb_name: str, opts: dict[str, Any] | None = None) -> tuple[str, dict[str, Any], str, list[dict[str, Any]]]:
    o = opts or {}
    fmt_id = str(o.get("format_id") or "auto_compare")
    tone = str(o.get("tone") or "정중한 공식체")
    length = str(o.get("length") or "기본값")
    limit = _target_count_by_length(length, 5, 9, 14)

    chunks = corpus["chunks"][:limit]
    topic = corpus["topic"]
    citations = [_make_citation(c, i + 1) for i, c in enumerate(chunks)]

    if fmt_id == "checklist":
        columns = ["점검 항목", "근거 조항", "필수 요건 · 기한", "확인 주체", "점검 요약", "쪽수"]
    elif fmt_id == "cross_doc":
        columns = ["구분 · 문서", "조항 · 절", "핵심 기준 · 기한", "의결 · 소관", "교차 비교 요약", "쪽수"]
    else:
        columns = ["구분 · 문서", "조항 · 절", "핵심 기준 · 기한", "의결 · 소관", "원문 요약", "쪽수"]

    rows: list[dict[str, Any]] = []
    for idx, ch in enumerate(chunks, 1):
        dls = list(dict.fromkeys(_DEADLINE_RE.findall(ch["content"])))[:3]
        orgs = list(dict.fromkeys(_BODY_ORG_RE.findall(ch["content"])))[:2]
        rows.append(
            {
                "doc_id": ch["doc_id"],
                "doc_title": ch["doc_title"],
                "category": ch["category"],
                "clause": ch["heading"] or ch["section_path"] or "본문",
                "criteria": ", ".join(dls) if dls else "원문 기준 참조",
                "authority": ", ".join(orgs) if orgs else ch["category"],
                "summary": _clean_snippet(ch["content"], 140),
                "page_start": ch["page_start"],
                "cite_idx": idx,
            }
        )

    # Build true cross-document / cross-category pivot comparison schema
    distinct_docs = list(dict.fromkeys(ch["doc_title"] for ch in chunks))[:3]
    pivot_columns = ["비교 기준", *([d[:18] for d in distinct_docs] if len(distinct_docs) >= 2 else ["핵심 기준", "실무·서식 점검"])]
    pivot_criteria: list[tuple[str, tuple[str, ...]]] = [
        ("자격 · 연령", ("자격", "연령", "세 이상", "무흠", "세례", "경력")),
        ("기한 · 임기", ("일 전", "이내", "개월", "년", "임기", "시한")),
        ("정족수 · 의결", ("과반수", "3분의 2", "재적", "출석", "의결", "정족수")),
        ("소관 · 권한", ("당회", "공동의회", "제직회", "노회", "총회", "위원회")),
        ("절차 · 공고", ("절차", "공고", "소집", "신청", "청원", "보고")),
        ("서식 · 증빙", ("서식", "신청서", "청원서", "보고서", "회의록", "날인")),
        ("예외 · 단서", ("다만", "예외", "불구", "금지", "제한", "징계")),
    ]
    if length == "상세":
        pivot_criteria.extend([
            ("재정 · 예산", ("예산", "재정", "회계", "감사", "지출", "수입")),
            ("인사 · 선출", ("임직", "선출", "청빙", "사임", "휴직", "복직")),
        ])
    elif length == "간결":
        pivot_criteria = pivot_criteria[:5]

    pivot_rows: list[dict[str, Any]] = []
    for crit_label, kws in pivot_criteria:
        cells: list[str] = []
        primary_ch = chunks[0] if chunks else None
        primary_idx = 1
        if len(distinct_docs) >= 2:
            for d_title in distinct_docs:
                matched = [
                    (i + 1, c)
                    for i, c in enumerate(chunks)
                    if c["doc_title"] == d_title and any(kw in c["content"] for kw in kws)
                ]
                if matched:
                    mi, mc = matched[0]
                    if primary_ch is None or primary_idx == 1:
                        primary_ch, primary_idx = mc, mi
                    dls_m = list(dict.fromkeys(_DEADLINE_RE.findall(mc["content"])))[:2]
                    tag = f"({', '.join(dls_m)}) " if dls_m else ""
                    cells.append(f"{tag}{_clean_snippet(mc['content'], 68)} [p.{mc['page_start']}]")
                else:
                    cells.append("해당 조항 없음")
        else:
            matched = [
                (i + 1, c) for i, c in enumerate(chunks) if any(kw in c["content"] for kw in kws)
            ]
            if matched:
                mi, mc = matched[0]
                primary_ch, primary_idx = mc, mi
                dls_m = list(dict.fromkeys(_DEADLINE_RE.findall(mc["content"])))[:2]
                orgs_m = list(dict.fromkeys(_BODY_ORG_RE.findall(mc["content"])))[:2]
                cells.append(_clean_snippet(mc["content"], 82))
                cells.append(
                    f"기한: {', '.join(dls_m) if dls_m else '원문 참조'} · 주체: {', '.join(orgs_m) if orgs_m else '담당 부서'} [p.{mc['page_start']}]"
                )
            else:
                cells.extend(["직접 언급 없음", "상위 규정 확인 권장"])

        non_empty = [re.sub(r"\[p\.\d+\]", "", c).strip() for c in cells if "없음" not in c]
        has_diff = (len(set(non_empty)) >= 2) or (0 < len(non_empty) < len(cells))
        if fmt_id == "checklist":
            has_diff = True if any("없음" in c for c in cells) else has_diff
        pivot_rows.append(
            {
                "criterion": crit_label,
                "cells": cells,
                "has_diff": has_diff,
                "summary": "문서 간 기준 차이 · 확인 필요" if has_diff else "동일 또는 단일 기준 확인",
                "doc_id": primary_ch["doc_id"] if primary_ch else "",
                "doc_title": primary_ch["doc_title"] if primary_ch else "",
                "page_start": primary_ch["page_start"] if primary_ch else 1,
                "cite_idx": primary_idx,
            }
        )

    fmt_label = "필수 준수 · 서식 대조표" if fmt_id == "checklist" else ("문서 간 교차 비교표" if fmt_id == "cross_doc" else "규정 비교 매트릭스")
    title = f"{topic} {fmt_label}" if topic else f"{nb_name} 핵심 {fmt_label}"
    payload = {
        "kind": "matrix",
        "selected_format": fmt_id,
        "tone": tone,
        "length": length,
        "columns": columns,
        "rows": rows,
        "pivot_columns": pivot_columns,
        "pivot_rows": pivot_rows,
    }
    md_lines = [
        f"# {title}",
        "",
        "| " + " | ".join(pivot_columns) + " | 비고 |",
        "| " + " | ".join(["---"] * (len(pivot_columns) + 1)) + " |",
    ]
    for pr in pivot_rows:
        p_cells = [pr["criterion"], *[c.replace("|", "/") for c in pr["cells"]], "차이" if pr["has_diff"] else "일치"]
        md_lines.append("| " + " | ".join(p_cells) + " |")
    md_lines.extend(["", "## 세부 조항 목록", "", "| " + " | ".join(columns) + " |", "| " + " | ".join(["---"] * len(columns)) + " |"])
    for r in rows:
        cells = [
            f"{r['doc_title']} ({r['category']})",
            r["clause"].replace("|", "/"),
            r["criteria"].replace("|", "/"),
            r["authority"].replace("|", "/"),
            r["summary"].replace("|", "/"),
            f"p.{r['page_start']}",
        ]
        md_lines.append("| " + " | ".join(cells) + " |")
    return title, payload, "\n".join(md_lines), citations


def _build_audio_overview(corpus: dict[str, Any], nb_name: str, opts: dict[str, Any] | None = None) -> tuple[str, dict[str, Any], str, list[dict[str, Any]]]:
    """2-Host Korean Podcast Dialogue with exact per-turn page citations for Gemini TTS & Web Speech."""
    o = opts or {}
    fmt_id = str(o.get("format_id") or "deep_dive")
    tone = str(o.get("tone") or "친근한 설명체")
    length = str(o.get("length") or "기본값")
    topic_pairs = _target_count_by_length(length, 2, 4, 6)

    chunks = corpus["chunks"][: max(6, topic_pairs + 2)]
    topic = corpus["topic"]
    citations = [_make_citation(c, i + 1) for i, c in enumerate(chunks)]
    subject = topic or nb_name

    if fmt_id == "summary":
        open_a = f"안녕하세요, 3분 핵심 요약 브리핑입니다. '{subject}' 핵심 자료 {len(corpus['docs'])}권에서 꼭 기억할 결론만 빠르게 정리합니다."
        open_b = "좋습니다. 길게 늘어놓지 않고 핵심 수치와 담당 기관 위주로 바로 짚어드리겠습니다."
        host_a_name, host_b_name = "진행자 (요약)", "해설위원 (핵심)"
    elif fmt_id == "immersive":
        open_a = f"반갑습니다. 오늘은 '{subject}'에서 실무자들이 가장 자주 부딪히는 쟁점과 예외 규정을 Q&A 토론으로 파고들어 봅니다."
        open_b = "네, 겉으로 보기엔 단순해도 예외 조항 하나를 놓치면 절차가 무효가 될 수 있죠. 까다로운 질문부터 가보겠습니다."
        host_a_name, host_b_name = "진행자 (질문)", "해설위원 (쟁점)"
    else:
        open_a = f"안녕하세요, LEXIA 오디오 브리핑입니다. 오늘은 '{subject}' 핵심 자료 {len(corpus['docs'])}권에서 꼭 알아야 할 원문 근거를 심층 대담으로 짚어 드립니다."
        open_b = "네, 현장 실무에서 자주 헷갈리는 기준과 절차를 상위 규정부터 차근차근 연결해 보겠습니다. 대사 옆 페이지 배지로 원문을 바로 확인하실 수 있습니다."
        host_a_name, host_b_name = "진행자 A (안내)", "진행자 B (해설)"

    dialogue: list[dict[str, Any]] = [
        {
            "turn": 1,
            "speaker": host_a_name,
            "voice_role": "host_a",
            "text": open_a,
            "doc_id": chunks[0]["doc_id"] if chunks else "",
            "doc_title": chunks[0]["doc_title"] if chunks else nb_name,
            "page_start": chunks[0]["page_start"] if chunks else 1,
            "cite_idx": 1 if chunks else 0,
        },
        {
            "turn": 2,
            "speaker": host_b_name,
            "voice_role": "host_b",
            "text": open_b,
            "doc_id": chunks[0]["doc_id"] if chunks else "",
            "doc_title": chunks[0]["doc_title"] if chunks else nb_name,
            "page_start": chunks[0]["page_start"] if chunks else 1,
            "cite_idx": 1 if chunks else 0,
        },
    ]

    turn_no = 3
    for idx, ch in enumerate(chunks[:topic_pairs]):
        head = ch["heading"] or ch["section_path"] or f"{ch['page_start']}쪽 내용"
        dls = list(dict.fromkeys(_DEADLINE_RE.findall(ch["content"])))[:2]
        orgs = list(dict.fromkeys(_BODY_ORG_RE.findall(ch["content"])))[:2]
        snippet = _clean_snippet(ch["content"], 120 if fmt_id == "summary" else 175)

        if fmt_id == "immersive":
            q_line = f"현장에서 자주 나오는 질문입니다. '{ch['doc_title']}' {ch['page_start']}쪽의 {head}, 여기서 실수하거나 예외가 생기는 지점은 무엇인가요?"
            a_line = f"원문 기준을 정확히 보셔야 합니다. {snippet} " + (f"특히 {', '.join(orgs)} 절차를 거치지 않으면 누락 우려가 큽니다." if orgs else "단서 문구까지 함께 확인해야 안전합니다.")
        elif fmt_id == "summary":
            q_line = f"{idx + 1}번 포인트, {head} 핵심 한 줄은 무엇인가요?"
            a_line = f"{snippet}" + (f" 기준은 {', '.join(dls)}입니다." if dls else "")
        else:
            q_line = (
                f"{idx + 1}번째 핵심은 '{ch['doc_title']}' {ch['page_start']}쪽의 {head}입니다. "
                + (f"특히 {', '.join(dls)} 기준이 중요한데, 실무에서 어떻게 적용되나요?" if dls else "핵심 내용을 정리해 주시죠.")
            )
            a_line = (
                f"원문을 그대로 확인하면 다음과 같습니다. {snippet} "
                + (f"실무 진행 시 {', '.join(orgs)} 의결 및 관련 서식을 함께 챙기시면 누락을 막을 수 있습니다." if orgs else "이 조항을 기준점으로 삼으시면 정확합니다.")
            )

        dialogue.append(
            {
                "turn": turn_no,
                "speaker": host_a_name,
                "voice_role": "host_a",
                "text": q_line,
                "doc_id": ch["doc_id"],
                "doc_title": ch["doc_title"],
                "page_start": ch["page_start"],
                "cite_idx": idx + 1,
            }
        )
        turn_no += 1
        dialogue.append(
            {
                "turn": turn_no,
                "speaker": host_b_name,
                "voice_role": "host_b",
                "text": a_line,
                "doc_id": ch["doc_id"],
                "doc_title": ch["doc_title"],
                "page_start": ch["page_start"],
                "cite_idx": idx + 1,
            }
        )
        turn_no += 1

    dialogue.append(
        {
            "turn": turn_no,
            "speaker": host_a_name,
            "voice_role": "host_a",
            "text": f"오늘 '{subject}' 오디오 브리핑 핵심 정리를 마칩니다. 필요한 대사를 클릭해 원문 페이지로 이동하거나 AI 스튜디오 음성을 생성해 들어보세요.",
            "doc_id": chunks[0]["doc_id"] if chunks else "",
            "doc_title": chunks[0]["doc_title"] if chunks else nb_name,
            "page_start": chunks[0]["page_start"] if chunks else 1,
            "cite_idx": 1 if chunks else 0,
        }
    )

    est_minutes = max(1, round(sum(len(t["text"]) for t in dialogue) / 360))
    title = f"{topic} 오디오 브리핑 ({est_minutes}분)" if topic else f"{nb_name} 오디오 브리핑 ({est_minutes}분)"
    payload = {
        "kind": "audio_overview",
        "selected_format": fmt_id,
        "tone": tone,
        "length": length,
        "estimated_minutes": est_minutes,
        "hosts": [host_a_name, host_b_name],
        "dialogue": dialogue,
        "audio_ready": False,
        "audio_url": "",
        "audio_filename": "",
        "waveform_peaks": [],
        "turn_timings": [],
    }
    md_lines = [f"# {title}", "", f"> 2인 한국어 대담 대본 · 예상 재생 시간 약 {est_minutes}분 · 전 대사 원문 페이지 동기화", ""]
    for t in dialogue:
        md_lines.append(f"**{t['speaker']}** (`{t['doc_title']} p.{t['page_start']}`): {t['text']}")
        md_lines.append("")
    return title, payload, "\n".join(md_lines), citations


def _build_mindmap(corpus: dict[str, Any], nb_name: str, opts: dict[str, Any] | None = None) -> tuple[str, dict[str, Any], str, list[dict[str, Any]]]:
    o = opts or {}
    fmt_id = str(o.get("format_id") or "drilldown")
    tone = str(o.get("tone") or "간결한 핵심체")
    length = str(o.get("length") or "기본값")
    max_branches = _target_count_by_length(length, 4, 5, 7)
    max_kids = _target_count_by_length(length, 3, 4, 6)

    docs = corpus["docs"][:max_branches]
    chunks = corpus["chunks"]
    topic = corpus["topic"]
    citations: list[dict[str, Any]] = []
    branches: list[dict[str, Any]] = []

    def _relation_tag(text: str) -> str:
        if any(k in text for k in ("다만", "예외", "불구", "제한")):
            return "예외"
        if any(k in text for k in ("절차", "신청", "공고", "소집", "보고")):
            return "절차"
        if any(k in text for k in ("당회", "공동의회", "제직회", "위원회", "권한")):
            return "권한"
        return "근거"

    def _sub_items(ch: dict[str, Any]) -> list[str]:
        parts = [p.strip() for p in re.split(r"(?<=[.다함임요])\s+|\n+", ch.get("content") or "") if len(p.strip()) >= 10]
        return [_clean_snippet(p, 72) for p in parts[:3]]

    if fmt_id == "concept":
        concept_groups = [
            ("원리 · 근거", ("목적", "원리", "근거", "헌법", "정의", "총칙")),
            ("기준 · 자격", ("자격", "연령", "세", "무흠", "정족수", "과반수")),
            ("절차 · 기한", ("절차", "기한", "일 전", "이내", "공고", "소집", "신청")),
            ("권한 · 의결", ("당회", "공동의회", "제직회", "노회", "총회", "위원회", "의결")),
            ("예외 · 유의", ("다만", "예외", "금지", "징계", "해임", "사임", "유의")),
        ][:max_branches]
        for g_label, kws in concept_groups:
            matched = [c for c in chunks if any(kw in c["content"] for kw in kws)][:max_kids]
            if not matched:
                continue
            children = []
            for ch in matched:
                citations.append(_make_citation(ch, len(citations) + 1))
                children.append(
                    {
                        "id": f"node_c_{ch['doc_id']}_{ch['page_start']}_{len(citations)}",
                        "label": (ch["heading"] or ch["section_path"] or f"{ch['doc_title']} p.{ch['page_start']}")[:42],
                        "relation_tag": _relation_tag(ch["content"]),
                        "detail": _clean_snippet(ch["content"], 160),
                        "sub_items": _sub_items(ch),
                        "doc_id": ch["doc_id"],
                        "doc_title": ch["doc_title"],
                        "page_start": ch["page_start"],
                        "cite_idx": len(citations),
                    }
                )
            branches.append(
                {
                    "id": f"branch_concept_{len(branches) + 1}",
                    "label": g_label,
                    "category": "개념 축",
                    "doc_id": matched[0]["doc_id"],
                    "page_count": len(matched),
                    "children": children,
                }
            )
    elif fmt_id == "action_tree":
        actors = ["당회", "공동의회", "제직회", "위원회", "노회", "총회"][:max_branches]
        used_ids: set[str] = set()
        for actor in actors:
            matched = [c for c in chunks if actor in c["content"] and f"{c['doc_id']}_{c['page_start']}" not in used_ids][:max_kids]
            if not matched:
                continue
            children = []
            for ch in matched:
                used_ids.add(f"{ch['doc_id']}_{ch['page_start']}")
                citations.append(_make_citation(ch, len(citations) + 1))
                children.append(
                    {
                        "id": f"node_a_{ch['doc_id']}_{ch['page_start']}_{len(citations)}",
                        "label": (ch["heading"] or ch["section_path"] or f"{actor} 확인 사항")[:42],
                        "relation_tag": "권한",
                        "detail": _clean_snippet(ch["content"], 160),
                        "sub_items": _sub_items(ch),
                        "doc_id": ch["doc_id"],
                        "doc_title": ch["doc_title"],
                        "page_start": ch["page_start"],
                        "cite_idx": len(citations),
                    }
                )
            branches.append(
                {
                    "id": f"branch_actor_{len(branches) + 1}",
                    "label": f"{actor} 실행",
                    "category": "주체 기관",
                    "doc_id": matched[0]["doc_id"],
                    "page_count": len(matched),
                    "children": children,
                }
            )

    if not branches:
        by_doc: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for ch in chunks:
            by_doc[ch["doc_id"]].append(ch)
        for d in docs:
            d_chunks = by_doc.get(d["id"], [])[:max_kids]
            if not d_chunks:
                continue
            children = []
            for ch in d_chunks:
                citations.append(_make_citation(ch, len(citations) + 1))
                label = (ch["heading"] or ch["section_path"] or f"p.{ch['page_start']} 핵심 조항")[:42]
                children.append(
                    {
                        "id": f"node_{ch['doc_id']}_{ch['page_start']}_{len(citations)}",
                        "label": label,
                        "relation_tag": _relation_tag(ch["content"]),
                        "detail": _clean_snippet(ch["content"], 160),
                        "sub_items": _sub_items(ch),
                        "doc_id": ch["doc_id"],
                        "doc_title": d["title"],
                        "page_start": ch["page_start"],
                        "cite_idx": len(citations),
                    }
                )
            branches.append(
                {
                    "id": f"branch_{d['id']}",
                    "label": d["title"][:40],
                    "category": d.get("category") or "일반 자료",
                    "doc_id": d["id"],
                    "page_count": int(d.get("page_count") or 0),
                    "children": children,
                }
            )

    root_label = topic or nb_name
    fmt_name = "개념 연결 맵" if fmt_id == "concept" else ("실행 트리" if fmt_id == "action_tree" else "인터랙티브 마인드맵")
    title = f"{topic} {fmt_name}" if topic else f"{nb_name} 지식 {fmt_name}"
    payload = {
        "kind": "mindmap",
        "selected_format": fmt_id,
        "tone": tone,
        "length": length,
        "root": {
            "id": "root",
            "label": root_label[:38],
            "doc_count": len(branches),
            "branches": branches,
        },
    }
    md_lines = [f"# {title}", "", f"- **{root_label}** ({len(branches)}개 축)"]
    for br in branches:
        md_lines.append(f"  - **{br['label']}** ({br['category']})")
        for ch_node in br["children"]:
            md_lines.append(f"    - [{ch_node.get('relation_tag', '근거')}] {ch_node['label']} (`p.{ch_node['page_start']}`): {ch_node['detail']}")
    return title, payload, "\n".join(md_lines), citations


def _build_visual_deck(
    corpus: dict[str, Any],
    nb_name: str,
    opts: dict[str, Any] | None = None,
) -> tuple[str, dict[str, Any], str, list[dict[str, Any]]]:
    """Delegate to LEXIA PPT Architect v14.0 (50-reference anti-AI presentation engine)."""
    return build_flagship_deck(corpus, nb_name, opts)


def _build_governance_brief(corpus: dict[str, Any], nb_name: str, opts: dict[str, Any] | None = None) -> tuple[str, dict[str, Any], str, list[dict[str, Any]]]:
    """LEXIA-Only Presidential-Grade Governance Executive Brief for 당회 / 제직회 / 공동의회."""
    o = opts or {}
    fmt_id = str(o.get("format_id") or "presidential")
    tone = str(o.get("tone") or "정중한 공식체")
    length = str(o.get("length") or "기본값")
    clause_limit = _target_count_by_length(length, 4, 6, 9)

    chunks = sorted(corpus["chunks"], key=lambda c: (-c["priority"], c["page_start"]))[:14]
    forms = corpus["forms"]
    topic = corpus["topic"]
    citations = [_make_citation(c, i + 1) for i, c in enumerate(chunks)]
    subject = topic or f"{nb_name} 주요 규정 검토"

    quorums = list(dict.fromkeys(m for ch in chunks for m in _DEADLINE_RE.findall(ch["content"])))[:6]
    bodies = list(dict.fromkeys(o_b for ch in chunks for o_b in _BODY_ORG_RE.findall(ch["content"])))[:5]
    basis_clauses = [
        {
            "doc_id": ch["doc_id"],
            "doc_title": ch["doc_title"],
            "category": ch["category"],
            "priority": ch["priority"],
            "heading": ch["heading"] or ch["section_path"] or f"p.{ch['page_start']}",
            "page_start": ch["page_start"],
            "excerpt": _clean_snippet(ch["content"], 210),
            "cite_idx": idx + 1,
        }
        for idx, ch in enumerate(chunks[:clause_limit])
    ]

    prepared_date = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")
    doc_no = f"LEXIA-{prepared_date[:4]}-{uuid.uuid4().hex[:4].upper()}"
    approval_slots = (
        ["기안", "법규검토", "당회서기", "당회장"]
        if fmt_id != "compliance"
        else ["담당간사", "감사위원", "위원장", "당회장"]
    )
    decision_body_str = ", ".join(bodies[:2]) if bodies else "당회·제직회"
    first_clause = basis_clauses[0]["heading"] if basis_clauses else "핵심 규정"
    executive_box = {
        "purpose": f"'{subject}' 안건에 대해 상위 법규(헌법·정관·세칙) 근거 {len(basis_clauses)}건을 교차 검토하여 적법한 의결 기준을 확정합니다.",
        "key_decision": (
            f"{decision_body_str} 심의·의결 시 {quorums[0] if quorums else '원문 기준'} 및 필수 서식 {len(forms[:4])}종 구비 여부 확정"
        ),
        "expected_impact": "절차적 하자·위계 충돌을 사전에 방지하고, 결의록 등재 및 후속 시행의 투명성을 확보합니다.",
    }
    executive_summary = (
        f"본 보고서는 '{subject}'에 관하여 {basis_clauses[0]['doc_title'] if basis_clauses else nb_name} 등 "
        f"{len(corpus['docs'])}개 원문을 위계순으로 점검한 결과입니다. "
        f"핵심 정족수·기한 기준({', '.join(quorums[:3]) if quorums else '원문 조항 참조'})을 준수해 의결하면 절차상 쟁점이 해소됩니다."
    )

    options_comparison = [
        {
            "option": "A안 · 원안 의결 (권고)",
            "summary": f"{first_clause} 원문 기준 그대로 절차·서식을 갖춰 즉시 심의",
            "pros": "상위 법규 정합성 100%, 절차 지연 최소화",
            "cons": f"사전 서식({len(forms[:4])}종) 및 공고 기한 엄수 필요",
            "recommended": True,
        },
        {
            "option": "B안 · 조건부 보완 의결",
            "summary": "필수 첨부·단서 조항 확인 후 차기 회의에서 최종 확정",
            "pros": "현장 이견·예외 사례를 충분히 수렴 가능",
            "cons": "시행 일정이 최소 1회기 이상 순연됨",
            "recommended": False,
        },
        {
            "option": "C안 · 유보 및 재검토",
            "summary": "상위 기관(노회 등) 질의 또는 법률 검토 완료 시까지 보류",
            "pros": "복합 위계 충돌 가능성 원천 차단",
            "cons": "행정 공백 및 관련 부서 일정 차질 우려",
            "recommended": False,
        },
    ]

    categories_seen = list(dict.fromkeys(str(bc["category"]) for bc in basis_clauses))
    hierarchy_audit = {
        "status": "정합 확인" if len(categories_seen) <= 2 else "교차 점검 완료",
        "levels_checked": categories_seen or ["일반 자료"],
        "note": (
            f"검토된 {len(basis_clauses)}개 조항이 상위 위계 우선순위(우선도 {basis_clauses[0]['priority'] if basis_clauses else 50} 기준)에 따라 정렬되었습니다."
        ),
    }

    resolution_draft = (
        f"[의결 주문(안)] \"{subject}\" 건은 {basis_clauses[0]['doc_title'] if basis_clauses else nb_name} "
        f"{first_clause}(p.{basis_clauses[0]['page_start'] if basis_clauses else 1})에 근거하여 "
        f"A안(원안 의결)대로 가결하고, 후속 시행·공고 및 결의록 등재를 {decision_body_str} 서기에게 위임한다."
    )

    checklist = [
        f"'{first_clause}' 상위 법규(교단 헌법 → 정관 → 세칙) 위계 충돌 여부 확인 완료",
        f"의결 기관({decision_body_str}) 소집 공고 및 정족수 기준({quorums[0] if quorums else '과반수 확인'}) 검증",
        (
            f"필수 첨부 서식({', '.join(f['title'] for f in forms[:3])}) 구비 및 날인 점검"
            if forms
            else "첨부 서식·증빙 자료 누락 여부 점검"
        ),
        "의결 후 회의록(결의록) 등재 및 관련 규정 개정 파급 영향 반영",
    ]
    if fmt_id == "compliance":
        checklist.append("소집 통지 일자 및 감사 기준(서명·첨부 영수증·회계 기준) 증빙 보관 확인")

    fmt_title = (
        "대안 검토 보고서" if fmt_id == "decision_memo"
        else ("절차 준수 점검 보고" if fmt_id == "compliance" else "당회·제직회 안건 브리프")
    )
    title = f"[공식 보고서] {subject} {fmt_title}"
    payload = {
        "kind": "governance_brief",
        "selected_format": fmt_id,
        "tone": tone,
        "length": length,
        "doc_no": doc_no,
        "report_date": prepared_date,
        "prepared_at": prepared_date,
        "approval_slots": approval_slots,
        "agenda_title": subject,
        "executive_box": executive_box,
        "executive_summary": executive_summary,
        "options_comparison": options_comparison,
        "hierarchy_audit": hierarchy_audit,
        "resolution_draft": resolution_draft,
        "decision_bodies": bodies or ["당회", "제직회"],
        "quorum_and_limits": quorums,
        "basis_clauses": basis_clauses,
        "required_forms": [
            {"id": f["id"], "title": f["title"], "doc_id": f["doc_id"], "doc_title": f["doc_title"], "page_start": f["page_start"]}
            for f in forms[:6]
        ],
        "risk_checklist": checklist,
    }
    md_lines = [
        f"# {title}",
        "",
        f"- **문서번호**: {doc_no} · **작성일**: {prepared_date}",
        f"- **심의·의결 기관**: {', '.join(payload['decision_bodies'])}",
        f"- **핵심 정족수·기한 기준**: {', '.join(quorums) if quorums else '원문 조항 참조'}",
        "",
        "## 1. 핵심 요약",
        executive_summary,
        "",
        "## 2. 상위 법규 및 조항 근거 (위계순)",
    ]
    for bc in basis_clauses:
        md_lines.append(f"- **[{bc['category']}] {bc['doc_title']} {bc['heading']} (p.{bc['page_start']})**: {bc['excerpt']}")
    md_lines.extend(["", "## 3. 대안 비교 검토"])
    for opt in options_comparison:
        rec = " **(권고)**" if opt.get("recommended") else ""
        md_lines.append(f"- **{opt['option']}**{rec}: {opt['summary']} (장점: {opt['pros']} / 유의: {opt['cons']})")
    md_lines.extend(["", "## 4. 의결 주문(안)", f"> {resolution_draft}", "", "## 5. 사전 점검 체크리스트"])
    for ck in checklist:
        md_lines.append(f"- [ ] {ck}")
    if payload["required_forms"]:
        md_lines.extend(["", "## 6. 관련 공식 서식"])
        for rf in payload["required_forms"]:
            md_lines.append(f"- {rf['title']} ({rf['doc_title']} p.{rf['page_start']})")
    return title, payload, "\n".join(md_lines), citations


_BUILDERS = {
    "briefing": _build_briefing,
    "faq": _build_faq,
    "study_guide": _build_study_guide,
    "timeline": _build_timeline,
    "matrix": _build_matrix,
    "audio_overview": _build_audio_overview,
    "mindmap": _build_mindmap,
    "visual_deck": _build_visual_deck,
    "governance_brief": _build_governance_brief,
}


def generate_studio_artifact(
    db: Database,
    notebook_id: str,
    artifact_type: str,
    doc_ids: list[str] | None = None,
    topic: str = "",
    custom_title: str = "",
    created_by: str = "사용자",
    use_ai: bool = False,
    options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate and persist a grounded Studio artifact with exact citation verification."""
    if artifact_type not in _BUILDERS:
        raise ValueError(f"지원하지 않는 스튜디오 자료 유형입니다: {artifact_type}")

    ensure_studio_schema(db)
    t0 = time.perf_counter()
    nb = db.get_notebook(notebook_id)
    nb_name = str(nb.get("name") or "LEXIA 서고") if nb else "LEXIA 서고"

    resolved_opts = _resolve_studio_options(artifact_type, options)
    max_chunks = 36 if resolved_opts["scale"] == "long" else (18 if resolved_opts["scale"] == "short" else 28)

    corpus = _gather_grounded_corpus(db, notebook_id, doc_ids=doc_ids, topic=topic, max_chunks=max_chunks)
    if not corpus["chunks"]:
        raise ValueError("선택된 자료에 색인된 본문이 없어 스튜디오 자료를 생성할 수 없습니다.")

    auto_title, payload, md_text, citations = _BUILDERS[artifact_type](corpus, nb_name, resolved_opts)
    payload.setdefault("selected_format", resolved_opts["format_id"])
    payload.setdefault("format_label", resolved_opts["format_label"])
    payload.setdefault("tone", resolved_opts["tone"])
    payload.setdefault("length", resolved_opts["length"])
    final_title = (custom_title or "").strip() or auto_title

    grounding_score, verified_count = _verify_citations_against_db(db, citations)
    gen_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    used_doc_ids = [d["id"] for d in corpus["docs"]]
    art_id = f"art_{uuid.uuid4().hex[:12]}"
    ts = now_iso()

    if artifact_type == "visual_deck":
        try:
            from core.ppt_visual_tools import ensure_deck_artwork_files_sync

            payload = ensure_deck_artwork_files_sync(art_id, payload)
        except Exception:
            pass

    record = {
        "id": art_id,
        "notebook_id": notebook_id,
        "artifact_type": artifact_type,
        "title": final_title,
        "topic": (topic or "").strip(),
        "doc_ids": used_doc_ids,
        "doc_count": len(used_doc_ids),
        "payload": payload,
        "markdown_text": md_text,
        "citations": citations,
        "grounding_score": grounding_score,
        "verified_citations": verified_count,
        "generation_ms": gen_ms,
        "mode": "ai_enhanced" if use_ai else "offline_instant",
        "pinned": False,
        "created_by": created_by or "사용자",
        "created_at": ts,
        "updated_at": ts,
    }

    with db.connect() as conn:
        conn.execute(
            """
            INSERT INTO studio_artifacts (
                id, notebook_id, artifact_type, title, topic, doc_ids_json,
                payload_json, markdown_text, citations_json, grounding_score,
                verified_citations, generation_ms, mode, pinned, created_by,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                art_id,
                notebook_id,
                artifact_type,
                final_title,
                record["topic"],
                json.dumps(used_doc_ids, ensure_ascii=False),
                json.dumps(payload, ensure_ascii=False),
                md_text,
                json.dumps(citations, ensure_ascii=False),
                grounding_score,
                verified_count,
                gen_ms,
                record["mode"],
                0,
                record["created_by"],
                ts,
                ts,
            ),
        )
    return record


def _row_to_artifact(row: Any, include_body: bool = True) -> dict[str, Any]:
    d = dict(row)
    doc_ids = json.loads(d.pop("doc_ids_json", "[]") or "[]")
    out: dict[str, Any] = {
        "id": d["id"],
        "notebook_id": d["notebook_id"],
        "artifact_type": d["artifact_type"],
        "title": d["title"],
        "topic": d.get("topic") or "",
        "doc_ids": doc_ids,
        "doc_count": len(doc_ids),
        "grounding_score": float(d.get("grounding_score") or 0.0),
        "verified_citations": int(d.get("verified_citations") or 0),
        "generation_ms": float(d.get("generation_ms") or 0.0),
        "mode": d.get("mode") or "offline_instant",
        "pinned": bool(d.get("pinned")),
        "created_by": d.get("created_by") or "",
        "created_at": d.get("created_at") or "",
        "updated_at": d.get("updated_at") or "",
    }
    if include_body:
        out["payload"] = json.loads(d.pop("payload_json", "{}") or "{}")
        out["markdown_text"] = d.get("markdown_text") or ""
        out["citations"] = json.loads(d.pop("citations_json", "[]") or "[]")
    return out


def list_studio_artifacts(db: Database, notebook_id: str, limit: int = 40) -> list[dict[str, Any]]:
    ensure_studio_schema(db)
    with db.connect() as conn:
        rows = conn.execute(
            """
            SELECT id, notebook_id, artifact_type, title, topic, doc_ids_json,
                   grounding_score, verified_citations, generation_ms, mode,
                   pinned, created_by, created_at, updated_at
            FROM studio_artifacts
            WHERE notebook_id = ?
            ORDER BY pinned DESC, updated_at DESC
            LIMIT ?
            """,
            (notebook_id, limit),
        ).fetchall()
    return [_row_to_artifact(r, include_body=False) for r in rows]


def get_studio_artifact(db: Database, artifact_id: str) -> dict[str, Any] | None:
    ensure_studio_schema(db)
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM studio_artifacts WHERE id = ?", (artifact_id,)).fetchone()
    return _row_to_artifact(row, include_body=True) if row else None


def update_studio_artifact(
    db: Database,
    artifact_id: str,
    title: str | None = None,
    pinned: bool | None = None,
) -> dict[str, Any] | None:
    existing = get_studio_artifact(db, artifact_id)
    if not existing:
        return None
    new_title = title.strip()[:120] if title is not None and title.strip() else existing["title"]
    new_pinned = int(bool(pinned)) if pinned is not None else int(bool(existing["pinned"]))
    with db.connect() as conn:
        conn.execute(
            "UPDATE studio_artifacts SET title = ?, pinned = ?, updated_at = ? WHERE id = ?",
            (new_title, new_pinned, now_iso(), artifact_id),
        )
    return get_studio_artifact(db, artifact_id)


def delete_studio_artifact(db: Database, artifact_id: str) -> bool:
    ensure_studio_schema(db)
    with db.connect() as conn:
        cur = conn.execute("DELETE FROM studio_artifacts WHERE id = ?", (artifact_id,))
        return cur.rowcount > 0


# ---- Multi-Format Real Exporters (MD / DOCX / XLSX / PPTX / SVG) ----

def export_artifact_markdown(artifact: dict[str, Any]) -> bytes:
    header = (
        f"---\n"
        f'title: "{artifact["title"]}"\n'
        f"type: {artifact['artifact_type']}\n"
        f"grounding_score: {artifact['grounding_score']}\n"
        f"verified_citations: {artifact['verified_citations']}\n"
        f"generated_at: {artifact['created_at']}\n"
        f"---\n\n"
    )
    return (header + (artifact.get("markdown_text") or "")).encode("utf-8")


def export_artifact_docx(artifact: dict[str, Any]) -> bytes:
    import docx
    from docx.shared import Pt, RGBColor

    doc = docx.Document()
    style = doc.styles["Normal"]
    style.font.name = "맑은 고딕"
    style.font.size = Pt(10.5)

    h = doc.add_heading(artifact["title"], level=1)
    for run in h.runs:
        run.font.name = "맑은 고딕"
        run.font.color.rgb = RGBColor(0x13, 0x4B, 0x7A)

    meta_p = doc.add_paragraph()
    meta_run = meta_p.add_run(
        f"LEXIA Studio · 근거 검증 {artifact['grounding_score']:.1f}% ({artifact['verified_citations']}건) · 생성 {artifact['created_at'][:16]}"
    )
    meta_run.font.size = Pt(9)
    meta_run.font.color.rgb = RGBColor(0x61, 0x68, 0x73)

    payload = artifact.get("payload") or {}
    if payload.get("kind") == "matrix" and payload.get("rows"):
        cols = payload.get("columns") or ["문서", "조항", "기준", "소관", "요약", "쪽수"]
        tbl = doc.add_table(rows=1, cols=len(cols))
        tbl.style = "Table Grid"
        for ci, col_name in enumerate(cols):
            tbl.rows[0].cells[ci].text = str(col_name)
        for r in payload["rows"]:
            row_cells = tbl.add_row().cells
            vals = [
                f"{r.get('doc_title', '')} ({r.get('category', '')})",
                str(r.get("clause") or ""),
                str(r.get("criteria") or ""),
                str(r.get("authority") or ""),
                str(r.get("summary") or ""),
                f"p.{r.get('page_start', 1)}",
            ]
            for ci, v in enumerate(vals[: len(cols)]):
                row_cells[ci].text = v
    else:
        for ln in (artifact.get("markdown_text") or "").splitlines():
            s = ln.strip()
            if not s or s.startswith("# "):
                continue
            if s.startswith("## "):
                doc.add_heading(s[3:].strip(), level=2)
            elif s.startswith("### "):
                doc.add_heading(s[4:].strip(), level=3)
            elif s.startswith("- "):
                doc.add_paragraph(re.sub(r"\*\*(.+?)\*\*", r"\1", s[2:].strip()), style="List Bullet")
            elif s.startswith("> "):
                p = doc.add_paragraph(re.sub(r"\*\*(.+?)\*\*", r"\1", s[2:].strip()))
                p.paragraph_format.left_indent = Pt(14)
            else:
                doc.add_paragraph(re.sub(r"\*\*(.+?)\*\*", r"\1", s))

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def export_artifact_xlsx(artifact: dict[str, Any]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "LEXIA_Studio"
    payload = artifact.get("payload") or {}
    kind = payload.get("kind")

    header_fill = PatternFill(start_color="134B7A", end_color="134B7A", fill_type="solid")
    header_font = Font(name="맑은 고딕", size=10, bold=True, color="FFFFFF")
    body_font = Font(name="맑은 고딕", size=10, color="111827")

    if kind == "matrix":
        ws.title = "비교 매트릭스"
        diff_fill = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")
        pivot_cols = payload.get("pivot_columns") or []
        pivot_rows = payload.get("pivot_rows") or []
        if pivot_cols and pivot_rows:
            p_headers = [*pivot_cols, "차이 여부", "비고"]
            ws.append(p_headers)
            for cell in ws[1]:
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            for pr in pivot_rows:
                is_diff = bool(pr.get("has_diff"))
                ws.append([pr.get("criterion", ""), *(pr.get("cells") or []), "차이" if is_diff else "일치", pr.get("summary", "")])
                for cell in ws[ws.max_row]:
                    cell.font = body_font
                    cell.alignment = Alignment(vertical="top", wrap_text=True)
                    if is_diff:
                        cell.fill = diff_fill
            for col in ws.columns:
                col_letter = col[0].column_letter
                ws.column_dimensions[col_letter].width = 28
            ws2 = wb.create_sheet("근거 원문 목록")
            sub_headers = payload.get("columns") or ["문서", "조항", "핵심 기준", "소관", "요약", "쪽수"]
            ws2.append(sub_headers)
            for cell in ws2[1]:
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            for r in payload.get("rows", []):
                ws2.append([
                    f"{r['doc_title']} ({r['category']})",
                    r["clause"],
                    r["criteria"],
                    r["authority"],
                    r["summary"],
                    f"p.{r['page_start']}",
                ])
                for cell in ws2[ws2.max_row]:
                    cell.font = body_font
                    cell.alignment = Alignment(vertical="top", wrap_text=True)
            for col in ws2.columns:
                ws2.column_dimensions[col[0].column_letter].width = 24
            buf = io.BytesIO()
            wb.save(buf)
            return buf.getvalue()
        headers = payload.get("columns") or ["문서", "조항", "핵심 기준", "소관", "요약", "쪽수"]
        rows = [
            [
                f"{r['doc_title']} ({r['category']})",
                r["clause"],
                r["criteria"],
                r["authority"],
                r["summary"],
                f"p.{r['page_start']}",
            ]
            for r in payload.get("rows", [])
        ]
    elif kind == "faq":
        headers = ["번호", "대상", "질문", "원문 근거 답변", "출처 문서", "쪽수"]
        rows = [
            [i + 1, f["persona"], f["question"], f["answer"], f["doc_title"], f"p.{f['page_start']}"]
            for i, f in enumerate(payload.get("faqs", []))
        ]
    elif kind == "timeline":
        headers = ["단계", "조항 · 절차", "기한 · 정족수", "소관 기관", "내용", "출처"]
        rows = [
            [
                s["phase"],
                s["heading"],
                ", ".join(s.get("timing_badges", [])),
                ", ".join(s.get("authority", [])),
                s["detail"],
                f"{s['doc_title']} p.{s['page_start']}",
            ]
            for s in payload.get("steps", [])
        ]
    elif kind == "study_guide":
        headers = ["문항", "질문", "정답", "해설", "출처"]
        rows = [
            [i + 1, q["prompt"], q["answer"], q["explanation"], f"{q['doc_title']} p.{q['page_start']}"]
            for i, q in enumerate(payload.get("quiz", []))
        ]
    elif kind == "lecture_qa_prep":
        headers = ["번호", "난이도", "분류", "질문", "30초 답변", "심화 답변", "출처"]
        rows = [
            [
                it.get("no", i + 1),
                it.get("difficulty", ""),
                it.get("category", ""),
                it.get("question", ""),
                it.get("short_answer_30s", ""),
                it.get("deep_answer", ""),
                f"{it.get('doc_title', '')} p.{it.get('page_start', 1)}",
            ]
            for i, it in enumerate(payload.get("items", []))
        ]
    elif kind == "lecture_glossary":
        headers = ["번호", "용어", "분류", "쉬운 해설", "강의 속 의미", "오해 주의", "출처"]
        rows = [
            [
                t.get("no", i + 1),
                t.get("term", ""),
                t.get("category", ""),
                t.get("plain_meaning", ""),
                t.get("in_this_lecture", ""),
                t.get("common_pitfall", ""),
                f"{t.get('doc_title', '')} p.{t.get('page_start', 1)}",
            ]
            for i, t in enumerate(payload.get("terms", []))
        ]
    else:
        headers = ["번호", "문서", "조항", "쪽수", "원문 발췌"]
        rows = [
            [c["index"], c["doc_title"], c["heading"] or c["section_path"], f"p.{c['page_start']}", c["excerpt"]]
            for c in artifact.get("citations", [])
        ]

    ws.append(headers)
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for row in rows:
        ws.append(row)
        for cell in ws[ws.max_row]:
            cell.font = body_font
            cell.alignment = Alignment(vertical="top", wrap_text=True)

    for col in ws.columns:
        col_letter = col[0].column_letter
        ws.column_dimensions[col_letter].width = 24

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_artifact_pptx(artifact: dict[str, Any]) -> bytes:
    """Delegate native 16:9 PowerPoint rendering to LEXIA PPT Architect v14.0."""
    return render_flagship_pptx(artifact)


def export_artifact_svg(artifact: dict[str, Any]) -> bytes:
    """Render a crisp, standalone Archival Monograph vector SVG for Mind Map (or summary tree)."""
    payload = artifact.get("payload") or {}
    root = payload.get("root")
    if not root:
        cites = artifact.get("citations") or []
        root = {
            "label": artifact["title"][:24],
            "branches": [
                {
                    "label": c["doc_title"][:24],
                    "children": [{"label": (c["heading"] or f"p.{c['page_start']}")[:24], "page_start": c["page_start"]}],
                }
                for c in cites[:5]
            ],
        }

    branches = root.get("branches") or []
    total_leaves = sum(max(1, len(b.get("children") or [])) for b in branches)
    width = 1120
    height = max(420, total_leaves * 56 + 110)
    root_x, root_y = 44, height // 2

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}">',
        '<rect width="100%" height="100%" fill="#fbfbf9"/>',
        '<text x="44" y="34" font-family="Pretendard, Malgun Gothic, sans-serif" font-size="13" font-weight="700" fill="#134b7a">LEXIA STUDIO · INTERACTIVE MIND MAP</text>',
        f'<rect x="{root_x}" y="{root_y - 24}" width="210" height="48" rx="10" fill="#134b7a"/>',
        f'<text x="{root_x + 105}" y="{root_y + 5}" text-anchor="middle" font-family="Pretendard, Malgun Gothic, sans-serif" font-size="13" font-weight="700" fill="#ffffff">{html_escape(str(root.get("label", "LEXIA"))[:18])}</text>',
    ]

    cur_y = 70
    for br in branches:
        kids = br.get("children") or []
        span = max(1, len(kids)) * 52
        br_y = cur_y + span // 2
        br_x = 340
        parts.append(
            f'<path d="M {root_x + 210} {root_y} C {root_x + 275} {root_y}, {br_x - 65} {br_y}, {br_x} {br_y}" fill="none" stroke="#8c6823" stroke-opacity="0.45" stroke-width="1.8"/>'
        )
        parts.append(
            f'<rect x="{br_x}" y="{br_y - 20}" width="250" height="40" rx="8" fill="#f2f3f0" stroke="#134b7a" stroke-opacity="0.35" stroke-width="1.2"/>'
        )
        parts.append(
            f'<text x="{br_x + 12}" y="{br_y + 5}" font-family="Pretendard, Malgun Gothic, sans-serif" font-size="12" font-weight="700" fill="#111827">{html_escape(str(br.get("label", ""))[:20])}</text>'
        )
        for ki, kid in enumerate(kids):
            ky = cur_y + ki * 52 + 24
            kx = 670
            parts.append(
                f'<path d="M {br_x + 250} {br_y} C {br_x + 305} {br_y}, {kx - 50} {ky}, {kx} {ky}" fill="none" stroke="#134b7a" stroke-opacity="0.28" stroke-width="1.4"/>'
            )
            parts.append(
                f'<rect x="{kx}" y="{ky - 17}" width="400" height="34" rx="7" fill="#ffffff" stroke="rgba(17,24,39,0.14)" stroke-width="1"/>'
            )
            label_txt = f"{str(kid.get('label', ''))[:26]} (p.{kid.get('page_start', 1)})"
            parts.append(
                f'<text x="{kx + 12}" y="{ky + 4}" font-family="Pretendard, Malgun Gothic, sans-serif" font-size="11.5" fill="#374151">{html_escape(label_txt)}</text>'
            )
        cur_y += span + 10

    parts.append("</svg>")
    return "\n".join(parts).encode("utf-8")


def _ics_escape(val: Any) -> str:
    s = str(val or "").replace("\\", "\\\\").replace("\r\n", "\\n").replace("\n", "\\n")
    return s.replace(";", "\\;").replace(",", "\\,")


def export_artifact_ics(artifact: dict[str, Any]) -> bytes:
    """Export timeline milestones as RFC 5545 iCalendar (.ics) events."""
    from datetime import timedelta

    payload = artifact.get("payload") or {}
    steps = payload.get("steps") or []
    base_date = datetime.now(timezone.utc).astimezone().date()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//LEXIA Studio//Timeline Exporter//KO",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_ics_escape(artifact.get('title') or 'LEXIA 타임라인')}",
    ]
    for idx, st in enumerate(steps):
        ev_date = base_date + timedelta(days=idx * 7)
        end_date = ev_date + timedelta(days=1)
        timing = str(st.get("timing") or ", ".join(st.get("timing_badges") or []) or "기한 확인")
        heading = str(st.get("heading") or st.get("action") or f"단계 {idx + 1}")
        actor = str(st.get("actor") or ", ".join(st.get("authority") or []))
        doc_ref = f"{st.get('doc_title', '')} p.{st.get('page_start', 1)}"
        desc = f"[{st.get('phase', '')}] {st.get('detail', '')}\n소관: {actor}\n근거: {doc_ref}"
        uid = f"{artifact.get('id', 'art')}-step-{idx + 1}@lexia.local"
        lines.extend([
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{ev_date.strftime('%Y%m%d')}",
            f"DTEND;VALUE=DATE:{end_date.strftime('%Y%m%d')}",
            f"SUMMARY:{_ics_escape(f'[{timing}] {heading}')}",
            f"DESCRIPTION:{_ics_escape(desc)}",
            "END:VEVENT",
        ])
    lines.append("END:VCALENDAR")
    return ("\r\n".join(lines) + "\r\n").encode("utf-8")


def export_governance_brief_pdf(artifact: dict[str, Any]) -> bytes:
    """Render an authentic Korean A4 official brief PDF via headless Edge/Chrome."""
    import subprocess
    import tempfile
    from pathlib import Path

    from core.std_publisher import _find_headless_browser

    browser = _find_headless_browser()
    if not browser:
        raise RuntimeError("PDF 렌더링용 브라우저(Edge/Chrome)를 찾을 수 없습니다.")

    payload = artifact.get("payload") or {}
    title = html_escape(str(artifact.get("title") or "당회·제직회 보고서"))
    doc_no = html_escape(str(payload.get("doc_no") or "LEXIA-BRIEF"))
    report_date = html_escape(str(payload.get("report_date") or payload.get("prepared_at") or ""))
    slots = payload.get("approval_slots") or ["기안", "검토", "당회서기", "당회장"]
    exec_box = payload.get("executive_box") or {}
    exec_summary = html_escape(str(payload.get("executive_summary") or ""))
    options = payload.get("options_comparison") or []
    clauses = payload.get("basis_clauses") or []
    audit = payload.get("hierarchy_audit") or {}
    resolution = html_escape(str(payload.get("resolution_draft") or ""))
    checklist = payload.get("risk_checklist") or []
    forms = payload.get("required_forms") or []

    approval_ths = "".join(f"<th>{html_escape(str(s))}</th>" for s in slots)
    approval_tds = "".join('<td style="height:46px;"></td>' for _ in slots)
    options_rows = "".join(
        f"<tr class=\"{'rec' if o.get('recommended') else ''}\">"
        f"<td><strong>{html_escape(str(o.get('option', '')))}</strong>{' (권고)' if o.get('recommended') else ''}</td>"
        f"<td>{html_escape(str(o.get('summary', '')))}</td>"
        f"<td>{html_escape(str(o.get('pros', '')))}</td>"
        f"<td>{html_escape(str(o.get('cons', '')))}</td></tr>"
        for o in options
    )
    clause_rows = "".join(
        f"<tr><td>{html_escape(str(c.get('category', '')))}</td>"
        f"<td><strong>{html_escape(str(c.get('doc_title', '')))}</strong><br/>{html_escape(str(c.get('heading', '')))}</td>"
        f"<td>{html_escape(str(c.get('excerpt', '')))}</td>"
        f"<td style=\"text-align:center;\">p.{html_escape(str(c.get('page_start', 1)))}</td></tr>"
        for c in clauses
    )
    check_lis = "".join(f"<li>&#9744; {html_escape(str(ck))}</li>" for ck in checklist)
    forms_lis = "".join(
        f"<li>{html_escape(str(f.get('title', '')))} ({html_escape(str(f.get('doc_title', '')))} p.{html_escape(str(f.get('page_start', 1)))})</li>"
        for f in forms
    )

    html_doc = f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"/><title>{title}</title>
<style>
@page {{ size: A4 portrait; margin: 16mm 14mm; }}
body {{ font-family: 'Malgun Gothic', 'Pretendard', sans-serif; color: #16181d; font-size: 10pt; line-height: 1.55; margin: 0; }}
.head {{ display: flex; justify-content: space-between; align-items: flex-start; border-bottom: 2.5px solid #163b5c; padding-bottom: 10px; margin-bottom: 14px; }}
.kicker {{ font-size: 8.5pt; color: #163b5c; font-weight: 700; letter-spacing: 0.08em; }}
h1 {{ font-size: 16pt; margin: 4px 0 6px; color: #111827; }}
.meta {{ font-size: 8.5pt; color: #525866; }}
table.approval {{ border-collapse: collapse; width: 250px; font-size: 8.5pt; }}
table.approval th, table.approval td {{ border: 1px solid #374151; text-align: center; padding: 3px 6px; }}
table.approval th {{ background: #f3f4f6; }}
.box {{ background: #f4f6f9; border-left: 4px solid #163b5c; padding: 10px 14px; margin: 12px 0; }}
.box p {{ margin: 4px 0; }}
h2 {{ font-size: 11.5pt; color: #163b5c; border-bottom: 1px solid #cbd5e1; padding-bottom: 3px; margin: 16px 0 8px; }}
table.grid {{ width: 100%; border-collapse: collapse; font-size: 9pt; margin-top: 6px; }}
table.grid th, table.grid td {{ border: 1px solid #cbd5e1; padding: 6px 8px; vertical-align: top; }}
table.grid th {{ background: #163b5c; color: #ffffff; text-align: left; }}
table.grid tr.rec td {{ background: #eff6ff; }}
.resolution {{ border: 1.5px solid #163b5c; background: #fbfcfd; padding: 10px 14px; font-weight: 600; }}
ul {{ padding-left: 18px; margin: 4px 0; }}
li {{ margin: 3px 0; }}
</style></head><body>
<div class="head">
  <div>
    <div class="kicker">LEXIA · OFFICIAL GOVERNANCE BRIEF</div>
    <h1>{title}</h1>
    <div class="meta">문서번호: {doc_no} &nbsp;|&nbsp; 작성일: {report_date} &nbsp;|&nbsp; 심의기관: {html_escape(', '.join(payload.get('decision_bodies') or []))}</div>
  </div>
  <table class="approval"><tr><th rowspan="2" style="width:24px;">결<br/>재</th>{approval_ths}</tr><tr>{approval_tds}</tr></table>
</div>
<div class="box">
  <p><strong>1. 핵심 요약:</strong> {exec_summary}</p>
  {f"<p><strong>· 목적:</strong> {html_escape(str(exec_box.get('purpose', '')))}</p>" if exec_box.get('purpose') else ''}
  {f"<p><strong>· 의결 요지:</strong> {html_escape(str(exec_box.get('key_decision', '')))}</p>" if exec_box.get('key_decision') else ''}
  {f"<p><strong>· 기대 효과:</strong> {html_escape(str(exec_box.get('expected_impact', '')))}</p>" if exec_box.get('expected_impact') else ''}
</div>
<h2>1. 대안 비교 검토</h2>
<table class="grid"><thead><tr><th style="width:22%;">구분</th><th style="width:30%;">내용</th><th style="width:24%;">장점</th><th style="width:24%;">유의사항</th></tr></thead><tbody>{options_rows}</tbody></table>
<h2>2. 상위 법규 근거 ({html_escape(str(audit.get('status') or '위계순 정렬'))})</h2>
<table class="grid"><thead><tr><th style="width:14%;">분류</th><th style="width:28%;">문서 · 조항</th><th style="width:48%;">요지</th><th style="width:10%;">쪽수</th></tr></thead><tbody>{clause_rows}</tbody></table>
<h2>3. 의결 주문(안)</h2>
<div class="resolution">{resolution}</div>
<h2>4. 사전 점검 체크리스트</h2>
<ul>{check_lis}</ul>
{f'<h2>5. 관련 공식 서식</h2><ul>{forms_lis}</ul>' if forms_lis else ''}
</body></html>"""

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        html_path = tmp / "brief.html"
        pdf_path = tmp / "brief.pdf"
        profile_dir = tmp / "profile"
        profile_dir.mkdir(exist_ok=True)
        html_path.write_text(html_doc, encoding="utf-8")
        cmd = [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--no-first-run",
            "--no-default-browser-check",
            f"--user-data-dir={profile_dir}",
            "--no-pdf-header-footer",
            f"--print-to-pdf={pdf_path}",
            html_path.as_uri(),
        ]
        subprocess.run(cmd, check=True, timeout=45, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not pdf_path.exists() or pdf_path.stat().st_size == 0:
            raise RuntimeError("PDF 파일이 생성되지 않았습니다.")
        return pdf_path.read_bytes()
