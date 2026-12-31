"""LEXIA PPT Architect v14.0 — Anti-AI Presentation Design Engine.

Synthesizes 50 world-class presentation design references across 5 domains:
1. Big-Tech Keynotes (Apple, Stripe, Figma Config, Google I/O, Linear, Airbnb, Vercel, Samsung, Anthropic, OpenAI)
2. Strategy Consulting (McKinsey, BCG, Bain, Economist, FT Visual Journalism, HBR, Deloitte, Goldman, Sequoia, a16z)
3. Editorial & Museum Publishing (Kinfolk, Monocle, Pentagram, Swiss Intl Typographic, Massimo Vignelli, Edward Tufte,
   Josef Müller-Brockmann, NYT Graphics, The Pudding, Cereal Magazine)
4. Modern Presentation Systems (Keynote, Pitch, Chronicle, Deck.gallery, Tome, Beautiful.ai, Slidebean,
   Presentation Zen, Resonate, slide:ology)
5. Sacred, Literary & Institutional (BibleProject, Wheaton Archive, Korean Constitutional Brief, Supreme Court Benchbook,
   Oxford Academic, Cambridge Monograph, National Museum of Korea, TED Main Stage, Dieter Rams, Braun Design)

Enforces strict Anti-AI rules:
- Zero floating accent bars above headlines
- Zero generic English eyebrow clichés ("EXECUTIVE SNAPSHOT", "NEXT STEPS & ACTION PLAN", etc.)
- Zero repetitive card-grid walls or consecutive duplicate layouts
- Strict 60-30-10 tonal hierarchy & generous whitespace
- Content-driven archetype selection (4 distinct narrative arcs)
- 10 distinct human-art-director layouts rendered faithfully in BOTH Web Viewer & native PowerPoint (.pptx)
"""
from __future__ import annotations

import asyncio
import io
import re
import time
from collections import Counter
from typing import Any

from core.ppt_visual_tools import (
    build_slide_art_prompt,
    extract_autonomous_visual_specs,
    generate_qr_png_bytes,
    generate_slide_artwork_file,
    get_studio_media_dir,
    is_safe_media_filename,
    render_editorial_fallback_png,
    summarize_visual_toolkit,
)

from core.llm import run_ai_json_task

# ── 1. Top 50 Presentation Design Reference Catalog ─────────────────────────
TOP_50_PPT_REFERENCES: list[dict[str, str]] = [
    # Domain 1: Big-Tech Keynotes (10)
    {"id": "ref_01", "domain": "big_tech", "name": "Apple Keynote", "rule": "1 slide = 1 focal idea, dramatic scale contrast, generous dark/light void"},
    {"id": "ref_02", "domain": "big_tech", "name": "Stripe Sessions", "rule": "Precision hairline grids, calm neutral canvas, razor typography"},
    {"id": "ref_03", "domain": "big_tech", "name": "Figma Config", "rule": "Expressive bold titles, clear modular rhythm, zero visual clutter"},
    {"id": "ref_04", "domain": "big_tech", "name": "Google I/O", "rule": "Crisp color restraint, rounded hierarchy, glanceable structure"},
    {"id": "ref_05", "domain": "big_tech", "name": "Linear Method", "rule": "Monochrome discipline, tabular numerals, high-density clarity"},
    {"id": "ref_06", "domain": "big_tech", "name": "Airbnb Pitch Deck", "rule": "Problem-solution tension, 1-sentence slide assertion"},
    {"id": "ref_07", "domain": "big_tech", "name": "Vercel Ship", "rule": "Obsidian stage contrast, architectural lines, micro colophons"},
    {"id": "ref_08", "domain": "big_tech", "name": "Samsung Unpacked", "rule": "Large-venue readability, high-contrast focal numbers"},
    {"id": "ref_09", "domain": "big_tech", "name": "Anthropic Research Brief", "rule": "Calm warm ivory paper, literary seriousness, cited rigor"},
    {"id": "ref_10", "domain": "big_tech", "name": "Microsoft Build", "rule": "Clean column cadence, clear executive summary framing"},
    # Domain 2: Strategy Consulting & Data Journalism (10)
    {"id": "ref_11", "domain": "consulting", "name": "McKinsey & Company", "rule": "Action Title states the conclusion as a full declarative sentence"},
    {"id": "ref_12", "domain": "consulting", "name": "BCG Perspectives", "rule": "Pyramid Principle synthesis, MECE grouping"},
    {"id": "ref_13", "domain": "consulting", "name": "Bain & Company", "rule": "Single-metric anchor slide followed by supporting proof"},
    {"id": "ref_14", "domain": "consulting", "name": "The Economist Charts", "rule": "Strip chart debris; highlight only the single story series"},
    {"id": "ref_15", "domain": "consulting", "name": "FT Visual Journalism", "rule": "Muted warm paper base, editorial serif titles, direct bar labels"},
    {"id": "ref_16", "domain": "consulting", "name": "Harvard Business Review", "rule": "Conceptual matrix paired with concise practitioner takeaways"},
    {"id": "ref_17", "domain": "consulting", "name": "Sequoia Capital Memo", "rule": "Why-now clarity, sharp thesis arc, zero fluff adjectives"},
    {"id": "ref_18", "domain": "consulting", "name": "a16z Deck Framework", "rule": "Bold contrarian framing, structured evidence sequence"},
    {"id": "ref_19", "domain": "consulting", "name": "Deloitte Insights", "rule": "Decision matrix readability, clean tabular spacing"},
    {"id": "ref_20", "domain": "consulting", "name": "Goldman Sachs Brief", "rule": "Institutional restraint, exact source footnotes bottom-left"},
    # Domain 3: Editorial & Museum Publishing (10)
    {"id": "ref_21", "domain": "editorial", "name": "Kinfolk Magazine", "rule": "Extreme breathing room, serene serif pull-quotes, earth tones"},
    {"id": "ref_22", "domain": "editorial", "name": "Monocle Briefing", "rule": "Numbered editorial index, structured column rhythm"},
    {"id": "ref_23", "domain": "editorial", "name": "Pentagram Identity", "rule": "Concept-driven layout asymmetry, timeless typographic weight"},
    {"id": "ref_24", "domain": "editorial", "name": "Swiss Intl Typographic Style", "rule": "Mathematical grid alignment, flush-left discipline"},
    {"id": "ref_25", "domain": "editorial", "name": "Massimo Vignelli Canon", "rule": "Minimal type sizes, clear grid, zero ornamental bloat"},
    {"id": "ref_26", "domain": "editorial", "name": "Edward Tufte", "rule": "Maximize data-ink ratio; erase every redundant box and border"},
    {"id": "ref_27", "domain": "editorial", "name": "Josef Müller-Brockmann", "rule": "Harmonic vertical hairlines guiding eye flow naturally"},
    {"id": "ref_28", "domain": "editorial", "name": "NYT Graphics", "rule": "Direct visual annotation and effortless scannability"},
    {"id": "ref_29", "domain": "editorial", "name": "The Pudding", "rule": "Scrollytelling narrative rhythm: tension, reveal, resolution"},
    {"id": "ref_30", "domain": "editorial", "name": "Cereal Magazine", "rule": "Quiet monochrome margins, gallery-calm focal balance"},
    # Domain 4: Modern Presentation Systems & Craft Theory (10)
    {"id": "ref_31", "domain": "craft", "name": "Garr Reynolds (Presentation Zen)", "rule": "Radical simplicity, signal over noise, visual restraint"},
    {"id": "ref_32", "domain": "craft", "name": "Nancy Duarte (Resonate)", "rule": "What-Is vs What-Could-Be dramatic contrast rhythm"},
    {"id": "ref_33", "domain": "craft", "name": "Nancy Duarte (slide:ology)", "rule": "3-second glance test before reading body details"},
    {"id": "ref_34", "domain": "craft", "name": "Pitch.com Systems", "rule": "Cohesive multi-layout template DNA, balanced dark/light slides"},
    {"id": "ref_35", "domain": "craft", "name": "Chronicle HQ", "rule": "Fluid block storytelling instead of rigid boxed slides"},
    {"id": "ref_36", "domain": "craft", "name": "Deck.gallery", "rule": "Non-repeating sequence cadence, bespoke section breathers"},
    {"id": "ref_37", "domain": "craft", "name": "Apple Keynote Magic Move", "rule": "Visual continuity via consistent margins and colophon grid"},
    {"id": "ref_38", "domain": "craft", "name": "Cole Nussbaumer Knaflic", "rule": "Storytelling with Data: gray baseline, one accent callout"},
    {"id": "ref_39", "domain": "craft", "name": "Robert Bringhurst", "rule": "Generous line measure and balanced serif/sans pairing"},
    {"id": "ref_40", "domain": "craft", "name": "Dieter Rams (Less but Better)", "rule": "Every single element earns its place or is removed"},
    # Domain 5: Sacred, Literary & Institutional (10)
    {"id": "ref_41", "domain": "institutional", "name": "BibleProject Visual Commentary", "rule": "Clear literary arc, respectful sacred palette, crisp motif"},
    {"id": "ref_42", "domain": "institutional", "name": "National Museum of Korea", "rule": "Monumental quiet serif headers, archival paper texture"},
    {"id": "ref_43", "domain": "institutional", "name": "Oxford Academic Press", "rule": "Authoritative citation colophon, structured clause indexing"},
    {"id": "ref_44", "domain": "institutional", "name": "Cambridge Monograph", "rule": "Hierarchical numbering, calm dignified spacing"},
    {"id": "ref_45", "domain": "institutional", "name": "Korean Presidential Brief", "rule": "Decision-first 1-page logic, plain clear Korean phrasing"},
    {"id": "ref_46", "domain": "institutional", "name": "Supreme Court Benchbook", "rule": "Unambiguous article citations, neutral balanced contrast"},
    {"id": "ref_47", "domain": "institutional", "name": "TED Main Stage", "rule": "Emotional closing thesis, zero slide reading clutter"},
    {"id": "ref_48", "domain": "institutional", "name": "Kengo Kuma Spatial Silence", "rule": "Layered light, warmth, disciplined architectural rhythm"},
    {"id": "ref_49", "domain": "institutional", "name": "Braun Design Manuals", "rule": "Pure functional grid, tabular numeric alignment"},
    {"id": "ref_50", "domain": "institutional", "name": "Korea Ministry Policy Visuals", "rule": "Step-by-step civic process rails & deadline transparency"},
]

# ── 2. Six Curated 60-30-10 Editorial Art-Direction Palettes ────────────────
PPT_THEMES: dict[str, dict[str, str]] = {
    "keynote_ivory": {
        "id": "keynote_ivory",
        "label": "에디토리얼 아이보리",
        "desc": "Monocle · Apple 감성의 따뜻한 종이 여백과 정갈한 남색 포인트",
        "structure_tag": "잡지 · 비대칭 분할형",
        "ai_structure_guide": "좌측 대형 헤드라인 / 우측 번호형(01·02·03) 비대칭 분할, 여백과 인용 리듬 중심",
        "bg": "#F7F5F0",
        "cover_bg": "#F4F2EC",
        "cover_ink": "#14171F",
        "cover_sub": "#535B68",
        "breather_bg": "#1B2A3D",
        "breather_ink": "#F6F3EC",
        "card_bg": "#FFFFFF",
        "card_border": "#DDD9CF",
        "rule": "#D2CDC2",
        "ink": "#14171F",
        "muted": "#5C6470",
        "accent": "#163B5C",
        "accent_soft": "#E3EAF1",
        "kicker": "#8A6A32",
        "bar_muted": "#D8D4CA",
        "takeaway_bg": "#EEECE5",
    },
    "executive_navy": {
        "id": "executive_navy",
        "label": "컨설팅 네이비",
        "desc": "McKinsey · Economist 스타일의 명쾌한 권위와 결재 보고 톤",
        "structure_tag": "결재 · 표·차트 보고형",
        "ai_structure_guide": "상단 결론형 제목 + 핵심 KPI 3종 + 비교표·막대·도넛 차트 + 판단 흐름 중심",
        "bg": "#FFFFFF",
        "cover_bg": "#0E223D",
        "cover_ink": "#FFFFFF",
        "cover_sub": "#C8D6E8",
        "breather_bg": "#0E223D",
        "breather_ink": "#FFFFFF",
        "card_bg": "#F4F7FA",
        "card_border": "#D1DCE9",
        "rule": "#CBD6E2",
        "ink": "#0F1E33",
        "muted": "#52627A",
        "accent": "#1858A8",
        "accent_soft": "#E4EEF9",
        "kicker": "#A98223",
        "bar_muted": "#D4DEE8",
        "takeaway_bg": "#EDF3FA",
    },
    "dark_keynote": {
        "id": "dark_keynote",
        "label": "프리젠테이션 다크",
        "desc": "Apple · Samsung 대형 강단용 옵시디언 배경과 높은 가독성",
        "structure_tag": "강단 · 빅넘버 무대형",
        "ai_structure_guide": "풀스크린 중앙 초대형 숫자(hero_metric) + 호흡 전환 슬라이드 + 강한 여백",
        "bg": "#0B0E14",
        "cover_bg": "#090D14",
        "cover_ink": "#F4F1EA",
        "cover_sub": "#A9B5C7",
        "breather_bg": "#151D2B",
        "breather_ink": "#F4F1EA",
        "card_bg": "#141B27",
        "card_border": "#263245",
        "rule": "#283448",
        "ink": "#F4F1EA",
        "muted": "#9AA6B8",
        "accent": "#6AB4F5",
        "accent_soft": "#192C42",
        "kicker": "#DFB977",
        "bar_muted": "#232E40",
        "takeaway_bg": "#141E2D",
    },
    "kinfolk_sage": {
        "id": "kinfolk_sage",
        "label": "킨포크 세이지",
        "desc": "킨포크 매거진 감성의 리넨 톤과 깊은 포레스트·테라코타 절제미",
        "structure_tag": "매거진 · 포토·여백형",
        "ai_structure_guide": "이미지 스포트라이트 + 원문 인용구 + 차분한 스토리 대조와 호흡 슬라이드",
        "bg": "#F3F1EA",
        "cover_bg": "#E9E6DC",
        "cover_ink": "#1B2420",
        "cover_sub": "#4E5C55",
        "breather_bg": "#23352D",
        "breather_ink": "#F4F2EC",
        "card_bg": "#FAF9F5",
        "card_border": "#D4D1C5",
        "rule": "#C8C5B8",
        "ink": "#1B2420",
        "muted": "#56635C",
        "accent": "#355C4B",
        "accent_soft": "#DFE8E2",
        "kicker": "#9A5739",
        "bar_muted": "#D1CFC4",
        "takeaway_bg": "#E7E4D9",
    },
    "swiss_vermilion": {
        "id": "swiss_vermilion",
        "label": "스위스 모던",
        "desc": "Pentagram · NYT 스타일의 갤러리 화이트와 강렬한 버밀리온 포인트",
        "structure_tag": "그리드 · 4분면·스텝형",
        "ai_structure_guide": "2×2 4분면 매트릭스 + 스텝 레일 + 위계 구조도 중심의 모듈형 그리드",
        "bg": "#FAFAFA",
        "cover_bg": "#101114",
        "cover_ink": "#FAFAFA",
        "cover_sub": "#C4C7CE",
        "breather_bg": "#C83E2B",
        "breather_ink": "#FFFFFF",
        "card_bg": "#FFFFFF",
        "card_border": "#DFDDD8",
        "rule": "#D0CECA",
        "ink": "#101114",
        "muted": "#5B606B",
        "accent": "#C83E2B",
        "accent_soft": "#F9E6E3",
        "kicker": "#C83E2B",
        "bar_muted": "#E1DFDB",
        "takeaway_bg": "#F2F1EE",
    },
    "sanctuary_parchment": {
        "id": "sanctuary_parchment",
        "label": "클래식 양피지",
        "desc": "신학 모노그래프·강해 설교에 어울리는 고전 버건디와 앤티크 골드",
        "structure_tag": "서책 · 중앙 인용형",
        "ai_structure_guide": "중앙 인용구(pull_quote) + 계보/위계도 + 좌우 신학 대조 + 서책 주석 구조",
        "bg": "#F2ECE1",
        "cover_bg": "#2B191C",
        "cover_ink": "#F7F1E5",
        "cover_sub": "#D9C7BC",
        "breather_bg": "#2B191C",
        "breather_ink": "#F7F1E5",
        "card_bg": "#FAF6EE",
        "card_border": "#D6CBB8",
        "rule": "#C9BBA4",
        "ink": "#201914",
        "muted": "#61554B",
        "accent": "#6B2737",
        "accent_soft": "#EDE0E3",
        "kicker": "#9A742E",
        "bar_muted": "#D8CDBA",
        "takeaway_bg": "#E8E0D2",
    },
}

THEME_LAYOUT_BLUEPRINTS: dict[str, dict[str, list[str]]] = {
    "sanctuary_parchment": {
        "short": ["pull_quote", "contrast_duet", "hierarchy_tree"],
        "medium": ["pull_quote", "hierarchy_tree", "asymmetric_split", "image_spotlight", "comparison_matrix", "section_breather"],
        "long": ["pull_quote", "hierarchy_tree", "asymmetric_split", "contrast_duet", "image_spotlight", "comparison_matrix", "process_rail", "section_breather", "stat_trio"],
    },
    "keynote_ivory": {
        "short": ["asymmetric_split", "process_rail", "image_spotlight"],
        "medium": ["asymmetric_split", "image_spotlight", "process_rail", "pull_quote", "comparison_matrix", "stat_trio"],
        "long": ["asymmetric_split", "image_spotlight", "process_rail", "pull_quote", "stat_trio", "visual_bar_chart", "comparison_matrix", "contrast_duet", "hierarchy_tree"],
    },
    "dark_keynote": {
        "short": ["hero_metric", "image_spotlight", "stat_trio"],
        "medium": ["hero_metric", "stat_trio", "image_spotlight", "section_breather", "comparison_matrix", "pull_quote"],
        "long": ["hero_metric", "image_spotlight", "stat_trio", "section_breather", "visual_bar_chart", "donut_composition", "pull_quote", "decision_flow", "contrast_duet"],
    },
    "executive_navy": {
        "short": ["stat_trio", "comparison_matrix", "visual_bar_chart"],
        "medium": ["stat_trio", "comparison_matrix", "visual_bar_chart", "donut_composition", "decision_flow", "image_spotlight"],
        "long": ["stat_trio", "comparison_matrix", "visual_bar_chart", "donut_composition", "hierarchy_tree", "decision_flow", "quadrant_matrix", "process_rail", "image_spotlight"],
    },
    "kinfolk_sage": {
        "short": ["image_spotlight", "pull_quote", "process_rail"],
        "medium": ["image_spotlight", "pull_quote", "section_breather", "asymmetric_split", "comparison_matrix", "process_rail"],
        "long": ["image_spotlight", "pull_quote", "section_breather", "asymmetric_split", "contrast_duet", "process_rail", "donut_composition", "hierarchy_tree", "comparison_matrix"],
    },
    "swiss_vermilion": {
        "short": ["quadrant_matrix", "process_rail", "hero_metric"],
        "medium": ["quadrant_matrix", "process_rail", "hero_metric", "comparison_matrix", "hierarchy_tree", "image_spotlight"],
        "long": ["quadrant_matrix", "process_rail", "hero_metric", "comparison_matrix", "hierarchy_tree", "visual_bar_chart", "donut_composition", "decision_flow", "image_spotlight"],
    },
}

VALID_FLAGSHIP_LAYOUTS = (
    "cover",
    "hero_metric",
    "asymmetric_split",
    "pull_quote",
    "comparison_matrix",
    "process_rail",
    "visual_bar_chart",
    "contrast_duet",
    "section_breather",
    "closing_thesis",
    "image_spotlight",
    "donut_composition",
    "stat_trio",
    "hierarchy_tree",
    "quadrant_matrix",
    "decision_flow",
)

BANNED_AI_PHRASES = (
    "EXECUTIVE SNAPSHOT",
    "NEXT STEPS & ACTION PLAN",
    "KEY METRICS & THRESHOLDS",
    "LEXIA STUDIO · EXECUTIVE DECK",
    "KEY POINT",
    "COMPARE",
    "STRUCTURE",
    "SNAPSHOT",
)

ARCHETYPE_META: dict[str, dict[str, Any]] = {
    "governance_monograph": {
        "id": "governance_monograph",
        "label": "법규 · 헌법 모노그래프",
        "default_theme": "executive_navy",
        "keywords": ("헌법", "정관", "세칙", "당회", "제직회", "공동의회", "의결", "정족수", "행정", "규정", "노회", "총회", "징계", "청원"),
        "closing_title": "원문 정족수·기한 기준 확정 후 즉시 시행합니다",
    },
    "sacred_literary": {
        "id": "sacred_literary",
        "label": "말씀 · 문학 에디토리얼",
        "default_theme": "sanctuary_parchment",
        "keywords": ("요한계시록", "성경", "강해", "말씀", "복음", "묵상", "설교", "신랑", "신부", "은혜", "십자가", "기도", "믿음", "하나님", "예수"),
        "closing_title": "오늘 들은 한 구절이 한 주간의 발걸음을 바꿉니다",
    },
    "data_executive": {
        "id": "data_executive",
        "label": "데이터 · 재정 보고서",
        "default_theme": "swiss_vermilion",
        "keywords": ("예산", "재정", "결산", "감사", "통계", "금액", "비율", "지출", "수입", "후원", "회계", "원"),
        "closing_title": "투명한 수치와 검증된 근거로 다음 분기를 설계합니다",
    },
    "seminar_workshop": {
        "id": "seminar_workshop",
        "label": "세미나 · 훈련 워크숍",
        "default_theme": "kinfolk_sage",
        "keywords": ("교사", "훈련", "소그룹", "셀", "교육", "워크숍", "실천", "나눔", "양육", "수료", "리더", "제자"),
        "closing_title": "배운 기준을 현장의 작은 실천으로 이어갑니다",
    },
}

_DEADLINE_RE = re.compile(
    r"(\d+\s*(?:일|주|개월|년)\s*(?:이내|전|이상|이하|간|마다)?|만\s*\d+\s*세\s*(?:이상|이하|미만)?|"
    r"\d+분의\s*\d+\s*(?:이상)?|과반수|3분의\s*2|재적\s*과반수|출석\s*과반수|\d+\s*분)"
)
_BODY_ORG_RE = re.compile(r"(공동의회|당회|제직회|노회|총회|위원회|재정부|인사위원회|교육위원회|청빙위원회)")
_FILLER_RE = re.compile(r"^(?:또한|그리고|그러나|따라서|즉|한편|아울러|특히|참고로)\s+")


def detect_deck_archetype(corpus_text: str, topic: str = "", doc_categories: list[str] | None = None) -> dict[str, Any]:
    """Detect the best-matching editorial archetype directly from document content."""
    hay_hi = f"{topic} {' '.join(doc_categories or [])}".strip()
    hay_lo = corpus_text[:3500]
    best_id = "governance_monograph"
    best_score = -1
    for aid, meta in ARCHETYPE_META.items():
        score = sum(3 for kw in meta["keywords"] if kw in hay_hi) + sum(hay_lo.count(kw) for kw in meta["keywords"])
        if score > best_score:
            best_score = score
            best_id = aid
    return dict(ARCHETYPE_META[best_id])


def _clean_line(text: str, max_len: int = 70) -> str:
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    s = _FILLER_RE.sub("", s)
    s = s.strip("·•-*\"' ")
    if len(s) <= max_len:
        return s
    cut = s[:max_len].rsplit(" ", 1)[0]
    return (cut or s[:max_len]).rstrip(".,;:") + "…"


def _extract_action_title(heading: str, content: str, fallback: str, max_len: int = 38) -> str:
    """Turn a topic label into a sharper, concise Korean editorial headline."""
    h = re.sub(r"^제\s*\d+\s*[편장절조](?:\s*의\s*\d+)?\s*", "", (heading or "").strip()).strip(" ·:-")
    if h and 4 <= len(h) <= max_len:
        dls = list(dict.fromkeys(_DEADLINE_RE.findall(content)))
        if dls and len(f"{h}, {dls[0]} 기준") <= max_len:
            return f"{h}, {dls[0]} 기준"
        return h
    sents = [s.strip() for s in re.split(r"(?<=[.다함임])\s+", content or "") if 10 <= len(s.strip()) <= 64]
    if sents:
        return _clean_line(sents[0].rstrip("."), max_len)
    return _clean_line(fallback, max_len)


def _split_sentences(text: str, limit: int = 3, max_len: int = 68) -> list[str]:
    raw = [s.strip() for s in re.split(r"(?<=[.다함임요])\s+|\n+", text or "") if len(s.strip()) >= 8]
    out: list[str] = []
    for s in raw:
        cleaned = _clean_line(s, max_len)
        if cleaned and cleaned not in out:
            out.append(cleaned)
        if len(out) >= limit:
            break
    return out


def _pick_pull_quote(chunks: list[dict[str, Any]], topic: str) -> dict[str, Any] | None:
    """Find the most resonant, quotable 1-2 sentence passage for a Kinfolk-style pull quote slide."""
    best: tuple[int, dict[str, Any], str] | None = None
    for ch in chunks:
        sents = [s.strip() for s in re.split(r"(?<=[.다함임요])\s+", ch.get("content") or "") if 22 <= len(s.strip()) <= 118]
        for s in sents:
            sc = 0
            if '"' in s or "'" in s or "“" in s:
                sc += 4
            if topic and any(w in s for w in topic.split() if len(w) >= 2):
                sc += 3
            if 34 <= len(s) <= 84:
                sc += 3
            if best is None or sc > best[0]:
                best = (sc, ch, s)
    if not best:
        return None
    return {"quote": best[2], "chunk": best[1]}


def _build_distribution_bars(chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Create a real proportional bar chart from actual document / category / clause distributions."""
    doc_counts = Counter(str(c.get("doc_title") or "문서") for c in chunks)
    if len(doc_counts) >= 2:
        items = doc_counts.most_common(5)
        unit = "건"
    else:
        # Single document: group by keyword/org density or section prefix
        org_counts = Counter()
        for c in chunks:
            for org in _BODY_ORG_RE.findall(c.get("content") or ""):
                org_counts[org] += 1
        if len(org_counts) >= 2:
            items = org_counts.most_common(5)
            unit = "회"
        else:
            # Section-based clause char density
            items = [
                (
                    _clean_line(c.get("heading") or f"p.{c.get('page_start', 1)}", 14),
                    max(1, len(c.get("content") or "") // 10),
                )
                for c in chunks[:5]
            ]
            unit = "자×10"
    top_val = max(v for _, v in items) if items else 1
    return [
        {
            "label": _clean_line(lbl, 18),
            "value": int(val),
            "pct": max(12, round((val / max(1, top_val)) * 100)),
            "display": f"{val}{unit}",
            "highlight": idx == 0,
        }
        for idx, (lbl, val) in enumerate(items)
    ]


def _make_colophon(ch: dict[str, Any] | None, fallback: str) -> str:
    if not ch:
        return fallback
    return f"{ch.get('doc_title', fallback)} · p.{ch.get('page_start', 1)}"


def _ensure_no_consecutive_dups(slides: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Guarantee zero consecutive duplicate layouts (except never modifying cover or closing)."""
    alternates = ("asymmetric_split", "contrast_duet", "process_rail", "pull_quote")
    for i in range(1, len(slides) - 1):
        if slides[i]["layout"] == slides[i - 1]["layout"]:
            for alt in alternates:
                if alt != slides[i - 1]["layout"] and (i + 1 >= len(slides) or alt != slides[i + 1]["layout"]):
                    slides[i]["layout"] = alt
                    break
    for i, sl in enumerate(slides, 1):
        sl["slide_no"] = i
    return slides


def _normalize_slide_fields(
    sl: dict[str, Any],
    fallback_sl: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Repair AI-variant or partial slide schemas so every layout renders rich, balanced content."""
    s = dict(sl)
    fb = fallback_sl or {}
    layout = str(s.get("layout") or "asymmetric_split")
    bullets = [str(b).strip() for b in (s.get("bullets") or []) if str(b).strip()]
    rows_raw = [r for r in (s.get("rows") or []) if isinstance(r, dict)]
    note_sents = _split_sentences(str(s.get("speaker_notes") or ""), limit=4, max_len=78)

    if layout == "process_rail":
        raw_steps = s.get("steps") or []
        norm_steps: list[dict[str, str]] = []
        for idx, st in enumerate(raw_steps[:4]):
            if isinstance(st, dict):
                heading = str(st.get("heading") or st.get("label") or st.get("title") or f"단계 {idx + 1}").strip()
                detail = str(st.get("detail") or st.get("desc") or "").strip()
                num = str(st.get("num") or f"0{idx + 1}").strip()
                norm_steps.append({"num": num, "heading": heading, "detail": detail})
            elif str(st).strip():
                norm_steps.append({"num": f"0{idx + 1}", "heading": _clean_line(str(st), 20), "detail": ""})
        if not norm_steps and rows_raw:
            for idx, r in enumerate(rows_raw[:4]):
                norm_steps.append({
                    "num": f"0{idx + 1}",
                    "heading": str(r.get("label") or r.get("heading") or f"단계 {idx + 1}").strip(),
                    "detail": str(r.get("detail") or "").strip(),
                })
        if not norm_steps and bullets:
            for idx, b in enumerate(bullets[:4]):
                norm_steps.append({"num": f"0{idx + 1}", "heading": _clean_line(b, 20), "detail": b})
        if not norm_steps and isinstance(fb.get("steps"), list):
            norm_steps = [dict(x) for x in fb["steps"][:4] if isinstance(x, dict)]
        s["steps"] = norm_steps

    elif layout == "comparison_matrix":
        t_rows = [list(r) for r in (s.get("table_rows") or []) if isinstance(r, (list, tuple)) and r]
        t_headers = [str(h).strip() for h in (s.get("table_headers") or []) if str(h).strip()]
        if not t_rows and rows_raw:
            if any(isinstance(r.get("values"), list) for r in rows_raw):
                max_len = max(len(r.get("values") or []) for r in rows_raw if isinstance(r.get("values"), list))
                t_headers = t_headers or (["구분"] + [f"유형 {i + 1}" for i in range(max_len)])
                t_rows = [
                    [str(r.get("label") or r.get("heading") or "").strip()]
                    + [str(v).strip() for v in (r.get("values") or [])]
                    for r in rows_raw[:5]
                ]
            else:
                t_headers = t_headers or ["항목", "핵심 내용"]
                t_rows = [
                    [
                        str(r.get("label") or r.get("heading") or "").strip(),
                        str(r.get("detail") or "").strip(),
                    ]
                    for r in rows_raw[:5]
                    if r.get("label") or r.get("detail")
                ]
        if not t_rows and isinstance(fb.get("table_rows"), list) and fb["table_rows"]:
            t_rows = [list(r) for r in fb["table_rows"][:5] if isinstance(r, (list, tuple))]
            t_headers = t_headers or [str(h) for h in (fb.get("table_headers") or [])]
        if not t_rows and (bullets or note_sents):
            src = bullets or note_sents
            t_headers = t_headers or ["구분", "핵심 내용"]
            t_rows = [[f"항목 {i + 1}", txt] for i, txt in enumerate(src[:4])]
        if t_rows:
            max_cols = max(len(r) for r in t_rows)
            if not t_headers:
                t_headers = ["항목"] + [f"기준 {i + 1}" for i in range(max(1, max_cols - 1))]
            s["table_headers"] = t_headers
            s["table_rows"] = t_rows

    elif layout in ("contrast_duet", "two_column"):
        left_b = [str(x).strip() for x in (s.get("left_bullets") or s.get("left") or []) if str(x).strip()]
        right_b = [str(x).strip() for x in (s.get("right_bullets") or s.get("right") or []) if str(x).strip()]
        if not left_b and not right_b:
            pool: list[str] = []
            if rows_raw:
                pool = [
                    f"{str(r.get('label') or '').strip()}: {str(r.get('detail') or '').strip()}".strip(": ")
                    for r in rows_raw
                    if r.get("label") or r.get("detail")
                ]
            elif bullets:
                pool = list(bullets)
            elif note_sents:
                pool = list(note_sents)
            elif isinstance(fb.get("left_bullets"), list) or isinstance(fb.get("right_bullets"), list):
                left_b = [str(x).strip() for x in (fb.get("left_bullets") or []) if str(x).strip()]
                right_b = [str(x).strip() for x in (fb.get("right_bullets") or []) if str(x).strip()]
            if not left_b and not right_b and pool:
                mid = max(1, (len(pool) + 1) // 2)
                left_b = pool[:mid]
                right_b = pool[mid:] or list(pool[:1])
        s["left_bullets"] = left_b[:4]
        s["right_bullets"] = right_b[:4]
        if not str(s.get("left_title") or "").strip():
            s["left_title"] = str(fb.get("left_title") or "핵심 원칙")
        if not str(s.get("right_title") or "").strip():
            s["right_title"] = str(fb.get("right_title") or "현장 점검")

    elif layout == "visual_bar_chart":
        bars = [b for b in (s.get("bars") or []) if isinstance(b, dict)]
        if not bars and isinstance(fb.get("bars"), list):
            bars = [dict(b) for b in fb["bars"][:5] if isinstance(b, dict)]
        if bars:
            s["bars"] = bars
        else:
            s["layout"] = "asymmetric_split"
            return _normalize_slide_fields(s, fb)

    elif layout == "hero_metric":
        mv = str(s.get("metric_value") or "").strip()
        if not mv and fb.get("metric_value"):
            mv = str(fb["metric_value"]).strip()
            s["metric_value"] = mv
            if not str(s.get("metric_label") or "").strip() and fb.get("metric_label"):
                s["metric_label"] = str(fb["metric_label"]).strip()
        if not mv:
            s["layout"] = "asymmetric_split"
            return _normalize_slide_fields(s, fb)
        if not bullets:
            derived = [
                f"{str(r.get('label') or '').strip()}: {str(r.get('detail') or '').strip()}".strip(": ")
                for r in rows_raw[:3]
                if r.get("label") or r.get("detail")
            ]
            if not derived and str(s.get("lead") or "").strip():
                derived = [str(s["lead"]).strip()]
            if not derived:
                derived = note_sents[:2]
            if derived:
                s["bullets"] = derived[:3]

    elif layout == "pull_quote":
        qt = str(s.get("quote") or "").strip()
        if not qt:
            qt = (bullets[0] if bullets else "") or str(s.get("lead") or "").strip() or (note_sents[0] if note_sents else "")
            if qt:
                s["quote"] = qt
        if not str(s.get("attribution") or "").strip() and str(s.get("citation") or "").strip():
            s["attribution"] = str(s["citation"]).strip()

    elif layout == "asymmetric_split":
        norm_rows = [
            {"label": str(r.get("label") or r.get("heading") or f"핵심 {i + 1}").strip(), "detail": str(r.get("detail") or r.get("desc") or "").strip()}
            for i, r in enumerate(rows_raw[:4])
            if r.get("label") or r.get("detail") or r.get("heading")
        ]
        if len(norm_rows) < 2:
            src = bullets or note_sents
            for i, txt in enumerate(src[:4]):
                if len(norm_rows) >= 3:
                    break
                if all(r["detail"] != txt for r in norm_rows):
                    norm_rows.append({"label": f"핵심 {i + 1}", "detail": txt})
        if not norm_rows and isinstance(fb.get("rows"), list):
            norm_rows = [dict(r) for r in fb["rows"][:4] if isinstance(r, dict)]
        s["rows"] = norm_rows
        if not str(s.get("lead") or "").strip():
            s["lead"] = str(fb.get("lead") or (bullets[0] if bullets else "") or (note_sents[0] if note_sents else "")).strip()

    elif layout == "image_spotlight":
        if not bullets:
            derived = [
                str(r.get("detail") or r.get("label") or "").strip()
                for r in rows_raw[:3]
                if r.get("detail") or r.get("label")
            ] or note_sents[:3] or list(fb.get("bullets") or [])
            s["bullets"] = [str(x).strip() for x in derived[:3] if str(x).strip()]
        if not str(s.get("lead") or "").strip():
            s["lead"] = str(fb.get("lead") or (s["bullets"][0] if s.get("bullets") else "") or s.get("title") or "").strip()
        if not str(s.get("image_caption") or "").strip():
            s["image_caption"] = str(fb.get("image_caption") or "에디토리얼 시각 요약").strip()
        if not str(s.get("image_prompt") or "").strip():
            s["image_prompt"] = str(fb.get("image_prompt") or "").strip()
        for ik in ("image_url", "image_file", "image_engine"):
            if not s.get(ik) and fb.get(ik):
                s[ik] = fb[ik]

    elif layout == "donut_composition":
        raw_segs = s.get("segments") or []
        norm_segs: list[dict[str, Any]] = []
        for sg in raw_segs[:5]:
            if isinstance(sg, dict) and (sg.get("label") or sg.get("name")):
                val = sg.get("value")
                try:
                    num_val = int(float(val)) if val is not None else max(1, int(float(sg.get("pct") or 25)))
                except (TypeError, ValueError):
                    num_val = 25
                norm_segs.append({
                    "label": str(sg.get("label") or sg.get("name")).strip(),
                    "value": max(1, num_val),
                    "pct": int(sg.get("pct") or 0),
                    "display": str(sg.get("display") or f"{max(1, num_val)}").strip(),
                })
        if not norm_segs and isinstance(fb.get("segments"), list):
            norm_segs = [dict(x) for x in fb["segments"][:5] if isinstance(x, dict)]
        if norm_segs:
            tot = max(1, sum(int(x.get("value") or 1) for x in norm_segs))
            for x in norm_segs:
                if not x.get("pct"):
                    x["pct"] = max(5, round((int(x.get("value") or 1) / tot) * 100))
            s["segments"] = norm_segs
            s["center_value"] = str(s.get("center_value") or fb.get("center_value") or f"{tot}").strip()
            s["center_label"] = str(s.get("center_label") or fb.get("center_label") or "핵심 구성").strip()
            if not str(s.get("takeaway") or "").strip():
                s["takeaway"] = str(fb.get("takeaway") or f"'{norm_segs[0]['label']}' 비중이 {norm_segs[0]['pct']}%입니다.").strip()
        else:
            s["layout"] = "asymmetric_split"
            return _normalize_slide_fields(s, fb)

    elif layout == "stat_trio":
        raw_items = s.get("items") or s.get("stats") or s.get("kpis") or []
        norm_items: list[dict[str, Any]] = []
        for idx, it in enumerate(raw_items[:3]):
            if isinstance(it, dict):
                val = str(it.get("value") or it.get("metric") or "").strip()
                lbl = str(it.get("label") or it.get("title") or f"지표 {idx + 1}").strip()
                if val:
                    try:
                        pct = max(15, min(100, int(it.get("pct") or [88, 72, 60][idx])))
                    except (TypeError, ValueError):
                        pct = [88, 72, 60][idx]
                    norm_items.append({"value": val, "label": lbl, "pct": pct, "source": str(it.get("source") or "").strip()})
        if len(norm_items) < 2 and isinstance(fb.get("items"), list):
            norm_items = [dict(x) for x in fb["items"][:3] if isinstance(x, dict)]
        if norm_items:
            s["items"] = norm_items[:3]
        else:
            s["layout"] = "asymmetric_split"
            return _normalize_slide_fields(s, fb)

    elif layout == "hierarchy_tree":
        raw_br = s.get("branches") or s.get("nodes") or s.get("children") or []
        norm_br: list[dict[str, str]] = []
        for idx, br in enumerate(raw_br[:4]):
            if isinstance(br, dict):
                t = str(br.get("title") or br.get("label") or br.get("heading") or f"항목 {idx + 1}").strip()
                norm_br.append({
                    "title": t,
                    "sub": str(br.get("sub") or br.get("detail") or "").strip(),
                    "badge": str(br.get("badge") or "").strip(),
                })
            elif str(br).strip():
                norm_br.append({"title": _clean_line(str(br), 18), "sub": "", "badge": ""})
        if not norm_br and rows_raw:
            norm_br = [
                {"title": str(r.get("label") or "").strip(), "sub": str(r.get("detail") or "").strip(), "badge": ""}
                for r in rows_raw[:4] if r.get("label")
            ]
        if not norm_br and isinstance(fb.get("branches"), list):
            norm_br = [dict(x) for x in fb["branches"][:4] if isinstance(x, dict)]
        s["root"] = str(s.get("root") or fb.get("root") or s.get("title") or "핵심 체계").strip()
        s["root_sub"] = str(s.get("root_sub") or fb.get("root_sub") or "").strip()
        s["branches"] = norm_br

    elif layout == "quadrant_matrix":
        raw_q = s.get("quadrants") or []
        pos_order = ("tl", "tr", "bl", "br")
        norm_q: list[dict[str, Any]] = []
        for idx, q in enumerate(raw_q[:4]):
            if isinstance(q, dict):
                items_q = q.get("items") or ([q["detail"]] if q.get("detail") else [])
                norm_q.append({
                    "pos": str(q.get("pos") or pos_order[idx]).strip(),
                    "title": str(q.get("title") or q.get("label") or f"영역 {idx + 1}").strip(),
                    "items": [str(x).strip() for x in items_q[:2] if str(x).strip()],
                    "focus": bool(q.get("focus", idx == 0)),
                })
        if len(norm_q) < 4 and isinstance(fb.get("quadrants"), list):
            norm_q = [dict(x) for x in fb["quadrants"][:4] if isinstance(x, dict)]
        s["quadrants"] = norm_q
        s["x_axis"] = str(s.get("x_axis") or fb.get("x_axis") or "절차 복잡도  →").strip()
        s["y_axis"] = str(s.get("y_axis") or fb.get("y_axis") or "↑  규범 중요도").strip()

    elif layout == "decision_flow":
        s["start"] = str(s.get("start") or fb.get("start") or "안건 · 신청 접수").strip()
        s["gate"] = str(s.get("gate") or fb.get("gate") or "원문 요건 충족?").strip()
        s["yes_label"] = str(s.get("yes_label") or fb.get("yes_label") or "충족").strip()
        s["yes_outcome"] = str(s.get("yes_outcome") or fb.get("yes_outcome") or "승인 · 시행").strip()
        s["no_label"] = str(s.get("no_label") or fb.get("no_label") or "보완").strip()
        s["no_outcome"] = str(s.get("no_outcome") or fb.get("no_outcome") or "단서 조항 재검토").strip()
        s["detail"] = str(s.get("detail") or fb.get("detail") or (note_sents[0] if note_sents else "")).strip()

    return s


def _slide_has_body(sl: dict[str, Any]) -> bool:
    """Return True if a slide has meaningful visual/text body content for its declared layout."""
    layout = str(sl.get("layout") or "asymmetric_split")
    if layout in ("cover", "section_breather"):
        return bool(str(sl.get("title") or "").strip())
    if layout == "closing_thesis":
        return bool(str(sl.get("title") or "").strip()) and bool(sl.get("bullets"))
    if layout == "hero_metric":
        return bool(str(sl.get("metric_value") or "").strip())
    if layout == "pull_quote":
        return bool(str(sl.get("quote") or "").strip())
    if layout == "visual_bar_chart":
        return bool(sl.get("bars"))
    if layout == "comparison_matrix":
        return bool(sl.get("table_rows"))
    if layout == "process_rail":
        return bool(sl.get("steps"))
    if layout in ("contrast_duet", "two_column"):
        return bool(sl.get("left_bullets")) or bool(sl.get("right_bullets"))
    if layout == "image_spotlight":
        return bool(str(sl.get("lead") or "").strip() or sl.get("bullets") or sl.get("image_url"))
    if layout == "donut_composition":
        return bool(sl.get("segments"))
    if layout == "stat_trio":
        return bool(sl.get("items"))
    if layout == "hierarchy_tree":
        return bool(str(sl.get("root") or "").strip()) and bool(sl.get("branches"))
    if layout == "quadrant_matrix":
        return len(sl.get("quadrants") or []) >= 2
    if layout == "decision_flow":
        return bool(str(sl.get("start") or "").strip()) and bool(str(sl.get("gate") or "").strip())
    return bool(sl.get("rows")) or bool(sl.get("bullets"))


# ── 3. Objective 100-Point Anti-AI Presentation Quality Scorer ───────────────
def score_deck_quality(payload: dict[str, Any]) -> dict[str, Any]:
    """Score a slide deck objectively on 10 weighted dimensions (10 pts each = 100)."""
    slides = list(payload.get("slides") or [])
    n = len(slides)
    if n == 0:
        return {"overall_score": 0.0, "grade": "F", "dimensions": {}}

    # 1. Narrative Arc (cover -> core evidence -> closing thesis)
    arc = 0.0
    if slides[0].get("layout") == "cover":
        arc += 3.5
    if slides[-1].get("layout") == "closing_thesis":
        arc += 3.5
    if n >= 5:
        arc += 3.0

    # 2. Layout Diversity & Non-Repetition
    layouts = [str(s.get("layout") or "") for s in slides]
    uniq = len(set(layouts))
    dups = sum(1 for i in range(1, n) if layouts[i] == layouts[i - 1])
    diversity = min(10.0, (uniq / min(n, 6)) * 8.0 + (2.0 if dups == 0 else max(0.0, 2.0 - dups)))

    # 3. Action Title Quality (concise, declarative Korean, not empty/generic)
    title_scores = []
    for s in slides:
        t = str(s.get("title") or "").strip()
        if 4 <= len(t) <= 44:
            title_scores.append(1.0)
        elif t:
            title_scores.append(0.6)
        else:
            title_scores.append(0.0)
    action_title = round((sum(title_scores) / n) * 10.0, 1)

    # 4. 3-Second Glance Density (<= 4 bullets, compact text length)
    dense_ok = 0
    for s in slides:
        items = list(s.get("bullets") or [])
        if len(items) <= 4 and all(len(str(x)) <= 92 for x in items):
            dense_ok += 1
    density = round((dense_ok / n) * 10.0, 1)

    # 5. Anti-AI Purity (zero banned English clichés, zero boxed-card spam)
    hay = " ".join(
        f"{s.get('kicker', '')} {s.get('title', '')} {s.get('subtitle', '')}" for s in slides
    ).upper()
    banned_hits = sum(1 for ph in BANNED_AI_PHRASES if ph in hay)
    ai_purity = max(0.0, round(10.0 - banned_hits * 2.5, 1))

    # 6. Data & Visual Expression (real chart/metric/matrix/quote/timeline/image/diagram mix)
    visual_types = {
        "hero_metric",
        "visual_bar_chart",
        "comparison_matrix",
        "process_rail",
        "pull_quote",
        "image_spotlight",
        "donut_composition",
        "stat_trio",
        "hierarchy_tree",
        "quadrant_matrix",
        "decision_flow",
    }
    vis_count = sum(1 for lt in layouts if lt in visual_types)
    visual_expr = min(10.0, round((vis_count / max(2, min(4, n - 2))) * 10.0, 1))

    # 7. Typographic & Theme Contrast Discipline
    has_palette = isinstance(payload.get("theme_palette"), dict) and bool(payload["theme_palette"].get("accent"))
    typo = 10.0 if (has_palette and payload.get("theme_id") in PPT_THEMES) else 6.0

    # 8. Content Archetype Fit
    arch_fit = 10.0 if payload.get("archetype_id") in ARCHETYPE_META else 6.0

    # 9. Citation Grounding (body slides cite source page)
    body_slides = slides[1:-1] if n > 2 else slides
    cited = sum(1 for s in body_slides if str(s.get("citation") or "").strip())
    grounding = round((cited / max(1, len(body_slides))) * 10.0, 1)

    # 10. Speaker Notes Readiness
    noted = sum(1 for s in slides if len(str(s.get("speaker_notes") or "").strip()) >= 12)
    notes_score = round((noted / n) * 10.0, 1)

    dims = {
        "서사 흐름 (Narrative Arc)": round(arc, 1),
        "레이아웃 다양성 (Non-Repetition)": round(diversity, 1),
        "결론형 제목 (Action Title)": action_title,
        "3초 스캔 밀도 (Glance Test)": density,
        "탈-AI 순도 (Anti-Slop Purity)": ai_purity,
        "시각·데이터 표현 (Data/Visual)": visual_expr,
        "타이포·색채 위계 (60-30-10)": typo,
        "문서 맞춤 결 (Archetype Fit)": arch_fit,
        "원문 근거 연결 (Grounding)": grounding,
        "발표자 노트 (Speaker Ready)": notes_score,
    }
    # Blank-body slide penalty: a deck with empty content slides can never pass as Grade S
    empty_body_slides = [
        int(s.get("slide_no") or idx)
        for idx, s in enumerate(slides, 1)
        if str(s.get("layout") or "") not in ("cover", "section_breather") and not _slide_has_body(s)
    ]
    empty_penalty = len(empty_body_slides) * 15.0
    deductions = [f"슬라이드 {sno}번 본문 누락 (-15.0점)" for sno in empty_body_slides]

    overall = max(0.0, round(sum(dims.values()) - empty_penalty, 1))
    grade = "S" if overall >= 95 else ("A+" if overall >= 90 else ("A" if overall >= 85 else ("B" if overall >= 75 else "C")))
    return {
        "overall_score": overall,
        "grade": grade,
        "dimensions": dims,
        "banned_hits": banned_hits,
        "consecutive_dups": dups,
        "unique_layouts": uniq,
        "reference_count": len(TOP_50_PPT_REFERENCES),
        "empty_body_slides": empty_body_slides,
        "deductions": deductions,
    }


# ── 4. Flagship Content-Driven Deck Builder ─────────────────────────────────
def build_flagship_deck(
    corpus: dict[str, Any],
    nb_name: str,
    opts: dict[str, Any] | None = None,
) -> tuple[str, dict[str, Any], str, list[dict[str, Any]]]:
    """Generate a museum-grade, content-adaptive, anti-AI presentation deck."""
    from core.studio_generator import _make_citation

    o = opts or {}
    req_theme = str(o.get("format_id") or "").strip()
    format_explicit = bool(o.get("format_explicit")) if "format_explicit" in o else bool(req_theme)
    tone = str(o.get("tone") or "정중한 공식체")
    length = str(o.get("length") or "기본값")
    scale = "short" if length == "간결" else ("long" if length == "상세" else "medium")

    chunks = list(corpus.get("chunks") or [])
    docs = list(corpus.get("docs") or [])
    forms = list(corpus.get("forms") or [])
    topic = str(corpus.get("topic") or "").strip()
    subject = topic or nb_name

    combined_text = " ".join(c.get("content") or "" for c in chunks[:14])
    archetype = detect_deck_archetype(combined_text, topic, [str(d.get("category") or "") for d in docs])

    theme_id = req_theme if (format_explicit and req_theme in PPT_THEMES) else archetype["default_theme"]
    theme = PPT_THEMES[theme_id]

    max_cites = 12 if scale == "long" else (8 if scale == "short" else 10)
    use_chunks = chunks[:max_cites]
    citations = [_make_citation(c, i + 1) for i, c in enumerate(use_chunks)]

    all_metrics = list(dict.fromkeys(m for ch in use_chunks for m in _DEADLINE_RE.findall(ch.get("content") or "")))[:6]
    all_orgs = list(dict.fromkeys(og for ch in use_chunks for og in _BODY_ORG_RE.findall(ch.get("content") or "")))[:5]
    bars = _build_distribution_bars(use_chunks)
    pq = _pick_pull_quote(use_chunks, topic)
    vspecs = extract_autonomous_visual_specs(use_chunks, docs, forms, all_metrics, all_orgs, archetype, subject)

    c0 = use_chunks[0] if use_chunks else None
    c1 = use_chunks[1] if len(use_chunks) > 1 else c0
    c2 = use_chunks[2] if len(use_chunks) > 2 else c1
    c3 = use_chunks[3] if len(use_chunks) > 3 else c2
    c4 = use_chunks[4] if len(use_chunks) > 4 else c3
    c5 = use_chunks[5] if len(use_chunks) > 5 else c4

    # Build reusable rich visual slide builders
    def _mk_matrix_slide(tag: str) -> dict[str, Any]:
        matrix_rows = []
        for ch in use_chunks[:4]:
            dls = list(dict.fromkeys(_DEADLINE_RE.findall(ch.get("content") or "")))
            orgs = list(dict.fromkeys(_BODY_ORG_RE.findall(ch.get("content") or "")))
            matrix_rows.append(
                [
                    _clean_line(ch.get("heading") or ch.get("doc_title") or "조항", 16),
                    _clean_line(", ".join(dls[:2]) if dls else "원문 기준", 16),
                    _clean_line(", ".join(orgs[:2]) if orgs else str(ch.get("category") or "소관"), 14),
                    f"p.{ch.get('page_start', 1)}",
                ]
            )
        return {
            "layout": "comparison_matrix",
            "index_tag": tag,
            "title": "핵심 조항별 기준 · 소관 · 원문 쪽수 요약",
            "table_headers": ["조항 · 항목", "핵심 기준·기한", "소관 · 기관", "근거"],
            "table_rows": matrix_rows,
            "bullets": [],
            "citation": _make_colophon(c3, nb_name),
            "doc_id": (c3 or {}).get("doc_id", ""),
            "page_start": (c3 or {}).get("page_start", 1),
            "speaker_notes": "각 조항의 핵심 기준과 소관 기관을 한 표에서 즉시 대조할 수 있습니다.",
        }

    def _mk_bar_slide(tag: str) -> dict[str, Any]:
        return {
            "layout": "visual_bar_chart",
            "index_tag": tag,
            "title": f"'{bars[0]['label'] if bars else subject}' 영역에 핵심 근거가 집중됩니다",
            "bars": bars,
            "takeaway": f"총 {len(citations)}건의 검증 조항 중 상위 1개 영역({bars[0]['display']})을 우선 검토하세요." if bars else "",
            "bullets": [f"{b['label']} · {b['display']}" for b in bars[:3]],
            "citation": _make_colophon(c2, nb_name),
            "doc_id": (c2 or {}).get("doc_id", ""),
            "page_start": (c2 or {}).get("page_start", 1),
            "speaker_notes": "편집 가능한 가로 막대 차트로 논의 우선순위를 명확히 보여줍니다.",
        }

    def _mk_donut_slide(tag: str) -> dict[str, Any]:
        ds = vspecs["donut_composition"]
        return {
            "layout": "donut_composition",
            "index_tag": tag,
            "title": "근거 문서와 핵심 영역의 구성 비율",
            "segments": ds["segments"],
            "center_value": ds["center_value"],
            "center_label": ds["center_label"],
            "takeaway": ds["takeaway"],
            "bullets": [f"{sg['label']} ({sg['pct']}%)" for sg in ds["segments"][:3]],
            "citation": _make_colophon(c2, nb_name),
            "doc_id": (c2 or {}).get("doc_id", ""),
            "page_start": (c2 or {}).get("page_start", 1),
            "speaker_notes": "전체 근거 가운데 어떤 영역이 가장 큰 비중을 차지하는지 원형 차트로 짚습니다.",
        }

    def _mk_stat_trio_slide(tag: str) -> dict[str, Any]:
        items = vspecs["stat_trio"]
        return {
            "layout": "stat_trio",
            "index_tag": tag,
            "title": "한눈에 잡히는 3대 핵심 수치와 기준",
            "items": items,
            "bullets": [f"{it['label']}: {it['value']}" for it in items],
            "citation": _make_colophon(c0, nb_name),
            "doc_id": (c0 or {}).get("doc_id", ""),
            "page_start": (c0 or {}).get("page_start", 1),
            "speaker_notes": "핵심 지표 세 가지를 나란히 배치해 청중이 3초 안에 전체 규모를 파악하도록 합니다.",
        }

    def _mk_image_slide(tag: str) -> dict[str, Any]:
        im = vspecs["image_spotlight"]
        spot_ch = im["chunk"] or c1
        return {
            "layout": "image_spotlight",
            "index_tag": tag,
            "title": im["title"],
            "lead": im["lead"],
            "image_caption": im["image_caption"],
            "image_prompt": build_slide_art_prompt(theme_id, archetype["id"], im["title"], (spot_ch or {}).get("content") or ""),
            "bullets": im["bullets"],
            "citation": _make_colophon(spot_ch, nb_name),
            "doc_id": (spot_ch or {}).get("doc_id", ""),
            "page_start": (spot_ch or {}).get("page_start", 1),
            "speaker_notes": "분위기를 환기하는 에디토리얼 비주얼과 핵심 원문 요약 3줄을 함께 보여줍니다.",
        }

    def _mk_hierarchy_slide(tag: str) -> dict[str, Any]:
        ht = vspecs["hierarchy_tree"]
        return {
            "layout": "hierarchy_tree",
            "index_tag": tag,
            "title": "상위 근거에서 하위 실행으로 이어지는 위계도",
            "root": ht["root"],
            "root_sub": ht["root_sub"],
            "branches": ht["branches"],
            "bullets": [f"{b['title']} ({b['badge']})" for b in ht["branches"][:3]],
            "citation": _make_colophon(c1, nb_name),
            "doc_id": (c1 or {}).get("doc_id", ""),
            "page_start": (c1 or {}).get("page_start", 1),
            "speaker_notes": "최상위 주체와 하위 규정·부서 간의 관계를 구조도로 설명합니다.",
        }

    def _mk_quadrant_slide(tag: str) -> dict[str, Any]:
        qm = vspecs["quadrant_matrix"]
        return {
            "layout": "quadrant_matrix",
            "index_tag": tag,
            "title": "중요도와 절차 복잡도로 본 실행 우선순위",
            "x_axis": qm["x_axis"],
            "y_axis": qm["y_axis"],
            "quadrants": qm["quadrants"],
            "bullets": [q["title"] for q in qm["quadrants"][:4]],
            "citation": _make_colophon(c4, nb_name),
            "doc_id": (c4 or {}).get("doc_id", ""),
            "page_start": (c4 or {}).get("page_start", 1),
            "speaker_notes": "좌상단 강조 영역의 기준부터 먼저 점검하고 나머지 영역을 순차적으로 확인합니다.",
        }

    def _mk_decision_slide(tag: str) -> dict[str, Any]:
        df = vspecs["decision_flow"]
        return {
            "layout": "decision_flow",
            "index_tag": tag,
            "title": "요건 충족 여부에 따른 실무 판단 흐름도",
            "start": df["start"],
            "gate": df["gate"],
            "yes_label": df["yes_label"],
            "yes_outcome": df["yes_outcome"],
            "no_label": df["no_label"],
            "no_outcome": df["no_outcome"],
            "detail": df["detail"],
            "bullets": [df["start"], df["yes_outcome"], df["no_outcome"]],
            "citation": _make_colophon(c1, nb_name),
            "doc_id": (c1 or {}).get("doc_id", ""),
            "page_start": (c1 or {}).get("page_start", 1),
            "speaker_notes": "실무자가 현장에서 예·아니오 분기를 따라 즉시 판단할 수 있는 의사결정 흐름도입니다.",
        }

    def _mk_process_slide(tag: str) -> dict[str, Any]:
        rail_steps = [
            {
                "num": f"0{i + 1}",
                "heading": _clean_line(ch.get("heading") or f"단계 {i + 1}", 16),
                "detail": _clean_line((_split_sentences(ch.get("content") or "", 1, 46) or [ch.get("doc_title", "")])[0], 46),
            }
            for i, ch in enumerate(use_chunks[:4])
        ]
        return {
            "layout": "process_rail",
            "index_tag": tag,
            "title": "사전 검토부터 확정까지 이어지는 실행 순서",
            "steps": rail_steps,
            "bullets": [f"{st['num']} {st['heading']}" for st in rail_steps],
            "citation": _make_colophon(c4, nb_name),
            "doc_id": (c4 or {}).get("doc_id", ""),
            "page_start": (c4 or {}).get("page_start", 1),
            "speaker_notes": "시간 순서대로 각 단계에서 확인해야 할 사항을 간결히 안내합니다.",
        }

    def _mk_quote_slide(tag: str) -> dict[str, Any]:
        if pq:
            return {
                "layout": "pull_quote",
                "index_tag": tag,
                "title": "기준의 본질을 압축한 원문 인용",
                "quote": pq["quote"],
                "attribution": _make_colophon(pq["chunk"], nb_name),
                "bullets": [],
                "citation": _make_colophon(pq["chunk"], nb_name),
                "doc_id": pq["chunk"].get("doc_id", ""),
                "page_start": pq["chunk"].get("page_start", 1),
                "speaker_notes": "숨을 고르는 슬라이드입니다. 인용구로 청중의 집중을 다시 모읍니다.",
            }
        return {
            "layout": "section_breather",
            "index_tag": "02",
            "title": "이제 실무 기준과 비교표를 확인합니다",
            "subtitle": f"관련 의결 기관: {', '.join(all_orgs[:3])}" if all_orgs else f"{subject} 실무 적용",
            "bullets": [],
            "citation": _make_colophon(c2, nb_name),
            "speaker_notes": "후반부 실무 비교 파트로 전환하는 챕터 간지입니다.",
        }

    def _mk_split_slide(tag: str) -> dict[str, Any]:
        split_rows = [
            {
                "label": _clean_line(ch.get("heading") or f"기준 {i + 1}", 18),
                "detail": _clean_line((_split_sentences(ch.get("content") or "", 1, 58) or [""])[0], 58),
            }
            for i, ch in enumerate(use_chunks[:3])
        ]
        return {
            "layout": "asymmetric_split",
            "index_tag": tag,
            "title": _extract_action_title((c1 or {}).get("heading") or "", (c1 or {}).get("content") or "", "전체를 떠받치는 3가지 핵심 축"),
            "lead": f"선택된 {len(docs)}권의 상위·하위 문서를 관통하는 핵심 원칙입니다.",
            "rows": split_rows,
            "bullets": [f"{r['label']} — {r['detail']}" for r in split_rows],
            "citation": _make_colophon(c1, nb_name),
            "doc_id": (c1 or {}).get("doc_id", ""),
            "page_start": (c1 or {}).get("page_start", 1),
            "speaker_notes": "좌측에서 전체 원칙을 선언하고 우측 3줄을 위에서 아래로 짚어 설명합니다.",
        }

    def _mk_contrast_slide(tag: str) -> dict[str, Any]:
        left_pts = _split_sentences((c3 or {}).get("content") or "", limit=3, max_len=56)
        right_pts = _split_sentences((c5 or c4 or {}).get("content") or "", limit=3, max_len=56)
        return {
            "layout": "contrast_duet",
            "index_tag": tag,
            "title": "원칙 기준과 현장 예외 상황을 나란히 봅니다",
            "left_title": "원칙 · 기본 기준",
            "left_bullets": left_pts or ["상위 법규 조항 우선 적용"],
            "right_title": "예외 · 현장 점검",
            "right_bullets": right_pts or ["단서 조항 및 기한 재확인"],
            "bullets": (left_pts[:2] + right_pts[:2])[:4],
            "citation": _make_colophon(c5, nb_name),
            "doc_id": (c5 or {}).get("doc_id", ""),
            "page_start": (c5 or {}).get("page_start", 1),
            "speaker_notes": "좌우 대조 레이아웃으로 실무에서 헷갈리는 예외를 명확히 구분합니다.",
        }

    subtitle_line = (
        f"{len(docs)}권 원문 검증 · {archetype['label']}"
        if tone == "간결한 핵심체"
        else (
            f"원문 {len(docs)}권을 흐름대로 쉽게 정리한 {archetype['label']} 발표안"
            if tone == "친근한 설명체"
            else f"검증된 원문 {len(docs)}권 · 조항 {len(citations)}건을 재구성한 {archetype['label']}"
        )
    )

    slides: list[dict[str, Any]] = [
        # Slide 1: Editorial Monolith Cover
        {
            "slide_no": 1,
            "layout": "cover",
            "index_tag": archetype["label"],
            "title": _clean_line(subject, 36),
            "subtitle": subtitle_line,
            "colophon": f"{nb_name}  ·  근거 문서 {len(docs)}권",
            "bullets": [f"{d.get('title', '')} ({d.get('page_count', 0)}쪽)" for d in docs[:3]],
            "citation": "",
            "speaker_notes": f"'{subject}' 발표를 시작합니다. {archetype['label']} 흐름에 맞춰 검증된 원문 {len(docs)}권의 핵심만 엮었습니다.",
        }
    ]

    def _mk_hero_metric_slide(tag: str) -> dict[str, Any]:
        primary_val = all_metrics[0] if all_metrics else f"{len(citations)}건"
        primary_lbl = "핵심 기준 수치" if all_metrics else "검증 원문 근거"
        pts = _split_sentences((c0 or {}).get("content") or "", limit=3, max_len=56)
        return {
            "layout": "hero_metric",
            "index_tag": tag,
            "metric_value": primary_val,
            "metric_label": primary_lbl,
            "title": _extract_action_title((c0 or {}).get("heading") or "", (c0 or {}).get("content") or "", "핵심 기준 한눈에 보기"),
            "bullets": pts or [f"검증 문서 {len(docs)}권 기준 핵심 조항 요약"],
            "citation": _make_colophon(c0, nb_name),
            "doc_id": (c0 or {}).get("doc_id", ""),
            "page_start": (c0 or {}).get("page_start", 1),
            "speaker_notes": f"무대 화면 중앙의 핵심 수치 '{primary_val}'에 시선을 집중시키며 배경을 설명합니다.",
        }

    def _mk_asymmetric_slide(tag: str) -> dict[str, Any]:
        sents = _split_sentences((c1 or {}).get("content") or "", limit=3, max_len=62)
        rows = [{"label": f"요점 0{i + 1}", "detail": s} for i, s in enumerate(sents)]
        if not rows:
            rows = [{"label": "요점 01", "detail": _clean_line((c1 or {}).get("heading") or subject, 56)}]
        return {
            "layout": "asymmetric_split",
            "index_tag": tag,
            "title": _extract_action_title((c1 or {}).get("heading") or "", (c1 or {}).get("content") or "", "핵심 구조 분할 정리"),
            "lead": _clean_line((c1 or {}).get("doc_title") or subject, 44),
            "rows": rows,
            "bullets": [r["detail"] for r in rows[:3]],
            "citation": _make_colophon(c1, nb_name),
            "doc_id": (c1 or {}).get("doc_id", ""),
            "page_start": (c1 or {}).get("page_start", 1),
            "speaker_notes": "좌측 핵심 명제와 우측 번호형 요점을 비대칭 분할로 읽어 나갑니다.",
        }

    def _mk_breather_slide(tag: str) -> dict[str, Any]:
        return {
            "layout": "section_breather",
            "index_tag": tag,
            "title": _extract_action_title((c2 or {}).get("heading") or "", (c2 or {}).get("content") or "", "핵심 전환점"),
            "subtitle": f"{nb_name}  ·  원문 흐름 전환",
            "bullets": [],
            "citation": _make_colophon(c2, nb_name),
            "doc_id": (c2 or {}).get("doc_id", ""),
            "page_start": (c2 or {}).get("page_start", 1),
            "speaker_notes": "청중의 호흡을 잠시 고르고 다음 장의 핵심 적용으로 넘어가는 전환 슬라이드입니다.",
        }

    _builder_map = {
        "stat_trio": _mk_stat_trio_slide,
        "image_spotlight": _mk_image_slide,
        "hierarchy_tree": _mk_hierarchy_slide,
        "visual_bar_chart": _mk_bar_slide,
        "donut_composition": _mk_donut_slide,
        "pull_quote": _mk_quote_slide,
        "comparison_matrix": _mk_matrix_slide,
        "decision_flow": _mk_decision_slide,
        "quadrant_matrix": _mk_quadrant_slide,
        "process_rail": _mk_process_slide,
        "contrast_duet": _mk_contrast_slide,
        "hero_metric": _mk_hero_metric_slide,
        "asymmetric_split": _mk_asymmetric_slide,
        "section_breather": _mk_breather_slide,
    }
    _layout_labels = {
        "stat_trio": "핵심 지표",
        "image_spotlight": "핵심 장면",
        "hierarchy_tree": "구조·위계도",
        "visual_bar_chart": "근거 비중",
        "donut_composition": "구성 비율",
        "pull_quote": "원문 인용",
        "comparison_matrix": "기준 대조표",
        "decision_flow": "판단 흐름",
        "quadrant_matrix": "4분면 매트릭스",
        "process_rail": "진행 단계",
        "contrast_duet": "좌우 대조",
        "hero_metric": "핵심 수치",
        "asymmetric_split": "핵심 분할",
        "section_breather": "호흡 전환",
    }

    # Theme-driven structural rhythm when user explicitly picks a presentation style
    arch_id = archetype["id"]
    if format_explicit and req_theme in THEME_LAYOUT_BLUEPRINTS:
        seq = THEME_LAYOUT_BLUEPRINTS[req_theme][scale]
        for sidx, lkey in enumerate(seq, 1):
            bfn = _builder_map.get(lkey, _mk_asymmetric_slide)
            slides.append(bfn(f"{sidx:02d}  {_layout_labels.get(lkey, '핵심')}"))
    elif scale == "short":
        # 5 slides total (Cover + 3 multi-modal + Closing)
        if arch_id == "sacred_literary":
            slides.extend([_mk_image_slide("01  핵심 장면"), _mk_quote_slide("02  원문 문장"), _mk_process_slide("03  묵상 흐름")])
        elif arch_id == "data_executive":
            slides.extend([_mk_stat_trio_slide("01  핵심 지표"), _mk_bar_slide("02  근거 비중"), _mk_image_slide("03  핵심 인사이트")])
        elif arch_id == "seminar_workshop":
            slides.extend([_mk_image_slide("01  주제 열기"), _mk_process_slide("02  실천 단계"), _mk_donut_slide("03  학습 구성")])
        else:
            slides.extend([_mk_image_slide("01  핵심 개관"), _mk_decision_slide("02  판단 흐름"), _mk_stat_trio_slide("03  핵심 수치")])
    elif scale == "medium":
        # 8 slides total (Cover + 6 rich multi-modal incl. image + table + chart + diagram + Closing)
        if arch_id == "sacred_literary":
            slides.extend([
                _mk_image_slide("01  핵심 장면"),
                _mk_quote_slide("02  원문 문장"),
                _mk_hierarchy_slide("03  말씀 구조"),
                _mk_donut_slide("04  본문 비중"),
                _mk_matrix_slide("05  핵심 정리표"),
                _mk_process_slide("06  삶의 적용"),
            ])
        elif arch_id == "data_executive":
            slides.extend([
                _mk_stat_trio_slide("01  핵심 지표"),
                _mk_bar_slide("02  비중 비교"),
                _mk_donut_slide("03  구성 비율"),
                _mk_image_slide("04  핵심 메시지"),
                _mk_matrix_slide("05  데이터 대조표"),
                _mk_quadrant_slide("06  우선순위"),
            ])
        elif arch_id == "seminar_workshop":
            slides.extend([
                _mk_image_slide("01  주제 열기"),
                _mk_stat_trio_slide("02  핵심 요약"),
                _mk_process_slide("03  진행 단계"),
                _mk_quadrant_slide("04  적용 매트릭스"),
                _mk_matrix_slide("05  안내 기준표"),
                _mk_donut_slide("06  구성 비율"),
            ])
        else:
            # governance_monograph default
            slides.extend([
                _mk_stat_trio_slide("01  핵심 기준"),
                _mk_hierarchy_slide("02  규범 위계도"),
                _mk_image_slide("03  핵심 조항"),
                _mk_bar_slide("04  근거 분포"),
                _mk_matrix_slide("05  조항 대조표"),
                _mk_decision_slide("06  판단 흐름도"),
            ])
    else:
        # 11 slides total (full flagship showcase combining ALL visual modalities!)
        slides.extend([
            _mk_stat_trio_slide("01  핵심 지표"),
            _mk_image_slide("02  핵심 장면"),
            _mk_hierarchy_slide("03  규범 위계도"),
            _mk_bar_slide("04  근거 비중"),
            _mk_donut_slide("05  구성 비율"),
            _mk_quote_slide("06  원문 문장"),
            _mk_matrix_slide("07  기준 대조표"),
            _mk_decision_slide("08  판단 흐름도"),
            _mk_quadrant_slide("09  우선순위"),
        ])

    # Final Slide: Closing Thesis + QR verification badge
    closing_actions = [
        f"상위 근거 문서({docs[0].get('title', '원문') if docs else '원문'})의 핵심 기준 대조 확인",
        f"{', '.join(all_orgs[:2]) if all_orgs else '담당 위원회'} 검토 및 적용 범위 확정",
        f"연계 서식({len(forms[:4])}종) 구비 및 결과 기록 보관",
    ]
    slides.append(
        {
            "slide_no": len(slides) + 1,
            "layout": "closing_thesis",
            "index_tag": "마무리",
            "title": archetype["closing_title"],
            "bullets": closing_actions,
            "qr_note": f"LEXIA · {nb_name}",
            "colophon": f"{nb_name}  ·  LEXIA 검증 덱",
            "citation": "",
            "speaker_notes": "한 문장 결론을 또렷하게 남기고, 아래 3가지 실행 항목에 대해 합의를 구하며 발표를 마칩니다.",
        }
    )

    slides = _ensure_no_consecutive_dups(slides)
    visual_toolkit = summarize_visual_toolkit(slides)

    title = f"{topic} ({theme['label']}) 슬라이드 덱" if topic else f"{nb_name} ({theme['label']}) 브리핑 덱"
    payload: dict[str, Any] = {
        "kind": "visual_deck",
        "theme_id": theme_id,
        "theme_palette": theme,
        "archetype_id": archetype["id"],
        "archetype_label": archetype["label"],
        "selected_format": theme_id,
        "format_label": theme["label"],
        "tone": tone,
        "length": length,
        "slides": slides,
        "kpi_badges": all_metrics,
        "visual_toolkit": visual_toolkit,
        "reference_lineage": [r["name"] for r in TOP_50_PPT_REFERENCES[:8]],
    }
    payload["quality_report"] = score_deck_quality(payload)

    md_lines = [
        f"# {title}",
        f"> 결: {archetype['label']} · 테마: {theme['label']} · 품질 점수: {payload['quality_report']['overall_score']}/100 ({payload['quality_report']['grade']})",
        "",
    ]
    for sl in slides:
        md_lines.append(f"## {sl['slide_no']}. {sl['title']}")
        if sl.get("quote"):
            md_lines.append(f"> \"{sl['quote']}\"")
        for b in sl.get("bullets") or []:
            md_lines.append(f"- {b}")
        if sl.get("citation"):
            md_lines.append(f"  - 출처: {sl['citation']}")
        md_lines.append("")
    return title, payload, "\n".join(md_lines), citations


# ── 5. Native PowerPoint (.pptx) Flagship Renderer ──────────────────────────
def _rgb_tuple(hx: str) -> tuple[int, int, int]:
    h = hx.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def render_flagship_pptx(artifact: dict[str, Any]) -> bytes:
    """Render all 16 multi-modal layouts to editable 16:9 PowerPoint (.pptx) with native charts, images & QR."""
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Inches, Pt

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    payload = artifact.get("payload") or {}
    theme_id = str(payload.get("theme_id") or payload.get("selected_format") or "keynote_ivory")
    pal = PPT_THEMES.get(theme_id, PPT_THEMES["keynote_ivory"])

    def _c(key: str) -> RGBColor:
        return RGBColor(*_rgb_tuple(pal[key]))

    c_bg = _c("bg")
    c_cover_bg = _c("cover_bg")
    c_cover_ink = _c("cover_ink")
    c_cover_sub = _c("cover_sub")
    c_breather_bg = _c("breather_bg")
    c_breather_ink = _c("breather_ink")
    c_rule = _c("rule")
    c_ink = _c("ink")
    c_muted = _c("muted")
    c_accent = _c("accent")
    c_kicker = _c("kicker")
    c_bar_muted = _c("bar_muted")
    c_card = _c("card_bg")

    sans = "맑은 고딕"
    serif = "바탕"

    def _hline(sl: Any, x: float, y: float, w: float, color: RGBColor, pt: float = 0.75) -> None:
        sh = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Pt(pt))
        sh.fill.solid()
        sh.fill.fore_color.rgb = color
        sh.line.fill.background()

    def _vline(sl: Any, x: float, y: float, h: float, color: RGBColor, pt: float = 0.75) -> None:
        sh = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Pt(pt), Inches(h))
        sh.fill.solid()
        sh.fill.fore_color.rgb = color
        sh.line.fill.background()

    def _txt(
        sl: Any, x: float, y: float, w: float, h: float, text: str,
        size: float, color: RGBColor, font: str = sans, bold: bool = False,
        align: Any = PP_ALIGN.LEFT,
    ) -> Any:
        tb = sl.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = tb.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.alignment = align
        p.text = str(text or "")
        p.font.name = font
        p.font.size = Pt(size)
        p.font.bold = bold
        p.font.color.rgb = color
        return tb

    slides = list(payload.get("slides") or [])
    if not slides:
        slides = [{"layout": "cover", "title": artifact.get("title", "LEXIA"), "subtitle": "", "index_tag": ""}]

    total_sl = min(14, len(slides))
    for idx, raw_sd in enumerate(slides[:14], 1):
        sd = _normalize_slide_fields(raw_sd)
        sl = prs.slides.add_slide(blank)
        layout = str(sd.get("layout") or "asymmetric_split")
        fill = sl.background.fill
        fill.solid()

        if layout == "cover":
            fill.fore_color.rgb = c_cover_bg
            _txt(sl, 0.95, 1.1, 8.0, 0.4, sd.get("index_tag") or "", 13, c_kicker, sans, True)
            _hline(sl, 0.95, 1.62, 11.4, c_cover_sub if theme_id in ("executive_navy", "dark_keynote", "swiss_vermilion", "sanctuary_parchment") else c_rule, 0.75)
            _txt(sl, 0.95, 2.35, 10.6, 2.1, sd.get("title") or "", 44, c_cover_ink, serif, True)
            _txt(sl, 0.95, 4.65, 9.6, 0.85, sd.get("subtitle") or "", 18, c_cover_sub, sans, False)
            _hline(sl, 0.95, 6.42, 11.4, c_cover_sub if theme_id in ("executive_navy", "dark_keynote", "swiss_vermilion", "sanctuary_parchment") else c_rule, 0.6)
            _txt(sl, 0.95, 6.58, 8.0, 0.4, sd.get("colophon") or "LEXIA", 11.5, c_cover_sub, sans, False)
            _txt(sl, 11.2, 6.58, 1.15, 0.4, f"01 / {total_sl:02d}", 11.5, c_cover_sub, sans, False, PP_ALIGN.RIGHT)
        elif layout in ("section_breather", "closing_thesis"):
            fill.fore_color.rgb = c_breather_bg
            if layout == "section_breather":
                _txt(sl, 0.9, 1.4, 4.0, 1.8, str(sd.get("index_tag") or "02"), 96, c_kicker, serif, True)
                _hline(sl, 0.95, 3.45, 3.2, c_kicker, 1.2)
                _txt(sl, 0.95, 3.85, 10.5, 1.5, sd.get("title") or "", 34, c_breather_ink, serif, True)
                _txt(sl, 0.95, 5.45, 9.5, 0.6, sd.get("subtitle") or "", 16, c_cover_sub, sans, False)
            else:
                _txt(sl, 0.95, 1.0, 6.0, 0.4, sd.get("index_tag") or "마무리", 12.5, c_kicker, sans, True)
                _txt(sl, 0.95, 1.85, 8.8, 1.9, sd.get("title") or "", 36, c_breather_ink, serif, True)
                _hline(sl, 0.95, 4.15, 11.4, c_kicker, 1.0)
                for bi, bt in enumerate((sd.get("bullets") or [])[:3]):
                    _txt(sl, 0.95, 4.48 + bi * 0.62, 0.6, 0.45, f"0{bi + 1}", 14, c_kicker, sans, True)
                    _txt(sl, 1.65, 4.48 + bi * 0.62, 8.4, 0.5, bt, 16, c_breather_ink, sans, False)
                # Crisp QR verification badge in lower-right corner
                qr_text = str(sd.get("qr_note") or sd.get("colophon") or artifact.get("title") or "LEXIA")
                try:
                    qr_bytes = generate_qr_png_bytes(qr_text, fg_hex=pal["cover_bg"], bg_hex="#FFFFFF")
                    sl.shapes.add_picture(io.BytesIO(qr_bytes), Inches(10.75), Inches(4.55), width=Inches(1.55), height=Inches(1.55))
                    _txt(sl, 10.55, 6.14, 1.95, 0.3, "원문 검증 QR", 10, c_cover_sub, sans, False, PP_ALIGN.CENTER)
                except Exception:
                    pass
            _txt(sl, 11.2, 6.62, 1.15, 0.35, f"{idx:02d} / {total_sl:02d}", 11, c_cover_sub, sans, False, PP_ALIGN.RIGHT)
        else:
            # Clean light/dark editorial canvas — ZERO floating accent bar above title!
            fill.fore_color.rgb = c_bg
            _txt(sl, 0.9, 0.56, 6.0, 0.35, sd.get("index_tag") or "", 11.5, c_muted, sans, True)
            _txt(sl, 0.9, 0.98, 11.5, 0.95, sd.get("title") or "", 27, c_ink, serif, True)
            _hline(sl, 0.9, 2.02, 11.5, c_rule, 0.75)

            if layout == "hero_metric":
                _txt(sl, 0.9, 2.65, 4.9, 1.65, str(sd.get("metric_value") or ""), 78, c_accent, serif, True)
                _txt(sl, 0.95, 4.45, 4.7, 0.5, str(sd.get("metric_label") or ""), 14, c_muted, sans, True)
                _vline(sl, 6.15, 2.55, 3.3, c_rule, 0.9)
                tb = sl.shapes.add_textbox(Inches(6.65), Inches(2.75), Inches(5.7), Inches(3.0))
                tf = tb.text_frame
                tf.word_wrap = True
                for bi, bt in enumerate((sd.get("bullets") or [])[:3]):
                    p = tf.paragraphs[0] if bi == 0 else tf.add_paragraph()
                    p.text = str(bt)
                    p.space_after = Pt(18)
                    p.font.name = sans
                    p.font.size = Pt(17)
                    p.font.color.rgb = c_ink
            elif layout == "pull_quote":
                _txt(sl, 0.95, 2.35, 1.0, 1.0, "“", 76, c_kicker, serif, True)
                _txt(sl, 1.55, 2.95, 10.2, 2.1, str(sd.get("quote") or ""), 28, c_ink, serif, False, PP_ALIGN.CENTER)
                _hline(sl, 5.4, 5.25, 2.5, c_accent, 1.0)
                _txt(sl, 1.55, 5.5, 10.2, 0.45, str(sd.get("attribution") or sd.get("citation") or ""), 13, c_muted, sans, True, PP_ALIGN.CENTER)
            elif layout == "visual_bar_chart":
                bars = list(sd.get("bars") or [])[:5]
                if bars:
                    cd = CategoryChartData()
                    cd.categories = [str(b.get("label") or f"항목 {bi + 1}")[:18] for bi, b in enumerate(bars)]
                    vals: list[float] = []
                    for b in bars:
                        try:
                            vals.append(float(b.get("value") if b.get("value") is not None else (b.get("pct") or 10)))
                        except (TypeError, ValueError):
                            vals.append(float(b.get("pct") or 10))
                    cd.add_series("비중", vals)
                    ch_shape = sl.shapes.add_chart(
                        XL_CHART_TYPE.BAR_CLUSTERED, Inches(0.9), Inches(2.28), Inches(11.5), Inches(3.75), cd
                    )
                    chart = ch_shape.chart
                    chart.has_title = False
                    chart.has_legend = False
                    plot = chart.plots[0]
                    plot.has_data_labels = True
                    plot.data_labels.font.name = sans
                    plot.data_labels.font.size = Pt(11.5)
                    plot.data_labels.font.color.rgb = c_ink
                    series = plot.series[0]
                    for bi, b in enumerate(bars):
                        pt_obj = series.points[bi]
                        pt_obj.format.fill.solid()
                        pt_obj.format.fill.fore_color.rgb = c_accent if b.get("highlight") or bi == 0 else c_muted
                    cat_axis = chart.category_axis
                    cat_axis.tick_labels.font.name = sans
                    cat_axis.tick_labels.font.size = Pt(12)
                    cat_axis.tick_labels.font.color.rgb = c_ink
                    val_axis = chart.value_axis
                    val_axis.has_major_gridlines = True
                    val_axis.tick_labels.font.size = Pt(10.5)
                    val_axis.tick_labels.font.color.rgb = c_muted
                if sd.get("takeaway"):
                    _hline(sl, 0.9, 6.12, 11.5, c_rule, 0.6)
                    _txt(sl, 0.9, 6.22, 11.5, 0.38, str(sd["takeaway"]), 12.5, c_accent, sans, True)
            elif layout == "donut_composition":
                segs = list(sd.get("segments") or [])[:5]
                if segs:
                    cd = CategoryChartData()
                    cd.categories = [str(sg.get("label") or "")[:16] for sg in segs]
                    cd.add_series("구성", [max(1, int(sg.get("value") or sg.get("pct") or 1)) for sg in segs])
                    ch_shape = sl.shapes.add_chart(
                        XL_CHART_TYPE.DOUGHNUT, Inches(0.9), Inches(2.25), Inches(5.6), Inches(4.15), cd
                    )
                    chart = ch_shape.chart
                    chart.has_title = False
                    chart.has_legend = True
                    chart.legend.position = XL_LEGEND_POSITION.BOTTOM
                    chart.legend.include_in_layout = False
                    chart.legend.font.name = sans
                    chart.legend.font.size = Pt(11)
                    chart.legend.font.color.rgb = c_ink
                    slice_colors = [c_accent, c_kicker, c_muted, c_bar_muted, c_rule]
                    series = chart.plots[0].series[0]
                    for si_c in range(len(segs)):
                        pt_obj = series.points[si_c]
                        pt_obj.format.fill.solid()
                        pt_obj.format.fill.fore_color.rgb = slice_colors[si_c % len(slice_colors)]
                # Right-side narrative legend & takeaway
                _vline(sl, 6.85, 2.45, 3.6, c_rule, 0.9)
                _txt(sl, 7.25, 2.45, 5.1, 0.85, str(sd.get("center_value") or ""), 44, c_accent, serif, True)
                _txt(sl, 7.25, 3.3, 5.1, 0.38, str(sd.get("center_label") or "핵심 구성"), 13, c_muted, sans, True)
                for si_l, sg in enumerate(segs[:4]):
                    ly = 3.85 + si_l * 0.48
                    sw = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(7.25), Inches(ly + 0.08), Inches(0.22), Inches(0.22))
                    sw.fill.solid()
                    sw.fill.fore_color.rgb = [c_accent, c_kicker, c_muted, c_bar_muted][si_l % 4]
                    sw.line.fill.background()
                    _txt(sl, 7.6, ly, 3.6, 0.36, str(sg.get("label") or ""), 13.5, c_ink, sans, si_l == 0)
                    _txt(sl, 11.2, ly, 1.15, 0.36, f"{sg.get('pct', 0)}%", 13.5, c_accent if si_l == 0 else c_muted, sans, True, PP_ALIGN.RIGHT)
                if sd.get("takeaway"):
                    _hline(sl, 7.25, 5.82, 5.1, c_rule, 0.6)
                    _txt(sl, 7.25, 5.92, 5.1, 0.5, str(sd["takeaway"]), 12, c_accent, sans, True)
            elif layout == "image_spotlight":
                # Left 55% embedded PNG artwork, right 45% editorial lead + hairline bullets
                img_bytes: bytes | None = None
                img_file = str(sd.get("image_file") or "")
                if img_file and is_safe_media_filename(img_file):
                    cand = get_studio_media_dir() / img_file
                    if cand.exists():
                        img_bytes = cand.read_bytes()
                if not img_bytes:
                    img_bytes = render_editorial_fallback_png(pal, str(sd.get("title") or "LEXIA"), str(sd.get("image_caption") or ""), seed_key=f"pptx:{idx}:{theme_id}")
                sl.shapes.add_picture(io.BytesIO(img_bytes), Inches(0.9), Inches(2.35), width=Inches(6.55), height=Inches(3.68))
                if sd.get("image_caption"):
                    _txt(sl, 0.9, 6.12, 6.55, 0.35, str(sd["image_caption"]), 11, c_muted, sans, False)
                _txt(sl, 7.85, 2.42, 4.55, 1.25, str(sd.get("lead") or ""), 17.5, c_ink, serif, True)
                _hline(sl, 7.85, 3.72, 2.2, c_accent, 1.2)
                for bi, bt in enumerate((sd.get("bullets") or [])[:3]):
                    by = 3.98 + bi * 0.82
                    _txt(sl, 7.85, by, 4.55, 0.68, f"—  {str(bt)}", 13.5, c_ink, sans, False)
                    if bi < len((sd.get("bullets") or [])[:3]) - 1:
                        _hline(sl, 7.85, by + 0.72, 4.55, c_rule, 0.5)
            elif layout == "stat_trio":
                items = list(sd.get("items") or [])[:3]
                n_it = max(1, len(items))
                col_w = 11.5 / n_it
                for ii, it in enumerate(items):
                    ix = 0.9 + ii * col_w
                    if ii > 0:
                        _vline(sl, ix - 0.18, 2.55, 3.45, c_rule, 0.9)
                    ring = sl.shapes.add_shape(MSO_SHAPE.DONUT, Inches(ix + 0.1), Inches(2.58), Inches(0.76), Inches(0.76))
                    ring.fill.solid()
                    ring.fill.fore_color.rgb = c_accent if ii == 0 else (c_kicker if ii == 1 else c_muted)
                    ring.line.fill.background()
                    _txt(sl, ix + 0.1, 3.55, col_w - 0.45, 0.95, str(it.get("value") or ""), 44, c_accent if ii == 0 else c_ink, serif, True)
                    _hline(sl, ix + 0.1, 4.58, col_w - 0.8, c_accent if ii == 0 else c_rule, 1.2)
                    _txt(sl, ix + 0.1, 4.78, col_w - 0.45, 0.75, str(it.get("label") or ""), 15, c_ink, sans, True)
                    if it.get("source"):
                        _txt(sl, ix + 0.1, 5.55, col_w - 0.45, 0.35, str(it["source"]), 11.5, c_muted, sans, False)
            elif layout == "hierarchy_tree":
                branches = list(sd.get("branches") or [])[:4]
                root_box = sl.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(4.55), Inches(2.42), Inches(4.2), Inches(1.02))
                root_box.fill.solid()
                root_box.fill.fore_color.rgb = c_accent
                root_box.line.fill.background()
                _txt(sl, 4.7, 2.56, 3.9, 0.42, str(sd.get("root") or "핵심 체계"), 17, RGBColor(0xFF, 0xFF, 0xFF), sans, True, PP_ALIGN.CENTER)
                _txt(sl, 4.7, 2.98, 3.9, 0.34, str(sd.get("root_sub") or ""), 11.5, RGBColor(0xE8, 0xEE, 0xF5), sans, False, PP_ALIGN.CENTER)
                # Trunk + horizontal bus
                _vline(sl, 6.65, 3.44, 0.48, c_accent, 1.5)
                nb = max(1, len(branches))
                gap = 0.28
                bw = (11.5 - gap * (nb - 1)) / nb
                if nb > 1:
                    _hline(sl, 0.9 + bw / 2, 3.92, 11.5 - bw, c_accent, 1.5)
                for bi, br in enumerate(branches):
                    bx = 0.9 + bi * (bw + gap)
                    _vline(sl, bx + bw / 2, 3.92, 0.44, c_accent, 1.5)
                    card = sl.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(bx), Inches(4.36), Inches(bw), Inches(1.68))
                    card.fill.solid()
                    card.fill.fore_color.rgb = c_card
                    card.line.color.rgb = c_rule
                    card.line.width = Pt(1.0)
                    _hline(sl, bx, 4.36, bw, c_kicker if bi == 0 else c_accent, 3.0)
                    _txt(sl, bx + 0.16, 4.56, bw - 0.32, 0.48, str(br.get("title") or ""), 14.5, c_ink, sans, True, PP_ALIGN.CENTER)
                    _txt(sl, bx + 0.16, 5.06, bw - 0.32, 0.62, str(br.get("sub") or ""), 11.5, c_muted, sans, False, PP_ALIGN.CENTER)
                    if br.get("badge"):
                        _txt(sl, bx + 0.16, 5.64, bw - 0.32, 0.3, str(br["badge"]), 10.5, c_accent, sans, True, PP_ALIGN.CENTER)
            elif layout == "quadrant_matrix":
                quads = list(sd.get("quadrants") or [])[:4]
                qx0, qy0, qw, qh = 1.45, 2.42, 10.65, 3.72
                hw, hh = qw / 2, qh / 2
                # Highlight focus quadrant subtly
                for qi, q in enumerate(quads):
                    cx_q = qi % 2
                    ry_q = qi // 2
                    fx = qx0 + cx_q * hw
                    fy = qy0 + ry_q * hh
                    if q.get("focus"):
                        bg_q = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(fx), Inches(fy), Inches(hw), Inches(hh))
                        bg_q.fill.solid()
                        bg_q.fill.fore_color.rgb = _c("accent_soft")
                        bg_q.line.fill.background()
                    _txt(sl, fx + 0.25, fy + 0.18, hw - 0.5, 0.38, str(q.get("title") or ""), 14.5, c_accent if q.get("focus") else c_ink, sans, True)
                    for ii_q, it_q in enumerate((q.get("items") or [])[:2]):
                        _txt(sl, fx + 0.25, fy + 0.62 + ii_q * 0.45, hw - 0.5, 0.42, f"—  {str(it_q)}", 12, c_ink, sans, False)
                # Crosshair axes
                _hline(sl, qx0, qy0 + hh, qw, c_ink, 1.2)
                _vline(sl, qx0 + hw, qy0, qh, c_ink, 1.2)
                _txt(sl, 0.9, 6.2, 11.2, 0.34, str(sd.get("x_axis") or "절차 복잡도  →"), 11.5, c_muted, sans, True, PP_ALIGN.RIGHT)
                _txt(sl, 0.9, 2.15, 3.0, 0.28, str(sd.get("y_axis") or "↑  규범 중요도"), 11.5, c_muted, sans, True)
            elif layout == "decision_flow":
                # Rounded-rect start -> Diamond decision gate -> Upper YES & Lower NO branches
                st_box = sl.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.95), Inches(3.25), Inches(2.65), Inches(1.2))
                st_box.fill.solid()
                st_box.fill.fore_color.rgb = c_card
                st_box.line.color.rgb = c_accent
                st_box.line.width = Pt(1.5)
                _txt(sl, 1.1, 3.55, 2.35, 0.65, str(sd.get("start") or "안건 접수"), 14.5, c_ink, sans, True, PP_ALIGN.CENTER)

                _hline(sl, 3.6, 3.85, 0.85, c_accent, 2.0)

                dm = sl.shapes.add_shape(MSO_SHAPE.DIAMOND, Inches(4.45), Inches(2.9), Inches(2.8), Inches(1.9))
                dm.fill.solid()
                dm.fill.fore_color.rgb = c_accent
                dm.line.fill.background()
                _txt(sl, 4.82, 3.52, 2.06, 0.72, str(sd.get("gate") or "요건 충족?"), 14, RGBColor(0xFF, 0xFF, 0xFF), sans, True, PP_ALIGN.CENTER)

                # Connectors to YES (top) and NO (bottom)
                _hline(sl, 7.25, 3.85, 0.72, c_accent, 2.0)
                _vline(sl, 7.97, 2.95, 1.9, c_accent, 1.8)
                _hline(sl, 7.97, 2.95, 0.85, c_accent, 2.0)
                _hline(sl, 7.97, 4.85, 0.85, c_kicker, 2.0)
                _txt(sl, 7.95, 2.6, 0.9, 0.3, str(sd.get("yes_label") or "충족"), 11.5, c_accent, sans, True, PP_ALIGN.CENTER)
                _txt(sl, 7.95, 4.94, 0.9, 0.3, str(sd.get("no_label") or "보완"), 11.5, c_kicker, sans, True, PP_ALIGN.CENTER)

                yes_box = sl.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(8.82), Inches(2.42), Inches(3.55), Inches(1.06))
                yes_box.fill.solid()
                yes_box.fill.fore_color.rgb = _c("accent_soft")
                yes_box.line.color.rgb = c_accent
                yes_box.line.width = Pt(1.2)
                _txt(sl, 9.0, 2.7, 3.2, 0.55, str(sd.get("yes_outcome") or "승인 · 시행"), 14.5, c_accent, sans, True, PP_ALIGN.CENTER)

                no_box = sl.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(8.82), Inches(4.32), Inches(3.55), Inches(1.06))
                no_box.fill.solid()
                no_box.fill.fore_color.rgb = c_card
                no_box.line.color.rgb = c_kicker
                no_box.line.width = Pt(1.2)
                _txt(sl, 9.0, 4.6, 3.2, 0.55, str(sd.get("no_outcome") or "단서 조항 재검토"), 14, c_ink, sans, True, PP_ALIGN.CENTER)

                if sd.get("detail"):
                    _hline(sl, 0.95, 5.88, 11.45, c_rule, 0.6)
                    _txt(sl, 0.95, 6.0, 11.45, 0.48, str(sd["detail"]), 12.5, c_muted, sans, False)
            elif layout == "comparison_matrix":
                headers = list(sd.get("table_headers") or ["항목", "기준", "소관", "근거"])
                rows = list(sd.get("table_rows") or [])[:5]
                tbl_shape = sl.shapes.add_table(len(rows) + 1, len(headers), Inches(0.9), Inches(2.42), Inches(11.5), Inches(0.62 * (len(rows) + 1)))
                tbl = tbl_shape.table
                for ci, h_txt in enumerate(headers):
                    cell = tbl.cell(0, ci)
                    cell.fill.solid()
                    cell.fill.fore_color.rgb = c_accent
                    p = cell.text_frame.paragraphs[0]
                    p.text = str(h_txt)
                    p.font.name = sans
                    p.font.size = Pt(12.5)
                    p.font.bold = True
                    p.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
                for ri, r_vals in enumerate(rows, 1):
                    for ci, val in enumerate(r_vals[: len(headers)]):
                        cell = tbl.cell(ri, ci)
                        cell.fill.solid()
                        cell.fill.fore_color.rgb = c_card if ri % 2 == 1 else c_bg
                        p = cell.text_frame.paragraphs[0]
                        p.text = str(val)
                        p.font.name = sans
                        p.font.size = Pt(12)
                        p.font.bold = ci == 0
                        p.font.color.rgb = c_ink
            elif layout == "process_rail":
                steps = list(sd.get("steps") or [])[:4]
                n_st = max(1, len(steps))
                col_w = 11.5 / n_st
                _hline(sl, 0.9, 3.65, 11.5, c_accent, 1.2)
                for si, st in enumerate(steps):
                    sx = 0.9 + si * col_w
                    _txt(sl, sx, 2.55, col_w - 0.35, 0.95, str(st.get("num") or f"0{si + 1}"), 44, c_accent, serif, True)
                    dot = sl.shapes.add_shape(MSO_SHAPE.OVAL, Inches(sx + 0.08), Inches(3.55), Inches(0.22), Inches(0.22))
                    dot.fill.solid()
                    dot.fill.fore_color.rgb = c_accent
                    dot.line.fill.background()
                    _txt(sl, sx, 3.98, col_w - 0.35, 0.5, str(st.get("heading") or ""), 16, c_ink, sans, True)
                    _txt(sl, sx, 4.58, col_w - 0.35, 1.5, str(st.get("detail") or ""), 13.5, c_muted, sans, False)
            elif layout == "contrast_duet":
                _vline(sl, 6.66, 2.45, 3.65, c_rule, 0.9)
                for col_i, (tk, bk) in enumerate((("left_title", "left_bullets"), ("right_title", "right_bullets"))):
                    cx = 0.9 if col_i == 0 else 7.15
                    _txt(sl, cx, 2.45, 5.2, 0.48, str(sd.get(tk) or ("핵심 원칙" if col_i == 0 else "현장 점검")), 17, c_accent if col_i == 1 else c_ink, sans, True)
                    _hline(sl, cx, 3.0, 2.2, c_accent if col_i == 1 else c_rule, 1.2)
                    tb = sl.shapes.add_textbox(Inches(cx), Inches(3.25), Inches(5.2), Inches(2.8))
                    tf = tb.text_frame
                    tf.word_wrap = True
                    for bi, bt in enumerate((sd.get(bk) or [])[:4]):
                        p = tf.paragraphs[0] if bi == 0 else tf.add_paragraph()
                        p.text = f"—  {str(bt)}"
                        p.space_after = Pt(14)
                        p.font.name = sans
                        p.font.size = Pt(15)
                        p.font.color.rgb = c_ink
            else:
                # asymmetric_split (default — razor hairline rows, NO boxes!)
                _txt(sl, 0.9, 2.55, 3.9, 2.4, str(sd.get("lead") or ""), 19, c_muted, serif, False)
                _vline(sl, 5.15, 2.45, 3.6, c_rule, 0.9)
                rows = list(sd.get("rows") or [])
                if not rows:
                    rows = [{"label": f"요점 {bi + 1}", "detail": str(b)} for bi, b in enumerate((sd.get("bullets") or [])[:3])]
                for ri, row in enumerate(rows[:4]):
                    ry = 2.5 + ri * 1.18
                    _txt(sl, 5.65, ry, 6.75, 0.38, str(row.get("label") or ""), 15, c_accent, sans, True)
                    _txt(sl, 5.65, ry + 0.38, 6.75, 0.62, str(row.get("detail") or ""), 14, c_ink, sans, False)
                    if ri < len(rows[:4]) - 1:
                        _hline(sl, 5.65, ry + 1.05, 6.75, c_rule, 0.6)

            # Subtle Archival Colophon Footer
            _hline(sl, 0.9, 6.72, 11.5, c_rule, 0.5)
            _txt(sl, 0.9, 6.82, 9.8, 0.35, str(sd.get("citation") or pal["label"]), 10.5, c_muted, sans, False)
            _txt(sl, 11.2, 6.82, 1.2, 0.35, f"{idx:02d} / {total_sl:02d}", 10.5, c_muted, sans, False, PP_ALIGN.RIGHT)

        notes = str(sd.get("speaker_notes") or "").strip()
        if notes:
            sl.notes_slide.notes_text_frame.text = notes

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


# ── 6. Stage-2 AI Art-Director Enhancement ──────────────────────────────────
async def enhance_flagship_deck_with_ai(
    db: Any,
    artifact: dict[str, Any],
    options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Elevate a deck with a connected LLM acting as a human Pentagram/McKinsey/Apple director."""
    from core.studio_ai import _build_grounded_dossier, _persist_artifact_update, _safe_cite

    opts = options or {}
    citations = list(artifact.get("citations") or [])
    if not citations:
        return artifact

    t0 = time.perf_counter()
    base_payload = dict(artifact.get("payload") or {})
    theme_id = str(opts.get("format_id") or base_payload.get("theme_id") or "keynote_ivory")
    if theme_id not in PPT_THEMES:
        theme_id = "keynote_ivory"
    theme = PPT_THEMES[theme_id]
    tone = str(opts.get("tone") or base_payload.get("tone") or "정중한 공식체")
    length = str(opts.get("length") or base_payload.get("length") or "기본값")
    slide_target = 5 if length == "간결" else (11 if length == "상세" else 8)
    arch_label = str(base_payload.get("archetype_label") or "법규 · 헌법 모노그래프")
    dossier = _build_grounded_dossier(artifact, max_items=12)

    prompt = f"""당신은 Apple Keynote · McKinsey · Pentagram · Kinfolk 50개 레퍼런스를 체득한 프레젠테이션 아트 디렉터입니다.
아래 검증 원문([1]~[{len(citations[:12])}])만을 근거로, **AI 느낌이 0%인 인간 전문가 수준의 총 {slide_target}장 슬라이드 JSON**을 설계하세요.

[필수 금지 — AI 느낌 박멸]
- "EXECUTIVE SNAPSHOT", "NEXT STEPS & ACTION PLAN", "KEY METRICS" 등 뻔한 영어 머리말 절대 금지
- 연속으로 같은 layout 사용 금지 (항상 다른 리듬으로 교차 배치)
- 카드 박스 남발 금지, 한 슬라이드에 1개의 결론만, 제목은 36자 이내 결론형 문장
- 원문에 없는 숫자·날짜·조항 창작 금지 (cite_index는 제공된 번호만 사용)

[문서 결] {arch_label} / [테마] {theme['label']} ({theme.get('structure_tag', '')}) / [어조] {tone}
[선택 스타일 구조 방향] {theme.get('ai_structure_guide', '주제에 맞는 시각 레이아웃을 교차 배치하세요.')}
[자율 멀티모달 원칙]
- 이미지(image_spotlight, 최대 2장), 네이티브 표(comparison_matrix), 편집 가능 차트(visual_bar_chart, donut_composition), 구조 도해(hierarchy_tree, quadrant_matrix, decision_flow, process_rail), 인포그래픽(stat_trio, hero_metric), 인용(pull_quote)을 내용에 맞게 자율 조합하세요.
[사용 가능 layout 16종]
cover, hero_metric, stat_trio, image_spotlight, asymmetric_split, pull_quote, comparison_matrix, process_rail, visual_bar_chart, donut_composition, hierarchy_tree, quadrant_matrix, decision_flow, contrast_duet, section_breather, closing_thesis

[검증 원문]
{dossier}

[출력 JSON — 모든 layout은 아래 지정된 키 이름을 정확히 사용하세요]
{{
  "slides": [
    {{"layout": "cover", "index_tag": "분류명", "title": "제목", "subtitle": "부제", "colophon": "출처", "speaker_notes": "멘트"}},
    {{"layout": "stat_trio", "index_tag": "01 핵심 지표", "title": "결론형 제목", "items": [{{"value": "3분의 2", "label": "의결 정족수", "pct": 88, "source": "p.10"}}], "cite_index": 1, "speaker_notes": "멘트"}},
    {{"layout": "image_spotlight", "index_tag": "02 핵심 장면", "title": "결론형 제목", "lead": "핵심 문장", "image_caption": "캡션", "image_prompt": "NO TEXT architectural editorial visual mood in English", "bullets": ["근거1", "근거2"], "cite_index": 2, "speaker_notes": "멘트"}},
    {{"layout": "hero_metric", "index_tag": "03 핵심 기준", "metric_value": "3분의 2", "metric_label": "의결 정족수", "title": "결론형 제목", "bullets": ["근거1", "근거2"], "cite_index": 1, "speaker_notes": "멘트"}},
    {{"layout": "asymmetric_split", "index_tag": "04 구조", "title": "결론형 제목", "lead": "핵심 선언", "rows": [{{"label": "항목", "detail": "요약"}}], "cite_index": 2, "speaker_notes": "멘트"}},
    {{"layout": "visual_bar_chart", "index_tag": "05 비중", "title": "결론형 제목", "bars": [{{"label": "항목명", "value": 4, "pct": 100, "display": "4건", "highlight": true}}], "takeaway": "핵심 시사점", "cite_index": 2, "speaker_notes": "멘트"}},
    {{"layout": "donut_composition", "index_tag": "06 비율", "title": "결론형 제목", "segments": [{{"label": "영역1", "value": 5, "pct": 50, "display": "5건"}}], "center_value": "10건", "center_label": "전체 근거", "takeaway": "핵심 요약", "cite_index": 2, "speaker_notes": "멘트"}},
    {{"layout": "hierarchy_tree", "index_tag": "07 위계도", "title": "결론형 제목", "root": "상위 주체", "root_sub": "핵심 체계", "branches": [{{"title": "하위1", "sub": "설명", "badge": "p.10"}}], "cite_index": 3, "speaker_notes": "멘트"}},
    {{"layout": "quadrant_matrix", "index_tag": "08 우선순위", "title": "결론형 제목", "x_axis": "복잡도 →", "y_axis": "↑ 중요도", "quadrants": [{{"pos": "tl", "title": "즉시 준수", "items": ["항목"], "focus": true}}, {{"pos": "tr", "title": "사전 심의", "items": ["항목"], "focus": false}}, {{"pos": "bl", "title": "상시 확인", "items": ["항목"], "focus": false}}, {{"pos": "br", "title": "예외 기록", "items": ["항목"], "focus": false}}], "cite_index": 4, "speaker_notes": "멘트"}},
    {{"layout": "decision_flow", "index_tag": "09 판단 흐름", "title": "결론형 제목", "start": "안건 접수", "gate": "요건 충족?", "yes_label": "충족", "yes_outcome": "의결·시행", "no_label": "보완", "no_outcome": "재검토", "detail": "판단 근거", "cite_index": 4, "speaker_notes": "멘트"}},
    {{"layout": "pull_quote", "index_tag": "10 원문", "title": "결론형 제목", "quote": "원문 인용문", "cite_index": 3, "speaker_notes": "멘트"}},
    {{"layout": "comparison_matrix", "index_tag": "11 비교", "title": "결론형 제목", "table_headers": ["구분", "기준", "소관", "근거"], "table_rows": [["항목1", "기한", "당회", "p.10"]], "cite_index": 4, "speaker_notes": "멘트"}},
    {{"layout": "process_rail", "index_tag": "12 절차", "title": "결론형 제목", "steps": [{{"num": "01", "heading": "단계명", "detail": "요약 설명"}}], "cite_index": 5, "speaker_notes": "멘트"}},
    {{"layout": "contrast_duet", "index_tag": "13 대조", "title": "결론형 제목", "left_title": "원칙 기준", "left_bullets": ["내용1"], "right_title": "현장 점검", "right_bullets": ["내용1"], "cite_index": 6, "speaker_notes": "멘트"}},
    {{"layout": "closing_thesis", "index_tag": "마무리", "title": "기억에 남는 마지막 문장", "bullets": ["실행1", "실행2", "실행3"], "qr_note": "LEXIA 검증", "speaker_notes": "멘트"}}
  ]
}}"""
    obj, eng = await run_ai_json_task(db, prompt, timeout_sec=110)
    raw_slides = obj.get("slides") if isinstance(obj, dict) else None
    if not isinstance(raw_slides, list) or len(raw_slides) < 3:
        return artifact

    base_slides = [s for s in (base_payload.get("slides") or []) if isinstance(s, dict)]
    base_by_layout: dict[str, dict[str, Any]] = {}
    for bs in base_slides:
        bl = str(bs.get("layout") or "")
        if bl and bl not in base_by_layout:
            base_by_layout[bl] = bs

    cleaned: list[dict[str, Any]] = []
    for si, rs in enumerate(raw_slides[:14]):
        if not isinstance(rs, dict):
            continue
        layout = str(rs.get("layout") or ("cover" if si == 0 else "asymmetric_split"))
        if layout not in VALID_FLAGSHIP_LAYOUTS:
            layout = "asymmetric_split"
        cite = _safe_cite(citations, rs.get("cite_index"), max(0, si - 1))
        entry: dict[str, Any] = {
            "slide_no": si + 1,
            "layout": layout,
            "index_tag": _clean_line(rs.get("index_tag") or "", 20),
            "title": _clean_line(rs.get("title") or artifact["title"], 46),
            "subtitle": _clean_line(rs.get("subtitle") or "", 80),
            "bullets": [_clean_line(b, 78) for b in (rs.get("bullets") or [])[:4] if str(b).strip()],
            "speaker_notes": _clean_line(rs.get("speaker_notes") or f"{cite['doc_title']} p.{cite['page_start']} 근거 슬라이드입니다.", 260),
            "citation": "" if layout in ("cover", "closing_thesis") else f"{cite['doc_title']} · p.{cite['page_start']}",
            "doc_id": cite["doc_id"],
            "page_start": cite["page_start"],
        }
        for opt_key in (
            "metric_value", "metric_label", "lead", "quote", "attribution", "takeaway",
            "colophon", "left_title", "right_title", "image_caption", "image_prompt",
            "center_value", "center_label", "root", "root_sub", "x_axis", "y_axis",
            "start", "gate", "yes_label", "yes_outcome", "no_label", "no_outcome", "detail", "qr_note",
        ):
            if rs.get(opt_key):
                entry[opt_key] = str(rs[opt_key]).strip()[:260]
        for list_key in (
            "rows", "steps", "bars", "table_headers", "table_rows", "left_bullets", "right_bullets",
            "segments", "items", "branches", "quadrants",
        ):
            if isinstance(rs.get(list_key), list):
                entry[list_key] = rs[list_key][:6]
        fb_sl = base_by_layout.get(layout) or (base_slides[si] if si < len(base_slides) else None)
        entry = _normalize_slide_fields(entry, fb_sl)
        cleaned.append(entry)

    if len(cleaned) < 3:
        return artifact

    cleaned = _ensure_no_consecutive_dups(cleaned)
    arch_id = str(base_payload.get("archetype_id") or "governance_monograph")

    # Autonomously generate bespoke editorial artwork in parallel for up to 2 image_spotlight slides
    img_targets = [sl for sl in cleaned if sl.get("layout") == "image_spotlight"][:2]
    if img_targets:
        art_results = await asyncio.gather(
            *[
                generate_slide_artwork_file(
                    db=db,
                    artifact_id=str(artifact.get("id") or "deck"),
                    slide_no=int(sl.get("slide_no") or 1),
                    theme_id=theme_id,
                    archetype_id=arch_id,
                    title=str(sl.get("title") or artifact["title"]),
                    context_text=str(sl.get("lead") or ""),
                    use_ai=True,
                    custom_prompt=str(sl.get("image_prompt") or ""),
                )
                for sl in img_targets
            ],
            return_exceptions=True,
        )
        for sl, res in zip(img_targets, art_results):
            if isinstance(res, dict):
                sl.update(res)

    base_payload.update(
        {
            "slides": cleaned,
            "theme_id": theme_id,
            "theme_palette": theme,
            "selected_format": theme_id,
            "format_label": theme["label"],
            "tone": tone,
            "length": length,
            "visual_toolkit": summarize_visual_toolkit(cleaned),
        }
    )
    base_payload["quality_report"] = score_deck_quality(base_payload)

    md_lines = [
        f"# {artifact['title']}",
        f"> 테마: {theme['label']} · AI 디렉팅 ({len(cleaned)}장) · 품질 점수: {base_payload['quality_report']['overall_score']}/100",
        "",
    ]
    for sl in cleaned:
        md_lines.append(f"## {sl['slide_no']}. {sl['title']}")
        for b in sl.get("bullets") or []:
            md_lines.append(f"- {b}")
        if sl.get("citation"):
            md_lines.append(f"  - 출처: {sl['citation']}")
        md_lines.append("")

    ms = (time.perf_counter() - t0) * 1000
    return _persist_artifact_update(db, artifact, base_payload, "\n".join(md_lines), f"ai:{eng}", ms)


def apply_deck_payload_edits(
    artifact: dict[str, Any],
    patch: dict[str, Any],
) -> tuple[dict[str, Any], str]:
    """Apply live inline slide edits, reordering, and persistent theme switches to a visual_deck."""
    payload = dict(artifact.get("payload") or {})
    theme_id = str(patch.get("theme_id") or payload.get("theme_id") or payload.get("selected_format") or "keynote_ivory")
    if theme_id not in PPT_THEMES:
        theme_id = str(payload.get("theme_id") or "keynote_ivory")
    theme = PPT_THEMES[theme_id]

    raw_slides = patch.get("slides")
    base_slides = [dict(s) for s in (payload.get("slides") or []) if isinstance(s, dict)]
    if isinstance(raw_slides, list) and len(raw_slides) >= 1:
        updated_slides: list[dict[str, Any]] = []
        for idx, rs in enumerate(raw_slides[:20], 1):
            if not isinstance(rs, dict):
                continue
            s_copy = dict(rs)
            layout = str(s_copy.get("layout") or "asymmetric_split")
            if layout not in VALID_FLAGSHIP_LAYOUTS:
                layout = "asymmetric_split"
            s_copy["layout"] = layout
            s_copy["slide_no"] = idx
            if isinstance(s_copy.get("bullets"), list):
                s_copy["bullets"] = [str(b).strip()[:160] for b in s_copy["bullets"][:6] if str(b).strip()]
            s_copy["title"] = str(s_copy.get("title") or artifact.get("title") or f"슬라이드 {idx}").strip()[:120]
            if "lead" in s_copy and s_copy["lead"] is not None:
                s_copy["lead"] = str(s_copy["lead"]).strip()[:300]
            if "speaker_notes" in s_copy and s_copy["speaker_notes"] is not None:
                s_copy["speaker_notes"] = str(s_copy["speaker_notes"]).strip()[:600]
            updated_slides.append(_normalize_slide_fields(s_copy, base_slides[idx - 1] if idx - 1 < len(base_slides) else None))
        slides = updated_slides or base_slides
    else:
        slides = base_slides

    for idx, sl in enumerate(slides, 1):
        sl["slide_no"] = idx

    payload["slides"] = slides
    payload["slide_count"] = len(slides)
    payload["theme_id"] = theme_id
    payload["selected_format"] = theme_id
    payload["format_label"] = theme["label"]
    payload["theme_palette"] = theme
    payload["visual_toolkit"] = summarize_visual_toolkit(slides)
    payload["quality_report"] = score_deck_quality(payload)

    deck_title = str(patch.get("title") or artifact.get("title") or "LEXIA 발표 자료").strip()[:120]
    md_lines = [
        f"# {deck_title}",
        f"> 테마: {theme['label']} · {len(slides)}장 · 품질 점수: {payload['quality_report']['overall_score']}/100",
        "",
    ]
    for sl in slides:
        md_lines.append(f"## {sl['slide_no']}. {sl.get('title', '')}")
        if sl.get("lead"):
            md_lines.append(f"> {sl['lead']}")
        for b in sl.get("bullets") or []:
            md_lines.append(f"- {b}")
        if sl.get("citation"):
            md_lines.append(f"  - 출처: {sl['citation']}")
        md_lines.append("")
    return payload, "\n".join(md_lines)


def _inline_slide_image_data_uri(slide: dict[str, Any]) -> str:
    import base64

    fname = str(slide.get("image_filename") or "").strip()
    if not fname:
        raw_url = str(slide.get("image_url") or "")
        if "/" in raw_url:
            fname = raw_url.rsplit("/", 1)[-1].split("?", 1)[0]
    if not is_safe_media_filename(fname):
        return ""
    path = (get_studio_media_dir() / fname).resolve()
    if not path.exists() or not path.is_file():
        return ""
    try:
        return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode("ascii")
    except Exception:
        return ""


def _render_slide_body_html(sl: dict[str, Any], pal: dict[str, str]) -> str:
    import html as _html

    def e(x: Any) -> str:
        return _html.escape(str(x or ""), quote=True)

    layout = str(sl.get("layout") or "asymmetric_split")
    accent = pal.get("accent", "#163B5C")
    rule = pal.get("rule", "#D2CDC2")
    muted = pal.get("muted", "#5C6470")

    if layout == "cover":
        return f"""
        <div class="cover-wrap">
          <div class="eyebrow">{e(sl.get('index_tag') or pal.get('label', 'LEXIA'))}</div>
          <h1 class="cover-title">{e(sl.get('title'))}</h1>
          {f'<p class="cover-sub">{e(sl.get("subtitle"))}</p>' if sl.get("subtitle") else ''}
          {f'<div class="cover-colo">{e(sl.get("colophon"))}</div>' if sl.get("colophon") else ''}
        </div>"""

    if layout == "section_breather":
        return f"""
        <div class="breather-wrap">
          <div class="eyebrow" style="opacity:.75;">{e(sl.get('index_tag') or '')}</div>
          <h1 class="breather-title">{e(sl.get('title'))}</h1>
          {f'<p class="breather-sub">{e(sl.get("subtitle") or sl.get("lead"))}</p>' if (sl.get("subtitle") or sl.get("lead")) else ''}
        </div>"""

    if layout == "image_spotlight":
        uri = _inline_slide_image_data_uri(sl)
        img_html = (
            f'<img src="{uri}" alt="{e(sl.get("title"))}" class="spot-img" />'
            if uri
            else f'<div class="spot-ph">{e(sl.get("image_caption") or "LEXIA VISUAL")}</div>'
        )
        bullets = "".join(f"<li>{e(b)}</li>" for b in (sl.get("bullets") or [])[:4])
        return f"""
        <div class="two-col">
          <div>{img_html}<div class="cap">{e(sl.get('image_caption') or '')}</div></div>
          <div>
            {f'<p class="lead">{e(sl.get("lead"))}</p>' if sl.get("lead") else ''}
            <ul class="clean-list">{bullets}</ul>
          </div>
        </div>"""

    if layout == "comparison_matrix":
        hdrs = sl.get("table_headers") or ["구분", "기준", "소관", "근거"]
        rows = sl.get("table_rows") or []
        ths = "".join(f"<th>{e(h)}</th>" for h in hdrs)
        trs = "".join(
            "<tr>" + "".join(f"<td>{e(c)}</td>" for c in (r if isinstance(r, list) else [])) + "</tr>"
            for r in rows[:6]
        )
        return f'<table class="sl-table"><thead><tr>{ths}</tr></thead><tbody>{trs}</tbody></table>'

    if layout == "visual_bar_chart":
        bars = sl.get("bars") or []
        b_html = "".join(
            f'<div class="bar-row"><div class="bar-lbl">{e(b.get("label"))}</div>'
            f'<div class="bar-track"><div class="bar-fill" style="width:{max(6, min(100, int(b.get("pct") or 50)))}%;background:{accent if b.get("highlight") else muted};"></div></div>'
            f'<div class="bar-val">{e(b.get("display") or b.get("value"))}</div></div>'
            for b in bars[:6]
        )
        take = f'<p class="takeaway">{e(sl.get("takeaway"))}</p>' if sl.get("takeaway") else ""
        return f'<div class="bars">{b_html}</div>{take}'

    if layout == "stat_trio":
        items = (sl.get("items") or [])[:3]
        cards = "".join(
            f'<div class="stat-cell"><div class="stat-v" style="color:{accent};">{e(it.get("value"))}</div>'
            f'<div class="stat-l">{e(it.get("label"))}</div>'
            f'<div class="stat-s">{e(it.get("source"))}</div></div>'
            for it in items
        )
        return f'<div class="stat-trio">{cards}</div>'

    if layout == "hero_metric":
        bullets = "".join(f"<li>{e(b)}</li>" for b in (sl.get("bullets") or [])[:4])
        return f"""
        <div class="two-col">
          <div class="hero-box">
            <div class="hero-val" style="color:{accent};">{e(sl.get('metric_value'))}</div>
            <div class="hero-lbl">{e(sl.get('metric_label'))}</div>
          </div>
          <ul class="clean-list">{bullets}</ul>
        </div>"""

    if layout == "pull_quote":
        return f"""
        <blockquote class="pquote" style="border-left-color:{accent};">
          “{e(sl.get('quote') or sl.get('lead') or sl.get('title'))}”
          {f'<footer>— {e(sl.get("attribution") or sl.get("citation"))}</footer>' if (sl.get("attribution") or sl.get("citation")) else ''}
        </blockquote>"""

    if layout == "process_rail":
        steps = (sl.get("steps") or [])[:4]
        s_html = "".join(
            f'<div class="proc-step"><div class="proc-num" style="color:{accent};">{e(st.get("num") or f"0{i+1}")}</div>'
            f'<div class="proc-h">{e(st.get("heading"))}</div><div class="proc-d">{e(st.get("detail"))}</div></div>'
            for i, st in enumerate(steps)
        )
        return f'<div class="proc-rail">{s_html}</div>'

    if layout == "contrast_duet":
        lb = "".join(f"<li>{e(b)}</li>" for b in (sl.get("left_bullets") or [])[:4])
        rb = "".join(f"<li>{e(b)}</li>" for b in (sl.get("right_bullets") or [])[:4])
        return f"""
        <div class="two-col">
          <div class="duet-col"><h3>{e(sl.get('left_title') or '원칙 기준')}</h3><ul class="clean-list">{lb}</ul></div>
          <div class="duet-col" style="border-left:1px solid {rule};padding-left:28px;"><h3 style="color:{accent};">{e(sl.get('right_title') or '현장 점검')}</h3><ul class="clean-list">{rb}</ul></div>
        </div>"""

    if layout == "hierarchy_tree":
        brs = "".join(
            f'<div class="tree-br"><strong>{e(b.get("title"))}</strong><span>{e(b.get("sub"))}</span><em>{e(b.get("badge"))}</em></div>'
            for b in (sl.get("branches") or [])[:4]
        )
        return f"""
        <div class="tree-wrap">
          <div class="tree-root" style="background:{accent};color:#fff;"><strong>{e(sl.get('root'))}</strong><span>{e(sl.get('root_sub'))}</span></div>
          <div class="tree-row">{brs}</div>
        </div>"""

    if layout == "quadrant_matrix":
        qs = "".join(
            f'<div class="quad-cell {"focus" if q.get("focus") else ""}"><strong>{e(q.get("title"))}</strong>'
            + "".join(f"<div>· {e(it)}</div>" for it in (q.get("items") or [])[:2])
            + "</div>"
            for q in (sl.get("quadrants") or [])[:4]
        )
        return f'<div class="quad-grid">{qs}</div><div class="quad-axes">{e(sl.get("y_axis"))} &nbsp; / &nbsp; {e(sl.get("x_axis"))}</div>'

    if layout == "decision_flow":
        return f"""
        <div class="flow-wrap">
          <div class="flow-box">{e(sl.get('start'))}</div>
          <div class="flow-arrow">→</div>
          <div class="flow-gate" style="border-color:{accent};color:{accent};">{e(sl.get('gate'))}</div>
          <div class="flow-branches">
            <div class="flow-yes"><strong>{e(sl.get('yes_label') or '충족')}</strong><span>{e(sl.get('yes_outcome'))}</span></div>
            <div class="flow-no"><strong>{e(sl.get('no_label') or '보완')}</strong><span>{e(sl.get('no_outcome'))}</span></div>
          </div>
        </div>
        {f'<p class="takeaway">{e(sl.get("detail"))}</p>' if sl.get("detail") else ''}"""

    if layout == "donut_composition":
        segs = sl.get("segments") or []
        legend = "".join(
            f'<div class="bar-row"><div class="bar-lbl">{e(sg.get("label"))}</div>'
            f'<div class="bar-track"><div class="bar-fill" style="width:{max(6, min(100, int(sg.get("pct") or 25)))}%;background:{accent};"></div></div>'
            f'<div class="bar-val">{e(sg.get("display") or sg.get("value"))}</div></div>'
            for sg in segs[:4]
        )
        return f"""
        <div class="two-col">
          <div class="hero-box"><div class="hero-val" style="color:{accent};">{e(sl.get('center_value'))}</div><div class="hero-lbl">{e(sl.get('center_label'))}</div></div>
          <div class="bars">{legend}</div>
        </div>
        {f'<p class="takeaway">{e(sl.get("takeaway"))}</p>' if sl.get("takeaway") else ''}"""

    # Default asymmetric_split & closing_thesis
    rows = sl.get("rows") or []
    bullets = sl.get("bullets") or []
    if rows:
        r_html = "".join(
            f'<div class="split-row"><strong>{e(r.get("label"))}</strong><span>{e(r.get("detail"))}</span></div>'
            for r in rows[:4]
        )
        return f'<div class="two-col"><p class="lead">{e(sl.get("lead"))}</p><div>{r_html}</div></div>'
    b_html = "".join(f"<li>{e(b)}</li>" for b in bullets[:5])
    if sl.get("lead"):
        return f'<div class="two-col"><p class="lead">{e(sl.get("lead"))}</p><ul class="clean-list">{b_html}</ul></div>'
    return f'<ul class="clean-list">{b_html}</ul>'


def _build_deck_shared_css(pal: dict[str, str], print_mode: bool = False) -> str:
    bg = pal.get("bg", "#F7F5F0")
    cover_bg = pal.get("cover_bg", bg)
    cover_ink = pal.get("cover_ink", pal.get("ink", "#14171F"))
    breather_bg = pal.get("breather_bg", "#1B2A3D")
    breather_ink = pal.get("breather_ink", "#F6F3EC")
    ink = pal.get("ink", "#14171F")
    muted = pal.get("muted", "#5C6470")
    accent = pal.get("accent", "#163B5C")
    rule = pal.get("rule", "#D2CDC2")
    card_bg = pal.get("card_bg", "#FFFFFF")
    extra_page = (
        "@page { size: 1280px 720px; margin: 0; } body { margin: 0; background: #fff; } .slide { display: flex !important; page-break-after: always; break-after: page; }"
        if print_mode
        else "body { margin: 0; background: #111318; min-height: 100vh; display: flex; flex-direction: column; align-items: center; justify-content: center; } .slide { display: none; box-shadow: 0 24px 64px rgba(0,0,0,.45); } .slide.active { display: flex; }"
    )
    return f"""
* {{ box-sizing: border-box; }}
body {{ font-family: 'Pretendard', 'Malgun Gothic', sans-serif; color: {ink}; }}
{extra_page}
.slide {{ width: 1280px; height: 720px; position: relative; flex-direction: column; justify-content: space-between; padding: 56px 76px 40px; background: {bg}; color: {ink}; overflow: hidden; }}
.slide.is-cover {{ background: {cover_bg}; color: {cover_ink}; justify-content: center; }}
.slide.is-breather {{ background: {breather_bg}; color: {breather_ink}; justify-content: center; }}
.eyebrow {{ font-size: 13px; letter-spacing: 0.14em; font-weight: 700; color: {accent}; text-transform: uppercase; margin-bottom: 12px; }}
.is-breather .eyebrow {{ color: {breather_ink}; }}
.sl-title {{ font-size: 36px; line-height: 1.24; font-weight: 800; margin: 0 0 24px; letter-spacing: -0.02em; }}
.cover-title {{ font-size: 56px; line-height: 1.16; font-weight: 800; margin: 0 0 20px; max-width: 980px; }}
.cover-sub {{ font-size: 22px; line-height: 1.5; color: {muted}; max-width: 820px; margin: 0 0 36px; }}
.cover-colo {{ font-size: 14px; color: {muted}; border-top: 1px solid {rule}; padding-top: 16px; max-width: 680px; }}
.breather-title {{ font-size: 50px; line-height: 1.2; margin: 0 0 18px; }}
.breather-sub {{ font-size: 22px; opacity: 0.85; margin: 0; max-width: 780px; }}
.sl-body {{ flex: 1; display: flex; flex-direction: column; justify-content: center; min-height: 0; }}
.sl-foot {{ border-top: 1px solid {rule}; padding-top: 14px; display: flex; justify-content: space-between; font-size: 13px; color: {muted}; }}
.is-cover .sl-foot, .is-breather .sl-foot {{ border-top-color: rgba(128,128,128,0.28); color: inherit; opacity: 0.72; }}
.two-col {{ display: grid; grid-template-columns: 1fr 1fr; gap: 44px; align-items: center; }}
.lead {{ font-size: 22px; line-height: 1.55; color: {muted}; margin: 0; }}
.clean-list {{ list-style: none; padding: 0; margin: 0; display: flex; flex-direction: column; gap: 16px; font-size: 19px; line-height: 1.5; }}
.clean-list li {{ padding-left: 18px; border-left: 3px solid {accent}; }}
.split-row {{ padding: 14px 0; border-bottom: 1px solid {rule}; display: flex; flex-direction: column; gap: 4px; }}
.split-row strong {{ font-size: 17px; color: {accent}; }}
.split-row span {{ font-size: 16px; color: {ink}; line-height: 1.45; }}
.spot-img {{ width: 100%; aspect-ratio: 16/9; object-fit: cover; border-radius: 10px; border: 1px solid {rule}; }}
.spot-ph {{ width: 100%; aspect-ratio: 16/9; border-radius: 10px; background: {card_bg}; border: 1px solid {rule}; display: flex; align-items: center; justify-content: center; color: {muted}; font-weight: 700; }}
.cap {{ font-size: 13px; color: {muted}; margin-top: 8px; }}
.sl-table {{ width: 100%; border-collapse: collapse; font-size: 16px; background: {card_bg}; }}
.sl-table th {{ background: {accent}; color: #fff; padding: 12px 14px; text-align: left; font-weight: 700; }}
.sl-table td {{ padding: 12px 14px; border-bottom: 1px solid {rule}; }}
.bars {{ display: flex; flex-direction: column; gap: 16px; width: 100%; }}
.bar-row {{ display: grid; grid-template-columns: 200px 1fr 90px; gap: 16px; align-items: center; font-size: 17px; }}
.bar-track {{ height: 22px; background: rgba(128,128,128,0.14); border-radius: 6px; overflow: hidden; }}
.bar-fill {{ height: 100%; border-radius: 6px; }}
.bar-val {{ font-weight: 700; text-align: right; }}
.stat-trio {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 28px; }}
.stat-cell {{ background: {card_bg}; border: 1px solid {rule}; border-radius: 12px; padding: 32px 26px; }}
.stat-v {{ font-size: 46px; font-weight: 800; line-height: 1.1; margin-bottom: 12px; }}
.stat-l {{ font-size: 18px; font-weight: 700; margin-bottom: 6px; }}
.stat-s {{ font-size: 13px; color: {muted}; }}
.hero-box {{ display: flex; flex-direction: column; justify-content: center; }}
.hero-val {{ font-size: 76px; font-weight: 800; line-height: 1.05; }}
.hero-lbl {{ font-size: 20px; color: {muted}; margin-top: 10px; font-weight: 600; }}
.pquote {{ font-size: 30px; line-height: 1.48; border-left: 5px solid {accent}; margin: 0; padding: 8px 0 8px 32px; font-weight: 600; }}
.pquote footer {{ font-size: 16px; color: {muted}; margin-top: 18px; font-weight: 500; }}
.proc-rail {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 22px; }}
.proc-step {{ border-top: 3px solid {accent}; padding-top: 16px; }}
.proc-num {{ font-size: 38px; font-weight: 800; margin-bottom: 10px; }}
.proc-h {{ font-size: 19px; font-weight: 700; margin-bottom: 8px; }}
.proc-d {{ font-size: 15px; color: {muted}; line-height: 1.5; }}
.tree-wrap {{ display: flex; flex-direction: column; gap: 28px; align-items: center; }}
.tree-root {{ padding: 18px 38px; border-radius: 10px; text-align: center; display: flex; flex-direction: column; gap: 4px; }}
.tree-row {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 18px; width: 100%; }}
.tree-br {{ background: {card_bg}; border: 1px solid {rule}; border-radius: 10px; padding: 18px; display: flex; flex-direction: column; gap: 6px; }}
.tree-br span {{ font-size: 14px; color: {muted}; }}
.tree-br em {{ font-size: 12px; color: {accent}; font-style: normal; font-weight: 700; }}
.quad-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }}
.quad-cell {{ background: {card_bg}; border: 1px solid {rule}; border-radius: 10px; padding: 22px; font-size: 15px; }}
.quad-cell.focus {{ border: 2px solid {accent}; }}
.quad-cell strong {{ display: block; font-size: 18px; color: {accent}; margin-bottom: 8px; }}
.quad-axes {{ text-align: right; font-size: 13px; color: {muted}; margin-top: 8px; }}
.flow-wrap {{ display: flex; align-items: center; justify-content: center; gap: 20px; }}
.flow-box, .flow-gate {{ background: {card_bg}; border: 2px solid {rule}; border-radius: 12px; padding: 22px 26px; font-size: 18px; font-weight: 700; text-align: center; min-width: 210px; }}
.flow-arrow {{ font-size: 28px; color: {muted}; }}
.flow-branches {{ display: flex; flex-direction: column; gap: 14px; }}
.flow-yes, .flow-no {{ background: {card_bg}; border: 1px solid {rule}; border-left: 4px solid {accent}; border-radius: 8px; padding: 14px 20px; display: flex; flex-direction: column; gap: 4px; min-width: 260px; }}
.flow-no {{ border-left-color: {muted}; }}
.takeaway {{ margin-top: 22px; font-size: 17px; color: {muted}; border-top: 1px solid {rule}; padding-top: 12px; }}
"""


def export_deck_html(artifact: dict[str, Any]) -> bytes:
    """Export a zero-dependency interactive 16:9 HTML presentation deck with inline images."""
    import html as _html

    payload = artifact.get("payload") or {}
    slides = list(payload.get("slides") or [])
    theme_id = str(payload.get("theme_id") or payload.get("selected_format") or "keynote_ivory")
    pal = payload.get("theme_palette") or PPT_THEMES.get(theme_id, PPT_THEMES["keynote_ivory"])
    title_esc = _html.escape(str(artifact.get("title") or "LEXIA Presentation"), quote=True)
    total = len(slides)

    slide_divs: list[str] = []
    notes_list: list[str] = []
    for idx, sl in enumerate(slides, 1):
        layout = str(sl.get("layout") or "asymmetric_split")
        cls = "slide" + (" active" if idx == 1 else "") + (" is-cover" if layout == "cover" else "") + (" is-breather" if layout == "section_breather" else "")
        head = "" if layout in ("cover", "section_breather") else f'<div><div class="eyebrow">{_html.escape(str(sl.get("index_tag") or ""))}</div><h2 class="sl-title">{_html.escape(str(sl.get("title") or ""))}</h2></div>'
        body = _render_slide_body_html(sl, pal)
        cite = _html.escape(str(sl.get("citation") or pal.get("label", "LEXIA")))
        slide_divs.append(
            f'<section class="{cls}" data-idx="{idx-1}">{head}<div class="sl-body">{body}</div>'
            f'<div class="sl-foot"><span>{cite}</span><span>{idx:02d} / {total:02d}</span></div></section>'
        )
        notes_list.append(str(sl.get("speaker_notes") or ""))

    import json as _json

    notes_json = _json.dumps(notes_list, ensure_ascii=False).replace("</", "<\\/")
    css = _build_deck_shared_css(pal, print_mode=False)
    doc = f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>{title_esc}</title>
<style>
{css}
.hud {{ position: fixed; bottom: 16px; left: 50%; transform: translateX(-50%); background: rgba(18,22,28,.86); color: #f8fafc; padding: 8px 14px; border-radius: 999px; display: flex; gap: 10px; align-items: center; font-size: 13px; backdrop-filter: blur(8px); }}
.hud button {{ background: transparent; border: 1px solid rgba(255,255,255,.25); color: #fff; border-radius: 999px; padding: 4px 12px; cursor: pointer; font-size: 12px; }}
.notes-drawer {{ position: fixed; top: 18px; right: 18px; width: 340px; max-height: 220px; overflow: auto; background: rgba(18,22,28,.92); color: #f1f5f9; border-radius: 12px; padding: 14px 16px; font-size: 13px; line-height: 1.55; display: none; }}
.notes-drawer.open {{ display: block; }}
</style></head><body>
<div id="stage">{''.join(slide_divs)}</div>
<div class="notes-drawer" id="notesBox"></div>
<div class="hud">
  <button id="prevBtn">← 이전</button>
  <span id="counter">1 / {total}</span>
  <button id="nextBtn">다음 →</button>
  <button id="notesBtn">노트 (N)</button>
  <button id="fsBtn">전체화면 (F)</button>
</div>
<script>
const NOTES = {notes_json};
const slides = Array.from(document.querySelectorAll('.slide'));
let cur = 0;
const counter = document.getElementById('counter');
const notesBox = document.getElementById('notesBox');
function show(i) {{
  if (!slides.length) return;
  cur = Math.max(0, Math.min(slides.length - 1, i));
  slides.forEach((el, idx) => el.classList.toggle('active', idx === cur));
  counter.textContent = (cur + 1) + ' / ' + slides.length;
  notesBox.textContent = NOTES[cur] || '발표자 노트가 없습니다.';
}}
document.getElementById('prevBtn').onclick = () => show(cur - 1);
document.getElementById('nextBtn').onclick = () => show(cur + 1);
document.getElementById('notesBtn').onclick = () => notesBox.classList.toggle('open');
document.getElementById('fsBtn').onclick = () => {{
  if (!document.fullscreenElement) document.documentElement.requestFullscreen?.();
  else document.exitFullscreen?.();
}};
window.addEventListener('keydown', (e) => {{
  if (e.key === 'ArrowRight' || e.key === ' ') {{ e.preventDefault(); show(cur + 1); }}
  else if (e.key === 'ArrowLeft') show(cur - 1);
  else if (e.key.toLowerCase() === 'n') notesBox.classList.toggle('open');
  else if (e.key.toLowerCase() === 'f') document.getElementById('fsBtn').click();
}});
show(0);
</script></body></html>"""
    return doc.encode("utf-8")


def export_deck_pdf(artifact: dict[str, Any]) -> bytes:
    """Render a crisp 16:9 landscape PDF deck via headless Edge/Chrome."""
    import html as _html
    import subprocess
    import tempfile
    from pathlib import Path

    from core.std_publisher import _find_headless_browser

    browser = _find_headless_browser()
    if not browser:
        raise RuntimeError("PDF 렌더링용 브라우저(Edge/Chrome)를 찾을 수 없습니다.")

    payload = artifact.get("payload") or {}
    slides = list(payload.get("slides") or [])
    theme_id = str(payload.get("theme_id") or payload.get("selected_format") or "keynote_ivory")
    pal = payload.get("theme_palette") or PPT_THEMES.get(theme_id, PPT_THEMES["keynote_ivory"])
    title_esc = _html.escape(str(artifact.get("title") or "LEXIA Presentation"), quote=True)
    total = len(slides)

    slide_divs: list[str] = []
    for idx, sl in enumerate(slides, 1):
        layout = str(sl.get("layout") or "asymmetric_split")
        cls = "slide" + (" is-cover" if layout == "cover" else "") + (" is-breather" if layout == "section_breather" else "")
        head = "" if layout in ("cover", "section_breather") else f'<div><div class="eyebrow">{_html.escape(str(sl.get("index_tag") or ""))}</div><h2 class="sl-title">{_html.escape(str(sl.get("title") or ""))}</h2></div>'
        body = _render_slide_body_html(sl, pal)
        cite = _html.escape(str(sl.get("citation") or pal.get("label", "LEXIA")))
        slide_divs.append(
            f'<section class="{cls}">{head}<div class="sl-body">{body}</div>'
            f'<div class="sl-foot"><span>{cite}</span><span>{idx:02d} / {total:02d}</span></div></section>'
        )

    css = _build_deck_shared_css(pal, print_mode=True)
    doc = f'<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"/><title>{title_esc}</title><style>{css}</style></head><body>{"".join(slide_divs)}</body></html>'

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        html_path = tmp / "deck.html"
        pdf_path = tmp / "deck.pdf"
        profile_dir = tmp / "profile"
        profile_dir.mkdir(exist_ok=True)
        html_path.write_text(doc, encoding="utf-8")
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
        subprocess.run(cmd, check=True, timeout=60, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not pdf_path.exists() or pdf_path.stat().st_size == 0:
            raise RuntimeError("PDF 파일이 생성되지 않았습니다.")
        return pdf_path.read_bytes()
