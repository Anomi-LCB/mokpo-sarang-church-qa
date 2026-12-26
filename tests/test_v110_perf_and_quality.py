from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

import core.config as cfg
from core.config import APP_VERSION, DEFAULT_NOTEBOOK_ID
from core.database import Database
from core.korean_nlp import get_kiwi
from core.retriever import clear_retrieval_cache, retrieve
from server.main import create_app


def _reset_data_dir(monkeypatch, data_dir: Path) -> None:
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(data_dir))
    cfg._CACHED_DATA_DIR = None
    cfg._CACHED_OVERRIDE = None


def test_app_version_is_at_least_11_0_0() -> None:
    parts = tuple(int(x) for x in APP_VERSION.split(".")[:2])
    assert parts >= (11, 0)


def test_kiwi_prewarm_and_retrieval_lru_cache(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "data"
    _reset_data_dir(monkeypatch, data_dir)
    clear_retrieval_cache()

    kw = get_kiwi()
    # Second tokenization should be warm (<50ms even on busy CI)
    if kw is not None:
        toks = kw.tokenize("장로 후보자 추천 나이")
        assert toks

    db = Database(data_dir / "church_search.db")
    db.ensure_default_notebook()
    doc_id = "doc_v11"
    body = "제47조(장로, 안수집사, 권사 후보자의 추천 나이) 만 65세 이하로 한다."
    db.upsert_document(
        {
            "id": doc_id,
            "notebook_id": DEFAULT_NOTEBOOK_ID,
            "title": "시행세칙 V11",
            "original_filename": "v11.txt",
            "stored_path": "",
            "file_type": "txt",
            "category": "행정·실무 규정",
            "priority": 90,
            "page_count": 1,
            "ocr_pages": 0,
            "total_chars": len(body),
            "status": "ready",
            "error_msg": "",
        }
    )
    db.replace_document_content(
        doc_id,
        DEFAULT_NOTEBOOK_ID,
        [{"page_no": 37, "text": body, "is_ocr": False, "has_table": False, "has_form": False}],
        [
            {
                "page_start": 37,
                "page_end": 37,
                "heading": "제47조",
                "section_path": "제5장 당회 시행세칙",
                "content": body,
                "parent_key": "",
                "context_header": "[시행세칙 | 제47조]",
                "parent_content": "",
                "chunk_type": "clause",
            }
        ],
    )

    # list_forms(include_paths=False) returns cleanly without touching filesystem
    forms_fast = db.list_forms(DEFAULT_NOTEBOOK_ID, include_paths=False)
    assert isinstance(forms_fast, list)

    r1 = retrieve(db, DEFAULT_NOTEBOOK_ID, "장로 후보자 추천 나이", top_k=5)
    r2 = retrieve(db, DEFAULT_NOTEBOOK_ID, "장로 후보자 추천 나이", top_k=5)
    assert r1.has_evidence and r2.has_evidence
    assert r1.chunks[0]["doc_id"] == doc_id
    assert r2.chunks[0]["doc_id"] == doc_id
    assert r2.elapsed_ms <= 50.0

    # Mutating corpus invalidates LRU cache automatically via corpus_fp
    body2 = "제47조 개정: 장로 후보자 추천 나이는 만 63세 이하로 변경되었다."
    db.replace_document_content(
        doc_id,
        DEFAULT_NOTEBOOK_ID,
        [{"page_no": 37, "text": body2, "is_ocr": False, "has_table": False, "has_form": False}],
        [
            {
                "page_start": 37,
                "page_end": 37,
                "heading": "제47조",
                "section_path": "제5장 당회 시행세칙",
                "content": body2,
                "parent_key": "",
                "context_header": "[시행세칙 | 제47조]",
                "parent_content": "",
                "chunk_type": "clause",
            }
        ],
    )
    r3 = retrieve(db, DEFAULT_NOTEBOOK_ID, "장로 후보자 추천 나이", top_k=5)
    assert r3.has_evidence and "만 63세" in r3.chunks[0]["content"]


def test_health_reports_at_least_11_0_0(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "data"
    _reset_data_dir(monkeypatch, data_dir)
    app = create_app(db_path=data_dir / "church_search.db")
    with TestClient(app) as client:
        r = client.get("/api/health")
        assert r.status_code == 200
        parts = tuple(int(x) for x in r.json()["version"].split(".")[:2])
        assert parts >= (11, 0)
