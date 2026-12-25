from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

import core.config as cfg
from core.compact_storage import get_storage_audit, optimize_storage
from core.config import APP_VERSION, DEFAULT_NOTEBOOK_ID
from core.retriever import retrieve
from server.main import create_app


def _reset_data_dir(monkeypatch, data_dir: Path) -> None:
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(data_dir))
    cfg._CACHED_DATA_DIR = None
    cfg._CACHED_OVERRIDE = None


def _login(client: TestClient, pin: str, label: str, cid: str) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"pin": pin, "label": label, "client_id": cid})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_app_version_is_at_least_10_5_0() -> None:
    parts = tuple(int(x) for x in APP_VERSION.split(".")[:2])
    assert parts >= (10, 5)


def test_chunk_parents_normalization_preserves_retrieval(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "data"
    _reset_data_dir(monkeypatch, data_dir)
    app = create_app(db_path=data_dir / "church_search.db")
    with TestClient(app) as client:
        headers = _login(client, "0000", "관리자", "adm_cp")
        db = app.state.db
        nb_id = DEFAULT_NOTEBOOK_ID

        shared_parent = (
            "제24조(유급직원의 조건과 복무) ① 유급직원은 고용계약을 체결하고 정년 만 60세를 원칙으로 한다. "
            "② 당회 결의로 만 65세까지 연장할 수 있으며 복무 및 휴가 규정은 취업규칙을 따른다. "
            "③ 급여 및 퇴직금은 재정부 예산 기준에 따라 지급하며 영수증을 5년간 보관한다."
        )
        chunks = [
            {
                "page_start": 10,
                "page_end": 10,
                "heading": "제24조(유급직원의 조건과 복무)",
                "section_path": "제4장 인사",
                "content": "① 유급직원은 고용계약을 체결하고 정년 만 60세를 원칙으로 한다.",
                "parent_key": "art_24",
                "context_header": "[정관 | 제4장 인사 | 제24조]",
                "parent_content": shared_parent,
                "chunk_type": "clause",
            },
            {
                "page_start": 10,
                "page_end": 10,
                "heading": "제24조(유급직원의 조건과 복무)",
                "section_path": "제4장 인사",
                "content": "② 당회 결의로 만 65세까지 연장할 수 있으며 복무 및 휴가 규정은 취업규칙을 따른다.",
                "parent_key": "art_24",
                "context_header": "[정관 | 제4장 인사 | 제24조]",
                "parent_content": shared_parent,
                "chunk_type": "clause",
            },
        ]
        doc_id = "doc_cp_test"
        db.upsert_document(
            {
                "id": doc_id,
                "notebook_id": nb_id,
                "title": "정관 테스트",
                "original_filename": "test.txt",
                "stored_path": "",
                "file_type": "txt",
                "category": "개교회 정관",
                "priority": 90,
                "page_count": 1,
                "ocr_pages": 0,
                "total_chars": len(shared_parent),
                "status": "ready",
                "error_msg": "",
            }
        )
        db.replace_document_content(
            doc_id,
            nb_id,
            [{"page_no": 10, "text": shared_parent, "is_ocr": False, "has_table": False, "has_form": False}],
            chunks,
        )

        # Stored once in chunk_parents, zero duplication in chunks.parent_content!
        with db.connect() as conn:
            p_cnt = conn.execute("SELECT COUNT(*) FROM chunk_parents WHERE doc_id = ?", (doc_id,)).fetchone()[0]
            inline_cnt = conn.execute(
                "SELECT COUNT(*) FROM chunks WHERE doc_id = ? AND parent_content != ''", (doc_id,)
            ).fetchone()[0]
            assert p_cnt == 1
            assert inline_cnt == 0
            cids = [r[0] for r in conn.execute("SELECT id FROM chunks WHERE doc_id = ?", (doc_id,)).fetchall()]

        # get_chunks_by_ids transparently joins chunk_parents
        fetched = db.get_chunks_by_ids(cids)
        assert len(fetched) == 2
        assert all(c["parent_content"] == shared_parent for c in fetched)

        # Full retriever pipeline still retrieves complete parent article context
        ev = retrieve(db, nb_id, "유급직원 정년 연장 조건", doc_ids=[doc_id], top_k=3)
        assert ev.chunks, "Expected grounded retrieval hit"
        assert "만 65세" in ev.chunks[0]["content"]

        # Simulate legacy duplicated chunks.parent_content -> optimize_storage normalizes it!
        with db.connect() as conn:
            conn.execute("DELETE FROM chunk_parents WHERE doc_id = ?", (doc_id,))
            conn.execute("UPDATE chunks SET parent_content = ? WHERE doc_id = ?", (shared_parent, doc_id))

        au_before = get_storage_audit(db)
        assert au_before["db_redundant_bytes"] > 0

        res = optimize_storage(db, compact_pdfs=False, clean_exports_days=7, compact_db=True)
        assert res["details"]["db_parents_normalized"] == 2
        with db.connect() as conn:
            assert conn.execute("SELECT COUNT(*) FROM chunk_parents WHERE doc_id = ?", (doc_id,)).fetchone()[0] == 1
            assert conn.execute(
                "SELECT COUNT(*) FROM chunks WHERE doc_id = ? AND parent_content != ''", (doc_id,)
            ).fetchone()[0] == 0

        # Retrieval still works identically after migration
        ev2 = retrieve(db, nb_id, "유급직원 정년 연장 조건", doc_ids=[doc_id], top_k=3)
        assert ev2.chunks and "만 65세" in ev2.chunks[0]["content"]

        # Prune-originals requires valid X-Admin-Pin
        r_bad = client.post(
            "/api/storage/prune-originals",
            headers={**headers, "X-Admin-Pin": "9999"},
            json={"notebook_id": nb_id},
        )
        assert r_bad.status_code in (401, 403)
        r_ok = client.post(
            "/api/storage/prune-originals",
            headers={**headers, "X-Admin-Pin": "0000"},
            json={"notebook_id": nb_id},
        )
        assert r_ok.status_code == 200 and r_ok.json()["ok"] is True
