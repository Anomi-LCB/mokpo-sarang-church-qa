from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from core.church_profile import save_church_profile
from core.config import DEFAULT_NOTEBOOK_ID
from core.database import Database
from core.infographic import render_infographic_html
from core.ingest import ingest_file
from core.quality_rubric import evaluate_deliverable_quality, polish_korean_prose
from core.std_publisher import (
    _build_offline_manuscript,
    _render_manuscript_docx,
    _render_manuscript_hwpx,
    _render_publication_html,
)
from core.std_store import StandardizationStore
from server.main import create_app


def _login_headers(client: TestClient, pin: str = "0000") -> dict[str, str]:
    r = client.post("/api/auth/login", json={"pin": pin, "label": "테스터", "client_id": "v73_test"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_domain6_deinflation_no_free_100_on_slop() -> None:
    slop = (
        "질문해주신 내용에 대해 안내드리겠습니다. 📌✨🔥\n"
        "오늘은 장로 임기에 대해 알아보겠습니다! 중요한 역할을 합니다.\n"
        "**항목1:** 내용 **항목2:** 내용 **항목3:** 내용 **항목4:** 내용\n"
        "결론적으로 정리하자면 아마도 규정상 그럴 것이라고 할 수 있습니다. "
        "마음이 따뜻해집니다. 도움이 되셨기를 바랍니다. [source] <cite>x</cite>"
    )
    bad = evaluate_deliverable_quality("qa", {"text": slop})
    assert bad["overall_score"] < 75.0, f"Slop should score < 75, got {bad['overall_score']}"
    assert bad["domain_scores"]["recursive_quality_loop"] < 80.0, (
        f"Domain 6 inflated on slop: {bad['domain_scores']['recursive_quality_loop']}"
    )

    clean = polish_korean_prose(
        "시무장로 임기는 7년이며, 정관 기준이 시행세칙보다 우선 적용됩니다.\n\n"
        "1. 정관 원칙: 시무장로는 7년 시무 후 재신임 절차를 거칩니다. [은혜샘교회 정관 제14조 p.8]\n"
        "2. 세부 절차: 재신임 투표는 공동의회에서 재석 3분의 2 이상의 찬성을 요합니다. [시행세칙 제22조 p.41]\n"
        "3. 위계 적용: 총회헌법 > 정관 > 시행세칙 순으로 판단합니다.\n\n"
        "### 참고 출처\n- 은혜샘교회 정관 제14조 (p.8)\n- 시행세칙 제22조 (p.41)",
        kind="qa",
    )
    good = evaluate_deliverable_quality("qa", {"text": clean}, context={"church_name": "은혜샘교회"})
    assert good["overall_score"] >= 95.0, f"Clean QA failed: {good['overall_score']} {good['below_95']}"
    assert good["domain_scores"]["recursive_quality_loop"] >= 95.0


def test_std_board_real_quality_evaluation_endpoint(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path / "data"))
    app = create_app(db_path=tmp_path / "data" / "v73_std.db")

    with TestClient(app) as client:
        db: Database = app.state.db
        save_church_profile(db, {"church_name": "은혜샘교회"})
        store = StandardizationStore(db_path=db.db_path)
        board = store.create_board(
            title="재정·회계 처리 표준안",
            category="재정부",
            work_type="규정 제정",
            description="지출 결의 및 영수증 정산 기준을 정리합니다.",
            created_by="관리자",
        )
        bid = board["id"]

        # Unauthenticated request must be rejected
        assert client.post(f"/api/std/boards/{bid}/evaluate-quality").status_code == 401

        hdrs = _login_headers(client)

        # Before publication: real draft preview evaluation
        r_draft = client.post(f"/api/std/boards/{bid}/evaluate-quality", headers=hdrs)
        assert r_draft.status_code == 200, r_draft.text
        draft_data = r_draft.json()
        assert draft_data["ok"] is True
        assert draft_data["source_kind"] == "draft_preview"
        assert draft_data["criteria_count"] == 54
        assert draft_data["overall_score"] >= 95.0, f"Draft below 95: {draft_data['below_95']}"

        # After publication: real compiled HTML/DOCX/HWPX evaluation
        ms = _build_offline_manuscript(board, [], [], [], [], church_name="은혜샘교회")
        html_snap = _render_publication_html(
            board=board,
            manuscript=ms,
            law_audit=[{"source": "정관 제18조", "status": "정합 확인", "note": "결재 위계 일치"}],
            vote_summary=[],
            version_label="v1.0",
            created_by="관리자",
            pdf_template={"church_name": "은혜샘교회"},
        )
        docx_p = _render_manuscript_docx(
            board, ms, [], [], "v1.0", tmp_path / "data" / "pub.docx", pdf_template={"church_name": "은혜샘교회"}
        )
        hwpx_p = _render_manuscript_hwpx(
            board, ms, [], [], "v1.0", tmp_path / "data" / "pub.hwpx", pdf_template={"church_name": "은혜샘교회"}
        )
        store.create_publication(
            board_id=bid,
            version_label="v1.0",
            title=board["title"],
            pdf_path="",
            docx_path=str(docx_p),
            hwpx_path=str(hwpx_p),
            html_snapshot=html_snap,
            committee_report={},
            law_audit=[],
            manuscript=ms,
            created_by="관리자",
        )

        r_pub = client.post(f"/api/std/boards/{bid}/evaluate-quality", headers=hdrs)
        assert r_pub.status_code == 200, r_pub.text
        pub_data = r_pub.json()
        assert pub_data["ok"] is True
        assert pub_data["source_kind"] == "publication"
        assert "v1.0" in pub_data["source_label"]
        assert pub_data["overall_score"] >= 95.0, f"Pub below 95: {pub_data['below_95']}"


def test_live_qa_sse_emits_polished_replace_and_done(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path / "data"))
    app = create_app(db_path=tmp_path / "data" / "v73_sse.db")

    async def _fake_cli(*args, **kwargs):
        yield ("claude", "질문해주신 내용에 대해 안내드리겠습니다. 📌\n")
        yield ("claude", "장로 후보자 추천 나이는 만 40세 이상입니다. [시행세칙 제15조 p.22] [source]\n")
        yield ("claude", "알아보겠습니다. 도움이 되셨기를 바랍니다.")

    with TestClient(app) as client:
        db: Database = app.state.db
        doc_file = tmp_path / "policy.txt"
        doc_file.write_text(
            "제15조 (장로 후보자 추천 나이)\n장로 후보자는 만 40세 이상 무흠 세례교인 7년 이상인 자로 한다.\n",
            encoding="utf-8",
        )
        ingest_file(db=db, notebook_id=DEFAULT_NOTEBOOK_ID, source_path=doc_file, title="시행세칙 테스트")
        hdrs = _login_headers(client)

        with patch("server.main.stream_cli_with_failover", side_effect=_fake_cli):
            r = client.post(
                "/api/chat/stream",
                headers=hdrs,
                json={
                    "notebook_id": DEFAULT_NOTEBOOK_ID,
                    "query": "장로 후보자 추천 나이 기준",
                    "mode": "auto",
                    "instant": False,
                },
            )
        assert r.status_code == 200, r.text
        events: list[tuple[str, dict]] = []
        for block in r.text.split("\n\n"):
            ev = ""
            data_s = ""
            for ln in block.splitlines():
                if ln.startswith("event:"):
                    ev = ln[6:].strip()
                elif ln.startswith("data:"):
                    data_s += ln[5:].strip()
            if ev and data_s:
                events.append((ev, json.loads(data_s)))

        replaces = [d for e, d in events if e == "replace"]
        dones = [d for e, d in events if e == "done"]
        assert replaces, "Expected event: replace when polish_korean_prose cleaned raw streamed text"
        assert dones, "Expected event: done"
        polished_text = dones[-1].get("polished_text", "")
        assert polished_text and polished_text == replaces[-1]["text"]
        assert "[source]" not in polished_text
        assert "📌" not in polished_text
        assert "알아보겠습니다" not in polished_text
        assert "도움이 되셨기를 바랍니다" not in polished_text
        assert "만 40세" in polished_text


def test_infographic_zero_hymn_swiss_grid_all_templates() -> None:
    plan = {
        "title": "복음의 핵심 원리",
        "subtitle": "말씀과 순종의 균형",
        "doc_title": "제자의 길",
        "page_start": 1,
        "page_end": 12,
        "core_summary_3lines": [
            "복음은 은혜로 시작해 순종으로 열매 맺습니다.",
            "성경 요한복음 3:16 말씀을 삶의 기준으로 삼습니다.",
            "소그룹 점검표를 통해 매주 실천을 돌아봅니다.",
        ],
        "homework": {
            "memory_verse": "요한복음 3:16",
            "daily_missions": ["하루 10분 본문 묵상", "가족과 감사 1가지 나누기"],
        },
        "hymns": [{"kind": "hymnal", "number": 250, "title": "구주의 십자가 보혈로"}],
        "blocks": [
            {
                "id": "b1",
                "type": "thesis",
                "title": "은혜의 우선성",
                "body": "구원은 행위가 아닌 은혜로 주어집니다. (p.3)",
                "minutes": 15,
                "citations": [{"page": 3, "verified": True}],
            },
            {
                "id": "b2",
                "type": "application",
                "title": "삶의 실천",
                "body": "이번 주 소그룹에서 순종 사례 1가지를 나눕니다. (p.9)",
                "minutes": 15,
                "citations": [{"page": 9, "verified": True}],
            },
        ],
    }

    templates = (
        "academy_quadrant",
        "sanctuary_card",
        "flow",
        "cards",
        "matrix",
        "mindmap",
        "poster",
        "tracker",
    )
    for tmpl in templates:
        html_out = render_infographic_html(plan, template_id=tmpl, palette_id="navy")
        assert "추천 찬양" not in html_out, f"Legacy hymn bar leaked in {tmpl}"
        assert "은혜로운 찬양" not in html_out, f"Legacy hymn placeholder leaked in {tmpl}"
        if tmpl not in ("academy_quadrant", "sanctuary_card"):
            assert "border-top: 4px solid" in html_out, f"Expected Swiss masthead accent rule in {tmpl}"
        rep = evaluate_deliverable_quality("infographic", {"html": html_out})
        assert rep["overall_score"] >= 95.0, f"Infographic {tmpl} scored {rep['overall_score']}: {rep['below_95']}"
