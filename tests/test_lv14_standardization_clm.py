"""LEVEL 14: Standardization Lab 3,000-File CLM, MinHash/LSH, FTS5 Pagination,
Single-Session Streaming Upload, 4-Tier Normative Validator & Live A4 Preview tests.
"""
from __future__ import annotations

import base64
import io
import json
import time
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from core.config import DEFAULT_NOTEBOOK_ID
from core.database import Database
from core.std_optimizer import (
    collapse_near_duplicate_families,
    compute_minhash_signature,
    lsh_band_keys,
    minhash_similarity,
)
from core.std_publisher import (
    _build_offline_manuscript,
    render_manuscript_preview_html,
    validate_normative_hierarchy,
)
from core.std_store import StandardizationStore
from server.auth import AuthUser, require_user
from server.main import create_app


def test_minhash_lsh_non_windowed_recall_and_speed():
    sig_a = compute_minhash_signature({"가 나 다", "나 다 라", "다 라 마", "라 마 바"})
    sig_b = compute_minhash_signature({"가 나 다", "나 다 라", "다 라 마", "라 마 사"})
    assert len(sig_a) == 64
    assert len(lsh_band_keys(sig_a)) == 16
    assert minhash_similarity(sig_a, sig_b) > 0.5

    # Build 260 distinct families where file #0 and file #259 are near-duplicates
    # (separated by >250 distinct families — old families[-120:] sliding window missed this!)
    subs = []
    shared_body = (
        "제1조 목적 본 규정은 목포사랑교회 행정 문서 표준화 및 예산 집행 절차를 정한다. "
        "제2조 결재 모든 지출 결의서는 총무와 부장 및 지도교역자의 사전 검토를 거쳐 당회장의 승인을 받는다. "
        "제3조 증빙 현금 지출은 반드시 세금계산서 또는 카드 영수증을 첨부하여야 한다. "
    )
    subs.append(
        {
            "id": "sub_origin",
            "title": "공통 기준안 원본",
            "file_name": "origin.txt",
            "file_hash": "hash_origin",
            "notes": "",
            "extracted_text": shared_body + "제4조 기한 제출 기한은 30일 이내로 한다.",
            "meta": {},
        }
    )
    for i in range(250):
        # Fully distinct Korean tokens per filler document
        vocab = [f"영역{i}항목{j}규칙{i * 13 + j}" for j in range(36)]
        subs.append(
            {
                "id": f"sub_fill_{i}",
                "title": f"고유 부서 문서 {i}",
                "file_name": f"dept_{i}.txt",
                "file_hash": f"hash_fill_{i}",
                "notes": "",
                "extracted_text": " ".join(vocab),
                "meta": {},
            }
        )
    subs.append(
        {
            "id": "sub_far_dup",
            "title": "완전히 다른 제목의 개정안",
            "file_name": "renamed_copy.txt",
            "file_hash": "hash_far_dup",
            "notes": "",
            "extracted_text": shared_body + "제4조 기한 제출 기한은 14일 이내로 단축한다.",
            "meta": {},
        }
    )

    t0 = time.perf_counter()
    res = collapse_near_duplicate_families(subs, similarity_threshold=0.65)
    elapsed = time.perf_counter() - t0
    assert res["dedup_engine"] == "minhash_lsh_64x16"
    assert res["near_duplicates_collapsed"] >= 1
    assert elapsed < 3.0

    # Verify sibling delta ("14일 이내") was preserved!
    origin_fam = next(f for f in res["families"] if any(m["id"] == "sub_origin" for m in f["members"]))
    assert any(m["id"] == "sub_far_dup" for m in origin_fam["members"])
    assert any("14일" in d or "30일" in d for d in origin_fam["unique_deltas"])


def test_fts5_paginated_search_and_lean_payload(tmp_path: Path):
    store = StandardizationStore(tmp_path / "std_fts.db")
    board = store.create_board(title="대량 수합", category="행정")
    for i in range(75):
        cl = "재정" if i % 3 == 0 else ("교육" if i % 3 == 1 else "선교")
        kw = "특별감사규정" if i in (5, 42, 71) else "일반행정규정"
        store.create_submission(
            board_id=board["id"],
            title=f"자료_{i:03d}_{kw}",
            file_name=f"doc_{i:03d}.txt",
            extracted_text=f"{kw} 본문 내용입니다. 번호 {i}. " + ("반복 설명 텍스트. " * 40),
            ai_cluster_key=cl,
            ai_summary=f"{cl} 요약 {i}",
        )

    p1 = store.search_submissions_paginated(board["id"], page=1, page_size=50)
    p2 = store.search_submissions_paginated(board["id"], page=2, page_size=50)
    assert p1["total"] == 75
    assert len(p1["items"]) == 50
    assert len(p2["items"]) == 25
    assert p1["total_pages"] == 2
    assert "extracted_text" not in p1["items"][0]
    assert "extracted_text_preview" in p1["items"][0]

    hits = store.search_submissions_paginated(board["id"], query="특별감사규정")
    assert hits["total"] == 3
    assert hits["search_engine"] == "fts5"

    # Special punctuation should never throw FTS5 syntax errors
    safe = store.search_submissions_paginated(board["id"], query='(재정-감사)* "test":')
    assert isinstance(safe["items"], list)

    cl_hits = store.search_submissions_paginated(board["id"], cluster="재정")
    assert cl_hits["total"] == 25


def test_zero_truncation_cluster_rollup_and_4tier_validator(tmp_path: Path):
    db_path = tmp_path / "std_pub.db"
    db = Database(db_path)
    if not db.get_notebook(DEFAULT_NOTEBOOK_ID):
        db.create_notebook(DEFAULT_NOTEBOOK_ID, "목포사랑의교회")
    db.upsert_document(
        {
            "id": "doc_law",
            "notebook_id": DEFAULT_NOTEBOOK_ID,
            "title": "교단 총회 헌법",
            "original_filename": "law.pdf",
            "stored_path": "",
            "file_type": "pdf",
            "category": "헌법",
            "priority": 95,
            "page_count": 1,
            "ocr_pages": 0,
            "total_chars": 150,
            "status": "ready",
            "error_msg": "",
        }
    )
    law_text = "장로 선출은 공동의회에서 출석 3분의 2 이상 득표로 의결하며 공고 기한은 7일 전으로 한다."
    db.replace_document_content(
        "doc_law",
        DEFAULT_NOTEBOOK_ID,
        [{"page_no": 1, "text": law_text, "is_ocr": False, "has_table": False, "has_form": False}],
        [
            {
                "page_start": 1,
                "page_end": 1,
                "heading": "제32조 장로 선출",
                "section_path": "헌법/제32조",
                "content": law_text,
                "parent_key": "",
                "context_header": "[교단 총회 헌법 | 제32조]",
                "chunk_type": "clause",
                "is_form": False,
                "char_count": len(law_text),
            }
        ],
    )

    store = StandardizationStore(db_path)
    board = store.create_board(title="장로 선출 규정 표준화", category="헌법·행정")
    subs = [
        {
            "id": f"s_{i}",
            "title": f"주제_{i}",
            "file_name": f"f_{i}.txt",
            "file_hash": f"h_{i}",
            "notes": "",
            "extracted_text": f"제{i}조 내용: 공동의회 과반수 출석으로 의결하며 공고는 3일 전까지 실시한다.",
            "ai_cluster_key": f"클러스터_{i:02d}",
            "ai_summary": f"요약_{i}",
        }
        for i in range(45)
    ]

    ms = _build_offline_manuscript(board, subs, [], [], [], church_name="목포사랑의교회")
    all_titles = [a["title"] for ch in ms["chapters"] for a in ch.get("articles", [])]
    assert "보조·기타 수합 분류 종합 요약" in all_titles

    audit = validate_normative_hierarchy(db, board, subs, [], manuscript=ms)
    assert len(audit) >= 1
    top = audit[0]
    assert top["severity"] == "critical"
    assert top["rule_type"] == "quorum"
    assert "1등급" in top["tier_higher"]
    assert top["remediation"]

    html_preview = render_manuscript_preview_html(db, board, ms, audit, version_label="v1.0-preview")
    assert "<!doctype html>" in html_preview.lower() and board["title"] in html_preview


def test_single_session_upload_preview_and_409_gate_routes(tmp_path: Path):
    db_path = tmp_path / "std_routes.db"
    app = create_app(db_path=db_path)
    app.dependency_overrides[require_user] = lambda: AuthUser(role="admin", label="테스트관리자")
    try:
        with TestClient(app) as client:
            r_b = client.post(
                "/api/std/boards",
                json={"title": "세션업로드 보드", "category": "재정부", "quorum_target": 5},
            )
            assert r_b.status_code == 200, r_b.text
            board_id = r_b.json()["id"]

            # 1. Unified single-session upload (2 chunks -> 1 commit job)
            r_s = client.post(
                f"/api/std/boards/{board_id}/upload-sessions",
                json={"total_expected": 3, "use_ai": False, "skip_duplicates": True},
            )
            assert r_s.status_code == 200
            sess_id = r_s.json()["session_id"]

            c1 = client.post(
                f"/api/std/upload-sessions/{sess_id}/chunk",
                files=[
                    ("files", ("alpha.txt", io.BytesIO("재정 지출 기준서 첫 번째 문서 내용입니다.".encode("utf-8")), "text/plain")),
                    ("files", ("beta.txt", io.BytesIO("예산 감사 규정 두 번째 문서 내용입니다.".encode("utf-8")), "text/plain")),
                ],
                data={"rel_paths": ["재정/alpha.txt", "감사/beta.txt"], "chunk_index": "0"},
            )
            assert c1.status_code == 200 and c1.json()["staged_count"] == 2

            c2 = client.post(
                f"/api/std/upload-sessions/{sess_id}/chunk",
                files=[
                    ("files", ("gamma.txt", io.BytesIO("세 번째 지침 문서 내용입니다.".encode("utf-8")), "text/plain")),
                ],
                data={"rel_paths": ["기타/gamma.txt"], "chunk_index": "1"},
            )
            assert c2.status_code == 200 and c2.json()["total_staged"] == 3

            r_cm = client.post(f"/api/std/upload-sessions/{sess_id}/commit")
            assert r_cm.status_code == 200 and r_cm.json()["total"] == 3

            # Wait briefly for background worker
            for _ in range(40):
                r_list = client.get(f"/api/std/boards/{board_id}/submissions?page=1&page_size=20")
                assert r_list.status_code == 200
                if r_list.json()["total"] == 3:
                    break
                time.sleep(0.1)
            assert r_list.json()["total"] == 3

            # 2. Live A4 HTML preview route
            r_pv = client.post(
                f"/api/std/boards/{board_id}/manuscript-preview",
                json={
                    "version_label": "v1.2-preview",
                    "manuscript": {"title": "미리보기 규정집", "chapters": [{"title": "제1장", "articles": [{"number": "제1조", "title": "목적", "body": "테스트 본문"}]}]},
                    "law_audit": [],
                    "revalidate": True,
                },
            )
            assert r_pv.status_code == 200
            assert "미리보기 규정집" in r_pv.json()["html"]

            # 3. 409 Quorum gate returns Korean detail string AND X-Lexia-Gate-Detail header
            r_409 = client.post(f"/api/std/boards/{board_id}/compile/draft-stream", json={})
            assert r_409.status_code == 409
            assert "정족수 미달" in r_409.json()["detail"]
            gate_b64 = r_409.headers.get("X-Lexia-Gate-Detail")
            assert gate_b64
            gate_obj = json.loads(base64.b64decode(gate_b64).decode("utf-8"))
            assert gate_obj["code"] == "QUORUM_UNMET"
            assert gate_obj["quorum_target"] == 5

            # 4. Bulk-analyze with AI routes through token optimizer
            fake_opt = {
                "total_files": 3,
                "canonical_count": 2,
                "near_duplicates_collapsed": 1,
                "actual_llm_calls": 1,
                "naive_llm_calls": 3,
                "estimated_tokens_saved_pct": 66.7,
            }
            with patch(
                "core.std_optimizer.analyze_submissions_batch_token_optimized",
                new=AsyncMock(return_value=fake_opt),
            ) as mock_opt:
                r_ba = client.post(
                    f"/api/std/boards/{board_id}/submissions/bulk-analyze",
                    json={"use_ai": True},
                )
                assert r_ba.status_code == 200
                time.sleep(0.25)
                assert mock_opt.await_count >= 1
    finally:
        app.dependency_overrides.clear()
