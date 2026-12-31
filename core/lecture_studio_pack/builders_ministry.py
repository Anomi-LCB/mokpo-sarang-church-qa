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

from core.lecture_studio_pack.catalog import *
from core.lecture_studio_pack.corpus import (
    _SCRIPTURE_REF_RE, _STOPWORDS_KO, _NON_NOUN_END_RE, _PARTICLE_END_RE,
    _STRUCTURAL_BLOCK_LABELS, _clean_quote_line, _detect_lecture_domain_theme,
    _is_valid_korean_concept_noun, _pick_meaningful_qa_topic, lecture_studio_scope,
    _audience_label, _resolve_options, _normalize_plan_blocks, gather_lecture_studio_corpus,
    _extract_pure_nouns_kiwi, _extract_cloze_target, _pick_distractors,
)
from core.lecture_studio_pack.builders_core import (
    _build_lecture_workbook, _build_lecture_smallgroup, _build_lecture_quiz,
    _build_lecture_timeline, _build_lecture_matrix, _build_lecture_audio,
    _build_lecture_mindmap, _build_lecture_slides, _build_lecture_cuecard,
)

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

