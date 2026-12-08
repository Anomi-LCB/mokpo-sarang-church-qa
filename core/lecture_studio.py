from __future__ import annotations

import math
import re
from typing import Any

from core.database import Database
from core.hymn_catalog import format_catalog_prompt_hint, recommend_verified_hymns, verify_and_enrich_hymn_recs
from core.lecture_book import (
    _get_doc_pages,
    _pack_pages_text,
    extract_book_structure_offline,
    extract_keywords_offline,
    extract_salient_quotes,
    extract_scriptures,
    run_ai_json_task,
)
from core.lecture_store import LectureStore

AUDIENCE_PRESETS: list[dict[str, str]] = [
    {
        "id": "discipleship",
        "label": "행복아카데미 · 제자대학",
        "tone": "체계적이고 따뜻한 양육 톤, 성경적 원리와 구체적인 일주일 순종 과제 강조",
        "activity_style": "2인 짝나눔 · 빈칸 핵심정리 · 적용 결단 나누기",
    },
    {
        "id": "newcomer",
        "label": "새가족 · 초신자",
        "tone": "어려운 신학 용어를 피하고 일상 언어와 공감 비유로 따뜻하게 안내",
        "activity_style": "부담 없는 O/X 퀴즈 · 키워드 카드 고르기 · 가벼운 환영 토크",
    },
    {
        "id": "cell_leader",
        "label": "셀지기 · 지체지기 · 중직자",
        "tone": "목양 현장 중심, 셀원 돌봄과 리더십 본보기·재생산에 초점",
        "activity_style": "목양 사례 케이스 스터디 · 셀모임 적용 시뮬레이션 · 중보기도 짝짓기",
    },
    {
        "id": "youth_newlywed",
        "label": "청년 · 신혼교구",
        "tone": "직장·관계·가정·가치관 고민에 깊이 공감하는 대화형·실천적 톤",
        "activity_style": "가치관 스펙트럼 투표 · 소그룹 딜레마 토론 · 부부/청년 1주 챌린지",
    },
    {
        "id": "adult_senior",
        "label": "장년 · 어르신",
        "tone": "명료하고 정중한 존댓말, 삶의 경험과 위로·감사·새찬송가 중심",
        "activity_style": "삶의 감사 회고 나눔 · 핵심 구절 함께 합독 · 축복 기도",
    },
    {
        "id": "next_gen",
        "label": "청소년 · 주일학교",
        "tone": "짧고 명쾌한 호흡, 흥미로운 비유·스토리·참여형 질문 중심",
        "activity_style": "몸으로 표현하기 · 3분 그림/키워드 미션 · 팀 퀴즈 배틀",
    },
    {
        "id": "pastor_seminar",
        "label": "교역자 · 리더 세미나",
        "tone": "원문 논지·신학적 배경·목회 행정 및 설교/강의 현장 적용까지 심층 분석",
        "activity_style": "원문 논지 비평 라운드테이블 · 현장 적용 프로토콜 설계",
    },
]

AUDIENCE_BY_ID: dict[str, dict[str, str]] = {a["id"]: a for a in AUDIENCE_PRESETS}

PREP_MODES: list[dict[str, str]] = [
    {
        "id": "sos_5min",
        "label": "⚡ 5분 SOS 긴급 준비",
        "desc": "갑자기 강의를 맡았을 때! 3줄 핵심 요약·분 단위 큐시트·바로 읽는 멘트·질문 3선·추천 찬양 초고속 완성",
    },
    {
        "id": "standard",
        "label": "🎯 표준 풀 패키지",
        "desc": "저자 의도·단락별 활동·아하 인사이트·예상 Q&A 방패·7일 생활숙제·빈칸 학습지·인포그래픽·PPT/HWPX 완성",
    },
    {
        "id": "deep",
        "label": "🔬 심층 연구 · 세미나",
        "desc": "저자 논지 전개와 흔한 오해 교정, 성경 교차 연구, 심화 토론 질문까지 깊이 있게 설계",
    },
]


def _make_blank_sentence(sentence: str, keyword: str) -> tuple[str, str]:
    kw = (keyword or "").strip()
    s = (sentence or "").strip()
    if kw and kw in s:
        return s.replace(kw, "(          )", 1), kw
    # Pick a meaningful Korean noun/word (>=2 chars) inside the sentence
    words = [w for w in re.findall(r"[가-힣]{2,6}", s) if w not in ("그리고", "그러나", "하지만", "우리는", "것입니다")]
    if words:
        target = max(words, key=len)
        return s.replace(target, "(          )", 1), target
    return f"{s} → 핵심어: (          )", kw or "핵심 개념"


def _normalize_worksheet(raw_ws: dict[str, Any] | None, fallback_quotes: list[dict[str, Any]], keywords: list[str], title: str) -> dict[str, Any]:
    ws = raw_ws if isinstance(raw_ws, dict) else {}
    items_out: list[dict[str, Any]] = []
    raw_items = ws.get("items") if isinstance(ws.get("items"), list) else []
    for idx, it in enumerate(raw_items[:10], start=1):
        if not isinstance(it, dict):
            continue
        prompt = str(it.get("prompt_with_blank") or "").strip()
        ans = str(it.get("answer") or "").strip()
        if not prompt:
            continue
        if "(" not in prompt and "_" not in prompt and ans and ans in prompt:
            prompt = prompt.replace(ans, "(          )", 1)
        items_out.append(
            {
                "no": idx,
                "prompt_with_blank": prompt,
                "answer": ans or "핵심어",
                "page_ref": int(it.get("page_ref") or 1),
                "source_basis": "book_quote",
            }
        )

    if len(items_out) < 3:
        for idx, q in enumerate(fallback_quotes[:5], start=len(items_out) + 1):
            kw = keywords[(idx - 1) % len(keywords)] if keywords else ""
            blanked, ans = _make_blank_sentence(q["quote"], kw)
            items_out.append(
                {
                    "no": idx,
                    "prompt_with_blank": blanked,
                    "answer": ans,
                    "page_ref": int(q.get("page") or 1),
                    "source_basis": "book_quote",
                }
            )
            if len(items_out) >= 5:
                break

    reflections = ws.get("reflection_questions") if isinstance(ws.get("reflection_questions"), list) else []
    clean_refl = [str(r).strip() for r in reflections if str(r).strip()][:4]
    if not clean_refl:
        clean_refl = [
            f"오늘 '{title}' 내용 중 내 마음에 가장 깊이 와닿은 문장은 무엇이며, 그 이유는 무엇인가요?",
            "이 진리를 이번 주 나의 가정·직장·셀 공동체에서 구체적으로 적용한다면 어떤 변화가 일어날까요?",
        ]

    return {
        "title": str(ws.get("title") or f"{title} — 수강생 핵심 학습지"),
        "instructions": str(ws.get("instructions") or "강의를 들으며 빈칸을 채우고, 마지막 나눔 질문에 나의 생각을 적어보세요."),
        "items": items_out,
        "reflection_questions": clean_refl,
    }


def _build_kakao_cards(
    title: str,
    summary_3: list[str],
    homework: dict[str, Any],
    hymns: list[dict[str, Any]],
    audience_label: str,
    duration_minutes: int,
) -> dict[str, str]:
    hymn_lines = []
    for h in hymns[:2]:
        if h.get("kind") == "hymnal" and h.get("number"):
            hymn_lines.append(f"• 새찬송가 {h['number']}장 「{h['title']}」 ({h.get('timing', '')})")
        else:
            hymn_lines.append(f"• 찬양 「{h['title']}」 ({h.get('timing', '')})")
    hymn_str = "\n".join(hymn_lines) or "• 은혜로운 찬양으로 함께 마음을 엽니다."
    first_sum = summary_3[0] if summary_3 else f"'{title}'의 핵심 진리를 함께 나눕니다."
    missions = homework.get("daily_missions") or []
    mission_lines = "\n".join(f"☑ {m}" for m in missions[:3]) or "☑ 오늘 받은 은혜를 한 사람에게 나누기"
    verse = homework.get("memory_verse") or "시편 119:105"

    pre_notice = (
        f"[이번 주 강의 예습 안내]\n"
        f"주제: {title} ({audience_label} · {duration_minutes}분)\n\n"
        f"1. 미리 생각해 올 질문\n"
        f"“{homework.get('next_week_share_prompt') or '요즘 나의 삶에서 이 주제와 가장 맞닿아 있는 고민은 무엇인가요?'}”\n\n"
        f"2. 미리 들으면 좋은 찬양\n"
        f"{hymn_str}\n\n"
        f"기도하는 마음으로 기대하며 만나겠습니다!"
    )
    sum_bullets = "\n".join(f"{i+1}) {s}" for i, s in enumerate(summary_3[:3])) or f"1) {first_sum}"
    post_review = (
        f"[강의 핵심 복습 & 한 주간 생활 숙제]\n"
        f"주제: {title}\n\n"
        f"■ 오늘 꼭 기억할 3가지\n{sum_bullets}\n\n"
        f"■ 이번 주 암송/묵상 말씀\n{verse}\n\n"
        f"■ 한 주간 생활 숙제\n{mission_lines}\n\n"
        f"■ 다음 모임 나눔 질문\n{homework.get('next_week_share_prompt') or '한 주간 실천하며 경험한 작은 은혜를 나눠주세요.'}"
    )
    return {"pre_notice": pre_notice, "post_review": post_review}


def _build_offline_lecture_plan(
    doc: dict[str, Any],
    blueprint: dict[str, Any],
    chapter_title: str,
    page_start: int,
    page_end: int,
    target_pages: list[dict[str, Any]],
    prep_mode: str,
    audience_preset: str,
    duration_minutes: int,
    custom_hymns: list[dict[str, Any]],
    custom_focus: str = "",
) -> dict[str, Any]:
    """Deterministic zero-cost rich lecture plan generator when AI is offline or unavailable."""
    aud = AUDIENCE_BY_ID.get(audience_preset, AUDIENCE_PRESETS[0])
    full_text = "\n".join(p["text"] for p in target_pages)
    keywords = extract_keywords_offline(full_text, top_k=8)
    scriptures = extract_scriptures(full_text, limit=6)
    quotes = extract_salient_quotes(target_pages, max_quotes=5)

    title = f"{doc['title']} — {chapter_title}" if chapter_title else doc["title"]
    if len(title) > 85:
        title = title[:82] + "..."

    # Allocate realistic minutes across 4 crisp stages
    open_m = max(4, round(duration_minutes * 0.12))
    seg1_m = max(8, round(duration_minutes * 0.34))
    seg2_m = max(8, round(duration_minutes * 0.34))
    close_m = max(5, duration_minutes - (open_m + seg1_m + seg2_m))

    kw_str = ", ".join(keywords[:4]) if keywords else "핵심 신앙 원리"
    q1 = quotes[0] if len(quotes) > 0 else {"quote": f"{chapter_title}의 핵심 본문(p.{page_start})을 함께 읽습니다.", "page": page_start}
    q2 = quotes[1] if len(quotes) > 1 else q1
    q3 = quotes[2] if len(quotes) > 2 else q2

    summary_3 = [
        f"저자는 '{chapter_title}'(p.{page_start}~{page_end})에서 [{kw_str}]을(를) 통해 신앙의 본질을 회복하도록 도전합니다.",
        f"원문 핵심 통찰(p.{q1['page']}): {q1['quote'][:95]}",
        f"머리로만 아는 지식이 아니라 이번 주 삶에서 작은 순종으로 실천할 때 저자의 집필 목적이 완성됩니다.",
    ]

    segments = [
        {
            "order": 1,
            "stage": "오프닝 · 마음 열기",
            "title": "도입 아이스브레이킹 & 저자의 문제의식 만나기",
            "minutes": open_m,
            "book_evidence": [
                {"quote": q1["quote"], "page": q1["page"], "summary": "오늘 단원의 출발점이 되는 저자 원문", "source_basis": "book_quote"}
            ],
            "teaching_script": (
                f"여러분 반갑습니다! 오늘은 '{chapter_title}'을 함께 나눕니다. "
                f"저자는 이 단원에서 우리가 흔히 놓치는 '{keywords[0] if keywords else '핵심 가치'}'를 다시 붙잡도록 초대합니다."
            ),
            "insight_aha": f"단순한 정보 전달이 아니라, '지금 내 삶에서 왜 이 주제가 절실한가?'를 먼저 깨닫게 하는 도입입니다.",
            "activity": {
                "title": "3분 짝토크: 나의 첫인상 키워드 고르기",
                "type": "아이스브레이킹",
                "minutes": min(4, max(2, open_m - 2)),
                "steps": [
                    f"화면/학습지의 핵심어({kw_str}) 중 요즘 내 마음에 가장 걸리는 단어 하나를 고릅니다.",
                    "옆 사람과 1분씩 그 단어를 고른 이유를 편하게 나눕니다.",
                ],
                "facilitator_tip": "정답을 요구하지 말고 강사가 먼저 솔직한 짧은 경험 1가지를 나누면 분위기가 즉시 열립니다.",
                "source_basis": "ai_teaching",
            },
        },
        {
            "order": 2,
            "stage": "본론 1 · 저자의 핵심 논지",
            "title": f"원문 속 저자의 진짜 의도: {keywords[0] if keywords else '핵심 원리'}",
            "minutes": seg1_m,
            "book_evidence": [
                {"quote": q1["quote"], "page": q1["page"], "summary": "본론 1 핵심 근거", "source_basis": "book_quote"},
                {"quote": q2["quote"], "page": q2["page"], "summary": "논지 확장 근거", "source_basis": "book_quote"},
            ],
            "teaching_script": (
                f"책 {q1['page']}쪽을 함께 보겠습니다. 저자가 이 문장을 강조한 이유는 단순한 도덕적 노력이 아니라 "
                f"복음과 말씀({scriptures[0] if scriptures else '관련 성경구절'}) 위에 삶의 기준을 세우기 위함입니다."
            ),
            "insight_aha": (
                f"성도들이 흔히 빠지는 오해('내 힘으로 애써야 한다')를 내려놓고, 저자가 가리키는 근본 원리로 시선을 돌릴 때 '아하!' 하는 깨달음이 옵니다."
            ),
            "activity": {
                "title": "원문 밑줄 & 한 줄 재해석 활동",
                "type": "본문 관찰",
                "minutes": max(4, seg1_m // 3),
                "steps": [
                    f"교재 p.{q1['page']}~{q2['page']} 핵심 문장에 밑줄을 긋고, 학습지 빈칸을 함께 채웁니다.",
                    "이 문장을 내 일상의 언어로 한 줄로 바꿔 적어 봅니다.",
                ],
                "facilitator_tip": f"{aud['label']} 대상에 맞춰 어려운 단어는 일상 비유로 한 번 더 풀어주세요.",
                "source_basis": "ai_teaching",
            },
        },
        {
            "order": 3,
            "stage": "본론 2 · 삶으로 확장하기",
            "title": f"현장 적용과 공동체 실천: {keywords[1] if len(keywords) > 1 else '삶의 변화'}",
            "minutes": seg2_m,
            "book_evidence": [
                {"quote": q3["quote"], "page": q3["page"], "summary": "실천 적용 근거", "source_basis": "book_quote"}
            ],
            "teaching_script": (
                f"이제 책 {q3['page']}쪽의 도전을 우리의 월요일 아침으로 가져와 봅시다. "
                f"{custom_focus or '가정과 일터, 그리고 교회 공동체 안에서'} 이 원리가 어떻게 살아 움직일 수 있을까요?"
            ),
            "insight_aha": "거창한 결심보다 '내일 당장 10분 실천할 수 있는 구체적인 순종 1가지'가 신앙을 바꿉니다.",
            "activity": {
                "title": f"{aud['activity_style'].split('·')[0].strip()} 소그룹 적용 실습",
                "type": "소그룹 실습",
                "minutes": max(5, seg2_m // 3),
                "steps": [
                    "3~4명씩 모여 이번 주 내 삶에서 가장 적용하기 어려운 장면을 1가지 솔직히 나눕니다.",
                    "서로의 장면을 듣고 격려의 한 마디와 구체적인 실천 1가지를 적어줍니다.",
                ],
                "facilitator_tip": "조언이나 훈계보다 경청과 축복으로 마무리하도록 안내하세요.",
                "source_basis": "ai_teaching",
            },
        },
        {
            "order": 4,
            "stage": "마무리 · 결단과 파송",
            "title": "한 주간 생활 숙제 안내 · 결단 찬양 & 합심 기도",
            "minutes": close_m,
            "book_evidence": [],
            "teaching_script": (
                "오늘 나눈 3가지 핵심을 가슴에 품고, 이번 주 생활 숙제 카드에서 딱 한 가지라도 반드시 실천해 봅시다. "
                "함께 결단 찬양을 부르고 서로를 위해 축복하며 기도하겠습니다."
            ),
            "insight_aha": "강의는 마칠 때 끝나는 것이 아니라, 성도들이 예배당 문을 나서며 생활 숙제를 시작할 때 진짜 시작됩니다.",
            "activity": {
                "title": "1분 침묵 결단 & 짝 중보기도",
                "type": "결단·기도",
                "minutes": max(3, close_m - 2),
                "steps": [
                    "생활 숙제 카드에 이번 주 나의 구체적 실천 1가지를 체크합니다.",
                    "옆 사람과 실천 제목을 나누고 1분간 서로를 위해 짧게 기도합니다.",
                ],
                "facilitator_tip": "시간이 부족할 때는 강사가 대표 결단 기도로 깔끔하게 마무리하세요.",
                "source_basis": "ai_teaching",
            },
        },
    ]

    anticipated_qa = [
        {
            "question": f"이 원리가 좋은 건 알겠는데, 바쁜 일상과 현실 속에서 정말 실천이 가능할까요?",
            "answer": (
                f"저자 역시 완벽한 실천을 한 번에 요구하지 않습니다(p.{q1['page']}). "
                "하루 5분·작은 순종 한 걸음부터 시작해 공동체와 함께 점검할 때 지속 가능한 변화가 일어납니다."
            ),
            "page_ref": q1["page"],
            "source_basis": "ai_teaching",
        },
        {
            "question": "이미 알고 있는 내용 같은데, 왜 이 단원을 다시 강조하나요?",
            "answer": (
                "신앙의 위기는 몰라서가 아니라 익숙해져서 놓칠 때 찾아옵니다. "
                f"책 전체의 흐름 속에서 '{chapter_title}'은 지식에서 순종으로 건너가는 핵심 다리 역할을 합니다."
            ),
            "page_ref": page_start,
            "source_basis": "ai_teaching",
        },
    ]

    homework = {
        "theme": f"'{chapter_title}' 삶으로 살아내기 7일 챌린지",
        "memory_verse": scriptures[0] if scriptures else "여호수아 1:8 / 시편 119:105",
        "daily_missions": [
            f"[월~화] 오늘 밑줄 친 원문(p.{q1['page']})을 아침에 1번 소리 내어 읽고 3분 기도하기",
            f"[수~목] '{keywords[0] if keywords else '오늘 주제'}'와 관련해 가족·동료·셀원 한 사람에게 따뜻한 격려 메시지 보내기",
            f"[금~토] 이번 주 삶에서 하나님의 시선으로 다르게 반응해 본 사건 1가지를 메모하기",
            "[주일] 셀모임/다음 강의에서 한 주간 경험한 작은 순종과 감사를 나누기",
        ],
        "next_week_share_prompt": "이번 주 생활 숙제를 실천하면서 가장 감사했던 순간 또는 가장 어려웠던 순간은 언제였나요?",
        "source_basis": "ai_teaching",
    }

    hymns = recommend_verified_hymns(
        f"{doc['title']} {chapter_title} {kw_str} {custom_focus}",
        audience=audience_preset,
        custom_hymns=custom_hymns,
        top_k=4,
    )

    worksheet = _normalize_worksheet(None, quotes, keywords, chapter_title or doc["title"])

    infographic = {
        "template": "cards" if prep_mode == "sos_5min" else "flow",
        "headline": chapter_title or doc["title"],
        "subhead": f"{doc['title']} (p.{page_start}~{page_end}) · {aud['label']} ({duration_minutes}분)",
        "key_verse": homework["memory_verse"],
        "author_core": blueprint.get("core_thesis") or summary_3[0],
        "nodes": [
            {"step": "01", "title": "저자의 문제의식", "body": summary_3[0], "badge": f"p.{page_start}"},
            {"step": "02", "title": "핵심 원문 통찰", "body": q1["quote"][:110], "badge": f"p.{q1['page']}"},
            {"step": "03", "title": "깨달음 · 전환점", "body": segments[1]["insight_aha"][:110], "badge": "인사이트"},
            {"step": "04", "title": "한 주간 실천 미션", "body": homework["daily_missions"][0], "badge": "생활 숙제"},
        ],
        "takeaways": summary_3,
        "weekly_action": homework["daily_missions"][:3],
    }

    kakao_cards = _build_kakao_cards(title, summary_3, homework, hymns, aud["label"], duration_minutes)

    return {
        "doc_id": doc["id"],
        "doc_title": doc["title"],
        "title": title,
        "subtitle": f"{aud['label']} · {duration_minutes}분 · p.{page_start}~{page_end}",
        "prep_mode": prep_mode,
        "audience_preset": audience_preset,
        "duration_minutes": duration_minutes,
        "page_start": page_start,
        "page_end": page_end,
        "chapter_title": chapter_title,
        "author_intent_note": blueprint.get("author_intent") or summary_3[0],
        "core_summary_3lines": summary_3,
        "segments": segments,
        "anticipated_qa": anticipated_qa,
        "homework": homework,
        "hymns": hymns,
        "worksheet": worksheet,
        "infographic": infographic,
        "kakao_cards": kakao_cards,
        "ai_engine": "offline",
    }


async def generate_lecture_plan(
    db: Database,
    store: LectureStore,
    doc_id: str,
    chapter_index: int | None = None,
    page_start: int | None = None,
    page_end: int | None = None,
    prep_mode: str = "standard",  # sos_5min | standard | deep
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
    """Generate and persist a full multi-modal lecture plan grounded in the book's actual pages and Book Blueprint."""
    doc, pages = _get_doc_pages(db, doc_id)
    blueprint = store.get_blueprint_by_doc(doc_id)
    if not blueprint or not blueprint.get("chapters"):
        blueprint = store.upsert_blueprint(extract_book_structure_offline(db, doc_id))

    chapters = blueprint.get("chapters") or []
    selected_ch: dict[str, Any] | None = None
    if chapter_index is not None:
        selected_ch = next((c for c in chapters if int(c.get("index") or 0) == int(chapter_index)), None)

    if selected_ch:
        p_s = int(page_start or selected_ch["page_start"])
        p_e = int(page_end or selected_ch["page_end"])
        ch_title = str(selected_ch["title"])
    else:
        p_s = max(1, int(page_start or 1))
        p_e = max(p_s, int(page_end or min(len(pages), p_s + 18)))
        ch_title = f"p.{p_s}~{p_e} 집중 강의"

    page_map = {p["page_no"]: p for p in pages}
    target_pages = [page_map[p] for p in range(p_s, p_e + 1) if p in page_map]
    if not target_pages:
        target_pages = pages[: min(10, len(pages))]

    custom_hymns = store.list_custom_hymns()
    offline_plan = _build_offline_lecture_plan(
        doc=doc,
        blueprint=blueprint,
        chapter_title=ch_title,
        page_start=p_s,
        page_end=p_e,
        target_pages=target_pages,
        prep_mode=prep_mode,
        audience_preset=audience_preset,
        duration_minutes=duration_minutes,
        custom_hymns=custom_hymns,
        custom_focus=custom_focus,
    )

    if not use_ai:
        offline_plan.update(
            {
                "course_id": course_id,
                "week_no": week_no,
                "group_id": group_id,
                "is_shared": is_shared,
                "owner_id": owner_id,
                "owner_label": owner_label,
            }
        )
        return store.create_plan(offline_plan)

    aud = AUDIENCE_BY_ID.get(audience_preset, AUDIENCE_PRESETS[0])
    mode_desc = {
        "sos_5min": "긴급 5분 SOS 모드: 강사가 당장 5분 뒤 강단에 서도 막힘 없이 진행할 수 있도록 초명료 3줄 요약, 분 단위 타임라인, 바로 읽는 오프닝·전환 멘트, 즉시 실행 활동 위주로 압축 설계하세요.",
        "standard": "표준 풀 패키지 모드: 저자의 정확한 의도, 원문 근거 인용(쪽수), 단락별 특별한 소그룹 활동, 아하! 깨달음 인사이트, 예상 Q&A 방패, 7일 생활 숙제, 빈칸 학습지, 인포그래픽을 균형 있게 완벽 설계하세요.",
        "deep": "심층 연구·세미나 모드: 책 전체 논지 속 이 단원의 신학적·목회적 위치, 저자가 경계하는 오해, 원문 심층 인용, 깊이 있는 토론 질문과 적용 원리를 풍부하게 설계하세요.",
    }.get(prep_mode, "")

    excerpt = _pack_pages_text(target_pages, max_chars=15000)
    hymn_hint = format_catalog_prompt_hint(
        f"{doc['title']} {ch_title} {custom_focus} {excerpt[:800]}",
        audience=audience_preset,
        custom_hymns=custom_hymns,
        limit=12,
    )
    prev_ch = next((c for c in chapters if selected_ch and int(c["index"]) == int(selected_ch["index"]) - 1), None)
    next_ch = next((c for c in chapters if selected_ch and int(c["index"]) == int(selected_ch["index"]) + 1), None)
    context_links = ""
    if prev_ch:
        context_links += f"- 직전 단원: {prev_ch['title']} ({prev_ch.get('summary', '')[:120]})\n"
    if next_ch:
        context_links += f"- 다음 단원: {next_ch['title']} ({next_ch.get('summary', '')[:120]})\n"

    prompt = f"""당신은 한국 교회 최고의 목회·양육 강의 디렉터이자 도서 해부 전문가입니다.
아래 [도서 전체 저자 의도 지도]와 [오늘 강의 원문]을 토대로, 강사가 현장에서 즉시 사용할 수 있는 최고 수준의 구조화 강의 패키지를 **순수 JSON**으로 작성하세요.

[절대 원칙 — 원문 근거와 AI 제안 엄격 분리]
1. `book_evidence`의 `quote`와 `page`는 반드시 아래 [오늘 강의 원문]의 실제 문장과 [p.XX] 쪽수에서만 가져오세요. 원문에 없는 말을 저자의 인용구로 지어내면 절대 안 됩니다.
2. `teaching_script`, `insight_aha`, `activity`, `anticipated_qa`, `homework`는 원문 논지를 충실히 반영하되, 대상 청중에게 꽂히도록 창의적이고 탁월한 목회적·교수법적 제안으로 설계하세요.
3. `hymns`는 반드시 아래 [검증된 찬양 후보 목록] 중에서 3~4곡(새찬송가 + CCM 균형)을 선택하고 장수와 곡명을 정확히 유지하세요.
4. 각 단락 `minutes`의 합계가 정확히 {duration_minutes}분이 되도록 배분하세요.

[강의 설정]
- 도서명: {doc['title']}
- 강의 단원: {ch_title} (p.{p_s}~{p_e})
- 준비 모드: {mode_desc}
- 청중 대상: {aud['label']} ({aud['tone']} / 추천 활동 스타일: {aud['activity_style']})
- 총 강의 시간: {duration_minutes}분
- 강사 추가 요청: {custom_focus or '(없음 — 저자 의도와 현장 적용의 균형 최적화)'}

[도서 전체 저자 의도 지도 (Book Blueprint)]
- 전체 저자 의도: {blueprint.get('author_intent', '')}
- 핵심 테제: {blueprint.get('core_thesis', '')}
- 저자가 경계하는 오해: {', '.join(blueprint.get('common_misconceptions') or [])}
{context_links}

[검증된 찬양 후보 목록 — 이 목록에서 선택 필수]
{hymn_hint}

[오늘 강의 원문 (p.{p_s}~{p_e})]
{excerpt}

[출력 JSON 스키마 — 반드시 순수 JSON 객체만 출력]
{{
  "title": "매력적이고 명확한 강의 제목",
  "subtitle": "부제목 (핵심 메시지 1줄)",
  "author_intent_note": "이 단원에서 저자가 진짜 말하려는 의도와 책 전체(앞뒤 단원)와의 연결고리 (3~4문장)",
  "core_summary_3lines": ["핵심 요약 1", "핵심 요약 2", "핵심 요약 3"],
  "segments": [
    {{
      "order": 1,
      "stage": "오프닝 | 본론 1 | 본론 2 | 마무리",
      "title": "단락 제목",
      "minutes": 10,
      "book_evidence": [{{"quote": "실제 원문 문장", "page": {p_s}, "summary": "이 인용이 보여주는 저자의 요점"}}],
      "teaching_script": "강사가 현장에서 바로 말할 수 있는 자연스러운 도입/전환 멘트 (3~4문장)",
      "insight_aha": "청중의 눈이 번쩍 뜨일 '아하!' 깨달음 포인트, 비유, 또는 성찰 질문 (2~3문장)",
      "activity": {{
        "title": "특별한 단락 활동 제목",
        "type": "아이스브레이킹 | 짝토론 | 사례실습 | 침묵묵상 | 결단기도",
        "minutes": 5,
        "steps": ["진행 단계 1", "진행 단계 2"],
        "facilitator_tip": "인도자를 위한 1줄 실전 팁"
      }}
    }}
  ],
  "anticipated_qa": [
    {{"question": "청중이 흔히 품을 법한 질문·반론", "answer": "원문과 성경에 근거한 따뜻하고 명확한 답변 가이드", "page_ref": {p_s}}}
  ],
  "homework": {{
    "theme": "한 주간 생활 숙제 주제명",
    "memory_verse": "암송·묵상 성경구절 (장:절 + 핵심 요약)",
    "daily_missions": ["구체적 실천 과제 1", "실천 과제 2", "실천 과제 3", "실천 과제 4"],
    "next_week_share_prompt": "다음 모임에서 함께 나눌 숙제 점검 질문"
  }},
  "hymns": [
    {{"kind": "hymnal 또는 ccm", "number": "새찬송가 장수(CCM은 빈문자열)", "title": "후보 목록의 정확한 곡명", "timing": "여는 찬양 | 말씀 전 묵상 | 결단 찬양 | 파송 찬양", "reason": "오늘 강의와 연결되는 선곡 이유 1문장"}}
  ],
  "worksheet": {{
    "title": "수강생용 빈칸 학습지 제목",
    "instructions": "수강생 안내 1줄",
    "items": [
      {{"prompt_with_blank": "핵심 문장에 (          ) 빈칸을 뚫은 문장", "answer": "빈칸 정답 핵심어", "page_ref": {p_s}}}
    ],
    "reflection_questions": ["마음 열기·적용 나눔 질문 1", "질문 2"]
  }},
  "infographic": {{
    "template": "flow | cards | matrix | mindmap | poster | tracker",
    "headline": "인포그래픽 큰 제목",
    "subhead": "인포그래픽 부제",
    "key_verse": "핵심 성경구절",
    "author_core": "저자 핵심 메시지 1문장",
    "nodes": [
      {{"step": "01", "title": "핵심 포인트 1", "body": "간결한 1~2문장 설명", "badge": "p.{p_s}"}},
      {{"step": "02", "title": "핵심 포인트 2", "body": "간결한 1~2문장 설명", "badge": "핵심"}},
      {{"step": "03", "title": "핵심 포인트 3", "body": "간결한 1~2문장 설명", "badge": "인사이트"}},
      {{"step": "04", "title": "핵심 실천", "body": "한 주간 적용 1문장", "badge": "생활 숙제"}}
    ],
    "takeaways": ["핵심 정리 1", "핵심 정리 2", "핵심 정리 3"],
    "weekly_action": ["실천 1", "실천 2", "실천 3"]
  }}
}}"""

    ai_obj, engine_used = await run_ai_json_task(db, prompt, timeout_sec=130)
    plan_data = dict(offline_plan)

    if ai_obj:
        plan_data["title"] = str(ai_obj.get("title") or offline_plan["title"])
        plan_data["subtitle"] = str(ai_obj.get("subtitle") or offline_plan["subtitle"])
        plan_data["author_intent_note"] = str(ai_obj.get("author_intent_note") or offline_plan["author_intent_note"])
        if isinstance(ai_obj.get("core_summary_3lines"), list) and ai_obj["core_summary_3lines"]:
            plan_data["core_summary_3lines"] = [str(x).strip() for x in ai_obj["core_summary_3lines"] if str(x).strip()][:4]

        if isinstance(ai_obj.get("segments"), list) and ai_obj["segments"]:
            norm_segs: list[dict[str, Any]] = []
            for idx, s in enumerate(ai_obj["segments"][:8], start=1):
                if not isinstance(s, dict):
                    continue
                evs = []
                for ev in s.get("book_evidence") or []:
                    if isinstance(ev, dict) and ev.get("quote"):
                        evs.append(
                            {
                                "quote": str(ev["quote"]).strip(),
                                "page": max(p_s, min(p_e, int(ev.get("page") or p_s))),
                                "summary": str(ev.get("summary") or "").strip(),
                                "source_basis": "book_quote",
                            }
                        )
                act = s.get("activity") if isinstance(s.get("activity"), dict) else {}
                norm_segs.append(
                    {
                        "order": idx,
                        "stage": str(s.get("stage") or f"단락 {idx}"),
                        "title": str(s.get("title") or f"강의 단락 {idx}"),
                        "minutes": max(3, int(s.get("minutes") or max(5, duration_minutes // 4))),
                        "book_evidence": evs,
                        "teaching_script": str(s.get("teaching_script") or ""),
                        "insight_aha": str(s.get("insight_aha") or ""),
                        "activity": {
                            "title": str(act.get("title") or "소그룹 핵심 나눔"),
                            "type": str(act.get("type") or "토론"),
                            "minutes": max(2, int(act.get("minutes") or 5)),
                            "steps": [str(st) for st in (act.get("steps") or []) if str(st).strip()][:5],
                            "facilitator_tip": str(act.get("facilitator_tip") or ""),
                            "source_basis": "ai_teaching",
                        },
                    }
                )
            if norm_segs:
                plan_data["segments"] = norm_segs

        if isinstance(ai_obj.get("anticipated_qa"), list) and ai_obj["anticipated_qa"]:
            plan_data["anticipated_qa"] = [
                {
                    "question": str(q.get("question") or "").strip(),
                    "answer": str(q.get("answer") or "").strip(),
                    "page_ref": int(q.get("page_ref") or p_s),
                    "source_basis": "ai_teaching",
                }
                for q in ai_obj["anticipated_qa"][:5]
                if isinstance(q, dict) and q.get("question")
            ]

        if isinstance(ai_obj.get("homework"), dict):
            hw = ai_obj["homework"]
            plan_data["homework"] = {
                "theme": str(hw.get("theme") or offline_plan["homework"]["theme"]),
                "memory_verse": str(hw.get("memory_verse") or offline_plan["homework"]["memory_verse"]),
                "daily_missions": [str(m).strip() for m in (hw.get("daily_missions") or []) if str(m).strip()][:7]
                or offline_plan["homework"]["daily_missions"],
                "next_week_share_prompt": str(hw.get("next_week_share_prompt") or offline_plan["homework"]["next_week_share_prompt"]),
                "source_basis": "ai_teaching",
            }

        # CRITICAL: Always cross-verify AI hymns against verified hymnal/CCM catalog -> 0% wrong hymnal numbers!
        plan_data["hymns"] = verify_and_enrich_hymn_recs(
            ai_recs=ai_obj.get("hymns") if isinstance(ai_obj.get("hymns"), list) else None,
            fallback_query=f"{doc['title']} {ch_title} {plan_data['title']} {custom_focus}",
            audience=audience_preset,
            custom_hymns=custom_hymns,
            top_k=4,
        )

        quotes = extract_salient_quotes(target_pages, max_quotes=5)
        keywords = extract_keywords_offline("\n".join(p["text"] for p in target_pages), top_k=8)
        plan_data["worksheet"] = _normalize_worksheet(ai_obj.get("worksheet"), quotes, keywords, plan_data["title"])

        if isinstance(ai_obj.get("infographic"), dict):
            ig = ai_obj["infographic"]
            tmpl = str(ig.get("template") or "flow").strip().lower()
            if tmpl not in ("flow", "cards", "matrix", "mindmap", "poster", "tracker"):
                tmpl = "flow"
            nodes = [n for n in (ig.get("nodes") or []) if isinstance(n, dict) and n.get("title")][:6]
            plan_data["infographic"] = {
                "template": tmpl,
                "headline": str(ig.get("headline") or plan_data["title"]),
                "subhead": str(ig.get("subhead") or plan_data["subtitle"]),
                "key_verse": str(ig.get("key_verse") or plan_data["homework"].get("memory_verse", "")),
                "author_core": str(ig.get("author_core") or (plan_data["core_summary_3lines"][0] if plan_data["core_summary_3lines"] else "")),
                "nodes": nodes or offline_plan["infographic"]["nodes"],
                "takeaways": [str(x) for x in (ig.get("takeaways") or plan_data["core_summary_3lines"])][:4],
                "weekly_action": [str(x) for x in (ig.get("weekly_action") or plan_data["homework"].get("daily_missions", []))][:4],
            }

        plan_data["kakao_cards"] = _build_kakao_cards(
            plan_data["title"],
            plan_data["core_summary_3lines"],
            plan_data["homework"],
            plan_data["hymns"],
            aud["label"],
            duration_minutes,
        )
        plan_data["ai_engine"] = engine_used

    plan_data.update(
        {
            "course_id": course_id,
            "week_no": week_no,
            "group_id": group_id,
            "is_shared": is_shared,
            "owner_id": owner_id,
            "owner_label": owner_label,
        }
    )
    return store.create_plan(plan_data)


async def generate_series_curriculum(
    db: Database,
    store: LectureStore,
    doc_id: str,
    title: str,
    total_weeks: int = 8,
    audience_preset: str = "discipleship",
    duration_minutes: int = 60,
    group_id: str = "",
    is_shared: bool = False,
    owner_id: str = "",
    owner_label: str = "교역자",
    use_ai: bool = True,
) -> dict[str, Any]:
    """Automatically distribute a book's chapters into a connected N-week church curriculum."""
    doc, _ = _get_doc_pages(db, doc_id)
    blueprint = store.get_blueprint_by_doc(doc_id)
    if not blueprint or not blueprint.get("chapters"):
        blueprint = store.upsert_blueprint(extract_book_structure_offline(db, doc_id))

    chapters = blueprint.get("chapters") or []
    weeks = max(1, min(24, int(total_weeks or 8)))
    aud = AUDIENCE_BY_ID.get(audience_preset, AUDIENCE_PRESETS[0])

    # Build deterministic balanced distribution across weeks first
    curriculum: list[dict[str, Any]] = []
    if chapters:
        n_ch = len(chapters)
        for w in range(weeks):
            i_start = int(math.floor(w * n_ch / weeks))
            i_end = max(i_start + 1, int(math.floor((w + 1) * n_ch / weeks)))
            chunk = chapters[i_start:min(n_ch, i_end)]
            if not chunk:
                chunk = [chapters[min(w, n_ch - 1)]]
            ch_titles = [c["title"] for c in chunk]
            p_start = min(int(c["page_start"]) for c in chunk)
            p_end = max(int(c["page_end"]) for c in chunk)
            curriculum.append(
                {
                    "week_no": w + 1,
                    "title": f"{w + 1}주차: {ch_titles[0]}" + (f" 외 {len(ch_titles)-1}개 단원" if len(ch_titles) > 1 else ""),
                    "chapter_indices": [int(c["index"]) for c in chunk],
                    "chapter_titles": ch_titles,
                    "page_start": p_start,
                    "page_end": p_end,
                    "core_goal": chunk[0].get("author_purpose") or chunk[0].get("summary", "")[:140],
                    "prev_recap_question": (
                        "첫 모임: 과정에 참여하게 된 기대와 기도제목을 나눕니다."
                        if w == 0
                        else f"{w}주차 생활 숙제를 한 주간 실천하며 경험한 은혜를 3분씩 나눕니다."
                    ),
                    "next_preview": (
                        "수료 간증 및 앞으로의 신앙 생활 적용 계획을 함께 축복합니다."
                        if w == weeks - 1
                        else f"다음 {w + 2}주차 예습 범위를 안내하고 미리 묵상할 질문을 공유합니다."
                    ),
                    "plan_id": "",
                }
            )

    if use_ai and curriculum:
        ch_list_str = "\n".join(
            f"- {item['week_no']}주차 ({', '.join(item['chapter_titles'])}, p.{item['page_start']}~{item['page_end']}): {item['core_goal']}"
            for item in curriculum
        )
        prompt = f"""당신은 교회 제자훈련·양육 커리큘럼 수석 설계자입니다.
도서 '{doc['title']}'을(를) {aud['label']} 대상 {weeks}주 과정(회당 {duration_minutes}분)으로 편성하려 합니다.
아래 주차별 배분안을 보고, 각 주차의 매력적인 제목·핵심 목표·직전 주 복습 연결 질문·다음 주 예고를 순수 JSON으로 다듬어 주세요.

[저자 핵심 의도] {blueprint.get('author_intent', '')}
[초안 주차 배분]
{ch_list_str}

[출력 JSON — 순수 JSON만 출력]
{{
  "course_description": "이 {weeks}주 과정의 전체 목표와 기대 열매 (2~3문장)",
  "weeks": [
    {{
      "week_no": 1,
      "title": "주차 강의 제목",
      "core_goal": "이 주차에서 성도들이 꼭 붙잡아야 할 핵심 목표 (1~2문장)",
      "prev_recap_question": "이전 주 숙제 점검 및 연결 질문",
      "next_preview": "다음 주 예고 1문장"
    }}
  ]
}}"""
        ai_obj, _ = await run_ai_json_task(db, prompt, timeout_sec=90)
        desc = ""
        if ai_obj:
            desc = str(ai_obj.get("course_description") or "")
            by_w = {int(x.get("week_no") or 0): x for x in (ai_obj.get("weeks") or []) if isinstance(x, dict)}
            for item in curriculum:
                upd = by_w.get(item["week_no"])
                if upd:
                    item["title"] = str(upd.get("title") or item["title"])
                    item["core_goal"] = str(upd.get("core_goal") or item["core_goal"])
                    item["prev_recap_question"] = str(upd.get("prev_recap_question") or item["prev_recap_question"])
                    item["next_preview"] = str(upd.get("next_preview") or item["next_preview"])
    else:
        desc = f"'{doc['title']}' 기반 {aud['label']} {weeks}주 양육 커리큘럼 ({duration_minutes}분/회)"

    return store.create_course(
        {
            "title": title.strip() or f"{doc['title']} {weeks}주 과정",
            "doc_id": doc["id"],
            "doc_title": doc["title"],
            "course_type": "series" if weeks > 1 else "single",
            "audience_preset": audience_preset,
            "total_weeks": weeks,
            "duration_minutes": duration_minutes,
            "description": desc,
            "curriculum": curriculum,
            "group_id": group_id,
            "is_shared": is_shared,
            "owner_id": owner_id,
            "owner_label": owner_label,
        }
    )
