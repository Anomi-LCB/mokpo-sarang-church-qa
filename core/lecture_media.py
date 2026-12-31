from __future__ import annotations

import asyncio
import base64
import hashlib
import html
import io
import json
import logging
import math
import os
import re
import subprocess
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from PIL import Image, ImageDraw, ImageFont, ImageOps

from core.database import Database
from core.lecture_store import BLOCK_TYPE_LABELS, LectureStore, get_lecture_exports_dir, normalize_blocks
from core.quality_rubric import ANTI_AI_STYLE_CHARTER, polish_korean_prose
from core.std_publisher import _find_headless_browser
from server.cli_providers import load_ai_config

logger = logging.getLogger(__name__)

MAX_UPLOAD_IMAGE_BYTES = 15 * 1024 * 1024

VISUAL_PRESETS: list[dict[str, Any]] = [
    {
        "id": "cover_banner",
        "label": "강의 대표 표지",
        "ratio": "16:9",
        "width": 1280,
        "height": 720,
        "desc": "슬라이드·유튜브·강의안 상단에 어울리는 와이드 표지 이미지",
    },
    {
        "id": "scripture_card",
        "label": "말씀 · 묵상 카드뉴스",
        "ratio": "1:1",
        "width": 1080,
        "height": 1080,
        "desc": "정사각형 묵상·핵심 성경구절 공유 카드",
    },
    {
        "id": "key_quote_card",
        "label": "핵심 문장 인용 카드",
        "ratio": "4:5",
        "width": 1080,
        "height": 1350,
        "desc": "카톡·모바일에 최적화된 저자 원문 인용 세로 카드",
    },
    {
        "id": "promo_poster",
        "label": "강의 홍보 포스터",
        "ratio": "3:4",
        "width": 1080,
        "height": 1440,
        "desc": "주보·단톡방·게시판용 정갈한 특강/과정 안내 포스터",
    },
    {
        "id": "diagram_visual",
        "label": "핵심 개념 시각 도해",
        "ratio": "16:9",
        "width": 1280,
        "height": 720,
        "desc": "강의의 논지 흐름 3~4단계를 한눈에 보여주는 도해 이미지",
    },
    {
        "id": "weekly_challenge",
        "label": "한 주간 실천 카드",
        "ratio": "4:5",
        "width": 1080,
        "height": 1350,
        "desc": "수강생이 저장해 두고 실천하는 체크리스트 카드",
    },
]

VISUAL_STYLES: list[dict[str, Any]] = [
    {
        "id": "sketchnote",
        "label": "스케치노트",
        "tagline": "도트 노트·형광펜·손그림 낙서 도식",
        "bg": "#FAF8F1",
        "surface": "#FFFFFF",
        "ink": "#20242B",
        "muted": "#5C6370",
        "accent": "#2E5EAA",
        "accent_soft": "#FFF2A8",
        "is_dark": False,
        "prompt_hint": "hand-drawn sketchnote illustration on warm dotted cream notebook paper, fine black fountain pen doodles, soft yellow highlighter marker accents, charming editorial diagram drawings, Google NotebookLM sketchnote aesthetic, warm inviting scholarly style, no text",
    },
    {
        "id": "watercolor",
        "label": "보태니컬 수채화",
        "tagline": "물감 번짐·코튼지·식물 세밀화",
        "bg": "#FBF6EC",
        "surface": "#FFFDF8",
        "ink": "#2B221B",
        "muted": "#6D5B4C",
        "accent": "#9A5B36",
        "accent_soft": "#F1DFC7",
        "is_dark": False,
        "prompt_hint": "rich botanical watercolor painting on textured cold-press cotton paper, sunlit washes of terracotta, sage olive, and warm ochre, delicate olive branch ink outlines, lush museum storybook illustration, soft natural shadows, no text",
    },
    {
        "id": "paper_craft",
        "label": "3D 페이퍼컷",
        "tagline": "입체 종이 레이어·깊은 그림자 부조",
        "bg": "#EFEAE1",
        "surface": "#FFFFFF",
        "ink": "#1E293B",
        "muted": "#5B6472",
        "accent": "#B85C38",
        "accent_soft": "#E6D5C3",
        "is_dark": False,
        "prompt_hint": "layered 3D paper-cut craft diorama illustration, sculpted stacked cream, teal, terracotta, and gold matte cardstock layers, soft directional studio drop shadows, tactile handmade relief depth, serene editorial aesthetic, no text",
    },
    {
        "id": "risograph",
        "label": "리소그래프",
        "tagline": "2도 하프톤 망점·어긋난 인쇄 감성",
        "bg": "#F7F3EA",
        "surface": "#FFFDF7",
        "ink": "#1A2238",
        "muted": "#555B6E",
        "accent": "#E05A47",
        "accent_soft": "#CFE3DF",
        "is_dark": False,
        "prompt_hint": "indie risograph print illustration, charming two-tone halftone dot screen texture, slight ink overprint misregistration in Prussian blue, warm coral vermilion, and cream paper, tactile zine editorial art, no text",
    },
    {
        "id": "friendly_flat",
        "label": "친근한 일러스트",
        "tagline": "구글 감성 따뜻한 플랫·스토리북",
        "bg": "#F4F6FA",
        "surface": "#FFFFFF",
        "ink": "#1D2433",
        "muted": "#5B6577",
        "accent": "#2C6E63",
        "accent_soft": "#FCE5C8",
        "is_dark": False,
        "prompt_hint": "Google NotebookLM style warm flat editorial illustration, friendly rounded storybook shapes, soft matte gouache grain, harmonious teal, apricot, mustard, and warm slate palette, uplifting modern educational art, no text",
    },
    {
        "id": "blueprint",
        "label": "건축 블루프린트",
        "tagline": "프러시안 청사진·설계 격자·콤파스",
        "bg": "#0F2B46",
        "surface": "#163B5E",
        "ink": "#F2F6FA",
        "muted": "#B6C9DC",
        "accent": "#7CC4FA",
        "accent_soft": "#1D4E7A",
        "is_dark": True,
        "prompt_hint": "architectural technical blueprint illustration on deep Prussian cyanotype paper, crisp fine white and pale gold drafting lines, compass geometry, cathedral arch elevation schematic, timeless engineering draftsmanship, no text",
    },
    {
        "id": "stained_glass",
        "label": "스테인드글라스",
        "tagline": "보석빛 모자이크 유리·금빛 납선",
        "bg": "#151929",
        "surface": "#1F263D",
        "ink": "#F8F3E8",
        "muted": "#C7C2B8",
        "accent": "#E8B954",
        "accent_soft": "#2F4A78",
        "is_dark": True,
        "prompt_hint": "luminous cathedral stained glass mosaic art, rich jewel-toned sapphire, amber gold, emerald, and ruby translucent glass panes separated by crisp dark lead cames, warm sunlight streaming through, reverent sacred artistry, no text",
    },
    {
        "id": "woodcut",
        "label": "고전 목판화",
        "tagline": "앤티크 양피지·해칭·고전 장서표",
        "bg": "#F1EBE0",
        "surface": "#F8F4EC",
        "ink": "#1E1812",
        "muted": "#5E5143",
        "accent": "#6E3526",
        "accent_soft": "#E5D5C8",
        "is_dark": False,
        "prompt_hint": "vintage botanical woodcut engraving and fine line etching illustration, antique cream parchment, sepia charcoal ink crosshatching, classical bookplate ornament, no text",
    },
    {
        "id": "fine_art",
        "label": "클래식 명화",
        "tagline": "깊은 명암·촛불 조명·금빛 액자",
        "bg": "#13161C",
        "surface": "#1C212A",
        "ink": "#F6F1E7",
        "muted": "#BDB6A7",
        "accent": "#D4AE6A",
        "accent_soft": "#2F2A20",
        "is_dark": True,
        "prompt_hint": "classic chiaroscuro oil painting aesthetic, warm candlelight and deep charcoal shadows, museum fine art composition, reverent quiet mood, no text",
    },
    {
        "id": "warm_photo",
        "label": "자연광 사진풍",
        "tagline": "창가 햇살 사선·보케·유리 카드",
        "bg": "#EAEBE4",
        "surface": "#FFFFFF",
        "ink": "#1C2420",
        "muted": "#525D56",
        "accent": "#345947",
        "accent_soft": "#D3E1D8",
        "is_dark": False,
        "prompt_hint": "soft morning sunlight photography, open book on oak desk beside linen curtains, shallow depth of field, calm meditative aesthetic, natural muted greens and warm wood, no text",
    },
    {
        "id": "clean_vector",
        "label": "바우하우스 기하학",
        "tagline": "원·호·면 분할의 모더니스트 조형",
        "bg": "#F2F5F9",
        "surface": "#FFFFFF",
        "ink": "#122030",
        "muted": "#4C5E72",
        "accent": "#0F4C81",
        "accent_soft": "#DAE7F4",
        "is_dark": False,
        "prompt_hint": "clean Bauhaus editorial vector art, bold balanced geometric circles and arches, subtle paper grain, muted indigo, vermilion, mustard, and sand palette, modern museum exhibition poster style, no text",
    },
    {
        "id": "swiss_line",
        "label": "스위스 매거진",
        "tagline": "그리드·비대칭 색면·건축적 선",
        "bg": "#F7F5F0",
        "surface": "#FFFFFF",
        "ink": "#14181F",
        "muted": "#565E6A",
        "accent": "#1E3A5F",
        "accent_soft": "#DCE5F0",
        "is_dark": False,
        "prompt_hint": "minimalist swiss editorial illustration, architectural hairline geometry, warm ivory paper texture, muted slate navy accent, calm sacred academic mood, no text",
    },
]

CONTENT_MOODS: dict[str, dict[str, Any]] = {
    "glory_covenant": {
        "id": "glory_covenant",
        "label": "영광 · 언약",
        "keywords": ("계시", "승리", "이기", "이겨", "신랑", "신부", "면류관", "왕좌", "영광", "언약", "심판", "어린양", "새 예루살렘", "새예루살렘", "보좌", "일곱"),
        "tint": "#8C4834",
        "secondary": "#C99B4E",
        "dark_glow": "#E5B96A",
        "motif": "crown_radiance",
        "prompt_atmosphere": "subtle regal twilight warmth, muted burgundy sienna and soft burnished gold glow, reverent covenant atmosphere",
    },
    "grace_pastoral": {
        "id": "grace_pastoral",
        "label": "은혜 · 목양",
        "keywords": ("은혜", "사랑", "위로", "회복", "기도", "목자", "마음", "평안", "치유", "동행", "쉼", "긍휼", "품"),
        "tint": "#5F7A5E",
        "secondary": "#C89B6E",
        "dark_glow": "#DFB88D",
        "motif": "botanical_olive",
        "prompt_atmosphere": "gentle dawn apricot and muted olive sage tranquility, comforting pastoral warmth",
    },
    "order_wisdom": {
        "id": "order_wisdom",
        "label": "질서 · 지혜",
        "keywords": ("헌법", "정관", "세칙", "리더", "훈련", "질서", "제자", "확신", "행정", "위원회", "직분", "청지기", "원칙", "체계"),
        "tint": "#2A4F75",
        "secondary": "#7B94AD",
        "dark_glow": "#9FC2E6",
        "motif": "arch_compass",
        "prompt_atmosphere": "composed architectural oxford prussian blue and warm stone clarity, trustworthy scholarly balance",
    },
    "creation_hope": {
        "id": "creation_hope",
        "label": "생명 · 소망",
        "keywords": ("빛", "생명", "소망", "축복", "행복", "창조", "새벽", "아침", "기쁨", "부활", "선민", "약속", "미래"),
        "tint": "#2C6F65",
        "secondary": "#D2A058",
        "dark_glow": "#F0C97E",
        "motif": "dawn_horizon",
        "prompt_atmosphere": "sunlit morning teal horizon with gentle golden amber rays, hopeful radiant stillness",
    },
    "cross_reverence": {
        "id": "cross_reverence",
        "label": "경건 · 십자가",
        "keywords": ("십자가", "고난", "회개", "경건", "성찬", "순종", "속죄", "겸손", "광야", "눈물", "희생", "보혈"),
        "tint": "#5A3A48",
        "secondary": "#B28D66",
        "dark_glow": "#D9B282",
        "motif": "quiet_cross",
        "prompt_atmosphere": "hushed museum chiaroscuro, deep muted plum-umber and warm bronze candlelight, contemplative humility",
    },
    "narrative_word": {
        "id": "narrative_word",
        "label": "말씀 · 에디토리얼",
        "keywords": ("설교", "이야기", "말씀", "성경", "복음", "적용", "묵상", "해석", "본문"),
        "tint": "#3F566E",
        "secondary": "#B38E5B",
        "dark_glow": "#D8BA88",
        "motif": "open_codex",
        "prompt_atmosphere": "timeless literary editorial calm, slate ink and warm parchment light",
    },
}


def _infer_content_mood(
    title: str = "",
    subtitle: str = "",
    body: str = "",
    doc_title: str = "",
) -> dict[str, Any]:
    """Infer a subtle, dignified thematic mood from Korean lecture text."""
    hi = f"{title} {doc_title}".strip()
    lo = f"{subtitle} {body}".strip()
    best_id = "narrative_word"
    best_score = 0
    for mid, cfg in CONTENT_MOODS.items():
        if mid == "narrative_word":
            continue
        score = 0
        for kw in cfg["keywords"]:
            if kw in hi:
                score += 2
            if kw in lo:
                score += 1
        if score > best_score:
            best_score = score
            best_id = mid
    return dict(CONTENT_MOODS[best_id])


def _hex_to_rgb(hx: str) -> tuple[int, int, int]:
    s = (hx or "#1E3A5F").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    if len(s) != 6:
        return (30, 58, 95)
    try:
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    except ValueError:
        return (30, 58, 95)


def _mix_hex(a: str, b: str, ratio_b: float) -> str:
    t = max(0.0, min(1.0, ratio_b))
    ra, ga, ba = _hex_to_rgb(a)
    rb, gb, bb = _hex_to_rgb(b)
    return f"#{int(ra * (1 - t) + rb * t):02X}{int(ga * (1 - t) + gb * t):02X}{int(ba * (1 - t) + bb * t):02X}"


def _rgba(hx: str, alpha: float) -> str:
    r, g, b = _hex_to_rgb(hx)
    return f"rgba({r},{g},{b},{alpha:.3f})"


PRESET_BY_ID = {p["id"]: p for p in VISUAL_PRESETS}
STYLE_BY_ID = {s["id"]: s for s in VISUAL_STYLES}

CREATIVE_ADDONS: list[dict[str, str]] = [
    {"id": "quiz_pack", "label": "복습 퀴즈 5문항", "desc": "강의 핵심을 점검하는 객관식·단답형 퀴즈와 정답 해설 블록 추가"},
    {"id": "faq_prep", "label": "예상 질문 · 오해 바로잡기", "desc": "청중이 자주 묻는 난감한 질문 3~4개와 원문 근거 답변 블록 추가"},
    {"id": "icebreaker_pack", "label": "도입 아이스브레이킹 3선", "desc": "강의 첫 5분 분위기를 자연스럽게 여는 체험·질문 활동 블록 추가"},
    {"id": "speech_3min", "label": "3분 핵심 요약 대본", "desc": "오프닝·마무리·홍보 영상용 3분 구어체 요약 멘트 블록 추가"},
]


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _safe_id(val: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "", str(val or ""))[:48]


def _esc(val: Any) -> str:
    return html.escape(str(val or ""), quote=True)


def get_plan_assets_dir(plan_id: str) -> Path:
    d = get_lecture_exports_dir() / "assets" / _safe_id(plan_id)
    d.mkdir(parents=True, exist_ok=True)
    return d


def resolve_asset_file(plan_id: str, asset: dict[str, Any]) -> Path | None:
    fn = Path(str(asset.get("file_name") or "")).name
    if not fn:
        return None
    p = get_plan_assets_dir(plan_id) / fn
    return p if (p.exists() and p.is_file()) else None


def _detect_image_format(data: bytes) -> tuple[str, str] | None:
    """Validate image magic bytes strictly (no blind extension trust)."""
    if len(data) < 12:
        return None
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png", "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg", "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp", "image/webp"
    return None


def _svg_motif(
    motif_id: str,
    stroke: str,
    accent: str,
    size: int = 120,
    stroke_opacity: float = 0.85,
) -> str:
    """Return a clean museum-grade vector emblem SVG (200x200 normalized viewBox)."""
    if motif_id == "crown_radiance":
        rays = "".join(
            f'<line x1="100" y1="18" x2="100" y2="34" transform="rotate({deg} 100 100)" stroke="{accent}" stroke-width="2" stroke-opacity="{stroke_opacity * 0.72:.2f}" stroke-linecap="round"/>'
            for deg in range(0, 360, 30)
        )
        body = (
            f'<circle cx="100" cy="100" r="56" fill="none" stroke="{stroke}" stroke-width="1.4" stroke-opacity="{stroke_opacity * 0.42:.2f}"/>'
            f'{rays}'
            f'<path d="M58 122 L66 80 L88 102 L100 66 L112 102 L134 80 L142 122 Z" fill="{accent}" fill-opacity="{stroke_opacity * 0.22:.2f}" stroke="{stroke}" stroke-width="2.6" stroke-linejoin="round" stroke-opacity="{stroke_opacity:.2f}"/>'
            f'<rect x="58" y="128" width="84" height="8" rx="4" fill="{accent}" fill-opacity="{stroke_opacity * 0.45:.2f}"/>'
            f'<circle cx="100" cy="56" r="4" fill="{accent}" fill-opacity="{stroke_opacity:.2f}"/>'
        )
    elif motif_id == "botanical_olive":
        body = (
            f'<path d="M100 156 C96 122, 102 82, 108 42" fill="none" stroke="{stroke}" stroke-width="2.4" stroke-linecap="round" stroke-opacity="{stroke_opacity:.2f}"/>'
            f'<path d="M100 132 C76 126, 62 110, 56 96 C74 96, 90 108, 100 132 Z" fill="{accent}" fill-opacity="{stroke_opacity * 0.28:.2f}" stroke="{stroke}" stroke-width="1.8" stroke-opacity="{stroke_opacity:.2f}"/>'
            f'<path d="M102 114 C126 106, 140 90, 146 76 C128 76, 112 88, 102 114 Z" fill="{accent}" fill-opacity="{stroke_opacity * 0.24:.2f}" stroke="{stroke}" stroke-width="1.8" stroke-opacity="{stroke_opacity:.2f}"/>'
            f'<path d="M103 92 C80 86, 66 72, 62 58 C80 58, 94 70, 103 92 Z" fill="{accent}" fill-opacity="{stroke_opacity * 0.2:.2f}" stroke="{stroke}" stroke-width="1.8" stroke-opacity="{stroke_opacity:.2f}"/>'
            f'<path d="M105 74 C126 68, 136 54, 140 42 C124 44, 112 54, 105 74 Z" fill="{accent}" fill-opacity="{stroke_opacity * 0.3:.2f}" stroke="{stroke}" stroke-width="1.8" stroke-opacity="{stroke_opacity:.2f}"/>'
            f'<circle cx="100" cy="100" r="64" fill="none" stroke="{stroke}" stroke-width="1.2" stroke-dasharray="3 6" stroke-opacity="{stroke_opacity * 0.38:.2f}"/>'
        )
    elif motif_id == "arch_compass":
        body = (
            f'<path d="M52 152 V96 A48 48 0 0 1 148 96 V152" fill="{accent}" fill-opacity="{stroke_opacity * 0.14:.2f}" stroke="{stroke}" stroke-width="2.4" stroke-opacity="{stroke_opacity:.2f}"/>'
            f'<path d="M68 152 V102 A32 32 0 0 1 132 102 V152" fill="none" stroke="{stroke}" stroke-width="1.5" stroke-opacity="{stroke_opacity * 0.6:.2f}"/>'
            f'<line x1="100" y1="36" x2="100" y2="152" stroke="{accent}" stroke-width="1.6" stroke-opacity="{stroke_opacity * 0.65:.2f}"/>'
            f'<line x1="42" y1="152" x2="158" y2="152" stroke="{stroke}" stroke-width="2.4" stroke-opacity="{stroke_opacity:.2f}"/>'
            f'<polygon points="100,66 112,96 100,126 88,96" fill="{accent}" fill-opacity="{stroke_opacity * 0.35:.2f}" stroke="{stroke}" stroke-width="1.6" stroke-opacity="{stroke_opacity:.2f}"/>'
        )
    elif motif_id == "dawn_horizon":
        rays = "".join(
            f'<line x1="100" y1="112" x2="{100 + int(68 * math.cos(math.radians(a)))}" y2="{112 - int(68 * math.sin(math.radians(a)))}" stroke="{accent}" stroke-width="2" stroke-opacity="{stroke_opacity * 0.6:.2f}" stroke-linecap="round"/>'
            for a in (20, 42, 66, 90, 114, 138, 160)
        )
        body = (
            f'{rays}'
            f'<path d="M64 112 A36 36 0 0 1 136 112 Z" fill="{accent}" fill-opacity="{stroke_opacity * 0.32:.2f}" stroke="{stroke}" stroke-width="2.2" stroke-opacity="{stroke_opacity:.2f}"/>'
            f'<line x1="36" y1="112" x2="164" y2="112" stroke="{stroke}" stroke-width="2.4" stroke-opacity="{stroke_opacity:.2f}"/>'
            f'<line x1="50" y1="126" x2="150" y2="126" stroke="{stroke}" stroke-width="1.6" stroke-opacity="{stroke_opacity * 0.55:.2f}"/>'
            f'<line x1="68" y1="140" x2="132" y2="140" stroke="{accent}" stroke-width="1.6" stroke-opacity="{stroke_opacity * 0.65:.2f}"/>'
        )
    elif motif_id == "quiet_cross":
        body = (
            f'<circle cx="100" cy="100" r="60" fill="{accent}" fill-opacity="{stroke_opacity * 0.12:.2f}" stroke="{stroke}" stroke-width="1.3" stroke-opacity="{stroke_opacity * 0.45:.2f}"/>'
            f'<circle cx="100" cy="100" r="46" fill="none" stroke="{accent}" stroke-width="1" stroke-opacity="{stroke_opacity * 0.55:.2f}"/>'
            f'<rect x="94" y="42" width="12" height="116" rx="2" fill="{stroke}" fill-opacity="{stroke_opacity * 0.92:.2f}"/>'
            f'<rect x="64" y="72" width="72" height="12" rx="2" fill="{stroke}" fill-opacity="{stroke_opacity * 0.92:.2f}"/>'
            f'<rect x="96" y="74" width="8" height="8" fill="{accent}" fill-opacity="{stroke_opacity:.2f}"/>'
        )
    else:
        # open_codex
        body = (
            f'<path d="M100 66 C82 54, 58 54, 42 62 V138 C58 130, 82 130, 100 144 C118 130, 142 130, 158 138 V62 C142 54, 118 54, 100 66 Z" fill="{accent}" fill-opacity="{stroke_opacity * 0.16:.2f}" stroke="{stroke}" stroke-width="2.2" stroke-linejoin="round" stroke-opacity="{stroke_opacity:.2f}"/>'
            f'<line x1="100" y1="66" x2="100" y2="144" stroke="{stroke}" stroke-width="1.8" stroke-opacity="{stroke_opacity * 0.78:.2f}"/>'
            f'<line x1="56" y1="84" x2="88" y2="86" stroke="{stroke}" stroke-width="1.5" stroke-opacity="{stroke_opacity * 0.5:.2f}"/>'
            f'<line x1="56" y1="98" x2="88" y2="100" stroke="{stroke}" stroke-width="1.5" stroke-opacity="{stroke_opacity * 0.5:.2f}"/>'
            f'<line x1="56" y1="112" x2="82" y2="114" stroke="{stroke}" stroke-width="1.5" stroke-opacity="{stroke_opacity * 0.4:.2f}"/>'
            f'<line x1="112" y1="86" x2="144" y2="84" stroke="{stroke}" stroke-width="1.5" stroke-opacity="{stroke_opacity * 0.5:.2f}"/>'
            f'<line x1="112" y1="100" x2="144" y2="98" stroke="{stroke}" stroke-width="1.5" stroke-opacity="{stroke_opacity * 0.5:.2f}"/>'
            f'<line x1="112" y1="114" x2="138" y2="112" stroke="{stroke}" stroke-width="1.5" stroke-opacity="{stroke_opacity * 0.4:.2f}"/>'
        )
    return (
        f'<svg viewBox="0 0 200 200" width="{size}" height="{size}" xmlns="http://www.w3.org/2000/svg" '
        f'style="display:block;flex-shrink:0;">{body}</svg>'
    )


def _svg_ornament(
    style: dict[str, Any],
    preset_id: str,
    width: int,
    height: int,
    mood: dict[str, Any] | None = None,
) -> str:
    """Render unmistakably distinct full-bleed SVG/filter artwork for all 6 styles + thematic mood."""
    m = mood or CONTENT_MOODS["narrative_word"]
    sid = style["id"]
    base_ac = style["accent"]
    mood_ac = _mix_hex(base_ac, m["tint"], 0.42)
    sec = m["secondary"]
    ink = style["ink"]
    bg = style["bg"]

    grain_def = (
        '<filter id="lxGrain" x="0%" y="0%" width="100%" height="100%">'
        '<feTurbulence type="fractalNoise" baseFrequency="0.72" numOctaves="3" stitchTiles="stitch"/>'
        '<feColorMatrix type="saturate" values="0"/>'
        '<feComponentTransfer><feFuncA type="linear" slope="0.045"/></feComponentTransfer>'
        '</filter>'
    )
    uid = f"{sid}_{preset_id}_{width}"

    if sid == "sketchnote":
        return (
            f'<svg viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
            f'xmlns="http://www.w3.org/2000/svg" style="position:absolute;inset:0;width:100%;height:100%;pointer-events:none;">'
            f'<defs>{grain_def}'
            f'<pattern id="skDot_{uid}" width="26" height="26" patternUnits="userSpaceOnUse">'
            f'<circle cx="13" cy="13" r="1.35" fill="#9AA4B2" fill-opacity="0.34"/></pattern></defs>'
            f'<rect width="{width}" height="{height}" fill="{bg}"/>'
            f'<rect width="{width}" height="{height}" fill="url(#skDot_{uid})"/>'
            f'<path d="M {int(width * 0.68)} {int(height * 0.08)} Q {int(width * 0.85)} {int(height * 0.03)} {int(width * 0.94)} {int(height * 0.14)}" fill="none" stroke="{mood_ac}" stroke-width="4" stroke-linecap="round" stroke-opacity="0.30"/>'
            f'<rect x="26" y="26" width="{width - 52}" height="{height - 52}" rx="18" fill="none" stroke="{ink}" stroke-width="2" stroke-dasharray="10 6" stroke-opacity="0.22"/>'
            f'<path d="M {int(width * 0.06)} {int(height * 0.92)} C {int(width * 0.22)} {int(height * 0.88)}, {int(width * 0.40)} {int(height * 0.95)}, {int(width * 0.56)} {int(height * 0.90)}" fill="none" stroke="#F4D35E" stroke-width="14" stroke-linecap="round" stroke-opacity="0.48"/>'
            f'<circle cx="{int(width * 0.92)}" cy="{int(height * 0.86)}" r="34" fill="#FFF2A8" fill-opacity="0.55" stroke="{ink}" stroke-width="1.8" stroke-dasharray="5 4" stroke-opacity="0.35"/>'
            f'<rect width="{width}" height="{height}" filter="url(#lxGrain)" opacity="0.65"/>'
            f'</svg>'
        )

    if sid == "paper_craft":
        p1 = _mix_hex("#D9CBB8", m["tint"], 0.22)
        p2 = _mix_hex("#2E6F73", m["tint"], 0.28)
        p3 = _mix_hex("#C97B55", sec, 0.26)
        return (
            f'<svg viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
            f'xmlns="http://www.w3.org/2000/svg" style="position:absolute;inset:0;width:100%;height:100%;pointer-events:none;">'
            f'<defs>{grain_def}'
            f'<filter id="pcDrop_{uid}" x="-20%" y="-20%" width="140%" height="140%">'
            f'<feDropShadow dx="0" dy="10" stdDeviation="12" flood-color="#1E1812" flood-opacity="0.22"/></filter></defs>'
            f'<rect width="{width}" height="{height}" fill="{bg}"/>'
            f'<path d="M 0 {int(height * 0.72)} Q {int(width * 0.26)} {int(height * 0.58)} {int(width * 0.56)} {int(height * 0.70)} T {width} {int(height * 0.60)} L {width} {height} L 0 {height} Z" fill="{p1}" filter="url(#pcDrop_{uid})"/>'
            f'<path d="M 0 {int(height * 0.82)} Q {int(width * 0.34)} {int(height * 0.72)} {int(width * 0.68)} {int(height * 0.84)} T {width} {int(height * 0.76)} L {width} {height} L 0 {height} Z" fill="{p2}" fill-opacity="0.88" filter="url(#pcDrop_{uid})"/>'
            f'<circle cx="{int(width * 0.86)}" cy="{int(height * 0.20)}" r="{int(min(width, height) * 0.16)}" fill="{p3}" fill-opacity="0.86" filter="url(#pcDrop_{uid})"/>'
            f'<circle cx="{int(width * 0.86)}" cy="{int(height * 0.20)}" r="{int(min(width, height) * 0.09)}" fill="{bg}" filter="url(#pcDrop_{uid})"/>'
            f'<path d="M {int(width * 0.08)} 0 A {int(min(width, height) * 0.22)} {int(min(width, height) * 0.22)} 0 0 1 0 {int(min(width, height) * 0.22)} L 0 0 Z" fill="{sec}" fill-opacity="0.45" filter="url(#pcDrop_{uid})"/>'
            f'<rect width="{width}" height="{height}" filter="url(#lxGrain)" opacity="0.85"/>'
            f'</svg>'
        )

    if sid == "risograph":
        teal = "#2E7D78"
        coral = "#E05A47"
        return (
            f'<svg viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
            f'xmlns="http://www.w3.org/2000/svg" style="position:absolute;inset:0;width:100%;height:100%;pointer-events:none;">'
            f'<defs>{grain_def}'
            f'<pattern id="risoDot_{uid}" width="12" height="12" patternUnits="userSpaceOnUse">'
            f'<circle cx="6" cy="6" r="2.2" fill="{teal}" fill-opacity="0.22"/></pattern></defs>'
            f'<rect width="{width}" height="{height}" fill="{bg}"/>'
            f'<circle cx="{int(width * 0.84)}" cy="{int(height * 0.22)}" r="{int(min(width, height) * 0.22)}" fill="{coral}" fill-opacity="0.26"/>'
            f'<circle cx="{int(width * 0.86)}" cy="{int(height * 0.24)}" r="{int(min(width, height) * 0.22)}" fill="url(#risoDot_{uid})"/>'
            f'<rect x="0" y="{int(height * 0.84)}" width="{width}" height="{int(height * 0.16)}" fill="{teal}" fill-opacity="0.16"/>'
            f'<rect x="14" y="{int(height * 0.855)}" width="{width - 28}" height="8" fill="{coral}" fill-opacity="0.55"/>'
            f'<rect x="26" y="26" width="{width - 52}" height="{height - 52}" fill="none" stroke="{ink}" stroke-width="2.5" stroke-opacity="0.72"/>'
            f'<rect x="33" y="33" width="{width - 66}" height="{height - 66}" fill="none" stroke="{coral}" stroke-width="1.5" stroke-opacity="0.45"/>'
            f'<rect width="{width}" height="{height}" filter="url(#lxGrain)" opacity="1.25"/>'
            f'</svg>'
        )

    if sid == "friendly_flat":
        return (
            f'<svg viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
            f'xmlns="http://www.w3.org/2000/svg" style="position:absolute;inset:0;width:100%;height:100%;pointer-events:none;">'
            f'<defs>{grain_def}</defs>'
            f'<rect width="{width}" height="{height}" fill="{bg}"/>'
            f'<path id="ffBlob_{uid}" d="M {int(width * 0.72)} 0 C {int(width * 0.62)} {int(height * 0.22)}, {int(width * 0.88)} {int(height * 0.34)}, {width} {int(height * 0.28)} L {width} 0 Z" fill="#FCE5C8" fill-opacity="0.9"/>'
            f'<path d="M 0 {int(height * 0.78)} C {int(width * 0.18)} {int(height * 0.68)}, {int(width * 0.30)} {int(height * 0.88)}, {int(width * 0.44)} {height} L 0 {height} Z" fill="#D4E9E2" fill-opacity="0.92"/>'
            f'<circle cx="{int(width * 0.88)}" cy="{int(height * 0.84)}" r="{int(min(width, height) * 0.12)}" fill="#F5D37F" fill-opacity="0.58"/>'
            f'<circle cx="{int(width * 0.10)}" cy="{int(height * 0.12)}" r="{int(min(width, height) * 0.045)}" fill="{accent_col if (accent_col := base_ac) else mood_ac}" fill-opacity="0.22"/>'
            f'<rect width="{width}" height="{height}" filter="url(#lxGrain)" opacity="0.55"/>'
            f'</svg>'
        )

    if sid == "blueprint":
        return (
            f'<svg viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
            f'xmlns="http://www.w3.org/2000/svg" style="position:absolute;inset:0;width:100%;height:100%;pointer-events:none;">'
            f'<defs>{grain_def}'
            f'<pattern id="bpGrid_{uid}" width="40" height="40" patternUnits="userSpaceOnUse">'
            f'<path d="M 40 0 L 0 0 0 40" fill="none" stroke="#9ED0FA" stroke-opacity="0.18" stroke-width="0.8"/>'
            f'<path d="M 20 0 L 20 40 M 0 20 L 40 20" fill="none" stroke="#9ED0FA" stroke-opacity="0.07" stroke-width="0.5"/>'
            f'</pattern></defs>'
            f'<rect width="{width}" height="{height}" fill="{bg}"/>'
            f'<rect width="{width}" height="{height}" fill="url(#bpGrid_{uid})"/>'
            f'<rect x="26" y="26" width="{width - 52}" height="{height - 52}" fill="none" stroke="#CBE5FC" stroke-opacity="0.65" stroke-width="1.6"/>'
            f'<rect x="36" y="36" width="{width - 72}" height="{height - 72}" fill="none" stroke="#7CC4FA" stroke-opacity="0.32" stroke-width="0.8"/>'
            f'<circle cx="{int(width * 0.86)}" cy="{int(height * 0.22)}" r="{int(min(width, height) * 0.16)}" fill="none" stroke="#E2F1FE" stroke-opacity="0.28" stroke-width="1.2" stroke-dasharray="6 4"/>'
            f'<line x1="{int(width * 0.64)}" y1="{int(height * 0.22)}" x2="{width - 36}" y2="{int(height * 0.22)}" stroke="#E2F1FE" stroke-opacity="0.24" stroke-width="1"/>'
            f'<line x1="{int(width * 0.86)}" y1="36" x2="{int(width * 0.86)}" y2="{int(height * 0.48)}" stroke="#E2F1FE" stroke-opacity="0.24" stroke-width="1"/>'
            f'<rect width="{width}" height="{height}" filter="url(#lxGrain)" opacity="0.65"/>'
            f'</svg>'
        )

    if sid == "stained_glass":
        panes = [
            (0, 0, 0.24, 0.30, "#1E437A"),
            (0.24, 0, 0.28, 0.22, "#245D5A"),
            (0.52, 0, 0.24, 0.28, "#7D2C3F"),
            (0.76, 0, 0.24, 0.32, "#B8842E"),
            (0, 0.72, 0.26, 0.28, "#6E2A3C"),
            (0.26, 0.78, 0.24, 0.22, "#1F4F6B"),
            (0.50, 0.76, 0.26, 0.24, "#9A6F26"),
            (0.76, 0.70, 0.24, 0.30, "#23534A"),
        ]
        pane_svg = "".join(
            f'<rect id="sgPane_{uid}_{i}" x="{int(width * px)}" y="{int(height * py)}" width="{int(width * pw)}" height="{int(height * ph)}" fill="{col}" fill-opacity="0.52" stroke="#D8B362" stroke-opacity="0.68" stroke-width="3"/>'
            for i, (px, py, pw, ph, col) in enumerate(panes)
        )
        return (
            f'<svg viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
            f'xmlns="http://www.w3.org/2000/svg" style="position:absolute;inset:0;width:100%;height:100%;pointer-events:none;">'
            f'<defs>{grain_def}'
            f'<radialGradient id="sgGlow_{uid}" cx="50%" cy="42%" r="65%">'
            f'<stop offset="0%" stop-color="#E8B954" stop-opacity="0.20"/>'
            f'<stop offset="100%" stop-color="#0E111E" stop-opacity="0.92"/></radialGradient></defs>'
            f'<rect width="{width}" height="{height}" fill="{bg}"/>'
            f'{pane_svg}'
            f'<rect width="{width}" height="{height}" fill="url(#sgGlow_{uid})"/>'
            f'<rect x="24" y="24" width="{width - 48}" height="{height - 48}" fill="none" stroke="#E8B954" stroke-opacity="0.72" stroke-width="2.4"/>'
            f'<rect width="{width}" height="{height}" filter="url(#lxGrain)" opacity="1.2"/>'
            f'</svg>'
        )

    if sid == "swiss_line":
        pillar_w = int(width * 0.028)
        grid_lines = "".join(
            f'<line x1="{x}" y1="0" x2="{x}" y2="{height}" stroke="{ink}" stroke-opacity="0.055" stroke-width="1"/>'
            for x in range(int(width * 0.25), width, int(width * 0.25))
        )
        grid_ticks = "".join(
            f'<line x1="{x - 5}" y1="36" x2="{x + 5}" y2="36" stroke="{mood_ac}" stroke-opacity="0.35" stroke-width="1.5"/>'
            f'<line x1="{x}" y1="31" x2="{x}" y2="41" stroke="{mood_ac}" stroke-opacity="0.35" stroke-width="1.5"/>'
            for x in (int(width * 0.25), int(width * 0.5), int(width * 0.75))
        )
        medallion_r = int(min(width, height) * 0.26)
        return (
            f'<svg viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
            f'xmlns="http://www.w3.org/2000/svg" style="position:absolute;inset:0;width:100%;height:100%;pointer-events:none;">'
            f'<defs>'
            f'{grain_def}'
            f'<linearGradient id="sw_{uid}" x1="0%" y1="0%" x2="0%" y2="100%">'
            f'<stop offset="0%" stop-color="{base_ac}"/>'
            f'<stop offset="100%" stop-color="{mood_ac}"/>'
            f'</linearGradient>'
            f'</defs>'
            f'<rect width="{width}" height="{height}" fill="{bg}"/>'
            f'{grid_lines}{grid_ticks}'
            f'<rect x="0" y="0" width="{pillar_w}" height="{height}" fill="url(#sw_{uid})"/>'
            f'<rect x="{pillar_w + 8}" y="0" width="2" height="{height}" fill="{mood_ac}" fill-opacity="0.28"/>'
            f'<circle cx="{int(width * 0.90)}" cy="{int(height * 0.14)}" r="{medallion_r}" fill="none" stroke="{mood_ac}" stroke-opacity="0.18" stroke-width="1.5"/>'
            f'<circle cx="{int(width * 0.90)}" cy="{int(height * 0.14)}" r="{int(medallion_r * 0.68)}" fill="{_mix_hex(bg, mood_ac, 0.10)}" fill-opacity="0.9"/>'
            f'<circle cx="{int(width * 0.90)}" cy="{int(height * 0.14)}" r="{int(medallion_r * 0.34)}" fill="none" stroke="{sec}" stroke-opacity="0.45" stroke-width="1.2" stroke-dasharray="4 4"/>'
            f'<rect width="{width}" height="{height}" filter="url(#lxGrain)"/>'
            f'</svg>'
        )

    if sid == "watercolor":
        c1 = _mix_hex(style["accent_soft"], m["tint"], 0.34)
        c2 = _mix_hex(style["accent_soft"], sec, 0.45)
        c3 = _mix_hex("#F4E3CC", m["tint"], 0.22)
        return (
            f'<svg viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
            f'xmlns="http://www.w3.org/2000/svg" style="position:absolute;inset:0;width:100%;height:100%;pointer-events:none;">'
            f'<defs>'
            f'{grain_def}'
            f'<filter id="wcBlur1" x="-40%" y="-40%" width="180%" height="180%"><feGaussianBlur stdDeviation="52"/></filter>'
            f'<filter id="wcBlur2" x="-40%" y="-40%" width="180%" height="180%"><feGaussianBlur stdDeviation="34"/></filter>'
            f'<linearGradient id="wcWash_{uid}" x1="0%" y1="0%" x2="100%" y2="100%">'
            f'<stop offset="0%" stop-color="#FDF8EE"/>'
            f'<stop offset="55%" stop-color="{_mix_hex(bg, c2, 0.24)}"/>'
            f'<stop offset="100%" stop-color="{_mix_hex(bg, c1, 0.32)}"/>'
            f'</linearGradient>'
            f'</defs>'
            f'<rect width="{width}" height="{height}" fill="url(#wcWash_{uid})"/>'
            f'<g filter="url(#wcBlur1)">'
            f'<ellipse cx="{int(width * 0.80)}" cy="{int(height * 0.18)}" rx="{int(width * 0.44)}" ry="{int(height * 0.34)}" fill="{c1}" fill-opacity="0.82"/>'
            f'<ellipse cx="{int(width * 0.16)}" cy="{int(height * 0.84)}" rx="{int(width * 0.42)}" ry="{int(height * 0.30)}" fill="{c2}" fill-opacity="0.74"/>'
            f'<ellipse cx="{int(width * 0.22)}" cy="{int(height * 0.14)}" rx="{int(width * 0.28)}" ry="{int(height * 0.20)}" fill="{c3}" fill-opacity="0.72"/>'
            f'</g>'
            f'<g filter="url(#wcBlur2)">'
            f'<ellipse cx="{int(width * 0.68)}" cy="{int(height * 0.86)}" rx="{int(width * 0.32)}" ry="{int(height * 0.18)}" fill="{m["tint"]}" fill-opacity="0.24"/>'
            f'<ellipse cx="{int(width * 0.88)}" cy="{int(height * 0.44)}" rx="{int(width * 0.18)}" ry="{int(height * 0.24)}" fill="{sec}" fill-opacity="0.28"/>'
            f'</g>'
            f'<path d="M 0 {int(height * 0.78)} Q {int(width * 0.28)} {int(height * 0.70)} {int(width * 0.56)} {int(height * 0.79)} T {width} {int(height * 0.74)}" fill="none" stroke="{mood_ac}" stroke-opacity="0.22" stroke-width="1.5"/>'
            f'<path d="M 0 {int(height * 0.81)} Q {int(width * 0.35)} {int(height * 0.74)} {int(width * 0.64)} {int(height * 0.82)} T {width} {int(height * 0.77)}" fill="none" stroke="{sec}" stroke-opacity="0.20" stroke-width="1"/>'
            f'<rect width="{width}" height="{height}" filter="url(#lxGrain)" opacity="1.3"/>'
            f'</svg>'
        )

    if sid == "fine_art":
        glow = m["dark_glow"]
        tint_dark = _mix_hex("#12151B", m["tint"], 0.26)
        return (
            f'<svg viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
            f'xmlns="http://www.w3.org/2000/svg" style="position:absolute;inset:0;width:100%;height:100%;pointer-events:none;">'
            f'<defs>'
            f'{grain_def}'
            f'<radialGradient id="faGlow_{uid}" cx="68%" cy="24%" r="72%">'
            f'<stop offset="0%" stop-color="{glow}" stop-opacity="0.34"/>'
            f'<stop offset="40%" stop-color="{m["tint"]}" stop-opacity="0.22"/>'
            f'<stop offset="100%" stop-color="#0E1015" stop-opacity="0.96"/>'
            f'</radialGradient>'
            f'<radialGradient id="faVig_{uid}" cx="50%" cy="50%" r="75%">'
            f'<stop offset="60%" stop-color="#000000" stop-opacity="0"/>'
            f'<stop offset="100%" stop-color="#000000" stop-opacity="0.58"/>'
            f'</radialGradient>'
            f'</defs>'
            f'<rect width="{width}" height="{height}" fill="{tint_dark}"/>'
            f'<rect width="{width}" height="{height}" fill="url(#faGlow_{uid})"/>'
            f'<rect width="{width}" height="{height}" fill="url(#faVig_{uid})"/>'
            f'<rect x="30" y="30" width="{width - 60}" height="{height - 60}" fill="none" stroke="{glow}" stroke-opacity="0.52" stroke-width="1.6"/>'
            f'<rect x="42" y="42" width="{width - 84}" height="{height - 84}" fill="none" stroke="{glow}" stroke-opacity="0.22" stroke-width="1"/>'
            f'<polygon points="30,30 42,30 30,42" fill="{glow}" fill-opacity="0.65"/>'
            f'<polygon points="{width - 30},30 {width - 42},30 {width - 30},42" fill="{glow}" fill-opacity="0.65"/>'
            f'<polygon points="30,{height - 30} 42,{height - 30} 30,{height - 42}" fill="{glow}" fill-opacity="0.65"/>'
            f'<polygon points="{width - 30},{height - 30} {width - 42},{height - 30} {width - 30},{height - 42}" fill="{glow}" fill-opacity="0.65"/>'
            f'<rect width="{width}" height="{height}" filter="url(#lxGrain)" opacity="1.5"/>'
            f'</svg>'
        )

    if sid == "warm_photo":
        sun_tint = _mix_hex("#FFF3D8", sec, 0.24)
        sage_tint = _mix_hex("#D3DFD5", m["tint"], 0.22)
        oak_tint = _mix_hex("#BFA88B", m["tint"], 0.20)
        return (
            f'<svg viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
            f'xmlns="http://www.w3.org/2000/svg" style="position:absolute;inset:0;width:100%;height:100%;pointer-events:none;">'
            f'<defs>'
            f'{grain_def}'
            f'<filter id="wpBlur" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="24"/></filter>'
            f'<linearGradient id="wpBase_{uid}" x1="0%" y1="0%" x2="100%" y2="100%">'
            f'<stop offset="0%" stop-color="{sun_tint}"/>'
            f'<stop offset="52%" stop-color="{sage_tint}"/>'
            f'<stop offset="100%" stop-color="{oak_tint}"/>'
            f'</linearGradient>'
            f'<linearGradient id="wpRay_{uid}" x1="0%" y1="0%" x2="100%" y2="100%">'
            f'<stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.62"/>'
            f'<stop offset="100%" stop-color="#FFFFFF" stop-opacity="0"/>'
            f'</linearGradient>'
            f'</defs>'
            f'<rect width="{width}" height="{height}" fill="url(#wpBase_{uid})"/>'
            f'<g filter="url(#wpBlur)">'
            f'<polygon points="{int(width * 0.10)},0 {int(width * 0.30)},0 {int(width * 0.72)},{height} {int(width * 0.46)},{height}" fill="url(#wpRay_{uid})"/>'
            f'<polygon points="{int(width * 0.44)},0 {int(width * 0.64)},0 {width},{int(height * 0.85)} {int(width * 0.78)},{height}" fill="url(#wpRay_{uid})"/>'
            f'<circle cx="{int(width * 0.82)}" cy="{int(height * 0.24)}" r="{int(min(width, height) * 0.11)}" fill="#FFF8E6" fill-opacity="0.46"/>'
            f'<circle cx="{int(width * 0.68)}" cy="{int(height * 0.66)}" r="{int(min(width, height) * 0.08)}" fill="{sec}" fill-opacity="0.22"/>'
            f'<circle cx="{int(width * 0.20)}" cy="{int(height * 0.78)}" r="{int(min(width, height) * 0.14)}" fill="#FFFDF5" fill-opacity="0.34"/>'
            f'<circle cx="{int(width * 0.46)}" cy="{int(height * 0.16)}" r="{int(min(width, height) * 0.06)}" fill="#FFFDF5" fill-opacity="0.40"/>'
            f'</g>'
            f'<rect width="{width}" height="{height}" filter="url(#lxGrain)" opacity="0.9"/>'
            f'</svg>'
        )

    if sid == "woodcut":
        etch_col = _mix_hex(style["accent"], m["tint"], 0.45)
        b_pad = 30
        b_band = 24
        rosettes = "".join(
            f'<g transform="translate({cx},{cy})">'
            f'<circle r="11" fill="{bg}" stroke="{etch_col}" stroke-width="1.6"/>'
            f'<circle r="4" fill="{etch_col}"/>'
            f'</g>'
            for cx, cy in (
                (b_pad, b_pad),
                (width - b_pad, b_pad),
                (b_pad, height - b_pad),
                (width - b_pad, height - b_pad),
            )
        )
        return (
            f'<svg viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
            f'xmlns="http://www.w3.org/2000/svg" style="position:absolute;inset:0;width:100%;height:100%;pointer-events:none;">'
            f'<defs>'
            f'{grain_def}'
            f'<pattern id="wcHatch_{uid}" width="10" height="10" patternTransform="rotate(45)" patternUnits="userSpaceOnUse">'
            f'<line x1="0" y1="0" x2="0" y2="10" stroke="{etch_col}" stroke-opacity="0.24" stroke-width="1.3"/>'
            f'</pattern>'
            f'<pattern id="wcCross_{uid}" width="12" height="12" patternTransform="rotate(-45)" patternUnits="userSpaceOnUse">'
            f'<line x1="0" y1="0" x2="0" y2="12" stroke="{ink}" stroke-opacity="0.06" stroke-width="1"/>'
            f'</pattern>'
            f'</defs>'
            f'<rect width="{width}" height="{height}" fill="{bg}"/>'
            f'<rect width="{width}" height="{height}" fill="url(#wcCross_{uid})"/>'
            f'<rect x="{b_pad}" y="{b_pad}" width="{width - b_pad * 2}" height="{height - b_pad * 2}" fill="none" stroke="url(#wcHatch_{uid})" stroke-width="{b_band}"/>'
            f'<rect x="{b_pad}" y="{b_pad}" width="{width - b_pad * 2}" height="{height - b_pad * 2}" fill="none" stroke="{ink}" stroke-opacity="0.72" stroke-width="2.4"/>'
            f'<rect x="{b_pad + 12}" y="{b_pad + 12}" width="{width - (b_pad + 12) * 2}" height="{height - (b_pad + 12) * 2}" fill="none" stroke="{etch_col}" stroke-opacity="0.58" stroke-width="1.2"/>'
            f'{rosettes}'
            f'<rect width="{width}" height="{height}" filter="url(#lxGrain)" opacity="1.5"/>'
            f'</svg>'
        )

    # clean_vector (Scandinavian Bauhaus modernist geometry)
    c_primary = base_ac
    c_mood = _mix_hex(base_ac, m["tint"], 0.65)
    c_sand = _mix_hex("#EADEC9", sec, 0.28)
    return (
        f'<svg viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
        f'xmlns="http://www.w3.org/2000/svg" style="position:absolute;inset:0;width:100%;height:100%;pointer-events:none;">'
        f'<defs>{grain_def}</defs>'
        f'<rect width="{width}" height="{height}" fill="{bg}"/>'
        f'<path d="M {int(width * 0.56)} {height} A {int(width * 0.44)} {int(width * 0.44)} 0 0 1 {width} {int(height * 0.36)} L {width} {height} Z" fill="{c_sand}" fill-opacity="0.92"/>'
        f'<path d="M {int(width * 0.72)} {height} A {int(width * 0.28)} {int(width * 0.28)} 0 0 1 {width} {int(height * 0.58)} L {width} {height} Z" fill="{c_mood}" fill-opacity="0.22"/>'
        f'<circle cx="{int(width * 0.88)}" cy="{int(height * 0.18)}" r="{int(min(width, height) * 0.14)}" fill="{c_primary}" fill-opacity="0.14"/>'
        f'<circle cx="{int(width * 0.80)}" cy="{int(height * 0.26)}" r="{int(min(width, height) * 0.055)}" fill="{sec}" fill-opacity="0.58"/>'
        f'<rect x="0" y="0" width="{width}" height="10" fill="{c_primary}"/>'
        f'<rect x="0" y="0" width="{int(width * 0.28)}" height="10" fill="{c_mood}"/>'
        f'<rect x="{int(width * 0.28)}" y="0" width="{int(width * 0.10)}" height="10" fill="{sec}"/>'
        f'<rect width="{width}" height="{height}" filter="url(#lxGrain)" opacity="0.65"/>'
        f'</svg>'
    )


def _extract_plan_highlights(plan: dict[str, Any]) -> dict[str, Any]:
    blocks = [
        b for b in normalize_blocks(plan.get("blocks") or [])
        if b.get("type") != "private_note" and not b.get("private")
    ]
    quotes = [str(b.get("quote") or "").strip() for b in blocks if str(b.get("quote") or "").strip()]
    scripture_blks = [b for b in blocks if b.get("type") == "scripture"]
    app_blks = [b for b in blocks if b.get("type") == "application"]
    steps: list[dict[str, str]] = []
    for i, b in enumerate(blocks[:4], start=1):
        first_line = re.sub(r"\s+", " ", str(b.get("body") or "")).strip()[:54]
        steps.append(
            {
                "no": f"{i:02d}",
                "title": str(b.get("title") or BLOCK_TYPE_LABELS.get(str(b.get("type")), "핵심"))[:28],
                "desc": first_line,
            }
        )
    missions: list[str] = []
    hw = plan.get("homework") or {}
    if isinstance(hw, dict):
        missions.extend(str(m).strip() for m in (hw.get("daily_missions") or []) if str(m).strip())
    if not missions and app_blks:
        for ln in str(app_blks[0].get("body") or "").splitlines():
            clean = re.sub(r"^[☐•\-\d.)\s]+", "", ln).strip()
            if clean:
                missions.append(clean)
    return {
        "title": str(plan.get("title") or "강의안").strip(),
        "subtitle": str(plan.get("subtitle") or "").strip(),
        "doc_title": str(plan.get("doc_title") or "").strip(),
        "pages": f"p.{plan.get('page_start', 1)}~{plan.get('page_end', 1)}",
        "duration": f"{plan.get('duration_minutes', 50)}분",
        "quote": quotes[0] if quotes else str(plan.get("author_intent_note") or "")[:160],
        "scripture_title": str(scripture_blks[0].get("title") or "") if scripture_blks else "",
        "scripture_body": str(scripture_blks[0].get("quote") or scripture_blks[0].get("body") or "")[:180] if scripture_blks else "",
        "steps": steps,
        "missions": missions[:5] or ["오늘 배운 핵심 문장 하루 1회 묵상하기", "이번 주 작은 순종 1가지 실천 기록하기", "소그룹 나눔에서 깨달은 점 나누기"],
    }


def _fit_font(text: str, base: int, medium_thresh: int, medium_px: int, long_thresh: int, long_px: int) -> int:
    n = len((text or "").strip())
    if n <= medium_thresh:
        return base
    if n <= long_thresh:
        return medium_px
    return long_px


def _build_visual_html(
    preset: dict[str, Any],
    style: dict[str, Any],
    info: dict[str, Any],
    custom_title: str = "",
    custom_subtitle: str = "",
    custom_body: str = "",
    bg_data_uri: str = "",
    mood: dict[str, Any] | None = None,
) -> str:
    w, h = int(preset["width"]), int(preset["height"])
    pid = preset["id"]
    sid = style["id"]
    title = (custom_title or info["title"]).strip()[:140]
    subtitle = (custom_subtitle or info["subtitle"] or f"{info['doc_title']} · {info['pages']}").strip()[:180]
    body_txt = (custom_body or "").strip()

    m = mood or _infer_content_mood(title, subtitle, body_txt or info.get("quote", ""), info.get("doc_title", ""))
    is_dark = sid in ("fine_art", "blueprint", "stained_glass")

    ink = "#F7F3EA" if is_dark else style["ink"]
    muted = "rgba(247,243,234,0.80)" if is_dark else style["muted"]
    accent = (
        style["accent"] if sid in ("blueprint", "stained_glass") else (m["dark_glow"] if is_dark else _mix_hex(style["accent"], m["tint"], 0.36))
    )
    sec = m["secondary"]
    accent_deep = _mix_hex(style["accent"], m["tint"], 0.50)
    if is_dark:
        accent_deep = _mix_hex(style["surface"], style["accent"], 0.38)

    serif_stack = "'Gowun Batang','Batang','Noto Serif KR',Georgia,serif"
    sans_stack = "'Pretendard Variable','Pretendard','Malgun Gothic','Apple SD Gothic Neo',sans-serif"
    heading_font = serif_stack if sid in ("fine_art", "watercolor", "woodcut", "stained_glass") else sans_stack
    body_font = sans_stack

    # Style-distinct card surfaces & borders (preserving bright AI artwork when generated!)
    if bg_data_uri and not is_dark:
        panel_css = f"background:rgba(255,253,249,0.86);backdrop-filter:blur(8px);border:1.5px solid {_rgba(accent, 0.28)};box-shadow:0 16px 38px rgba(20,24,31,0.12);border-radius:{'18px' if sid in ('friendly_flat','paper_craft') else '12px'};"
        panel_bd = _rgba(accent, 0.22)
        pill_css = f"background:rgba(255,253,249,0.92);border:1px solid {_rgba(accent, 0.42)};color:{accent};border-radius:999px;"
    elif bg_data_uri and is_dark:
        panel_css = f"background:rgba(13,18,28,0.72);backdrop-filter:blur(10px);border:1px solid {_rgba(accent, 0.48)};box-shadow:0 18px 44px rgba(0,0,0,0.40);border-radius:6px;"
        panel_bd = _rgba(accent, 0.38)
        pill_css = f"background:rgba(15,20,32,0.82);border:1px solid {_rgba(accent, 0.55)};color:{accent};border-radius:999px;"
    elif sid == "sketchnote":
        panel_css = f"background:#FFFFFF;border:2px solid #20242B;box-shadow:5px 5px 0 rgba(46,94,170,0.18);border-radius:14px;"
        panel_bd = "rgba(32,36,43,0.20)"
        pill_css = f"background:#FFF2A8;border:1.5px solid #20242B;color:#20242B;border-radius:999px;"
    elif sid == "paper_craft":
        panel_css = f"background:#FFFFFF;border:1px solid rgba(30,41,59,0.08);box-shadow:0 18px 34px rgba(30,24,18,0.14),0 4px 10px rgba(30,24,18,0.08);border-radius:18px;"
        panel_bd = "rgba(30,41,59,0.12)"
        pill_css = f"background:{_rgba(accent, 0.14)};border:1px solid {_rgba(accent, 0.36)};color:{accent};border-radius:999px;"
    elif sid == "risograph":
        panel_css = f"background:#FFFDF7;border:2.2px solid #1A2238;box-shadow:7px 7px 0 #E05A47;border-radius:4px;"
        panel_bd = "rgba(26,34,56,0.25)"
        pill_css = f"background:#CFE3DF;border:1.5px solid #1A2238;color:#1A2238;border-radius:2px;"
    elif sid == "friendly_flat":
        panel_css = f"background:#FFFFFF;border:1.5px solid rgba(44,110,99,0.16);box-shadow:0 12px 28px rgba(29,36,51,0.07);border-radius:24px;"
        panel_bd = "rgba(44,110,99,0.16)"
        pill_css = f"background:#FCE5C8;border:1px solid rgba(184,115,51,0.30);color:#7D4719;border-radius:999px;"
    elif sid == "blueprint":
        panel_css = f"background:rgba(15,43,70,0.78);border:1.5px solid rgba(203,229,252,0.58);box-shadow:0 0 0 4px rgba(124,196,250,0.08);border-radius:2px;"
        panel_bd = "rgba(203,229,252,0.35)"
        pill_css = f"background:rgba(124,196,250,0.16);border:1px solid rgba(203,229,252,0.55);color:#CBE5FC;border-radius:2px;"
    elif sid == "stained_glass":
        panel_css = f"background:rgba(21,25,41,0.82);border:2.5px solid #D8B362;box-shadow:0 16px 40px rgba(0,0,0,0.45);border-radius:6px;"
        panel_bd = "rgba(232,185,84,0.42)"
        pill_css = f"background:rgba(232,185,84,0.18);border:1.5px solid #E8B954;color:#F8E1A6;border-radius:4px;"
    elif sid == "fine_art":
        panel_css = f"background:rgba(20,23,30,0.74);border:1px solid {_rgba(m['dark_glow'], 0.36)};box-shadow:0 18px 46px rgba(0,0,0,0.38);border-radius:2px;"
        panel_bd = _rgba(m["dark_glow"], 0.28)
        pill_css = f"background:{_rgba(m['dark_glow'], 0.14)};border:1px solid {_rgba(m['dark_glow'], 0.48)};color:{m['dark_glow']};border-radius:2px;"
    elif sid == "warm_photo":
        panel_css = "background:rgba(255,255,255,0.72);backdrop-filter:blur(14px);border:1px solid rgba(255,255,255,0.85);box-shadow:0 14px 36px rgba(28,36,32,0.09);border-radius:16px;"
        panel_bd = "rgba(28,36,32,0.14)"
        pill_css = f"background:rgba(255,255,255,0.76);border:1px solid {_rgba(accent, 0.32)};color:{accent};border-radius:999px;"
    elif sid == "watercolor":
        panel_css = f"background:rgba(255,253,248,0.80);border:1px solid {_rgba(accent, 0.24)};box-shadow:0 12px 32px rgba(72,48,30,0.07);border-radius:12px;"
        panel_bd = _rgba(accent, 0.22)
        pill_css = f"background:{_rgba(sec, 0.18)};border:1px solid {_rgba(accent, 0.32)};color:{accent};border-radius:999px;"
    elif sid == "woodcut":
        panel_css = f"background:{style['surface']};border:1.5px solid {_rgba(ink, 0.48)};outline:1px solid {_rgba(accent, 0.32)};outline-offset:4px;border-radius:0px;"
        panel_bd = _rgba(ink, 0.26)
        pill_css = f"background:{_rgba(accent, 0.10)};border:1px solid {_rgba(ink, 0.44)};color:{ink};border-radius:0px;"
    elif sid == "clean_vector":
        panel_css = f"background:#FFFFFF;border:1.5px solid {_rgba(accent, 0.18)};box-shadow:0 14px 32px rgba(15,44,81,0.07);border-radius:18px;"
        panel_bd = _rgba(accent, 0.16)
        pill_css = f"background:{_rgba(accent, 0.10)};border:1px solid {_rgba(accent, 0.26)};color:{accent};border-radius:999px;"
    else:
        # swiss_line
        panel_css = f"background:#FFFFFF;border:1.5px solid {_rgba(ink, 0.14)};border-top:4px solid {accent};border-radius:0px;"
        panel_bd = _rgba(ink, 0.14)
        pill_css = f"background:{_rgba(accent, 0.08)};border:1px solid {_rgba(accent, 0.36)};color:{accent};border-radius:2px;"

    mood_badge = (
        f'<span style="display:inline-flex;align-items:center;gap:6px;padding:5px 12px;font-size:13px;font-weight:700;letter-spacing:0.06em;{pill_css}">'
        f'<span style="width:7px;height:7px;border-radius:50%;background:{accent};display:inline-block;"></span>'
        f'{_esc(m["label"])}</span>'
    )

    if bg_data_uri:
        veil = (
            "linear-gradient(180deg, rgba(10,14,22,0.44) 0%, rgba(10,14,22,0.68) 100%)"
            if is_dark
            else "linear-gradient(180deg, rgba(252,250,245,0.22) 0%, rgba(252,250,245,0.42) 100%)"
        )
        bg_layer = (
            f'<img src="{bg_data_uri}" style="position:absolute;inset:0;width:100%;height:100%;object-fit:cover;"/>'
            f'<div style="position:absolute;inset:0;background:{veil};"></div>'
        )
    else:
        bg_layer = _svg_ornament(style, pid, w, h, mood=m)

    motif_stroke = m["dark_glow"] if is_dark else accent
    motif_accent = sec if not is_dark else m["dark_glow"]

    # Determine outer padding per preset & style
    if pid == "promo_poster":
        outer_pad = "0px"
    elif sid in ("fine_art", "woodcut"):
        outer_pad = "68px 72px"
    elif sid == "swiss_line":
        outer_pad = "56px 72px 56px 86px"
    else:
        outer_pad = "56px 68px" if w >= h else "64px 64px"

    inner = ""
    if pid == "diagram_visual":
        # 16:9 widescreen connected horizontal flow diagram
        t_fs = _fit_font(title, 40, 22, 34, 42, 27)
        steps = (info["steps"] or [{"no": "01", "title": title, "desc": subtitle}])[:4]
        card_parts = []
        for idx, st in enumerate(steps):
            if idx > 0:
                card_parts.append(
                    f'<div style="display:flex;align-items:center;justify-content:center;width:28px;flex-shrink:0;color:{accent};font-size:26px;font-weight:700;opacity:0.78;">→</div>'
                )
            card_parts.append(
                f'<div style="flex:1;min-width:0;{panel_css}padding:28px 24px;display:flex;flex-direction:column;justify-content:space-between;overflow:hidden;">'
                f'<div>'
                f'<div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:18px;">'
                f'<span style="display:inline-flex;align-items:center;justify-content:center;width:46px;height:46px;border-radius:{"999px" if sid in ("clean_vector","watercolor","warm_photo") else "4px"};background:{accent_deep};color:#FFFFFF;font-size:18px;font-weight:800;letter-spacing:0.04em;">{st["no"]}</span>'
                f'<span style="font-size:12px;font-weight:700;letter-spacing:0.14em;color:{muted};">STEP</span>'
                f'</div>'
                f'<div data-autofit data-min-px="16" style="font-family:{heading_font};font-size:22px;font-weight:800;color:{ink};line-height:1.34;margin-bottom:12px;word-break:keep-all;overflow-wrap:anywhere;">{_esc(st["title"])}</div>'
                f'<div data-autofit data-min-px="13" style="font-size:16.5px;color:{muted};line-height:1.60;word-break:keep-all;overflow-wrap:anywhere;">{_esc(st["desc"])}</div>'
                f'</div>'
                f'<div style="margin-top:22px;display:flex;align-items:center;justify-content:space-between;">'
                f'<div style="height:3px;width:44px;background:{accent};opacity:0.75;"></div>'
                f'<div style="width:7px;height:7px;border-radius:50%;background:{sec};opacity:0.65;"></div>'
                f'</div>'
                f'</div>'
            )
        cards_html = "".join(card_parts)
        inner = (
            f'<div style="display:flex;flex-direction:column;justify-content:space-between;height:100%;">'
            f'<div style="display:flex;justify-content:space-between;align-items:flex-start;gap:24px;">'
            f'<div style="min-width:0;flex:1;">'
            f'<div style="display:flex;align-items:center;gap:12px;margin-bottom:14px;">'
            f'<span style="font-size:13.5px;font-weight:800;color:{accent};letter-spacing:0.16em;">LEXIA · CONCEPT FLOW</span>'
            f'{mood_badge}</div>'
            f'<h1 data-autofit data-min-px="22" style="margin:0;font-family:{heading_font};font-size:{t_fs}px;line-height:1.22;font-weight:800;letter-spacing:-0.025em;color:{ink};word-break:keep-all;">{_esc(title)}</h1>'
            f'<p data-autofit data-min-px="14" style="margin:10px 0 0;font-size:19px;color:{muted};word-break:keep-all;">{_esc(subtitle)}</p>'
            f'</div>'
            f'<div style="opacity:0.92;padding:12px;border-radius:999px;background:{"rgba(255,255,255,0.06)" if is_dark else "rgba(255,255,255,0.72)"};border:1px solid {panel_bd};">{_svg_motif(m["motif"], motif_stroke, motif_accent, size=76)}</div>'
            f'</div>'
            f'<div style="display:flex;align-items:stretch;margin:auto 0;height:286px;">{cards_html}</div>'
            f'<div style="display:flex;justify-content:space-between;align-items:center;border-top:1px solid {panel_bd};padding-top:16px;font-size:14.5px;color:{muted};">'
            f'<span style="font-weight:600;color:{ink};">{_esc(info["doc_title"])} · {_esc(info["pages"])}</span>'
            f'<span>{_esc(info["duration"])} · {_esc(style["label"])}</span></div>'
            f'</div>'
        )
    elif pid == "scripture_card":
        # 1:1 contemplative centered square
        q_text = body_txt or info["scripture_body"] or info["quote"] or subtitle
        sub_label = custom_subtitle or info["scripture_title"] or info["doc_title"]
        q_fs = _fit_font(q_text, 40, 62, 32, 125, 25)
        t_fs = _fit_font(title, 22, 30, 19, 52, 16)
        inner = (
            f'<div style="display:flex;flex-direction:column;justify-content:space-between;align-items:center;text-align:center;height:100%;{panel_css}padding:56px 64px;">'
            f'<div style="display:flex;flex-direction:column;align-items:center;gap:14px;">'
            f'{_svg_motif(m["motif"], motif_stroke, motif_accent, size=84, stroke_opacity=0.9)}'
            f'<div style="display:flex;align-items:center;gap:10px;">'
            f'<span style="font-size:13px;font-weight:800;color:{accent};letter-spacing:0.20em;">SCRIPTURE MEDITATION</span>'
            f'{mood_badge}'
            f'</div></div>'
            f'<div data-autofit-container style="margin:auto 0;max-width:820px;min-height:0;padding:12px 0;">'
            f'<div style="font-family:Georgia,serif;font-size:86px;line-height:0.55;color:{accent};opacity:0.65;margin-bottom:22px;">“</div>'
            f'<div data-autofit data-min-px="17" style="font-family:{serif_stack};font-size:{q_fs}px;line-height:1.58;font-weight:700;color:{ink};word-break:keep-all;overflow-wrap:anywhere;">{_esc(q_text)}</div>'
            f'<div style="display:flex;align-items:center;justify-content:center;gap:14px;margin:30px 0 20px;">'
            f'<span style="width:44px;height:1.5px;background:{accent};opacity:0.55;"></span>'
            f'<span style="width:8px;height:8px;transform:rotate(45deg);background:{accent};display:inline-block;"></span>'
            f'<span style="width:44px;height:1.5px;background:{accent};opacity:0.55;"></span>'
            f'</div>'
            f'<div data-autofit data-min-px="14" style="font-size:{t_fs}px;font-weight:700;color:{ink};word-break:keep-all;">{_esc(title)}</div>'
            f'<div style="font-size:17px;color:{muted};margin-top:8px;">{_esc(sub_label)} · {_esc(info["pages"])}</div>'
            f'</div>'
            f'<div style="width:100%;display:flex;justify-content:space-between;font-size:13px;color:{muted};border-top:1px solid {panel_bd};padding-top:16px;letter-spacing:0.06em;">'
            f'<span>LEXIA LECTURE STUDIO</span><span>{_esc(style["label"])}</span></div>'
            f'</div>'
        )
    elif pid == "key_quote_card":
        # 4:5 vertical magazine pull-quote poster
        q_text = body_txt or info["quote"] or subtitle
        sub_label = custom_subtitle or info["doc_title"]
        q_fs = _fit_font(q_text, 42, 70, 33, 145, 25)
        t_fs = _fit_font(title, 26, 28, 22, 48, 19)
        inner = (
            f'<div style="display:flex;flex-direction:column;justify-content:space-between;height:100%;">'
            f'<div style="display:flex;justify-content:space-between;align-items:center;border-bottom:2px solid {accent};padding-bottom:18px;">'
            f'<div style="display:flex;align-items:center;gap:12px;">'
            f'<span style="font-size:15px;font-weight:800;color:{accent};letter-spacing:0.18em;">KEY EXCERPT</span>'
            f'{mood_badge}</div>'
            f'<span style="font-size:14px;font-weight:700;color:{muted};letter-spacing:0.08em;">{_esc(info["pages"])}</span>'
            f'</div>'
            f'<div data-autofit-container style="{panel_css}padding:56px 52px;margin:auto 0;position:relative;">'
            f'<div style="display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:26px;">'
            f'<span style="font-family:Georgia,serif;font-size:112px;line-height:0.65;color:{accent};opacity:0.75;">“</span>'
            f'<div style="opacity:0.78;">{_svg_motif(m["motif"], motif_stroke, motif_accent, size=82)}</div>'
            f'</div>'
            f'<div style="border-left:4px solid {accent};padding-left:28px;">'
            f'<div data-autofit data-min-px="17" style="font-family:{serif_stack};font-size:{q_fs}px;line-height:1.58;font-weight:700;color:{ink};word-break:keep-all;overflow-wrap:anywhere;">{_esc(q_text)}</div>'
            f'</div>'
            f'<div style="margin-top:38px;padding-top:24px;border-top:1px solid {panel_bd};display:flex;justify-content:space-between;align-items:flex-end;gap:16px;">'
            f'<div style="min-width:0;">'
            f'<div data-autofit data-min-px="15" style="font-family:{heading_font};font-size:{t_fs}px;font-weight:700;color:{ink};word-break:keep-all;">{_esc(title)}</div>'
            f'<div style="font-size:16px;color:{muted};margin-top:6px;">{_esc(sub_label)} · {_esc(info["pages"])}</div>'
            f'</div>'
            f'<span style="font-size:13px;font-weight:700;color:{accent};letter-spacing:0.10em;white-space:nowrap;">{_esc(info["duration"])}</span>'
            f'</div></div>'
            f'<div style="display:flex;justify-content:space-between;align-items:center;border-top:1px solid {panel_bd};padding-top:16px;font-size:14px;color:{muted};">'
            f'<span>LEXIA · 인용 아카이브</span><span>{_esc(style["label"])}</span></div>'
            f'</div>'
        )
    elif pid == "promo_poster":
        # 3:4 TRUE EXHIBITION / SEMINAR POSTER (full-bleed ~42% Hero Band + structured lower body + footer)
        pts = body_txt or info["quote"] or "원문의 핵심 논지와 삶의 실천을 깊이 있게 나누는 특별 강의입니다."
        t_fs = _fit_font(title, 56, 20, 44, 38, 35)
        s_fs = _fit_font(subtitle, 24, 52, 20, 96, 17)
        b_fs = _fit_font(pts[:280], 21, 110, 18, 200, 16)

        if sid == "sketchnote":
            hero_bg = "linear-gradient(145deg, #2B4C7E 0%, #3F6AA8 100%)"
            hero_fg = "#FFFDF6"
            hero_muted = "#FFF2A8"
            hero_line = "#F4D35E"
        elif sid == "paper_craft":
            hero_bg = f"linear-gradient(145deg, {_mix_hex('#2E6F73', m['tint'], 0.25)} 0%, #B85C38 100%)"
            hero_fg = "#FFFDF8"
            hero_muted = "#F6E7D6"
            hero_line = "#F2CFA5"
        elif sid == "risograph":
            hero_bg = "linear-gradient(145deg, #1A2238 0%, #2E7D78 100%)"
            hero_fg = "#FFFDF7"
            hero_muted = "#CFE3DF"
            hero_line = "#E05A47"
        elif sid == "friendly_flat":
            hero_bg = "linear-gradient(135deg, #2C6E63 0%, #4E9384 100%)"
            hero_fg = "#FFFFFF"
            hero_muted = "#FCE5C8"
            hero_line = "#F5D37F"
        elif sid == "blueprint":
            hero_bg = "linear-gradient(150deg, #0A2036 0%, #163B5E 100%)"
            hero_fg = "#F2F6FA"
            hero_muted = "#B6C9DC"
            hero_line = "#7CC4FA"
        elif sid == "stained_glass":
            hero_bg = "linear-gradient(140deg, #1E437A 0%, #7D2C3F 55%, #B8842E 100%)"
            hero_fg = "#FFF9EE"
            hero_muted = "#F8E1A6"
            hero_line = "#E8B954"
        elif sid == "fine_art":
            hero_bg = f"linear-gradient(150deg, {_mix_hex('#14171E', m['tint'], 0.48)} 0%, #0D1015 100%)"
            hero_fg = "#F7F2E8"
            hero_muted = _rgba(m["dark_glow"], 0.90)
            hero_line = m["dark_glow"]
        elif sid == "woodcut":
            hero_bg = f"linear-gradient(145deg, {_mix_hex('#4A2B20', m['tint'], 0.35)} 0%, {_mix_hex('#2A1C16', m['tint'], 0.25)} 100%)"
            hero_fg = "#F6EFE2"
            hero_muted = "#DFC7AA"
            hero_line = "#C79B6E"
        elif sid == "watercolor":
            hero_bg = f"linear-gradient(140deg, {_mix_hex(style['accent'], m['tint'], 0.50)} 0%, {_mix_hex(sec, m['tint'], 0.36)} 100%)"
            hero_fg = "#FFFDF8"
            hero_muted = "rgba(255,250,240,0.88)"
            hero_line = "#F3E1C4"
        elif sid == "warm_photo":
            hero_bg = f"linear-gradient(145deg, {_mix_hex('#2F4C3E', m['tint'], 0.32)} 0%, {_mix_hex('#4A6857', sec, 0.28)} 100%)"
            hero_fg = "#FAF8F3"
            hero_muted = "rgba(250,248,243,0.86)"
            hero_line = "#E6D2A8"
        elif sid == "clean_vector":
            hero_bg = f"linear-gradient(135deg, {style['accent']} 0%, {_mix_hex(style['accent'], m['tint'], 0.52)} 100%)"
            hero_fg = "#FFFFFF"
            hero_muted = "rgba(255,255,255,0.88)"
            hero_line = "#E9C88B"
        else:
            # swiss_line
            hero_bg = f"linear-gradient(155deg, #132030 0%, {_mix_hex('#1E3A5F', m['tint'], 0.44)} 100%)"
            hero_fg = "#F8F6F1"
            hero_muted = "rgba(248,246,241,0.82)"
            hero_line = sec

        gilded_frame_overlay = ""
        if sid == "sketchnote":
            hero_bg = "linear-gradient(145deg, #2B4C7E 0%, #3F6AA8 100%)"
            hero_fg = "#FFFDF6"
            hero_muted = "#FFF2A8"
            hero_line = "#F4D35E"
        elif sid == "paper_craft":
            hero_bg = f"linear-gradient(145deg, {_mix_hex('#2E6F73', m['tint'], 0.25)} 0%, #B85C38 100%)"
            hero_fg = "#FFFDF8"
            hero_muted = "#F6E7D6"
            hero_line = "#F2CFA5"
        elif sid == "risograph":
            hero_bg = "linear-gradient(145deg, #1A2238 0%, #2E7D78 100%)"
            hero_fg = "#FFFDF7"
            hero_muted = "#CFE3DF"
            hero_line = "#E05A47"
        elif sid == "friendly_flat":
            hero_bg = "linear-gradient(135deg, #2C6E63 0%, #4E9384 100%)"
            hero_fg = "#FFFFFF"
            hero_muted = "#FCE5C8"
            hero_line = "#F5D37F"
        elif sid == "blueprint":
            hero_bg = "linear-gradient(150deg, #0A2036 0%, #163B5E 100%)"
            hero_fg = "#F2F6FA"
            hero_muted = "#B6C9DC"
            hero_line = "#7CC4FA"
        elif sid == "stained_glass":
            hero_bg = "linear-gradient(140deg, #1E437A 0%, #7D2C3F 55%, #B8842E 100%)"
            hero_fg = "#FFF9EE"
            hero_muted = "#F8E1A6"
            hero_line = "#E8B954"
        elif sid == "fine_art":
            gilded_frame_overlay = (
                f'<div style="position:absolute;inset:26px;border:1.5px solid {_rgba(m["dark_glow"], 0.56)};pointer-events:none;z-index:10;"></div>'
                f'<div style="position:absolute;inset:38px;border:1px solid {_rgba(m["dark_glow"], 0.22)};pointer-events:none;z-index:10;"></div>'
            )

        poster_pad_x = "82px" if sid == "fine_art" else "72px"
        poster_pad_top = "72px" if sid == "fine_art" else "60px"
        poster_missions = [
            f"원문 핵심 강독 ({info['pages']})",
            "삶과 공동체 적용 질문 나눔",
            "주간 묵상·실천 카드 제공",
        ]
        if info.get("steps"):
            poster_missions = [s["title"] for s in info["steps"][:3] if s.get("title")] or poster_missions
        bullet_html = "".join(
            f'<div style="display:flex;align-items:center;gap:14px;font-size:18px;color:{ink};font-weight:600;">'
            f'<span style="display:inline-flex;align-items:center;justify-content:center;width:28px;height:28px;border-radius:{"999px" if sid in ("clean_vector","warm_photo","watercolor") else "3px"};background:{_rgba(accent, 0.16)};color:{accent};font-size:13px;font-weight:800;flex-shrink:0;">0{i}</span>'
            f'<span style="word-break:keep-all;">{_esc(lbl)}</span></div>'
            for i, lbl in enumerate(poster_missions[:3], start=1)
        )

        inner = (
            f'<div style="position:relative;display:flex;flex-direction:column;height:100%;width:100%;">'
            f'{gilded_frame_overlay}'
            # Full-bleed hero band (~46% height)
            f'<div style="position:relative;height:660px;background:{hero_bg};padding:{poster_pad_top} {poster_pad_x} 58px;display:flex;flex-direction:column;justify-content:space-between;overflow:hidden;border-bottom:5px solid {hero_line};">'
            f'<div style="position:absolute;right:{48 if sid == "fine_art" else 34}px;top:{102 if sid == "fine_art" else 88}px;opacity:0.28;pointer-events:none;">'
            f'{_svg_motif(m["motif"], hero_line, hero_fg, size=270, stroke_opacity=0.92)}</div>'
            f'<div style="position:relative;z-index:2;display:flex;justify-content:space-between;align-items:center;">'
            f'<span style="font-size:14.5px;font-weight:800;letter-spacing:0.22em;color:{hero_line};">SPECIAL LECTURE SERIES</span>'
            f'<span style="padding:6px 15px;border:1px solid {_rgba(hero_line, 0.58)};border-radius:{"999px" if sid in ("watercolor","warm_photo","clean_vector") else "2px"};font-size:13px;font-weight:700;color:{hero_fg};letter-spacing:0.06em;">{_esc(m["label"])}</span>'
            f'</div>'
            f'<div style="position:relative;z-index:2;max-width:790px;">'
            f'<div style="font-size:19px;font-weight:600;color:{hero_muted};margin-bottom:16px;letter-spacing:0.02em;">{_esc(info["doc_title"])} · {_esc(info["pages"])}</div>'
            f'<h1 data-autofit data-min-px="28" style="margin:0;font-family:{heading_font};font-size:{t_fs}px;line-height:1.24;font-weight:800;color:{hero_fg};letter-spacing:-0.025em;word-break:keep-all;overflow-wrap:anywhere;">{_esc(title)}</h1>'
            f'<div style="width:98px;height:4px;background:{hero_line};margin-top:28px;"></div>'
            f'</div></div>'
            # Structured body (~54% height) — balanced vertical rhythm with zero dead void
            f'<div style="flex:1;padding:52px {poster_pad_x} {"58px" if sid == "fine_art" else "44px"};display:flex;flex-direction:column;justify-content:space-between;min-height:0;">'
            f'<div>'
            f'<p data-autofit data-min-px="16" style="margin:0;font-size:{s_fs}px;line-height:1.60;font-weight:600;color:{ink};word-break:keep-all;overflow-wrap:anywhere;">{_esc(subtitle)}</p>'
            f'<div style="margin-top:34px;{panel_css}padding:36px 38px;position:relative;">'
            f'<div style="font-size:12.5px;font-weight:800;color:{accent};letter-spacing:0.16em;margin-bottom:14px;">핵심 메시지</div>'
            f'<div data-autofit data-min-px="14" style="font-family:{serif_stack};font-size:{b_fs}px;line-height:1.70;color:{ink};word-break:keep-all;overflow-wrap:anywhere;">{_esc(pts[:280])}</div>'
            f'</div>'
            f'<div style="margin-top:32px;display:flex;flex-direction:column;gap:14px;">'
            f'<div style="font-size:12px;font-weight:800;color:{accent};letter-spacing:0.16em;margin-bottom:2px;">강의 구성 포인트</div>'
            f'{bullet_html}'
            f'</div>'
            f'<div style="display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-top:34px;">'
            f'<div style="padding:18px 20px;border:1px solid {panel_bd};background:{"rgba(255,255,255,0.05)" if is_dark else "rgba(255,255,255,0.72)"};border-radius:{"12px" if sid in ("clean_vector","warm_photo","watercolor") else "2px"};">'
            f'<div style="font-size:12px;font-weight:700;color:{accent};letter-spacing:0.10em;">강의 범위</div>'
            f'<div style="margin-top:6px;font-size:19px;font-weight:700;color:{ink};">{_esc(info["pages"])}</div></div>'
            f'<div style="padding:18px 20px;border:1px solid {panel_bd};background:{"rgba(255,255,255,0.05)" if is_dark else "rgba(255,255,255,0.72)"};border-radius:{"12px" if sid in ("clean_vector","warm_photo","watercolor") else "2px"};">'
            f'<div style="font-size:12px;font-weight:700;color:{accent};letter-spacing:0.10em;">강의 시간</div>'
            f'<div style="margin-top:6px;font-size:19px;font-weight:700;color:{ink};">{_esc(info["duration"])}</div></div>'
            f'<div style="padding:18px 20px;border:1px solid {panel_bd};background:{"rgba(255,255,255,0.05)" if is_dark else "rgba(255,255,255,0.72)"};border-radius:{"12px" if sid in ("clean_vector","warm_photo","watercolor") else "2px"};">'
            f'<div style="font-size:12px;font-weight:700;color:{accent};letter-spacing:0.10em;">핵심 분위기</div>'
            f'<div style="margin-top:6px;font-size:19px;font-weight:700;color:{ink};">{_esc(m["label"])}</div></div>'
            f'</div>'
            f'</div>'
            # Footer bar
            f'<div style="display:flex;justify-content:space-between;align-items:center;border-top:2px solid {accent};padding-top:18px;font-size:15px;color:{muted};">'
            f'<span style="font-weight:800;color:{ink};letter-spacing:0.08em;">LEXIA LECTURE STUDIO</span>'
            f'<span>{_esc(style["label"])} · 일시·장소 안내와 함께 배포하세요</span></div>'
            f'</div></div>'
        )
    elif pid == "weekly_challenge":
        # 4:5 editorial 7-day practice checklist card
        rows = [ln.strip() for ln in body_txt.splitlines() if ln.strip()][:5] if body_txt else info["missions"]
        t_fs = _fit_font(title, 44, 22, 35, 40, 28)
        r_fs = 23 if len(rows) <= 3 else (20 if len(rows) == 4 else 18)
        row_pad = "26px 26px" if len(rows) <= 4 else "18px 22px"
        row_html = "".join(
            f'<div style="display:flex;align-items:flex-start;gap:20px;padding:{row_pad};{panel_css}border-left:5px solid {accent};">'
            f'<div style="display:flex;flex-direction:column;align-items:center;gap:6px;flex-shrink:0;">'
            f'<div style="width:28px;height:28px;border:2.2px solid {accent};border-radius:{"8px" if sid in ("clean_vector","warm_photo","watercolor") else "3px"};"></div>'
            f'<span style="font-size:11.5px;font-weight:800;color:{accent};letter-spacing:0.06em;">0{idx}</span>'
            f'</div>'
            f'<div data-autofit data-min-px="14" style="font-size:{r_fs}px;line-height:1.48;color:{ink};font-weight:600;word-break:keep-all;overflow-wrap:anywhere;">{_esc(r)}</div></div>'
            for idx, r in enumerate(rows, start=1)
        )
        inner = (
            f'<div style="display:flex;flex-direction:column;justify-content:space-between;height:100%;">'
            f'<div style="display:flex;justify-content:space-between;align-items:flex-start;gap:20px;border-bottom:2px solid {accent};padding-bottom:24px;">'
            f'<div style="flex:1;min-width:0;">'
            f'<div style="display:flex;align-items:center;gap:12px;margin-bottom:12px;">'
            f'<span style="font-size:14px;font-weight:800;color:{accent};letter-spacing:0.18em;">WEEKLY PRACTICE</span>'
            f'{mood_badge}</div>'
            f'<h1 data-autofit data-min-px="22" style="margin:0;font-family:{heading_font};font-size:{t_fs}px;line-height:1.22;font-weight:800;color:{ink};word-break:keep-all;">{_esc(title)}</h1>'
            f'<p data-autofit data-min-px="14" style="margin:10px 0 0;font-size:19px;color:{muted};word-break:keep-all;">{_esc(subtitle)}</p>'
            f'</div>'
            f'{_svg_motif(m["motif"], motif_stroke, motif_accent, size=92)}'
            f'</div>'
            f'<div style="display:flex;flex-direction:column;gap:18px;margin:auto 0;padding:24px 0;min-height:0;">{row_html}</div>'
            f'<div style="display:flex;justify-content:space-between;align-items:center;font-size:15px;color:{muted};border-top:1px solid {panel_bd};padding-top:16px;">'
            f'<span style="font-weight:600;color:{ink};">{_esc(info["doc_title"])}</span>'
            f'<span>한 주간 실천 체크카드 · {_esc(style["label"])}</span></div>'
            f'</div>'
        )
    else:
        # cover_banner (16:9) — asymmetric cinematic 2-column cover
        t_fs = _fit_font(title, 52, 22, 42, 40, 33)
        b_disp = body_txt or subtitle
        b_fs = _fit_font(b_disp, 22, 76, 18, 145, 16)
        side_quote = (info["quote"] or subtitle)[:130]
        inner = (
            f'<div style="display:flex;flex-direction:column;justify-content:space-between;height:100%;">'
            f'<div style="display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid {panel_bd};padding-bottom:16px;">'
            f'<div style="display:flex;align-items:center;gap:12px;">'
            f'<span style="font-size:14px;font-weight:800;color:{accent};letter-spacing:0.20em;">LEXIA · LECTURE COVER</span>'
            f'{mood_badge}</div>'
            f'<span style="font-size:15px;font-weight:600;color:{muted};">{_esc(info["doc_title"])} · {_esc(info["pages"])}</span>'
            f'</div>'
            f'<div style="display:grid;grid-template-columns:1.58fr 0.92fr;gap:38px;align-items:center;margin:auto 0;padding:18px 0;">'
            f'<div style="min-width:0;">'
            f'<h1 data-autofit data-min-px="24" style="margin:0;font-family:{heading_font};font-size:{t_fs}px;line-height:1.22;font-weight:800;color:{ink};letter-spacing:-0.025em;word-break:keep-all;overflow-wrap:anywhere;">{_esc(title)}</h1>'
            f'<div style="width:92px;height:4px;background:{accent};margin:24px 0;"></div>'
            f'<p data-autofit data-min-px="14" style="margin:0;font-size:{b_fs}px;line-height:1.56;color:{muted};word-break:keep-all;overflow-wrap:anywhere;">{_esc(b_disp)}</p>'
            f'</div>'
            f'<div style="{panel_css}padding:30px 28px;display:flex;flex-direction:column;justify-content:space-between;gap:18px;">'
            f'<div style="display:flex;justify-content:center;padding:8px 0;">'
            f'{_svg_motif(m["motif"], motif_stroke, motif_accent, size=128, stroke_opacity=0.92)}'
            f'</div>'
            f'<div style="border-top:1px solid {panel_bd};padding-top:16px;">'
            f'<div style="font-size:12px;font-weight:800;color:{accent};letter-spacing:0.14em;margin-bottom:8px;">핵심 한 줄</div>'
            f'<div data-autofit data-min-px="12.5" style="font-family:{serif_stack};font-size:15.5px;line-height:1.55;color:{ink};word-break:keep-all;">{_esc(side_quote)}</div>'
            f'</div>'
            f'<div style="display:flex;justify-content:space-between;font-size:13px;font-weight:700;color:{accent};letter-spacing:0.06em;">'
            f'<span>{_esc(info["duration"])}</span><span>{_esc(info["pages"])}</span></div>'
            f'</div>'
            f'</div>'
            f'<div style="display:flex;justify-content:space-between;align-items:center;border-top:1px solid {panel_bd};padding-top:14px;font-size:14px;color:{muted};">'
            f'<span>{_esc(info["doc_title"])}</span><span>{_esc(style["label"])} · {_esc(m["label"])}</span></div>'
            f'</div>'
        )

    autofit_script = (
        "<script>(function(){"
        "var stage=document.querySelector('.stage');"
        "if(!stage)return;"
        "var items=Array.prototype.slice.call(document.querySelectorAll('[data-autofit]'));"
        "for(var pass=0;pass<14;pass++){"
        "  var overflow=stage.scrollHeight>stage.clientHeight+2;"
        "  if(!overflow){"
        "    overflow=items.some(function(el){return el.scrollHeight>el.clientHeight+2||el.scrollWidth>el.clientWidth+2;});"
        "  }"
        "  if(!overflow)break;"
        "  var changed=false;"
        "  items.forEach(function(el){"
        "    var minPx=parseFloat(el.getAttribute('data-min-px')||'13');"
        "    var cur=parseFloat(window.getComputedStyle(el).fontSize);"
        "    if(cur>minPx){el.style.fontSize=Math.max(minPx,cur-2)+'px';changed=true;}"
        "  });"
        "  if(!changed)break;"
        "}"
        "})();</script>"
    )
    return (
        f'<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"/>'
        f"<style>"
        f"*{{box-sizing:border-box;}}"
        f"html,body{{margin:0;padding:0;width:{w}px;height:{h}px;overflow:hidden;background:{style['bg']};"
        f"font-family:{body_font};word-break:keep-all;}}"
        f".stage{{position:relative;width:{w}px;height:{h}px;padding:{outer_pad};overflow:hidden;}}"
        f"</style></head><body>"
        f'<div class="stage">{bg_layer}'
        f'<div style="position:relative;z-index:2;width:100%;height:100%;">{inner}</div>'
        f"</div>{autofit_script}</body></html>"
    )


def export_card_news_svg(
    plan: dict[str, Any],
    preset_id: str = "scripture_card",
    style_id: str = "swiss_line",
    custom_title: str = "",
    custom_body: str = "",
) -> Path:
    """Export an offline publication-grade SVG card-news file with wrapped Korean lines."""
    preset = PRESET_BY_ID.get(preset_id, PRESET_BY_ID["scripture_card"])
    style = STYLE_BY_ID.get(style_id, VISUAL_STYLES[0])
    info = _extract_plan_highlights(plan)
    w, h = int(preset["width"]), int(preset["height"])
    title = (custom_title or info["title"]).strip()[:80]
    body = (custom_body or info["quote"] or info["subtitle"] or "").strip()[:220]
    wrapped_title = [title[i : i + 18] for i in range(0, len(title), 18)][:3]
    wrapped_body = [body[i : i + 26] for i in range(0, len(body), 26)][:6]

    t_svg = "".join(
        f'<text x="84" y="{240 + idx * 54}" font-size="40" font-weight="700" fill="{style["ink"]}">{_esc(ln)}</text>'
        for idx, ln in enumerate(wrapped_title)
    )
    b_y0 = 260 + len(wrapped_title) * 54 + 36
    b_svg = "".join(
        f'<text x="84" y="{b_y0 + idx * 38}" font-size="24" fill="{style["muted"]}">{_esc(ln)}</text>'
        for idx, ln in enumerate(wrapped_body)
    )
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">'
        f'<rect width="{w}" height="{h}" fill="{style["bg"]}"/>'
        f'<rect x="44" y="44" width="{w - 88}" height="{h - 88}" fill="{style["surface"]}" stroke="{style["accent"]}" stroke-width="2"/>'
        f'<rect x="44" y="44" width="{w - 88}" height="10" fill="{style["accent"]}"/>'
        f'<text x="84" y="130" font-size="18" font-weight="700" fill="{style["accent"]}" letter-spacing="2">LEXIA · CARD NEWS</text>'
        f"{t_svg}"
        f'<line x1="84" y1="{b_y0 - 20}" x2="180" y2="{b_y0 - 20}" stroke="{style["accent"]}" stroke-width="3"/>'
        f"{b_svg}"
        f'<text x="84" y="{h - 88}" font-size="16" fill="{style["muted"]}">{_esc(info["doc_title"])} · {_esc(info["pages"])}</text>'
        f"</svg>"
    )
    out_dir = get_plan_assets_dir(str(plan.get("id") or "card"))
    out_svg = out_dir / f"card_{preset['id']}_{uuid.uuid4().hex[:8]}.svg"
    out_svg.write_text(svg, encoding="utf-8")
    return out_svg


def _render_html_to_png(html_str: str, out_png: Path, width: int, height: int) -> bool:
    browser = _find_headless_browser()
    if not browser:
        return False
    out_png.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="lx_media_") as td:
        hf = Path(td) / "card.html"
        hf.write_text(html_str, encoding="utf-8")
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        for flag in ("--headless=new", "--headless"):
            cmd = [
                browser,
                flag,
                "--disable-gpu",
                "--no-sandbox",
                "--hide-scrollbars",
                f"--window-size={width},{height}",
                "--force-device-scale-factor=2",
                f"--screenshot={out_png}",
                hf.as_uri(),
            ]
            try:
                subprocess.run(cmd, capture_output=True, timeout=30, creationflags=creationflags)
                if out_png.exists() and out_png.stat().st_size > 2000:
                    return True
            except Exception as exc:
                logger.debug("Headless PNG screenshot failed (%s): %s", flag, exc)
    return False


def _render_pillow_fallback_png(
    out_png: Path,
    preset: dict[str, Any],
    style: dict[str, Any],
    title: str,
    subtitle: str,
    mood: dict[str, Any] | None = None,
) -> Path:
    w, h = int(preset["width"]), int(preset["height"])
    m = mood or CONTENT_MOODS["narrative_word"]
    im = Image.new("RGB", (w, h), style["bg"])
    draw = ImageDraw.Draw(im)
    ac = _mix_hex(style["accent"], m["tint"], 0.42)
    ink = style["ink"]
    muted = style["muted"]
    if preset["id"] == "promo_poster":
        hero_h = int(h * 0.40)
        draw.rectangle([0, 0, w, hero_h], fill=ac)
        draw.rectangle([0, hero_h - 6, w, hero_h], fill=m["secondary"])
        title_col = "#FAF8F3"
        title_y = hero_h // 2 - 20
        sub_y = hero_h + 64
    else:
        draw.rectangle([0, 0, w, 16], fill=ac)
        draw.rectangle([54, 54, w - 54, h - 54], outline=ac, width=2)
        title_col = ink
        title_y = h // 3
        sub_y = h // 3 + 78
    font_paths = [
        r"C:\Windows\Fonts\malgunbd.ttf",
        r"C:\Windows\Fonts\malgun.ttf",
        "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf",
    ]
    f_lg = f_sm = None
    for fp in font_paths:
        if Path(fp).exists():
            f_lg = ImageFont.truetype(fp, 44)
            f_sm = ImageFont.truetype(fp, 24)
            break
    if f_lg is None:
        f_lg = ImageFont.load_default()
        f_sm = ImageFont.load_default()
    draw.text((88, title_y), title[:30], fill=title_col, font=f_lg)
    draw.text((88, sub_y), subtitle[:54], fill=muted, font=f_sm)
    draw.text((88, h - 104), f"LEXIA LECTURE STUDIO · {m['label']}", fill=ac, font=f_sm)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    im.save(str(out_png), format="PNG")
    return out_png


async def _try_generate_ai_background_ex(
    db: Database,
    prompt: str,
    preset: dict[str, Any],
) -> tuple[bytes | None, str, str]:
    """Generate background art via live Gemini Nano Banana image models first, then OpenAI fallback."""
    ai_cfg = load_ai_config(db)
    w, h = int(preset["width"]), int(preset["height"])
    oa_size = "1024x1024" if w == h else ("1536x1024" if w > h else "1024x1536")
    gm_ratio = preset["ratio"]
    errors: list[str] = []

    # 1) Gemini Nano Banana models via generateContent (supports aspectRatio natively)
    gm_key = (ai_cfg.get_api_key("gemini_api") or os.environ.get("GEMINI_API_KEY") or "").strip()
    if gm_key:
        for model_name in ("gemini-3.1-flash-image", "gemini-2.5-flash-image"):
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
            for include_cfg in (True, False):
                gen_cfg: dict[str, Any] = {"responseModalities": ["IMAGE"]}
                if include_cfg:
                    gen_cfg["imageConfig"] = {"aspectRatio": gm_ratio}
                try:
                    async with httpx.AsyncClient(timeout=55) as client:
                        r = await client.post(
                            url,
                            headers={"x-goog-api-key": gm_key, "Content-Type": "application/json"},
                            json={
                                "contents": [{"parts": [{"text": prompt}]}],
                                "generationConfig": gen_cfg,
                            },
                        )
                    if r.status_code == 200:
                        data = r.json()
                        for cand in data.get("candidates") or []:
                            parts = ((cand.get("content") or {}).get("parts")) or []
                            for part in parts:
                                inline = part.get("inlineData") or part.get("inline_data") or {}
                                b64 = inline.get("data") or ""
                                if b64:
                                    return base64.b64decode(b64), f"gemini:{model_name}", ""
                        for pred in data.get("predictions") or []:
                            b64 = pred.get("bytesBase64Encoded") or ""
                            if b64:
                                return base64.b64decode(b64), f"gemini:{model_name}", ""
                        errors.append(f"Gemini {model_name} 응답에 이미지 데이터가 비어 있습니다.")
                        break
                    if r.status_code == 400 and include_cfg and "imageConfig" in r.text:
                        continue
                    errors.append(f"Gemini {model_name} 오류 (HTTP {r.status_code}: {r.text[:140]})")
                    break
                except Exception as exc:
                    logger.warning("Gemini %s image generation error: %s", model_name, exc)
                    errors.append(f"Gemini {model_name} 요청 실패: {exc}")
                    break

    # 2) OpenAI gpt-image-1 fallback
    oa_key = (ai_cfg.get_api_key("openai") or os.environ.get("OPENAI_API_KEY") or "").strip()
    if oa_key:
        try:
            async with httpx.AsyncClient(timeout=45) as client:
                r = await client.post(
                    "https://api.openai.com/v1/images/generations",
                    headers={"Authorization": f"Bearer {oa_key}", "Content-Type": "application/json"},
                    json={"model": "gpt-image-1", "prompt": prompt, "size": oa_size, "n": 1},
                )
            if r.status_code == 200:
                b64 = ((r.json().get("data") or [{}])[0]).get("b64_json") or ""
                if b64:
                    return base64.b64decode(b64), "openai:gpt-image-1", ""
                errors.append("OpenAI 응답에 이미지 데이터가 비어 있습니다.")
            else:
                errors.append(f"OpenAI 이미지 생성 오류 (HTTP {r.status_code}: {r.text[:140]})")
        except Exception as exc:
            logger.warning("OpenAI image generation error: %s", exc)
            errors.append(f"OpenAI 요청 실패: {exc}")

    return None, "offline_editorial", "; ".join(errors)


async def _try_generate_ai_background(db: Database, prompt: str, preset: dict[str, Any]) -> tuple[bytes | None, str]:
    raw, eng, _err = await _try_generate_ai_background_ex(db, prompt, preset)
    return raw, eng


async def generate_visual_asset(
    db: Database,
    store: LectureStore,
    plan: dict[str, Any],
    preset_id: str = "cover_banner",
    style_id: str = "swiss_line",
    custom_title: str = "",
    custom_subtitle: str = "",
    custom_body: str = "",
    custom_prompt: str = "",
    use_ai: bool = True,
) -> dict[str, Any]:
    preset = PRESET_BY_ID.get(preset_id, VISUAL_PRESETS[0])
    style = STYLE_BY_ID.get(style_id, VISUAL_STYLES[0])
    info = _extract_plan_highlights(plan)
    mood = _infer_content_mood(
        custom_title or info["title"],
        custom_subtitle or info["subtitle"],
        custom_body or info["quote"],
        info["doc_title"],
    )
    aid = f"img_{uuid.uuid4().hex[:10]}"
    file_name = f"{aid}.png"
    out_png = get_plan_assets_dir(plan["id"]) / file_name

    bg_data_uri = ""
    engine = "offline_editorial"
    ai_error = ""
    if use_ai:
        art_prompt = (
            f"{style['prompt_hint']}. Atmosphere: {mood['prompt_atmosphere']}. "
            f"Subject inspired by: {custom_prompt.strip() or info['title']}. "
            "Absolutely zero text, letters, numbers, watermarks, or logos in the image."
        )
        raw_bg, eng, ai_error = await _try_generate_ai_background_ex(db, art_prompt, preset)
        if raw_bg:
            bg_data_uri = f"data:image/png;base64,{base64.b64encode(raw_bg).decode('ascii')}"
            engine = eng

    html_str = _build_visual_html(
        preset=preset,
        style=style,
        info=info,
        custom_title=custom_title,
        custom_subtitle=custom_subtitle,
        custom_body=custom_body,
        bg_data_uri=bg_data_uri,
        mood=mood,
    )
    ok = await asyncio.to_thread(_render_html_to_png, html_str, out_png, preset["width"], preset["height"])
    if not ok:
        await asyncio.to_thread(
            _render_pillow_fallback_png,
            out_png,
            preset,
            style,
            custom_title or info["title"],
            custom_subtitle or info["subtitle"] or info["doc_title"],
            mood,
        )
        engine = f"{engine}+pillow"

    size_bytes = out_png.stat().st_size if out_png.exists() else 0
    asset: dict[str, Any] = {
        "id": aid,
        "kind": "generated",
        "preset_id": preset["id"],
        "preset_label": preset["label"],
        "style_id": style["id"],
        "style_label": style["label"],
        "mood_id": mood["id"],
        "mood_label": mood["label"],
        "ratio": preset["ratio"],
        "width": preset["width"],
        "height": preset["height"],
        "title": (custom_title or info["title"])[:80],
        "file_name": file_name,
        "mime_type": "image/png",
        "size_bytes": size_bytes,
        "engine": engine,
        "url": f"/api/lecture/plans/{plan['id']}/assets/{aid}/file",
        "created_at": _now_iso(),
    }
    if ai_error:
        asset["ai_error"] = ai_error
        asset["status_message"] = f"AI 배경 생성 실패로 기본 에디토리얼 디자인으로 대체했습니다 ({ai_error})."
    assets = list(plan.get("visual_assets") or [])
    assets.insert(0, asset)
    store.update_plan(
        plan["id"],
        {"visual_assets": _trim_assets_preserving_referenced(assets, plan.get("blocks") or [], plan.get("infographic"), 40)},
    )
    return asset


def _trim_assets_preserving_referenced(
    assets: list[dict[str, Any]],
    blocks: list[dict[str, Any]],
    infographic: dict[str, Any] | None = None,
    cap: int = 40,
) -> list[dict[str, Any]]:
    """Keep newest `cap` assets PLUS any older asset still referenced by a block or infographic."""
    referenced: set[str] = set()
    for b in blocks:
        if isinstance(b, dict):
            aid = str(b.get("image_asset_id") or "").strip()
            if aid:
                referenced.add(aid)
    if isinstance(infographic, dict):
        iaid = str(infographic.get("illustration_asset_id") or "").strip()
        if iaid:
            referenced.add(iaid)
    kept: list[dict[str, Any]] = []
    seen: set[str] = set()
    for idx, a in enumerate(assets):
        aid = str(a.get("id") or "")
        if aid and aid in seen:
            continue
        if idx < cap or (aid and aid in referenced):
            kept.append(a)
            if aid:
                seen.add(aid)
    return kept


BLOCK_PRESET_MAP: dict[str, str] = {
    "thesis": "diagram_visual",
    "quote": "key_quote_card",
    "scripture": "scripture_card",
    "discussion": "weekly_challenge",
    "illustration": "key_quote_card",
    "application": "weekly_challenge",
    "opening": "cover_banner",
    "hook": "cover_banner",
    "meditation": "scripture_card",
    "closing": "weekly_challenge",
}


async def batch_generate_block_visuals(
    db: Database,
    store: LectureStore,
    plan: dict[str, Any],
    style_id: str = "swiss_line",
    use_ai: bool = True,
    max_blocks: int = 5,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Generate tailored visual assets for up to `max_blocks` key non-private blocks and attach them cleanly."""
    limit = max(1, min(8, int(max_blocks or 5)))
    blocks = normalize_blocks(plan.get("blocks") or [])
    eligible_indices: list[int] = []
    for idx, b in enumerate(blocks):
        if b.get("type") == "private_note" or b.get("private"):
            continue
        if not overwrite and str(b.get("image_asset_id") or "").strip():
            continue
        eligible_indices.append(idx)
        if len(eligible_indices) >= limit:
            break

    current_assets = list(plan.get("visual_assets") or [])
    created_assets: list[dict[str, Any]] = []
    attached_block_ids: list[str] = []

    sem = asyncio.Semaphore(3)

    async def _gen_one(idx: int) -> tuple[int, dict[str, Any] | None]:
        blk = blocks[idx]
        preset_id = BLOCK_PRESET_MAP.get(str(blk.get("type") or ""), "diagram_visual")
        blk_title = str(blk.get("title") or plan.get("title") or "").strip()[:100]
        blk_sub = BLOCK_TYPE_LABELS.get(str(blk.get("type") or ""), "")
        blk_body = str(blk.get("quote") or blk.get("body") or "").strip()[:320]
        async with sem:
            try:
                asset = await generate_visual_asset(
                    db=db,
                    store=store,
                    plan=plan,
                    preset_id=preset_id,
                    style_id=style_id,
                    custom_title=blk_title,
                    custom_subtitle=blk_sub,
                    custom_body=blk_body,
                    custom_prompt="",
                    use_ai=use_ai,
                )
                return idx, asset
            except Exception:
                return idx, None

    results = await asyncio.gather(*(_gen_one(idx) for idx in eligible_indices))
    for idx, asset in results:
        if not asset:
            continue
        blk = blocks[idx]
        current_assets.insert(0, asset)
        created_assets.append(asset)
        blk["image_asset_id"] = asset["id"]
        blk["image_url"] = asset["url"]
        blk["image_caption"] = asset["title"]
        attached_block_ids.append(str(blk.get("id") or ""))

    final_assets = _trim_assets_preserving_referenced(current_assets, blocks, plan.get("infographic"), 40)
    refreshed = store.update_plan(plan["id"], {"blocks": blocks, "visual_assets": final_assets}) or {
        **plan,
        "blocks": blocks,
        "visual_assets": final_assets,
    }
    return {
        "created_count": len(created_assets),
        "attached_block_ids": attached_block_ids,
        "assets": final_assets,
        "plan": refreshed,
    }


def save_uploaded_visual_asset(
    store: LectureStore,
    plan: dict[str, Any],
    data: bytes,
    orig_filename: str,
    caption: str = "",
) -> dict[str, Any]:
    if not data:
        raise ValueError("빈 파일은 업로드할 수 없습니다.")
    if len(data) > MAX_UPLOAD_IMAGE_BYTES:
        raise ValueError("이미지 파일은 최대 15MB까지 업로드할 수 있습니다.")
    detected = _detect_image_format(data)
    if not detected:
        raise ValueError("PNG, JPEG, WEBP 형식의 이미지 파일만 업로드할 수 있습니다.")
    ext, mime = detected
    aid = f"img_{uuid.uuid4().hex[:10]}"
    file_name = f"{aid}{ext}"
    out_path = get_plan_assets_dir(plan["id"]) / file_name

    # Re-save safely through Pillow with EXIF orientation normalization
    with Image.open(io.BytesIO(data)) as im:
        im = ImageOps.exif_transpose(im)
        if getattr(im, "is_animated", False):
            im.seek(0)
        w, h = im.size
        if w > 2400 or h > 2400:
            im.thumbnail((2400, 2400), Image.Resampling.LANCZOS)
            w, h = im.size
        if ext == ".jpg":
            im.convert("RGB").save(str(out_path), format="JPEG", quality=88, optimize=True)
        elif ext == ".webp":
            im.save(str(out_path), format="WEBP", quality=88)
        else:
            im.save(str(out_path), format="PNG", optimize=True)

    asset = {
        "id": aid,
        "kind": "uploaded",
        "preset_id": "upload",
        "preset_label": "직접 업로드",
        "style_id": "custom",
        "style_label": Path(orig_filename or file_name).suffix.lstrip(".").upper(),
        "ratio": f"{w}×{h}",
        "width": w,
        "height": h,
        "title": (caption.strip() or Path(orig_filename or "업로드 이미지").stem)[:80],
        "file_name": file_name,
        "mime_type": mime,
        "size_bytes": out_path.stat().st_size,
        "engine": "upload",
        "url": f"/api/lecture/plans/{plan['id']}/assets/{aid}/file",
        "created_at": _now_iso(),
    }
    assets = list(plan.get("visual_assets") or [])
    assets.insert(0, asset)
    store.update_plan(
        plan["id"],
        {"visual_assets": _trim_assets_preserving_referenced(assets, plan.get("blocks") or [], plan.get("infographic"), 40)},
    )
    return asset


def delete_visual_asset(store: LectureStore, plan: dict[str, Any], asset_id: str) -> bool:
    assets = list(plan.get("visual_assets") or [])
    target = next((a for a in assets if str(a.get("id")) == asset_id), None)
    if not target:
        return False
    fp = resolve_asset_file(plan["id"], target)
    if fp is not None:
        fp.unlink(missing_ok=True)
    new_assets = [a for a in assets if str(a.get("id")) != asset_id]
    # Also detach from any block referencing this asset
    new_blocks = []
    for b in normalize_blocks(plan.get("blocks") or []):
        if str(b.get("image_asset_id") or "") == asset_id:
            b.pop("image_asset_id", None)
            b.pop("image_url", None)
            b.pop("image_caption", None)
        new_blocks.append(b)
    store.update_plan(plan["id"], {"visual_assets": new_assets, "blocks": new_blocks})
    return True


async def generate_creative_addon(
    db: Database,
    store: LectureStore,
    plan: dict[str, Any],
    addon_id: str,
    use_ai: bool = True,
) -> dict[str, Any]:
    """Generate and append a grounded creative lecture block (quiz, FAQ, icebreaker, 3-min script)."""
    addon = next((a for a in CREATIVE_ADDONS if a["id"] == addon_id), None)
    if not addon:
        raise ValueError("지원하지 않는 강의 확장 콘텐츠 유형입니다.")

    pub_blocks = [
        b for b in normalize_blocks(plan.get("blocks") or [])
        if b.get("type") != "private_note" and not b.get("private")
    ]
    context_text = "\n\n".join(
        f"[{BLOCK_TYPE_LABELS.get(b['type'], b['type'])}] {b.get('title', '')}\n{b.get('quote', '')}\n{b.get('body', '')}"
        for b in pub_blocks[:8]
    )[:9000]
    info = _extract_plan_highlights(plan)

    new_title = addon["label"]
    new_body = ""
    btype = "discussion"
    mins = 5
    engine = "offline"

    if addon_id == "quiz_pack":
        btype, mins = "discussion", 7
    elif addon_id == "faq_prep":
        btype, mins = "thesis", 6
    elif addon_id == "icebreaker_pack":
        btype, mins = "illustration", 5
    elif addon_id == "speech_3min":
        btype, mins = "application", 3

    if use_ai:
        from core.lecture_studio import run_ai_json_task
        spec_map = {
            "quiz_pack": "강의 핵심 내용을 점검하는 5문항 복습 퀴즈(각 문항 뒤에 간단한 정답과 쪽수 근거 포함)",
            "faq_prep": "청중이 자주 묻거나 오해하기 쉬운 질문 4가지와 원문 근거에 기반한 명쾌한 답변",
            "icebreaker_pack": "강의 도입 5분에 바로 쓸 수 있는 아이스브레이킹 질문·활동 3가지 (진행 팁 1줄 포함)",
            "speech_3min": "오프닝·홍보 영상·마무리 정리에 그대로 읽을 수 있는 3분 구어체 핵심 요약 대본",
        }
        prompt = f"""당신은 한국 교회 최고 수준의 강의 기획 편집자입니다.
아래 강의안 원문 근거만을 활용해 '{spec_map[addon_id]}'을 작성해 순수 JSON으로 반환하세요.
{ANTI_AI_STYLE_CHARTER}
[강의 제목] {info['title']} ({info['doc_title']} {info['pages']})
[강의 본문 근거]
{context_text}
[출력 JSON]
{{"title": "블록 제목", "body": "바로 사용할 수 있는 완성형 텍스트 (줄바꿈 포함)"}}"""
        obj, eng = await run_ai_json_task(db, prompt, timeout_sec=75)
        if obj and obj.get("body"):
            new_title = str(obj.get("title") or new_title).strip()
            new_body = polish_korean_prose(str(obj["body"]), kind="lecture")
            engine = eng

    if not new_body:
        # Honest grounded offline synthesis built directly from the plan's actual blocks
        titles = [b.get("title") or "핵심" for b in pub_blocks if b.get("title")][:5] or [info["title"]]
        if addon_id == "quiz_pack":
            lines = [
                f"Q1. 오늘 강의 '{info['title']}'의 핵심 범위는?  → 정답: {info['doc_title']} {info['pages']}",
                f"Q2. 오늘 다룬 첫 번째 핵심 주제는 무엇입니까?  → 정답: {titles[0]}",
            ]
            if len(titles) > 1:
                lines.append(f"Q3. 이어서 다룬 핵심 전환 주제는 무엇입니까?  → 정답: {titles[1]}")
            lines.append(f"Q{len(lines)+1}. 저자가 이 단원에서 강조하는 핵심 문장을 한 줄로 적어 보세요.  → 참고: {info['quote'][:60] or info['title']}")
            lines.append(f"Q{len(lines)+1}. 이번 주 삶에서 실천할 결단 1가지를 선택하세요.  → 정답: 자유 응답")
            new_body = "\n".join(lines)
        elif addon_id == "faq_prep":
            new_body = (
                f"Q1. '{info['title']}' 내용을 당장 실천하기 어려운 이유는 무엇일까요?\n"
                f"→ 원문({info['pages']})은 완벽한 실행보다 작은 순종부터 시작할 것을 권합니다.\n\n"
                f"Q2. 이전 단원과 이번 주제는 어떻게 이어지나요?\n"
                f"→ {', '.join(titles[:3])}의 흐름으로 핵심 원리가 확장됩니다.\n\n"
                "Q3. 소그룹에서 의견이 엇갈릴 때는 어떻게 정리할까요?\n"
                f"→ 개인 경험보다 저자 원문({info['doc_title']} {info['pages']})과 성경 본문으로 다시 돌아가 확인합니다."
            )
        elif addon_id == "icebreaker_pack":
            new_body = (
                f"1) 키워드 고르기 (2분): '{', '.join(titles[:3])}' 중 요즘 가장 마음에 걸리는 단어 하나를 고르고 30초씩 나눕니다.\n"
                "2) 1~10점 체감 온도 (2분): 오늘 주제에 대한 나의 현재 실행 점수를 손가락으로 보여주고 이유를 짧게 말합니다.\n"
                "3) 한 줄 기대 나눔 (1분): 오늘 강의에서 꼭 확인하고 싶은 질문 1가지를 각자 메모합니다.\n"
                "진행 팁: 강사가 먼저 솔직한 짧은 경험을 나누면 소그룹이 빠르게 열립니다."
            )
        else:
            new_body = (
                f"안녕하세요. 오늘 함께 나눈 '{info['title']}'을 3분으로 정리해 드립니다.\n\n"
                f"첫째, 이 단원({info['doc_title']} {info['pages']})의 출발점은 '{titles[0]}'입니다. "
                f"{info['quote'][:90] or '원문이 강조하는 본질을 다시 붙드는 것이 핵심입니다.'}\n\n"
                + (f"둘째, 이어서 '{titles[1]}'을 통해 우리의 관점과 태도를 점검했습니다.\n\n" if len(titles) > 1 else "")
                + f"마지막으로 이번 주 한 주간 '{info['missions'][0]}'을 꼭 실천해 보시기 바랍니다. 다음 주 나눔 시간에 함께 은혜를 나누겠습니다."
            )

    new_block = {
        "id": f"blk_{uuid.uuid4().hex[:10]}",
        "type": btype,
        "order": len(plan.get("blocks") or []),
        "title": new_title,
        "body": new_body,
        "quote": "",
        "minutes": mins,
        "citations": [],
        "origin": "ai_draft",
        "locked_by_human": False,
        "private": False,
    }
    updated_blocks = normalize_blocks([*(plan.get("blocks") or []), new_block])
    updated_plan = store.update_plan(plan["id"], {"blocks": updated_blocks, "bump_version": False})
    return {"block": updated_blocks[-1], "plan": updated_plan, "engine": engine}
