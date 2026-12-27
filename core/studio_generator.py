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
        "exports": ["md", "docx", "xlsx"],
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
        "exports": ["md", "docx", "xlsx"],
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
        "exports": ["md", "docx"],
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
        "exports": ["pptx", "md", "docx"],
    },
    {
        "id": "governance_brief",
        "label": "당회·제직회 보고서",
        "short_label": "당회 보고",
        "desc": "안건·상위 법규·정족수·서식·파급 리스크 공식 보고서",
        "badge": "LEXIA 전용",
        "exports": ["docx", "md", "pptx"],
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
                    (notebook_id, d["id"], per_doc_quota * 2),
                ).fetchall()
                added_for_doc = 0
                for r in rows:
                    if len(chunks) >= max_chunks or added_for_doc >= per_doc_quota:
                        break
                    key = (str(r["doc_id"]), int(r["page_start"]), str(r["heading"] or "").strip())
                    if key in seen_keys:
                        continue
                    seen_keys.add(key)
                    chunks.append(
                        {
                            "chunk_id": int(r["id"]),
                            "doc_id": str(r["doc_id"]),
                            "doc_title": str(d.get("title") or r["doc_id"]),
                            "category": str(d.get("category") or "일반 자료"),
                            "priority": int(d.get("priority") or 50),
                            "page_start": int(r["page_start"]),
                            "page_end": int(r["page_end"]),
                            "heading": str(r["heading"] or "").strip(),
                            "section_path": str(r["section_path"] or "").strip(),
                            "content": _reflow_korean_text(str(r["content"] or "")),
                            "chunk_type": str(r["chunk_type"] or "clause"),
                        }
                    )
                    added_for_doc += 1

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

SLIDE_THEMES: dict[str, dict[str, str]] = {
    "keynote_ivory": {
        "id": "keynote_ivory",
        "label": "에디토리얼 아이보리",
        "bg": "#FBFBF9",
        "cover_bg": "#F4F2EC",
        "cover_ink": "#111827",
        "cover_sub": "#525866",
        "card_bg": "#FFFFFF",
        "card_border": "#E3E1DA",
        "ink": "#111827",
        "muted": "#616873",
        "accent": "#134B7A",
        "accent_soft": "#E6EEF6",
        "kicker": "#8C6823",
        "takeaway_bg": "#F1EFE9",
    },
    "executive_navy": {
        "id": "executive_navy",
        "label": "컨설팅 네이비",
        "bg": "#FFFFFF",
        "cover_bg": "#0E223D",
        "cover_ink": "#FFFFFF",
        "cover_sub": "#C8D6E8",
        "card_bg": "#F3F6FA",
        "card_border": "#D4DFEC",
        "ink": "#0F1E33",
        "muted": "#52627A",
        "accent": "#1D5FA7",
        "accent_soft": "#E3EEF9",
        "kicker": "#B38820",
        "takeaway_bg": "#EBF2FA",
    },
    "dark_keynote": {
        "id": "dark_keynote",
        "label": "프리젠테이션 다크",
        "bg": "#0F141D",
        "cover_bg": "#090D14",
        "cover_ink": "#F8FAFC",
        "cover_sub": "#A9B6C9",
        "card_bg": "#192231",
        "card_border": "#2C3B52",
        "ink": "#F3F4F6",
        "muted": "#9AA6B8",
        "accent": "#5EB3F6",
        "accent_soft": "#1E334D",
        "kicker": "#E5B567",
        "takeaway_bg": "#172334",
    },
}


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


def _build_timeline(corpus: dict[str, Any], nb_name: str, opts: dict[str, Any] | None = None) -> tuple[str, dict[str, Any], str, list[dict[str, Any]]]:
    chunks = corpus["chunks"]
    topic = corpus["topic"]
    scored = []
    for ch in chunks:
        dls = list(dict.fromkeys(_DEADLINE_RE.findall(ch["content"])))
        orgs = list(dict.fromkeys(_BODY_ORG_RE.findall(ch["content"])))
        sc = (
            len(dls) * 3
            + len(orgs) * 2
            + (2 if any(k in ch["content"] for k in ("절차", "신청", "심의", "의결", "보고", "공고")) else 0)
        )
        scored.append((sc, dls, orgs, ch))
    scored.sort(key=lambda x: (-x[0], -x[3]["priority"], x[3]["page_start"]))
    top = scored[:10]
    citations = [_make_citation(ch, i + 1) for i, (_, _, _, ch) in enumerate(top)]

    steps: list[dict[str, Any]] = []
    for idx, (_, dls, orgs, ch) in enumerate(top, 1):
        steps.append(
            {
                "step_no": idx,
                "phase": f"STEP {idx:02d}",
                "heading": ch["heading"] or ch["section_path"] or f"{ch['doc_title']} p.{ch['page_start']}",
                "timing_badges": dls[:3] or ["절차 확인"],
                "authority": orgs[:2] or [ch["category"]],
                "detail": _clean_snippet(ch["content"], 200),
                "doc_id": ch["doc_id"],
                "doc_title": ch["doc_title"],
                "page_start": ch["page_start"],
                "cite_idx": idx,
            }
        )

    title = f"{topic} 절차 · 기한 타임라인" if topic else f"{nb_name} 절차 · 기한 타임라인"
    payload = {"kind": "timeline", "steps": steps}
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
    chunks = corpus["chunks"][:15]
    topic = corpus["topic"]
    citations = [_make_citation(c, i + 1) for i, c in enumerate(chunks)]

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

    title = f"{topic} 규정 비교 매트릭스" if topic else f"{nb_name} 핵심 규정 비교표"
    payload = {"kind": "matrix", "columns": columns, "rows": rows}
    md_lines = [
        f"# {title}",
        "",
        "| " + " | ".join(columns) + " |",
        "| " + " | ".join(["---"] * len(columns)) + " |",
    ]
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
    """2-Host Korean Podcast Dialogue with exact per-turn page citations for live Web Speech TTS sync."""
    chunks = corpus["chunks"][:10]
    topic = corpus["topic"]
    citations = [_make_citation(c, i + 1) for i, c in enumerate(chunks)]
    subject = topic or nb_name

    dialogue: list[dict[str, Any]] = [
        {
            "turn": 1,
            "speaker": "진행자 A (안내)",
            "voice_role": "host_a",
            "text": f"안녕하세요, LEXIA 오디오 브리핑입니다. 오늘은 '{subject}' 핵심 자료 {len(corpus['docs'])}권에서 꼭 알아야 할 원문 근거를 핵심만 짚어 드리겠습니다.",
            "doc_id": chunks[0]["doc_id"] if chunks else "",
            "doc_title": chunks[0]["doc_title"] if chunks else nb_name,
            "page_start": chunks[0]["page_start"] if chunks else 1,
            "cite_idx": 1 if chunks else 0,
        },
        {
            "turn": 2,
            "speaker": "진행자 B (해설)",
            "voice_role": "host_b",
            "text": "네, 현장 실무에서 가장 자주 헷갈리는 기준과 절차를 상위 규정부터 차근차근 확인해 보겠습니다. 대사 옆 페이지 배지를 누르시면 바로 원본 문서를 함께 보실 수 있습니다.",
            "doc_id": chunks[0]["doc_id"] if chunks else "",
            "doc_title": chunks[0]["doc_title"] if chunks else nb_name,
            "page_start": chunks[0]["page_start"] if chunks else 1,
            "cite_idx": 1 if chunks else 0,
        },
    ]

    turn_no = 3
    for idx, ch in enumerate(chunks[:6]):
        head = ch["heading"] or ch["section_path"] or f"{ch['page_start']}쪽 내용"
        dls = list(dict.fromkeys(_DEADLINE_RE.findall(ch["content"])))[:2]
        orgs = list(dict.fromkeys(_BODY_ORG_RE.findall(ch["content"])))[:2]
        snippet = _clean_snippet(ch["content"], 175)

        dialogue.append(
            {
                "turn": turn_no,
                "speaker": "진행자 A (안내)",
                "voice_role": "host_a",
                "text": (
                    f"{idx + 1}번째 핵심은 '{ch['doc_title']}' {ch['page_start']}쪽의 {head}입니다. "
                    + (f"특히 {', '.join(dls)} 기준이 중요한데, 실무에서 어떻게 적용되나요?" if dls else "핵심 내용을 정리해 주시죠.")
                ),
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
                "speaker": "진행자 B (해설)",
                "voice_role": "host_b",
                "text": (
                    f"원문을 그대로 확인하면 다음과 같습니다. {snippet} "
                    + (f"실무 진행 시 {', '.join(orgs)} 의결 및 관련 서식을 함께 챙기시면 누락을 막을 수 있습니다." if orgs else "이 조항을 기준점으로 삼으시면 정확합니다.")
                ),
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
            "speaker": "진행자 A (안내)",
            "voice_role": "host_a",
            "text": f"오늘 '{subject}' 오디오 브리핑 핵심 정리를 마칩니다. 필요한 대사를 클릭해 원문 페이지로 이동하거나, Q&A 창에서 바로 심화 질문을 이어가실 수 있습니다.",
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
        "estimated_minutes": est_minutes,
        "hosts": ["진행자 A (안내)", "진행자 B (해설)"],
        "dialogue": dialogue,
    }
    md_lines = [f"# {title}", "", f"> 2인 한국어 대담 대본 · 예상 재생 시간 약 {est_minutes}분 · 전 대사 원문 페이지 동기화", ""]
    for t in dialogue:
        md_lines.append(f"**{t['speaker']}** (`{t['doc_title']} p.{t['page_start']}`): {t['text']}")
        md_lines.append("")
    return title, payload, "\n".join(md_lines), citations


def _build_mindmap(corpus: dict[str, Any], nb_name: str, opts: dict[str, Any] | None = None) -> tuple[str, dict[str, Any], str, list[dict[str, Any]]]:
    docs = corpus["docs"][:6]
    chunks = corpus["chunks"]
    topic = corpus["topic"]

    by_doc: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for ch in chunks:
        by_doc[ch["doc_id"]].append(ch)

    citations: list[dict[str, Any]] = []
    branches: list[dict[str, Any]] = []
    for d in docs:
        d_chunks = by_doc.get(d["id"], [])[:4]
        if not d_chunks:
            continue
        children = []
        for ch in d_chunks:
            citations.append(_make_citation(ch, len(citations) + 1))
            label = (ch["heading"] or ch["section_path"] or f"p.{ch['page_start']} 핵심 조항")[:30]
            children.append(
                {
                    "id": f"node_{ch['doc_id']}_{ch['page_start']}_{len(citations)}",
                    "label": label,
                    "detail": _clean_snippet(ch["content"], 120),
                    "doc_id": ch["doc_id"],
                    "doc_title": d["title"],
                    "page_start": ch["page_start"],
                    "cite_idx": len(citations),
                }
            )
        branches.append(
            {
                "id": f"branch_{d['id']}",
                "label": d["title"][:28],
                "category": d.get("category") or "일반 자료",
                "doc_id": d["id"],
                "page_count": int(d.get("page_count") or 0),
                "children": children,
            }
        )

    root_label = topic or nb_name
    title = f"{topic} 인터랙티브 마인드맵" if topic else f"{nb_name} 지식 마인드맵"
    payload = {
        "kind": "mindmap",
        "root": {
            "id": "root",
            "label": root_label[:26],
            "doc_count": len(branches),
            "branches": branches,
        },
    }
    md_lines = [f"# {title}", "", f"- **{root_label}** ({len(branches)}권)"]
    for br in branches:
        md_lines.append(f"  - **{br['label']}** ({br['category']})")
        for ch_node in br["children"]:
            md_lines.append(f"    - {ch_node['label']} (`p.{ch_node['page_start']}`): {ch_node['detail']}")
    return title, payload, "\n".join(md_lines), citations


def _build_visual_deck(
    corpus: dict[str, Any],
    nb_name: str,
    opts: dict[str, Any] | None = None,
) -> tuple[str, dict[str, Any], str, list[dict[str, Any]]]:
    o = opts or _resolve_studio_options("visual_deck", None)
    theme_id = o["format_id"] if o["format_id"] in SLIDE_THEMES else "keynote_ivory"
    theme = SLIDE_THEMES[theme_id]
    scale = o["scale"]
    tone = o["tone"]

    target_content = 2 if scale == "short" else (7 if scale == "long" else 4)
    chunks = corpus["chunks"][: max(target_content + 4, 12)]
    topic = corpus["topic"]
    citations = [_make_citation(c, i + 1) for i, c in enumerate(chunks)]
    subject = topic or nb_name

    all_metrics = list(dict.fromkeys(m for ch in chunks for m in _DEADLINE_RE.findall(ch["content"])))[:4]
    all_bodies = list(dict.fromkeys(b for ch in chunks for b in _BODY_ORG_RE.findall(ch["content"])))[:4]
    kpis = [
        {"value": f"{len(corpus['docs'])}권", "label": "검증 소스 문서"},
        {"value": f"{len(citations)}건", "label": "인용 핵심 조항"},
        {"value": all_metrics[0] if all_metrics else "100%", "label": "주요 기준·기한" if all_metrics else "원문 근거 검증"},
        {"value": f"{len(all_bodies)}개" if all_bodies else f"{len(corpus['forms'])}종", "label": "관련 의결 기관" if all_bodies else "연계 서식"},
    ]

    cover_subtitle = (
        f"{len(corpus['docs'])}권 원문 검증 기반 핵심 의사결정 브리핑"
        if tone == "간결한 핵심체"
        else (
            f"함께 보기 쉽게 정리한 {len(corpus['docs'])}권 핵심 내용"
            if tone == "친근한 설명체"
            else f"선택 자료 {len(corpus['docs'])}권의 검증된 근거를 토대로 구성한 공식 발표 덱"
        )
    )

    slides: list[dict[str, Any]] = [
        {
            "slide_no": 1,
            "layout": "cover",
            "kicker": f"LEXIA · {theme['label'].upper()}",
            "title": subject[:42],
            "subtitle": cover_subtitle,
            "bullets": [f"{d['title']} ({d.get('category', '자료')}, {d.get('page_count', 0)}쪽)" for d in corpus["docs"][:3]],
            "citation": "",
            "speaker_notes": f"'{subject}' 발표 표지입니다. 총 {len(corpus['docs'])}권의 검증된 원문을 근거로 구성했습니다.",
        },
        {
            "slide_no": 2,
            "layout": "kpi_grid",
            "kicker": "EXECUTIVE SNAPSHOT",
            "title": "한눈에 보는 핵심 기준과 규모",
            "subtitle": "원문 조항에서 추출·검증한 주요 수치 요약",
            "kpis": kpis,
            "bullets": all_metrics or [f"검증 완료 조항 {len(citations)}건"],
            "takeaway": (f"핵심 수치·기한: {', '.join(all_metrics[:3])}" if all_metrics else "모든 수치는 원문 페이지와 1:1 연결됩니다."),
            "citation": f"{chunks[0]['doc_title']} 외" if chunks else "",
            "speaker_notes": "청중이 전체 범위와 핵심 기준을 30초 안에 파악하도록 숫자로 먼저 제시합니다.",
        },
    ]

    # Add content & two_column slides alternating for visual variety (Top-10 PPT rule)
    for idx, ch in enumerate(chunks[:target_content]):
        head = (ch["heading"] or ch["section_path"] or f"{ch['doc_title']} p.{ch['page_start']}")[:42]
        sents = [s.strip() for s in re.split(r"(?<=[.다함임])\s+", ch["content"]) if len(s.strip()) >= 10][:4]
        if not sents:
            sents = [_clean_snippet(ch["content"], 110)]
        short_bullets = [_clean_snippet(s, 84) for s in sents[:3]]
        dls = list(dict.fromkeys(_DEADLINE_RE.findall(ch["content"])))[:2]
        orgs = list(dict.fromkeys(_BODY_ORG_RE.findall(ch["content"])))[:2]

        if idx % 2 == 1 and len(chunks) > idx + 1:
            next_ch = chunks[idx + 1] if (idx + 1) < len(chunks) else ch
            right_pts = [
                f"적용 기관: {', '.join(orgs)}" if orgs else f"문서 구분: {ch['category']}",
                f"핵심 기한: {', '.join(dls)}" if dls else f"원문 위치: p.{ch['page_start']}",
                _clean_snippet(next_ch["content"], 76),
            ]
            slides.append(
                {
                    "slide_no": len(slides) + 1,
                    "layout": "two_column",
                    "kicker": f"{ch['category']} · STRUCTURE",
                    "title": f"{head} — 기준과 실무 비교",
                    "subtitle": f"원문 p.{ch['page_start']}",
                    "left_title": "핵심 규정 요지",
                    "left_bullets": short_bullets[:3],
                    "right_title": "실무 적용 · 점검",
                    "right_bullets": right_pts[:3],
                    "bullets": short_bullets[:3],
                    "takeaway": f"출처 근거: {ch['doc_title']} p.{ch['page_start']}",
                    "citation": f"{ch['doc_title']} p.{ch['page_start']}",
                    "doc_id": ch["doc_id"],
                    "page_start": ch["page_start"],
                    "cite_idx": idx + 1,
                    "speaker_notes": f"좌측은 {head}의 핵심 원문 요지, 우측은 실무 적용 시 바로 확인할 기관·기한입니다.",
                }
            )
        else:
            slides.append(
                {
                    "slide_no": len(slides) + 1,
                    "layout": "content",
                    "kicker": f"{ch['category']} · {ch['doc_title'][:22]}",
                    "title": head,
                    "subtitle": f"원문 p.{ch['page_start']}",
                    "bullets": short_bullets,
                    "takeaway": (f"체크 포인트: {', '.join(dls + orgs)[:72]}" if (dls or orgs) else f"원문 p.{ch['page_start']} 조항 기준 준수"),
                    "citation": f"{ch['doc_title']} p.{ch['page_start']}",
                    "doc_id": ch["doc_id"],
                    "page_start": ch["page_start"],
                    "cite_idx": idx + 1,
                    "speaker_notes": f"{ch['doc_title']} {ch['page_start']}쪽 내용을 1분 내로 핵심만 설명하는 슬라이드입니다.",
                }
            )

    # Closing Action Roadmap Slide
    slides.append(
        {
            "slide_no": len(slides) + 1,
            "layout": "action_roadmap",
            "kicker": "NEXT STEPS & ACTION PLAN",
            "title": "결재 · 실행 로드맵",
            "subtitle": "회의 직후 바로 이어질 점검 순서",
            "bullets": [
                "01  상위 법규(헌법·정관)와 하위 세칙의 충돌 여부 확인",
                f"02  의결 기관({', '.join(all_bodies[:2]) if all_bodies else '담당 위원회'}) 소집·정족수 점검",
                f"03  연계 서식({len(corpus['forms'][:4])}종) 구비 및 최종 보고 확정",
            ],
            "takeaway": _tone_closing(tone, "briefing"),
            "citation": f"{nb_name} 원문 검증 덱",
            "speaker_notes": "발표 마무리 슬라이드입니다. 실행 순서와 담당 확인 사항을 합의하며 종료합니다.",
        }
    )

    title = f"{topic} ({theme['label']}) 슬라이드 덱" if topic else f"{nb_name} 브리핑 슬라이드 덱"
    payload = {
        "kind": "visual_deck",
        "theme_id": theme_id,
        "theme_palette": theme,
        "selected_format": theme_id,
        "format_label": o["format_label"],
        "tone": tone,
        "length": o["length"],
        "slides": slides,
        "kpi_badges": all_metrics,
    }
    md_lines = [f"# {title}", f"> 테마: {theme['label']} · 어조: {tone} · 길이: {o['length']} ({len(slides)}장)", ""]
    for sl in slides:
        md_lines.append(f"## Slide {sl['slide_no']}. {sl['title']}")
        if sl.get("subtitle"):
            md_lines.append(f"*{sl['subtitle']}*")
        if sl.get("layout") == "two_column":
            md_lines.append(f"**{sl.get('left_title', '핵심')}**")
            for b in sl.get("left_bullets", []):
                md_lines.append(f"- {b}")
            md_lines.append(f"**{sl.get('right_title', '실무')}**")
            for b in sl.get("right_bullets", []):
                md_lines.append(f"- {b}")
        elif sl.get("layout") == "kpi_grid":
            for kp in sl.get("kpis", []):
                md_lines.append(f"- **{kp.get('value')}** — {kp.get('label')}")
        else:
            for b in sl.get("bullets", []):
                md_lines.append(f"- {b}")
        if sl.get("citation"):
            md_lines.append(f"> 출처: {sl['citation']}")
        md_lines.append("")
    return title, payload, "\n".join(md_lines), citations


def _build_governance_brief(corpus: dict[str, Any], nb_name: str, opts: dict[str, Any] | None = None) -> tuple[str, dict[str, Any], str, list[dict[str, Any]]]:
    """LEXIA-Only Governance Executive Brief for 당회 / 제직회 / 공동의회."""
    chunks = sorted(corpus["chunks"], key=lambda c: (-c["priority"], c["page_start"]))[:12]
    forms = corpus["forms"]
    topic = corpus["topic"]
    citations = [_make_citation(c, i + 1) for i, c in enumerate(chunks)]
    subject = topic or f"{nb_name} 주요 규정 검토"

    quorums = list(dict.fromkeys(m for ch in chunks for m in _DEADLINE_RE.findall(ch["content"])))[:6]
    bodies = list(dict.fromkeys(o for ch in chunks for o in _BODY_ORG_RE.findall(ch["content"])))[:5]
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
        for idx, ch in enumerate(chunks[:6])
    ]

    checklist = [
        "상위 법규(교단 헌법 → 개교회 정관 → 시행세칙) 위계 충돌 여부 확인 완료",
        f"의결 기관({', '.join(bodies[:2]) if bodies else '당회/제직회'}) 소집 공고 및 정족수 기준 확인",
        f"필수 첨부 서식({len(forms[:4])}종) 구비 및 서명·날인란 점검",
        "의결 후 회의록(결의록) 등재 및 관련 규정 개정 파급 영향 반영",
    ]

    title = f"[공식 보고서] {subject} 당회·제직회 안건 브리프"
    payload = {
        "kind": "governance_brief",
        "agenda_title": subject,
        "prepared_at": datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d"),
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
        f"- **작성일**: {payload['prepared_at']}",
        f"- **심의·의결 기관**: {', '.join(payload['decision_bodies'])}",
        f"- **핵심 정족수·기한 기준**: {', '.join(quorums) if quorums else '원문 조항 참조'}",
        "",
        "## 1. 상위 법규 및 조항 근거 (위계순)",
    ]
    for bc in basis_clauses:
        md_lines.append(f"- **[{bc['category']}] {bc['doc_title']} {bc['heading']} (p.{bc['page_start']})**: {bc['excerpt']}")
    md_lines.extend(["", "## 2. 사전 점검 체크리스트"])
    for ck in checklist:
        md_lines.append(f"- [ ] {ck}")
    if payload["required_forms"]:
        md_lines.extend(["", "## 3. 관련 공식 서식"])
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
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Inches, Pt

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    payload = artifact.get("payload") or {}
    theme_id = str(payload.get("theme_id") or payload.get("selected_format") or "keynote_ivory")
    pal = SLIDE_THEMES.get(theme_id, SLIDE_THEMES["keynote_ivory"])

    def _rgb(key: str) -> RGBColor:
        r, g, b = _hex_to_rgb_tuple(pal[key])
        return RGBColor(r, g, b)

    c_bg = _rgb("bg")
    c_cover_bg = _rgb("cover_bg")
    c_cover_ink = _rgb("cover_ink")
    c_cover_sub = _rgb("cover_sub")
    c_card = _rgb("card_bg")
    c_border = _rgb("card_border")
    c_ink = _rgb("ink")
    c_muted = _rgb("muted")
    c_accent = _rgb("accent")
    c_kicker = _rgb("kicker")
    c_takeaway = _rgb("takeaway_bg")

    slides = payload.get("slides")
    if not slides:
        cites = artifact.get("citations") or []
        slides = [
            {
                "layout": "cover",
                "kicker": "LEXIA STUDIO BRIEFING",
                "title": artifact["title"][:44],
                "subtitle": f"근거 검증 {artifact['grounding_score']:.1f}% ({artifact['verified_citations']}건)",
                "bullets": [f"{c['doc_title']} p.{c['page_start']} — {c['heading'] or c['excerpt'][:50]}" for c in cites[:3]],
                "citation": "",
            }
        ]
        for c in cites[:6]:
            slides.append(
                {
                    "layout": "content",
                    "kicker": f"{c['category']} · {c['doc_title']}",
                    "title": (c["heading"] or c["section_path"] or f"p.{c['page_start']} 핵심 조항")[:44],
                    "subtitle": f"원문 p.{c['page_start']}",
                    "bullets": [c["excerpt"][:140]],
                    "citation": f"{c['doc_title']} p.{c['page_start']}",
                }
            )

    total_sl = min(14, len(slides))
    for s_idx, sl_data in enumerate(slides[:14], 1):
        sl = prs.slides.add_slide(blank)
        layout = str(sl_data.get("layout") or "content")
        is_cover = layout == "cover"

        fill = sl.background.fill
        fill.solid()
        fill.fore_color.rgb = c_cover_bg if is_cover else c_bg

        if is_cover:
            stripe = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.85), Inches(1.55), Inches(1.6), Inches(0.08))
            stripe.fill.solid()
            stripe.fill.fore_color.rgb = c_kicker if theme_id == "executive_navy" else c_accent
            stripe.line.fill.background()

            tb_k = sl.shapes.add_textbox(Inches(0.85), Inches(1.8), Inches(11.5), Inches(0.45))
            p_k = tb_k.text_frame.paragraphs[0]
            p_k.text = str(sl_data.get("kicker") or "LEXIA STUDIO")
            p_k.font.name = "맑은 고딕"
            p_k.font.size = Pt(13)
            p_k.font.bold = True
            p_k.font.color.rgb = c_kicker

            tb_t = sl.shapes.add_textbox(Inches(0.85), Inches(2.35), Inches(11.2), Inches(1.7))
            tb_t.text_frame.word_wrap = True
            p_t = tb_t.text_frame.paragraphs[0]
            p_t.text = str(sl_data.get("title") or "")[:54]
            p_t.font.name = "맑은 고딕"
            p_t.font.size = Pt(38)
            p_t.font.bold = True
            p_t.font.color.rgb = c_cover_ink

            tb_s = sl.shapes.add_textbox(Inches(0.85), Inches(4.05), Inches(10.5), Inches(0.75))
            tb_s.text_frame.word_wrap = True
            p_s = tb_s.text_frame.paragraphs[0]
            p_s.text = str(sl_data.get("subtitle") or "")
            p_s.font.name = "맑은 고딕"
            p_s.font.size = Pt(17)
            p_s.font.color.rgb = c_cover_sub

            cover_bullets = sl_data.get("bullets") or []
            if cover_bullets:
                tb_cb = sl.shapes.add_textbox(Inches(0.85), Inches(5.35), Inches(11.2), Inches(1.2))
                tb_cb.text_frame.word_wrap = True
                for bi, b_txt in enumerate(cover_bullets[:3]):
                    p_b = tb_cb.text_frame.paragraphs[0] if bi == 0 else tb_cb.text_frame.add_paragraph()
                    p_b.text = f"·  {str(b_txt)[:100]}"
                    p_b.space_after = Pt(6)
                    p_b.font.name = "맑은 고딕"
                    p_b.font.size = Pt(12.5)
                    p_b.font.color.rgb = c_cover_sub
        else:
            # Top thin accent bar
            bar = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.8), Inches(0.5), Inches(1.2), Inches(0.06))
            bar.fill.solid()
            bar.fill.fore_color.rgb = c_accent
            bar.line.fill.background()

            tb_k = sl.shapes.add_textbox(Inches(0.8), Inches(0.66), Inches(10.5), Inches(0.36))
            p_k = tb_k.text_frame.paragraphs[0]
            p_k.text = str(sl_data.get("kicker") or "LEXIA STUDIO")
            p_k.font.name = "맑은 고딕"
            p_k.font.size = Pt(11.5)
            p_k.font.bold = True
            p_k.font.color.rgb = c_kicker

            tb_t = sl.shapes.add_textbox(Inches(0.8), Inches(1.05), Inches(11.7), Inches(0.85))
            tb_t.text_frame.word_wrap = True
            p_t = tb_t.text_frame.paragraphs[0]
            p_t.text = str(sl_data.get("title") or "")[:58]
            p_t.font.name = "맑은 고딕"
            p_t.font.size = Pt(26)
            p_t.font.bold = True
            p_t.font.color.rgb = c_ink

            if layout == "kpi_grid" and sl_data.get("kpis"):
                kpis = list(sl_data.get("kpis") or [])[:4]
                gap = 0.28
                card_w = (11.73 - gap * (len(kpis) - 1)) / max(1, len(kpis))
                for ki, kp in enumerate(kpis):
                    x = Inches(0.8 + ki * (card_w + gap))
                    box = sl.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, x, Inches(2.4), Inches(card_w), Inches(2.5))
                    box.fill.solid()
                    box.fill.fore_color.rgb = c_card
                    box.line.color.rgb = c_border
                    box.line.width = Pt(1)
                    tb_v = sl.shapes.add_textbox(x + Inches(0.22), Inches(2.9), Inches(card_w - 0.44), Inches(1.0))
                    tb_v.text_frame.word_wrap = True
                    pv = tb_v.text_frame.paragraphs[0]
                    pv.text = str(kp.get("value") or "")[:14]
                    pv.font.name = "맑은 고딕"
                    pv.font.size = Pt(32)
                    pv.font.bold = True
                    pv.font.color.rgb = c_accent
                    tb_l = sl.shapes.add_textbox(x + Inches(0.22), Inches(4.0), Inches(card_w - 0.44), Inches(0.6))
                    tb_l.text_frame.word_wrap = True
                    pl = tb_l.text_frame.paragraphs[0]
                    pl.text = str(kp.get("label") or "")[:24]
                    pl.font.name = "맑은 고딕"
                    pl.font.size = Pt(13)
                    pl.font.color.rgb = c_muted
            elif layout == "two_column":
                for col_i, (t_key, b_key) in enumerate((("left_title", "left_bullets"), ("right_title", "right_bullets"))):
                    x = Inches(0.8 + col_i * 6.03)
                    box = sl.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, x, Inches(2.15), Inches(5.7), Inches(3.55))
                    box.fill.solid()
                    box.fill.fore_color.rgb = c_card
                    box.line.color.rgb = c_border
                    box.line.width = Pt(1)
                    tb_ct = sl.shapes.add_textbox(x + Inches(0.32), Inches(2.4), Inches(5.06), Inches(0.45))
                    pct = tb_ct.text_frame.paragraphs[0]
                    pct.text = str(sl_data.get(t_key) or ("핵심 규정" if col_i == 0 else "실무 적용"))
                    pct.font.name = "맑은 고딕"
                    pct.font.size = Pt(16)
                    pct.font.bold = True
                    pct.font.color.rgb = c_accent
                    tb_cb = sl.shapes.add_textbox(x + Inches(0.32), Inches(3.0), Inches(5.06), Inches(2.45))
                    tb_cb.text_frame.word_wrap = True
                    for bi, b_txt in enumerate((sl_data.get(b_key) or [])[:4]):
                        pb = tb_cb.text_frame.paragraphs[0] if bi == 0 else tb_cb.text_frame.add_paragraph()
                        pb.text = f"•  {str(b_txt)[:100]}"
                        pb.space_after = Pt(10)
                        pb.font.name = "맑은 고딕"
                        pb.font.size = Pt(14)
                        pb.font.color.rgb = c_ink
            else:
                tb_b = sl.shapes.add_textbox(Inches(0.85), Inches(2.2), Inches(11.6), Inches(3.45))
                tf_b = tb_b.text_frame
                tf_b.word_wrap = True
                for bi, b_txt in enumerate((sl_data.get("bullets") or [])[:5]):
                    p_b = tf_b.paragraphs[0] if bi == 0 else tf_b.add_paragraph()
                    p_b.text = f"•  {str(b_txt)[:140]}"
                    p_b.space_after = Pt(14)
                    p_b.font.name = "맑은 고딕"
                    p_b.font.size = Pt(16)
                    p_b.font.color.rgb = c_ink

            takeaway = str(sl_data.get("takeaway") or "").strip()
            if takeaway:
                strip = sl.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.8), Inches(5.88), Inches(11.73), Inches(0.62))
                strip.fill.solid()
                strip.fill.fore_color.rgb = c_takeaway
                strip.line.fill.background()
                tb_tw = sl.shapes.add_textbox(Inches(1.05), Inches(6.02), Inches(11.2), Inches(0.36))
                tb_tw.text_frame.word_wrap = True
                ptw = tb_tw.text_frame.paragraphs[0]
                ptw.text = takeaway[:105]
                ptw.font.name = "맑은 고딕"
                ptw.font.size = Pt(12.5)
                ptw.font.bold = True
                ptw.font.color.rgb = c_accent

            cite_txt = str(sl_data.get("citation") or sl_data.get("subtitle") or "LEXIA Studio Grounded Deck")
            tb_f = sl.shapes.add_textbox(Inches(0.8), Inches(6.78), Inches(10.0), Inches(0.35))
            p_f = tb_f.text_frame.paragraphs[0]
            p_f.text = f"근거: {cite_txt}"
            p_f.font.name = "맑은 고딕"
            p_f.font.size = Pt(10.5)
            p_f.font.color.rgb = c_muted

            tb_n = sl.shapes.add_textbox(Inches(11.5), Inches(6.78), Inches(1.0), Inches(0.35))
            pn = tb_n.text_frame.paragraphs[0]
            pn.text = f"{s_idx} / {total_sl}"
            pn.font.name = "맑은 고딕"
            pn.font.size = Pt(10.5)
            pn.font.color.rgb = c_muted

        notes = str(sl_data.get("speaker_notes") or "").strip()
        if notes:
            sl.notes_slide.notes_text_frame.text = notes

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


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
