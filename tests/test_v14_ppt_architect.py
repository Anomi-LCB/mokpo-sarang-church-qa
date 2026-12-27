"""LEXIA PPT Architect v14.0 — Comprehensive Anti-AI Presentation Verification Suite."""
from __future__ import annotations

import asyncio
import io
from pathlib import Path
from unittest.mock import AsyncMock, patch

from pptx import Presentation

from core.config import DEFAULT_NOTEBOOK_ID
from core.database import Database
from core.ppt_architect import (
    BANNED_AI_PHRASES,
    PPT_THEMES,
    TOP_50_PPT_REFERENCES,
    _normalize_slide_fields,
    detect_deck_archetype,
    enhance_flagship_deck_with_ai,
    render_flagship_pptx,
    score_deck_quality,
)
from core.studio_generator import _is_toc_or_index_chunk, generate_studio_artifact


def _seed_db(db_path: Path, category: str, title: str, clauses: list[tuple[str, str]]) -> Database:
    db = Database(db_path)
    if not db.get_notebook(DEFAULT_NOTEBOOK_ID):
        db.create_notebook(DEFAULT_NOTEBOOK_ID, "목포사랑의교회")
    db.upsert_document(
        {
            "id": "doc_main",
            "notebook_id": DEFAULT_NOTEBOOK_ID,
            "title": title,
            "original_filename": "main.pdf",
            "stored_path": "",
            "file_type": "pdf",
            "category": category,
            "priority": 90,
            "page_count": len(clauses),
            "ocr_pages": 0,
            "total_chars": sum(len(b) for _, b in clauses),
            "status": "ready",
            "error_msg": "",
        }
    )
    pages = [{"page_no": i, "text": b, "is_ocr": False, "has_table": False, "has_form": False} for i, (_, b) in enumerate(clauses, 1)]
    chunks = [
        {
            "page_start": i,
            "page_end": i,
            "heading": h,
            "section_path": h,
            "content": b,
            "parent_key": "",
            "context_header": f"[{title} | {h}]",
            "chunk_type": "clause",
            "is_form": False,
            "char_count": len(b),
        }
        for i, (h, b) in enumerate(clauses, 1)
    ]
    db.replace_document_content("doc_main", DEFAULT_NOTEBOOK_ID, pages, chunks)
    return db


def test_top_50_references_and_six_themes() -> None:
    assert len(TOP_50_PPT_REFERENCES) == 50
    domains = {r["domain"] for r in TOP_50_PPT_REFERENCES}
    assert domains == {"big_tech", "consulting", "editorial", "craft", "institutional"}
    assert len(PPT_THEMES) == 6
    for tid in ("keynote_ivory", "executive_navy", "dark_keynote", "kinfolk_sage", "swiss_vermilion", "sanctuary_parchment"):
        assert tid in PPT_THEMES


def test_all_four_content_archetypes_detected_accurately() -> None:
    assert detect_deck_archetype("헌법과 정관에 따라 당회와 공동의회 의결 정족수를 확인한다.", "장로 선거 규정")["id"] == "governance_monograph"
    assert detect_deck_archetype("요한계시록은 신랑 예수님이 신부에게 보내신 사랑의 말씀이며 믿음으로 이긴다.", "요한계시록 강해")["id"] == "sacred_literary"
    assert detect_deck_archetype("연간 예산 결산 및 재정 감사 수입 지출 통계 비율을 보고한다.", "2026 재정 결산")["id"] == "data_executive"
    assert detect_deck_archetype("주일학교 교사 훈련과 소그룹 셀 나눔 실천 워크숍을 4주간 수료한다.", "교사 양육 과정")["id"] == "seminar_workshop"


def test_all_six_themes_and_three_lengths_score_above_95(tmp_path: Path) -> None:
    clauses = [
        ("제1조 목적", "본 세칙은 목포사랑의교회 행정 운영의 투명성과 공정성을 보장하기 위하여 제정하며 모든 부서는 이 기준을 따른다."),
        ("제2조 당회 의결 정족수", "당회는 재적 과반수 출석과 출석 3분의 2 이상 찬성으로 중요 안건을 의결한다. 긴급 안건은 예외로 서면 결의를 할 수 있다."),
        ("제3조 후보 추천 기한", "후보 추천은 공동의회 소집 30일 전까지 인사위원회에 제출해야 하며, 기한을 넘긴 추천은 접수가 불가하다."),
        ("제4조 정기 보고 절차", "제직회는 매 분기 종료 후 14일 이내에 재정 결산 보고서를 제출하고 감사를 받아야 하며 누락 시 주의 조치가 따른다."),
        ("제5조 휴직 및 복직", "유급 직원 휴직 청원은 최소 2주 전 당회에 제출해야 하며 복직 시에는 7일 전 인사위원회 심의를 거쳐야 한다."),
        ("제6조 감사 시행 기준", "감사는 연 2회 실시하며 회계 장부 및 영수증 원본을 대조 점검한다. 중대한 위반이 확인되면 당회에 즉시 보고한다."),
    ]
    db = _seed_db(tmp_path / "gov.db", "시행세칙", "사랑의교회 시행세칙", clauses)

    for length in ("간결", "기본값", "상세"):
        art = generate_studio_artifact(
            db, DEFAULT_NOTEBOOK_ID, "visual_deck",
            options={"format_id": "keynote_ivory", "length": length},
        )
        rep = art["payload"]["quality_report"]
        assert rep["overall_score"] >= 95.0, f"Length {length} scored {rep['overall_score']}: {rep['dimensions']}"
        assert rep["banned_hits"] == 0
        assert rep["consecutive_dups"] == 0

    for theme_id in PPT_THEMES:
        art = generate_studio_artifact(
            db, DEFAULT_NOTEBOOK_ID, "visual_deck",
            options={"format_id": theme_id, "length": "기본값"},
        )
        rep = art["payload"]["quality_report"]
        assert rep["overall_score"] >= 95.0
        # Zero banned AI phrases in serialized slide titles/index tags
        combined = " ".join(
            f"{s.get('index_tag', '')} {s.get('title', '')} {s.get('kicker', '')}"
            for s in art["payload"]["slides"]
        ).upper()
        for ph in BANNED_AI_PHRASES:
            assert ph not in combined

        # Native PPTX renders cleanly with distinct cover background RGB & native table
        pptx_bytes = render_flagship_pptx(art)
        prs = Presentation(io.BytesIO(pptx_bytes))
        expected_rgb = PPT_THEMES[theme_id]["cover_bg"].lstrip("#").upper()
        assert str(prs.slides[0].background.fill.fore_color.rgb) == expected_rgb
        assert prs.slides[0].has_notes_slide
        assert any(any(sh.has_table for sh in sl.shapes) for sl in prs.slides)


def test_ai_art_director_enhancement_preserves_95_plus_and_clamps_cites(tmp_path: Path) -> None:
    clauses = [
        ("제1장 사랑의 편지", "요한계시록은 무서운 공포영화가 아니라 신랑 예수님이 신부인 교회에 보내신 한결같은 사랑의 편지입니다."),
        ("제2장 이기는 자", "끝까지 믿음을 지켜 신랑을 떠나지 않는 성도가 바로 참되게 이기는 자이며 생명의 면류관을 받습니다."),
        ("제3장 일곱 교회", "주님은 일곱 교회 모두에게 들을 귀가 있는 자는 성령이 교회들에게 하시는 말씀을 들으라고 당부하십니다."),
        ("제4장 한 주간 적용", "이번 주 하루에 한 번 말씀을 소리 내어 읽고 작은 순종 한 가지를 실천 노트에 기록하며 기도합니다."),
    ]
    db = _seed_db(tmp_path / "sacred.db", "강의교재", "요한계시록 강해", clauses)
    base = generate_studio_artifact(
        db, DEFAULT_NOTEBOOK_ID, "visual_deck",
        topic="요한계시록 강해",
        options={"format_id": "sanctuary_parchment", "length": "기본값"},
    )
    assert base["payload"]["archetype_id"] == "sacred_literary"
    mock_obj = {
        "slides": [
            {"layout": "cover", "index_tag": "말씀 · 문학 에디토리얼", "title": "신랑이 신부에게 보낸 사랑의 편지", "subtitle": "요한계시록 강해", "colophon": "요한계시록 강해", "speaker_notes": "표지 인사 및 전체 주제를 여는 도입 멘트입니다."},
            {"layout": "hero_metric", "index_tag": "01 핵심 메시지", "metric_value": "7개", "metric_label": "편지를 받은 교회", "title": "주님은 모든 교회에 같은 당부를 남기십니다", "bullets": ["끝까지 믿음을 지키는 것이 이김입니다"], "cite_index": 999, "speaker_notes": "일곱 교회 모두에게 동일한 부탁이 이어진다는 점을 강조합니다."},
            {"layout": "pull_quote", "index_tag": "02 원문 통찰", "title": "공포가 아니라 사랑의 언약으로 읽습니다", "quote": "요한계시록은 무서운 공포영화가 아니라 사랑의 편지입니다.", "cite_index": 1, "speaker_notes": "천천히 낭독하며 청중이 선입견을 내려놓게 합니다."},
            {"layout": "process_rail", "index_tag": "03 묵상 흐름", "title": "말씀을 삶으로 잇는 세 가지 걸음", "steps": [{"num": "01", "heading": "읽기", "detail": "소리 내어 읽기"}, {"num": "02", "heading": "듣기", "detail": "성령의 음성"}, {"num": "03", "heading": "살기", "detail": "작은 순종"}], "cite_index": 4, "speaker_notes": "실천 순서를 1분 동안 간단히 안내합니다."},
            {"layout": "closing_thesis", "index_tag": "마무리", "title": "오늘 들은 한 구절이 한 주를 바꿉니다", "bullets": ["말씀 읽기", "순종 기록", "나눔 준비"], "speaker_notes": "조용한 여운을 남기며 강의를 마칩니다."},
        ]
    }
    with patch("core.ppt_architect.run_ai_json_task", new=AsyncMock(return_value=(mock_obj, "claude"))):
        out = asyncio.run(
            enhance_flagship_deck_with_ai(
                db, base, {"format_id": "sanctuary_parchment", "length": "간결"}
            )
        )
    assert out["mode"] == "ai:claude"
    assert out["payload"]["slides"][1]["doc_id"] == "doc_main"
    assert out["payload"]["quality_report"]["overall_score"] >= 95.0


def test_toc_filter_distinguishes_toc_noise_from_real_clauses() -> None:
    toc_sample = (
        "제2조 장로직의 기원 • 장로의 권한 • 장로의 자격 • 장로의 직무 • 원로 장로 • "
        "은퇴 장로 • 154 • 155 • 156 • 158 • 159"
    )
    toc_ocr_jo = "제6조 제 2 제 3 제 4 제 5 조 조 조 대회 권한과 직무 회집 보고"
    real_clause = (
        "제32조(장로의 자격) 장로는 만 40세 이상 된 입교인으로 무흠히 5년을 경과하고 "
        "신앙이 돈독하며 가정과 교회에서 덕이 있는 자로 공동의회에서 3분의 2 이상 득표로 선출한다."
    )
    assert _is_toc_or_index_chunk("제2조", toc_sample) is True
    assert _is_toc_or_index_chunk("제6조", toc_ocr_jo) is True
    assert _is_toc_or_index_chunk("목차", real_clause) is True
    assert _is_toc_or_index_chunk("제32조(장로의 자격)", real_clause) is False


def test_normalize_slide_fields_repairs_ai_variants_and_exports_pptx() -> None:
    pr = _normalize_slide_fields(
        {
            "slide_no": 4,
            "layout": "process_rail",
            "title": "치리는 당회의 조직에서 출발합니다",
            "steps": [{"label": "치리회", "detail": "성질과 관할"}, {"title": "당회 조직", "desc": "조직과 성수"}],
        }
    )
    assert pr["steps"][0]["heading"] == "치리회"
    assert pr["steps"][0]["num"] == "01"
    assert pr["steps"][1]["heading"] == "당회 조직"
    assert pr["steps"][1]["detail"] == "조직과 성수"

    cm = _normalize_slide_fields(
        {
            "slide_no": 6,
            "layout": "comparison_matrix",
            "title": "사직과 사면 구분",
            "rows": [
                {"label": "사면", "values": ["자유 사면", "권고 사면"]},
                {"label": "사직", "values": ["자유 사직", "권고 사직"]},
            ],
        }
    )
    assert cm["table_headers"] == ["구분", "유형 1", "유형 2"]
    assert cm["table_rows"] == [["사면", "자유 사면", "권고 사면"], ["사직", "자유 사직", "권고 사직"]]

    cd = _normalize_slide_fields(
        {
            "slide_no": 7,
            "layout": "contrast_duet",
            "title": "교단 헌법과 교회 정관",
            "speaker_notes": "정관 항목은 시행세칙과 연결됩니다. 두 문서의 상하 관계는 본문 조항으로 확인합니다.",
        }
    )
    assert len(cd["left_bullets"]) >= 1
    assert len(cd["right_bullets"]) >= 1

    art = {
        "title": "테스트 덱",
        "payload": {
            "theme_id": "swiss_vermilion",
            "slides": [
                {"slide_no": 1, "layout": "cover", "title": "테스트 표지", "subtitle": "부제"},
                pr,
                cm,
                cd,
            ],
        },
    }
    pptx_bytes = render_flagship_pptx(art)
    assert len(pptx_bytes) > 5000
    prs = Presentation(io.BytesIO(pptx_bytes))
    assert len(prs.slides) == 4
    assert any(any(sh.has_table for sh in sl.shapes) for sl in prs.slides)


def test_score_deck_quality_penalizes_blank_body_slides() -> None:
    payload = {
        "theme_id": "swiss_vermilion",
        "theme_palette": PPT_THEMES["swiss_vermilion"],
        "archetype_id": "governance_monograph",
        "slides": [
            {"slide_no": 1, "layout": "cover", "title": "제목", "speaker_notes": "충분히 긴 발표자 노트입니다."},
            {"slide_no": 2, "layout": "hero_metric", "metric_value": "3분의 2", "title": "핵심 정족수", "bullets": ["근거1"], "citation": "헌법 p.10", "speaker_notes": "충분히 긴 발표자 노트입니다."},
            {"slide_no": 3, "layout": "contrast_duet", "title": "빈 슬라이드 테스트", "citation": "헌법 p.12", "speaker_notes": "충분히 긴 발표자 노트입니다."},
            {"slide_no": 4, "layout": "comparison_matrix", "title": "빈 비교표 테스트", "citation": "헌법 p.13", "speaker_notes": "충분히 긴 발표자 노트입니다."},
            {"slide_no": 5, "layout": "closing_thesis", "title": "마무리 결론", "bullets": ["실행1"], "speaker_notes": "충분히 긴 발표자 노트입니다."},
        ],
    }
    rep = score_deck_quality(payload)
    assert rep["overall_score"] < 90.0
    assert rep["grade"] != "S"
    assert rep["empty_body_slides"] == [3, 4]
    assert len(rep["deductions"]) == 2


def test_v15_multimodal_pptx_contains_images_native_charts_tables_and_qr(tmp_path: Path) -> None:
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    from core.ppt_architect import VALID_FLAGSHIP_LAYOUTS, _slide_has_body
    from core.ppt_visual_tools import is_safe_media_filename, get_studio_media_dir

    assert len(VALID_FLAGSHIP_LAYOUTS) == 16
    for lt in ("image_spotlight", "donut_composition", "stat_trio", "hierarchy_tree", "quadrant_matrix", "decision_flow"):
        assert lt in VALID_FLAGSHIP_LAYOUTS

    clauses = [
        ("제1조 목적", "본 세칙은 목포사랑의교회 행정 운영의 투명성과 공정성을 보장하기 위하여 제정하며 모든 부서는 이 기준을 따른다."),
        ("제2조 당회 의결 정족수", "당회는 재적 과반수 출석과 출석 3분의 2 이상 찬성으로 중요 안건을 의결한다. 긴급 안건은 서면 결의를 할 수 있다."),
        ("제3조 후보 추천 기한", "후보 추천은 공동의회 소집 30일 전까지 인사위원회에 제출해야 하며, 기한을 넘긴 추천은 접수가 불가하다."),
        ("제4조 정기 보고 절차", "제직회는 매 분기 종료 후 14일 이내에 재정 결산 보고서를 제출하고 감사를 받아야 하며 누락 시 주의 조치가 따른다."),
        ("제5조 감사 시행 기준", "감사는 연 2회 실시하며 회계 장부 및 영수증 원본을 대조 점검한다. 중대한 위반이 확인되면 당회에 즉시 보고한다."),
        ("제6조 재정 집행 규정", "모든 예산 지출은 재정부 심의와 당회 결의를 거쳐야 하며 집행 후 7일 이내에 정산서를 제출한다."),
    ]
    db = _seed_db(tmp_path / "v15.db", "시행세칙", "사랑의교회 시행세칙", clauses)
    art = generate_studio_artifact(
        db, DEFAULT_NOTEBOOK_ID, "visual_deck",
        options={"format_id": "executive_navy", "length": "상세"},
    )
    media_files = []
    try:
        slides = art["payload"]["slides"]
        assert len(slides) == 11
        for sl in slides:
            assert _slide_has_body(sl), f"Slide {sl.get('slide_no')} ({sl.get('layout')}) has empty body!"
            if sl.get("image_file"):
                media_files.append(sl["image_file"])
                assert is_safe_media_filename(sl["image_file"])
                assert (get_studio_media_dir() / sl["image_file"]).exists()

        tk = art["payload"]["visual_toolkit"]
        assert tk["images"] >= 1
        assert tk["charts"] >= 2
        assert tk["tables"] >= 1
        assert tk["diagrams"] >= 2
        assert tk["qr"] >= 1

        pptx_bytes = render_flagship_pptx(art)
        prs = Presentation(io.BytesIO(pptx_bytes))
        assert len(prs.slides) == 11

        pic_count = 0
        chart_types = set()
        has_table = False
        for sl in prs.slides:
            for sh in sl.shapes:
                if sh.shape_type == MSO_SHAPE_TYPE.PICTURE:
                    pic_count += 1
                if sh.has_chart:
                    chart_types.add(sh.chart.chart_type)
                if sh.has_table:
                    has_table = True
        # At least 1 image_spotlight artwork + 1 QR badge on closing_thesis
        assert pic_count >= 2, f"Expected >=2 embedded pictures (artwork + QR), got {pic_count}"
        assert XL_CHART_TYPE.BAR_CLUSTERED in chart_types
        assert XL_CHART_TYPE.DOUGHNUT in chart_types
        assert has_table
    finally:
        for mf in media_files:
            p = get_studio_media_dir() / mf
            if p.exists():
                p.unlink()


def test_v15_all_four_archetypes_select_distinct_toolkits_and_score_s(tmp_path: Path) -> None:
    from core.ppt_visual_tools import get_studio_media_dir

    cases = [
        ("gov", "시행세칙", "행정 규정", "당회와 공동의회 의결 정족수 및 헌법 정관 규정을 확인한다. 30일 전 제출해야 한다.", "governance_monograph"),
        ("sacred", "강의교재", "요한계시록 강해", "요한계시록은 신랑 예수님이 신부에게 보내신 사랑의 말씀이며 믿음으로 이긴다. 은혜로 승리한다.", "sacred_literary"),
        ("data", "재정보고", "2026 재정 결산", "연간 예산 결산 및 재정 감사 수입 지출 통계 비율을 보고한다. 전년 대비 12% 증가했다.", "data_executive"),
        ("sem", "훈련교재", "교사 워크숍", "주일학교 교사 훈련과 소그룹 셀 나눔 실천 워크숍을 4주간 수료한다. 실습을 진행한다.", "seminar_workshop"),
    ]
    media_files = []
    layout_sets = []
    try:
        for idx, (slug, cat, title, body, expected_arch) in enumerate(cases):
            clauses = [(f"제{i}장 항목 {i}", f"{body} 세부 사항 {i}번 기준을 14일 이내에 검토한다.") for i in range(1, 6)]
            db = _seed_db(tmp_path / f"{slug}.db", cat, title, clauses)
            art = generate_studio_artifact(
                db, DEFAULT_NOTEBOOK_ID, "visual_deck",
                topic=title,
                options={"length": "기본값"},
            )
            assert art["payload"]["archetype_id"] == expected_arch
            assert art["payload"]["quality_report"]["overall_score"] >= 95.0
            for sl in art["payload"]["slides"]:
                if sl.get("image_file"):
                    media_files.append(sl["image_file"])
            layout_sets.append(tuple(s["layout"] for s in art["payload"]["slides"]))
        assert len(set(layout_sets)) >= 3
    finally:
        for mf in media_files:
            p = get_studio_media_dir() / mf
            if p.exists():
                p.unlink()


def test_v15_media_route_blocks_traversal_and_serves_png(tmp_path: Path) -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from core.ppt_visual_tools import is_safe_media_filename, get_studio_media_dir, render_editorial_fallback_png
    from server.auth import AuthUser, require_user
    from server.studio_routes import router as studio_router

    assert is_safe_media_filename("art_123_s2_abcd1234.png") is True
    assert is_safe_media_filename("../secret.png") is False
    assert is_safe_media_filename("..\\secret.png") is False
    assert is_safe_media_filename("evil.exe") is False
    assert is_safe_media_filename("sub/file.png") is False

    fname = "test_probe_v15_guard.png"
    target = get_studio_media_dir() / fname
    target.write_bytes(render_editorial_fallback_png(PPT_THEMES["keynote_ivory"], "Test", "Guard"))
    try:
        app = FastAPI()
        app.include_router(studio_router)
        app.dependency_overrides[require_user] = lambda: AuthUser(role="admin", label="tester")
        client = TestClient(app)

        ok_res = client.get(f"/api/studio/media/{fname}")
        assert ok_res.status_code == 200
        assert ok_res.headers["content-type"] == "image/png"
        assert ok_res.content.startswith(b"\x89PNG")

        bad_res = client.get("/api/studio/media/..%2Fsecret.png")
        assert bad_res.status_code in (400, 404)
    finally:
        if target.exists():
            target.unlink()
