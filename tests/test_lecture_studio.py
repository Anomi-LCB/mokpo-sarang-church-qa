from __future__ import annotations

import zipfile
from pathlib import Path

import docx
import pymupdf
from fastapi.testclient import TestClient
from pptx import Presentation

from core.database import Database
from core.ingest import ingest_file
from core.lecture_book import (
    _detect_chapters_from_printed_toc,
    extract_book_structure_offline,
    strip_indesign_slugs,
)
from core.lecture_export import (
    export_lecture_docx,
    export_lecture_hwpx,
    export_lecture_pdf,
    export_lecture_pptx,
)
from core.lecture_store import LectureStore
from core.lecture_studio import verify_block_citations
from server.main import create_app


PRIVATE_MARKER = "__PRIVATE_ONLY_MARKER_9941__"


def _seed_sample_books(db: Database, tmp_path: Path) -> tuple[str, str]:
    b1 = tmp_path / "요한계시록_샘플_1권.txt"
    b1.write_text(
        "차례\n"
        "1. 신랑의 편지 · 3\n"
        "2. 이기는 자의 약속 · 4\n"
        "3. 새 예루살렘 · 5\n\n"
        "--- p.3 ---\n"
        "요한계시록은 정혼자에게 주시는 신랑의 편지입니다. 요한계시록 2장 7절을 보십시오.\n"
        "귀 있는 자는 성령이 교회들에게 하시는 말씀을 들을지어다.\n\n"
        "--- p.4 ---\n"
        "에베소 교회를 향하여 이기는 그에게 생명나무 열매를 주신다고 약속하십니다.\n"
        "두아디라 교회에게는 감추었던 만나와 흰 돌을 주십니다.\n\n"
        "--- p.5 ---\n"
        "결국 성전의 기둥이 되어 신랑의 보좌에 함께 앉는 영광이 기다립니다.\n",
        encoding="utf-8",
    )
    b2 = tmp_path / "행복한삶_샘플_2권.txt"
    b2.write_text(
        "목차\n"
        "1 행복으로의 초대 / 2p\n"
        "2 예수님과의 동행 / 3p\n\n"
        "--- p.2 ---\n"
        "신앙의 핵심은 한 번의 만남보다 매일의 동행입니다. 결혼보다 결혼생활이 더 중요합니다.\n"
        "이기는 자의 인내와 동행의 발자국은 하나로 이어집니다.\n",
        encoding="utf-8",
    )
    r1 = ingest_file(db=db, notebook_id="mokpo-sarang-church", source_path=b1, title="요한계시록 샘플", category="강의자료", priority=60)
    r2 = ingest_file(db=db, notebook_id="mokpo-sarang-church", source_path=b2, title="행복한삶 샘플", category="강의자료", priority=60)
    return str(r1[0].get("doc_id") or r1[0].get("id")), str(r2[0].get("doc_id") or r2[0].get("id"))


def test_strip_indesign_slugs_and_all_5_toc_patterns():
    dirty = "본문 첫 줄입니다.\n요한계시록2.indd 11\n2024-09-11 오전 11:42:58\n본문 둘째 줄입니다."
    cleaned = strip_indesign_slugs(dirty)
    assert ".indd" not in cleaned
    assert "2024-09-11" not in cleaned
    assert "본문 첫 줄입니다." in cleaned and "본문 둘째 줄입니다." in cleaned

    samples = [
        # Pattern A: middle-dot
        [{"page_no": 4, "text": "차례\n14. 이겨야 한다 · 11\n15. 귀 · 35\n16. 들으라 · 53"}],
        # Pattern B: slash
        [{"page_no": 7, "text": "목차\n1과 행복으로의 초대 / 33p\n2과 행복한 가정 / 41p\n3과 행복한 인생 / 75p"}],
        # Pattern C: underscore
        [{"page_no": 9, "text": "Contents\n1 성경적 역사관 _ 21p\n2 예수님으로 살라 _ 59p\n3 회복의 길 _ 99p"}],
        # Pattern D: multiline N page
        [{"page_no": 7, "text": "목차\n왜 기도하라고 하실까\n9 page\n기도의 응답\n21 page\n동행의 기쁨\n35 page"}],
        # Pattern E: chapter NN
        [{"page_no": 12, "text": "목차\nchapter 01 설교란 무엇인가·21\nchapter 02 이야기식 구조·55\nchapter 03 현장 적용·99"}],
    ]
    for pages in samples:
        chs, _ = _detect_chapters_from_printed_toc(pages, "테스트 교재", 160)
        assert len(chs) >= 3, f"Expected >=3 chapters for sample: {pages}"


def test_real_19_books_toc_regression_if_present():
    real_db_path = Path("data/church_search.db")
    if not real_db_path.exists():
        return
    db = Database(db_path=real_db_path)
    with db.connect() as conn:
        folder = conn.execute("SELECT id FROM library_folders WHERE name = '강의자료'").fetchone()
        if not folder:
            return
        docs = conn.execute("SELECT id, title, page_count FROM documents WHERE folder_id = ?", (folder["id"],)).fetchall()
    if len(docs) < 19:
        return
    for d in docs:
        bp = extract_book_structure_offline(db, d["id"])
        chs = bp["chapters"]
        assert bp["toc_source"] == "v2_printed_toc", f"{d['title']} used {bp['toc_source']}"
        assert bp["page_offset"] == 0, f"{d['title']} had bad page_offset {bp['page_offset']}"
        max_span = max((c["page_end"] - c["page_start"] + 1 for c in chs), default=0)
        assert not (len(chs) <= 3 and d["page_count"] > 100), f"{d['title']} collapsed to {len(chs)} chapters"
        assert max_span < d["page_count"] * 0.6, f"{d['title']} had giant span {max_span}p"


def test_lecture_studio_v2_e2e_migration_privacy_and_exports(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path / "data"))
    db_path = tmp_path / "data" / "test_lecture_v2.db"
    db = Database(db_path=db_path)
    db.ensure_default_notebook()
    doc1_id, doc2_id = _seed_sample_books(db, tmp_path)

    # Create a legacy v1 plan directly in LectureStore to verify lazy v1->v2 migration
    store = LectureStore(db_path=db_path)
    with store.connect() as conn:
        conn.execute(
            """
            INSERT INTO lecture_plans (
                id, doc_id, doc_title, title, segments_json, core_summary_3lines_json,
                schema_version, blocks_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 1, '[]', '2026-01-01T00:00:00+09:00', '2026-01-01T00:00:00+09:00')
            """,
            (
                "lec_legacy_v1",
                doc1_id,
                "요한계시록 샘플",
                "레거시 강의안",
                '[{"title": "옛 단락 1", "minutes": 15, "teaching_script": "기존 본문 내용", "book_evidence": [{"quote": "신랑의 편지", "page": 1}]}]',
                '["옛 요약 1"]',
            ),
        )
    migrated_v1 = store.get_plan("lec_legacy_v1")
    assert migrated_v1 is not None
    assert migrated_v1["schema_version"] == 2
    assert len(migrated_v1["blocks"]) >= 2
    assert any("옛 단락 1" in b["title"] for b in migrated_v1["blocks"])

    # Citation verification check (real quote vs hallucinated quote)
    verified = verify_block_citations(
        db,
        [
            {"id": "c1", "type": "quote", "title": "실제 인용", "body": "", "quote": "정혼자에게 주시는 신랑의 편지", "citations": [{"doc_id": doc1_id, "book_title": "요한계시록 샘플", "page": 1, "excerpt": "정혼자에게 주시는 신랑의 편지"}]},
            {"id": "c2", "type": "quote", "title": "가짜 인용", "body": "", "quote": "존재하지 않는 환각 문장 XYZ12345", "citations": [{"doc_id": doc1_id, "book_title": "요한계시록 샘플", "page": 1, "excerpt": "존재하지 않는 환각 문장 XYZ12345"}]},
        ],
        [doc1_id],
        default_doc_id=doc1_id,
    )
    assert verified[0]["citations"][0]["verified"] is True
    assert verified[1]["citations"][0]["verified"] is False

    app = create_app(db_path=db_path)
    with TestClient(app) as client:
        # Owner login
        owner_login = client.post("/api/auth/login", json={"pin": "0000", "label": "담임목사", "client_id": "owner-cli"})
        assert owner_login.status_code == 200
        owner_headers = {"Authorization": f"Bearer {owner_login.json()['token']}"}

        # Second pastor login (non-owner)
        # Create a member user directly through db/auth route if needed
        other_headers = None
        if hasattr(db, "create_user"):
            try:
                u2 = db.create_user(name="부목사", pin="1234", role="member")
                ol = client.post("/api/auth/login", json={"pin": "1234", "label": "부목사", "client_id": "other-cli"})
                if ol.status_code == 200:
                    other_headers = {"Authorization": f"Bearer {ol.json()['token']}"}
            except Exception:
                pass

        # Meta v2 check (no hymn bloat, has 4 modes & 3 densities)
        r_meta = client.get("/api/lecture/meta", headers=owner_headers)
        assert r_meta.status_code == 200
        meta = r_meta.json()
        assert len(meta["lecture_modes"]) == 4
        assert len(meta["density_modes"]) == 3
        assert len(meta["block_types"]) == 7

        # Manual TOC calibration + lock preservation
        r_toc = client.put(
            f"/api/lecture/books/{doc1_id}/toc",
            json={"chapters": [{"title": "사용자 지정 1장", "page_start": 1, "page_end": 1}], "lock": True},
            headers=owner_headers,
        )
        assert r_toc.status_code == 200
        assert r_toc.json()["blueprint"]["toc_locked"] is True
        r_bp_after = client.get(f"/api/lecture/books/{doc1_id}/blueprint", headers=owner_headers)
        assert r_bp_after.json()["blueprint"]["chapters"][0]["title"] == "사용자 지정 1장"

        # Multi-book cross search
        r_search = client.post(
            "/api/lecture/search/cross",
            json={"doc_ids": [doc1_id, doc2_id], "query": "동행 신랑", "top_k": 5},
            headers=owner_headers,
        )
        assert r_search.status_code == 200
        assert len(r_search.json()["hits"]) >= 1

        # Multi-book series curriculum
        r_course = client.post(
            "/api/lecture/courses/generate",
            json={
                "doc_ids": [doc1_id, doc2_id],
                "title": "통합 4주 시리즈",
                "total_weeks": 4,
                "lecture_mode": "discipleship",
                "start_date": "2027-01-03",
                "is_shared": True,
                "use_ai": False,
            },
            headers=owner_headers,
        )
        assert r_course.status_code == 200
        course = r_course.json()["course"]
        assert len(course["bound_docs"]) == 2
        assert course["curriculum"][0]["scheduled_date"] == "2027-01-03"
        assert course["curriculum"][1]["scheduled_date"] == "2027-01-10"

        # Generate v2 plan (offline skeleton mode) linked to week 1
        r_plan = client.post(
            "/api/lecture/plans/generate",
            json={
                "doc_id": doc1_id,
                "bound_doc_ids": [doc1_id, doc2_id],
                "lecture_mode": "expository",
                "density": "pulpit_spoken",
                "generation_mode": "fast_draft",
                "course_id": course["id"],
                "week_no": 1,
                "is_shared": True,
                "use_ai": False,
            },
            headers=owner_headers,
        )
        assert r_plan.status_code == 200
        plan = r_plan.json()["plan"]
        plan_id = plan["id"]
        assert plan["schema_version"] == 2
        assert len(plan["blocks"]) >= 3

        # Append a private_note block AND a human-locked block, then autosave
        blocks_with_private = [
            *plan["blocks"],
            {
                "id": "blk_locked_human",
                "type": "thesis",
                "title": "강사 직접 작성 고정 단락",
                "body": "이 문장은 절대로 덮어쓰면 안 됩니다.",
                "minutes": 5,
                "origin": "human_authored",
                "locked_by_human": True,
                "private": False,
            },
            {
                "id": "blk_private_secret",
                "type": "private_note",
                "title": "사적 메모",
                "body": f"여기서 목소리 낮추기 {PRIVATE_MARKER}",
                "minutes": 0,
                "origin": "human_authored",
                "locked_by_human": True,
                "private": True,
            },
        ]
        r_save = client.patch(
            f"/api/lecture/plans/{plan_id}/blocks",
            json={"blocks": blocks_with_private},
            headers=owner_headers,
        )
        assert r_save.status_code == 200
        assert any(PRIVATE_MARKER in b["body"] for b in r_save.json()["plan"]["blocks"])

        # Snapshot create & density transform (human-locked & private blocks MUST survive!)
        r_snap = client.post(f"/api/lecture/plans/{plan_id}/snapshots", json={"label": "변환 전"}, headers=owner_headers)
        assert r_snap.status_code == 200
        snap_id = r_snap.json()["snapshot"]["id"]

        r_tx = client.post(
            f"/api/lecture/plans/{plan_id}/transform-density",
            json={"density": "outline", "include_locked": False, "use_ai": False},
            headers=owner_headers,
        )
        assert r_tx.status_code == 200
        assert r_tx.json()["protected_count"] >= 2
        tx_blocks = r_tx.json()["plan"]["blocks"]
        locked_after = next(b for b in tx_blocks if b["id"] == "blk_locked_human")
        assert locked_after["body"] == "이 문장은 절대로 덮어쓰면 안 됩니다."

        # Per-block AI refine diff (non-destructive)
        r_ref = client.post(
            f"/api/lecture/plans/{plan_id}/blocks/{plan['blocks'][0]['id']}/ai-refine",
            json={"action": "add_questions", "use_ai": False},
            headers=owner_headers,
        )
        assert r_ref.status_code == 200
        assert "Q1." in r_ref.json()["diff"]["proposed_body"]

        # Restore snapshot
        r_rest = client.post(f"/api/lecture/plans/{plan_id}/snapshots/{snap_id}/restore", headers=owner_headers)
        assert r_rest.status_code == 200
        assert len(r_rest.json()["plan"]["blocks"]) == len(blocks_with_private)

        # ── HARD PRIVACY ASSERTIONS ──
        # 1. Fork ALWAYS strips private_note
        r_fork = client.post(f"/api/lecture/plans/{plan_id}/fork", json={}, headers=owner_headers)
        assert r_fork.status_code == 200
        forked = r_fork.json()["plan"]
        assert all(PRIVATE_MARKER not in b["body"] for b in forked["blocks"])
        assert forked["forked_from_id"] == plan_id

        # 2. Other user viewing shared plan CANNOT see private_note
        if other_headers:
            r_other = client.get(f"/api/lecture/plans/{plan_id}", headers=other_headers)
            assert r_other.status_code == 200
            assert all(PRIVATE_MARKER not in b["body"] for b in r_other.json()["plan"]["blocks"])

        # 3. Handout HTML, Infographic HTML, Kakao copy NEVER contain private marker
        assert PRIVATE_MARKER not in client.get(f"/api/lecture/plans/{plan_id}/handout/html?variant=student_worksheet", headers=owner_headers).json()["html"]
        assert PRIVATE_MARKER not in client.get(f"/api/lecture/plans/{plan_id}/infographic/html?theme=academy_quadrant", headers=owner_headers).json()["html"]
        kakao = client.get(f"/api/lecture/plans/{plan_id}/kakao", headers=owner_headers).json()["kakao_cards"]
        assert PRIVATE_MARKER not in kakao["pre_notice"] and PRIVATE_MARKER not in kakao["post_review"]

        # 4. Exported DOCX, HWPX, PDF NEVER contain private marker
        owner_plan = client.get(f"/api/lecture/plans/{plan_id}", headers=owner_headers).json()["plan"]
        docx_path = export_lecture_docx(owner_plan, variant="student_worksheet", theme="academy_workbook")
        d_obj = docx.Document(str(docx_path))
        docx_text = "\n".join(p.text for p in d_obj.paragraphs) + "\n".join(c.text for t in d_obj.tables for row in t.rows for c in row.cells)
        assert PRIVATE_MARKER not in docx_text

        hwpx_path = export_lecture_hwpx(owner_plan, variant="teacher_answer_key", theme="bw_copier")
        with zipfile.ZipFile(hwpx_path, "r") as zf:
            sec_xml = zf.read("Contents/section0.xml").decode("utf-8")
        assert PRIVATE_MARKER not in sec_xml

        pdf_path = export_lecture_pdf(owner_plan, variant="student_worksheet", theme="academy_workbook")
        pdf_doc = pymupdf.open(str(pdf_path))
        pdf_text = "\n".join(pg.get_text() for pg in pdf_doc)
        pdf_doc.close()
        assert PRIVATE_MARKER not in pdf_text

        # 5. PPTX: default excludes private_note from both slide shapes & speaker notes (P0-04);
        #    explicit opt-in (include_private_notes=True) puts it ONLY in speaker notes, never slide shapes.
        for theme in ("sanctuary_dark", "editorial_warm", "academy_grid"):
            pptx_default = export_lecture_pptx(owner_plan, theme=theme)
            prs_default = Presentation(str(pptx_default))
            default_shape_text = "\n".join(
                sh.text for sl in prs_default.slides for sh in sl.shapes if sh.has_text_frame
            )
            default_notes_text = "\n".join(
                sl.notes_slide.notes_text_frame.text for sl in prs_default.slides if sl.has_notes_slide
            )
            assert PRIVATE_MARKER not in default_shape_text, f"Leaked onto slide face (default) in theme {theme}!"
            assert PRIVATE_MARKER not in default_notes_text, f"Leaked into speaker notes (default) in theme {theme}!"

            pptx_optin = export_lecture_pptx(owner_plan, theme=theme, include_private_notes=True)
            prs_optin = Presentation(str(pptx_optin))
            optin_shape_text = "\n".join(
                sh.text for sl in prs_optin.slides for sh in sl.shapes if sh.has_text_frame
            )
            optin_notes_text = "\n".join(
                sl.notes_slide.notes_text_frame.text for sl in prs_optin.slides if sl.has_notes_slide
            )
            assert PRIVATE_MARKER not in optin_shape_text, f"Leaked onto slide face (opt-in) in theme {theme}!"
            assert PRIVATE_MARKER in optin_notes_text, f"Missing from speaker notes (opt-in) in theme {theme}!"

        # 6. Page content API works cleanly
        r_pg = client.get(f"/api/lecture/books/{doc1_id}/pages/1", headers=owner_headers)
        assert r_pg.status_code == 200
        assert r_pg.json()["paragraphs"]
