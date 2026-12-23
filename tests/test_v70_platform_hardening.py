from __future__ import annotations

import asyncio
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.database import Database
from core.ingest import ingest_file
from core.lecture_store import LectureStore
from core.meeting_os import check_meeting_quorum_and_rules, publish_meeting_to_qa, MeetingStore
from core.std_engine import execute_cross_action_sync, generate_voting_proposals_for_board
from core.std_store import StandardizationStore
from server.auth import _hash_secret
from server.logging_config import configure_logging
from server.main import create_app


def test_meeting_os_rbac_quorum_and_republish_dedup(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path / "data"))
    db_path = tmp_path / "data" / "test_meeting_v70.db"
    app = create_app(db_path=db_path)

    with TestClient(app) as client:
        a_hdr = {"Authorization": f"Bearer {client.post('/api/auth/login', json={'pin': '0000', 'label': '담임목사', 'client_id': 'admin_m'}).json()['token']}"}
        b_hdr = {"Authorization": f"Bearer {client.post('/api/auth/login', json={'pin': '1234', 'label': '팀원B', 'client_id': 'member_m'}).json()['token']}"}

        # Admin creates meeting
        r_m = client.post(
            "/api/admin-os/meetings",
            json={"meeting_type": "당회", "title": "12월 정기 당회", "total_members": 10, "present_members": 6, "proxy_members": 2},
            headers=a_hdr,
        )
        assert r_m.status_code == 200
        mid = r_m.json()["meeting"]["id"]

        # Member B cannot edit/delete/publish admin's meeting
        assert client.patch(f"/api/admin-os/meetings/{mid}", json={"title": "변조"}, headers=b_hdr).status_code == 403
        assert client.delete(f"/api/admin-os/meetings/{mid}", headers=b_hdr).status_code == 403
        assert client.post(f"/api/admin-os/meetings/{mid}/publish-qa", headers=b_hdr).status_code == 403

        # Admin publishes twice -> must UPDATE existing doc instead of duplicating
        p1 = client.post(f"/api/admin-os/meetings/{mid}/publish-qa", headers=a_hdr)
        p2 = client.post(f"/api/admin-os/meetings/{mid}/publish-qa", headers=a_hdr)
        assert p1.status_code == 200 and p2.status_code == 200
        assert p1.json()["doc_id"] == p2.json()["doc_id"]
        assert len(app.state.db.list_documents("mokpo-sarang-church")) == 1

    # Quorum logic: 당회 excludes proxy votes; 부서회의 enforces majority of total_members
    q_session = check_meeting_quorum_and_rules(app.state.db, "당회", total_members=10, present_members=5, proxy_members=2)
    assert q_session["effective_present"] == 5
    assert q_session["status"] == "정족수 미달"

    q_dept_fail = check_meeting_quorum_and_rules(app.state.db, "부서회의", total_members=10, present_members=4, proxy_members=0)
    assert q_dept_fail["status"] == "정족수 미달"
    q_dept_ok = check_meeting_quorum_and_rules(app.state.db, "부서회의", total_members=10, present_members=6, proxy_members=0)
    assert q_dept_ok["status"] == "정족수 충족"


def test_scoped_tickets_recovery_guard_cli_redaction_and_ssrf_block(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path / "data"))
    db_path = tmp_path / "data" / "test_sec_v70.db"
    app = create_app(db_path=db_path)

    with TestClient(app) as client:
        a_login = client.post("/api/auth/login", json={"pin": "0000", "label": "관리자", "client_id": "adm_v70"}).json()
        b_login = client.post("/api/auth/login", json={"pin": "1234", "label": "멤버", "client_id": "mem_v70"}).json()
        a_hdr = {"Authorization": f"Bearer {a_login['token']}"}
        b_hdr = {"Authorization": f"Bearer {b_login['token']}"}

        # Issue short-lived file ticket, then clear cookies so ticket-only auth is tested strictly
        ticket = client.post("/api/auth/ticket", headers=a_hdr).json()["ticket"]
        client.cookies.clear()
        # Ticket MUST be blocked on sensitive JSON/admin routes
        assert client.get(f"/api/admin/audit-logs?ticket={ticket}").status_code == 401
        assert client.get(f"/api/groups?ticket={ticket}").status_code == 401

        # Member /api/admin/cli must redact is_default_pin, binary_path, api_base_url, masked_key
        cli_mem = client.get("/api/admin/cli", headers=b_hdr).json()
        assert cli_mem["is_default_pin"] is False
        assert cli_mem["api_base_url"] == ""
        assert all("binary_path" not in p for p in cli_mem["providers"])
        assert all("masked_key" not in a for a in cli_mem["api_providers"])

        # Custom override_base_url without explicit api_key must be rejected
        r_exfil = client.post(
            "/api/admin/ai/test",
            json={"mode": "api", "provider": "openai", "base_url": "https://evil.example.com/v1"},
            headers=a_hdr,
        )
        assert r_exfil.status_code == 400

        # Non-admin custom catalog URL SSRF check -> 403
        assert client.get("/api/packs/remote-catalog?url=http://127.0.0.1:9999/cat.json", headers=b_hdr).status_code == 403

        # Recovery code: member session cannot claim an admin identity
        app.state.db.set_member_recovery_hash("adm_v70", _hash_secret("ADMIN-REC-1234", "saltsalt"))
        r_claim = client.post("/api/auth/claim-recovery", json={"code": "ADMIN-REC-1234"}, headers=b_hdr)
        assert r_claim.status_code == 403


def test_zip_bomb_entry_count_limit(tmp_path: Path):
    db_path = tmp_path / "zip_guard.db"
    db = Database(db_path=db_path)
    db.ensure_default_notebook()

    bad_zip = tmp_path / "too_many.zip"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        for i in range(105):
            zf.writestr(f"doc_{i}.txt", f"content {i}")

    with pytest.raises(ValueError, match="제한"):
        ingest_file(db=db, notebook_id="mokpo-sarang-church", source_path=bad_zip)


def test_indexes_group_unlink_std_multi_move_and_per_sub_anonymity(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path / "data"))
    db_path = tmp_path / "data" / "test_v70_db.db"
    db = Database(db_path=db_path)
    db.ensure_default_notebook()
    std_store = StandardizationStore(db_path=db_path)
    lec_store = LectureStore(db_path=db_path)

    # Composite indexes exist
    with db.connect() as conn:
        idx_names = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()}
    for needed in (
        "idx_chunks_nb_doc_parent",
        "idx_docs_nb_folder_status",
        "idx_forms_doc",
        "idx_sessions_nb_updated",
        "idx_std_sub_board_owner",
        "idx_std_votes_proposal",
        "idx_std_comments_board",
    ):
        assert needed in idx_names, f"Missing index: {needed}"

    # Group deletion unlinks lecture_courses and lecture_plans
    grp = db.create_group("테스트부서", "", "adm", "관리자")
    c = lec_store.create_course({"title": "코스", "doc_id": "d1", "doc_title": "교재", "group_id": grp["id"]})
    p = lec_store.create_plan({"title": "강의", "doc_id": "d1", "doc_title": "교재", "group_id": grp["id"]})
    db.delete_group(grp["id"])
    assert lec_store.get_course(c["id"])["group_id"] == ""
    assert lec_store.get_plan(p["id"])["group_id"] == ""

    # std_engine move moves ALL submissions & anonymity hides individual author_label
    b1 = std_store.create_board(title="소스 보드", category="예배", description="", created_by="관리자", submission_anonymous=False)
    b2 = std_store.create_board(title="타겟 보드", category="예배", description="", created_by="관리자", submission_anonymous=False)
    s1 = std_store.create_submission(board_id=b1["id"], title="제안1", notes="예배 규정안 1", author_label="실명홍길동", owner_id="u1", is_anonymous=True, extracted_text="예배 절차 개선안 첫 번째 내용입니다.", ai_cluster_key="예배")
    s2 = std_store.create_submission(board_id=b1["id"], title="제안2", notes="예배 규정안 2", author_label="공개김철수", owner_id="u2", is_anonymous=False, extracted_text="예배 절차 개선안 두 번째 내용입니다.", ai_cluster_key="예배")

    props = asyncio.run(generate_voting_proposals_for_board(db, std_store, b1, use_ai=False))
    assert len(props) >= 1
    prop_text = str(props)
    assert "실명홍길동" not in prop_text
    assert "익명 교역자" in prop_text
    assert "공개김철수" in prop_text

    execute_cross_action_sync(std_store, action="move", submission_ids=[s1["id"], s2["id"]], target_board_id=b2["id"])
    assert std_store.get_submission(s1["id"])["board_id"] == b2["id"]
    assert std_store.get_submission(s2["id"])["board_id"] == b2["id"]

    # Rotating log configuration works cleanly
    lg = configure_logging()
    lg.info("v70 test log line")
