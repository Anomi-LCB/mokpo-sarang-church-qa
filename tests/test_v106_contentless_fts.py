from __future__ import annotations

import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

import core.config as cfg
from core.compact_storage import get_storage_audit, optimize_storage
from core.config import APP_VERSION, DEFAULT_NOTEBOOK_ID
from core.database import (
    Database,
    is_chunks_fts_contentless,
    supports_contentless_fts5,
)
from core.library_folders import create_folder, delete_folder
from core.ocr_cleaner import clean_document_ocr_in_db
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


def _seed_doc(db: Database, nb_id: str, doc_id: str, title: str, content: str, heading: str = "제10조", folder_id: str = "") -> None:
    db.upsert_document(
        {
            "id": doc_id,
            "notebook_id": nb_id,
            "title": title,
            "original_filename": f"{doc_id}.txt",
            "stored_path": "",
            "file_type": "txt",
            "category": "개교회 정관",
            "priority": 90,
            "folder_id": folder_id,
            "page_count": 1,
            "ocr_pages": 0,
            "total_chars": len(content),
            "status": "ready",
            "error_msg": "",
        }
    )
    db.replace_document_content(
        doc_id,
        nb_id,
        [{"page_no": 1, "text": content, "is_ocr": False, "has_table": False, "has_form": False}],
        [
            {
                "page_start": 1,
                "page_end": 1,
                "heading": heading,
                "section_path": "제2장 직분",
                "content": content,
                "parent_key": "",
                "context_header": f"[{title} | {heading}]",
                "parent_content": "",
                "chunk_type": "clause",
            }
        ],
    )


def test_app_version_is_at_least_10_6_0() -> None:
    parts = tuple(int(x) for x in APP_VERSION.split(".")[:2])
    assert parts >= (10, 6)


def test_fresh_db_uses_contentless_fts5_and_lifecycle(tmp_path: Path, monkeypatch) -> None:
    assert supports_contentless_fts5() is True
    data_dir = tmp_path / "data"
    _reset_data_dir(monkeypatch, data_dir)
    db = Database(data_dir / "church_search.db")
    db.ensure_default_notebook()

    with db.connect() as conn:
        assert is_chunks_fts_contentless(conn) is True
        shadow = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE name LIKE 'chunks_fts%'").fetchall()}
        assert "chunks_fts_content" not in shadow

    _seed_doc(db, DEFAULT_NOTEBOOK_ID, "doc_a", "정관 A", "장로 후보자 추천 나이는 만 40세 이상이며 무흠 세례교인 7년이다.")
    _seed_doc(db, DEFAULT_NOTEBOOK_ID, "doc_b", "정관 B", "안수집사 임직 절차는 공동의회 3분의 2 이상 득표가 필요하다.")

    # BM25 retrieval works cleanly on contentless FTS5
    res_a = retrieve(db, DEFAULT_NOTEBOOK_ID, "장로 후보자 추천 나이", top_k=5)
    assert res_a.chunks and "만 40세" in res_a.chunks[0]["content"]

    # replace_document_content leaves zero stale ghosts
    _seed_doc(db, DEFAULT_NOTEBOOK_ID, "doc_a", "정관 A 개정", "장로 후보자 추천 나이는 만 45세 이상으로 개정되었다. 고유토큰제타.")
    res_old = retrieve(db, DEFAULT_NOTEBOOK_ID, "고유토큰제타", top_k=3)
    assert res_old.chunks and "만 45세" in res_old.chunks[0]["content"]

    # OCR cleaner updates contentless FTS5 cleanly
    with db.connect() as conn:
        conn.execute("UPDATE chunks SET content = ? WHERE doc_id = ?", ("저 10 조 장로 추천 기준 고유오씨알키", "doc_a"))
    clean_document_ocr_in_db(db, "doc_a")
    res_ocr = retrieve(db, DEFAULT_NOTEBOOK_ID, "고유오씨알키", top_k=3)
    assert res_ocr.chunks and "제10조" in res_ocr.chunks[0]["content"]

    # delete_document removes FTS entry cleanly
    assert db.delete_document("doc_a") is True
    res_gone = retrieve(db, DEFAULT_NOTEBOOK_ID, "고유오씨알키", top_k=3)
    assert not any(c["doc_id"] == "doc_a" for c in res_gone.chunks)

    # Other doc remains intact
    res_b = retrieve(db, DEFAULT_NOTEBOOK_ID, "안수집사 임직 절차", top_k=3)
    assert res_b.chunks and res_b.chunks[0]["doc_id"] == "doc_b"

    # Recursive folder delete cleans FTS cleanly
    folder = create_folder(db, DEFAULT_NOTEBOOK_ID, name="삭제대상폴더")
    _seed_doc(db, DEFAULT_NOTEBOOK_ID, "doc_c", "폴더문서", "유급직원 휴가 규정 고유폴더키", folder_id=folder["id"])
    assert retrieve(db, DEFAULT_NOTEBOOK_ID, "고유폴더키", top_k=3).chunks
    delete_folder(db, folder["id"], mode="delete_recursive")
    assert not any(c["doc_id"] == "doc_c" for c in retrieve(db, DEFAULT_NOTEBOOK_ID, "고유폴더키", top_k=3).chunks)

    # delete_notebook cleans FTS cleanly
    nb2 = db.create_notebook("임시 노트북", "테스트", "")
    _seed_doc(db, nb2["id"], "doc_nb2", "임시문서", "특별규정 고유노트북키")
    assert db.delete_notebook(nb2["id"]) is True
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM chunks_fts WHERE chunks_fts MATCH '고유노트북키'").fetchone()[0] == 0


def test_legacy_fts5_migration_shrinks_db_and_preserves_search(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "data"
    _reset_data_dir(monkeypatch, data_dir)
    db_path = data_dir / "church_search.db"
    db = Database(db_path)
    db.ensure_default_notebook()

    # Recreate legacy FTS5 with shadow chunks_fts_content table
    with db.connect() as conn:
        conn.execute("DROP TABLE IF EXISTS chunks_fts")
        conn.execute(
            """
            CREATE VIRTUAL TABLE chunks_fts USING fts5(
                content, heading, search_tokens,
                doc_id UNINDEXED, notebook_id UNINDEXED, chunk_id UNINDEXED,
                tokenize='unicode61'
            )
            """
        )

    big_text = ("장로 후보자 추천 나이와 임직 절차에 관한 교단 헌법 조항 설명입니다. " * 40)
    for i in range(12):
        _seed_doc(db, DEFAULT_NOTEBOOK_ID, f"leg_{i}", f"헌법 {i}", f"{big_text} 고유마이그키{i}")

    db.close_pooled_connections()
    size_before = db_path.stat().st_size

    au_before = get_storage_audit(db)
    assert au_before["fts_contentless"] is False
    assert au_before["fts_redundant_bytes"] > 50_000

    # Legacy DB still searches cleanly
    ev_before = retrieve(db, DEFAULT_NOTEBOOK_ID, "고유마이그키3", top_k=3)
    assert ev_before.chunks and ev_before.chunks[0]["doc_id"] == "leg_3"

    # Run safe optimization -> migrates to contentless FTS5 + VACUUM
    res = optimize_storage(db, compact_pdfs=False, clean_exports_days=7, compact_db=True)
    assert res["details"]["fts_migrated_contentless"] is True
    assert res["details"]["fts_migrated_chunks"] == 12

    with db.connect() as conn:
        assert is_chunks_fts_contentless(conn) is True
        shadow = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE name LIKE 'chunks_fts%'").fetchall()}
        assert "chunks_fts_content" not in shadow

    db.close_pooled_connections()
    size_after = db_path.stat().st_size
    assert size_after < size_before

    # Search returns identical grounded hits post-migration
    ev_after = retrieve(db, DEFAULT_NOTEBOOK_ID, "고유마이그키3", top_k=3)
    assert ev_after.chunks and ev_after.chunks[0]["doc_id"] == "leg_3"


def test_storage_audit_api_exposes_v106_fields(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "data"
    _reset_data_dir(monkeypatch, data_dir)
    (data_dir / "packs").mkdir(parents=True, exist_ok=True)
    (data_dir / "packs" / "sample.bin").write_bytes(b"x" * 2048)
    (data_dir / "releases").mkdir(parents=True, exist_ok=True)
    (data_dir / "releases" / "setup.bin").write_bytes(b"y" * 4096)

    app = create_app(db_path=data_dir / "church_search.db")
    with TestClient(app) as client:
        headers = _login(client, "0000", "관리자", "adm_v106")
        r = client.get("/api/storage/audit", headers=headers)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["fts_contentless"] is True
        assert body["fts_redundant_bytes"] == 0
        assert body["packs_bytes"] == 2048
        assert body["releases_bytes"] == 4096
        ver_parts = tuple(int(x) for x in client.get("/api/health").json()["version"].split(".")[:2])
        assert ver_parts >= (10, 6)
