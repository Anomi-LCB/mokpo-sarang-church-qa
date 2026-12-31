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


