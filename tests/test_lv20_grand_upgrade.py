"""LV.20 Grand Flagship Upgrade verification suite (strictly isolated via CHURCH_SEARCH_DATA_DIR)."""
from __future__ import annotations

import asyncio
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.ai_budget import check_ai_budget_allowed, get_ai_budget_status, record_ai_usage, save_ai_budget_config
from core.database import Database
from core.db_pool import shared_pool
from core.lecture_store import LectureStore
from core.llm import run_ai_json_task
from core.local_semantic import clear_local_semantic_cache, local_semantic_index
from core.meeting_os import MeetingStore
from core.retriever import clear_retrieval_cache, retrieve
from core.std_store import StandardizationStore
from core.sync_bridge import (
    build_unified_ical_feed,
    get_or_create_ical_token,
    rotate_ical_token,
    run_cloud_mirror_backup,
)
from server.auth import DEFAULT_ADMIN_PIN


def _seed_doc(db: Database, notebook_id: str = "mokpo-sarang-church") -> str:
    doc_id = "doc_lv20_constitution"
    db.upsert_document(
        {
            "id": doc_id,
            "notebook_id": notebook_id,
            "title": "목포사랑의교회 정관 테스트",
            "original_filename": "constitution.pdf",
            "stored_path": "constitution.pdf",
            "file_type": "pdf",
            "category": "정관",
            "page_count": 2,
            "priority": 100,
        }
    )
    db.replace_document_content(
        doc_id=doc_id,
        notebook_id=notebook_id,
        pages=[
            {
                "page_no": 1,
                "text": "제12조(장로의 직무) 시무장로는 당회의 회원으로서 교회의 영적 질서와 치리를 돕고 목양에 협력한다.",
            },
            {
                "page_no": 2,
                "text": "제25조(유급직원의 휴가) 유급직원과 부교역자는 취업규칙에 따라 연차 휴가와 안식년을 신청할 수 있다.",
            },
        ],
        chunks=[
            {
                "page_start": 1,
                "page_end": 1,
                "heading": "제12조(장로의 직무)",
                "section_path": "정관 > 장로",
                "content": "제12조(장로의 직무) 시무장로는 당회의 회원으로서 교회의 영적 질서와 치리를 돕고 목양에 협력한다.",
                "parent_key": "art_12",
                "context_header": "목포사랑의교회 정관 제12조",
                "chunk_type": "article",
            },
            {
                "page_start": 2,
                "page_end": 2,
                "heading": "제25조(유급직원의 휴가)",
                "section_path": "정관 > 복무",
                "content": "제25조(유급직원의 휴가) 유급직원과 부교역자는 취업규칙에 따라 연차 휴가와 안식년을 신청할 수 있다.",
                "parent_key": "art_25",
                "context_header": "목포사랑의교회 정관 제25조",
                "chunk_type": "article",
            },
        ],
    )
    return doc_id


def test_local_semantic_dense_and_grounding_gate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path))
    clear_retrieval_cache()
    clear_local_semantic_cache()
    db = Database(db_path=tmp_path / "test.db")
    try:
        nb_id = db.ensure_default_notebook()["id"]
        _seed_doc(db, nb_id)

        # Direct local semantic index returns concept-matched chunk via synonym bridge ("쉬다" -> 휴가/연차/안식년)
        hits = local_semantic_index.search(db, "부교역자 연차 휴식 규정", nb_id, top_k=5)
        assert hits, "Local semantic index should return candidate hits"

        # Full retrieve() uses always-on local dense fallback even without ONNX installed
        res = retrieve(db, nb_id, "시무장로의 당회 직무와 치리 역할은?", top_k=4)
        assert res.has_evidence is True
        assert res.used_neural_dense is True
        assert res.chunks and "장로" in res.chunks[0]["content"]

        # Out-of-corpus strict grounding gate must remain False (no hallucination bypass)
        ooc = retrieve(db, nb_id, "오늘 서울 날씨와 비트코인 가격 알려줘", top_k=4)
        assert ooc.has_evidence is False
    finally:
        clear_retrieval_cache()
        shared_pool.close_all()


def test_std_durable_job_checkpoints_and_startup_recovery(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path))
    store = StandardizationStore(db_path=tmp_path / "test.db")
    try:
        store.upsert_job_checkpoint(
            "stdjob_crash_1",
            board_id="board_abc",
            job_type="std_bulk_upload",
            status="running",
            stage="extract",
            progress_done=12,
            progress_total=30,
            message="파일 처리 중 (12/30)",
        )
        cp = store.get_job_checkpoint("stdjob_crash_1")
        assert cp is not None and cp["status"] == "running" and cp["progress"] == 40

        flipped = store.mark_interrupted_jobs_on_startup()
        assert flipped == 1

        cp2 = store.get_job_checkpoint("stdjob_crash_1")
        assert cp2 is not None
        assert cp2["status"] == "interrupted"
        assert "중단" in cp2["message"]

        recent = store.list_recent_jobs(board_id="board_abc", limit=10)
        assert len(recent) == 1 and recent[0]["id"] == "stdjob_crash_1"
    finally:
        shared_pool.close_all()


def test_cloud_mirror_backup_rotation_and_ical_feed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path))
    db = Database(db_path=tmp_path / "church_search.db")
    std_store = StandardizationStore(db_path=tmp_path / "church_search.db")
    lec_store = LectureStore(db_path=tmp_path / "church_search.db")
    meet_store = MeetingStore(db_path=tmp_path / "church_search.db")
    try:
        mirror_dir = tmp_path / "onedrive_mock"
        mirror_dir.mkdir()

        # Run 3 mirror backups with keep_last=2 -> oldest pruned
        r1 = run_cloud_mirror_backup(db, target_dir=str(mirror_dir), keep_last=2)
        r2 = run_cloud_mirror_backup(db, target_dir=str(mirror_dir), keep_last=2)
        r3 = run_cloud_mirror_backup(db, target_dir=str(mirror_dir), keep_last=2)
        assert r1["ok"] and r2["ok"] and r3["ok"]
        zips = sorted(mirror_dir.glob("lexia_mirror_*.zip"))
        assert len(zips) == 2

        with zipfile.ZipFile(r3["path"], "r") as zf:
            names = zf.namelist()
            assert "church_search.db" in names
            assert "manifest.json" in names
            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
            assert manifest["app"] == "LEXIA"
            assert len(manifest["db_sha256"]) == 64

        # Seed dates across all 3 stores for unified iCal feed
        std_store.create_board(title="정관 개정안 수집", deadline="2027-01-15")
        plan = lec_store.create_plan({"title": "로마서 1강", "doc_id": "", "doc_title": ""})
        with lec_store.write_tx() as conn:
            conn.execute("UPDATE lecture_plans SET scheduled_date = ? WHERE id = ?", ("2027-01-20", plan["id"]))
        meet_store.create_meeting(
            db,
            {"title": "정기 당회", "meeting_date": "2027-01-25", "meeting_type": "session"},
        )

        ics = build_unified_ical_feed(db, std_store, lec_store, meet_store)
        assert "BEGIN:VCALENDAR" in ics
        assert "[표준화 마감] 정관 개정안 수집" in ics
        assert "[강의] 로마서 1강" in ics
        assert "[회의] 정기 당회" in ics
        assert "DTSTART;VALUE=DATE:20270115" in ics

        tok1 = get_or_create_ical_token(db)
        tok2 = rotate_ical_token(db)
        assert len(tok1) >= 16 and tok1 != tok2
    finally:
        shared_pool.close_all()


def test_ai_budget_guard_and_api_routes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path))
    from server.main import create_app

    app = create_app()
    with TestClient(app) as client:
        # 1. Readiness exposes semantic_engine
        rz = client.get("/api/readyz")
        assert rz.status_code == 200
        assert rz.json()["status"] == "ready"
        assert rz.json()["semantic_engine"] in ("local_numpy_256d", "onnx")

        # 2. Unauthenticated iCal feed rejected
        assert client.get("/api/calendar/feed.ics").status_code == 401

        # 3. Login as admin
        login = client.post("/api/auth/login", json={"pin": DEFAULT_ADMIN_PIN, "label": "E2E관리자"})
        assert login.status_code == 200

        # 4. Sync bridge + token-authenticated iCal feed
        sb = client.get("/api/admin/sync-bridge")
        assert sb.status_code == 200
        feed_path = sb.json()["ical"]["feed_path"]
        anon_client = TestClient(app)
        ics_res = anon_client.get(feed_path)
        assert ics_res.status_code == 200
        assert "text/calendar" in ics_res.headers["content-type"]
        assert "BEGIN:VCALENDAR" in ics_res.text

        # 5. AI budget hard-cap enforced cleanly inside run_ai_json_task
        db = app.state.db
        save_ai_budget_config(db, monthly_token_limit=50, warn_threshold_pct=80, enforce_hard_cap=True)
        record_ai_usage(db, "gemini", "a" * 200, "b" * 200)
        allowed, reason = check_ai_budget_allowed(db, 10)
        assert not allowed and reason == "budget_exceeded"
        st = get_ai_budget_status(db)
        assert st["is_exceeded"] is True

        parsed, engine = asyncio.run(run_ai_json_task(db, "테스트 프롬프트"))
        assert parsed is None and engine == "budget_exceeded"

        # 6. PUT /api/admin/ai-budget updates limit
        upd = client.put(
            "/api/admin/ai-budget",
            json={"monthly_token_limit": 500000, "warn_threshold_pct": 85, "enforce_hard_cap": False},
        )
        assert upd.status_code == 200
        assert upd.json()["monthly_token_limit"] == 500000

        # 7. Persisted std job fallback on GET /api/jobs/{id} & GET /api/std/jobs
        app.state.std_store.upsert_job_checkpoint(
            "stdjob_api_check",
            board_id="b_1",
            job_type="std_bulk_upload",
            status="interrupted",
            progress_done=5,
            progress_total=10,
            message="중단됨",
        )
        j_one = client.get("/api/jobs/stdjob_api_check")
        assert j_one.status_code == 200 and j_one.json()["status"] == "interrupted"
        j_list = client.get("/api/std/jobs?board_id=b_1")
        assert j_list.status_code == 200
        assert any(j["id"] == "stdjob_api_check" for j in j_list.json()["jobs"])
    shared_pool.close_all()


def test_lecture_studio_pack_modular_roundtrip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path))
    import core.lecture_studio_pack as lsp

    assert len(lsp.LECTURE_STUDIO_TYPES) == 12
    assert callable(lsp.generate_lecture_studio_artifact)
    assert callable(lsp.export_lecture_devotional_docx)
    assert callable(lsp.export_lecture_workbook_docx)
    assert callable(lsp.export_lecture_qa_prep_docx)
    assert callable(lsp.export_lecture_glossary_docx)
    assert callable(lsp.export_lecture_liturgy_docx)
    shared_pool.close_all()


def test_ppt_themes_generate_distinct_structural_layouts() -> None:
    from core.ppt_architect import build_flagship_deck

    corpus = {
        "topic": "장로 임직과 당회 운영 기준",
        "docs": [{"id": "d1", "title": "교회 정관", "category": "정관", "page_count": 20}],
        "forms": [],
        "chunks": [
            {
                "doc_id": "d1",
                "doc_title": "교회 정관",
                "category": "정관",
                "page_start": i + 1,
                "heading": f"제{i + 1}조(기준)",
                "content": f"제{i + 1}조 당회 의결은 재적 과반수 출석과 3분의 2 찬성으로 확정하며 기한은 30일 이내이다.",
            }
            for i in range(6)
        ],
    }
    _, p_parchment, _, _ = build_flagship_deck(corpus, "정관", {"format_id": "sanctuary_parchment", "length": "기본값"})
    _, p_navy, _, _ = build_flagship_deck(corpus, "정관", {"format_id": "executive_navy", "length": "기본값"})
    _, p_swiss, _, _ = build_flagship_deck(corpus, "정관", {"format_id": "swiss_vermilion", "length": "기본값"})

    seq_p = [s["layout"] for s in p_parchment["slides"]]
    seq_n = [s["layout"] for s in p_navy["slides"]]
    seq_s = [s["layout"] for s in p_swiss["slides"]]

    assert seq_p != seq_n
    assert seq_n != seq_s
    assert seq_p != seq_s
    assert seq_p[1] == "pull_quote"
    assert seq_n[1] == "stat_trio"
    assert seq_s[1] == "quadrant_matrix"


def test_fork_plan_copies_disk_assets_and_rewrites_urls(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path))
    from core.lecture_media import get_plan_assets_dir

    lec_store = LectureStore(db_path=tmp_path / "church_search.db")
    try:
        src = lec_store.create_plan({"title": "원본 강의안", "doc_id": "d1", "doc_title": "교재"})
        old_id = str(src["id"])
        src_dir = get_plan_assets_dir(old_id)
        src_dir.mkdir(parents=True, exist_ok=True)
        asset_bytes = b"\x89PNG\r\n\x1a\nmock-asset"
        (src_dir / "cover.png").write_bytes(asset_bytes)

        old_url = f"/api/lecture/plans/{old_id}/assets/cover.png"
        lec_store.update_plan(
            old_id,
            {
                "visual_assets": [{"id": "a1", "title": "표지", "url": old_url}],
                "blocks": [
                    {"id": "b1", "type": "thesis", "title": "개요", "body": "본문", "image_url": old_url},
                    {"id": "b2", "type": "private_note", "title": "비공개", "body": "메모", "private": True},
                ],
                "infographic": {"illustration_url": old_url},
            },
        )

        forked = lec_store.fork_plan(old_id, owner_id="u2", owner_label="팀원B")
        assert forked is not None
        new_id = str(forked["id"])
        assert new_id != old_id
        expected_url = f"/api/lecture/plans/{new_id}/assets/cover.png"

        # Disk file copied
        dst_file = get_plan_assets_dir(new_id) / "cover.png"
        assert dst_file.exists()
        assert dst_file.read_bytes() == asset_bytes

        # All references rewritten and private note stripped
        assert forked["visual_assets"][0]["url"] == expected_url
        assert len(forked["blocks"]) == 1
        assert forked["blocks"][0]["image_url"] == expected_url
        assert forked["infographic"]["illustration_url"] == expected_url
    finally:
        shared_pool.close_all()


def test_ticket_auth_allowlist_for_studio_std_backups_notebooks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from starlette.requests import Request
    from server.auth import AuthUser, PinAuthManager

    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path))
    db = Database(db_path=tmp_path / "church_search.db")
    try:
        mgr = PinAuthManager(db)
        user = AuthUser(role="admin", label="테스트관리자", owner_id="adm_1")
        ticket = mgr.issue_file_ticket(user)

        def _req(method: str, path: str) -> Request:
            scope = {
                "type": "http",
                "method": method,
                "path": path,
                "query_string": f"ticket={ticket}".encode("ascii"),
                "headers": [],
                "client": ("127.0.0.1", 12345),
            }
            return Request(scope)

        for allowed in (
            "/api/studio/artifacts/art_1/export/pdf",
            "/api/std/submissions/sub_1/file",
            "/api/admin/backups/bk_1/download",
            "/api/notebooks/nb_1/export",
        ):
            authed = mgr.get_user_from_request(_req("GET", allowed))
            assert authed is not None and authed.owner_id == "adm_1", f"Expected ticket allowed for GET {allowed}"

        # Non-GET method and unallowlisted endpoints must be rejected
        assert mgr.get_user_from_request(_req("POST", "/api/studio/artifacts/generate")) is None
        assert mgr.get_user_from_request(_req("GET", "/api/admin/settings")) is None
        assert mgr.get_user_from_request(_req("GET", "/api/lecture/plans/p1/snapshots")) is None
    finally:
        shared_pool.close_all()
