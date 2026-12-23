from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from core.bible import (
    BIBLE_BOOKS_META,
    extract_scriptures,
    parse_scripture_ref,
    search_scripture_in_db,
    sort_scriptures_canonically,
)
from core.church_profile import save_church_profile
from core.database import Database
from core.ingest import ingest_file
from core.retriever import RetrievalResult
from core.std_publisher import _build_offline_manuscript, _render_publication_html
from core.verifier import detect_hierarchy_notes
from server.cli_providers import _fallback_parse_autofill
from server.main import create_app


def test_bible_engine_parsing_bounds_dedup_and_canonical_sort():
    assert len(BIBLE_BOOKS_META) == 66

    p = parse_scripture_ref("요 3:16")
    assert p is not None
    assert p["book"] == "요한복음"
    assert p["canonical"] == "요한복음 3:16"
    assert p["short"] == "요 3:16"
    assert p["testament"] == "NT"

    p_range = parse_scripture_ref("시편 23:1-6")
    assert p_range is not None
    assert p_range["book"] == "시편"
    assert p_range["verse_start"] == 1 and p_range["verse_end"] == 6

    p_chap = parse_scripture_ref("로마서 8장")
    assert p_chap is not None
    assert p_chap["canonical"] == "로마서 8장"

    # Invalid OCR chapter bounds must be rejected
    assert parse_scripture_ref("창세기 99:1") is None
    assert parse_scripture_ref("유다서 5:1") is None
    assert parse_scripture_ref("요한계시록 23:1") is None

    # Deduplication across full + abbreviated references
    extracted = extract_scriptures("오늘 본문은 요한복음 3:16과 요 3:16, 그리고 창 1:1 및 창세기 99:1 입니다.", normalize=True)
    assert extracted == ["요한복음 3:16", "창세기 1:1"]

    sorted_refs = sort_scriptures_canonically(["요한계시록 22:1", "창세기 1:1", "로마서 8:28", "미파싱문장"])
    assert sorted_refs == ["창세기 1:1", "로마서 8:28", "요한계시록 22:1", "미파싱문장"]


def test_scripture_lookup_db_and_api(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path / "data"))
    db_path = tmp_path / "data" / "test_bible_v71.db"
    app = create_app(db_path=db_path)
    with TestClient(app) as client:
        db: Database = app.state.db
        f1 = tmp_path / "disciple1.txt"
        f1.write_text("하나님의 사랑은 요한복음 3:16 말씀에 선명하게 나타납니다.", encoding="utf-8")
        f2 = tmp_path / "disciple2.txt"
        f2.write_text("복음의 핵심 구절인 요 3:16 을 함께 암송합니다.", encoding="utf-8")

        ingest_file(db=db, notebook_id="mokpo-sarang-church", source_path=f1, title="제자훈련 1권")
        ingest_file(db=db, notebook_id="mokpo-sarang-church", source_path=f2, title="제자훈련 2권")

        # Search using abbreviated query matches both full ('요한복음 3:16') and short ('요 3:16')
        res = search_scripture_in_db(db, "요 3:16", notebook_id="mokpo-sarang-church")
        assert res["total"] == 2
        assert res["parsed"]["canonical"] == "요한복음 3:16"
        titles = {h["doc_title"] for h in res["hits"]}
        assert titles == {"제자훈련 1권", "제자훈련 2권"}

        # Unauthenticated lookup rejected
        assert client.get("/api/lecture/scripture-lookup?ref=요3:16").status_code == 401

        login = client.post("/api/auth/login", json={"pin": "1234", "label": "강사", "client_id": "t_bible"}).json()
        hdr = {"Authorization": f"Bearer {login['token']}"}
        r = client.get("/api/lecture/scripture-lookup", params={"ref": "요 3:16"}, headers=hdr)
        assert r.status_code == 200
        data = r.json()
        assert data["ok"] is True
        assert data["total"] == 2


def test_dynamic_multi_church_profile_dehardcoding(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path / "data"))
    db_path = tmp_path / "data" / "test_church_v71.db"
    app = create_app(db_path=db_path)
    with TestClient(app) as client:
        db: Database = app.state.db
        save_church_profile(db, {"church_name": "은혜샘교회"})

        board = {
            "id": "b1",
            "title": "재정 처리 기준",
            "category": "재정부",
            "work_type": "규정 제정",
            "description": "",
        }
        ms = _build_offline_manuscript(board, [], [], [], [], church_name="은혜샘교회")
        assert "은혜샘교회" in ms["subtitle"]
        assert "은혜샘교회" in ms["executive_summary"]
        assert "목포사랑의교회" not in ms["subtitle"]
        assert "목포사랑의교회" not in ms["executive_summary"]

        html = _render_publication_html(
            board=board,
            manuscript=ms,
            law_audit=[],
            vote_summary=[],
            version_label="v1.0",
            created_by="관리자",
            pdf_template={"church_name": "은혜샘교회"},
        )
        assert "은혜샘교회" in html
        assert "목포사랑의교회" not in html

        af = _fallback_parse_autofill(
            form={"title": "청원서", "fields": ["성명"]},
            instruction="성명: 김철수",
            church_name="은혜샘교회",
        )
        assert af["recipient_line"] == "은혜샘교회 당회장 귀하"

        rr = RetrievalResult(
            has_evidence=True,
            confidence=0.9,
            query_keywords=["임기"],
            clause_refs=[],
            wants_form=False,
            chunks=[
                {"doc_title": "은혜샘교회 정관", "content": "임기 3년"},
                {"doc_title": "2026년 시행세칙", "content": "임기 2년"},
            ],
            forms=[],
            searched_doc_titles=["은혜샘교회 정관", "2026년 시행세칙"],
        )
        notes = detect_hierarchy_notes(rr)
        assert any("은혜샘교회 정관" in n for n in notes)
        assert all("목포사랑의교회" not in n for n in notes)

        a_hdr = {
            "Authorization": f"Bearer {client.post('/api/auth/login', json={'pin': '0000', 'label': '관리자', 'client_id': 'a_v71'}).json()['token']}"
        }
        r_del = client.delete("/api/notebooks/mokpo-sarang-church", headers=a_hdr)
        assert r_del.status_code == 400
        assert "목포사랑의교회" not in r_del.json()["detail"]


def test_modular_requirements_files():
    root = Path(__file__).resolve().parent.parent
    req_main = (root / "requirements.txt").read_text(encoding="utf-8")
    req_core = (root / "requirements-core.txt").read_text(encoding="utf-8")
    req_desktop = (root / "requirements-desktop.txt").read_text(encoding="utf-8")
    req_dev = (root / "requirements-dev.txt").read_text(encoding="utf-8")

    assert "-r requirements-desktop.txt" in req_main
    assert "-r requirements-dev.txt" in req_main
    assert "fastapi>=" in req_core and "pymupdf>=" in req_core
    assert "-r requirements-core.txt" in req_desktop and "pywebview>=" in req_desktop
    assert "-r requirements-core.txt" in req_dev and "pytest>=" in req_dev
