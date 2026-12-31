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
from core.lecture_studio_pack.corpus import _audience_label

def _get_run_ai_json_task():
    import core.lecture_studio_pack as _pkg
    return _pkg.run_ai_json_task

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
        res, _engine = await _get_run_ai_json_task()(db, prompt)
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

