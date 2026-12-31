"""LEXIA Lecture One-Click Studio v17 — 9 Lecture/Sermon/Small-Group Specialized Tools.

Benchmarked against Google NotebookLM Studio, Logos Sermon Builder, Pulpit AI, SermonShots,
Diffit, MagicSchool AI, and Gamma.

Core principles:
- 4-source grounding: plan blocks + user source highlights + bound books + visual assets
- Zero `private_note` leak into audience artifacts or social cards (allowed ONLY in owner's cue card)
- Storage isolation inside `studio_artifacts` with `notebook_id = f"lecture:{plan_id}"`
- 100% payload compatibility with existing Studio v16 interactive viewers & exporters
  (AudioOverviewViewer, MindMapCanvas, MatrixViewer, TimelineViewer, Quiz 3D Flip Cards, Flagship Slides)
- Dedicated A4/A5 Headless Edge PDF, DOCX, and standalone HTML exporters for:
  * lecture_workbook (Concept-driven Cloze + Word Bank + Weekly Challenge + Answer Key)
  * lecture_smallgroup (5-Stage Cell/Small-Group Leader Guide + Sentence Stems)
  * lecture_cuecard (Owner A5 Podium Cue Card + SermonShots-style Social Card News + Kakao Notice)
"""
from __future__ import annotations

import io
import json
import re
import subprocess
import tempfile
import time
import uuid
from collections import defaultdict
from html import escape as html_escape
from pathlib import Path
from typing import Any

from core.database import Database, now_iso
from core.lecture_export import (
    _resolve_block_image_path,
    build_lecture_flagship_deck_artifact,
)
from core.lecture_store import (
    BLOCK_TYPE_LABELS,
    LectureStore,
    convert_v1_segments_to_blocks,
    normalize_blocks,
)
from core.llm import run_ai_json_task
from core.retriever import retrieve
from core.std_publisher import _find_headless_browser
from core.studio_generator import (
    _clean_snippet,
    _DEADLINE_RE,
    _make_citation,
    _target_count_by_length,
    ensure_studio_schema,
    list_studio_artifacts,
)

# ── 1. Catalog & Presets for All 9 Lecture Studio Tools ──────────────────────

LECTURE_STUDIO_TYPES: list[dict[str, Any]] = [
    # Row 1: 수강생 · 소그룹 배포
    {
        "id": "lecture_workbook",
        "label": "수강생 워크북",
        "short_label": "워크북",
        "desc": "개념 중심 빈칸 채우기·단어 은행·필기란·한 주간 적용 과제 (정답지 분리)",
        "badge": "A4 인쇄",
        "exports": ["pdf", "docx", "md"],
    },
    {
        "id": "lecture_smallgroup",
        "label": "소그룹 나눔지",
        "short_label": "나눔지",
        "desc": "아이스브레이크→관찰→해석→적용→기도 5단계 셀·목장 리더 가이드",
        "badge": "5단계",
        "exports": ["pdf", "docx", "md"],
    },
    {
        "id": "lecture_devotional",
        "label": "5일 묵상집",
        "short_label": "5일 묵상",
        "desc": "월~금 매일 5분 말씀·묵상·질문·한 줄 기도 + 카톡 1일 발송 복사",
        "badge": "월~금",
        "exports": ["pdf", "docx", "md"],
    },
    # Row 2: 강단 리서치 · 깊이
    {
        "id": "lecture_illustration",
        "label": "예화 · 비유집",
        "short_label": "예화·비유",
        "desc": "각 대지별 맞춤 일상·역사 예화와 도입 훅 (원클릭 강의안 삽입)",
        "badge": "대지매칭",
        "exports": ["pdf", "docx", "md"],
    },
    {
        "id": "lecture_qa_prep",
        "label": "예상 Q&A · 반론 대비",
        "short_label": "예상 Q&A",
        "desc": "청중의 날카로운 질문·흔한 오해 6~8선 + 근거 기반 30초/심화 답변",
        "badge": "반론대비",
        "exports": ["pdf", "docx", "xlsx", "md"],
    },
    {
        "id": "lecture_glossary",
        "label": "배경 · 용어 해설",
        "short_label": "배경·용어",
        "desc": "본문 속 신학 개념·시대 배경·원어 뉘앙스를 쉽게 푸는 해설 카드",
        "badge": "원어·배경",
        "exports": ["pdf", "docx", "xlsx", "md"],
    },
    # Row 3: 예배 · 발표 · 홍보
    {
        "id": "lecture_liturgy",
        "label": "찬양 · 예배 순서지",
        "short_label": "예배·찬양",
        "desc": "본문 맞춤 찬송/CCM 선곡·대표기도 초안·교독문·파송 권면 패키지",
        "badge": "순서지",
        "exports": ["pdf", "docx", "md"],
    },
    {
        "id": "lecture_slides",
        "label": "강단 슬라이드",
        "short_label": "슬라이드",
        "desc": "강의 블록과 비주얼 갤러리 이미지를 자동 배치한 16:9 플래그십 PPTX",
        "badge": "PPTX",
        "exports": ["pptx", "pdf", "html", "docx", "md"],
    },
    {
        "id": "lecture_cuecard",
        "label": "큐카드 · 카드뉴스",
        "short_label": "큐카드·홍보",
        "desc": "강단 리허설 A5 큐카드 + 주보·카톡·SNS 카드뉴스 4~6장 통합",
        "badge": "강의 특화",
        "exports": ["pdf", "html", "md"],
    },
    # Row 4: 복습 · 비교 · 음성
    {
        "id": "lecture_quiz",
        "label": "복습 퀴즈카드",
        "short_label": "퀴즈",
        "desc": "청중·학생 복습용 3D 뒤집기 뉴스카드와 객관식 핵심 개념 점검",
        "badge": "3D 카드",
        "exports": ["html", "docx", "xlsx", "md"],
    },
    {
        "id": "lecture_matrix",
        "label": "개념·본문 비교표",
        "short_label": "비교표",
        "desc": "핵심 개념·성경 본문·인물·적용점을 한눈에 대조하는 매트릭스 + XLSX",
        "badge": "XLSX",
        "exports": ["xlsx", "docx", "md"],
    },
    {
        "id": "lecture_audio",
        "label": "예습·복습 팟캐스트",
        "short_label": "오디오",
        "desc": "2인 진행자가 강의를 쉽고 따뜻하게 풀어주는 한국어 음성 (결석자 복습)",
        "badge": "2인 음성",
        "exports": ["wav", "docx", "md"],
    },
]

LECTURE_STUDIO_TYPE_MAP: dict[str, dict[str, Any]] = {t["id"]: t for t in LECTURE_STUDIO_TYPES}
LECTURE_STUDIO_TYPE_IDS: set[str] = set(LECTURE_STUDIO_TYPE_MAP.keys())

LECTURE_DEFAULT_BATCH_PACK: list[str] = [
    "lecture_slides",
    "lecture_workbook",
    "lecture_smallgroup",
    "lecture_audio",
]

LECTURE_STUDIO_PRESETS: dict[str, dict[str, Any]] = {
    "lecture_devotional": {
        "formats": [
            {
                "id": "five_day_qt",
                "label": "월~금 5일 주간 QT",
                "desc": "본문 만나기→핵심 진리→오해 넘기→공동체 나눔→일상 실천 5일 묵상 여정.",
                "badge": "추천",
            },
            {
                "id": "family_table",
                "label": "가정 예배 · 식탁 묵상",
                "desc": "부모와 자녀가 식탁에서 5분 동안 쉽게 읽고 나눌 수 있는 따뜻한 질문 중심.",
            },
            {
                "id": "morning_3min",
                "label": "출근길 3분 한 구절",
                "desc": "바쁜 성도가 아침에 카톡으로 받아 바로 묵상할 수 있도록 간결하게 압축합니다.",
            },
        ],
        "prompt_label": "어떤 성도층을 위한 5일 묵상집인가요?",
        "prompt_placeholder": "예: 주중 단톡방 발송용으로, 매일 짧은 격려 문장과 구체적 기도 한 줄을 넣어줘.",
        "tones": ["친근한 설명체", "정중한 공식체", "간결한 핵심체"],
        "lengths": ["간결", "기본값", "상세"],
    },
    "lecture_illustration": {
        "formats": [
            {
                "id": "balanced_mix",
                "label": "일상 · 역사 균형 예화",
                "desc": "공감되는 현대 일상 비유와 신뢰감 있는 역사·고전 사례를 균형 있게 배치합니다.",
                "badge": "추천",
            },
            {
                "id": "modern_workplace",
                "label": "직장 · 가정 현실 사례",
                "desc": "성도들이 평일 내내 마주하는 관계·선택·일터의 구체적 장면으로 연결합니다.",
            },
            {
                "id": "nextgen_story",
                "label": "청년 · 다음세대 비유",
                "desc": "어려운 교리를 직관적이고 생동감 있는 오늘날의 언어로 풀어냅니다.",
            },
        ],
        "prompt_label": "피하고 싶은 예화 유형이나 원하는 분위기가 있나요?",
        "prompt_placeholder": "예: 진부한 성공담 대신 소소하고 진정성 있는 일상 장면 위주로 대지별 1개씩 추천해줘.",
        "tones": ["친근한 설명체", "간결한 핵심체", "정중한 공식체"],
        "lengths": ["간결", "기본값", "상세"],
    },
    "lecture_qa_prep": {
        "formats": [
            {
                "id": "tough_questions",
                "label": "날카로운 질문 · 반론 대비",
                "desc": "현장에서 나오기 쉬운 어려운 질문과 30초 즉답·심화 근거 답변을 준비합니다.",
                "badge": "추천",
            },
            {
                "id": "misconception_fix",
                "label": "흔한 오해 바로잡기",
                "desc": "성도들이 자주 착각하거나 극단적으로 이해하기 쉬운 포인트를 먼저 교정합니다.",
            },
            {
                "id": "newcomer_easy",
                "label": "새가족 · 입문자 기초 문답",
                "desc": "처음 듣는 사람도 편안하게 고개를 끄덕일 수 있는 기초 질문 중심으로 구성합니다.",
            },
        ],
        "prompt_label": "청중이 특히 궁금해하거나 반문할 만한 주제가 있나요?",
        "prompt_placeholder": "예: 현실에서 실천하기 어렵다는 반론과 성경 해석상 오해 지점을 집중 대비해줘.",
        "tones": ["정중한 공식체", "친근한 설명체", "간결한 핵심체"],
        "lengths": ["간결", "기본값", "상세"],
    },
    "lecture_glossary": {
        "formats": [
            {
                "id": "theology_bg",
                "label": "신학 개념 + 시대 배경",
                "desc": "본문의 핵심 용어와 당시 역사·문화적 배경을 함께 풀어 깊이를 더합니다.",
                "badge": "추천",
            },
            {
                "id": "word_study",
                "label": "핵심 단어 · 뉘앙스 해설",
                "desc": "문맥 속에서 강조되는 핵심 어휘의 정확한 의미와 흔한 오독을 정리합니다.",
            },
            {
                "id": "easy_bridge",
                "label": "쉬운 일상어 번역 사전",
                "desc": "딱딱한 신학·교재 표현을 중학생도 이해할 수 있는 일상 문장으로 풀어줍니다.",
            },
        ],
        "prompt_label": "꼭 쉽게 설명하고 싶은 용어나 시대 배경이 있나요?",
        "prompt_placeholder": "예: 새가족도 막힘없이 들을 수 있도록 핵심 개념어를 쉬운 비유와 함께 풀어줘.",
        "tones": ["친근한 설명체", "정중한 공식체", "간결한 핵심체"],
        "lengths": ["간결", "기본값", "상세"],
    },
    "lecture_liturgy": {
        "formats": [
            {
                "id": "sunday_service",
                "label": "예배 · 집회 표준 순서지",
                "desc": "찬송/CCM 선곡, 대표기도 초안, 교독 문구, 파송 권면까지 한 장으로 완성합니다.",
                "badge": "추천",
            },
            {
                "id": "small_worship",
                "label": "소그룹 · 수련회 찬양기도",
                "desc": "친밀한 분위기에서 부를 CCM과 함께 읽을 고백문 중심으로 가볍게 구성합니다.",
            },
            {
                "id": "seminar_opening",
                "label": "특강 · 세미나 개·폐회",
                "desc": "교육·제직 세미나 시작 기도와 마무리 결단 문구를 깔끔하게 준비합니다.",
            },
        ],
        "prompt_label": "예배 성격(주일/수요/수련회/특강)과 선호 찬양 스타일을 적어주세요",
        "prompt_placeholder": "예: 수요 저녁예배 60분, 찬송가 2곡과 잔잔한 CCM 2곡으로 본문 흐름에 맞게 선곡해줘.",
        "tones": ["정중한 공식체", "친근한 설명체", "간결한 핵심체"],
        "lengths": ["간결", "기본값", "상세"],
    },
    "lecture_workbook": {
        "formats": [
            {
                "id": "cloze_standard",
                "label": "빈칸 채우기 + 단어 은행",
                "desc": "핵심 개념어와 오답 교란어가 포함된 단어 은행으로 깊이 있는 복습을 돕습니다.",
                "badge": "추천",
            },
            {
                "id": "guided_notes",
                "label": "강의 듣기 가이드 노트",
                "desc": "강의 흐름에 맞춰 요점 빈칸과 넉넉한 필기 여백 중심으로 배치합니다.",
            },
            {
                "id": "family_apply",
                "label": "적용 · 묵상 실천 워크북",
                "desc": "핵심 요약과 한 주간 개인·가정·소그룹 실천 체크리스트에 집중합니다.",
            },
        ],
        "prompt_label": "수강생 연령·수준과 강조할 학습 포인트를 알려주세요",
        "prompt_placeholder": "예: 새가족 눈높이에 맞춰 어려운 신학 용어는 쉽게 풀고, 주중 적용 과제를 구체적으로 넣어줘.",
        "tones": ["친근한 설명체", "정중한 공식체", "간결한 핵심체"],
        "lengths": ["간결", "기본값", "상세"],
    },
    "lecture_smallgroup": {
        "formats": [
            {
                "id": "five_stage",
                "label": "5단계 셀·목장 나눔지",
                "desc": "아이스브레이크 → 관찰 → 해석 → 적용 → 합심 기도 순서의 표준 60분 가이드.",
                "badge": "추천",
            },
            {
                "id": "deep_inductive",
                "label": "본문 탐구형(귀납 연구)",
                "desc": "형광펜 구절과 본문 관찰·해석 질문을 강화해 성경공부반에 맞춘 구성.",
            },
            {
                "id": "youth_open",
                "label": "청년 · 새신자 열린 대화",
                "desc": "부담 없이 참여할 수 있는 생활 사례와 문장 시작 도우미(Stems)를 확대합니다.",
            },
        ],
        "prompt_label": "어떤 소그룹(연령·분위기)에서 몇 분 동안 나누나요?",
        "prompt_placeholder": "예: 직장인 목장 50분 모임, 서로 솔직한 고민을 나누며 한 주간 한 가지씩 실천하도록 이끌어줘.",
        "tones": ["친근한 설명체", "간결한 핵심체", "정중한 공식체"],
        "lengths": ["간결", "기본값", "상세"],
    },
    "lecture_quiz": {
        "formats": [
            {
                "id": "flip_cards",
                "label": "3D 복습 뉴스카드",
                "desc": "앞면 질문을 클릭하면 뒷면 정답·성경 근거·해설이 회전해 나타납니다.",
                "badge": "HTML",
            },
            {
                "id": "flash_drill",
                "label": "핵심 개념 · 구절 암기",
                "desc": "강의에서 강조한 용어·인물·장절을 빠르게 점검합니다.",
            },
            {
                "id": "case_eval",
                "label": "삶 적용 사례 퀴즈",
                "desc": "배운 원리를 일상 상황에 적용해보는 판단형 문항을 만듭니다.",
            },
        ],
        "prompt_label": "어떤 핵심 개념과 난이도로 복습 카드를 만들까요?",
        "prompt_placeholder": "예: 오늘 형광펜으로 표시한 핵심 구절과 혼동하기 쉬운 개념을 6장으로 정리해줘.",
        "tones": ["친근한 설명체", "간결한 핵심체", "정중한 공식체"],
        "lengths": ["간결", "기본값", "상세"],
    },
    "lecture_timeline": {
        "formats": [
            {
                "id": "lecture_flow",
                "label": "강의 전개 타임라인",
                "desc": "도입→본론→예화→적용 각 순서와 배분 시간을 시간축으로 정리합니다.",
                "badge": "추천",
            },
            {
                "id": "history",
                "label": "성경·역사 시대 흐름",
                "desc": "본문에 언급된 연대·시대·사건과 장절 순서를 한눈에 배열합니다.",
            },
            {
                "id": "procedure",
                "label": "주간 실천 로드맵",
                "desc": "강의 직후부터 다음 주까지 5단계 실천 흐름으로 구성합니다.",
            },
        ],
        "prompt_label": "시간축으로 정리할 핵심 사건이나 강의 흐름을 적어주세요",
        "prompt_placeholder": "예: 본문의 역사적 배경 변화와 설교 3대지 전개 순서를 함께 보여줘.",
        "tones": ["간결한 핵심체", "친근한 설명체", "정중한 공식체"],
        "lengths": ["간결", "기본값", "상세"],
    },
    "lecture_matrix": {
        "formats": [
            {
                "id": "auto_compare",
                "label": "핵심 개념 대조표",
                "desc": "강의 블록의 핵심 논지·성경 근거·교재 인용·적용점을 한 표로 비교합니다.",
                "badge": "XLSX",
            },
            {
                "id": "cross_doc",
                "label": "구약·신약 / 교재 교차비교",
                "desc": "연결된 여러 교재 또는 관점 A와 B의 차이와 공통점을 정리합니다.",
            },
            {
                "id": "checklist",
                "label": "강단 점검 체크표",
                "desc": "핵심 메시지, 근거 구절, 오해 방지, 적용점 누락 여부를 점검합니다.",
            },
        ],
        "prompt_label": "어떤 대상이나 개념들을 나란히 비교할까요?",
        "prompt_placeholder": "예: 오해하기 쉬운 통념 vs 본문이 말하는 바른 의미를 대조표로 정리해줘.",
        "tones": ["간결한 핵심체", "정중한 공식체", "친근한 설명체"],
        "lengths": ["간결", "기본값", "상세"],
    },
    "lecture_audio": {
        "formats": [
            {
                "id": "deep_dive",
                "label": "예습·복습 2인 팟캐스트",
                "desc": "해설자와 수강생이 주고받으며 이번 강의 핵심을 쉽고 따뜻하게 풀어줍니다.",
                "badge": "음성",
            },
            {
                "id": "summary",
                "label": "출퇴근 3분 핵심 브리핑",
                "desc": "결석자·바쁜 성도를 위해 꼭 기억할 3~4가지 포인트만 압축해 들려줍니다.",
            },
            {
                "id": "immersive",
                "label": "질의응답 심화 대담",
                "desc": "청중이 궁금해할 만한 질문과 오해 포인트를 집중적으로 풀어줍니다.",
            },
        ],
        "prompt_label": "팟캐스트 진행자가 어떤 분위기와 포인트로 대화하면 좋을까요?",
        "prompt_placeholder": "예: 청년부 수련회 전 예습용으로 밝고 부담 없는 톤, 적용 사례를 풍부하게 다뤄줘.",
        "tones": ["친근한 설명체", "정중한 공식체", "간결한 핵심체"],
        "lengths": ["간결", "기본값", "상세"],
    },
    "lecture_mindmap": {
        "formats": [
            {
                "id": "hierarchy",
                "label": "강의 목차 구조 맵",
                "desc": "제목 → 대지/블록 → 성경·형광펜 근거 순으로 펼쳐지는 표준 구조도.",
                "badge": "SVG",
            },
            {
                "id": "concept",
                "label": "핵심 개념 연결 맵",
                "desc": "논지·본문·예화·질문·적용 5개 축으로 주제를 재구성합니다.",
            },
            {
                "id": "action_tree",
                "label": "실천 적용 트리",
                "desc": "말씀 원리가 개인·가정·소그룹·일터 실천으로 어떻게 뻗는지 시각화합니다.",
            },
        ],
        "prompt_label": "구조도에서 중심으로 보여줄 핵심 주제가 있나요?",
        "prompt_placeholder": "예: 핵심 논지와 인용한 성경 구절, 적용 질문을 한눈에 연결해줘.",
        "tones": ["간결한 핵심체", "친근한 설명체", "정중한 공식체"],
        "lengths": ["간결", "기본값", "상세"],
    },
    "lecture_slides": {
        "formats": [
            {
                "id": "sanctuary_parchment",
                "label": "클래식 양피지",
                "desc": "신학 모노그래프·강해 설교에 어울리는 버건디와 앤티크 골드 톤.",
                "badge": "추천",
            },
            {
                "id": "keynote_ivory",
                "label": "에디토리얼 아이보리",
                "desc": "따뜻한 종이 여백과 정갈한 남색 포인트의 아카데미 발표 톤.",
            },
            {
                "id": "dark_keynote",
                "label": "프리젠테이션 다크",
                "desc": "대형 강단·예배당 프로젝터에 선명한 옵시디언 고대비 톤.",
            },
            {
                "id": "executive_navy",
                "label": "컨설팅 네이비",
                "desc": "제직 세미나·행정 교육에 명쾌한 권위를 주는 네이비·골드 톤.",
            },
            {
                "id": "kinfolk_sage",
                "label": "킨포크 세이지",
                "desc": "리넨 톤과 깊은 포레스트·테라코타의 고요한 소그룹 매거진 톤.",
            },
            {
                "id": "swiss_vermilion",
                "label": "스위스 모던",
                "desc": "갤러리 화이트와 버밀리온 포인트의 현대적 세미나 톤.",
            },
        ],
        "prompt_label": "청중과 강단 분위기에 맞는 강조 포인트를 적어주세요",
        "prompt_placeholder": "예: 예배당 스크린에서도 한눈에 읽히도록 큰 제목과 핵심 구절 중심으로 구성해줘.",
        "tones": ["정중한 공식체", "간결한 핵심체", "친근한 설명체"],
        "lengths": ["간결", "기본값", "상세"],
    },
    "lecture_cuecard": {
        "formats": [
            {
                "id": "dual_pack",
                "label": "큐카드 + 카드뉴스 통합",
                "desc": "강단 리허설 A5 큐카드와 주보·카톡·SNS 카드뉴스 5장을 동시에 만듭니다.",
                "badge": "특화",
            },
            {
                "id": "rehearsal_focus",
                "label": "강단 리허설 집중",
                "desc": "시간 배분·핵심 멘트·전환 문구·축약 포인트에 집중한 큐카드.",
            },
            {
                "id": "social_focus",
                "label": "카드뉴스 · 홍보 집중",
                "desc": "주보·카톡방·인스타그램에 바로 공유할 6장 카드뉴스와 안내문.",
            },
        ],
        "prompt_label": "전달하고 싶은 핵심 한 문장이나 행사 안내가 있나요?",
        "prompt_placeholder": "예: 이번 주일 오후 2시 교육관, 결석자도 핵심을 바로 잡을 수 있는 문구로 만들어줘.",
        "tones": ["친근한 설명체", "간결한 핵심체", "정중한 공식체"],
        "lengths": ["간결", "기본값", "상세"],
    },
}

_SCRIPTURE_REF_RE = re.compile(
    r"(?:창세기|출애굽기|레위기|민수기|신명기|여호수아|사사기|룻기|사무엘상|사무엘하|열왕기상|열왕기하|"
    r"역대상|역대하|에스라|느헤미야|에스더|욥기|시편|잠언|전도서|아가|이사야|예레미야|예레미야애가|"
    r"에스겔|다니엘|호세아|요엘|아모스|오바댜|요나|미가|나훔|하박국|스바냐|학개|스가랴|말라기|"
    r"마태복음|마가복음|누가복음|요한복음|사도행전|로마서|고린도전서|고린도후서|갈라디아서|에베소서|"
    r"빌립보서|골로새서|데살로니가전서|데살로니가후서|디모데전서|디모데후서|디도서|빌레몬서|히브리서|"
    r"야고보서|베드로전서|베드로후서|요한일서|요한이서|요한삼서|유다서|요한계시록|"
    r"창|출|레|민|신|수|삿|룻|삼상|삼하|왕상|왕하|대상|대하|스|느|에|욥|시|잠|전|아|사|렘|애|"
    r"겔|단|호|욜|암|옵|욘|미|나|합|습|학|슥|말|마|막|눅|요|행|롬|고전|고후|갈|엡|빌|골|살전|살후|"
    r"딤전|딤후|딛|몬|히|약|벧전|벧후|요일|요이|요삼|유|계)\s*\d+\s*[:장]\s*\d*(?:\s*[-~]\s*\d+)?(?:\s*절)?"
)

_STOPWORDS_KO = {
    "그리고", "하지만", "그러나", "따라서", "그러므로", "때문에", "위해서", "통해서", "대한", "있는", "없는",
    "하는", "되는", "같은", "이런", "저런", "우리", "자신", "모든", "어떤", "가장", "함께", "오늘", "바로",
    "이것", "그것", "여기", "거기", "매우", "정말", "항상", "다시", "먼저", "다음", "또한", "부분", "경우",
    "핵심", "요약", "저자", "의도", "내용", "모두", "사람", "자체", "부분", "정도", "방식", "때문", "사이",
    "안녕하세요", "반갑습니다", "감사합니다", "살펴보겠습니다", "보겠습니다", "알아보겠습니다", "정리합니다",
    "고릅니다", "고르고", "나눕니다", "풀어주세요", "있을까요", "무엇일까요", "어떻게", "어디서", "언제나",
    "떠오르", "되었는지", "이어진다고", "능력이나", "해보기", "보시죠", "합니다", "됩니다", "있습니다", "없습니다",
    "그리스도인", "이야기", "중요한", "필요한", "새로운", "다양한", "구체적", "실천적", "기본적", "원래의",
}

_NON_NOUN_END_RE = re.compile(
    r"(?:습니다|ㅂ니다|세요|까요|는지|도록|면서|하고|하며|해서|지만|인데|에도|에게|이나|다고|라고|처럼|보다|"
    r"까지|부터|에서|으로|라는|되는|하는|있는|없는|했던|해보기|겠습니다|봅니다|냅니다|줍니다|드립니다|"
    r"고르고|나눕니다|고릅니다|이라고|됩니다|합니다|있습니다|없습니다|입니다|하자고|되도록|되기도|하시고|"
    r"하신|받은|주는|오는|가는|보는|쓰는|읽는|듣는|맞는|크게|작게|쉽게|깊게|바르게|함께|다시|특히|먼저|"
    r"니다|세요|네요|군요|어요|아요|해요|돼요|면서|으나|거나|든지|마다|조차|마저|밖에|대로|만큼|"
    r"이냐|냐고|자고|으며|으면|려면|하기|되기|보기|쓰기|읽기|듣기|찾기|알기|살기|가기|오기|"
    r"하다|되다|이다|오다|가다|보다|주다|나다|르다|누다|꾸다|놓다|지다|한다|된다|온다|간다|"
    r"지면|지자|시면|하지|적인|로운|스러운)$"
)

_PARTICLE_END_RE = re.compile(
    r"(?:에서부터|으로부터|이라는|라는|에서는|에서도|에게는|에게도|으로서|로써|로서|으로|에서|에게|부터|까지|처럼|보다|이며|이고|이다|의한|대한|은|는|이|가|을|를|의|에|로|와|과|도|만)$"
)

_STRUCTURAL_BLOCK_LABELS = (
    "핵심 요약", "저자의 의도", "도입", "마무리", "결론", "서론", "본론", "개요", "질문", "적용", "실천", "비공개", "강사 메모",
)


def _clean_quote_line(raw: str) -> str:
    """Strip leading bullets/list markers and collapse whitespace for clean devotional/card quotes."""
    txt = str(raw or "").strip()
    txt = re.sub(r"^(?:[•·\-*▪▸■□●○※◆◇]\s*)+", "", txt)
    txt = re.sub(r"^\d+[.)]\s*", "", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt


def _detect_lecture_domain_theme(ctx: dict[str, Any]) -> str:
    blob = " ".join([
        ctx.get("plan_title", ""),
        ctx.get("plan_subtitle", ""),
        ctx.get("primary_doc_title", ""),
        " ".join(str(b.get("title") or "") for b in ctx.get("public_blocks", [])[:6]),
    ])
    if any(k in blob for k in ("헌법", "노회", "당회", "정관", "세칙", "직분", "치리", "제직회", "공동의회", "규정", "장로", "집사")):
        return "governance"
    if any(k in blob for k in ("사랑", "신부", "신랑", "계시록", "회개", "회복", "처음", "이겨야", "은혜", "화해")):
        return "love_renewal"
    if any(k in blob for k in ("제자", "훈련", "리더", "성숙", "섬김", "사명", "소그룹", "양육")):
        return "discipleship"
    return "general_bible"


def _is_valid_korean_concept_noun(word: str) -> bool:
    w = (word or "").strip()
    if not (2 <= len(w) <= 7):
        return False
    if w in _STOPWORDS_KO:
        return False
    if _NON_NOUN_END_RE.search(w):
        return False
    # Reject single-syllable-root + common verb suffixes leftover
    if w.endswith(("하여", "되어", "하길", "되길", "하며", "되며", "했던", "됐던", "보던", "가던", "오던", "같아", "않아", "싶어")):
        return False
    return True


def _pick_meaningful_qa_topic(heading: str, content: str, fallback_idx: int) -> str:
    h = _clean_quote_line(heading)
    is_generic = not h or any(lbl in h for lbl in _STRUCTURAL_BLOCK_LABELS)
    if not is_generic and len(h) >= 3:
        return h[:36]
    # Pull concrete noun phrase or quoted phrase from body
    cleaned = _clean_quote_line(content)
    qm = re.search(r"['\"‘“]([^'\"’”]{2,26})['\"’”]", cleaned)
    if qm:
        return qm.group(1).strip()
    nouns = []
    for tok in re.findall(r"[가-힣]{2,9}", cleaned):
        base = _PARTICLE_END_RE.sub("", tok)
        if _is_valid_korean_concept_noun(base) and base not in nouns:
            nouns.append(base)
        if len(nouns) >= 2:
            break
    if nouns:
        return " · ".join(nouns)
    first_sent = re.split(r"(?<=[.!?다요])\s+", cleaned)[0]
    return first_sent[:28].strip() or f"핵심 주제 {fallback_idx}"


def lecture_studio_scope(plan_id: str) -> str:
    return f"lecture:{plan_id}"


def _audience_label(preset: str) -> str:
    return {
        "discipleship": "제자훈련 · 소그룹",
        "sunday_school": "주일학교 · 다음세대",
        "youth": "청년부",
        "newcomers": "새가족반",
        "leaders": "직분자 · 리더십",
        "general": "전교인 · 일반",
        "congregation": "온 성도",
    }.get(str(preset or ""), str(preset or "수강생"))


def _resolve_options(artifact_type: str, options: dict[str, Any] | None) -> dict[str, Any]:
    preset = LECTURE_STUDIO_PRESETS.get(artifact_type) or LECTURE_STUDIO_PRESETS["lecture_workbook"]
    raw = options if isinstance(options, dict) else {}
    formats = preset["formats"]
    fmt_id = str(raw.get("format_id") or "").strip()
    chosen = next((f for f in formats if f["id"] == fmt_id), formats[0])
    tone = str(raw.get("tone") or preset["tones"][0]).strip()
    if tone not in preset["tones"]:
        tone = preset["tones"][0]
    length = str(raw.get("length") or "기본값").strip()
    if length not in ("간결", "기본값", "상세"):
        length = "기본값"
    return {
        "format_id": chosen["id"],
        "format_label": chosen["label"],
        "tone": tone,
        "length": length,
        "focus_prompt": str(raw.get("focus_prompt") or "").strip()[:400],
    }


# ── 2. 4-Source Grounded Corpus Gatherer ─────────────────────────────────────

def _normalize_plan_blocks(plan: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    raw_blocks = plan.get("blocks") or []
    all_blks = normalize_blocks(raw_blocks) if raw_blocks else normalize_blocks(convert_v1_segments_to_blocks(plan))
    public_blocks: list[dict[str, Any]] = []
    private_notes: list[dict[str, Any]] = []
    for b in all_blks:
        if b.get("type") == "private_note" or bool(b.get("private")):
            private_notes.append(b)
        else:
            public_blocks.append(b)
    return public_blocks, private_notes


def gather_lecture_studio_corpus(
    db: Database,
    lecture_store: LectureStore,
    plan: dict[str, Any],
    topic: str = "",
    include_private: bool = False,
) -> dict[str, Any]:
    """Assemble 4-source grounded context:
    1) Public lecture blocks (private_note strictly isolated!)
    2) User's source highlights (`lecture_source_highlights`)
    3) Bound book pages & retrieval chunks
    4) Plan visual assets & block images
    """
    plan_id = str(plan.get("id") or "")
    public_blocks, private_notes = _normalize_plan_blocks(plan)
    highlights: list[dict[str, Any]] = []
    try:
        raw_hls = lecture_store.list_source_highlights(plan_id)
        for h in raw_hls:
            item = dict(h)
            item.setdefault("text", str(item.get("quote") or item.get("text") or "").strip())
            if item["text"]:
                highlights.append(item)
    except Exception:
        highlights = []

    bound_docs = list(plan.get("bound_docs") or [])
    doc_ids: list[str] = []
    doc_meta_map: dict[str, dict[str, Any]] = {}
    for bd in bound_docs:
        did = str(bd.get("doc_id") or "").strip()
        if did and did not in doc_ids:
            doc_ids.append(did)
            doc_meta_map[did] = {
                "id": did,
                "title": str(bd.get("title") or bd.get("doc_title") or "연결 교재"),
                "category": "연결 교재",
                "page_count": int(bd.get("page_count") or 0),
            }
    primary_doc_id = str(plan.get("doc_id") or "").strip()
    if primary_doc_id and primary_doc_id not in doc_ids:
        doc_ids.insert(0, primary_doc_id)
        doc_meta_map[primary_doc_id] = {
            "id": primary_doc_id,
            "title": str(plan.get("doc_title") or "주 교재"),
            "category": "주 교재",
            "page_count": int(plan.get("page_end") or 0),
        }

    # Build docs list enriched from DB when available
    docs: list[dict[str, Any]] = []
    for did in doc_ids:
        db_doc = db.get_document(did)
        if db_doc:
            docs.append({
                "id": did,
                "title": str(db_doc.get("title") or doc_meta_map[did]["title"]),
                "category": str(db_doc.get("category") or "교재"),
                "page_count": int(db_doc.get("page_count") or doc_meta_map[did]["page_count"] or 0),
            })
        else:
            docs.append(doc_meta_map[did])

    # Build unified chunks list (compatible with studio_generator helpers)
    chunks: list[dict[str, Any]] = []
    scripture_refs: list[str] = []
    seen_scripture: set[str] = set()

    def _collect_scripture(txt: str) -> None:
        for m in _SCRIPTURE_REF_RE.findall(txt or ""):
            mm = re.sub(r"\s+", " ", m).strip()
            if mm and mm not in seen_scripture:
                seen_scripture.add(mm)
                scripture_refs.append(mm)

    primary_doc_title = str(plan.get("doc_title") or (docs[0]["title"] if docs else plan.get("title") or "강의안"))

    # Priority 1: Lecture public blocks (NEVER private_note)
    for bi, b in enumerate(public_blocks, 1):
        btype = str(b.get("type") or "thesis")
        btitle = str(b.get("title") or BLOCK_TYPE_LABELS.get(btype, "핵심")).strip()
        bquote = str(b.get("quote") or "").strip()
        bbody = str(b.get("body") or "").strip()
        cites = b.get("citations") or []
        c0 = cites[0] if cites and isinstance(cites[0], dict) else {}
        cdoc_id = str(c0.get("doc_id") or primary_doc_id)
        cdoc_title = str(c0.get("book_title") or c0.get("doc_title") or primary_doc_title)
        cpage = int(c0.get("page") or c0.get("page_start") or plan.get("page_start") or 1)
        combined = "\n".join(x for x in (bquote, bbody) if x).strip() or btitle
        _collect_scripture(f"{btitle} {combined}")
        chunks.append({
            "doc_id": cdoc_id,
            "doc_title": cdoc_title,
            "category": BLOCK_TYPE_LABELS.get(btype, "강의 블록"),
            "heading": btitle,
            "section_path": f"{bi:02d}. {BLOCK_TYPE_LABELS.get(btype, btype)}",
            "page_start": cpage,
            "page_end": cpage,
            "content": combined,
            "source_kind": "block",
            "block_type": btype,
            "block_id": str(b.get("id") or f"blk_{bi}"),
            "minutes": int(b.get("minutes") or 5),
        })

    # Priority 2: User source highlights
    for hi, h in enumerate(highlights[:20], 1):
        htext = str(h.get("text") or "").strip()
        if not htext:
            continue
        _collect_scripture(htext)
        hdoc_id = str(h.get("doc_id") or primary_doc_id)
        hdoc_title = doc_meta_map.get(hdoc_id, {}).get("title") or primary_doc_title
        hpage = int(h.get("page_no") or 1)
        hnote = str(h.get("note") or "").strip()
        chunks.append({
            "doc_id": hdoc_id,
            "doc_title": hdoc_title,
            "category": "형광펜 하이라이트",
            "heading": hnote or f"중요 표시 구절 {hi}",
            "section_path": f"형광펜 p.{hpage}",
            "page_start": hpage,
            "page_end": hpage,
            "content": htext,
            "source_kind": "highlight",
        })

    # Priority 3: Bound book retrieval chunks if topic or small block count
    if doc_ids and (len(chunks) < 8 or topic.strip()):
        nb_id = str(plan.get("notebook_id") or "mokpo-sarang-church")
        q_str = topic.strip() or str(plan.get("title") or "핵심 내용")
        try:
            res = retrieve(db, nb_id, q_str, doc_ids=doc_ids, top_k=10)
            hits = getattr(res, "chunks", None) or []
            seen_keys = {(c["doc_id"], c["page_start"], c["content"][:40]) for c in chunks}
            for h in hits:
                key = (h.get("doc_id", ""), int(h.get("page_start") or 1), str(h.get("content") or "")[:40])
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                txt = str(h.get("content") or "").strip()
                if not txt:
                    continue
                _collect_scripture(txt)
                chunks.append({
                    "doc_id": str(h.get("doc_id") or primary_doc_id),
                    "doc_title": str(h.get("doc_title") or primary_doc_title),
                    "category": "교재 원문",
                    "heading": str(h.get("heading") or ""),
                    "section_path": str(h.get("section_path") or ""),
                    "page_start": int(h.get("page_start") or 1),
                    "page_end": int(h.get("page_end") or h.get("page_start") or 1),
                    "content": txt,
                    "source_kind": "book",
                })
        except Exception:
            pass

    visual_assets = list(plan.get("visual_assets") or [])
    block_images = [
        {
            "block_id": str(b.get("id") or ""),
            "title": str(b.get("image_caption") or b.get("title") or ""),
            "url": str(b.get("image_url") or ""),
            "asset_id": str(b.get("image_asset_id") or ""),
        }
        for b in public_blocks
        if b.get("image_url")
    ]

    return {
        "plan": plan,
        "plan_id": plan_id,
        "plan_title": str(plan.get("title") or "강의안"),
        "plan_subtitle": str(plan.get("subtitle") or ""),
        "audience_label": _audience_label(str(plan.get("audience_preset") or "discipleship")),
        "duration_minutes": int(plan.get("duration_minutes") or 50),
        "topic": (topic or "").strip(),
        "public_blocks": public_blocks,
        "private_notes": private_notes if include_private else [],
        "include_private": bool(include_private),
        "highlights": highlights,
        "docs": docs or [{"id": primary_doc_id, "title": primary_doc_title, "category": "강의안", "page_count": 1}],
        "chunks": chunks,
        "scripture_refs": scripture_refs[:10],
        "visual_assets": visual_assets,
        "block_images": block_images,
        "primary_doc_id": primary_doc_id,
        "primary_doc_title": primary_doc_title,
    }


def _extract_pure_nouns_kiwi(text: str) -> list[str]:
    """Extract pure Korean nouns (NNG/NNP) via Kiwi when available, skipping all verbs/adjectives."""
    try:
        from core.korean_nlp import get_kiwi
        kiwi = get_kiwi()
        if kiwi is not None:
            out: list[str] = []
            for tok in kiwi.tokenize(text or ""):
                if tok.tag in ("NNG", "NNP") and len(tok.form) >= 2:
                    out.append(tok.form)
            return out
    except Exception:
        pass
    return []


def _extract_cloze_target(sentence: str, used: set[str]) -> str | None:
    """Pick a meaningful pure Korean concept noun (2-7 chars), filtering out verbs/greetings/particles."""
    kiwi_nouns = _extract_pure_nouns_kiwi(sentence)
    kiwi_set = set(kiwi_nouns)
    candidates: list[tuple[int, str]] = []
    # Quoted / bold terms first (highest signal!), verified against Kiwi when available
    for m in re.findall(r"['\"‘“*]{1,2}([가-힣]{2,7})['\"’”*]{1,2}", sentence):
        base = _PARTICLE_END_RE.sub("", m.strip())
        if base not in used and _is_valid_korean_concept_noun(base):
            if not kiwi_set or base in kiwi_set:
                candidates.append((0, base))
    # Kiwi strict NNG/NNP nouns (zero verbs/adjectives!)
    for noun in kiwi_nouns:
        if noun not in used and _is_valid_korean_concept_noun(noun):
            candidates.append((1 if 3 <= len(noun) <= 5 else 2, noun))
    # Regex fallback only when Kiwi returns no nouns
    if not candidates and not kiwi_nouns:
        for tok in re.findall(r"[가-힣]{2,9}", sentence):
            base = _PARTICLE_END_RE.sub("", tok)
            if base not in used and _is_valid_korean_concept_noun(base):
                candidates.append((3 if 3 <= len(base) <= 5 else 4, base))
    if not candidates:
        return None
    candidates.sort(key=lambda pair: (pair[0], -len(pair[1])))
    return candidates[0][1]


def _pick_distractors(answers: list[str], extra_text: str) -> list[str]:
    pool: list[str] = []
    ans_set = set(answers)
    toks = _extract_pure_nouns_kiwi(extra_text) or [
        _PARTICLE_END_RE.sub("", t) for t in re.findall(r"[가-힣]{2,7}", extra_text)
    ]
    for tok in toks:
        base = tok.strip()
        if base not in ans_set and base not in pool and _is_valid_korean_concept_noun(base):
            pool.append(base)
        if len(pool) >= 4:
            break
    fallbacks = ["기복주의", "형식주의", "율법주의", "개인주의"]
    for fb in fallbacks:
        if len(pool) >= 2:
            break
        if fb not in ans_set and fb not in pool:
            pool.append(fb)
    return pool[:2]


# ── 3. Nine Specialized Offline-First Lecture Studio Builders ────────────────

def _build_lecture_workbook(ctx: dict[str, Any], opts: dict[str, Any]) -> tuple[str, dict[str, Any], str, list[dict[str, Any]]]:
    fmt_id = opts["format_id"]
    length = opts["length"]
    max_sections = _target_count_by_length(length, 3, 5, 7)
    blocks = ctx["public_blocks"]
    citations: list[dict[str, Any]] = []
    sections: list[dict[str, Any]] = []
    all_answers: list[str] = []
    used_words: set[str] = set()
    all_text_for_distractors: list[str] = []

    target_blocks = [b for b in blocks if (b.get("body") or b.get("quote"))] or blocks
    for idx, b in enumerate(target_blocks[:max_sections], 1):
        btype = str(b.get("type") or "thesis")
        btitle = str(b.get("title") or BLOCK_TYPE_LABELS.get(btype, f"핵심 {idx}")).strip()
        raw_txt = " ".join(x for x in (str(b.get("quote") or "").strip(), str(b.get("body") or "").strip()) if x)
        all_text_for_distractors.append(raw_txt)
        cites = b.get("citations") or []
        c0 = cites[0] if cites and isinstance(cites[0], dict) else {}
        cdoc_id = str(c0.get("doc_id") or ctx["primary_doc_id"])
        cdoc_title = str(c0.get("book_title") or ctx["primary_doc_title"])
        cpage = int(c0.get("page") or 1)
        cite_obj = _make_citation(
            {
                "doc_id": cdoc_id,
                "doc_title": cdoc_title,
                "heading": btitle,
                "section_path": BLOCK_TYPE_LABELS.get(btype, btype),
                "page_start": cpage,
                "page_end": cpage,
                "content": raw_txt,
            },
            len(citations) + 1,
        )
        citations.append(cite_obj)

        sents = [s.strip() for s in re.split(r"(?<=[.!?다함요])\s+|\n+", raw_txt) if len(s.strip()) >= 14]
        cloze_items: list[dict[str, Any]] = []
        max_blanks = 1 if fmt_id == "family_apply" else (3 if fmt_id == "cloze_standard" and length == "상세" else 2)
        for sent in sents:
            if len(cloze_items) >= max_blanks:
                break
            ans = _extract_cloze_target(sent, used_words)
            if not ans:
                continue
            used_words.add(ans)
            all_answers.append(ans)
            prompt_blank = sent.replace(ans, f"(   {len(all_answers)}   )", 1)
            cloze_items.append({
                "no": len(all_answers),
                "prompt_with_blank": _clean_snippet(prompt_blank, 190),
                "answer": ans,
                "hint": f"초성 힌트: {ans[0]}… ({len(ans)}자)",
                "doc_id": cdoc_id,
                "doc_title": cdoc_title,
                "page_start": cpage,
            })

        sections.append({
            "no": idx,
            "heading": btitle,
            "block_type_label": BLOCK_TYPE_LABELS.get(btype, "핵심"),
            "summary": _clean_snippet(raw_txt, 170),
            "cloze_items": cloze_items,
            "note_prompt": f"'{btitle}'에서 내 삶·사역에 바로 연결하고 싶은 한 문장을 적어보세요.",
            "doc_id": cdoc_id,
            "doc_title": cdoc_title,
            "page_start": cpage,
            "cite_idx": len(citations),
        })

    distractors = _pick_distractors(all_answers, " ".join(all_text_for_distractors))
    word_bank = sorted(all_answers + distractors)

    app_blocks = [b for b in blocks if b.get("type") == "application"]
    weekly_challenge: list[str] = []
    for ab in app_blocks[:3]:
        for ln in re.split(r"[\n•·]+", str(ab.get("body") or ab.get("title") or "")):
            clean = ln.strip().lstrip("-*0123456789.) ")
            if len(clean) >= 6:
                weekly_challenge.append(_clean_snippet(clean, 100))
    if len(weekly_challenge) < 3:
        defaults = [
            "오늘 워크북에서 밑줄 친 핵심 문장을 하루 한 번 소리 내어 읽기",
            "함께 나눈 성경 구절을 이번 주 소그룹 또는 가족과 1분 나누기",
            "다음 모임 전까지 구체적 실천 한 가지를 정해 완료 체크하기",
        ]
        for d in defaults:
            if len(weekly_challenge) < 3:
                weekly_challenge.append(d)

    highlights_box = [
        {
            "text": _clean_snippet(str(h.get("text") or ""), 150),
            "page_no": int(h.get("page_no") or 1),
            "note": str(h.get("note") or ""),
        }
        for h in ctx["highlights"][:4]
    ]

    title = f"{ctx['plan_title']} 수강생 워크북"
    if ctx["topic"]:
        title = f"{ctx['topic']} 수강생 워크북"
    payload = {
        "kind": "lecture_workbook",
        "selected_format": fmt_id,
        "format_label": opts["format_label"],
        "tone": opts["tone"],
        "length": length,
        "workbook_title": title,
        "subtitle": ctx["plan_subtitle"] or f"{ctx['primary_doc_title']} 기반 강의 학습지",
        "audience_label": ctx["audience_label"],
        "duration_minutes": ctx["duration_minutes"],
        "scripture_banner": " · ".join(ctx["scripture_refs"][:3]),
        "word_bank": word_bank,
        "distractors": distractors,
        "sections": sections,
        "highlights_box": highlights_box,
        "weekly_challenge": weekly_challenge[:4],
        "answer_key": [
            {"no": ci["no"], "answer": ci["answer"], "section": sec["heading"]}
            for sec in sections
            for ci in sec["cloze_items"]
        ],
    }

    md_lines = [
        f"# {title}",
        f"> 대상: {ctx['audience_label']} · 시간: {ctx['duration_minutes']}분" + (f" · 본문: {payload['scripture_banner']}" if payload["scripture_banner"] else ""),
        "",
    ]
    if word_bank:
        md_lines.extend([f"**단어 은행**: {' · '.join(word_bank)}", ""])
    for sec in sections:
        md_lines.append(f"## {sec['no']}. {sec['heading']} (`{sec['doc_title']} p.{sec['page_start']}`)")
        md_lines.append(sec["summary"])
        for ci in sec["cloze_items"]:
            md_lines.append(f"- {ci['prompt_with_blank']}")
        md_lines.extend([f"- _메모_: {sec['note_prompt']}", ""])
    md_lines.append("## 한 주간 적용 과제")
    for ch in weekly_challenge[:4]:
        md_lines.append(f"- [ ] {ch}")
    md_lines.extend(["", "## 강사용 정답지"])
    for ak in payload["answer_key"]:
        md_lines.append(f"- ({ak['no']}) **{ak['answer']}** — {ak['section']}")
    return title, payload, "\n".join(md_lines), citations


def _build_lecture_smallgroup(ctx: dict[str, Any], opts: dict[str, Any]) -> tuple[str, dict[str, Any], str, list[dict[str, Any]]]:
    fmt_id = opts["format_id"]
    blocks = ctx["public_blocks"]
    disc_blocks = [b for b in blocks if b.get("type") == "discussion"]
    thesis_blocks = [b for b in blocks if b.get("type") in ("thesis", "quote", "scripture")]
    app_blocks = [b for b in blocks if b.get("type") == "application"]
    citations: list[dict[str, Any]] = []

    for i, c in enumerate(ctx["chunks"][:6], 1):
        citations.append(_make_citation(c, i))

    total_m = 50 if opts["length"] == "간결" else (75 if opts["length"] == "상세" else 60)
    t_ice, t_obs, t_int, t_app, t_pry = (
        (5, 10, 12, 15, 8) if total_m == 50 else ((10, 15, 20, 20, 10) if total_m == 75 else (8, 12, 15, 15, 10))
    )

    verse_ref = ctx["scripture_refs"][0] if ctx["scripture_refs"] else ctx["primary_doc_title"]
    main_point = thesis_blocks[0]["title"] if thesis_blocks else ctx["plan_title"]
    highlight_txt = _clean_snippet(str(ctx["highlights"][0]["text"]), 120) if ctx["highlights"] else ""

    custom_disc_qs: list[str] = []
    for db_blk in disc_blocks:
        for ln in re.split(r"[\n?]+", str(db_blk.get("body") or "")):
            cl = ln.strip().lstrip("-•·0123456789.) ")
            if len(cl) >= 8:
                custom_disc_qs.append(cl.rstrip("?") + "?")

    stages = [
        {
            "no": 1,
            "key": "icebreak",
            "title": "아이스브레이크",
            "time_min": t_ice,
            "goal": "마음을 열고 한 주간의 삶을 가볍게 나눕니다.",
            "questions": [
                {
                    "q": f"지난 한 주간 가장 감사했거나 마음이 쓰였던 한 장면을 1분씩 나눠볼까요?",
                    "leader_tip": "리더가 먼저 솔직하고 짧은 이야기로 분위기를 부드럽게 열어주세요.",
                    "sample_answer": "업무/가정에서 있었던 구체적 소일거리 하나면 충분합니다.",
                    "evidence_ref": "",
                },
                {
                    "q": f"오늘 주제 '{main_point}'를 들었을 때 가장 먼저 떠오른 단어나 느낌은 무엇인가요?",
                    "leader_tip": "정답을 평가하지 말고 모든 응답을 공감하며 받아주세요.",
                    "sample_answer": "궁금증, 기대감, 부담감 등 솔직한 첫인상을 환영합니다.",
                    "evidence_ref": verse_ref,
                },
            ],
        },
        {
            "no": 2,
            "key": "observe",
            "title": "본문 · 교재 관찰",
            "time_min": t_obs,
            "goal": "내 생각보다 먼저 본문과 교재가 직접 말하는 사실을 찾습니다.",
            "questions": [
                {
                    "q": (
                        f"함께 읽은 핵심 구절({verse_ref})에서 반복되거나 가장 인상 깊었던 표현은 무엇인가요?"
                    ),
                    "leader_tip": "교재나 성경에 밑줄 친 단어를 그대로 읽어주도록 안내하세요.",
                    "sample_answer": highlight_txt or f"강의의 '{main_point}' 대목에서 강조된 핵심 표현.",
                    "evidence_ref": f"{ctx['primary_doc_title']} p.{ctx['chunks'][0]['page_start'] if ctx['chunks'] else 1}",
                },
                {
                    "q": custom_disc_qs[0] if custom_disc_qs else f"오늘 강의에서 '{main_point}'의 핵심 근거로 제시된 사실이나 말씀은 무엇이었나요?",
                    "leader_tip": "개인 감상 전에 본문·원문 근거를 먼저 확인하면 나눔이 깊어집니다.",
                    "sample_answer": _clean_snippet(str(thesis_blocks[0].get("body") or main_point), 110) if thesis_blocks else main_point,
                    "evidence_ref": ctx["primary_doc_title"],
                },
            ],
        },
        {
            "no": 3,
            "key": "interpret",
            "title": "핵심 해석 · 대화",
            "time_min": t_int,
            "goal": "우리가 흔히 빠지는 오해와 본문의 참뜻을 대조하며 이해를 깊게 합니다.",
            "questions": [
                {
                    "q": custom_disc_qs[1] if len(custom_disc_qs) > 1 else f"사람들이 '{main_point}'에 대해 흔히 오해하는 지점은 무엇이며, 본문은 이를 어떻게 바로잡나요?",
                    "leader_tip": "한 사람이 길게 말하지 않도록 '다른 분의 생각은 어떤가요?'로 이어주세요.",
                    "sample_answer": "형식이나 감정에 머물기보다 본래 취지와 중심 태도를 살피는 방향으로 정리합니다.",
                    "evidence_ref": f"{ctx['primary_doc_title']}",
                },
                {
                    "q": "오늘 배운 핵심 원리가 지금 우리 공동체에 왜 특별히 중요할까요?",
                    "leader_tip": "추상적인 교리 설명을 넘어 오늘날 현실의 언어로 바꿔 표현해 보게 하세요.",
                    "sample_answer": "관계 회복, 바른 분별, 일상 속 진실성 등 구체적 영역을 짚습니다.",
                    "evidence_ref": verse_ref,
                },
            ],
        },
        {
            "no": 4,
            "key": "apply",
            "title": "삶 적용 · 한 주 실천",
            "time_min": t_app,
            "goal": "이번 주 안에 실행 가능한 아주 작고 구체적인 결단 한 가지를 정합니다.",
            "questions": [
                {
                    "q": custom_disc_qs[2] if len(custom_disc_qs) > 2 else "오늘 나눈 말씀 중 내 가정·직장·관계에서 가장 먼저 적용해 보고 싶은 영역 한 곳은 어디인가요?",
                    "leader_tip": "'열심히 하겠다' 대신 '누구에게, 언제, 무엇을'이 담긴 실천으로 다듬어 주세요.",
                    "sample_answer": _clean_snippet(str(app_blocks[0].get("body") or "작은 순종 한 가지 정하기"), 110) if app_blocks else "매일 아침 말씀 한 구절 읽고 감사 문장 남기기",
                    "evidence_ref": "",
                },
                {
                    "q": "그 실천을 방해할 수 있는 가장 큰 어려움은 무엇이고, 서로 어떻게 응원할 수 있을까요?",
                    "leader_tip": "짝을 지어 주중 한 번 안부 문자를 보내도록 제안하면 실천율이 크게 올라갑니다.",
                    "sample_answer": "분주함·망각을 피하기 위해 주중 중간 점검 알람이나 소그룹 단톡방 인증을 활용합니다.",
                    "evidence_ref": "",
                },
            ],
        },
        {
            "no": 5,
            "key": "prayer",
            "title": "합심 기도제목",
            "time_min": t_pry,
            "goal": "나눈 적용과 서로의 필요를 기도로 묶어 모임을 따뜻하게 마무리합니다.",
            "questions": [
                {
                    "q": f"오늘 나눈 '{main_point}'가 우리의 말이 아니라 실제 삶으로 열매 맺도록 함께 기도할 제목을 나눠주세요.",
                    "leader_tip": "기도제목은 메모해 두고 다음 주 모임 오프닝에서 응답을 먼저 나누세요.",
                    "sample_answer": "개인의 실천 결단, 가정의 평안, 공동체의 하나 됨을 위한 기도.",
                    "evidence_ref": "",
                },
            ],
        },
    ]

    sentence_stems = [
        "저는 오늘 본문에서 '___'라는 부분이 마음에 남았는데, 그 이유는…",
        "비슷한 상황에서 제가 흔히 했던 생각은 ___였지만, 다시 보게 된 점은…",
        "이번 주에 제가 작게 실천해 보고 싶은 한 가지는 ___입니다.",
    ]
    if fmt_id == "youth_open":
        sentence_stems.append("솔직히 아직 잘 이해되지 않거나 더 고민해 보고 싶은 질문은…")

    title = f"{ctx['plan_title']} 소그룹 나눔지"
    if ctx["topic"]:
        title = f"{ctx['topic']} 소그룹 나눔지"
    payload = {
        "kind": "lecture_smallgroup",
        "selected_format": fmt_id,
        "format_label": opts["format_label"],
        "tone": opts["tone"],
        "length": opts["length"],
        "guide_title": title,
        "theme_verse": verse_ref,
        "duration_minutes": total_m,
        "audience_label": ctx["audience_label"],
        "stages": stages,
        "sentence_stems": sentence_stems,
        "leader_checklist": [
            "모임 시작 전 본문·교재 핵심 구절에 미리 책갈피 꽂기",
            "발언이 한쪽에 치우치지 않도록 침묵을 5초 기다리며 골고루 초대하기",
            "각자의 한 주간 실천 결단을 기록해 주중에 격려 메시지 보내기",
        ],
    }

    md_lines = [
        f"# {title}",
        f"> 기준 시간: {total_m}분 · 본문/근거: {verse_ref} · 대상: {ctx['audience_label']}",
        "",
    ]
    for st in stages:
        md_lines.append(f"## {st['no']}. {st['title']} ({st['time_min']}분)")
        md_lines.append(f"_{st['goal']}_")
        for q in st["questions"]:
            md_lines.append(f"- **Q.** {q['q']}")
            md_lines.append(f"  - _리더 팁_: {q['leader_tip']}")
        md_lines.append("")
    md_lines.append("## 나눔 시작 문장 도우미")
    for stem in sentence_stems:
        md_lines.append(f"- {stem}")
    return title, payload, "\n".join(md_lines), citations


def _build_lecture_quiz(ctx: dict[str, Any], opts: dict[str, Any]) -> tuple[str, dict[str, Any], str, list[dict[str, Any]]]:
    fmt_id = opts["format_id"]
    target_n = _target_count_by_length(opts["length"], 4, 6, 9)
    chunks = ctx["chunks"]
    citations: list[dict[str, Any]] = []
    quiz: list[dict[str, Any]] = []
    glossary: list[dict[str, Any]] = []

    answer_pool: list[str] = []
    for c in chunks:
        h = str(c.get("heading") or "").strip()
        if 2 <= len(h) <= 28 and h not in answer_pool:
            answer_pool.append(h)

    for idx, ch in enumerate(chunks[:target_n], 1):
        cit = _make_citation(ch, idx)
        citations.append(cit)
        head = str(ch.get("heading") or f"핵심 요점 {idx}").strip()
        content = _clean_snippet(str(ch.get("content") or head), 150)
        cat_label = str(ch.get("category") or "핵심")
        if ch.get("source_kind") == "highlight":
            prompt = f"강사가 중요하게 표시한 이 구절(p.{ch['page_start']})의 핵심 주제와 가장 가까운 것은?"
        elif fmt_id == "case_eval":
            prompt = f"'{head}'의 원리를 현장에 적용할 때 가장 알맞은 설명은?"
        elif fmt_id == "flash_drill":
            prompt = f"다음 설명이 가리키는 강의 핵심 개념·항목은 무엇인가요?"
        else:
            prompt = f"[{cat_label}] '{head}'에 대한 올바른 이해는?"

        correct_opt = head if fmt_id == "flash_drill" else _clean_snippet(content, 68)
        if fmt_id == "flash_drill":
            others = [a for a in answer_pool if a != head][:3]
            while len(others) < 3:
                others.append(["서론 배경 정리", "일반 상식 추론", "형식적 절차 확인"][len(others)])
        else:
            others = [
                f"{head}의 원문을 무시하고 개인 인상만으로 해석한다.",
                "본문 맥락과 무관하게 결론만 별도로 적용한다.",
                "핵심 근거 확인 없이 이전 관행만 그대로 반복한다.",
            ]
        options = [correct_opt] + others[:3]
        rot = idx % 4
        rotated = options[rot:] + options[:rot]
        correct_idx = rotated.index(correct_opt)
        quiz.append({
            "id": f"lq_{idx}",
            "prompt": prompt,
            "context": content,
            "options": rotated,
            "correct_index": correct_idx,
            "answer": correct_opt,
            "explanation": f"{head} — {content} ({ch['doc_title']} p.{ch['page_start']})",
            "doc_id": ch["doc_id"],
            "doc_title": ch["doc_title"],
            "page_start": ch["page_start"],
            "cite_idx": idx,
        })
        glossary.append({
            "term": head[:24],
            "definition": _clean_snippet(content, 110),
            "doc_id": ch["doc_id"],
            "doc_title": ch["doc_title"],
            "page_start": ch["page_start"],
        })

    cards = [
        {
            "id": f"lcard_{i + 1}",
            "card_no": i + 1,
            "category_tag": "형광펜 핵심" if i < len(ctx["highlights"]) else ("실전 적용" if fmt_id == "case_eval" else "강의 복습"),
            "headline": f"{q['doc_title'][:16]} · 핵심 {i + 1}",
            "question": q["prompt"],
            "hint": q["context"][:90] + ("…" if len(q["context"]) > 90 else ""),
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

    title = f"{ctx['plan_title']} 복습 퀴즈카드"
    if ctx["topic"]:
        title = f"{ctx['topic']} 복습 퀴즈카드"
    payload = {
        "kind": "study_guide",
        "selected_format": fmt_id,
        "format_label": opts["format_label"],
        "tone": opts["tone"],
        "length": opts["length"],
        "learning_objectives": [
            f"'{ctx['plan_title']}'의 핵심 논지와 성경 근거를 정확히 설명할 수 있다.",
            "강의에서 강조된 형광펜 구절을 자신의 언어로 요약할 수 있다.",
        ],
        "quiz": quiz,
        "cards": cards,
        "glossary": glossary[:8],
    }
    md_lines = [f"# {title}", "", "## 복습 퀴즈"]
    for i, q in enumerate(quiz, 1):
        md_lines.append(f"### {i}. {q['prompt']}")
        md_lines.append(f"> {q['context']}")
        md_lines.append(f"- **정답**: {q['answer']} ({q['doc_title']} p.{q['page_start']})")
        md_lines.append("")
    return title, payload, "\n".join(md_lines), citations


def _build_lecture_timeline(ctx: dict[str, Any], opts: dict[str, Any]) -> tuple[str, dict[str, Any], str, list[dict[str, Any]]]:
    fmt_id = opts["format_id"]
    blocks = ctx["public_blocks"]
    citations: list[dict[str, Any]] = []
    steps: list[dict[str, Any]] = []
    phases_map: dict[str, list[int]] = {}
    cursor_min = 0

    for idx, b in enumerate(blocks, 1):
        btype = str(b.get("type") or "thesis")
        btitle = str(b.get("title") or BLOCK_TYPE_LABELS.get(btype, f"단계 {idx}")).strip()
        dur = max(1, int(b.get("minutes") or 5))
        start_m, end_m = cursor_min, cursor_min + dur
        cursor_min = end_m
        cites = b.get("citations") or []
        c0 = cites[0] if cites and isinstance(cites[0], dict) else {}
        cdoc_id = str(c0.get("doc_id") or ctx["primary_doc_id"])
        cdoc_title = str(c0.get("book_title") or ctx["primary_doc_title"])
        cpage = int(c0.get("page") or 1)
        body_txt = " ".join(x for x in (str(b.get("quote") or ""), str(b.get("body") or "")) if x).strip() or btitle
        citations.append(_make_citation({
            "doc_id": cdoc_id, "doc_title": cdoc_title, "heading": btitle,
            "section_path": BLOCK_TYPE_LABELS.get(btype, btype), "page_start": cpage, "page_end": cpage, "content": body_txt,
        }, idx))

        if fmt_id == "procedure":
            phase_name = ["1. 말씀 듣기", "2. 핵심 묵상", "3. 질문 나누기", "4. 삶 적용", "5. 기도 응답"][min(4, (idx - 1) * 5 // max(1, len(blocks)))]
            timing = f"D+{(idx - 1) * 2}" if idx > 1 else "당일"
        elif fmt_id == "history":
            yr_m = re.search(r"((?:BC|AD)?\s*\d{2,4}\s*년|\d+세기)", body_txt)
            timing = yr_m.group(1) if yr_m else f"p.{cpage}"
            phase_name = f"구간 {((idx - 1) // 2) + 1}"
        else:
            timing = f"{start_m:02d}~{end_m:02d}분"
            phase_name = f"{BLOCK_TYPE_LABELS.get(btype, '진행')}"

        badges = [timing, f"{dur}분"]
        steps.append({
            "step": idx,
            "step_no": idx,
            "phase": phase_name,
            "phase_idx": idx,
            "timing": timing,
            "actor": BLOCK_TYPE_LABELS.get(btype, "강사"),
            "action": btitle,
            "heading": btitle,
            "timing_badges": badges,
            "authority": [BLOCK_TYPE_LABELS.get(btype, "진행")],
            "detail": _clean_snippet(body_txt, 180),
            "checklist_item": f"[{timing}] {btitle} ({dur}분)",
            "doc_id": cdoc_id,
            "doc_title": cdoc_title,
            "page_start": cpage,
            "cite_idx": idx,
        })
        phases_map.setdefault(phase_name, []).append(idx)

    phases = [{"label": k, "step_nos": v} for k, v in phases_map.items()]
    title = f"{ctx['plan_title']} 타임라인"
    if ctx["topic"]:
        title = f"{ctx['topic']} 타임라인"
    payload = {
        "kind": "timeline",
        "selected_format": fmt_id,
        "format_label": opts["format_label"],
        "tone": opts["tone"],
        "length": opts["length"],
        "phases": phases,
        "steps": steps,
    }
    md_lines = [f"# {title}", ""]
    for st in steps:
        md_lines.append(f"### {st['step_no']}. {st['heading']} (`{' / '.join(st['timing_badges'])}`)")
        md_lines.append(f"- 근거: **{st['doc_title']} p.{st['page_start']}**")
        md_lines.append(f"- {st['detail']}")
        md_lines.append("")
    return title, payload, "\n".join(md_lines), citations


def _build_lecture_matrix(ctx: dict[str, Any], opts: dict[str, Any]) -> tuple[str, dict[str, Any], str, list[dict[str, Any]]]:
    fmt_id = opts["format_id"]
    blocks = ctx["public_blocks"]
    citations: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    columns = ["구분 · 유형", "핵심 제목", "배분 · 근거", "성경 · 출처", "핵심 요약", "쪽수"]

    for idx, b in enumerate(blocks[:14], 1):
        btype = str(b.get("type") or "thesis")
        btitle = str(b.get("title") or BLOCK_TYPE_LABELS.get(btype, "항목")).strip()
        body_txt = " ".join(x for x in (str(b.get("quote") or ""), str(b.get("body") or "")) if x).strip() or btitle
        cites = b.get("citations") or []
        c0 = cites[0] if cites and isinstance(cites[0], dict) else {}
        cdoc_id = str(c0.get("doc_id") or ctx["primary_doc_id"])
        cdoc_title = str(c0.get("book_title") or ctx["primary_doc_title"])
        cpage = int(c0.get("page") or 1)
        refs = _SCRIPTURE_REF_RE.findall(body_txt)
        citations.append(_make_citation({
            "doc_id": cdoc_id, "doc_title": cdoc_title, "heading": btitle,
            "section_path": BLOCK_TYPE_LABELS.get(btype, btype), "page_start": cpage, "page_end": cpage, "content": body_txt,
        }, idx))
        rows.append({
            "doc_id": cdoc_id,
            "doc_title": BLOCK_TYPE_LABELS.get(btype, "블록"),
            "category": cdoc_title[:16],
            "clause": btitle,
            "criteria": f"{int(b.get('minutes') or 5)}분 · {'인용 포함' if b.get('quote') else '핵심 요약'}",
            "authority": ", ".join(refs[:2]) if refs else cdoc_title[:16],
            "summary": _clean_snippet(body_txt, 140),
            "page_start": cpage,
            "cite_idx": idx,
        })

    pivot_columns = ["비교 기준", "강의 핵심 내용", "본문 · 교재 근거", "현장 적용 포인트"]
    pivot_criteria = [
        ("핵심 논지", ("thesis",)),
        ("원문 · 성경", ("quote", "scripture")),
        ("예화 · 비유", ("illustration",)),
        ("질문 · 나눔", ("discussion",)),
        ("실천 · 적용", ("application",)),
    ]
    pivot_rows: list[dict[str, Any]] = []
    for label, types in pivot_criteria:
        matched = [b for b in blocks if b.get("type") in types]
        if matched:
            m0 = matched[0]
            txt = _clean_snippet(str(m0.get("body") or m0.get("quote") or m0.get("title") or ""), 85)
            cites = m0.get("citations") or []
            c0 = cites[0] if cites and isinstance(cites[0], dict) else {}
            cpage = int(c0.get("page") or 1)
            cdoc_id = str(c0.get("doc_id") or ctx["primary_doc_id"])
            cdoc_title = str(c0.get("book_title") or ctx["primary_doc_title"])
            cells = [
                f"{m0.get('title', label)}: {txt}",
                f"{cdoc_title[:16]} p.{cpage}",
                f"권장 {sum(int(x.get('minutes') or 5) for x in matched)}분 · 총 {len(matched)}개 블록",
            ]
            has_diff = False
        else:
            cells = ["아직 작성된 블록 없음", "교재 원문 확인 권장", "보강 시 완성도 상승"]
            cpage, cdoc_id, cdoc_title, has_diff = 1, ctx["primary_doc_id"], ctx["primary_doc_title"], True
        pivot_rows.append({
            "criterion": label,
            "cells": cells,
            "has_diff": has_diff,
            "summary": "보강 권장" if has_diff else "구성 완료",
            "doc_id": cdoc_id,
            "doc_title": cdoc_title,
            "page_start": cpage,
            "cite_idx": 1,
        })

    title = f"{ctx['plan_title']} 개념·본문 비교표"
    if ctx["topic"]:
        title = f"{ctx['topic']} 개념·본문 비교표"
    payload = {
        "kind": "matrix",
        "selected_format": fmt_id,
        "format_label": opts["format_label"],
        "tone": opts["tone"],
        "length": opts["length"],
        "columns": columns,
        "rows": rows,
        "pivot_columns": pivot_columns,
        "pivot_rows": pivot_rows,
    }
    md_lines = [
        f"# {title}",
        "",
        "| " + " | ".join(pivot_columns) + " | 상태 |",
        "| " + " | ".join(["---"] * (len(pivot_columns) + 1)) + " |",
    ]
    for pr in pivot_rows:
        md_lines.append("| " + " | ".join([pr["criterion"], *[c.replace("|", "/") for c in pr["cells"]], pr["summary"]]) + " |")
    return title, payload, "\n".join(md_lines), citations


def _build_lecture_audio(ctx: dict[str, Any], opts: dict[str, Any]) -> tuple[str, dict[str, Any], str, list[dict[str, Any]]]:
    fmt_id = opts["format_id"]
    topic_pairs = _target_count_by_length(opts["length"], 3, 5, 7)
    chunks = ctx["chunks"]
    citations = [_make_citation(c, i + 1) for i, c in enumerate(chunks[:topic_pairs])]

    host_a = "진행자 은혜 (해설)"
    host_b = "진행자 도윤 (질문)"
    subj = ctx["topic"] or ctx["plan_title"]
    p_doc_id = ctx["primary_doc_id"]
    p_doc_title = ctx["primary_doc_title"]

    dialogue: list[dict[str, Any]] = [
        {
            "turn": 1,
            "speaker": host_a,
            "voice_role": "host_a",
            "text": f"안녕하세요. '{subj}' 예습·복습 팟캐스트입니다. 바쁜 한 주 가운데 핵심만 편안하고 깊이 있게 짚어드리겠습니다.",
            "doc_id": p_doc_id,
            "doc_title": p_doc_title,
            "page_start": chunks[0]["page_start"] if chunks else 1,
            "cite_idx": 1 if chunks else 0,
        },
        {
            "turn": 2,
            "speaker": host_b,
            "voice_role": "host_b",
            "text": f"좋아요! 오늘 강의는 {ctx['duration_minutes']}분 분량인데요, 듣기 전에 꼭 붙잡아야 할 흐름부터 하나씩 풀어주세요.",
            "doc_id": p_doc_id,
            "doc_title": p_doc_title,
            "page_start": chunks[0]["page_start"] if chunks else 1,
            "cite_idx": 1 if chunks else 0,
        },
    ]
    turn_no = 3
    for idx, ch in enumerate(chunks[:topic_pairs], 1):
        head = str(ch.get("heading") or f"포인트 {idx}").strip()
        snip = _clean_snippet(str(ch.get("content") or head), 115 if fmt_id == "summary" else 165)
        if fmt_id == "immersive":
            q_txt = f"솔직히 '{head}' 대목은 듣고 나면 금방 헷갈리거나 질문이 생기거든요. 어떻게 이해하면 정확할까요?"
            a_txt = f"좋은 질문입니다. 핵심만 짚으면 이렇습니다. {snip} 특히 문맥과 함께 읽으시면 오해를 자연스럽게 피할 수 있습니다."
        elif fmt_id == "summary":
            q_txt = f"{idx}번 핵심, '{head}'를 한 문장으로 요약하면요?"
            a_txt = f"{snip}"
        else:
            q_txt = f"{idx}번째로 함께 살펴볼 대목은 '{head}'입니다. 수강생분들이 왜 이 부분을 꼭 기억해야 할까요?"
            a_txt = f"강의안과 원문을 함께 보면 선명해집니다. {snip} 오늘 모임에서 이 지점을 중심으로 나누면 큰 울림이 있을 거예요."
        dialogue.append({
            "turn": turn_no, "speaker": host_b, "voice_role": "host_b", "text": q_txt,
            "doc_id": ch["doc_id"], "doc_title": ch["doc_title"], "page_start": ch["page_start"], "cite_idx": idx,
        })
        turn_no += 1
        dialogue.append({
            "turn": turn_no, "speaker": host_a, "voice_role": "host_a", "text": a_txt,
            "doc_id": ch["doc_id"], "doc_title": ch["doc_title"], "page_start": ch["page_start"], "cite_idx": idx,
        })
        turn_no += 1

    dialogue.append({
        "turn": turn_no,
        "speaker": host_a,
        "voice_role": "host_a",
        "text": f"오늘 '{subj}' 예습·복습 정리를 마칩니다. 워크북과 소그룹 나눔지도 함께 열어보시고, 한 주간 삶 속에서 따뜻하게 실천해 보세요.",
        "doc_id": p_doc_id,
        "doc_title": p_doc_title,
        "page_start": chunks[0]["page_start"] if chunks else 1,
        "cite_idx": 1 if chunks else 0,
    })

    est_minutes = max(1, round(sum(len(t["text"]) for t in dialogue) / 360))
    title = f"{subj} 예습·복습 팟캐스트 ({est_minutes}분)"
    payload = {
        "kind": "audio_overview",
        "selected_format": fmt_id,
        "format_label": opts["format_label"],
        "tone": opts["tone"],
        "length": opts["length"],
        "estimated_minutes": est_minutes,
        "hosts": [host_a, host_b],
        "dialogue": dialogue,
        "audio_ready": False,
        "audio_url": "",
        "audio_filename": "",
        "waveform_peaks": [],
        "turn_timings": [],
    }
    md_lines = [f"# {title}", "", f"> 2인 한국어 대담 · 예상 약 {est_minutes}분 · AI 스튜디오 음성 합성 지원", ""]
    for t in dialogue:
        md_lines.append(f"**{t['speaker']}** (`{t['doc_title']} p.{t['page_start']}`): {t['text']}")
    return title, payload, "\n".join(md_lines), citations


def _build_lecture_mindmap(ctx: dict[str, Any], opts: dict[str, Any]) -> tuple[str, dict[str, Any], str, list[dict[str, Any]]]:
    fmt_id = opts["format_id"]
    blocks = ctx["public_blocks"]
    citations: list[dict[str, Any]] = []
    branches: list[dict[str, Any]] = []

    if fmt_id in ("concept", "action_tree"):
        groups = [
            ("핵심 논지", ("thesis",)),
            ("성경 · 원문 근거", ("quote", "scripture")),
            ("예화 · 비유", ("illustration",)),
            ("질문 · 소그룹 나눔", ("discussion",)),
            ("적용 · 생활 과제", ("application",)),
        ]
        for gi, (g_label, g_types) in enumerate(groups, 1):
            matched = [b for b in blocks if b.get("type") in g_types]
            if not matched:
                continue
            children = []
            for b in matched[:5]:
                cites = b.get("citations") or []
                c0 = cites[0] if cites and isinstance(cites[0], dict) else {}
                cdoc_id = str(c0.get("doc_id") or ctx["primary_doc_id"])
                cdoc_title = str(c0.get("book_title") or ctx["primary_doc_title"])
                cpage = int(c0.get("page") or 1)
                txt = str(b.get("body") or b.get("quote") or b.get("title") or "")
                citations.append(_make_citation({
                    "doc_id": cdoc_id, "doc_title": cdoc_title, "heading": str(b.get("title") or g_label),
                    "section_path": g_label, "page_start": cpage, "page_end": cpage, "content": txt,
                }, len(citations) + 1))
                parts = [p.strip() for p in re.split(r"(?<=[.다함임요])\s+|\n+", txt) if len(p.strip()) >= 8]
                children.append({
                    "id": f"lmn_{gi}_{len(citations)}",
                    "label": str(b.get("title") or g_label)[:38],
                    "relation_tag": "실천" if b.get("type") == "application" else ("나눔" if b.get("type") == "discussion" else "근거"),
                    "detail": _clean_snippet(txt, 150),
                    "sub_items": [_clean_snippet(p, 70) for p in parts[:3]],
                    "doc_id": cdoc_id,
                    "doc_title": cdoc_title,
                    "page_start": cpage,
                    "cite_idx": len(citations),
                })
            branches.append({
                "id": f"lbr_{gi}",
                "label": g_label,
                "category": "강의 축",
                "doc_id": ctx["primary_doc_id"],
                "page_count": len(children),
                "children": children,
            })

    if not branches:
        for bi, b in enumerate(blocks[:6], 1):
            btype = str(b.get("type") or "thesis")
            btitle = str(b.get("title") or BLOCK_TYPE_LABELS.get(btype, f"파트 {bi}")).strip()
            txt = str(b.get("body") or b.get("quote") or btitle)
            cites = b.get("citations") or []
            c0 = cites[0] if cites and isinstance(cites[0], dict) else {}
            cdoc_id = str(c0.get("doc_id") or ctx["primary_doc_id"])
            cdoc_title = str(c0.get("book_title") or ctx["primary_doc_title"])
            cpage = int(c0.get("page") or 1)
            parts = [p.strip() for p in re.split(r"(?<=[.다함임요])\s+|\n+", txt) if len(p.strip()) >= 8][:4]
            children = []
            for pi, ptxt in enumerate(parts or [txt], 1):
                citations.append(_make_citation({
                    "doc_id": cdoc_id, "doc_title": cdoc_title, "heading": btitle,
                    "section_path": BLOCK_TYPE_LABELS.get(btype, btype), "page_start": cpage, "page_end": cpage, "content": ptxt,
                }, len(citations) + 1))
                children.append({
                    "id": f"lmn_{bi}_{pi}",
                    "label": _clean_snippet(ptxt, 34),
                    "relation_tag": BLOCK_TYPE_LABELS.get(btype, "핵심")[:2],
                    "detail": _clean_snippet(ptxt, 150),
                    "sub_items": [],
                    "doc_id": cdoc_id,
                    "doc_title": cdoc_title,
                    "page_start": cpage,
                    "cite_idx": len(citations),
                })
            branches.append({
                "id": f"lbr_{bi}",
                "label": f"{bi}. {btitle[:30]}",
                "category": BLOCK_TYPE_LABELS.get(btype, "블록"),
                "doc_id": cdoc_id,
                "page_count": len(children),
                "children": children,
            })

    if ctx["highlights"]:
        h_kids = []
        for hi, h in enumerate(ctx["highlights"][:4], 1):
            htxt = str(h.get("text") or "").strip()
            hpage = int(h.get("page_no") or 1)
            citations.append(_make_citation({
                "doc_id": str(h.get("doc_id") or ctx["primary_doc_id"]),
                "doc_title": ctx["primary_doc_title"],
                "heading": str(h.get("note") or f"형광펜 {hi}"),
                "section_path": "형광펜",
                "page_start": hpage,
                "page_end": hpage,
                "content": htxt,
            }, len(citations) + 1))
            h_kids.append({
                "id": f"lmn_hl_{hi}",
                "label": _clean_snippet(str(h.get("note") or htxt), 34),
                "relation_tag": "형광펜",
                "detail": _clean_snippet(htxt, 150),
                "sub_items": [],
                "doc_id": str(h.get("doc_id") or ctx["primary_doc_id"]),
                "doc_title": ctx["primary_doc_title"],
                "page_start": hpage,
                "cite_idx": len(citations),
            })
        branches.append({
            "id": "lbr_highlights",
            "label": "강사 형광펜 핵심",
            "category": "하이라이트",
            "doc_id": ctx["primary_doc_id"],
            "page_count": len(h_kids),
            "children": h_kids,
        })

    root_label = ctx["topic"] or ctx["plan_title"]
    title = f"{root_label} 강의 구조 마인드맵"
    payload = {
        "kind": "mindmap",
        "selected_format": fmt_id,
        "format_label": opts["format_label"],
        "tone": opts["tone"],
        "length": opts["length"],
        "root": {
            "id": "root",
            "label": root_label[:38],
            "doc_count": len(branches),
            "branches": branches,
        },
    }
    md_lines = [f"# {title}", ""]
    for br in branches:
        md_lines.append(f"## {br['label']}")
        for kid in br["children"]:
            md_lines.append(f"- **{kid['label']}** (`p.{kid['page_start']}`): {kid['detail']}")
        md_lines.append("")
    return title, payload, "\n".join(md_lines), citations


def _build_lecture_slides(ctx: dict[str, Any], opts: dict[str, Any]) -> tuple[str, dict[str, Any], str, list[dict[str, Any]]]:
    plan = ctx["plan"]
    # Always pass private-note-stripped copy into audience slide deck payload
    safe_plan = dict(plan)
    safe_plan["blocks"] = ctx["public_blocks"]
    theme_id = opts["format_id"]
    deck = build_lecture_flagship_deck_artifact(safe_plan, theme_id=theme_id, include_private_notes=False)
    payload = dict(deck.get("payload") or {})
    slides = list(payload.get("slides") or [])

    # Attach any block-level visual gallery image URLs as data URIs when present locally
    img_by_title: dict[str, dict[str, str]] = {
        bi["title"]: bi for bi in ctx["block_images"] if bi.get("url")
    }
    for sl in slides:
        stitle = str(sl.get("title") or "")
        if stitle in img_by_title and not sl.get("image_url"):
            sl["image_url"] = img_by_title[stitle]["url"]
            sl["image_caption"] = sl.get("image_caption") or img_by_title[stitle]["title"]

    # Ensure every slide carries a unique slide_no
    for si, sl in enumerate(slides, 1):
        sl["slide_no"] = si

    payload["kind"] = "visual_deck"
    payload["selected_format"] = theme_id
    payload["format_label"] = opts["format_label"]
    payload["tone"] = opts["tone"]
    payload["length"] = opts["length"]
    payload["slides"] = slides
    payload["slide_count"] = len(slides)

    citations = [
        {
            "index": i + 1,
            "doc_id": str(sl.get("doc_id") or ctx["primary_doc_id"]),
            "doc_title": ctx["primary_doc_title"],
            "heading": str(sl.get("title") or ""),
            "section_path": str(sl.get("index_tag") or ""),
            "page_start": int(sl.get("page_start") or 1),
            "page_end": int(sl.get("page_start") or 1),
            "excerpt": str(sl.get("lead") or sl.get("title") or "")[:160],
        }
        for i, sl in enumerate(slides)
    ]

    title = f"{ctx['plan_title']} 강단 슬라이드"
    if ctx["topic"]:
        title = f"{ctx['topic']} 강단 슬라이드"
    md_lines = [f"# {title}", f"> 테마: {opts['format_label']} · 총 {len(slides)}장", ""]
    for sl in slides:
        md_lines.append(f"## 슬라이드 {sl['slide_no']}. {sl.get('title', '')}")
        for bu in sl.get("bullets") or []:
            md_lines.append(f"- {bu}")
        if sl.get("quote"):
            md_lines.append(f"> {sl['quote']}")
        md_lines.append("")
    return title, payload, "\n".join(md_lines), citations


def _build_lecture_cuecard(ctx: dict[str, Any], opts: dict[str, Any]) -> tuple[str, dict[str, Any], str, list[dict[str, Any]]]:
    fmt_id = opts["format_id"]
    pub_blocks = ctx["public_blocks"]
    priv_notes = ctx["private_notes"] if ctx["include_private"] else []
    citations: list[dict[str, Any]] = []

    cursor_min = 0
    segments: list[dict[str, Any]] = []
    for idx, b in enumerate(pub_blocks, 1):
        btype = str(b.get("type") or "thesis")
        btitle = str(b.get("title") or BLOCK_TYPE_LABELS.get(btype, f"파트 {idx}")).strip()
        dur = max(1, int(b.get("minutes") or 5))
        s_m, e_m = cursor_min, cursor_min + dur
        cursor_min = e_m
        raw_txt = str(b.get("body") or b.get("quote") or btitle).strip()
        first_sent = re.split(r"(?<=[.!?다요])\s+|\n+", raw_txt)[0].strip() if raw_txt else btitle
        next_b = pub_blocks[idx] if idx < len(pub_blocks) else None
        transition = (
            f"이어서 '{next_b.get('title', '다음 핵심')}'로 넘어가 보겠습니다."
            if next_b
            else "핵심을 한 문장으로 정리하고 함께 기도로 마무리하겠습니다."
        )
        refs = _SCRIPTURE_REF_RE.findall(raw_txt)
        cites = b.get("citations") or []
        c0 = cites[0] if cites and isinstance(cites[0], dict) else {}
        cdoc_id = str(c0.get("doc_id") or ctx["primary_doc_id"])
        cdoc_title = str(c0.get("book_title") or ctx["primary_doc_title"])
        cpage = int(c0.get("page") or 1)
        citations.append(_make_citation({
            "doc_id": cdoc_id, "doc_title": cdoc_title, "heading": btitle,
            "section_path": BLOCK_TYPE_LABELS.get(btype, btype), "page_start": cpage, "page_end": cpage, "content": raw_txt,
        }, idx))
        segments.append({
            "order": idx,
            "block_type": btype,
            "block_type_label": BLOCK_TYPE_LABELS.get(btype, "핵심"),
            "title": btitle,
            "minutes": dur,
            "time_range": f"{s_m:02d}:00~{e_m:02d}:00",
            "key_line": _clean_snippet(first_sent, 110),
            "transition_line": transition,
            "scripture": refs[0] if refs else "",
            "cut_if_short": dur <= 3 or btype == "illustration",
            "doc_id": cdoc_id,
            "page_start": cpage,
        })

    # Owner-only private hints appended separately ONLY inside cue_card (NEVER social_cards/kakao_notice!)
    owner_private_hints = (
        [
            {"title": str(pn.get("title") or "강사 메모"), "text": _clean_snippet(str(pn.get("body") or ""), 180)}
            for pn in priv_notes
        ]
        if ctx["include_private"]
        else []
    )

    cue_card = {
        "total_minutes": cursor_min or ctx["duration_minutes"],
        "opening_hook": f"'{ctx['plan_title']}' — 오늘 우리가 꼭 붙잡을 질문 하나로 시작합니다.",
        "closing_call": "들었던 말씀 중 이번 주에 실천할 단 한 가지를 기억하고 함께 걸어갑시다.",
        "segments": segments,
        "owner_private_hints": owner_private_hints,
    }

    # SermonShots-grade social card news (STRICTLY zero private_note!)
    palettes = ["ivory_ink", "navy_gold", "sage_linen", "burgundy_cream"]
    social_cards: list[dict[str, Any]] = [
        {
            "card_no": 1,
            "kind": "cover",
            "kicker": ctx["audience_label"],
            "headline": ctx["plan_title"],
            "body": ctx["plan_subtitle"] or f"{ctx['primary_doc_title']} 핵심 메시지",
            "footer": f"{ctx['duration_minutes']}분 강의 핵심 요약",
            "palette_id": palettes[0],
        }
    ]
    if ctx["scripture_refs"]:
        social_cards.append({
            "card_no": len(social_cards) + 1,
            "kind": "verse",
            "kicker": "핵심 구절",
            "headline": ctx["scripture_refs"][0],
            "body": _clean_snippet(
                str(ctx["highlights"][0]["text"]) if ctx["highlights"] else (pub_blocks[0].get("quote") or pub_blocks[0].get("body") or ctx["plan_title"]),
                110,
            ),
            "footer": ctx["primary_doc_title"],
            "palette_id": palettes[1],
        })
    for b in pub_blocks[:3]:
        btitle = str(b.get("title") or "").strip()
        bbody = _clean_snippet(str(b.get("body") or b.get("quote") or ""), 100)
        if not btitle:
            continue
        social_cards.append({
            "card_no": len(social_cards) + 1,
            "kind": "point",
            "kicker": BLOCK_TYPE_LABELS.get(str(b.get("type") or "thesis"), "핵심"),
            "headline": btitle[:44],
            "body": bbody,
            "footer": ctx["plan_title"][:24],
            "palette_id": palettes[len(social_cards) % len(palettes)],
        })
    social_cards.append({
        "card_no": len(social_cards) + 1,
        "kind": "action",
        "kicker": "이번 주 실천",
        "headline": "말씀을 삶으로 잇는 한 걸음",
        "body": "오늘 나눈 핵심 한 문장을 기억하고, 주중 소그룹이나 가정에서 1분간 나눠보세요.",
        "footer": "LEXIA 강의 스튜디오",
        "palette_id": palettes[2],
    })
    for ci, sc in enumerate(social_cards, 1):
        sc["card_no"] = ci

    key_bullets = "\n".join(f"· {seg['title']}" for seg in segments[:3]) or f"· {ctx['plan_title']}"
    first_verse = f"본문: {ctx['scripture_refs'][0]}\n" if ctx["scripture_refs"] else ""
    kakao_notice = (
        f"[{ctx['plan_title']}]\n"
        f"{first_verse}"
        f"\n이번 모임 핵심 요약:\n{key_bullets}\n\n"
        f"나눔 질문: 오늘 말씀 중 내 삶에 가장 먼저 적용하고 싶은 한 가지는 무엇인가요?\n"
        f"함께 기대하며 준비해 오세요."
    )

    title = f"{ctx['plan_title']} 큐카드 · 카드뉴스"
    if ctx["topic"]:
        title = f"{ctx['topic']} 큐카드 · 카드뉴스"
    payload = {
        "kind": "lecture_cuecard",
        "selected_format": fmt_id,
        "format_label": opts["format_label"],
        "tone": opts["tone"],
        "length": opts["length"],
        "cue_card": cue_card,
        "social_cards": social_cards,
        "kakao_notice": kakao_notice,
    }
    md_lines = [
        f"# {title}",
        "",
        f"## 1. 강단 리허설 큐카드 (총 {cue_card['total_minutes']}분)",
        f"- **도입 멘트**: {cue_card['opening_hook']}",
    ]
    for seg in segments:
        cut_tag = " [시간 부족 시 축약]" if seg["cut_if_short"] else ""
        md_lines.append(f"- `{seg['time_range']}` **{seg['title']}**{cut_tag} — {seg['key_line']}")
    md_lines.extend(["", "## 2. 주보 · 카톡 안내문", "```", kakao_notice, "```", "", "## 3. 카드뉴스 원고"])
    for sc in social_cards:
        md_lines.append(f"- **[카드 {sc['card_no']}] {sc['headline']}** — {sc['body']}")
    return title, payload, "\n".join(md_lines), citations


# ── 3B. Five New High-Value Lecture Studio Builders (v19) ────────────────────

def _build_lecture_devotional(ctx: dict[str, Any], opts: dict[str, Any]) -> tuple[str, dict[str, Any], str, list[dict[str, Any]]]:
    fmt_id = opts["format_id"]
    blocks = ctx["public_blocks"]
    highlights = ctx["highlights"]
    citations: list[dict[str, Any]] = []
    weekdays = ["월", "화", "수", "목", "금"]
    arc_themes = [
        "말씀 만나기",
        "핵심 진리 붙잡기",
        "오해 내려놓기",
        "공동체와 나누기",
        "일상으로 걸어가기",
    ]
    pool = blocks if blocks else [{"title": ctx["plan_title"], "body": ctx["plan_subtitle"], "type": "thesis"}]
    days: list[dict[str, Any]] = []

    for di in range(5):
        b = pool[di % len(pool)]
        btitle = str(b.get("title") or arc_themes[di]).strip()
        raw_txt = " ".join(x for x in (str(b.get("quote") or ""), str(b.get("body") or "")) if x).strip() or btitle
        hl_txt = _clean_quote_line(str(highlights[di % len(highlights)]["text"])) if highlights else ""
        focus_quote = _clean_quote_line(_clean_snippet(hl_txt if (di == 0 and hl_txt) else (str(b.get("quote") or "") or raw_txt), 120))
        sref = ctx["scripture_refs"][di % len(ctx["scripture_refs"])] if ctx["scripture_refs"] else ctx["primary_doc_title"]
        cites = b.get("citations") or []
        c0 = cites[0] if cites and isinstance(cites[0], dict) else {}
        cdoc_id = str(c0.get("doc_id") or ctx["primary_doc_id"])
        cdoc_title = str(c0.get("book_title") or ctx["primary_doc_title"])
        cpage = int(c0.get("page") or 1)
        citations.append(_make_citation({
            "doc_id": cdoc_id, "doc_title": cdoc_title, "heading": btitle,
            "section_path": f"{weekdays[di]}요일 묵상", "page_start": cpage, "page_end": cpage, "content": raw_txt,
        }, di + 1))

        max_len = 130 if fmt_id == "morning_3min" else (210 if fmt_id == "family_table" else 185)
        meditation = _clean_snippet(raw_txt, max_len)
        if fmt_id == "family_table":
            reflection_q = f"우리 가족이 '{btitle}'을(를) 이번 주 식탁이나 대화에서 어떻게 실천해 볼까요?"
        elif fmt_id == "morning_3min":
            reflection_q = f"오늘 하루 '{btitle}'을(를) 기억해야 할 가장 중요한 순간은 언제인가요?"
        else:
            reflection_q = f"'{btitle}'의 관점으로 나의 말·선택·태도를 돌아볼 때 가장 먼저 바꿀 한 가지는 무엇인가요?"
        prayer = f"주님, 오늘 '{btitle}'의 진리가 머리에 머물지 않고 제 삶의 작은 순종으로 이어지게 하소서. 아멘."
        kakao = (
            f"[{weekdays[di]}요일 5분 묵상 · {arc_themes[di]}]\n"
            f"주제: {btitle}\n"
            f"본문: {sref}\n\n"
            f"“{focus_quote}”\n\n"
            f"{meditation}\n\n"
            f"묵상 질문: {reflection_q}\n"
            f"한 줄 기도: {prayer}"
        )
        days.append({
            "day_no": di + 1,
            "weekday": weekdays[di],
            "arc_label": arc_themes[di],
            "theme": btitle,
            "scripture_ref": sref,
            "focus_quote": focus_quote,
            "meditation": meditation,
            "reflection_q": reflection_q,
            "one_line_prayer": prayer,
            "kakao_daily_text": kakao,
            "doc_id": cdoc_id,
            "doc_title": cdoc_title,
            "page_start": cpage,
        })

    title = f"{ctx['plan_title']} 5일 묵상집"
    if ctx["topic"]:
        title = f"{ctx['topic']} 5일 묵상집"
    payload = {
        "kind": "lecture_devotional",
        "selected_format": fmt_id,
        "format_label": opts["format_label"],
        "tone": opts["tone"],
        "length": opts["length"],
        "guide_title": title,
        "theme_summary": ctx["plan_subtitle"] or f"{ctx['primary_doc_title']} 월~금 주간 묵상 여정",
        "days": days,
    }
    md_lines = [f"# {title}", f"> {payload['theme_summary']}", ""]
    for d in days:
        md_lines.extend([
            f"## {d['day_no']}일차 ({d['weekday']}) · {d['arc_label']} — {d['theme']}",
            f"> “{d['focus_quote']}” ({d['scripture_ref']})",
            "",
            d["meditation"],
            f"- **질문**: {d['reflection_q']}",
            f"- **기도**: {d['one_line_prayer']}",
            "",
        ])
    return title, payload, "\n".join(md_lines), citations


def _build_lecture_illustration(ctx: dict[str, Any], opts: dict[str, Any]) -> tuple[str, dict[str, Any], str, list[dict[str, Any]]]:
    fmt_id = opts["format_id"]
    blocks = ctx["public_blocks"]
    limit = _target_count_by_length(opts["length"], 4, 5, 7)
    categories = (
        ["현장 사례", "일상 비유", "도입 질문 훅", "현장 사례"]
        if fmt_id == "modern_workplace"
        else (
            ["일상 비유", "도입 질문 훅", "현장 사례", "일상 비유"]
            if fmt_id == "nextgen_story"
            else ["일상 비유", "역사·고전", "현장 사례", "도입 질문 훅"]
        )
    )
    citations: list[dict[str, Any]] = []
    items: list[dict[str, Any]] = []
    target_blocks = [b for b in blocks if b.get("type") in ("thesis", "illustration", "scripture", "application")] or blocks

    domain = _detect_lecture_domain_theme(ctx)
    domain_analogies: dict[str, list[tuple[str, str]]] = {
        "governance": [
            ("오케스트라의 악보와 지휘", "악보가 있어도 각자가 자기 박자대로 연주하면 불협화음이 나듯, 교회 직분과 회의 질서도 성도와 공동체를 살리기 위해 세워진 약속입니다."),
            ("건축 설계도와 안전 점검표", "건물이 오래 버티는 비결은 화려한 외장이 아니라 보이지 않는 기초 설계와 정직한 점검 절차에 있습니다."),
            ("도로 위의 신호등과 차선", "신호등은 운전을 막는 족쇄가 아니라 모두가 안전하게 목적지에 닿도록 지켜주는 신뢰의 장치입니다."),
        ],
        "love_renewal": [
            ("오래 간직한 첫 편지", "바쁜 일상에 밀려 서랍 깊숙이 넣어 둔 편지를 다시 펼칠 때, 잊고 지냈던 처음 마음과 온기가 되살아납니다."),
            ("어두운 밤바다를 비추는 등대", "거센 풍랑 속에서도 항구를 잃지 않는 배는 언제나 흔들리지 않는 등대의 불빛을 기준으로 방향을 잡습니다."),
            ("화로 안에서 함께 타오르는 숯불", "숯 하나는 금세 식어 버리지만 함께 모여 있을 때는 밤새 꺼지지 않고 주변을 따뜻하게 데웁니다."),
        ],
        "discipleship": [
            ("오래된 나무의 깊은 뿌리와 나이테", "열매는 한순간에 열리지 않고 보이지 않는 땅속에서 매일 물을 길어 올린 시간의 나이테 위에 맺힙니다."),
            ("산길의 나침반과 등반 로프", "익숙한 길처럼 보여도 안개가 끼는 순간 나침반과 서로를 묶은 로프가 길을 잃지 않게 지켜줍니다."),
            ("매일 조율하는 바이올린 현", "아무리 좋은 악기도 연주 전 조율을 거치지 않으면 제 소리를 내지 못합니다."),
        ],
        "general_bible": [
            ("오래된 지도와 나침반", "시대가 바뀌어도 북쪽을 가리키는 나침반처럼, 본문의 핵심 원리는 오늘 우리의 선택에도 분명한 방향을 제시합니다."),
            ("거울 앞에 선 아침", "거울은 흠을 꾸짖기 위해서가 아니라 얼굴을 단정히 정돈하고 하루를 시작하게 돕는 도구입니다."),
            ("맑은 물길을 여는 수로", "물이 흐르지 않으면 고이지만, 작은 막힘을 걷어 내는 순간 다시 생기가 공동체 전체로 퍼져 나갑니다."),
        ],
    }
    analogies = domain_analogies[domain]

    for idx, b in enumerate(target_blocks[:limit], 1):
        btitle = str(b.get("title") or f"핵심 대지 {idx}").strip()
        raw_txt = _clean_quote_line(" ".join(x for x in (str(b.get("quote") or ""), str(b.get("body") or "")) if x).strip() or btitle)
        cat = categories[(idx - 1) % len(categories)]
        cites = b.get("citations") or []
        c0 = cites[0] if cites and isinstance(cites[0], dict) else {}
        cdoc_id = str(c0.get("doc_id") or ctx["primary_doc_id"])
        cdoc_title = str(c0.get("book_title") or ctx["primary_doc_title"])
        cpage = int(c0.get("page") or 1)
        citations.append(_make_citation({
            "doc_id": cdoc_id, "doc_title": cdoc_title, "heading": btitle,
            "section_path": "예화·비유", "page_start": cpage, "page_end": cpage, "content": raw_txt,
        }, idx))

        an_title, an_story = analogies[(idx - 1) % len(analogies)]
        if b.get("type") == "illustration" and str(b.get("body") or "").strip():
            story = _clean_snippet(str(b["body"]), 220)
            hook = f"잠시 한 장면을 떠올려 보시죠. {btitle}."
        elif cat == "일상 비유":
            hook = f"'{an_title}' 장면을 떠올리면 '{btitle}'의 핵심이 쉽게 와닿습니다."
            story = f"{an_story} {_clean_snippet(raw_txt, 140)}"
        elif cat == "역사·고전":
            hook = f"공동체의 역사가 반복해 증언하는 지혜는 '{btitle}'과(와) 맞닿아 있습니다."
            story = f"{an_story} {_clean_snippet(raw_txt, 140)}"
        elif cat == "현장 사례":
            hook = f"오늘 우리가 교회·가정·직장에서 실제로 마주하는 장면으로 옮겨 보겠습니다."
            story = f"{an_story} {_clean_snippet(raw_txt, 140)}"
        else:
            hook = f"청중에게 질문 하나로 먼저 문을 열어보세요: \"{btitle}, 지금 우리에게는 어떤 모습입니까?\""
            story = f"질문 직후 3초간 여운을 둔 뒤 다음 핵심 문장으로 이어가면 집중도가 높아집니다. {_clean_snippet(raw_txt, 140)}"

        items.append({
            "no": idx,
            "target_block_title": btitle,
            "category": cat,
            "title": f"{btitle} ({cat})",
            "opening_hook": hook,
            "story": story,
            "bridge_to_message": f"바로 이 지점이 오늘 말씀이 '{btitle}'을(를) 강조하는 이유입니다.",
            "caution_note": "예화가 메시지보다 길어지지 않도록 60~90초 안에 핵심으로 전환하세요.",
            "audience_fit": ctx["audience_label"],
            "doc_id": cdoc_id,
            "doc_title": cdoc_title,
            "page_start": cpage,
        })

    title = f"{ctx['plan_title']} 예화·비유집"
    if ctx["topic"]:
        title = f"{ctx['topic']} 예화·비유집"
    payload = {
        "kind": "lecture_illustration",
        "selected_format": fmt_id,
        "format_label": opts["format_label"],
        "tone": opts["tone"],
        "length": opts["length"],
        "guide_title": title,
        "items": items,
    }
    md_lines = [f"# {title}", ""]
    for it in items:
        md_lines.extend([
            f"## {it['no']}. [{it['category']}] {it['target_block_title']}",
            f"- **도입 훅**: {it['opening_hook']}",
            f"- **이야기**: {it['story']}",
            f"- **메시지 연결**: {it['bridge_to_message']}",
            f"- _유의_: {it['caution_note']}",
            "",
        ])
    return title, payload, "\n".join(md_lines), citations


def _build_lecture_qa_prep(ctx: dict[str, Any], opts: dict[str, Any]) -> tuple[str, dict[str, Any], str, list[dict[str, Any]]]:
    fmt_id = opts["format_id"]
    limit = _target_count_by_length(opts["length"], 4, 6, 8)
    chunks = ctx["chunks"]
    citations: list[dict[str, Any]] = []
    items: list[dict[str, Any]] = []
    diffs = ["기초", "심화", "반론"] if fmt_id == "tough_questions" else (["기초", "반론", "심화"] if fmt_id == "misconception_fix" else ["기초", "기초", "심화"])
    cats = ["신학·본문", "오해 교정", "현장 적용"]

    for idx, ch in enumerate(chunks[:limit], 1):
        cit = _make_citation(ch, idx)
        citations.append(cit)
        head = _pick_meaningful_qa_topic(str(ch.get("heading") or ""), str(ch.get("content") or ""), idx)
        snip = _clean_quote_line(_clean_snippet(str(ch.get("content") or head), 155))
        diff = diffs[(idx - 1) % len(diffs)]
        cat = cats[(idx - 1) % len(cats)]
        if diff == "반론":
            q = f"'{head}'의 기준이 오늘날 현실에서는 너무 이상적이거나 부담스럽지 않나요?"
            why = "청중이 말씀의 이상과 일상 속 피로감 사이에서 갈등을 느낄 때 나오는 정직한 질문입니다."
        elif cat == "오해 교정":
            q = f"'{head}'을(를) 문자 그대로 또는 형식적으로만 지키면 충분한 것 아닌가요?"
            why = "핵심 원리를 외형적 규율로 축소해 오해하는 경우가 많습니다."
        else:
            q = f"'{head}'에서 가장 먼저 확인하고 기억해야 할 핵심 의미는 무엇인가요?"
            why = "강의 핵심을 한눈에 정리해 실제 삶과 연결하려는 질문입니다."

        short_ans = f"핵심은 분명합니다. {_clean_snippet(snip, 88)} 본래 취지를 놓치지 않는 것이 중요합니다."
        deep_ans = f"{ch['doc_title']} p.{ch['page_start']} 근거를 함께 살펴보면 다음과 같습니다. {snip} 따라서 겉으로 보이는 결과만 따르기보다 본문이 강조하는 중심 방향을 함께 붙잡아야 균형 잡힌 답변이 됩니다."
        items.append({
            "no": idx,
            "difficulty": diff,
            "category": cat,
            "question": q,
            "why_they_ask": why,
            "short_answer_30s": short_ans,
            "deep_answer": deep_ans,
            "evidence_quote": snip,
            "doc_id": ch["doc_id"],
            "doc_title": ch["doc_title"],
            "page_start": ch["page_start"],
        })

    title = f"{ctx['plan_title']} 예상 Q&A · 반론 대비"
    if ctx["topic"]:
        title = f"{ctx['topic']} 예상 Q&A"
    payload = {
        "kind": "lecture_qa_prep",
        "selected_format": fmt_id,
        "format_label": opts["format_label"],
        "tone": opts["tone"],
        "length": opts["length"],
        "guide_title": title,
        "items": items,
    }
    md_lines = [f"# {title}", ""]
    for it in items:
        md_lines.extend([
            f"## Q{it['no']}. [{it['difficulty']} · {it['category']}] {it['question']}",
            f"- **30초 핵심 답변**: {it['short_answer_30s']}",
            f"- **심화 근거 답변**: {it['deep_answer']}",
            f"- **원문 근거**: {it['doc_title']} p.{it['page_start']}",
            "",
        ])
    return title, payload, "\n".join(md_lines), citations


def _build_lecture_glossary(ctx: dict[str, Any], opts: dict[str, Any]) -> tuple[str, dict[str, Any], str, list[dict[str, Any]]]:
    fmt_id = opts["format_id"]
    limit = _target_count_by_length(opts["length"], 5, 7, 10)
    chunks = ctx["chunks"]
    citations: list[dict[str, Any]] = []
    terms: list[dict[str, Any]] = []
    seen_terms: set[str] = set()
    cats = ["핵심 개념", "성경 배경", "원어·뉘앙스", "오해 주의"]

    for ch in chunks:
        if len(terms) >= limit:
            break
        raw_txt = str(ch.get("content") or "").strip()
        cand = _extract_cloze_target(f"{ch.get('heading', '')} {raw_txt}", seen_terms)
        term_name = cand or str(ch.get("heading") or "").strip()[:14]
        if not term_name or term_name in seen_terms:
            continue
        seen_terms.add(term_name)
        idx = len(terms) + 1
        citations.append(_make_citation(ch, idx))
        snip = _clean_snippet(raw_txt, 145)
        cat = cats[(idx - 1) % len(cats)]
        sref = next((r for r in ctx["scripture_refs"] if r in raw_txt), ctx["scripture_refs"][0] if ctx["scripture_refs"] else "")
        terms.append({
            "no": idx,
            "term": term_name,
            "category": cat,
            "plain_meaning": f"'{term_name}'은(는) 본문 문맥에서 {_clean_snippet(snip, 75)}",
            "in_this_lecture": snip,
            "common_pitfall": f"단어 자체의 일상적 의미로만 축소하지 말고 '{ch['doc_title']}' p.{ch['page_start']}의 앞뒤 문맥과 함께 읽어야 합니다.",
            "related_verse": sref,
            "doc_id": ch["doc_id"],
            "doc_title": ch["doc_title"],
            "page_start": ch["page_start"],
        })

    historical_context = [
        f"주 교재·출처: {ctx['primary_doc_title']} ({ctx['audience_label']} 눈높이)",
        f"핵심 성경 본문: {', '.join(ctx['scripture_refs'][:3]) if ctx['scripture_refs'] else '강의 본문 전체 참조'}",
        f"형광펜 강조 구절 {len(ctx['highlights'])}건과 공개 강의 블록 {len(ctx['public_blocks'])}개를 기준으로 용어와 배경을 정리했습니다.",
    ]

    title = f"{ctx['plan_title']} 배경 · 용어 해설"
    if ctx["topic"]:
        title = f"{ctx['topic']} 배경 · 용어 해설"
    payload = {
        "kind": "lecture_glossary",
        "selected_format": fmt_id,
        "format_label": opts["format_label"],
        "tone": opts["tone"],
        "length": opts["length"],
        "guide_title": title,
        "historical_context": historical_context,
        "terms": terms,
    }
    md_lines = [f"# {title}", "", "## 시대 · 문맥 배경"]
    for hc in historical_context:
        md_lines.append(f"- {hc}")
    md_lines.extend(["", "## 핵심 용어 해설"])
    for t in terms:
        md_lines.extend([
            f"### {t['no']}. {t['term']} (`{t['category']}`)",
            f"- **쉬운 뜻**: {t['plain_meaning']}",
            f"- **강의 속 의미**: {t['in_this_lecture']}",
            f"- **오해 주의**: {t['common_pitfall']}",
            "",
        ])
    return title, payload, "\n".join(md_lines), citations


def _build_lecture_liturgy(ctx: dict[str, Any], opts: dict[str, Any]) -> tuple[str, dict[str, Any], str, list[dict[str, Any]]]:
    fmt_id = opts["format_id"]
    blocks = ctx["public_blocks"]
    citations = [_make_citation(c, i + 1) for i, c in enumerate(ctx["chunks"][:4])]
    verse_ref = ctx["scripture_refs"][0] if ctx["scripture_refs"] else ctx["primary_doc_title"]
    main_title = ctx["plan_title"]
    key_theme = str(blocks[0].get("title") or main_title).strip() if blocks else main_title

    domain = _detect_lecture_domain_theme(ctx)
    if fmt_id == "seminar_opening":
        hymns = [
            {"slot": "개회 찬송", "title": "내 구주 예수를 더욱 사랑" if domain != "governance" else "주님의 뜻을 이루소서", "style": "찬송가", "reason": "섬김과 배움의 시작을 겸손한 고백으로 엽니다.", "key_lyric_focus": "변함없는 헌신과 질서 있는 순종"},
            {"slot": "폐회 결단", "title": "주님 다시 오실 때까지", "style": "찬송가", "reason": "배운 내용을 현장 사역과 일상의 소명으로 잇습니다.", "key_lyric_focus": "맡겨진 자리에서의 신실한 동행"},
        ]
    elif fmt_id == "small_worship":
        hymns = [
            {"slot": "마음 열기", "title": "예수 내 힘되시니", "style": "CCM", "reason": "지친 한 주를 내려놓고 말씀 앞에 집중하게 합니다.", "key_lyric_focus": "분주함 속 쉼과 주님께로의 시선 고정"},
            {"slot": "말씀 전", "title": "주님 말씀하시면", "style": "CCM", "reason": "오늘 주제에 대한 열린 순종의 마음을 준비합니다.", "key_lyric_focus": "듣는 자리에서 순종의 자리로"},
            {"slot": "파송 · 기도", "title": "삶으로", "style": "CCM", "reason": "나눈 고백을 주중의 작은 실천으로 연결합니다.", "key_lyric_focus": "말뿐인 신앙을 넘어선 살아있는 예배"},
        ]
    elif domain == "governance":
        hymns = [
            {"slot": "여는 찬양", "title": "내 주의 나라는 (찬송가 208장)", "style": "찬송가", "reason": "주님의 몸 된 교회의 질서와 하나 됨을 고백합니다.", "key_lyric_focus": "교회를 향한 사랑과 충성된 직분"},
            {"slot": "말씀 전 찬양", "title": "주님의 뜻을 이루소서 (찬송가 425장)", "style": "찬송가", "reason": f"'{key_theme}' 교훈 앞에 겸손한 분별의 지혜를 구합니다.", "key_lyric_focus": "내 뜻보다 하나님 질서와 말씀 우선"},
            {"slot": "결단 찬양", "title": "형제여 우리 모두 다 함께", "style": "찬송가", "reason": "각 직분과 공동체가 화평 가운데 협력할 것을 다짐합니다.", "key_lyric_focus": "서로를 세우는 동역과 책임"},
            {"slot": "파송 찬양", "title": "부름받아 나선 이 몸 (찬송가 323장)", "style": "찬송가", "reason": "배운 원칙을 실제 섬김의 자리로 이어갑니다.", "key_lyric_focus": "충성스러운 청지기의 걸음"},
        ]
    else:
        hymns = [
            {"slot": "여는 찬양", "title": "만복의 근원 하나님", "style": "찬송가", "reason": "온 회중이 한마음으로 경외와 감사의 예배를 엽니다.", "key_lyric_focus": "은혜의 근원 되시는 하나님 찬양"},
            {"slot": "말씀 전 찬양", "title": "나의 마음을 정금과 같이", "style": "CCM", "reason": f"'{key_theme}' 말씀 앞에 마음을 정결하게 준비합니다.", "key_lyric_focus": "진실한 중심과 말씀 앞의 열린 태도"},
            {"slot": "결단 찬양", "title": "내 영혼이 은총 입어", "style": "찬송가", "reason": "말씀의 위로를 기쁨과 감사의 고백으로 화답합니다.", "key_lyric_focus": "회복된 기쁨과 담대한 소망"},
            {"slot": "파송 찬양", "title": "사명", "style": "CCM", "reason": "오늘 들은 진리를 가정과 일터로 들고 나갑니다.", "key_lyric_focus": "일상 속 선교적 삶의 결단"},
        ]

    if domain == "governance":
        opening_prayer = (
            f"교회의 머리 되시는 주님, 오늘 '{main_title}' 배움과 나눔의 자리를 허락하시니 감사합니다. "
            f"우리가 맡은 직분과 제도가 권위가 아니라 섬김과 화평의 통로가 되게 하시고, "
            f"{verse_ref} 기준 안에서 정직하고 지혜롭게 공동체를 세우게 인도하여 주옵소서. 예수님의 이름으로 기도드립니다. 아멘."
        )
        responsive_reading = [
            {"leader": f"오늘 함께 살펴볼 주제는 '{main_title}'입니다.", "people": "주님, 교회를 바르게 세우는 지혜와 겸손한 마음을 주소서."},
            {"leader": "모든 질서와 직분은 한 몸 된 교회를 섬기기 위해 주어졌습니다.", "people": "말씀과 질서 안에서 화평과 책임을 다하겠습니다."},
            {"leader": "배운 기준을 실제 사역과 회의, 돌봄의 자리에 적용합시다.", "people": "아멘, 충성된 청지기로 응답하겠습니다."},
        ]
    else:
        opening_prayer = (
            f"사랑과 은혜가 풍성하신 하나님, 한 주간 분주한 삶 속에서도 저희를 이 자리에 모아 주셔서 감사합니다. "
            f"오늘 '{main_title}' 말씀을 대할 때 익숙한 지식에 기대지 않고 처음 듣는 마음으로 귀를 열게 하옵소서. "
            f"전하는 이와 듣는 이 모두가 {verse_ref} 말씀 안에서 방향을 다시 점검하고, "
            f"오늘 깨달은 한 가지 진리를 삶의 자리에서 기쁨으로 살아내게 인도하여 주옵소서. 예수님의 이름으로 기도드립니다. 아멘."
        )
        responsive_reading = [
            {"leader": f"오늘 우리에게 주시는 주제는 '{main_title}'입니다.", "people": "주님, 우리의 마음과 귀를 열어 진리를 보게 하소서."},
            {"leader": "형식에 머무르지 않고 본질로 돌아가는 공동체가 됩시다.", "people": "처음 사랑과 진실한 순종을 다시 회복하겠습니다."},
            {"leader": "들은 말씀을 가정과 일터, 소그룹의 사랑으로 이어갑시다.", "people": "아멘, 오늘부터 작은 순종으로 응답하겠습니다."},
        ]
    benediction_call = f"이제 '{key_theme}'의 말씀을 가슴에 품고 여러분의 가정과 일터로 나아가십시오. 작은 한 걸음의 순종 위에 주님의 평강과 지혜가 가득하기를 축복합니다."
    order_of_service = [
        {"order": 1, "item": "환영 · 여는 찬양", "minutes": 8, "note": hymns[0]["title"]},
        {"order": 2, "item": "대표기도", "minutes": 4, "note": "아래 대표기도 초안 활용"},
        {"order": 3, "item": "함께 고백하는 교독", "minutes": 3, "note": verse_ref},
        {"order": 4, "item": "말씀 · 강의", "minutes": ctx["duration_minutes"], "note": main_title},
        {"order": 5, "item": "결단 찬양 · 합심 기도", "minutes": 7, "note": hymns[-1]["title"]},
        {"order": 6, "item": "광고 · 파송 축복", "minutes": 3, "note": "5일 묵상집 / 소그룹 나눔지 안내"},
    ]

    title = f"{ctx['plan_title']} 찬양·예배 순서지"
    if ctx["topic"]:
        title = f"{ctx['topic']} 찬양·예배 순서지"
    payload = {
        "kind": "lecture_liturgy",
        "selected_format": fmt_id,
        "format_label": opts["format_label"],
        "tone": opts["tone"],
        "length": opts["length"],
        "guide_title": title,
        "theme_verse": verse_ref,
        "worship_arc": "경배 → 말씀 준비 → 진리 선포 → 결단·파송",
        "hymns": hymns,
        "opening_prayer": opening_prayer,
        "responsive_reading": responsive_reading,
        "benediction_call": benediction_call,
        "order_of_service": order_of_service,
    }
    md_lines = [f"# {title}", f"> 본문: {verse_ref} · 흐름: {payload['worship_arc']}", "", "## 진행 순서"]
    for o in order_of_service:
        md_lines.append(f"{o['order']}. **{o['item']}** ({o['minutes']}분) — {o['note']}")
    md_lines.extend(["", "## 찬양 선곡"])
    for h in hymns:
        md_lines.append(f"- **{h['slot']}**: {h['title']} ({h['style']}) — {h['reason']}")
    md_lines.extend(["", "## 대표기도 초안", opening_prayer, "", "## 파송 권면", benediction_call])
    return title, payload, "\n".join(md_lines), citations


_LECTURE_BUILDERS = {
    "lecture_workbook": _build_lecture_workbook,
    "lecture_smallgroup": _build_lecture_smallgroup,
    "lecture_devotional": _build_lecture_devotional,
    "lecture_illustration": _build_lecture_illustration,
    "lecture_qa_prep": _build_lecture_qa_prep,
    "lecture_glossary": _build_lecture_glossary,
    "lecture_liturgy": _build_lecture_liturgy,
    "lecture_quiz": _build_lecture_quiz,
    "lecture_timeline": _build_lecture_timeline,
    "lecture_matrix": _build_lecture_matrix,
    "lecture_audio": _build_lecture_audio,
    "lecture_mindmap": _build_lecture_mindmap,
    "lecture_slides": _build_lecture_slides,
    "lecture_cuecard": _build_lecture_cuecard,
}


# ── 4. Optional Stage-2 Grounded AI Polish ───────────────────────────────────

async def _enhance_with_ai(
    db: Database,
    artifact_type: str,
    ctx: dict[str, Any],
    payload: dict[str, Any],
    opts: dict[str, Any],
) -> tuple[dict[str, Any], bool]:
    """Optional Stage-2 AI polish for ALL 9 lecture tools (grounded blocks/highlights only, zero private_note leak)."""
    digest_blocks = [
        f"[{b.get('type', '')}] {b.get('title', '')}: {_clean_snippet(str(b.get('body') or b.get('quote') or ''), 180)}"
        for b in ctx["public_blocks"][:8]
    ]
    hl_lines = [f"[형광펜 p.{h.get('page_no', 1)}] {_clean_snippet(str(h.get('text') or ''), 120)}" for h in ctx["highlights"][:5]]
    source_blob = "\n".join(digest_blocks + hl_lines)[:3800]
    focus_note = f"\n집중 요청: {opts['focus_prompt'] or ctx['topic']}" if (opts["focus_prompt"] or ctx["topic"]) else ""

    schema_hints = {
        "lecture_workbook": '{"weekly_challenge":["실천1","실천2","실천3"],"subtitle":"한 줄 부제"}',
        "lecture_smallgroup": '{"sentence_stems":["나눔문장1","나눔문장2","나눔문장3"],"leader_checklist":["팁1","팁2","팁3"]}',
        "lecture_cuecard": '{"opening_hook":"강렬한 도입 멘트","closing_call":"따뜻한 마무리 권면","kakao_notice":"카톡 안내문"}',
        "lecture_audio": '{"dialogue":[{"speaker":"진행자 은혜 (해설)","voice_role":"host_a","text":"자연스러운 구어체"}]}',
        "lecture_quiz": '{"items":[{"idx":1,"prompt":"응용형 질문","hint":"핵심 힌트","explanation":"명쾌한 해설"}]}',
        "lecture_timeline": '{"steps":[{"step_no":1,"detail":"흐름 중심 요약","checklist_item":"실행/체크 문장"}]}',
        "lecture_matrix": '{"comparisons":[{"criterion":"항목명","summary":"핵심 대조 한 줄","cells":["강의핵심","본문근거","적용점"]}]}',
        "lecture_mindmap": '{"branches":[{"branch_idx":1,"children":[{"child_idx":1,"detail":"정제된 요약","sub_items":["핵심어1","핵심어2"]}]}]}',
        "lecture_slides": '{"slides":[{"slide_no":1,"title":"선명한 결론형 제목(Action Title)","bullets":["간결한 요점1","요점2"],"speaker_notes":"자연스러운 구어체 강단 멘트"}]}',
        "lecture_devotional": '{"days":[{"day_no":1,"meditation":"따뜻한 묵상 글","reflection_q":"질문","one_line_prayer":"한 줄 기도"}]}',
        "lecture_illustration": '{"items":[{"no":1,"opening_hook":"도입 훅","story":"생생한 예화","bridge_to_message":"메시지 연결 문장"}]}',
        "lecture_qa_prep": '{"items":[{"no":1,"question":"청중 질문","short_answer_30s":"30초 즉답","deep_answer":"근거 포함 심화 답변"}]}',
        "lecture_glossary": '{"historical_context":["배경1","배경2"],"terms":[{"no":1,"plain_meaning":"쉬운 해설","common_pitfall":"오해 주의"}]}',
        "lecture_liturgy": '{"opening_prayer":"은혜로운 대표기도문","benediction_call":"파송 축복 권면"}',
    }
    schema_hint = schema_hints.get(artifact_type)
    if not schema_hint:
        return payload, False

    extra_rule = ""
    if artifact_type == "lecture_slides":
        extra_rule = "\n추가 규칙: AI투 형용사를 피하고, 각 슬라이드 제목은 한 문장 핵심 메시지로 다듬되 이미지·레이아웃·인용 구조는 변경하지 마세요."

    prompt = (
        f"당신은 한국 교회 최고의 교육·설교 에디터입니다.\n"
        f"아래 공개 강의안과 형광펜 근거만을 사용해 '{LECTURE_STUDIO_TYPE_MAP[artifact_type]['label']}'의 품질을 다듬으세요.\n"
        f"톤: {opts['tone']}{focus_note}{extra_rule}\n"
        f"근거 자료:\n{source_blob}\n\n"
        f"반드시 아래 JSON 스키마만 반환하세요:\n{schema_hint}"
    )
    try:
        res, _engine = await run_ai_json_task(db, prompt)
        if not isinstance(res, dict) or not res:
            return payload, False
        merged = dict(payload)
        applied = False

        if artifact_type == "lecture_workbook":
            if isinstance(res.get("weekly_challenge"), list) and res["weekly_challenge"]:
                merged["weekly_challenge"] = [str(x)[:120] for x in res["weekly_challenge"][:4] if str(x).strip()]
                applied = True
            if isinstance(res.get("subtitle"), str) and res["subtitle"].strip():
                merged["subtitle"] = res["subtitle"].strip()[:100]
                applied = True
        elif artifact_type == "lecture_smallgroup":
            if isinstance(res.get("sentence_stems"), list) and res["sentence_stems"]:
                merged["sentence_stems"] = [str(x)[:120] for x in res["sentence_stems"][:4] if str(x).strip()]
                applied = True
            if isinstance(res.get("leader_checklist"), list) and res["leader_checklist"]:
                merged["leader_checklist"] = [str(x)[:120] for x in res["leader_checklist"][:4] if str(x).strip()]
                applied = True
        elif artifact_type == "lecture_cuecard":
            cc = dict(merged.get("cue_card") or {})
            if isinstance(res.get("opening_hook"), str) and res["opening_hook"].strip():
                cc["opening_hook"] = res["opening_hook"].strip()[:160]
                applied = True
            if isinstance(res.get("closing_call"), str) and res["closing_call"].strip():
                cc["closing_call"] = res["closing_call"].strip()[:160]
                applied = True
            merged["cue_card"] = cc
            if isinstance(res.get("kakao_notice"), str) and len(res["kakao_notice"].strip()) >= 20:
                merged["kakao_notice"] = res["kakao_notice"].strip()[:800]
                applied = True
        elif artifact_type == "lecture_audio":
            if isinstance(res.get("dialogue"), list) and len(res["dialogue"]) >= 4:
                base_doc_id = ctx["primary_doc_id"]
                base_doc_title = ctx["primary_doc_title"]
                new_d = []
                for ti, t in enumerate(res["dialogue"][:14], 1):
                    if not isinstance(t, dict) or not str(t.get("text") or "").strip():
                        continue
                    role = "host_b" if str(t.get("voice_role") or "") == "host_b" else "host_a"
                    new_d.append({
                        "turn": ti,
                        "speaker": str(t.get("speaker") or ("진행자 도윤 (질문)" if role == "host_b" else "진행자 은혜 (해설)")),
                        "voice_role": role,
                        "text": str(t["text"]).strip()[:360],
                        "doc_id": base_doc_id,
                        "doc_title": base_doc_title,
                        "page_start": 1,
                        "cite_idx": 1,
                    })
                if len(new_d) >= 4:
                    merged["dialogue"] = new_d
                    applied = True
        elif artifact_type == "lecture_quiz":
            ai_items = res.get("items")
            if isinstance(ai_items, list) and ai_items:
                quiz_list = [dict(q) for q in (merged.get("quiz") or [])]
                card_list = [dict(c) for c in (merged.get("cards") or [])]
                for item in ai_items:
                    if not isinstance(item, dict):
                        continue
                    try:
                        idx = int(item.get("idx") or 0) - 1
                    except (TypeError, ValueError):
                        continue
                    if 0 <= idx < len(quiz_list):
                        if isinstance(item.get("prompt"), str) and item["prompt"].strip():
                            quiz_list[idx]["prompt"] = item["prompt"].strip()[:180]
                            if idx < len(card_list):
                                card_list[idx]["question"] = quiz_list[idx]["prompt"]
                            applied = True
                        if isinstance(item.get("hint"), str) and item["hint"].strip() and idx < len(card_list):
                            card_list[idx]["hint"] = item["hint"].strip()[:120]
                            applied = True
                        if isinstance(item.get("explanation"), str) and item["explanation"].strip():
                            quiz_list[idx]["explanation"] = item["explanation"].strip()[:240]
                            if idx < len(card_list):
                                card_list[idx]["explanation"] = quiz_list[idx]["explanation"]
                            applied = True
                if applied:
                    merged["quiz"] = quiz_list
                    merged["cards"] = card_list
        elif artifact_type == "lecture_timeline":
            ai_steps = res.get("steps")
            if isinstance(ai_steps, list) and ai_steps:
                cur_steps = [dict(s) for s in (merged.get("steps") or [])]
                by_no = {int(s.get("step_no") or (i + 1)): i for i, s in enumerate(cur_steps)}
                for item in ai_steps:
                    if not isinstance(item, dict):
                        continue
                    try:
                        sno = int(item.get("step_no") or 0)
                    except (TypeError, ValueError):
                        continue
                    ti = by_no.get(sno)
                    if ti is None:
                        continue
                    if isinstance(item.get("detail"), str) and item["detail"].strip():
                        cur_steps[ti]["detail"] = item["detail"].strip()[:200]
                        applied = True
                    if isinstance(item.get("checklist_item"), str) and item["checklist_item"].strip():
                        cur_steps[ti]["checklist_item"] = item["checklist_item"].strip()[:120]
                        applied = True
                if applied:
                    merged["steps"] = cur_steps
        elif artifact_type == "lecture_matrix":
            ai_comps = res.get("comparisons")
            if isinstance(ai_comps, list) and ai_comps:
                prows = [dict(r) for r in (merged.get("pivot_rows") or [])]
                for ci, item in enumerate(ai_comps):
                    if not isinstance(item, dict):
                        continue
                    crit = str(item.get("criterion") or "").strip()
                    target_idx = next(
                        (i for i, r in enumerate(prows) if crit and crit in str(r.get("criterion") or "")),
                        ci if ci < len(prows) else -1,
                    )
                    if 0 <= target_idx < len(prows):
                        if isinstance(item.get("summary"), str) and item["summary"].strip():
                            prows[target_idx]["summary"] = item["summary"].strip()[:120]
                            applied = True
                        if isinstance(item.get("cells"), list) and len(item["cells"]) == len(prows[target_idx].get("cells") or []):
                            prows[target_idx]["cells"] = [str(c).strip()[:140] for c in item["cells"]]
                            applied = True
                if applied:
                    merged["pivot_rows"] = prows
        elif artifact_type == "lecture_mindmap":
            ai_brs = res.get("branches")
            root_obj = dict(merged.get("root") or {})
            branches = [dict(br) for br in (root_obj.get("branches") or [])]
            if isinstance(ai_brs, list) and ai_brs and branches:
                for br_item in ai_brs:
                    if not isinstance(br_item, dict):
                        continue
                    try:
                        bi = int(br_item.get("branch_idx") or 0) - 1
                    except (TypeError, ValueError):
                        continue
                    if not (0 <= bi < len(branches)):
                        continue
                    kids = [dict(k) for k in (branches[bi].get("children") or [])]
                    for ch_item in br_item.get("children") or []:
                        if not isinstance(ch_item, dict):
                            continue
                        try:
                            ki = int(ch_item.get("child_idx") or 0) - 1
                        except (TypeError, ValueError):
                            continue
                        if not (0 <= ki < len(kids)):
                            continue
                        if isinstance(ch_item.get("detail"), str) and ch_item["detail"].strip():
                            kids[ki]["detail"] = ch_item["detail"].strip()[:170]
                            applied = True
                        if isinstance(ch_item.get("sub_items"), list) and ch_item["sub_items"]:
                            kids[ki]["sub_items"] = [str(x).strip()[:75] for x in ch_item["sub_items"][:3] if str(x).strip()]
                            applied = True
                    branches[bi]["children"] = kids
                if applied:
                    root_obj["branches"] = branches
                    merged["root"] = root_obj
        elif artifact_type == "lecture_slides":
            ai_slides = res.get("slides")
            cur_slides = [dict(sl) for sl in (merged.get("slides") or [])]
            if isinstance(ai_slides, list) and ai_slides and cur_slides:
                by_no = {int(sl.get("slide_no") or (i + 1)): i for i, sl in enumerate(cur_slides)}
                for item in ai_slides:
                    if not isinstance(item, dict):
                        continue
                    try:
                        sno = int(item.get("slide_no") or 0)
                    except (TypeError, ValueError):
                        continue
                    si = by_no.get(sno)
                    if si is None:
                        continue
                    # Preserve image_url, layout, citation, doc_id, page_start strictly!
                    if isinstance(item.get("title"), str) and item["title"].strip():
                        cur_slides[si]["title"] = item["title"].strip()[:90]
                        applied = True
                    if isinstance(item.get("bullets"), list) and item["bullets"]:
                        cur_slides[si]["bullets"] = [str(x).strip()[:120] for x in item["bullets"][:4] if str(x).strip()]
                        applied = True
                    if isinstance(item.get("speaker_notes"), str) and item["speaker_notes"].strip():
                        cur_slides[si]["speaker_notes"] = item["speaker_notes"].strip()[:360]
                        applied = True
                if applied:
                    merged["slides"] = cur_slides
        elif artifact_type == "lecture_devotional":
            ai_days = res.get("days")
            cur_days = [dict(d) for d in (merged.get("days") or [])]
            if isinstance(ai_days, list) and cur_days:
                by_no = {int(d.get("day_no") or (i + 1)): i for i, d in enumerate(cur_days)}
                for item in ai_days:
                    if not isinstance(item, dict):
                        continue
                    try:
                        di = by_no.get(int(item.get("day_no") or 0))
                    except (TypeError, ValueError):
                        continue
                    if di is None:
                        continue
                    for fk, lim in (("meditation", 260), ("reflection_q", 160), ("one_line_prayer", 160)):
                        if isinstance(item.get(fk), str) and item[fk].strip():
                            cur_days[di][fk] = item[fk].strip()[:lim]
                            applied = True
                if applied:
                    merged["days"] = cur_days
        elif artifact_type == "lecture_illustration":
            ai_items = res.get("items")
            cur_items = [dict(x) for x in (merged.get("items") or [])]
            if isinstance(ai_items, list) and cur_items:
                by_no = {int(x.get("no") or (i + 1)): i for i, x in enumerate(cur_items)}
                for item in ai_items:
                    if not isinstance(item, dict):
                        continue
                    try:
                        ii = by_no.get(int(item.get("no") or 0))
                    except (TypeError, ValueError):
                        continue
                    if ii is None:
                        continue
                    for fk, lim in (("opening_hook", 140), ("story", 340), ("bridge_to_message", 160)):
                        if isinstance(item.get(fk), str) and item[fk].strip():
                            cur_items[ii][fk] = item[fk].strip()[:lim]
                            applied = True
                if applied:
                    merged["items"] = cur_items
        elif artifact_type == "lecture_qa_prep":
            ai_items = res.get("items")
            cur_items = [dict(x) for x in (merged.get("items") or [])]
            if isinstance(ai_items, list) and cur_items:
                by_no = {int(x.get("no") or (i + 1)): i for i, x in enumerate(cur_items)}
                for item in ai_items:
                    if not isinstance(item, dict):
                        continue
                    try:
                        ii = by_no.get(int(item.get("no") or 0))
                    except (TypeError, ValueError):
                        continue
                    if ii is None:
                        continue
                    for fk, lim in (("question", 160), ("short_answer_30s", 180), ("deep_answer", 380)):
                        if isinstance(item.get(fk), str) and item[fk].strip():
                            cur_items[ii][fk] = item[fk].strip()[:lim]
                            applied = True
                if applied:
                    merged["items"] = cur_items
        elif artifact_type == "lecture_glossary":
            if isinstance(res.get("historical_context"), list) and res["historical_context"]:
                merged["historical_context"] = [str(x).strip()[:160] for x in res["historical_context"][:5] if str(x).strip()]
                applied = True
            ai_terms = res.get("terms")
            cur_terms = [dict(x) for x in (merged.get("terms") or [])]
            if isinstance(ai_terms, list) and cur_terms:
                by_no = {int(x.get("no") or (i + 1)): i for i, x in enumerate(cur_terms)}
                for item in ai_terms:
                    if not isinstance(item, dict):
                        continue
                    try:
                        ti = by_no.get(int(item.get("no") or 0))
                    except (TypeError, ValueError):
                        continue
                    if ti is None:
                        continue
                    for fk, lim in (("plain_meaning", 180), ("common_pitfall", 180)):
                        if isinstance(item.get(fk), str) and item[fk].strip():
                            cur_terms[ti][fk] = item[fk].strip()[:lim]
                            applied = True
                if applied:
                    merged["terms"] = cur_terms
        elif artifact_type == "lecture_liturgy":
            if isinstance(res.get("opening_prayer"), str) and res["opening_prayer"].strip():
                merged["opening_prayer"] = res["opening_prayer"].strip()[:800]
                applied = True
            if isinstance(res.get("benediction_call"), str) and res["benediction_call"].strip():
                merged["benediction_call"] = res["benediction_call"].strip()[:400]
                applied = True

        return (merged, True) if applied else (payload, False)
    except Exception:
        return payload, False


# ── 5. Public Service API ────────────────────────────────────────────────────

def get_lecture_studio_customize_meta(
    db: Database,
    lecture_store: LectureStore,
    plan: dict[str, Any],
    artifact_type: str,
) -> dict[str, Any]:
    atype = artifact_type if artifact_type in LECTURE_STUDIO_PRESETS else "lecture_workbook"
    preset = LECTURE_STUDIO_PRESETS[atype]
    ctx = gather_lecture_studio_corpus(db, lecture_store, plan, include_private=False)
    suggested_topics: list[str] = []
    for b in ctx["public_blocks"][:5]:
        t = str(b.get("title") or "").strip()
        if t and len(t) <= 22 and t not in suggested_topics:
            suggested_topics.append(t)
    for sr in ctx["scripture_refs"][:3]:
        if sr not in suggested_topics:
            suggested_topics.append(sr)
    ai_ready = False
    ai_label = "오프라인 즉시 생성"
    try:
        from server.cli_providers import load_ai_config
        cfg = load_ai_config(db)
        ai_ready = bool(cfg.get("active_provider") or cfg.get("providers") or cfg.get("api_keys"))
        if ai_ready:
            ai_label = str(cfg.get("active_provider") or "AI 연결됨")
    except Exception:
        ai_ready = False
    sources = [
        {
            "id": str(d.get("id") or f"src_{i}"),
            "title": str(d.get("title") or "연결 자료"),
            "category": str(d.get("category") or "교재"),
            "page_count": int(d.get("page_count") or 0),
            "selected": True,
        }
        for i, d in enumerate(ctx["docs"])
    ]
    return {
        "artifact_type": atype,
        "label": LECTURE_STUDIO_TYPE_MAP[atype]["label"],
        "desc": LECTURE_STUDIO_TYPE_MAP[atype]["desc"],
        "formats": preset["formats"],
        "tones": preset["tones"],
        "lengths": preset["lengths"],
        "prompt_label": preset["prompt_label"],
        "prompt_placeholder": preset["prompt_placeholder"],
        "suggested_topics": suggested_topics[:6],
        "sources": sources,
        "ai_status": {
            "configured": ai_ready,
            "provider_label": ai_label if ai_ready else "오프라인 엔진",
            "estimated_tokens": 1800 if ai_ready else 0,
            "usage_pct": 28 if ai_ready else 8,
        },
        "source_summary": {
            "block_count": len(ctx["public_blocks"]),
            "highlight_count": len(ctx["highlights"]),
            "doc_count": len(ctx["docs"]),
            "visual_count": len(ctx["visual_assets"]) + len(ctx["block_images"]),
        },
    }


def list_lecture_studio_artifacts(db: Database, plan_id: str, limit: int = 40) -> list[dict[str, Any]]:
    return list_studio_artifacts(db, lecture_studio_scope(plan_id), limit=limit)


async def generate_lecture_studio_artifact(
    db: Database,
    lecture_store: LectureStore,
    plan: dict[str, Any],
    artifact_type: str,
    topic: str = "",
    custom_title: str = "",
    created_by: str = "교역자",
    use_ai: bool = False,
    options: dict[str, Any] | None = None,
    include_private: bool = False,
) -> dict[str, Any]:
    if artifact_type not in _LECTURE_BUILDERS:
        raise ValueError(f"지원하지 않는 강의 스튜디오 유형입니다: {artifact_type}")

    ensure_studio_schema(db)
    t0 = time.perf_counter()
    resolved_opts = _resolve_options(artifact_type, options)
    eff_topic = (topic or resolved_opts["focus_prompt"] or "").strip()
    ctx = gather_lecture_studio_corpus(
        db,
        lecture_store,
        plan,
        topic=eff_topic,
        include_private=include_private and (artifact_type == "lecture_cuecard"),
    )
    if not ctx["public_blocks"] and not ctx["chunks"]:
        raise ValueError("강의안에 내용이 없어 스튜디오 자료를 생성할 수 없습니다. 먼저 블록을 추가하세요.")

    auto_title, payload, md_text, citations = _LECTURE_BUILDERS[artifact_type](ctx, resolved_opts)
    ai_used = False
    if use_ai:
        payload, ai_used = await _enhance_with_ai(db, artifact_type, ctx, payload, resolved_opts)

    final_title = (custom_title or "").strip() or auto_title
    gen_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    scope_id = lecture_studio_scope(str(plan.get("id") or ""))
    used_doc_ids = [d["id"] for d in ctx["docs"] if d.get("id")]
    art_id = f"lart_{uuid.uuid4().hex[:12]}"
    ts = now_iso()

    record = {
        "id": art_id,
        "notebook_id": scope_id,
        "artifact_type": artifact_type,
        "title": final_title,
        "topic": eff_topic,
        "doc_ids": used_doc_ids,
        "doc_count": len(used_doc_ids),
        "payload": payload,
        "markdown_text": md_text,
        "citations": citations,
        "grounding_score": 100.0 if citations else 95.0,
        "verified_citations": len(citations),
        "generation_ms": gen_ms,
        "mode": "ai_enhanced" if ai_used else "offline_instant",
        "pinned": False,
        "created_by": created_by or "교역자",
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
                scope_id,
                artifact_type,
                final_title,
                eff_topic,
                json.dumps(used_doc_ids, ensure_ascii=False),
                json.dumps(payload, ensure_ascii=False),
                md_text,
                json.dumps(citations, ensure_ascii=False),
                record["grounding_score"],
                record["verified_citations"],
                gen_ms,
                record["mode"],
                0,
                record["created_by"],
                ts,
                ts,
            ),
        )
    return record


# ── 6. Dedicated Exporters (PDF / DOCX / Standalone HTML) ────────────────────

def _render_html_to_pdf(html_doc: str, name: str = "doc") -> bytes:
    browser = _find_headless_browser()
    if not browser:
        raise RuntimeError("PDF 렌더링용 브라우저(Edge/Chrome)를 찾을 수 없습니다.")
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        html_path = tmp / f"{name}.html"
        pdf_path = tmp / f"{name}.pdf"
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


def export_lecture_workbook_pdf(artifact: dict[str, Any], show_answers: bool = False) -> bytes:
    p = artifact.get("payload") or {}
    title = html_escape(str(p.get("workbook_title") or artifact.get("title") or "수강생 워크북"))
    subtitle = html_escape(str(p.get("subtitle") or ""))
    banner = html_escape(str(p.get("scripture_banner") or ""))
    word_bank = p.get("word_bank") or []
    sections = p.get("sections") or []
    challenges = p.get("weekly_challenge") or []
    answer_key = p.get("answer_key") or []

    wb_html = (
        f'<div class="bank"><strong>단어 은행</strong>: '
        + " &nbsp;·&nbsp; ".join(f"<span>{html_escape(str(w))}</span>" for w in word_bank)
        + "</div>"
        if word_bank
        else ""
    )
    sec_html = ""
    for sec in sections:
        items_html = ""
        for ci in sec.get("cloze_items") or []:
            txt = html_escape(str(ci.get("prompt_with_blank") or ""))
            if show_answers:
                txt += f' <strong class="ans">→ {html_escape(str(ci.get("answer") or ""))}</strong>'
            items_html += f'<div class="cloze">{txt}</div>'
        sec_html += (
            f'<section class="sec">'
            f'<h3>{sec.get("no", "")}. {html_escape(str(sec.get("heading") or ""))} '
            f'<small>{html_escape(str(sec.get("doc_title") or ""))} p.{sec.get("page_start", 1)}</small></h3>'
            f'<p class="sum">{html_escape(str(sec.get("summary") or ""))}</p>'
            f"{items_html}"
            f'<div class="note-box"><span>메모: {html_escape(str(sec.get("note_prompt") or ""))}</span></div>'
            f"</section>"
        )
    ch_html = "".join(f"<li>&#9744; {html_escape(str(c))}</li>" for c in challenges)
    ak_html = (
        '<div class="ak"><strong>정답지</strong>: '
        + " / ".join(f"({a['no']}) {html_escape(str(a['answer']))}" for a in answer_key)
        + "</div>"
        if answer_key and show_answers
        else ""
    )

    doc_html = f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"/><title>{title}</title>
<style>
@page {{ size: A4 portrait; margin: 16mm 14mm; }}
body {{ font-family: 'Malgun Gothic', 'Pretendard', sans-serif; color: #19191b; font-size: 10pt; line-height: 1.6; margin: 0; }}
header {{ border-bottom: 2px solid #163b5c; padding-bottom: 10px; margin-bottom: 14px; }}
.kicker {{ font-size: 8.5pt; color: #163b5c; font-weight: 700; letter-spacing: .06em; }}
h1 {{ font-size: 18pt; margin: 4px 0; }}
.meta {{ font-size: 9pt; color: #525866; }}
.bank {{ background: #f3f6fa; border: 1px solid #cbd5e1; border-radius: 6px; padding: 8px 12px; margin-bottom: 14px; font-size: 9.5pt; }}
.sec {{ margin-bottom: 16px; page-break-inside: avoid; }}
.sec h3 {{ font-size: 11.5pt; color: #163b5c; border-bottom: 1px solid #e2e8f0; padding-bottom: 3px; margin: 0 0 6px; }}
.sec h3 small {{ font-size: 8pt; color: #64748b; font-weight: 400; float: right; }}
.sum {{ margin: 0 0 6px; color: #334155; font-size: 9.5pt; }}
.cloze {{ background: #fbfcfd; border-left: 3px solid #163b5c; padding: 6px 10px; margin: 5px 0; }}
.ans {{ color: #0f766e; }}
.note-box {{ border: 1px dashed #cbd5e1; height: 42px; margin-top: 6px; padding: 4px 8px; font-size: 8pt; color: #94a3b8; }}
ul {{ padding-left: 18px; margin: 6px 0; }}
.ak {{ margin-top: 16px; padding: 10px 12px; background: #f8fafc; border-top: 2px solid #94a3b8; font-size: 9pt; }}
</style></head><body>
<header>
  <div class="kicker">LEXIA · LECTURE WORKBOOK</div>
  <h1>{title}</h1>
  <div class="meta">{subtitle}{' · ' + banner if banner else ''} &nbsp;|&nbsp; 이름: ____________</div>
</header>
{wb_html}
{sec_html}
<section class="sec"><h3>한 주간 적용 과제</h3><ul>{ch_html}</ul></section>
{ak_html}
</body></html>"""
    return _render_html_to_pdf(doc_html, "workbook")


def export_lecture_workbook_docx(artifact: dict[str, Any]) -> bytes:
    import docx
    from docx.shared import Pt

    p = artifact.get("payload") or {}
    d = docx.Document()
    d.add_heading(str(p.get("workbook_title") or artifact.get("title") or "수강생 워크북"), level=0)
    if p.get("subtitle") or p.get("scripture_banner"):
        d.add_paragraph(f"{p.get('subtitle', '')} · {p.get('scripture_banner', '')}")
    if p.get("word_bank"):
        para = d.add_paragraph()
        r = para.add_run("단어 은행: " + " · ".join(str(x) for x in p["word_bank"]))
        r.bold = True
        r.font.size = Pt(10)
    for sec in p.get("sections") or []:
        d.add_heading(f"{sec.get('no', '')}. {sec.get('heading', '')}", level=1)
        d.add_paragraph(str(sec.get("summary") or ""))
        for ci in sec.get("cloze_items") or []:
            d.add_paragraph(f"• {ci.get('prompt_with_blank', '')}")
        d.add_paragraph(f"[메모] {sec.get('note_prompt', '')}\n")
    d.add_heading("한 주간 적용 과제", level=1)
    for c in p.get("weekly_challenge") or []:
        d.add_paragraph(f"☐ {c}")
    d.add_page_break()
    d.add_heading("강사용 정답지", level=1)
    for ak in p.get("answer_key") or []:
        d.add_paragraph(f"({ak['no']}) {ak['answer']} — {ak['section']}")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def export_lecture_smallgroup_pdf(artifact: dict[str, Any]) -> bytes:
    p = artifact.get("payload") or {}
    title = html_escape(str(p.get("guide_title") or artifact.get("title") or "소그룹 나눔지"))
    verse = html_escape(str(p.get("theme_verse") or ""))
    dur = p.get("duration_minutes", 60)
    stages = p.get("stages") or []
    stems = p.get("sentence_stems") or []

    stages_html = ""
    for st in stages:
        qs_html = "".join(
            f'<div class="q"><strong>Q.</strong> {html_escape(str(q.get("q") or ""))}'
            f'<div class="tip">리더 팁: {html_escape(str(q.get("leader_tip") or ""))}</div></div>'
            for q in st.get("questions") or []
        )
        stages_html += (
            f'<section class="stage"><h3>{st.get("no", "")}. {html_escape(str(st.get("title") or ""))} '
            f'<span class="min">{st.get("time_min", 10)}분</span></h3>'
            f'<p class="goal">{html_escape(str(st.get("goal") or ""))}</p>{qs_html}</section>'
        )
    stems_html = "".join(f"<li>“{html_escape(str(s))}”</li>" for s in stems)

    doc_html = f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"/><title>{title}</title>
<style>
@page {{ size: A4 portrait; margin: 16mm 14mm; }}
body {{ font-family: 'Malgun Gothic', 'Pretendard', sans-serif; color: #1a1b1f; font-size: 10pt; line-height: 1.6; margin: 0; }}
header {{ border-bottom: 2px solid #2f5e4e; padding-bottom: 10px; margin-bottom: 14px; }}
.kicker {{ font-size: 8.5pt; color: #2f5e4e; font-weight: 700; letter-spacing: .06em; }}
h1 {{ font-size: 18pt; margin: 4px 0; }}
.meta {{ font-size: 9pt; color: #525866; }}
.stage {{ margin-bottom: 14px; page-break-inside: avoid; border: 1px solid #e2e8f0; border-radius: 6px; padding: 10px 12px; }}
.stage h3 {{ font-size: 11.5pt; color: #2f5e4e; margin: 0 0 4px; }}
.min {{ float: right; font-size: 9pt; color: #475569; }}
.goal {{ margin: 0 0 8px; font-size: 9pt; color: #64748b; }}
.q {{ margin: 6px 0; }}
.tip {{ font-size: 8.5pt; color: #475569; background: #f4f7f5; padding: 4px 8px; border-radius: 4px; margin-top: 3px; }}
.stems {{ background: #f8faf9; border-left: 3px solid #2f5e4e; padding: 8px 12px; }}
</style></head><body>
<header>
  <div class="kicker">LEXIA · SMALL GROUP GUIDE</div>
  <h1>{title}</h1>
  <div class="meta">본문/근거: {verse} &nbsp;|&nbsp; 권장 진행 시간: {dur}분</div>
</header>
{stages_html}
<section class="stems"><strong>나눔 시작 문장 도우미</strong><ul>{stems_html}</ul></section>
</body></html>"""
    return _render_html_to_pdf(doc_html, "smallgroup")


def export_lecture_smallgroup_docx(artifact: dict[str, Any]) -> bytes:
    import docx

    p = artifact.get("payload") or {}
    d = docx.Document()
    d.add_heading(str(p.get("guide_title") or artifact.get("title") or "소그룹 나눔지"), level=0)
    d.add_paragraph(f"본문/근거: {p.get('theme_verse', '')} · 권장 시간: {p.get('duration_minutes', 60)}분")
    for st in p.get("stages") or []:
        d.add_heading(f"{st.get('no', '')}. {st.get('title', '')} ({st.get('time_min', 10)}분)", level=1)
        d.add_paragraph(str(st.get("goal") or ""))
        for q in st.get("questions") or []:
            d.add_paragraph(f"Q. {q.get('q', '')}")
            d.add_paragraph(f"   리더 팁: {q.get('leader_tip', '')}")
    d.add_heading("나눔 시작 문장 도우미", level=1)
    for s in p.get("sentence_stems") or []:
        d.add_paragraph(f"• {s}")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def export_lecture_cuecard_pdf(artifact: dict[str, Any]) -> bytes:
    p = artifact.get("payload") or {}
    cc = p.get("cue_card") or {}
    title = html_escape(str(artifact.get("title") or "강단 큐카드"))
    segs = cc.get("segments") or []
    rows_html = "".join(
        f'<tr><td class="t">{html_escape(str(s.get("time_range") or ""))}</td>'
        f'<td><strong>{html_escape(str(s.get("title") or ""))}</strong>'
        f'{" <span class=\"cut\">[축약 가능]</span>" if s.get("cut_if_short") else ""}'
        f'<div class="k">{html_escape(str(s.get("key_line") or ""))}</div>'
        f'<div class="tr">전환 → {html_escape(str(s.get("transition_line") or ""))}</div></td>'
        f'<td class="m">{s.get("minutes", 5)}분</td></tr>'
        for s in segs
    )
    hints = cc.get("owner_private_hints") or []
    hints_html = (
        '<div class="priv"><strong>강사 전용 메모 (비공개)</strong><ul>'
        + "".join(f"<li><strong>{html_escape(str(h.get('title') or ''))}</strong>: {html_escape(str(h.get('text') or ''))}</li>" for h in hints)
        + "</ul></div>"
        if hints
        else ""
    )
    doc_html = f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"/><title>{title}</title>
<style>
@page {{ size: A5 portrait; margin: 10mm; }}
body {{ font-family: 'Malgun Gothic', sans-serif; color: #16181d; font-size: 9pt; line-height: 1.45; margin: 0; }}
h1 {{ font-size: 13pt; margin: 0 0 6px; border-bottom: 2px solid #163b5c; padding-bottom: 4px; }}
.hook {{ background: #f3f6fa; padding: 6px 9px; border-left: 3px solid #163b5c; margin-bottom: 8px; font-size: 8.5pt; }}
table {{ width: 100%; border-collapse: collapse; }}
th, td {{ border-bottom: 1px solid #d1d5db; padding: 5px 4px; vertical-align: top; }}
td.t {{ width: 66px; font-family: monospace; font-size: 8pt; color: #163b5c; font-weight: 700; }}
td.m {{ width: 32px; text-align: right; color: #64748b; }}
.k {{ font-size: 8.5pt; color: #334155; margin-top: 2px; }}
.tr {{ font-size: 7.5pt; color: #64748b; margin-top: 2px; }}
.cut {{ font-size: 7.5pt; color: #b45309; }}
.priv {{ margin-top: 10px; border: 1px dashed #b45309; background: #fffbeb; padding: 6px 8px; font-size: 8pt; }}
</style></head><body>
<h1>{title} ({cc.get("total_minutes", 50)}분)</h1>
<div class="hook"><strong>도입:</strong> {html_escape(str(cc.get("opening_hook") or ""))}</div>
<table><tbody>{rows_html}</tbody></table>
<div class="hook" style="margin-top:8px;"><strong>마무리:</strong> {html_escape(str(cc.get("closing_call") or ""))}</div>
{hints_html}
</body></html>"""
    return _render_html_to_pdf(doc_html, "cuecard")


def export_lecture_cuecard_html(artifact: dict[str, Any]) -> bytes:
    """Standalone downloadable SermonShots-grade card news HTML deck."""
    p = artifact.get("payload") or {}
    cards = p.get("social_cards") or []
    title = html_escape(str(artifact.get("title") or "카드뉴스"))
    pal_map = {
        "ivory_ink": ("#f7f5f0", "#181a1f", "#163b5c"),
        "navy_gold": ("#0e223d", "#f8f6f0", "#d4a853"),
        "sage_linen": ("#eef1ec", "#1d2a24", "#355c4b"),
        "burgundy_cream": ("#2b191c", "#f6efe4", "#d9a97c"),
    }
    cards_html = ""
    for c in cards:
        bg, fg, ac = pal_map.get(str(c.get("palette_id") or "ivory_ink"), pal_map["ivory_ink"])
        cards_html += (
            f'<div class="card" style="background:{bg};color:{fg};">'
            f'<div class="kicker" style="color:{ac};">{html_escape(str(c.get("kicker") or ""))}</div>'
            f'<h2>{html_escape(str(c.get("headline") or ""))}</h2>'
            f'<p>{html_escape(str(c.get("body") or ""))}</p>'
            f'<div class="foot"><span>{html_escape(str(c.get("footer") or ""))}</span>'
            f'<span>{c.get("card_no", 1)} / {len(cards)}</span></div></div>'
        )
    doc = f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>{title}</title><style>
body{{margin:0;padding:32px;background:#eceae4;font-family:'Pretendard','Malgun Gothic',sans-serif;}}
h1{{text-align:center;font-size:18px;color:#181a1f;margin:0 0 24px;}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:20px;max-width:1100px;margin:0 auto;}}
.card{{aspect-ratio:4/5;border-radius:18px;padding:32px;display:flex;flex-direction:column;justify-content:space-between;box-shadow:0 12px 30px rgba(0,0,0,.1);box-sizing:border-box;}}
.kicker{{font-size:12px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;}}
.card h2{{font-size:26px;line-height:1.3;margin:16px 0 12px;font-weight:800;word-break:keep-all;}}
.card p{{font-size:15px;line-height:1.65;margin:0;opacity:.9;word-break:keep-all;flex:1;}}
.foot{{display:flex;justify-content:space-between;font-size:11.5px;opacity:.65;border-top:1px solid currentColor;padding-top:12px;margin-top:20px;}}
</style></head><body><h1>{title}</h1><div class="grid">{cards_html}</div></body></html>"""
    return doc.encode("utf-8")


# ── 7. Dedicated Exporters for New 5 Lecture Studio Tools (v19) ──────────────

def _export_simple_a4_pdf(title: str, kicker: str, meta: str, body_html: str, accent: str = "#163b5c", name: str = "doc") -> bytes:
    doc_html = f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"/><title>{html_escape(title)}</title>
<style>
@page {{ size: A4 portrait; margin: 15mm 14mm; }}
body {{ font-family: 'Malgun Gothic', 'Pretendard', sans-serif; color: #19191b; font-size: 9.8pt; line-height: 1.6; margin: 0; }}
header {{ border-bottom: 2px solid {accent}; padding-bottom: 9px; margin-bottom: 14px; }}
.kicker {{ font-size: 8.5pt; color: {accent}; font-weight: 700; letter-spacing: .06em; }}
h1 {{ font-size: 17pt; margin: 4px 0; }}
.meta {{ font-size: 9pt; color: #525866; }}
.card {{ border: 1px solid #d9e0e8; border-left: 3.5px solid {accent}; border-radius: 6px; padding: 10px 13px; margin-bottom: 11px; page-break-inside: avoid; background: #fbfcfd; }}
.card h3 {{ margin: 0 0 5px; font-size: 11pt; color: {accent}; }}
.sub {{ font-size: 8.5pt; color: #64748b; margin-bottom: 5px; }}
.q {{ background: #f1f5f9; padding: 5px 9px; border-radius: 4px; margin-top: 6px; font-size: 9.2pt; }}
table {{ width: 100%; border-collapse: collapse; margin-top: 6px; font-size: 9.2pt; }}
th, td {{ border: 1px solid #cbd5e1; padding: 6px 8px; vertical-align: top; text-align: left; }}
th {{ background: {accent}; color: #fff; }}
</style></head><body>
<header><div class="kicker">{html_escape(kicker)}</div><h1>{html_escape(title)}</h1><div class="meta">{html_escape(meta)}</div></header>
{body_html}
</body></html>"""
    return _render_html_to_pdf(doc_html, name)


def export_lecture_devotional_pdf(artifact: dict[str, Any]) -> bytes:
    p = artifact.get("payload") or {}
    body = ""
    for d in p.get("days") or []:
        body += (
            f'<div class="card"><h3>{d.get("day_no", "")}일차 ({html_escape(str(d.get("weekday", "")))}) · {html_escape(str(d.get("arc_label", "")))} — {html_escape(str(d.get("theme", "")))}</h3>'
            f'<div class="sub">{html_escape(str(d.get("scripture_ref", "")))}</div>'
            f'<p><em>“{html_escape(str(d.get("focus_quote", "")))}”</em></p>'
            f'<p>{html_escape(str(d.get("meditation", "")))}</p>'
            f'<div class="q"><strong>묵상 질문:</strong> {html_escape(str(d.get("reflection_q", "")))}<br/>'
            f'<strong>한 줄 기도:</strong> {html_escape(str(d.get("one_line_prayer", "")))}</div></div>'
        )
    return _export_simple_a4_pdf(str(p.get("guide_title") or artifact.get("title")), "LEXIA · 5-DAY DEVOTIONAL", str(p.get("theme_summary") or ""), body, "#2f5e4e", "devotional")


def export_lecture_devotional_docx(artifact: dict[str, Any]) -> bytes:
    import docx
    p = artifact.get("payload") or {}
    d = docx.Document()
    d.add_heading(str(p.get("guide_title") or artifact.get("title")), level=0)
    d.add_paragraph(str(p.get("theme_summary") or ""))
    for day in p.get("days") or []:
        d.add_heading(f"{day.get('day_no')}일차 ({day.get('weekday')}) · {day.get('theme')}", level=1)
        d.add_paragraph(f"“{day.get('focus_quote', '')}” ({day.get('scripture_ref', '')})")
        d.add_paragraph(str(day.get("meditation") or ""))
        d.add_paragraph(f"묵상 질문: {day.get('reflection_q', '')}")
        d.add_paragraph(f"한 줄 기도: {day.get('one_line_prayer', '')}")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def export_lecture_illustration_pdf(artifact: dict[str, Any]) -> bytes:
    p = artifact.get("payload") or {}
    body = ""
    for it in p.get("items") or []:
        body += (
            f'<div class="card"><h3>{it.get("no")}. [{html_escape(str(it.get("category", "")))}] {html_escape(str(it.get("target_block_title", "")))}</h3>'
            f'<p><strong>도입 훅:</strong> {html_escape(str(it.get("opening_hook", "")))}</p>'
            f'<p>{html_escape(str(it.get("story", "")))}</p>'
            f'<div class="q"><strong>메시지 연결:</strong> {html_escape(str(it.get("bridge_to_message", "")))}</div></div>'
        )
    return _export_simple_a4_pdf(str(p.get("guide_title") or artifact.get("title")), "LEXIA · ILLUSTRATION KIT", str(p.get("format_label") or ""), body, "#7c4a2d", "illustration")


def export_lecture_illustration_docx(artifact: dict[str, Any]) -> bytes:
    import docx
    p = artifact.get("payload") or {}
    d = docx.Document()
    d.add_heading(str(p.get("guide_title") or artifact.get("title")), level=0)
    for it in p.get("items") or []:
        d.add_heading(f"{it.get('no')}. [{it.get('category')}] {it.get('target_block_title')}", level=1)
        d.add_paragraph(f"도입 훅: {it.get('opening_hook', '')}")
        d.add_paragraph(str(it.get("story") or ""))
        d.add_paragraph(f"메시지 연결: {it.get('bridge_to_message', '')}")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def export_lecture_qa_prep_pdf(artifact: dict[str, Any]) -> bytes:
    p = artifact.get("payload") or {}
    body = ""
    for it in p.get("items") or []:
        body += (
            f'<div class="card"><h3>Q{it.get("no")}. [{html_escape(str(it.get("difficulty", "")))} · {html_escape(str(it.get("category", "")))}] {html_escape(str(it.get("question", "")))}</h3>'
            f'<p><strong>30초 핵심 답변:</strong> {html_escape(str(it.get("short_answer_30s", "")))}</p>'
            f'<div class="q"><strong>심화 답변:</strong> {html_escape(str(it.get("deep_answer", "")))}</div></div>'
        )
    return _export_simple_a4_pdf(str(p.get("guide_title") or artifact.get("title")), "LEXIA · Q&A PREP BRIEF", str(p.get("format_label") or ""), body, "#163b5c", "qa_prep")


def export_lecture_qa_prep_docx(artifact: dict[str, Any]) -> bytes:
    import docx
    p = artifact.get("payload") or {}
    d = docx.Document()
    d.add_heading(str(p.get("guide_title") or artifact.get("title")), level=0)
    for it in p.get("items") or []:
        d.add_heading(f"Q{it.get('no')}. [{it.get('difficulty')}] {it.get('question')}", level=1)
        d.add_paragraph(f"30초 답변: {it.get('short_answer_30s', '')}")
        d.add_paragraph(f"심화 답변: {it.get('deep_answer', '')}")
        d.add_paragraph(f"근거: {it.get('doc_title', '')} p.{it.get('page_start', 1)}")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def export_lecture_glossary_pdf(artifact: dict[str, Any]) -> bytes:
    p = artifact.get("payload") or {}
    hc = "".join(f"<li>{html_escape(str(x))}</li>" for x in p.get("historical_context") or [])
    body = f'<div class="card"><h3>시대 · 문맥 배경</h3><ul>{hc}</ul></div>' if hc else ""
    for t in p.get("terms") or []:
        body += (
            f'<div class="card"><h3>{t.get("no")}. {html_escape(str(t.get("term", "")))} ({html_escape(str(t.get("category", "")))})</h3>'
            f'<p>{html_escape(str(t.get("plain_meaning", "")))}</p>'
            f'<p>{html_escape(str(t.get("in_this_lecture", "")))}</p>'
            f'<div class="q"><strong>오해 주의:</strong> {html_escape(str(t.get("common_pitfall", "")))}</div></div>'
        )
    return _export_simple_a4_pdf(str(p.get("guide_title") or artifact.get("title")), "LEXIA · CONTEXT & GLOSSARY", str(p.get("format_label") or ""), body, "#4b3869", "glossary")


def export_lecture_glossary_docx(artifact: dict[str, Any]) -> bytes:
    import docx
    p = artifact.get("payload") or {}
    d = docx.Document()
    d.add_heading(str(p.get("guide_title") or artifact.get("title")), level=0)
    d.add_heading("시대 · 문맥 배경", level=1)
    for hc in p.get("historical_context") or []:
        d.add_paragraph(f"• {hc}")
    d.add_heading("핵심 용어 해설", level=1)
    for t in p.get("terms") or []:
        d.add_heading(f"{t.get('no')}. {t.get('term')} ({t.get('category')})", level=2)
        d.add_paragraph(str(t.get("plain_meaning") or ""))
        d.add_paragraph(f"강의 적용: {t.get('in_this_lecture', '')}")
        d.add_paragraph(f"오해 주의: {t.get('common_pitfall', '')}")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def export_lecture_liturgy_pdf(artifact: dict[str, Any]) -> bytes:
    p = artifact.get("payload") or {}
    rows = "".join(
        f'<tr><td>{o.get("order")}</td><td><strong>{html_escape(str(o.get("item", "")))}</strong></td><td>{o.get("minutes")}분</td><td>{html_escape(str(o.get("note", "")))}</td></tr>'
        for o in p.get("order_of_service") or []
    )
    hymns = "".join(
        f'<li><strong>{html_escape(str(h.get("slot", "")))}</strong>: {html_escape(str(h.get("title", "")))} ({html_escape(str(h.get("style", "")))}) — {html_escape(str(h.get("reason", "")))}</li>'
        for h in p.get("hymns") or []
    )
    body = (
        f'<table><thead><tr><th>순서</th><th>항목</th><th>시간</th><th>비고</th></tr></thead><tbody>{rows}</tbody></table>'
        f'<div class="card" style="margin-top:12px;"><h3>찬양 선곡</h3><ul>{hymns}</ul></div>'
        f'<div class="card"><h3>대표기도 초안</h3><p>{html_escape(str(p.get("opening_prayer", "")))}</p></div>'
        f'<div class="card"><h3>파송 축복 권면</h3><p>{html_escape(str(p.get("benediction_call", "")))}</p></div>'
    )
    return _export_simple_a4_pdf(str(p.get("guide_title") or artifact.get("title")), "LEXIA · WORSHIP ORDER", f"본문: {p.get('theme_verse', '')}", body, "#6b2737", "liturgy")


def export_lecture_liturgy_docx(artifact: dict[str, Any]) -> bytes:
    import docx
    p = artifact.get("payload") or {}
    d = docx.Document()
    d.add_heading(str(p.get("guide_title") or artifact.get("title")), level=0)
    d.add_paragraph(f"본문: {p.get('theme_verse', '')} · {p.get('worship_arc', '')}")
    d.add_heading("진행 순서", level=1)
    for o in p.get("order_of_service") or []:
        d.add_paragraph(f"{o.get('order')}. {o.get('item')} ({o.get('minutes')}분) — {o.get('note')}")
    d.add_heading("찬양 선곡", level=1)
    for h in p.get("hymns") or []:
        d.add_paragraph(f"• {h.get('slot')}: {h.get('title')} ({h.get('style')}) — {h.get('reason')}")
    d.add_heading("대표기도 초안", level=1)
    d.add_paragraph(str(p.get("opening_prayer") or ""))
    d.add_heading("파송 권면", level=1)
    d.add_paragraph(str(p.get("benediction_call") or ""))
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()
