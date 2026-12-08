from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from core.database import Database
from core.ingest import ingest_file
from core.ocr_cleaner import clean_chapter_heading, clean_ocr_text
from core.retriever import retrieve
from server.main import create_app


def test_ocr_cleaner_fixes_real_korean_church_pdf_artifacts():
    dirty = (
        "제8조 무임(細집사: 당회의 결의로 서리집人h 임무를 맡길 수 있다. "
        "저19조 무임장로(계4조 참조)는 성친예식에 참여하고 호ᅵ집하여 당회톡에 기록한다. "
        "장림집사는 받。H야 하며 7 ]능하다."
    )
    cleaned, count = clean_ocr_text(dirty)
    assert count >= 8
    assert "무임(無任)집사" in cleaned
    assert "서리집사" in cleaned
    assert "제19조" in cleaned
    assert "제4조" in cleaned
    assert "성찬예식" in cleaned
    assert "회집하여" in cleaned
    assert "당회록" in cleaned
    assert "장립집사" in cleaned
    assert "가능하다" in cleaned

    assert clean_chapter_heading("제6장 집人K執事)") == "제6장 집사(執事)"
    assert clean_chapter_heading("제3장 교회 직원 02회셾틶화장") == "제3장 교회 직원"


def test_phase2_profile_ocr_meeting_os_and_regulation_diff(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path / "data"))
    db_path = tmp_path / "data" / "test_phase2.db"
    db = Database(db_path=db_path)
    db.ensure_default_notebook()

    old_bylaw = tmp_path / "정관_구버전.txt"
    old_bylaw.write_text(
        "제1조 명칭\n본 교회는 사랑의교회라 한다.\n"
        "제2조 임기\n서리집사 임기는 1년으로 한다. 저19조 무임(細집사 규정을 따른다.\n"
        "제3조 폐지조항\n구 회계 규정을 적용한다.\n",
        encoding="utf-8",
    )
    new_bylaw = tmp_path / "정관_신버전.txt"
    new_bylaw.write_text(
        "제1조 명칭\n본 교회는 사랑의교회라 한다.\n"
        "제2조 임기\n서리집사 임기는 2년으로 개정한다.\n"
        "제4조 신설조항\n디지털 행정 회의록을 영구 보존한다.\n",
        encoding="utf-8",
    )
    doc_old = str(ingest_file(db, "mokpo-sarang-church", old_bylaw, title="정관 2024")[0]["id"])
    doc_new = str(ingest_file(db, "mokpo-sarang-church", new_bylaw, title="정관 2026")[0]["id"])

    app = create_app(db_path=db_path)
    with TestClient(app) as client:
        login = client.post("/api/auth/login", json={"pin": "0000", "label": "행정관리자", "client_id": "p2-test"})
        assert login.status_code == 200
        headers = {"Authorization": f"Bearer {login.json()['token']}"}

        # 1. Whitelabel Church Profile update, export, reset
        r_get = client.get("/api/profile")
        assert r_get.status_code == 200
        assert r_get.json()["profile"]["church_name"] == "목포사랑의교회"

        r_upd = client.put(
            "/api/profile",
            json={
                "church_name": "은혜샘교회",
                "app_title": "은혜샘교회 행정·강의 OS",
                "denomination": "대한예수교장로회",
                "approval_slots": ["간사", "부장", "담임목사"],
            },
            headers=headers,
        )
        assert r_upd.status_code == 200
        assert r_upd.json()["profile"]["church_name"] == "은혜샘교회"

        r_exp_p = client.get("/api/profile/export", headers=headers)
        assert r_exp_p.status_code == 200
        assert r_exp_p.json()["church_name"] == "은혜샘교회"

        r_rst = client.post("/api/profile/reset", headers=headers)
        assert r_rst.status_code == 200
        assert r_rst.json()["profile"]["church_name"] == "목포사랑의교회"

        # 2. OCR Auto-Cleaner across DB documents
        r_ocr = client.post("/api/admin/ocr-clean-all", headers=headers)
        assert r_ocr.status_code == 200
        assert r_ocr.json()["total_fixes"] >= 2

        # 3. Meeting OS: Quorum audit, create, export DOCX, publish to Q&A & search resolution!
        r_audit = client.post(
            "/api/admin-os/quorum-audit",
            json={
                "meeting_type": "공동의회",
                "total_members": 100,
                "present_members": 60,
                "proxy_members": 5,
                "resolution_kind": "bylaw_amendment",
            },
            headers=headers,
        )
        assert r_audit.status_code == 200
        assert r_audit.json()["audit"]["status"] == "정족수 충족"

        r_mtg = client.post(
            "/api/admin-os/meetings",
            json={
                "meeting_type": "당회",
                "title": "2026년 12월 정기당회",
                "meeting_date": "2026-12-07",
                "total_members": 10,
                "present_members": 8,
                "agenda": [
                    {
                        "title": "청년부 수련회 특별 예산 승인",
                        "result": "가결",
                        "summary": "겨울 수련회 지원금 논의",
                        "resolution": "청년부 겨울 수련회 특별 예산 350만원을 예비비에서 지출하기로 만장일치 가결하다.",
                    }
                ],
            },
            headers=headers,
        )
        assert r_mtg.status_code == 200
        mid = r_mtg.json()["meeting"]["id"]
        assert r_mtg.json()["meeting"]["quorum_audit"]["status"] == "정족수 충족"

        r_docx = client.get(f"/api/admin-os/meetings/{mid}/export-docx", headers=headers)
        assert r_docx.status_code == 200
        assert len(r_docx.content) > 10000

        r_pub = client.post(f"/api/admin-os/meetings/{mid}/publish-qa", headers=headers)
        assert r_pub.status_code == 200
        assert r_pub.json()["doc_id"]

        # Verify published meeting resolution is immediately searchable in Q&A engine!
        ret = retrieve(app.state.db, "mokpo-sarang-church", "청년부 수련회 특별 예산 350만원", top_k=3)
        assert ret.has_evidence is True
        assert any("350만원" in c["content"] for c in ret.chunks)

        # 4. Regulation Article-Level Diff Comparator
        r_diff = client.get(
            f"/api/admin-os/diff?old_doc_id={doc_old}&new_doc_id={doc_new}",
            headers=headers,
        )
        assert r_diff.status_code == 200
        diff = r_diff.json()["diff"]
        assert diff["summary"]["added"] == 1
        assert diff["summary"]["modified"] == 1
        assert diff["summary"]["removed"] == 1
        assert diff["summary"]["unchanged"] == 1
