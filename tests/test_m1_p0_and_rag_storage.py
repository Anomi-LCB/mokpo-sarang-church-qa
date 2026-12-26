"""M1 Regression & Feature Test Suite: P0-01/02/03/08/10, Domain 1 (KeyCite/Ledger/Bbox), Domain 4 (Twin-Vault/Graph/Dedup/Annotations), Domain 6 (SharedSqlitePool/corpus_seq/sync_log/Single-Flight)."""
from __future__ import annotations

import gzip
import json
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pymupdf
import pytest

import core.config as cfg
from core.compact_storage import optimize_storage
from core.config import DEFAULT_NOTEBOOK_ID, get_markdown_dir
from core.database import Database, append_sync_log, bump_corpus_seq
from core.db_pool import SharedSqlitePool
from core.ingest import chunk_pages, ingest_file
from core.keycite import build_claim_ledger, enrich_citations_with_keycite
from core.korean_nlp import resolve_followup_query
from core.library_folders import (
    apply_folder_rules_recursively,
    create_folder,
    filter_documents_smart,
    move_documents_to_folder,
    should_exclude_relpath,
    update_folder,
)
from core.neural_engine import EMBED_DIM, EMBED_MODEL_ID, NeuralSearchEngine
from core.ocr_cleaner import clean_document_ocr_in_db
from core.ocr_winrt import reconstruct_columns_from_lines
from core.pdf_markdown import build_document_markdown, save_document_markdown
from core.quality_rubric import evaluate_deliverable_quality
from core.retriever import RetrievalResult, clear_retrieval_cache, retrieve
from core.twin_vault import build_triple_context_graph, sync_twin_vault
from core.verifier import verify_citations


def _reset_data_dir(monkeypatch, data_dir: Path) -> None:
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(data_dir))
    cfg._CACHED_DATA_DIR = None
    cfg._CACHED_OVERRIDE = None


def _seed_simple_doc(
    db: Database,
    nb_id: str,
    doc_id: str,
    title: str,
    content: str,
    *,
    category: str = "개교회 정관",
    priority: int = 90,
    page_no: int = 1,
    heading: str = "제10조",
    parent_key: str = "제10조",
    parent_content: str = "",
    chunk_type: str = "clause",
    effective_from: str = "",
    effective_to: str = "",
    superseded_by: str = "",
    next_review_at: str = "",
    page_offset: int = 0,
    content_hash: str = "",
    bboxes: list[dict] | None = None,
) -> None:
    db.upsert_document(
        {
            "id": doc_id,
            "notebook_id": nb_id,
            "title": title,
            "original_filename": f"{doc_id}.txt",
            "stored_path": "",
            "file_type": "txt",
            "category": category,
            "priority": priority,
            "page_count": 1,
            "ocr_pages": 0,
            "total_chars": len(content),
            "status": "ready",
            "error_msg": "",
            "content_hash": content_hash,
            "effective_from": effective_from,
            "effective_to": effective_to,
            "superseded_by": superseded_by,
            "next_review_at": next_review_at,
            "page_offset": page_offset,
        }
    )
    db.replace_document_content(
        doc_id,
        nb_id,
        [
            {
                "page_no": page_no,
                "text": content,
                "is_ocr": False,
                "has_table": False,
                "has_form": False,
                "ocr_bboxes": bboxes or [],
            }
        ],
        [
            {
                "page_start": page_no,
                "page_end": page_no,
                "heading": heading,
                "section_path": "제2장 총칙",
                "content": content,
                "parent_key": parent_key,
                "context_header": f"[{title} | {heading}]",
                "parent_content": parent_content or content,
                "chunk_type": chunk_type,
            }
        ],
    )


# ── P0-01: doc_pack_* .md.gz must NOT be deleted ─────────────────────────────
def test_p0_01_doc_pack_md_gz_preserved_while_orphans_removed(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "data"
    _reset_data_dir(monkeypatch, data_dir)
    db = Database(data_dir / "church_search.db")
    db.ensure_default_notebook()

    pack_doc_id = "doc_pack_a1_12345678"
    _seed_simple_doc(db, DEFAULT_NOTEBOOK_ID, pack_doc_id, "교단 팩 정관", "제1조 (목적) 교단 팩 본문입니다.")
    md_info = save_document_markdown(db, pack_doc_id, compress=True)
    pack_md_path = Path(md_info["path"])
    assert pack_md_path.exists()
    assert pack_md_path.name.startswith(f"{pack_doc_id}_")

    # Create genuine orphaned .md.gz file
    orphan_md = get_markdown_dir(DEFAULT_NOTEBOOK_ID) / "doc_dead9999_deleted_title.md.gz"
    orphan_md.write_bytes(gzip.compress(b"# deleted doc"))

    optimize_storage(db, compact_pdfs=False, clean_exports_days=-1, compact_db=False)
    assert pack_md_path.exists(), "P0-01 regression: doc_pack_* .md.gz was mistakenly deleted!"
    assert not orphan_md.exists(), "Orphaned doc_*.md.gz should be cleaned up"
    db.close_pooled_connections()


# ── P0-02: .db.gz auto-recovery for corrupted AND missing DB ──────────────────
def test_p0_02_db_gz_auto_recovery_corrupt_and_missing(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "data"
    _reset_data_dir(monkeypatch, data_dir)
    db_path = data_dir / "church_search.db"
    backups_dir = data_dir / "backups"
    backups_dir.mkdir(parents=True, exist_ok=True)

    # Seed valid DB, create .db.gz backup, and close pool
    db = Database(db_path)
    db.ensure_default_notebook()
    db.set_setting("recovery_sentinel", "v12_intact")
    db.close_pooled_connections()

    bak_gz = backups_dir / "backup_20261225_120000.db.gz"
    bak_gz.write_bytes(gzip.compress(db_path.read_bytes()))

    # Case 1: Corrupt the main DB file -> must restore from .db.gz
    db_path.write_bytes(b"NOT_A_VALID_SQLITE_FILE_CORRUPTED_BYTES" * 10)
    db_healed = Database(db_path)
    assert db_healed.get_setting("recovery_sentinel") == "v12_intact"
    db_healed.close_pooled_connections()

    # Case 2: Missing main DB file when valid .db.gz backup exists -> must restore
    db_path.unlink()
    assert not db_path.exists()
    db_restored = Database(db_path)
    assert db_restored.get_setting("recovery_sentinel") == "v12_intact"
    db_restored.close_pooled_connections()

    # Case 3: Fresh path with NO backups -> creates clean DB normally
    fresh_path = tmp_path / "fresh" / "new.db"
    db_fresh = Database(fresh_path)
    assert db_fresh.get_setting("recovery_sentinel") is None
    db_fresh.close_pooled_connections()


# ── P0-03: clean_document_ocr_in_db cleans chunk_parents + invalidates ──────
def test_p0_03_ocr_cleaner_cleans_chunk_parents_and_invalidates(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "data"
    _reset_data_dir(monkeypatch, data_dir)
    clear_retrieval_cache()
    db = Database(data_dir / "church_search.db")
    db.ensure_default_notebook()

    doc_id = "doc_ocr_p003"
    dirty_parent = (
        "제3장 교회 직원 02회셾틶화장\n"
        "저19조 서리집人h와 무임(細집사 자격은 권人[의 호1계를 따른다. "
        "추가 고유오씨알부모텍스트길이를확보하기위한충분한길이문장입니다. "
        "반드시 육십 자를 초과하여 chunk_parents 테이블에 정규화 저장되도록 충분히 길게 작성합니다."
    )
    dirty_child = "저19조 서리집人h와 무임(細집사 자격 규정을 확인한다."
    db.upsert_document(
        {
            "id": doc_id,
            "notebook_id": DEFAULT_NOTEBOOK_ID,
            "title": "OCR 테스트 정관",
            "original_filename": "ocr.txt",
            "stored_path": "",
            "file_type": "txt",
            "category": "개교회 정관",
            "priority": 90,
            "page_count": 1,
            "ocr_pages": 1,
            "total_chars": len(dirty_parent),
            "status": "ready",
        }
    )
    db.replace_document_content(
        doc_id,
        DEFAULT_NOTEBOOK_ID,
        [{"page_no": 1, "text": dirty_parent, "is_ocr": True, "has_table": False, "has_form": False}],
        [
            {
                "page_start": 1,
                "page_end": 1,
                "heading": "제3장 교회 직원 02회셾틶화장",
                "section_path": "제3장 교회 직원 02회셾틶화장",
                "content": dirty_child,
                "parent_key": "제19조",
                "context_header": "[OCR 테스트 | 제3장 교회 직원 02회셾틶화장]",
                "parent_content": dirty_parent,
                "chunk_type": "clause",
            }
        ],
    )

    with db.connect() as conn:
        cid = int(conn.execute("SELECT id FROM chunks WHERE doc_id = ?", (doc_id,)).fetchone()[0])
    fake_vec = np.ones((EMBED_DIM,), dtype=np.float16).tobytes()
    db.upsert_chunk_embeddings([(cid, EMBED_MODEL_ID, EMBED_DIM, fake_vec)])
    seq_before = db.get_corpus_seq(DEFAULT_NOTEBOOK_ID)

    # Prime retrieval cache
    r_before = retrieve(db, DEFAULT_NOTEBOOK_ID, "서리집사 자격", doc_ids=[doc_id], top_k=3)
    assert r_before.has_evidence

    res = clean_document_ocr_in_db(db, doc_id)
    assert res["parents_fixed"] >= 1
    assert res["embeddings_invalidated"] == 1
    assert db.get_corpus_seq(DEFAULT_NOTEBOOK_ID) > seq_before

    with db.connect() as conn:
        cp_txt = conn.execute(
            "SELECT content FROM chunk_parents WHERE doc_id = ? AND parent_key = '제19조'",
            (doc_id,),
        ).fetchone()[0]
        emb_cnt = conn.execute("SELECT COUNT(*) FROM chunk_embeddings WHERE chunk_id = ?", (cid,)).fetchone()[0]
        ch_row = conn.execute("SELECT heading, section_path FROM chunks WHERE id = ?", (cid,)).fetchone()

    assert "서리집사" in cp_txt
    assert "무임(無任)집사" in cp_txt
    assert "서리집人h" not in cp_txt
    assert "02회셾틶화장" not in ch_row["heading"]
    assert "02회셾틶화장" not in ch_row["section_path"]
    assert emb_cnt == 0, "Stale embedding must be deleted after OCR cleaning"
    db.close_pooled_connections()


# ── P0-08 & Domain 6: SharedSqlitePool, BEGIN IMMEDIATE, corpus_seq, sync_log ─
def test_p0_08_and_domain6_shared_pool_concurrent_writes_and_sync_log(tmp_path: Path) -> None:
    db_path = tmp_path / "stress.db"
    db = Database(db_path)
    db.ensure_default_notebook()
    pool = SharedSqlitePool(busy_timeout_ms=15000)

    with pool.write_tx(db_path) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS stress_counter (id INTEGER PRIMARY KEY AUTOINCREMENT, val INTEGER)")
        # Nested re-entrant write_tx on same thread (savepoint)
        with pool.write_tx(db_path) as inner:
            inner.execute("INSERT INTO stress_counter(val) VALUES (0)")

    errors: list[Exception] = []

    def _worker(worker_id: int) -> None:
        try:
            for j in range(15):
                with pool.write_tx(db_path) as conn:
                    conn.execute("INSERT INTO stress_counter(val) VALUES (?)", (worker_id * 100 + j,))
                    append_sync_log(conn, DEFAULT_NOTEBOOK_ID, "stress", f"{worker_id}:{j}", "inc", {"w": worker_id})
                    bump_corpus_seq(conn, DEFAULT_NOTEBOOK_ID)
        except Exception as exc:
            errors.append(exc)
        finally:
            pool.release_thread_conn(db_path)

    with ThreadPoolExecutor(max_workers=10) as ex:
        list(ex.map(_worker, range(10)))

    assert not errors, f"Concurrent write_tx raised errors: {errors}"
    with pool.connect(db_path) as conn:
        cnt = conn.execute("SELECT COUNT(*) FROM stress_counter").fetchone()[0]
    assert cnt == 151  # 1 initial + 10*15
    assert db.get_corpus_seq(DEFAULT_NOTEBOOK_ID) >= 150

    events = db.list_sync_events(since_seq=0, notebook_id=DEFAULT_NOTEBOOK_ID, limit=500)
    assert len(events) >= 150
    assert events[-1]["seq"] > events[0]["seq"]

    # After release_thread_conn in all workers, no zombie worker handles remain open
    pool.close_all(db_path)
    assert pool.active_connection_count(db_path) == 0
    db.close_pooled_connections()


def test_domain6_retriever_single_flight_and_deepcopy_isolation(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "data"
    _reset_data_dir(monkeypatch, data_dir)
    clear_retrieval_cache()
    db = Database(data_dir / "church_search.db")
    db.ensure_default_notebook()
    _seed_simple_doc(db, DEFAULT_NOTEBOOK_ID, "doc_sf", "단일비행 정관", "제8조 (임기) 시무장로 임기는 7년으로 한다.")

    call_count = 0
    orig_lex = __import__("core.retriever", fromlist=["_lexical_candidates_for_subquery"])._lexical_candidates_for_subquery

    def _slow_lex(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        time.sleep(0.08)
        return orig_lex(*args, **kwargs)

    results: list[RetrievalResult] = []
    with patch("core.retriever._lexical_candidates_for_subquery", side_effect=_slow_lex):
        threads = [
            threading.Thread(
                target=lambda: results.append(retrieve(db, DEFAULT_NOTEBOOK_ID, "시무장로 임기 단일비행", top_k=5))
            )
            for _ in range(4)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

    assert len(results) == 4
    assert all(r.has_evidence for r in results)
    assert call_count == 1, f"Expected Single-Flight to execute lexical lookup once, got {call_count}"

    # Mutating returned chunk dict must NOT pollute cached RetrievalResult
    results[0].chunks[0]["content"] = "MUTATED_BY_CALLER"
    r_fresh = retrieve(db, DEFAULT_NOTEBOOK_ID, "시무장로 임기 단일비행", top_k=5)
    assert r_fresh.chunks[0]["content"] != "MUTATED_BY_CALLER"
    db.close_pooled_connections()


def test_domain6_neural_engine_bounded_fp16_cache(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "data"
    _reset_data_dir(monkeypatch, data_dir)
    db = Database(data_dir / "church_search.db")
    db.ensure_default_notebook()
    _seed_simple_doc(db, DEFAULT_NOTEBOOK_ID, "doc_ne", "신경망 정관", "제1조 재정 결의 기준")
    with db.connect() as conn:
        cid = int(conn.execute("SELECT id FROM chunks WHERE doc_id = 'doc_ne'").fetchone()[0])

    v = np.zeros((EMBED_DIM,), dtype=np.float32)
    v[0] = 1.0
    db.upsert_chunk_embeddings([(cid, EMBED_MODEL_ID, EMBED_DIM, v.astype(np.float16).tobytes())])

    eng = NeuralSearchEngine()
    monkeypatch.setattr(eng, "is_embed_installed", lambda: True)
    monkeypatch.setattr(eng, "encode_texts", lambda texts, is_query=False: v[None, :])

    hits = eng.search_dense(db, DEFAULT_NOTEBOOK_ID, "재정 결의", ["doc_ne"], top_n=5)
    assert hits and hits[0][0] == cid and hits[0][1] > 0.99
    assert eng._vec_cache[DEFAULT_NOTEBOOK_ID][2].dtype == np.float16
    assert eng._vec_cache_bytes <= 256 * 1024 * 1024
    db.close_pooled_connections()


# ── P0-10: Follow-up UI chips match resolve_followup_query ────────────────────
def test_p0_10_followup_chips_and_topic_switch_guard() -> None:
    history = [
        {"role": "user", "content": "시무장로 추천 나이와 자격 기준이 무엇인가요?"},
        {"role": "assistant", "content": "목포사랑의교회 정관 제15조에 따라 만 40세 이상 무흠 세례교인입니다."},
    ]
    chips = [
        "관련 예외 사항이나 제한 조건도 정리해줘",
        "절차와 필요 서식·제출 기한을 표로 정리해줘",
        "관련 상위 규정(헌법·정관)과 비교해줘",
    ]
    for chip in chips:
        rewritten, changed = resolve_followup_query(chip, history)
        assert changed is True, f"Chip failed to trigger follow-up rewrite: {chip}"
        assert "시무장로" in rewritten or "장로" in rewritten

    # Standalone topic switch must NOT be rewritten
    standalone, s_changed = resolve_followup_query("목포사랑의교회 정관의 공동의회 소집 절차를 알려줘", history)
    assert s_changed is False
    assert standalone == "목포사랑의교회 정관의 공동의회 소집 절차를 알려줘"


# ── Domain 1: KeyCite, Claim-to-Span Ledger, Bbox, Proviso Pairing, Rubric ────
def test_domain1_keycite_all_statuses_and_proviso_pairing(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "data"
    _reset_data_dir(monkeypatch, data_dir)
    clear_retrieval_cache()
    db = Database(data_dir / "church_search.db")
    db.ensure_default_notebook()

    # 1. Superseded doc
    _seed_simple_doc(
        db, DEFAULT_NOTEBOOK_ID, "doc_old", "구 시행세칙", "제1조 구 규정입니다.",
        category="행정·실무 규정", priority=80, superseded_by="doc_new",
    )
    # 2. Has proviso doc (with linked proviso sibling chunk)
    db.upsert_document(
        {
            "id": "doc_prov",
            "notebook_id": DEFAULT_NOTEBOOK_ID,
            "title": "신 시행세칙",
            "original_filename": "new.txt",
            "stored_path": "",
            "file_type": "txt",
            "category": "행정·실무 규정",
            "priority": 80,
            "page_count": 1,
            "total_chars": 200,
            "status": "ready",
        }
    )
    db.replace_document_content(
        "doc_prov",
        DEFAULT_NOTEBOOK_ID,
        [{"page_no": 1, "text": "제10조 일반 지출\n다만, 500만원 이상은 당회 의결을 거친다.", "is_ocr": False, "has_table": False, "has_form": False}],
        [
            {
                "page_start": 1,
                "page_end": 1,
                "heading": "제10조 일반 지출",
                "section_path": "제1장 재정",
                "content": "제10조 모든 부서는 재정부장 결재로 지출한다.",
                "parent_key": "제10조",
                "context_header": "[신 시행세칙 | 제10조]",
                "parent_content": "",
                "chunk_type": "clause",
            },
            {
                "page_start": 1,
                "page_end": 1,
                "heading": "제10조 일반 지출",
                "section_path": "제1장 재정",
                "content": "다만, 500만원 이상은 당회 의결을 거쳐야 한다.",
                "parent_key": "제10조",
                "context_header": "[신 시행세칙 | 제10조]",
                "parent_content": "",
                "chunk_type": "proviso",
            },
        ],
    )
    # 3. Higher tier 정관 doc
    _seed_simple_doc(
        db, DEFAULT_NOTEBOOK_ID, "doc_bylaw", "목포사랑의교회 정관",
        "제10조 재정 지출 원칙은 정관 기준이 최우선이다.",
        category="개교회 정관", priority=90,
    )
    # 4. Review overdue doc
    _seed_simple_doc(
        db, DEFAULT_NOTEBOOK_ID, "doc_rev", "차량 관리 매뉴얼",
        "제2조 차량 운행 일지를 작성한다.",
        category="일반 자료", priority=50, next_review_at="2020-01-01",
    )

    with db.connect() as conn:
        c_old = dict(conn.execute("SELECT * FROM chunks WHERE doc_id = 'doc_old'").fetchone())
        c_prov = dict(conn.execute("SELECT * FROM chunks WHERE doc_id = 'doc_prov' AND chunk_type='clause'").fetchone())
        c_bylaw = dict(conn.execute("SELECT * FROM chunks WHERE doc_id = 'doc_bylaw'").fetchone())
        c_rev = dict(conn.execute("SELECT * FROM chunks WHERE doc_id = 'doc_rev'").fetchone())

    kc = enrich_citations_with_keycite(db, DEFAULT_NOTEBOOK_ID, [c_old, c_prov, c_bylaw, c_rev])
    assert kc[c_old["id"]]["status"] == "superseded"
    assert kc[c_old["id"]]["superseded_by_doc_id"] == "doc_new"
    assert kc[c_prov["id"]]["status"] == "has_proviso"
    assert kc[c_prov["id"]]["proviso_refs"]
    assert kc[c_bylaw["id"]]["status"] == "valid"
    assert kc[c_rev["id"]]["status"] == "hierarchy_override"

    # Standalone review-overdue doc reports status='review_overdue'
    kc_rev_only = enrich_citations_with_keycite(db, DEFAULT_NOTEBOOK_ID, [c_rev])
    assert kc_rev_only[c_rev["id"]]["status"] == "review_overdue"

    # Proviso pairing in retriever pulls sibling proviso automatically
    r_prov = retrieve(db, DEFAULT_NOTEBOOK_ID, "재정부장 결재 지출", doc_ids=["doc_prov"], top_k=5)
    assert r_prov.has_evidence
    assert "500만원 이상" in r_prov.chunks[0]["content"]
    db.close_pooled_connections()


def test_domain1_claim_ledger_bbox_strict_page_polarity_and_rubric(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "data"
    _reset_data_dir(monkeypatch, data_dir)
    db = Database(data_dir / "church_search.db")
    db.ensure_default_notebook()

    bboxes = {
        ("d_bylaw", 5): [
            {"text": "무임장로는 제직회에 언권회원으로 참여할 수 있다.", "bbox": [0.1, 0.25, 0.75, 0.04]}
        ]
    }
    retrieval = RetrievalResult(
        has_evidence=True,
        confidence=0.95,
        query_keywords=["무임장로", "제직회"],
        clause_refs=["제15조"],
        wants_form=False,
        chunks=[
            {
                "id": 101,
                "doc_id": "d_bylaw",
                "doc_title": "목포사랑의교회 정관",
                "doc_category": "개교회 정관",
                "heading": "제15조",
                "section_path": "제3장",
                "page_start": 5,
                "page_end": 5,
                "page_offset": 2,
                "content": "제15조 무임장로는 제직회에 언권회원으로 참여할 수 있다.",
                "parent_content": "",
                "score": 8.0,
            }
        ],
        forms=[],
        searched_doc_titles=["목포사랑의교회 정관"],
    )

    # Good grounded answer using printed page (5 - 2 = 3)
    good_ans = "목포사랑의교회 정관 제15조(p.3)에 따라 무임장로는 제직회에 언권회원으로 참여할 수 있습니다."
    v_good = verify_citations(good_ans, retrieval, page_bboxes=bboxes, page_offsets={"d_bylaw": 2})
    assert v_good["status"] == "verified"
    assert v_good["polarity_conflicts"] == []
    assert v_good["claim_ledger"]
    entry = v_good["claim_ledger"][0]
    assert entry["bbox"] == [0.1, 0.25, 0.75, 0.04]
    assert entry["entailed"] is True
    assert entry["polarity_ok"] is True

    # Strict page check blocks p.6 when page_offset=0 (no ±1 fuzz!)
    v_bad_pg = verify_citations("정관 제15조 p.6에 근거합니다.", retrieval, page_offsets={"d_bylaw": 0})
    assert "p.6" in v_bad_pg["unverified_refs"]

    # Unbracketed cross-doc attribution catches wrong article on 정관
    v_unbr = verify_citations("목포사랑의교회 정관 제99조를 확인하세요.", retrieval)
    assert any("제99조" in r for r in v_unbr["unverified_refs"])

    # Negation polarity flip detected
    flip_ans = "정관 제15조에 따라 무임장로는 제직회에 참여할 수 없다."
    v_flip = verify_citations(flip_ans, retrieval, page_bboxes=bboxes)
    assert v_flip["polarity_conflicts"]
    assert v_flip["status"] in ("partial", "unverified")

    # Rubric calibration: unverified verification lowers QA score while omitted-arg remains >=95
    rep_bad = evaluate_deliverable_quality(
        "qa",
        {"text": flip_ans, "verification": v_flip, "citations": []},
    )
    assert rep_bad["overall_score"] < 95.0

    # Column reconstruction from Y/X bboxes
    col_txt = reconstruct_columns_from_lines(
        [
            {"text": "구분", "bbox": [0.1, 0.1, 0.15, 0.03]},
            {"text": "전결권자", "bbox": [0.45, 0.1, 0.2, 0.03]},
            {"text": "일반지출", "bbox": [0.1, 0.16, 0.18, 0.03]},
            {"text": "재정부장", "bbox": [0.45, 0.16, 0.18, 0.03]},
        ]
    )
    assert "구분 | 전결권자" in col_txt
    assert "일반지출 | 재정부장" in col_txt
    db.close_pooled_connections()


def test_domain1_chunk_pages_prevents_parent_key_collision() -> None:
    pages = [
        {"page_no": 1, "text": "제1장 총칙\n제4조 (목적)\n이 규정은 총칙의 목적을 정한다.\n" + ("세부 내용입니다. " * 20)},
        {"page_no": 2, "text": "제2장 회계\n제4조 (시행)\n이 규정은 당회 결의일로부터 시행한다.\n" + ("별도 내용입니다. " * 20)},
    ]
    chunks = chunk_pages(pages, doc_title="테스트 세칙", doc_category="행정")
    pkeys = {c["parent_key"] for c in chunks}
    assert len(pkeys) == 2, f"Colliding 제4조 articles must produce distinct parent_keys, got {pkeys}"


# ── Domain 4: Twin-Vault, Triple-Context Graph, SHA-256 Dedup, Annotations ────
def test_domain4_twin_vault_bidirectional_sync_graph_dedup_annotations(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "data"
    _reset_data_dir(monkeypatch, data_dir)
    clear_retrieval_cache()
    db = Database(data_dir / "church_search.db")
    db.ensure_default_notebook()

    # SHA-256 deduplication check on ingest_file
    f1 = tmp_path / "policy_v1.txt"
    f1.write_text(
        "제1조 (목적)\n요한복음 3:16 말씀을 따라 모든 교역자는 제2조 절차를 준수한다.\n"
        "제2조 (절차)\n재정부 지출결의서는 사전 승인 후 집행한다.\n",
        encoding="utf-8",
    )
    f2 = tmp_path / "policy_copy.txt"
    f2.write_bytes(f1.read_bytes())

    ing1 = ingest_file(db, DEFAULT_NOTEBOOK_ID, f1, title="중복 테스트 규정", category="행정")
    doc_id = ing1[0]["id"]
    ing2 = ingest_file(db, DEFAULT_NOTEBOOK_ID, f2, title="중복 사본 규정", category="행정")
    dups = db.find_duplicate_documents(DEFAULT_NOTEBOOK_ID, ing1[0]["content_hash"])
    assert len(dups) == 2
    assert ing2[0]["content_hash"] == ing1[0]["content_hash"]

    # Lossless YAML frontmatter + uncapped TOC (>80 headings)
    many_pages = [
        {"page_no": i, "text": f"제{i}조 (조항{i})\n본문 {i} 내용입니다."}
        for i in range(1, 91)
    ]
    full_md = build_document_markdown(
        {"id": "d_toc", "notebook_id": DEFAULT_NOTEBOOK_ID, "title": "대용량 정관", "category": "개교회 정관"},
        many_pages,
        include_toc=True,
        extra_meta={"tags": ["정관", "핵심"], "folder_path": "법규 / 정관", "forms": ["청원서"], "chunk_refs": ["[[정관#제1조]]"]},
    )
    assert "tags: [정관, 핵심]" in full_md
    assert "[[정관#제1조]]" in full_md
    assert "제90조 (조항90)" in full_md
    assert "…외" not in full_md

    # Twin-Vault Step 1: Export plain .md files
    vault_dir = tmp_path / "vault"
    sync1 = sync_twin_vault(db, DEFAULT_NOTEBOOK_ID, vault_dir=vault_dir)
    assert sync1["exported_docs"] >= 2
    md_files = list(vault_dir.glob(f"{doc_id}_*.md"))
    assert len(md_files) == 1

    # Twin-Vault Step 2: External edit to .md updates FTS5/chunks + saves document_versions snapshot
    orig_md = md_files[0].read_text(encoding="utf-8")
    edited_md = orig_md.replace("사전 승인 후 집행한다.", "사전 승인 및 감사를 거쳐 고유트윈볼트토큰 집행한다.")
    md_files[0].write_text(edited_md, encoding="utf-8")

    sync2 = sync_twin_vault(db, DEFAULT_NOTEBOOK_ID, vault_dir=vault_dir)
    assert sync2["updated_docs"] == 1
    assert sync2["conflicts"] == []
    versions = db.list_document_versions(doc_id)
    assert len(versions) == 1
    r_vault = retrieve(db, DEFAULT_NOTEBOOK_ID, "고유트윈볼트토큰", doc_ids=[doc_id], top_k=3)
    assert r_vault.has_evidence and "고유트윈볼트토큰" in r_vault.chunks[0]["content"]

    # Twin-Vault Step 3: Brand new .md file in vault imports cleanly
    (vault_dir / "external_note.md").write_text(
        "# 외부 신규 메모\n\n신규가져오기고유키워드 내용이 포함되어 있습니다.\n",
        encoding="utf-8",
    )
    sync3 = sync_twin_vault(db, DEFAULT_NOTEBOOK_ID, vault_dir=vault_dir)
    assert sync3["imported_docs"] == 1
    assert retrieve(db, DEFAULT_NOTEBOOK_ID, "신규가져오기고유키워드", top_k=3).has_evidence

    # Annotations CRUD + owner check
    ann = db.upsert_annotation(
        doc_id=doc_id,
        notebook_id=DEFAULT_NOTEBOOK_ID,
        page_no=1,
        quote_selector="재정부 지출결의서",
        bbox=[0.1, 0.2, 0.5, 0.05],
        color="brass",
        note="당회 보고 필수",
        owner_id="user_a",
    )
    assert len(db.list_annotations(doc_id, page_no=1)) == 1
    with pytest.raises(PermissionError):
        db.delete_annotation(ann["id"], owner_id="user_b", is_admin=False)
    assert db.delete_annotation(ann["id"], owner_id="user_a", is_admin=False) is True

    # Triple-Context Graph
    graph = build_triple_context_graph(db, DEFAULT_NOTEBOOK_ID, doc_id=doc_id)
    node_types = {n["type"] for n in graph["nodes"]}
    assert "doc" in node_types
    assert "clause" in node_types
    assert "scripture" in node_types

    # Smart View filters & folder write-path cache/seq coherence
    fld = create_folder(db, DEFAULT_NOTEBOOK_ID, "핵심법규", default_category="개교회 정관", default_priority=95)
    seq0 = db.get_corpus_seq(DEFAULT_NOTEBOOK_ID)
    move_documents_to_folder(db, DEFAULT_NOTEBOOK_ID, [doc_id], fld["id"])
    seq1 = db.get_corpus_seq(DEFAULT_NOTEBOOK_ID)
    assert seq1 > seq0

    update_folder(db, fld["id"], default_priority=99)
    apply_folder_rules_recursively(db, fld["id"], include_subfolders=True)
    seq2 = db.get_corpus_seq(DEFAULT_NOTEBOOK_ID)
    assert seq2 > seq1
    assert any(ev["op"] == "apply_rules" for ev in db.list_sync_events(since_seq=0, notebook_id=DEFAULT_NOTEBOOK_ID))

    db.update_document_library_meta(doc_id, tags=["재정", "필독"])
    db.update_document_validity(doc_id, next_review_at="2020-05-01")
    filtered = filter_documents_smart(db, DEFAULT_NOTEBOOK_ID, "tag:재정 folder:핵심법규 review:overdue")
    assert len(filtered) == 1 and filtered[0]["id"] == doc_id

    # fnmatch glob exclude patterns
    assert should_exclude_relpath("2026/temp_cache/draft.tmp", exclude_patterns="*.tmp, archive_*")[0] is True
    assert should_exclude_relpath("archive_2024/old.pdf", exclude_patterns="*.tmp, archive_*")[0] is True
    assert should_exclude_relpath("2026/당회/회의록.pdf", exclude_patterns="*.tmp, archive_*")[0] is False
    db.close_pooled_connections()
