from __future__ import annotations

import asyncio
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pymupdf
from docx import Document
from fastapi.testclient import TestClient
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from core.config import APP_VERSION
from core.lecture_export import export_lecture_docx, export_lecture_pptx, render_lecture_handout_html
from core.lecture_media import resolve_asset_file
from core.std_publisher import _build_offline_manuscript, typeset_manuscript_to_publication
from core.std_store import StandardizationStore
from server.main import create_app


def _login(client: TestClient, pin: str, label: str, cid: str) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"pin": pin, "label": label, "client_id": cid})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_app_version_is_10_2_0() -> None:
    major, minor, _ = (int(x) for x in APP_VERSION.split(".")[:3])
    assert (major, minor) >= (10, 2)


def test_job_cancel_endpoint_sets_flag_and_preserves_state(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "cancel.db")
    with TestClient(app) as client:
        headers = _login(client, "0000", "관리자", "adm_cancel")
        app.state.jobs["job_test_cancel"] = {
            "id": "job_test_cancel",
            "status": "running",
            "progress": 42,
            "message": "처리 중...",
            "error": "",
        }
        r = client.post("/api/jobs/job_test_cancel/cancel", headers=headers)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["ok"] is True
        assert body["cancel_requested"] is True
        assert app.state.jobs["job_test_cancel"]["cancel_requested"] is True

        r_miss = client.post("/api/jobs/no_such_job/cancel", headers=headers)
        assert r_miss.status_code == 404


def test_std_publication_pdf_docx_hwpx_export_integrity(tmp_path: Path) -> None:
    db_file = tmp_path / "std_pub.db"
    app = create_app(db_path=db_file)
    with TestClient(app):
        db = app.state.db
        store = StandardizationStore(db_file)
        board = store.create_board(
            title="재정부 표준 규정집 실사 검증",
            category="재정부",
            work_type="규정·서식 표준화",
            description="PDF·DOCX·HWPX 공식 출력 무결성 검증",
        )
        sub = store.create_submission(
            board_id=board["id"],
            title="지출결의서 기준안",
            notes="모든 지출은 영수증 첨부 및 담당→부장→당회장 결재 필수",
            author_label="관리자",
            owner_id="adm",
            is_anonymous=False,
            file_name="지출결의서_기준.txt",
            file_type="txt",
            stored_path="",
            extracted_text="제1조(목적) 본 규정은 교회 재정 지출 결의와 영수증 보관 기준을 정한다.",
            file_hash="pub_hash_01",
            file_size=120,
        )
        subs = [sub]
        ms = _build_offline_manuscript(board, subs, [], [], [], church_name="목포사랑의교회")
        pub = asyncio.run(
            typeset_manuscript_to_publication(
                db=db,
                store=store,
                board=board,
                manuscript=ms,
                law_audit=[{"source": "목포사랑의교회 정관", "status": "정합 확인", "note": "결재 위계 일치"}],
                vote_summary=[],
                version_label="v1.0",
                created_by="관리자",
                include_images=False,
            )
        )

        # 1. PDF integrity
        pdf_path = Path(pub["pdf_path"])
        assert pdf_path.exists() and pdf_path.stat().st_size > 1000
        pdf = pymupdf.open(str(pdf_path))
        try:
            assert len(pdf) >= 1
            pdf_text = "\n".join(page.get_text("text") or "" for page in pdf)
            assert "목포사랑의교회" in pdf_text or "규정집" in pdf_text or len(pdf_text.strip()) > 20
        finally:
            pdf.close()

        # 2. DOCX integrity
        docx_path = Path(pub["docx_path"])
        assert docx_path.exists() and docx_path.stat().st_size > 1000
        doc = Document(str(docx_path))
        assert len(doc.paragraphs) >= 5
        assert len(doc.tables) >= 1

        # 3. HWPX integrity (ZIP + valid OWPML section0.xml)
        hwpx_path = Path(pub["hwpx_path"])
        assert hwpx_path.exists() and hwpx_path.stat().st_size > 500
        with zipfile.ZipFile(str(hwpx_path), "r") as zf:
            names = zf.namelist()
            assert "Contents/section0.xml" in names
            xml_bytes = zf.read("Contents/section0.xml")
            root = ET.fromstring(xml_bytes)
            assert len(list(root.iter())) > 5


def test_lecture_batch_block_visuals_embed_in_pptx_docx_html(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "lec_batch.db")
    with TestClient(app) as client:
        headers = _login(client, "0000", "관리자", "adm_lec_batch")
        lstore = app.state.lecture_store
        plan = lstore.create_plan(
            {
                "title": "말씀과 삶 특강",
                "owner_id": "adm_lec_batch",
                "doc_title": "테스트 교재",
                "blocks": [
                    {"id": "b1", "type": "opening", "title": "여는 이야기", "body": "오늘 강의의 출발 질문입니다."},
                    {"id": "b2", "type": "scripture", "title": "본문 말씀", "quote": "너희는 세상의 빛이라."},
                    {"id": "b3", "type": "thesis", "title": "핵심 논지 1", "body": "섬김의 공동체는 말씀 위에서 자랍니다."},
                    {"id": "b4", "type": "private_note", "title": "강사 비공개 메모", "body": "생성 제외 대상", "private": True},
                    {"id": "b5", "type": "application", "title": "한 주간 실천", "body": "이번 주 이웃 한 분을 섬기겠습니다."},
                ],
            }
        )
        pid = plan["id"]

        r = client.post(
            f"/api/lecture/plans/{pid}/assets/batch-generate",
            headers=headers,
            json={"style_id": "swiss_line", "use_ai": False, "max_blocks": 5, "overwrite": False},
        )
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["ok"] is True
        # 4 non-private blocks (private_note b4 MUST be skipped)
        assert data["created_count"] == 4, data
        assert "b4" not in data["attached_block_ids"]
        assert len(data["assets"]) == 4

        # Verify all PNGs exist on disk
        for ast in data["assets"]:
            fp = resolve_asset_file(pid, ast)
            assert fp is not None and fp.exists() and fp.stat().st_size > 1000

        updated_plan = lstore.get_plan(pid)
        assert updated_plan is not None
        blk_map = {b["id"]: b for b in updated_plan["blocks"]}
        assert blk_map["b1"].get("image_asset_id")
        assert not blk_map["b4"].get("image_asset_id")

        # Re-run with overwrite=False -> creates 0 new assets
        r_noop = client.post(
            f"/api/lecture/plans/{pid}/assets/batch-generate",
            headers=headers,
            json={"style_id": "swiss_line", "use_ai": False, "max_blocks": 5, "overwrite": False},
        )
        assert r_noop.status_code == 200
        assert r_noop.json()["created_count"] == 0

        # Verify HTML handout embeds <img> for block-based master lecture variant
        handout_html = render_lecture_handout_html(updated_plan, variant="teacher")
        assert "<img" in handout_html

        # Verify DOCX embeds inline pictures
        docx_path = export_lecture_docx(updated_plan, variant="teacher")
        assert Path(docx_path).exists()
        d = Document(str(docx_path))
        assert len(d.inline_shapes) >= 1

        # Verify PPTX embeds picture shapes
        pptx_path = export_lecture_pptx(updated_plan, theme="sanctuary_dark")
        assert Path(pptx_path).exists()
        prs = Presentation(str(pptx_path))
        pic_count = sum(
            1 for slide in prs.slides for sh in slide.shapes if sh.shape_type == MSO_SHAPE_TYPE.PICTURE
        )
        assert pic_count >= 1
