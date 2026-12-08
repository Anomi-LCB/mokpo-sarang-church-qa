from __future__ import annotations

import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from core.database import Database
from core.hymn_catalog import verify_and_enrich_hymn_recs
from core.infographic import export_infographic_pdf, export_infographic_png, render_infographic_html
from core.ingest import ingest_file
from core.lecture_book import extract_book_structure_offline
from core.lecture_export import (
    export_lecture_docx,
    export_lecture_hwpx,
    export_lecture_pdf,
    export_lecture_pptx,
)
from core.lecture_store import LectureStore
from server.main import create_app


def _seed_sample_book(db: Database, tmp_path: Path) -> str:
    book_file = tmp_path / "제자도의_핵심_샘플교재.txt"
    book_file.write_text(
        "서문\n"
        "이 책은 한국 교회 성도들이 제자도의 본질을 회복하고 일상에서 복음을 살아내도록 돕기 위해 집필되었다.\n"
        "요한복음 3:16과 로마서 12:1을 통해 하나님의 은혜와 헌신을 함께 살펴본다.\n\n"
        "제1장 복음의 기초와 은혜\n"
        "신앙의 출발은 인간의 노력이 아니라 하나님의 전적인 은혜이다. "
        "많은 성도들이 신앙생활을 규칙 지키기로 오해하지만, 저자는 복음이 먼저 삶을 변화시킨다고 강조한다. "
        "에베소서 2:8 말씀처럼 구원은 믿음으로 말미암아 얻는 선물이다.\n\n"
        "제2장 공동체와 섬김의 제자도\n"
        "제자는 혼자 자라지 않는다. 셀 공동체 안에서 서로 사랑하고 섬길 때 그리스도의 성품이 빚어진다. "
        "마태복음 28:19 말씀에 따라 모든 족속으로 제자를 삼는 사명을 일주일의 일상 속에서 실천해야 한다.\n",
        encoding="utf-8",
    )
    res = ingest_file(
        db=db,
        notebook_id="mokpo-sarang-church",
        source_path=book_file,
        title="제자도의 핵심 (테스트 도서)",
        category="강의 교재·도서",
        priority=60,
    )
    return str(res[0].get("doc_id") or res[0].get("id"))


def test_hymn_catalog_prevents_wrong_number_hallucination():
    # AI hallucinates wrong hymnal number (e.g., 999장) for "나 같은 죄인 살리신" (real: 305장)
    ai_recs = [
        {"kind": "hymnal", "number": "999", "title": "나 같은 죄인 살리신", "timing": "결단 찬양", "reason": "은혜의 복음"},
        {"kind": "ccm", "number": "", "title": "존재하지않는가짜찬양XYZ", "timing": "여는 찬양", "reason": "가짜"},
    ]
    verified = verify_and_enrich_hymn_recs(ai_recs, fallback_query="은혜 구원 제자도", audience="discipleship", top_k=4)
    assert len(verified) == 4
    amazing = next((h for h in verified if "나 같은 죄인 살리신" in h["title"]), None)
    assert amazing is not None
    assert amazing["number"] == "305"  # Corrected from 999 -> official 21st-century hymnal 305!
    assert all("가짜찬양" not in h["title"] for h in verified)
    assert all(h.get("verified") is True and h.get("youtube_search_url") for h in verified)


def test_lecture_studio_end_to_end_api_and_7_format_exports(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path / "data"))
    db_path = tmp_path / "data" / "test_lecture.db"
    db = Database(db_path=db_path)
    db.ensure_default_notebook()
    doc_id = _seed_sample_book(db, tmp_path)

    # 1. Offline book structure extraction
    struct = extract_book_structure_offline(db, doc_id)
    assert struct["doc_id"] == doc_id
    assert len(struct["chapters"]) >= 1
    assert any("요한복음" in s or "로마서" in s or "에베소서" in s for s in struct["scripture_index"])

    # 2. Full REST API flow via FastAPI TestClient
    app = create_app(db_path=db_path)
    with TestClient(app) as client:
        login = client.post("/api/auth/login", json={"pin": "0000", "label": "담임목사", "client_id": "test-cli-1"})
        assert login.status_code == 200
        token = login.json()["token"]
        headers = {"Authorization": f"Bearer {token}"}

        # Meta & books list
        r_meta = client.get("/api/lecture/meta", headers=headers)
        assert r_meta.status_code == 200
        assert len(r_meta.json()["audience_presets"]) == 7
        assert len(r_meta.json()["infographic_templates"]) == 6

        r_books = client.get("/api/lecture/books", headers=headers)
        assert r_books.status_code == 200
        assert any(b["doc_id"] == doc_id for b in r_books.json()["books"])

        # Blueprint init & analyze (offline mode for deterministic CI speed)
        r_bp = client.get(f"/api/lecture/books/{doc_id}/blueprint", headers=headers)
        assert r_bp.status_code == 200
        bp = r_bp.json()["blueprint"]
        assert bp["doc_id"] == doc_id

        r_an = client.post(
            f"/api/lecture/books/{doc_id}/analyze",
            json={"mode": "quick", "page_start": 1, "page_end": 1, "use_ai": False},
            headers=headers,
        )
        assert r_an.status_code == 200

        # Add custom church hymn
        r_hymn = client.post(
            "/api/lecture/hymns/custom",
            json={"kind": "ccm", "title": "행복아카데미 주제가", "themes": ["제자", "은혜", "복음"]},
            headers=headers,
        )
        assert r_hymn.status_code == 200
        hymn_id = r_hymn.json()["hymn"]["id"]

        # Series curriculum generation (4-week course)
        r_course = client.post(
            "/api/lecture/courses/generate",
            json={
                "doc_id": doc_id,
                "title": "제자도의 핵심 4주 특강",
                "total_weeks": 4,
                "audience_preset": "discipleship",
                "duration_minutes": 50,
                "is_shared": True,
                "use_ai": False,
            },
            headers=headers,
        )
        assert r_course.status_code == 200
        course = r_course.json()["course"]
        assert course["total_weeks"] == 4
        assert len(course["curriculum"]) == 4

        # Generate 5-min SOS Lecture Plan linked to week 1
        r_plan = client.post(
            "/api/lecture/plans/generate",
            json={
                "doc_id": doc_id,
                "prep_mode": "sos_5min",
                "audience_preset": "discipleship",
                "duration_minutes": 50,
                "course_id": course["id"],
                "week_no": 1,
                "is_shared": True,
                "use_ai": False,
            },
            headers=headers,
        )
        assert r_plan.status_code == 200
        plan = r_plan.json()["plan"]
        plan_id = plan["id"]
        assert len(plan["core_summary_3lines"]) >= 3
        assert len(plan["segments"]) >= 3
        assert len(plan["hymns"]) >= 3
        assert plan["worksheet"]["items"]
        assert plan["kakao_cards"]["pre_notice"]
        assert plan["kakao_cards"]["post_review"]

        # Clone from Lecture Bank
        r_clone = client.post(f"/api/lecture/plans/{plan_id}/clone", headers=headers)
        assert r_clone.status_code == 200
        assert "(복제본)" in r_clone.json()["plan"]["title"]

        # Infographic HTML preview across all 6 templates
        for tmpl in ("flow", "cards", "matrix", "mindmap", "poster", "tracker"):
            r_ig = client.get(
                f"/api/lecture/plans/{plan_id}/infographic/html?template={tmpl}&palette=navy",
                headers=headers,
            )
            assert r_ig.status_code == 200
            assert "<!DOCTYPE html>" in r_ig.json()["html"]

        # 7-format exports verification via API + direct file integrity checks
        for fmt, variant in [
            ("docx", "teacher"),
            ("docx", "student_worksheet"),
            ("docx", "teacher_answer_key"),
            ("pdf", "group_guide"),
            ("hwpx", "student_worksheet"),
            ("hwpx", "teacher_answer_key"),
            ("pptx", "teacher"),
            ("png", "teacher"),
            ("infographic_pdf", "teacher"),
        ]:
            r_exp = client.get(
                f"/api/lecture/plans/{plan_id}/export?format={fmt}&variant={variant}",
                headers=headers,
            )
            assert r_exp.status_code == 200, f"Export failed for {fmt}/{variant}"
            assert len(r_exp.content) > 500

        # Verify HWPX zip structure integrity (KS X 6101)
        hwpx_path = export_lecture_hwpx(plan, variant="student_worksheet")
        with zipfile.ZipFile(hwpx_path, "r") as zf:
            names = set(zf.namelist())
            assert "mimetype" in names
            assert "Contents/header.xml" in names
            assert "Contents/section0.xml" in names
            sec_xml = zf.read("Contents/section0.xml").decode("utf-8")
            assert "핵심 빈칸 채우기" in sec_xml

        # Verify PPTX & DOCX & PNG/PDF files directly
        assert export_lecture_pptx(plan).stat().st_size > 20000
        assert export_lecture_docx(plan, "homework_card").stat().st_size > 10000
        assert export_lecture_pdf(plan, "teacher").stat().st_size > 1500
        assert export_infographic_png(plan, "flow", "navy").stat().st_size > 2000
        assert export_infographic_pdf(plan, "poster", "forest").stat().st_size > 1500
        assert "저자의 핵심 의도" in render_infographic_html(plan, "mindmap", "burgundy")

        # Cleanup custom hymn
        r_del_h = client.delete(f"/api/lecture/hymns/custom/{hymn_id}", headers=headers)
        assert r_del_h.status_code == 200
