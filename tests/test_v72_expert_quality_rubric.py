from __future__ import annotations

import asyncio
from collections import Counter
from pathlib import Path

from fastapi.testclient import TestClient

from core.church_profile import save_church_profile
from core.database import Database
from core.forms import export_editable_docx, export_editable_hwpx
from core.infographic import render_infographic_html
from core.ingest import ingest_file
from core.lecture_export import (
    export_lecture_docx,
    export_lecture_hwpx,
    export_lecture_pptx,
    render_lecture_handout_html,
)
from core.lecture_store import LectureStore
from core.lecture_studio import build_kakao_notice_v2, generate_lecture_plan
from core.meeting_os import MeetingStore, export_meeting_docx
from core.quality_rubric import (
    ANTI_AI_STYLE_CHARTER,
    RUBRIC_CRITERIA,
    evaluate_deliverable_quality,
    polish_korean_prose,
)
from core.std_publisher import (
    _build_offline_manuscript,
    _render_manuscript_docx,
    _render_manuscript_hwpx,
    _render_publication_html,
)
from server.main import create_app


def test_rubric_has_54_criteria_and_catches_ai_slop():
    assert len(RUBRIC_CRITERIA) == 54
    domains = Counter(c["domain"] for c in RUBRIC_CRITERIA)
    assert len(domains) == 6
    assert all(cnt == 9 for cnt in domains.values())
    assert "탈(脫)-AI" in ANTI_AI_STYLE_CHARTER

    slop = (
        "질문해주신 내용에 대해 안내드리겠습니다. 📌✨🔥\n"
        "오늘은 장로 임기에 대해 알아보겠습니다! 중요한 역할을 합니다.\n"
        "**항목1:** 내용 **항목2:** 내용 **항목3:** 내용 **항목4:** 내용\n"
        "결론적으로 정리하자면 장로 임기는 아마도 규정상 그럴 것이라고 할 수 있습니다. "
        "마음이 따뜻해집니다. 도움이 되셨기를 바랍니다. [source] <cite>x</cite>"
    )
    bad = evaluate_deliverable_quality("qa", {"text": slop})
    assert bad["overall_score"] < 80.0
    weak_ids = {w["id"] for w in bad["below_95"]}
    assert "no_ai_cliches" in weak_ids
    assert "no_emoji_clutter" in weak_ids
    assert "no_bold_colon_spam" in weak_ids
    assert "no_internal_tags" in weak_ids

    polished = polish_korean_prose(slop, kind="qa")
    improved = evaluate_deliverable_quality("qa", {"text": polished})
    assert improved["overall_score"] > bad["overall_score"]
    assert "[source]" not in polished
    assert "<cite>" not in polished
    assert "📌" not in polished


def test_all_6_real_deliverables_score_95_plus_and_api_guard(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path / "data"))
    db_path = tmp_path / "data" / "test_quality_v72.db"
    app = create_app(db_path=db_path)

    with TestClient(app) as client:
        db: Database = app.state.db
        save_church_profile(db, {"church_name": "은혜샘교회"})

        # 1. Q&A Grounded Expert Answer
        qa_answer = (
            "시무장로 임기는 7년이며, 정관 기준이 시행세칙보다 우선 적용됩니다.\n\n"
            "1. 정관 원칙: 시무장로는 7년 시무 후 재신임 절차를 거칩니다. [은혜샘교회 정관 제14조 p.8]\n"
            "2. 세부 절차: 재신임 투표는 공동의회에서 재석 3분의 2 이상의 찬성을 요합니다. [2026년 시행세칙 제22조 p.41]\n"
            "3. 위계 적용: 교단 헌법과 정관, 시행세칙이 함께 검색된 경우 상위 법규(총회헌법 > 정관 > 시행세칙)를 기준으로 판단합니다.\n\n"
            "### 참고 출처\n"
            "- 은혜샘교회 정관 제14조 (p.8)\n"
            "- 2026년 시행세칙 제22조 (p.41)"
        )
        r_qa = evaluate_deliverable_quality(
            "qa",
            {"text": polish_korean_prose(qa_answer, kind="qa")},
            context={"church_name": "은혜샘교회", "forbidden_church_name": "목포사랑의교회"},
        )
        assert r_qa["overall_score"] >= 95.0, f"QA failed: {r_qa['overall_score']} {r_qa['below_95']}"

        # 2. Autofill Form (DOCX + HWPX)
        form = {
            "id": "frm_test_01",
            "title": "휴직 청원서",
            "category": "행정 서식",
            "doc_title": "은혜샘교회 시행세칙",
            "page_start": 25,
            "page_end": 25,
            "fields": ["성명", "직분", "소속 부서", "휴직 기간", "사유"],
            "sample_text": "위와 같이 휴직을 청원하오니 허락하여 주시기 바랍니다.",
        }
        filled = {
            "document_title": "휴직 청원서",
            "fields": [
                {"label": "성명", "value": "김은혜"},
                {"label": "직분", "value": "부목사"},
                {"label": "소속 부서", "value": "교육선교부"},
                {"label": "휴직 기간", "value": "2027-01-01 ~ 2027-03-31 (3개월)"},
                {"label": "사유", "value": "가족 돌봄 휴직 신청 (시행세칙 제18조 p.25 근거)"},
            ],
            "body_paragraphs": ["위 기간 동안 휴직을 청원하오니 검토 후 결재하여 주시기 바랍니다."],
            "date_line": "2026년 12월 23일",
            "signer_line": "청원인: 김은혜 (인)",
            "recipient_line": "은혜샘교회 당회장 귀하",
        }
        form_docx = export_editable_docx(form, filled_data=filled, out_path=tmp_path / "form.docx")
        form_hwpx = export_editable_hwpx(form, filled_data=filled, out_path=tmp_path / "form.hwpx")
        form_text = (
            "휴직 청원서 (결재: 기안 → 검토 → 결재)\n"
            "성명: 김은혜, 직분: 부목사, 기간: 3개월 (시행세칙 제18조 p.25 근거)\n"
            "2026년 12월 23일 / 청원인: 김은혜 (인) / 은혜샘교회 당회장 귀하\n"
            "참고 출처: 은혜샘교회 시행세칙 p.25"
        )
        r_form = evaluate_deliverable_quality(
            "form",
            {"text": form_text, "docx_path": str(form_docx), "hwpx_path": str(form_hwpx)},
            context={"church_name": "은혜샘교회", "forbidden_church_name": "목포사랑의교회"},
        )
        assert r_form["overall_score"] >= 95.0, f"Form failed: {r_form['overall_score']} {r_form['below_95']}"

        # 3. Meeting Minutes (DOCX)
        m_store = MeetingStore(db_path=tmp_path / "data" / "meetings.db")
        mtg = m_store.create_meeting(
            db,
            {
                "meeting_type": "당회",
                "title": "12월 정기 당회",
                "meeting_date": "2026-12-23",
                "location": "당회실",
                "chairperson": "담임목사",
                "secretary": "홍서기",
                "total_members": 10,
                "present_members": 8,
                "proxy_members": 0,
                "agenda": [
                    {
                        "title": "2027년 예산안 심의",
                        "result": "가결",
                        "summary": "각 부서 예산 요구안 검토 후 예비비 5% 편성으로 조정함.",
                        "resolution": "2027년 일반회계 예산안을 원안 가결한다. (근거: 정관 제21조)",
                    }
                ],
                "notes": "차기 임시 당회는 2027년 1월 10일 오후 2시 소집.",
            },
        )
        mtg_docx = export_meeting_docx(db, mtg)
        mtg_text = (
            "은혜샘교회 당회 회의록 · 결의록 (정족수 충족: 재적 10명 / 출석 8명)\n"
            "안건 1. 2027년 예산안 심의 [가결]\n"
            "결의 주문: 2027년 일반회계 예산안을 원안 가결한다. (근거: 정관 제21조 p.14)\n"
            "의장: 담임목사 (인) / 서기: 홍서기 (인)"
        )
        r_mtg = evaluate_deliverable_quality(
            "meeting",
            {"text": mtg_text, "docx_path": str(mtg_docx)},
            context={"church_name": "은혜샘교회", "forbidden_church_name": "목포사랑의교회"},
        )
        assert r_mtg["overall_score"] >= 95.0, f"Meeting failed: {r_mtg['overall_score']} {r_mtg['below_95']}"

        # 4. Standardization Manual (HTML + DOCX + HWPX)
        board = {"id": "b1", "title": "재정·회계 처리", "category": "재정부", "work_type": "규정 제정", "description": ""}
        ms = _build_offline_manuscript(board, [], [], [], [], church_name="은혜샘교회")
        man_html = _render_publication_html(
            board=board,
            manuscript=ms,
            law_audit=[{"source": "정관 제18조", "status": "정합 확인", "note": "결재 위계 일치"}],
            vote_summary=[],
            version_label="v1.0",
            created_by="관리자",
            pdf_template={"church_name": "은혜샘교회"},
        )
        man_docx = _render_manuscript_docx(
            board, ms, [], [], "v1.0", tmp_path / "manual.docx", pdf_template={"church_name": "은혜샘교회"}
        )
        man_hwpx = _render_manuscript_hwpx(
            board, ms, [], [], "v1.0", tmp_path / "manual.hwpx", pdf_template={"church_name": "은혜샘교회"}
        )
        r_man = evaluate_deliverable_quality(
            "manual",
            {"html": man_html, "docx_path": str(man_docx), "hwpx_path": str(man_hwpx)},
            context={"church_name": "은혜샘교회", "forbidden_church_name": "목포사랑의교회"},
        )
        assert r_man["overall_score"] >= 95.0, f"Manual failed: {r_man['overall_score']} {r_man['below_95']}"

        # 5. Lecture Plan + Kakao Notice + Exports (DOCX/HTML/HWPX/PPTX) + Infographic
        book_file = tmp_path / "disciple_book.txt"
        book_file.write_text(
            "제1장 복음의 핵심\n\n"
            "하나님의 사랑은 요한복음 3:16 말씀에 선명하게 기록되어 있습니다. "
            "성도는 매주 소그룹 안에서 말씀과 순종을 연결해야 합니다.\n\n"
            "제자는 자신의 일정과 재정을 복음의 우선순위 아래 다시 배치할 때 실질적 변화를 경험합니다.",
            encoding="utf-8",
        )
        ing = ingest_file(db=db, notebook_id="mokpo-sarang-church", source_path=book_file, title="제자의 길")
        doc_id = str(ing[0].get("doc_id") or ing[0].get("id"))
        l_store = LectureStore(db_path=tmp_path / "data" / "lectures.db")
        plan = asyncio.run(
            generate_lecture_plan(
                db=db,
                store=l_store,
                doc_id=doc_id,
                page_start=1,
                page_end=2,
                lecture_mode="discipleship",
                duration_minutes=50,
                use_ai=False,
            )
        )
        # Attach a private_note block to verify strict leak isolation across ALL exports
        plan["blocks"].append(
            {
                "id": "blk_priv_99",
                "type": "private_note",
                "order": len(plan["blocks"]),
                "title": "강사 메모",
                "body": "SECRET_PASTOR_ONLY_MARKER_XYZ",
                "quote": "",
                "minutes": 0,
                "citations": [],
                "origin": "human",
                "locked_by_human": True,
                "private": True,
            }
        )
        r_lec = evaluate_deliverable_quality("lecture", {"plan": plan})
        assert r_lec["overall_score"] >= 95.0, f"Lecture failed: {r_lec['overall_score']} {r_lec['below_95']}"

        kakao = build_kakao_notice_v2(plan)
        r_kakao = evaluate_deliverable_quality(
            "kakao",
            {"text": kakao["pre_notice"] + "\n\n" + kakao["post_review"], "kakao_cards": kakao},
            context={"secret_private_marker": "SECRET_PASTOR_ONLY_MARKER_XYZ"},
        )
        assert r_kakao["overall_score"] >= 95.0, f"Kakao failed: {r_kakao['overall_score']} {r_kakao['below_95']}"

        lec_docx = export_lecture_docx(plan, variant="student_worksheet", theme="academy_workbook")
        lec_hwpx = export_lecture_hwpx(plan, variant="student_worksheet", theme="academy_workbook")
        lec_pptx = export_lecture_pptx(plan, theme="sanctuary_dark")
        lec_html = render_lecture_handout_html(plan, variant="student_worksheet", theme="academy_workbook")
        r_exp = evaluate_deliverable_quality(
            "lecture_export",
            {
                "plan": plan,
                "html": lec_html,
                "docx_path": str(lec_docx),
                "hwpx_path": str(lec_hwpx),
                "pptx_path": str(lec_pptx),
            },
            context={"secret_private_marker": "SECRET_PASTOR_ONLY_MARKER_XYZ"},
        )
        assert r_exp["overall_score"] >= 95.0, f"Lecture export failed: {r_exp['overall_score']} {r_exp['below_95']}"

        ig_html = render_infographic_html(plan, template_id="academy_quadrant")
        r_ig = evaluate_deliverable_quality(
            "infographic",
            {"plan": plan, "html": ig_html},
            context={"secret_private_marker": "SECRET_PASTOR_ONLY_MARKER_XYZ"},
        )
        assert r_ig["overall_score"] >= 95.0, f"Infographic failed: {r_ig['overall_score']} {r_ig['below_95']}"

        # API auth guard & response check
        assert client.post("/api/quality/evaluate", json={"deliverable_type": "qa", "payload": {"text": "test"}}).status_code == 401
        login = client.post("/api/auth/login", json={"pin": "1234", "label": "편집자", "client_id": "q_v72"}).json()
        hdr = {"Authorization": f"Bearer {login['token']}"}
        r_api = client.post(
            "/api/quality/evaluate",
            json={"deliverable_type": "qa", "payload": {"text": qa_answer}},
            headers=hdr,
        )
        assert r_api.status_code == 200
        body = r_api.json()
        assert body["ok"] is True
        assert body["criteria_count"] == 54
        assert body["passed_95"] is True
