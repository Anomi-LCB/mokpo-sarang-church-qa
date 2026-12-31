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

