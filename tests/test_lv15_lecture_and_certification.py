"""LEVEL 15: Lecture Studio v16, Logos Highlights, Unified PPT Architect Export Pack,
Content-Hash Caching, Lectern Private-Note Safety & Lv.12-15 Readiness Certification.
"""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient
from pptx import Presentation

from core.lecture_export import (
    _plan_content_digest,
    export_lecture_flagship_pptx,
    export_lecture_pack_zip,
)
from core.lecture_media import BLOCK_PRESET_MAP, VISUAL_PRESETS
from core.lecture_store import LectureStore
from server.auth import AuthUser, require_user
from server.main import create_app


def _sample_plan(plan_id: str = "lec_lv15_01") -> dict:
    return {
        "id": plan_id,
        "title": "요한계시록 1장 강해 강의",
        "doc_title": "요한계시록 강해집",
        "duration_minutes": 45,
        "updated_at": "2026-12-28T10:00:00+09:00",
        "blocks": [
            {
                "id": "b1",
                "type": "thesis",
                "title": "이겨야 한다는 부르심",
                "body": "계시록은 두려움의 책이 아니라 소망과 승리의 서신입니다.",
                "minutes": 10,
                "citations": [{"doc_id": "d1", "doc_title": "강해집", "page_start": 12}],
            },
            {
                "id": "b2",
                "type": "private_note",
                "private": True,
                "title": "비공개 목회 메모",
                "body": "SECRET_PRIVATE_TOKEN_XYZ 절대 외부 노출 금지",
                "minutes": 2,
            },
            {
                "id": "b3",
                "type": "scripture",
                "title": "핵심 성경 본문",
                "quote": "내가 문 밖에 서서 두드리노니 누구든지 내 음성을 듣고 문을 열면 내가 그에게로 들어가리라",
                "body": "주님과의 인격적 교제를 강조합니다.",
                "minutes": 12,
                "citations": [{"doc_id": "d1", "doc_title": "강해집", "page_start": 18}],
            },
            {
                "id": "b4",
                "type": "discussion",
                "title": "소그룹 나눔 질문",
                "body": "이번 주 내가 마음을 열어야 할 영역은 무엇입니까?\n함께 기도할 제목을 나누어 봅시다.",
                "minutes": 10,
            },
            {
                "id": "b5",
                "type": "application",
                "title": "한 주간 실천 과제",
                "body": "매일 아침 10분 말씀 묵상\n가정 예배 한 번 드리기",
                "minutes": 10,
            },
        ],
    }


def test_block_preset_map_covers_all_v2_block_types():
    valid_preset_ids = {p["id"] for p in VISUAL_PRESETS}
    for btype in ("thesis", "quote", "scripture", "discussion", "illustration", "application"):
        assert btype in BLOCK_PRESET_MAP
        assert BLOCK_PRESET_MAP[btype] in valid_preset_ids


def test_content_hash_export_digest_invalidates_subsecond_edits():
    p1 = _sample_plan()
    p2 = _sample_plan()
    assert _plan_content_digest(p1, "docx") == _plan_content_digest(p2, "docx")
    # Same updated_at timestamp, changed body -> MUST produce different hash!
    p2["blocks"][0]["body"] = "수정된 본문 내용입니다."
    assert _plan_content_digest(p1, "docx") != _plan_content_digest(p2, "docx")


def test_flagship_pptx_and_pack_zip_with_zero_private_leak():
    plan = _sample_plan("lec_lv15_pack")

    # 1. Public flagship PPTX -> ZERO private_note leak
    pub_pptx = export_lecture_flagship_pptx(plan, theme_id="sanctuary_parchment", include_private_notes=False)
    assert pub_pptx.exists() and pub_pptx.stat().st_size > 5000
    prs_pub = Presentation(str(pub_pptx))
    all_pub_text = "\n".join(
        sh.text
        for sl in prs_pub.slides
        for sh in sl.shapes
        if getattr(sh, "has_text_frame", False)
    ) + "\n".join(
        sl.notes_slide.notes_text_frame.text
        for sl in prs_pub.slides
        if sl.has_notes_slide
    )
    assert "SECRET_PRIVATE_TOKEN_XYZ" not in all_pub_text
    assert "이겨야 한다는 부르심" in all_pub_text

    # 2. Instructor flagship PPTX -> private_note goes ONLY to speaker notes
    inst_pptx = export_lecture_flagship_pptx(plan, theme_id="executive_navy", include_private_notes=True)
    prs_inst = Presentation(str(inst_pptx))
    slide_body_text = "\n".join(
        sh.text
        for sl in prs_inst.slides
        for sh in sl.shapes
        if getattr(sh, "has_text_frame", False)
    )
    notes_text = "\n".join(
        sl.notes_slide.notes_text_frame.text
        for sl in prs_inst.slides
        if sl.has_notes_slide
    )
    assert "SECRET_PRIVATE_TOKEN_XYZ" not in slide_body_text
    assert "SECRET_PRIVATE_TOKEN_XYZ" in notes_text

    # 3. Unified Lecture Pack ZIP contains PPTX + Instructor DOCX + Student DOCX + HWPX
    pack_zip = export_lecture_pack_zip(plan, theme_id="keynote_ivory", include_private_notes=False)
    assert pack_zip.exists() and pack_zip.stat().st_size > 5000
    with zipfile.ZipFile(pack_zip, "r") as zf:
        names = set(zf.namelist())
        assert "01_발표슬라이드_PPTX.pptx" in names
        assert "02_강사용_원고_DOCX.docx" in names
        assert "03_수강생_학습지_DOCX.docx" in names
        assert "04_한글원고_HWPX.hwpx" in names
        # Confirm zero private_note leak inside packaged PPTX
        raw_pptx = zf.read("01_발표슬라이드_PPTX.pptx")
        prs_pkg = Presentation(io.BytesIO(raw_pptx))
        pkg_text = "\n".join(
            sh.text
            for sl in prs_pkg.slides
            for sh in sl.shapes
            if getattr(sh, "has_text_frame", False)
        )
        assert "SECRET_PRIVATE_TOKEN_XYZ" not in pkg_text


def test_logos_highlights_lectern_sync_and_readiness_certification(tmp_path: Path):
    db_path = tmp_path / "lv15_cert.db"
    app = create_app(db_path=db_path)
    app.dependency_overrides[require_user] = lambda: AuthUser(role="admin", label="목사님", owner_id="own_1")
    try:
        with TestClient(app) as client:
            # Readiness certification
            rz = client.get("/api/readyz")
            assert rz.status_code == 200
            rz_json = rz.json()
            assert rz_json["status"] == "ready"
            assert rz_json["checks"]["sqlite"]["journal_mode"] == "wal"
            assert rz_json["checks"]["fts5"]["ok"] is True

            # Seed plan in LectureStore directly
            lstore = LectureStore(db_path)
            plan = lstore.create_plan(
                {
                    "title": "인증 테스트 강의",
                    "owner_id": "own_1",
                    "owner_label": "목사님",
                    "duration_minutes": 40,
                    "blocks": _sample_plan()["blocks"],
                }
            )
            pid = plan["id"]

            # Logos source highlights CRUD
            r_add = client.post(
                f"/api/lecture/plans/{pid}/highlights",
                json={"doc_id": "d1", "page_no": 12, "quote": "핵심 문장입니다", "note": "서론 인용", "color": "amber"},
            )
            assert r_add.status_code == 200, r_add.text
            hid = r_add.json()["highlight"]["id"]

            r_list = client.get(f"/api/lecture/plans/{pid}/highlights?doc_id=d1&page_no=12")
            assert r_list.status_code == 200
            assert len(r_list.json()["highlights"]) == 1
            assert r_list.json()["highlights"][0]["note"] == "서론 인용"

            r_del = client.delete(f"/api/lecture/plans/{pid}/highlights/{hid}")
            assert r_del.status_code == 200
            assert len(client.get(f"/api/lecture/plans/{pid}/highlights").json()["highlights"]) == 0

            # Lectern sync accepts active_block_id and blocks private_note leak
            r_st = client.post(
                f"/api/lecture/lectern/{pid}/state",
                json={
                    "active_block_idx": 1,
                    "active_block_id": "b3",
                    "black_screen": False,
                    "pushed_citation": {"block_id": "b2", "excerpt": "SECRET_PRIVATE_TOKEN_XYZ"},
                },
            )
            assert r_st.status_code == 200, r_st.text
            st = r_st.json()["state"]
            assert st["active_block_id"] == "b3"
            assert st["pushed_citation"] is None  # Strictly blocked!

            # Flagship PPTX & Pack ZIP routes
            r_fl = client.get(f"/api/lecture/plans/{pid}/export/flagship_pptx?theme=sanctuary_parchment")
            assert r_fl.status_code == 200
            assert len(r_fl.content) > 5000

            r_pk = client.get(f"/api/lecture/plans/{pid}/export/pack?theme=keynote_ivory")
            assert r_pk.status_code == 200
            assert "zip" in r_pk.headers["content-type"]
            with zipfile.ZipFile(io.BytesIO(r_pk.content), "r") as zf:
                assert "01_발표슬라이드_PPTX.pptx" in zf.namelist()
    finally:
        app.dependency_overrides.clear()
