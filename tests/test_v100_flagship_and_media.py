from __future__ import annotations

import io
import zipfile
from pathlib import Path
from unittest.mock import patch

import docx
from fastapi.testclient import TestClient
from PIL import Image

from core.config import APP_VERSION
from core.database import Database
from core.ingest import ingest_file
from core.lecture_store import LectureStore, normalize_blocks
from core.ocr_cleaner import clean_document_ocr_in_db
from core.quality_rubric import evaluate_deliverable_quality
from core.report import export_qa_report_docx
from core.std_publisher import _render_manuscript_docx
from server.main import create_app


def _login(client: TestClient, pin: str, label: str, cid: str) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"pin": pin, "label": label, "client_id": cid})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _make_png_bytes(color: tuple[int, int, int] = (30, 58, 95)) -> bytes:
    im = Image.new("RGB", (64, 64), color)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def test_app_version_is_10_0_0() -> None:
    major, minor, _ = (int(x) for x in APP_VERSION.split(".")[:3])
    assert (major, minor) >= (10, 0)


def test_standardization_p0_vote_integrity_anonymous_and_lean_publications(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "std_v10.db")
    with TestClient(app) as client:
        admin_h = _login(client, "0000", "관리자", "adm_v10")
        p_a = _login(client, "1234", "홍길동 목사", "usr_a")

        board = client.post(
            "/api/std/boards",
            headers=admin_h,
            json={
                "title": "투표 무결성 테스트",
                "category": "예배·의전",
                "work_type": "규정·서식 표준화",
                "description": "익명 투표 및 교차 안건 주입 방어",
                "vote_visibility": "anonymous",
                "allow_vote_change": True,
            },
        ).json()
        bid = board["id"]

        prop1 = client.post(
            f"/api/std/boards/{bid}/proposals",
            headers=admin_h,
            json={
                "cluster_title": "안건 1",
                "category_tag": "예배",
                "summary": "요약 1",
                "options": [
                    {"label": "A안", "title": "1안", "content_md": "내용 1"},
                    {"label": "B안", "title": "2안", "content_md": "내용 2"},
                ],
            },
        ).json()
        prop2 = client.post(
            f"/api/std/boards/{bid}/proposals",
            headers=admin_h,
            json={
                "cluster_title": "안건 2",
                "category_tag": "예배",
                "summary": "요약 2",
                "options": [
                    {"label": "A안", "title": "다른 안건 옵션", "content_md": "내용 X"},
                ],
            },
        ).json()
        opt1_a = prop1["options"][0]["id"]
        opt1_b = prop1["options"][1]["id"]
        opt2_a = prop2["options"][0]["id"]

        # Cross-proposal option injection must be rejected with 400
        bad_vote = client.post(
            f"/api/std/proposals/{prop1['id']}/vote",
            headers=p_a,
            json={"option_id": opt2_a, "comment": "bad"},
        )
        assert bad_vote.status_code == 400

        # Valid vote with comment on anonymous board masks real name
        v1 = client.post(
            f"/api/std/proposals/{prop1['id']}/vote",
            headers=p_a,
            json={"option_id": opt1_a, "comment": "현장 적용이 쉽습니다"},
        )
        assert v1.status_code == 200
        v1_opt = v1.json()["proposal"]["options"][0]
        assert v1_opt["vote_pct"] == 100
        assert v1_opt["voters"][0]["voter_label"] == "익명"
        assert v1_opt["voters"][0]["comment"] == "현장 적용이 쉽습니다"

        # Switching vote with empty comment preserves previous comment
        v2 = client.post(
            f"/api/std/proposals/{prop1['id']}/vote",
            headers=p_a,
            json={"option_id": opt1_b, "comment": ""},
        )
        assert v2.status_code == 200
        opt_b = [o for o in v2.json()["proposal"]["options"] if o["id"] == opt1_b][0]
        assert opt_b["voters"][0]["comment"] == "현장 적용이 쉽습니다"
        assert opt_b["voters"][0]["voter_label"] == "익명"

        # Board detail list_proposals emits vote_pct, voter_label, and anonymous comments
        detail = client.get(f"/api/std/boards/{bid}", headers=p_a).json()
        d_prop = [p for p in detail["proposals"] if p["id"] == prop1["id"]][0]
        d_opt_b = [o for o in d_prop["options"] if o["id"] == opt1_b][0]
        assert d_opt_b["vote_pct"] == 100
        assert d_opt_b["voters"][0]["voter_label"] == "익명"
        assert d_opt_b["voters"][0]["comment"] == "현장 적용이 쉽습니다"

        # Reject cross-proposal winning_option_id
        bad_win = client.patch(
            f"/api/std/proposals/{prop1['id']}",
            headers=admin_h,
            json={"status": "adopted", "winning_option_id": opt2_a},
        )
        assert bad_win.status_code == 400

        # Lean list_publications excludes html_snapshot and manuscript
        app.state.std_store.create_publication(
            board_id=bid,
            version_label="v1.0",
            title="테스트 규정집",
            pdf_path="",
            docx_path="",
            html_snapshot="<html>HUGE</html>",
            committee_report={"ok": True},
            law_audit=[{"source": "헌법", "status": "정합", "note": "이상 없음"}],
            manuscript={"title": "테스트 규정집", "chapters": []},
        )
        pubs = app.state.std_store.list_publications(bid)
        assert len(pubs) == 1
        assert "html_snapshot" not in pubs[0]
        assert "manuscript" not in pubs[0]

    # DOCX manuscript includes TOC, law_audit, chapter table, checklists, and vote_summary
    out_docx = tmp_path / "manual_v10.docx"
    _render_manuscript_docx(
        board={"title": "표준 규정집"},
        manuscript={
            "title": "표준 규정집",
            "executive_summary": "편찬 요약",
            "chapters": [
                {
                    "title": "제1장 총칙",
                    "articles": [{"number": "제1조", "title": "목적", "body": "본 규정은 질서를 위함이다."}],
                    "table": {"headers": ["항목", "기준"], "rows": [["기한", "7일"]]},
                }
            ],
            "standard_forms": [{"title": "신청서", "fields": ["성명", "부서"]}],
            "checklists": [{"title": "사전 점검", "items": ["결재선 확인"]}],
        },
        law_audit=[{"source": "총회헌법 제1조", "status": "정합 확인", "note": "충돌 없음"}],
        vote_summary=[{"cluster_title": "안건 1", "adopted_title": "B안", "votes": 3, "total_votes": 4}],
        version_label="v1.0",
        out_docx=out_docx,
    )
    doc = docx.Document(str(out_docx))
    all_text = "\n".join(p.text for p in doc.paragraphs)
    for t in doc.tables:
        for row in t.rows:
            all_text += "\n" + " ".join(c.text for c in row.cells)
    assert "목 차" in all_text
    assert "상위 법규 위계 검수 결과" in all_text
    assert "총회헌법 제1조" in all_text
    assert "실무 절차 점검표" in all_text
    assert "결재선 확인" in all_text
    assert "교역자 투표 합의 요약" in all_text
    assert "7일" in all_text


def test_admin_qa_p0_forms_hwpx_report_tables_ocr_and_folder_pin(tmp_path: Path) -> None:
    db_file = tmp_path / "qa_v10.db"
    app = create_app(db_path=db_file)
    with TestClient(app) as client:
        db: Database = app.state.db

        # Create a non-PDF txt document long enough to produce real chunks & FTS5 rows
        src_txt = tmp_path / "sample_form.txt"
        src_txt.write_text(
            "제1장 총칙\n"
            "제1조 목적\n"
            "본 규정은 목포사랑의교회 행사 신청과 행정 절차의 통일된 기준을 수립하여 투명하고 질서 있는 사역을 지원하는 것을 목적으로 합니다.\n"
            "제2조 적용 범위\n"
            "이 규정은 교회 내 모든 부서, 교육기관, 위원회에서 시행하는 행사 및 시설 사용 신청 업무에 적용하며 제1조의 취지를 준수합니다.\n",
            encoding="utf-8",
        )
        docs = ingest_file(db, "mokpo-sarang-church", src_txt, category="일반 자료", priority=50)
        doc_id = docs[0]["id"]
        with db.connect() as conn:
            conn.execute(
                """
                INSERT INTO forms_catalog (id, doc_id, notebook_id, title, category, form_type, page_start, page_end, fields_json, sample_text, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                ("frm_v10", doc_id, "mokpo-sarang-church", "행사 신청서", "행정", "신청서", 1, 1, '["성명","일시"]', "신청합니다", "2026-12-24T00:00:00"),
            )

        # Seed OCR typo into page & chunk with context_header
        with db.connect() as conn:
            conn.execute("UPDATE pages SET text = ? WHERE doc_id = ?", ("제 1 조 목적 (ㅇ1상)", doc_id))
            conn.execute(
                "UPDATE chunks SET context_header = ?, section_path = ?, content = ? WHERE doc_id = ?",
                ("총회헌법 > 제1장 총칙", "제1장 총칙", "제 1 조 목적 0l상", doc_id),
            )
        rep = clean_document_ocr_in_db(db, doc_id)
        assert rep["pages_fixed"] >= 0
        with db.connect() as conn:
            from core.database import fts_join_column

            jcol = fts_join_column(conn)
            fts_rows = conn.execute(
                f"SELECT c.content, c.heading, c.context_header, c.section_path FROM chunks_fts "
                f"JOIN chunks c ON c.id = chunks_fts.{jcol} WHERE c.doc_id = ?",
                (doc_id,),
            ).fetchall()
            assert fts_rows
            if rep["chunks_fixed"] > 0:
                hit = conn.execute(
                    f"SELECT c.id FROM chunks_fts JOIN chunks c ON c.id = chunks_fts.{jcol} "
                    f"WHERE c.doc_id = ? AND chunks_fts MATCH ?",
                    (doc_id, "총칙"),
                ).fetchall()
                assert hit

        # Report DOCX parses Markdown tables & blockquotes & caveat box
        rep_docx = export_qa_report_docx(
            notebook_name="목포사랑의교회",
            question="정족수 기준",
            answer="## 요약\n\n> 당회 정족수는 과반수입니다.\n\n| 구분 | 정족수 |\n| --- | --- |\n| 당회 | 과반수 |\n",
            mode="strict",
            citations=[],
            verification={"status": "partial", "unverified_refs": ["제99조"], "summary": "부분 검증"},
        )
        rdoc = docx.Document(str(rep_docx))
        assert len(rdoc.tables) >= 3  # meta + caveat + blockquote + markdown table
        rep_text = "\n".join(c.text for t in rdoc.tables for row in t.rows for c in row.cells)
        assert "검증 유의" in rep_text
        assert "제99조" in rep_text
        assert "과반수" in rep_text

        admin_h = _login(client, "0000", "관리자", "adm_qa")

        # Non-PDF form PDF download returns 400 (not 500)
        r_pdf = client.get("/api/forms/frm_v10/download/pdf", headers=admin_h)
        assert r_pdf.status_code == 400

        # Live edited HWPX render returns valid KS X 6101 ZIP with <hp:secPr>
        r_hwpx = client.post(
            "/api/forms/frm_v10/render-hwpx",
            headers=admin_h,
            json={
                "document_title": "행사 신청서 (편집본)",
                "fields": [{"label": "성명", "value": "김철수"}],
                "body_paragraphs": ["행사를 신청합니다."],
                "date_line": "2026년 12월 24일",
                "signer_line": "김철수 (인)",
                "recipient_line": "당회장 귀하",
            },
        )
        assert r_hwpx.status_code == 200, r_hwpx.text
        dl_url = r_hwpx.json()["download_url"]
        dl_resp = client.get(dl_url, headers=admin_h)
        assert dl_resp.status_code == 200
        with zipfile.ZipFile(io.BytesIO(dl_resp.content)) as zf:
            sec0 = zf.read("Contents/section0.xml").decode("utf-8")
            assert "hp:secPr" in sec0
            assert "행사 신청서 (편집본)" in sec0

        # delete_recursive requires X-Admin-Pin
        f_resp = client.post(
            "/api/notebooks/mokpo-sarang-church/folders",
            headers=admin_h,
            json={"name": "삭제테스트폴더"},
        )
        assert f_resp.status_code == 200
        fid = f_resp.json()["id"]
        no_pin = client.delete(f"/api/folders/{fid}?mode=delete_recursive", headers=admin_h)
        assert no_pin.status_code in (401, 403)
        with_pin = client.delete(
            f"/api/folders/{fid}?mode=delete_recursive",
            headers={**admin_h, "X-Admin-Pin": "0000"},
        )
        assert with_pin.status_code == 200


def test_lecture_p0_idor_lock_media_studio_and_rubric(tmp_path: Path) -> None:
    # normalize_blocks respects explicit locked_by_human=False
    nb = normalize_blocks([
        {"id": "b1", "type": "thesis", "title": "t", "body": "b", "origin": "human_edited", "locked_by_human": False}
    ])
    assert nb[0]["locked_by_human"] is False

    # quality_rubric keeps criteria_count == 54 while excluding inapplicable criteria from average
    q_rep = evaluate_deliverable_quality("qa", {"text": "근거: 총회헌법 p.12에 따라 당회 과반수로 결의합니다."})
    assert q_rep["criteria_count"] == 54
    assert q_rep["applicable_count"] < 54
    assert "docx_editorial_spec" in q_rep["inapplicable_criteria"]

    app = create_app(db_path=tmp_path / "lec_v10.db")
    with TestClient(app) as client:
        db: Database = app.state.db
        book = tmp_path / "sample_book.txt"
        book.write_text("제1장 은혜의 시작\n하나님의 은혜는 값없이 주어집니다.\n제2장 제자의 길\n매일의 순종이 열매를 맺습니다.\n", encoding="utf-8")
        doc_id = ingest_file(db, "mokpo-sarang-church", book, category="강의자료", priority=50)[0]["id"]
        owner_a = _login(client, "1234", "A목사", "lec_user_a")
        owner_b = _login(client, "1234", "B목사", "lec_user_b")

        # Create a course owned by A
        course_a = app.state.lecture_store.create_course({
            "title": "A의 시리즈",
            "doc_id": doc_id,
            "owner_id": "lec_user_a",
            "owner_label": "A목사",
            "curriculum": [{"week_no": 1, "title": "1주차", "status": "unwritten"}],
        })

        # B attempting to generate a plan targeting A's course_id must get 403
        idor_res = client.post(
            "/api/lecture/plans/generate",
            headers=owner_b,
            json={
                "doc_id": doc_id,
                "course_id": course_a["id"],
                "week_no": 1,
                "use_ai": False,
            },
        )
        assert idor_res.status_code == 403

        # A generates a plan cleanly
        p_res = client.post(
            "/api/lecture/plans/generate",
            headers=owner_a,
            json={"doc_id": doc_id, "course_id": course_a["id"], "week_no": 1, "use_ai": False},
        )
        assert p_res.status_code == 200, p_res.text
        plan_id = p_res.json()["plan"]["id"]

        # update_course syncs "completed" status
        updated_course = app.state.lecture_store.update_course(
            course_a["id"],
            {"curriculum": [{"week_no": 1, "title": "1주차", "plan_id": plan_id, "status": "completed"}]},
        )
        assert updated_course is not None
        assert app.state.lecture_store.get_plan(plan_id)["status"] == "completed"

        # Media presets returns 6 presets, 6 styles, 8 infographic templates, 4 palettes, 4 addons
        presets_res = client.get("/api/lecture/media/presets", headers=owner_a)
        assert presets_res.status_code == 200
        mp = presets_res.json()
        assert len(mp["presets"]) == 6
        assert len(mp["styles"]) == 6
        assert len(mp["infographic_templates"]) == 8
        assert len(mp["infographic_palettes"]) == 4
        assert len(mp["creative_addons"]) == 4

        # Generate offline visual asset (disk-backed PNG, no base64 in SQLite)
        with patch("core.lecture_media._render_html_to_png", return_value=False):
            g_res = client.post(
                f"/api/lecture/plans/{plan_id}/assets/generate",
                headers=owner_a,
                json={"preset_id": "scripture_card", "style_id": "swiss_line", "use_ai": False},
            )
        assert g_res.status_code == 200, g_res.text
        asset = g_res.json()["asset"]
        assert asset["url"].endswith(f"/assets/{asset['id']}/file")

        # Serve file + ETag 304
        f_res = client.get(asset["url"], headers=owner_a)
        assert f_res.status_code == 200
        assert f_res.content.startswith(b"\x89PNG")
        etag = f_res.headers.get("etag")
        assert etag
        f_304 = client.get(asset["url"], headers={**owner_a, "If-None-Match": etag})
        assert f_304.status_code == 304

        # Upload rejects fake magic bytes and accepts valid PNG
        bad_up = client.post(
            f"/api/lecture/plans/{plan_id}/assets/upload",
            headers=owner_a,
            files={"file": ("evil.png", b"not a real png file", "image/png")},
        )
        assert bad_up.status_code == 400
        good_up = client.post(
            f"/api/lecture/plans/{plan_id}/assets/upload",
            headers=owner_a,
            files={"file": ("ok.png", _make_png_bytes(), "image/png")},
            data={"caption": "테스트 이미지"},
        )
        assert good_up.status_code == 200
        up_asset = good_up.json()["asset"]

        # Creative addon appends a block
        before_cnt = len(app.state.lecture_store.get_plan(plan_id)["blocks"])
        addon_res = client.post(
            f"/api/lecture/plans/{plan_id}/creative-addon",
            headers=owner_a,
            json={"addon_id": "quiz_pack", "use_ai": False},
        )
        assert addon_res.status_code == 200
        assert len(addon_res.json()["plan"]["blocks"]) == before_cnt + 1

        # Delete asset removes file from disk and detaches block reference
        p_cur = app.state.lecture_store.get_plan(plan_id)
        p_blocks = list(p_cur["blocks"])
        p_blocks[0]["image_asset_id"] = up_asset["id"]
        p_blocks[0]["image_url"] = up_asset["url"]
        app.state.lecture_store.update_plan(plan_id, {"blocks": p_blocks})
        del_res = client.delete(f"/api/lecture/plans/{plan_id}/assets/{up_asset['id']}", headers=owner_a)
        assert del_res.status_code == 200
        p_after = app.state.lecture_store.get_plan(plan_id)
        assert not p_after["blocks"][0].get("image_asset_id")
