"""Verification suite for LEXIA One-Click Studio v13.0 Part 1:
Style-exact generation across visual_deck, briefing, faq, and study_guide.
"""
from __future__ import annotations

import asyncio
import io
import pathlib
from unittest.mock import AsyncMock, patch

import pytest
from pptx import Presentation

from core.config import DEFAULT_NOTEBOOK_ID
from core.database import Database
from core.studio_ai import enhance_studio_artifact_with_ai, export_artifact_quiz_html
from core.studio_generator import export_artifact_pptx, generate_studio_artifact


@pytest.fixture()
def seeded_db(tmp_path: pathlib.Path) -> Database:
    db = Database(tmp_path / "studio_part1.db")
    db.create_notebook(DEFAULT_NOTEBOOK_ID, "목포사랑의교회 테스트")
    doc_id = "doc_church_rules"
    db.upsert_document(
        {
            "id": doc_id,
            "notebook_id": DEFAULT_NOTEBOOK_ID,
            "title": "사랑의교회 시행세칙",
            "original_filename": "rules.pdf",
            "stored_path": "",
            "file_type": "pdf",
            "category": "시행세칙",
            "priority": 80,
            "page_count": 10,
            "ocr_pages": 0,
            "total_chars": 800,
            "status": "ready",
            "error_msg": "",
        }
    )
    pages = []
    chunks = []
    sample_clauses = [
        ("제1조 목적", "본 세칙은 목포사랑의교회 행정 및 직분자 운영의 투명성과 공정성을 보장하기 위하여 제정하며 모든 부서는 이 기준을 따른다."),
        ("제2조 당회 의결 정족수", "당회는 재적 과반수 출석과 출석 3분의 2 이상 찬성으로 중요 안건을 의결한다. 다만, 긴급 안건은 예외로 서면 결의를 할 수 있다."),
        ("제3조 장로 후보 추천 기한", "장로 후보 추천은 공동의회 소집 30일 전까지 인사위원회에 제출해야 하며, 기한을 넘긴 추천은 접수가 불가하다."),
        ("제4조 제직회 정기 보고", "제직회는 매 분기 종료 후 14일 이내에 재정 결산 보고서를 제출하고 감사를 받아야 하며, 누락 시 주의 조치가 따른다."),
        ("제5조 휴직 및 복직 청원", "유급 직원의 휴직 청원은 최소 2주 전 청원서를 당회에 제출해야 하며, 복직 시에는 7일 전 인사위원회 심의를 거쳐야 한다."),
        ("제6조 선교 예산 집행", "선교위원회 예산 집행은 재정부 사전 검토 후 당회 승인을 받아야 하며, 연 1회 정기 감사를 반드시 받아야 한다."),
        ("제7조 교사 지원 및 훈련", "주일학교 교사 지원자는 교육위원회 소정의 훈련 과정을 4주 이상 수료해야 하며, 수료 후 임명장을 수여한다."),
        ("제8조 셀사역 보고 절차", "셀사역자는 매월 말일 기준 5일 이내에 셀사역 보고서를 작성하여 교구 담당 교역자에게 보고해야 한다."),
        ("제9조 감사 시행 기준", "감사는 연 2회 실시하며, 회계 장부 및 영수증 원본을 대조 점검한다. 중대한 위반이 확인되면 당회에 즉시 보고한다."),
        ("제10조 문서 보관 기간", "공동의회 및 당회 회의록 원본은 영구 보관하며, 일반 행정 서식과 신청서는 5년간 안전하게 보관한 뒤 폐기 심의를 거친다."),
    ]
    for i, (head, body) in enumerate(sample_clauses, 1):
        pages.append({"page_no": i, "text": body, "is_ocr": False, "has_table": False, "has_form": False})
        chunks.append(
            {
                "page_start": i,
                "page_end": i,
                "heading": head,
                "section_path": head,
                "content": body,
                "parent_key": "",
                "context_header": f"[사랑의교회 시행세칙 | {head}]",
                "chunk_type": "clause",
                "is_form": False,
                "char_count": len(body),
            }
        )
    db.replace_document_content(doc_id, DEFAULT_NOTEBOOK_ID, pages, chunks)
    return db


def test_visual_deck_three_distinct_themes_and_pptx_colors(seeded_db: Database) -> None:
    ivory = generate_studio_artifact(
        seeded_db,
        DEFAULT_NOTEBOOK_ID,
        "visual_deck",
        options={"format_id": "keynote_ivory", "tone": "정중한 공식체", "length": "간결"},
    )
    navy = generate_studio_artifact(
        seeded_db,
        DEFAULT_NOTEBOOK_ID,
        "visual_deck",
        options={"format_id": "executive_navy", "tone": "간결한 핵심체", "length": "기본값"},
    )
    dark = generate_studio_artifact(
        seeded_db,
        DEFAULT_NOTEBOOK_ID,
        "visual_deck",
        options={"format_id": "dark_keynote", "tone": "친근한 설명체", "length": "상세"},
    )

    assert ivory["payload"]["theme_id"] == "keynote_ivory"
    assert navy["payload"]["theme_id"] == "executive_navy"
    assert dark["payload"]["theme_id"] == "dark_keynote"

    # Length actually changes slide count
    assert len(ivory["payload"]["slides"]) < len(navy["payload"]["slides"]) < len(dark["payload"]["slides"])

    # Layout variety exists across our v15 multi-modal editorial layouts
    layouts = {s["layout"] for s in navy["payload"]["slides"]}
    assert {"cover", "comparison_matrix", "closing_thesis"}.issubset(layouts)
    assert layouts & {"hero_metric", "stat_trio"}
    assert "image_spotlight" in layouts

    # PPTX renders distinct background colors per theme & includes speaker notes
    pptx_ivory = export_artifact_pptx(ivory)
    pptx_navy = export_artifact_pptx(navy)
    pptx_dark = export_artifact_pptx(dark)

    prs_navy = Presentation(io.BytesIO(pptx_navy))
    prs_dark = Presentation(io.BytesIO(pptx_dark))
    prs_ivory = Presentation(io.BytesIO(pptx_ivory))

    assert str(prs_ivory.slides[0].background.fill.fore_color.rgb) == "F4F2EC"
    assert str(prs_navy.slides[0].background.fill.fore_color.rgb) == "0E223D"
    assert str(prs_dark.slides[0].background.fill.fore_color.rgb) == "090D14"
    assert prs_navy.slides[0].has_notes_slide
    assert len(prs_navy.slides[0].notes_slide.notes_text_frame.text) > 5


def test_visual_deck_ai_enhancement_clamps_citations_and_preserves_theme(seeded_db: Database) -> None:
    base = generate_studio_artifact(
        seeded_db,
        DEFAULT_NOTEBOOK_ID,
        "visual_deck",
        options={"format_id": "dark_keynote", "length": "간결"},
    )
    mock_json = {
        "slides": [
            {"layout": "cover", "index_tag": "규정 요약", "title": "핵심 의결 기준", "subtitle": "요약", "bullets": ["세칙 요약"], "speaker_notes": "표지 멘트입니다. 핵심을 짧게 엽니다."},
            {"layout": "hero_metric", "index_tag": "01 정족수", "metric_value": "3분의 2", "metric_label": "찬성 정족수", "title": "중요 안건은 3분의 2 이상이 필요합니다", "bullets": ["재적 과반수 출석"], "cite_index": 999, "speaker_notes": "정족수 기준을 명확히 안내합니다."},
            {"layout": "contrast_duet", "index_tag": "02 비교", "title": "원칙과 예외를 나란히 봅니다", "left_title": "기준", "left_bullets": ["재적 과반수"], "right_title": "점검", "right_bullets": ["서면 결의 예외"], "cite_index": 2, "speaker_notes": "원칙과 예외를 대비해 설명합니다."},
        ]
    }
    with patch("core.ppt_architect.run_ai_json_task", new=AsyncMock(return_value=(mock_json, "claude"))):
        out = asyncio.run(
            enhance_studio_artifact_with_ai(
                seeded_db,
                base,
                {"format_id": "dark_keynote", "tone": "간결한 핵심체", "length": "간결"},
            )
        )
    assert out["mode"] == "ai:claude"
    assert out["payload"]["theme_id"] == "dark_keynote"
    assert len(out["payload"]["slides"]) == 3
    assert out["payload"]["slides"][1]["doc_id"] == "doc_church_rules"
    assert out["payload"]["slides"][2]["layout"] == "contrast_duet"


def test_briefing_styles_default_variant_and_length(seeded_db: Database) -> None:
    b_exec = generate_studio_artifact(
        seeded_db,
        DEFAULT_NOTEBOOK_ID,
        "briefing",
        options={"format_id": "executive", "tone": "간결한 핵심체", "length": "간결"},
    )
    b_story = generate_studio_artifact(
        seeded_db,
        DEFAULT_NOTEBOOK_ID,
        "briefing",
        options={"format_id": "persuasive", "tone": "친근한 설명체", "length": "상세"},
    )
    assert b_exec["payload"]["default_variant"] == "A"
    assert b_story["payload"]["default_variant"] == "B"
    assert b_exec["payload"]["selected_format"] == "executive"
    assert b_story["payload"]["selected_format"] == "persuasive"
    exec_bullets = sum(len(s["bullets"]) for s in b_exec["payload"]["variants"][0]["sections"])
    story_bullets = sum(len(s["bullets"]) for s in b_story["payload"]["variants"][0]["sections"])
    assert exec_bullets < story_bullets


def test_faq_three_styles_and_length_scaling(seeded_db: Database) -> None:
    f_prog = generate_studio_artifact(
        seeded_db, DEFAULT_NOTEBOOK_ID, "faq", options={"format_id": "progressive", "length": "기본값"}
    )
    f_prac = generate_studio_artifact(
        seeded_db, DEFAULT_NOTEBOOK_ID, "faq", options={"format_id": "practical", "length": "간결"}
    )
    f_onb = generate_studio_artifact(
        seeded_db, DEFAULT_NOTEBOOK_ID, "faq", options={"format_id": "onboarding", "length": "상세"}
    )

    assert len(f_prac["payload"]["faqs"]) == 6
    assert 8 <= len(f_prog["payload"]["faqs"]) <= 10
    assert len(f_onb["payload"]["faqs"]) >= len(f_prog["payload"]["faqs"])

    assert any("1단계" in st["title"] for st in f_prog["payload"]["stages"])
    assert any("주의" in st["title"] or "기한" in st["title"] for st in f_prac["payload"]["stages"])
    assert any(fq.get("pitfall_note") for fq in f_prac["payload"]["faqs"])
    assert any(fq.get("easy_summary") for fq in f_onb["payload"]["faqs"])


def test_study_guide_three_styles_and_html_export(seeded_db: Database) -> None:
    q_drill = generate_studio_artifact(
        seeded_db, DEFAULT_NOTEBOOK_ID, "study_guide", options={"format_id": "flash_drill", "length": "간결"}
    )
    q_case = generate_studio_artifact(
        seeded_db, DEFAULT_NOTEBOOK_ID, "study_guide", options={"format_id": "case_eval", "length": "기본값"}
    )
    assert len(q_drill["payload"]["cards"]) == 5
    assert len(q_case["payload"]["cards"]) == 8
    assert all(c["category_tag"] == "수치 · 기한 암기" for c in q_drill["payload"]["cards"])
    assert all(c["category_tag"] == "실전 사례 적용" for c in q_case["payload"]["cards"])

    html_bytes = export_artifact_quiz_html(q_case)
    html_text = html_bytes.decode("utf-8")
    assert "실전 사례 적용 평가" in html_text
    assert "rotateY(180deg)" in html_text
