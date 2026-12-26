from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from core.blast_radius import lint_deontic_clauses
from core.database import Database
from core.governance_seal import seal_publication, verify_publication_seal
from core.ingest import ingest_file
from core.lecture_store import LectureStore
from core.meeting_os import MeetingStore, check_meeting_quorum_and_rules, compare_documents_diff
from core.retriever import retrieve
from core.std_engine import execute_cross_action_sync
from core.std_publisher import _render_manuscript_hwpx, build_manuscript_diff_report
from core.std_store import StandardizationStore, get_std_dir
from server.main import create_app


def _login(client: TestClient, pin: str, label: str, cid: str, device_id: str = "") -> dict[str, str]:
    payload = {"pin": pin, "label": label, "client_id": cid}
    req_hdrs = {}
    if device_id:
        payload["device_id"] = device_id
        req_hdrs["X-Device-Id"] = device_id
    r = client.post("/api/auth/login", json=payload, headers=req_hdrs)
    assert r.status_code == 200, r.text
    hdrs = {"Authorization": f"Bearer {r.json()['token']}"}
    if device_id:
        hdrs["X-Device-Id"] = device_id
    return hdrs


def _offline_cli(*_args, **_kwargs):
    async def _gen():
        if False:
            yield ("", "")
        raise RuntimeError("offline test mode")

    return _gen()


def test_p0_12_lcs_diff_untruncated_article_uid_similarity_and_compare(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path / "data"))
    db_file = tmp_path / "data" / "p0_12.db"
    db = Database(db_path=db_file)
    db.ensure_default_notebook()

    # 1. Verify >60 articles are NOT truncated in build_manuscript_diff_report + article_uid & similarity matching
    prev_articles = [
        {"article_uid": f"uid_{i}", "number": f"제{i}조", "title": f"조항_{i}", "body": f"기존 본문 제{i}조 7일 이내 보고한다. 보고서 보고서."}
        for i in range(1, 71)
    ]
    curr_articles = [
        {
            "article_uid": f"uid_{i}",
            "number": f"제{i}조",
            "title": f"조항_{i}" if i != 3 else "개칭조항_3",
            "body": f"개정 본문 제{i}조 14일 이내 보고한다. 보고서.",
        }
        for i in range(1, 71)
    ]
    prev_ms = {"title": "구판", "chapters": [{"title": "제1장", "articles": prev_articles}]}
    curr_ms = {"title": "신판", "chapters": [{"title": "제1장", "articles": curr_articles}]}

    report = build_manuscript_diff_report(prev_ms, curr_ms, prev_version="v1.0", curr_version="v1.1")
    assert report["modified_count"] == 70
    assert len(report["rows"]) == 70  # NO [:60] truncation!
    row3 = next(r for r in report["rows"] if r["article_uid"] == "uid_3")
    assert row3["status"] == "개정"  # matched by article_uid despite title rename!
    assert any(seg["op"] == "delete" and "7일" in seg["text"] for seg in row3["inline_diff"])
    assert any(seg["op"] == "insert" and "14일" in seg["text"] for seg in row3["inline_diff"])

    # 2. Verify compare_documents_diff does NOT truncate >1000 chars or >120 articles
    long_body = "장문 규정 본문 테스트. " * 110 + "마지막_꼬리_조문_확인_토큰"
    old_txt = tmp_path / "old_long.txt"
    new_txt = tmp_path / "new_long.txt"
    old_lines = [f"제{i}조 제목{i}\n기존 내용 {i}번 조항." for i in range(1, 130)]
    old_lines[0] = f"제1조 제목1\n{long_body}"
    new_lines = [f"제{i}조 제목{i}\n개정 내용 {i}번 조항." for i in range(1, 130)]
    new_lines[0] = f"제1조 제목1\n{long_body} 추가_신규_꼬리"
    old_txt.write_text("\n".join(old_lines), encoding="utf-8")
    new_txt.write_text("\n".join(new_lines), encoding="utf-8")

    old_doc = ingest_file(db, "mokpo-sarang-church", old_txt, title="구정관")[0]["id"]
    new_doc = ingest_file(db, "mokpo-sarang-church", new_txt, title="신정관")[0]["id"]
    doc_diff = compare_documents_diff(db, old_doc, new_doc)
    assert len(doc_diff["rows"]) == 129  # NO [:120] truncation!
    assert "마지막_꼬리_조문_확인_토큰" in doc_diff["rows"][0]["before"]
    assert "추가_신규_꼬리" in doc_diff["rows"][0]["after"]

    # 3. Verify GET /api/std/publications/compare?left_id=&right_id=
    app = create_app(db_path=db_file)
    with TestClient(app) as client:
        adm_h = _login(client, "0000", "관리자", "adm_cmp", "dev_adm")
        store: StandardizationStore = app.state.std_store
        b = store.create_board("비교용 게시판", category="재정부")
        p1 = store.create_publication(b["id"], "v1.0", "표준안", "", "", "", {}, [], manuscript=prev_ms)
        p2 = store.create_publication(b["id"], "v1.1", "표준안", "", "", "", {}, [], manuscript=curr_ms)

        r_cmp = client.get(f"/api/std/publications/compare?left_id={p1['id']}&right_id={p2['id']}", headers=adm_h)
        assert r_cmp.status_code == 200, r_cmp.text
        cmp_data = r_cmp.json()
        assert cmp_data["diff_report"]["modified_count"] == 70
        assert len(cmp_data["diff_report"]["rows"]) == 70


def test_p0_13_quorum_ties_device_uniqueness_stale_votes_and_meeting_zero(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path / "data"))
    app = create_app(db_path=tmp_path / "data" / "p0_13.db")

    with TestClient(app) as client:
        db: Database = app.state.db
        adm_h = _login(client, "0000", "관리자", "adm_p13", "dev_admin")
        p1_h = _login(client, "1234", "목사1", "cid_p1", "dev_phone_1")
        # Same physical device_id logging in with a different client_id!
        p1_spoof_h = _login(client, "1234", "목사1부계정", "cid_p1_spoof", "dev_phone_1")
        p2_h = _login(client, "1234", "목사2", "cid_p2", "dev_phone_2")

        # Fix check_meeting_quorum_and_rules for total <= 0
        q_zero = check_meeting_quorum_and_rules(db, "당회", total_members=0, present_members=0)
        assert q_zero["status"] == "인원 미입력"
        q_zero_present = check_meeting_quorum_and_rules(db, "당회", total_members=0, present_members=5)
        assert q_zero_present["status"] == "정족수 미달"
        q_zero_cong = check_meeting_quorum_and_rules(db, "공동의회", total_members=0, present_members=5)
        assert q_zero_cong["status"] == "정족수 미달"
        q_non_quorum = check_meeting_quorum_and_rules(db, "제직회", total_members=0, present_members=5, non_quorum_roll=True)
        assert q_non_quorum["status"] == "정족수 충족"

        # Create board with quorum_target = 3
        b = client.post(
            "/api/std/boards",
            headers=adm_h,
            json={"title": "정족수/동률 검증", "category": "당회·제직회·공동의회", "quorum_target": 3},
        ).json()
        bid = b["id"]
        prop = client.post(
            f"/api/std/boards/{bid}/proposals",
            headers=adm_h,
            json={
                "cluster_title": "재정 전결 한도",
                "options": [
                    {"label": "A안", "title": "100만원", "content_md": "100만원 이하 부장 전결", "is_ai_improved": False},
                    {"label": "AI 개선안", "title": "200만원", "content_md": "200만원 이하 부장 전결", "is_ai_improved": True},
                ],
            },
        ).json()
        opt_a = prop["options"][0]["id"]
        opt_ai = prop["options"][1]["id"]

        # Request body voter_id / client_id override is IGNORED; p1 votes opt_a
        r_v1 = client.post(
            f"/api/std/proposals/{prop['id']}/vote",
            headers=p1_h,
            json={"option_id": opt_a, "voter_id": "forged_other_user", "client_id": "forged_cid"},
        )
        assert r_v1.status_code == 200
        assert r_v1.json()["proposal"]["total_votes"] == 1

        # Same physical device with different client_id session is blocked with 409!
        r_dup_dev = client.post(
            f"/api/std/proposals/{prop['id']}/vote",
            headers=p1_spoof_h,
            json={"option_id": opt_ai},
        )
        assert r_dup_dev.status_code == 409

        # Unmet quorum (1 < 3) hard-blocks BOTH /compile/draft-stream and /compile/finalize with 409!
        r_draft_409 = client.post(f"/api/std/boards/{bid}/compile/draft-stream", headers=adm_h, json={"version_label": "v1.0"})
        assert r_draft_409.status_code == 409
        r_fin_409 = client.post(
            f"/api/std/boards/{bid}/compile/finalize",
            headers=adm_h,
            json={"version_label": "v1.0", "manuscript": {"title": "초안", "chapters": []}},
        )
        assert r_fin_409.status_code == 409

        # p2 votes opt_ai -> 1:1 tie! Now check admin override_quorum still hits 409 tie block!
        assert client.post(f"/api/std/proposals/{prop['id']}/vote", headers=p2_h, json={"option_id": opt_ai}).status_code == 200

        # Non-admin override_quorum forbidden; admin override_quorum still blocked by 1:1 tie!
        r_tie_409 = client.post(
            f"/api/std/boards/{bid}/compile/draft-stream",
            headers=adm_h,
            json={"version_label": "v1.0", "override_quorum": True, "override_reason": "긴급"},
        )
        assert r_tie_409.status_code == 409
        assert "동률" in r_tie_409.json()["detail"]

        # Substantive edit of opt_a increments text_version & marks p1's vote is_stale = 1!
        r_edit_opt = client.patch(
            f"/api/std/proposal-options/{opt_a}",
            headers=adm_h,
            json={"content_md": "150만원 이하 부장 전결로 상향 조정"},
        )
        assert r_edit_opt.status_code == 200
        assert r_edit_opt.json()["option"]["text_version"] == 2
        b_detail = client.get(f"/api/std/boards/{bid}", headers=p1_h).json()
        p_state = b_detail["proposals"][0]
        assert p_state["stale_vote_count"] == 1
        assert p_state["total_votes"] == 1  # only p2's active vote remains
        assert p_state["my_vote_is_stale"] is True

        # Admin votes opt_ai (now 2 active votes) + overrides quorum -> compile succeeds + audit logged!
        assert client.post(f"/api/std/proposals/{prop['id']}/vote", headers=adm_h, json={"option_id": opt_ai}).status_code == 200
        with patch("core.std_publisher.stream_cli_with_failover", side_effect=_offline_cli):
            r_draft_ok = client.post(
                f"/api/std/boards/{bid}/compile/draft-stream",
                headers=adm_h,
                json={"version_label": "v1.0", "override_quorum": True, "override_reason": "긴급 당회"},
            )
        assert r_draft_ok.status_code == 200
        assert any(a["event_type"] == "std_quorum_override" for a in db.list_audit_logs(30))


def test_domain2_seal_chain_fork_jobs_retry_finalize_reaudit_and_hwpx_toc(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path / "data"))
    app = create_app(db_path=tmp_path / "data" / "dom2.db")

    with TestClient(app) as client:
        db: Database = app.state.db
        adm_h = _login(client, "0000", "관리자", "adm_d2", "dev_d2")

        # Seed superior law in Q&A DB so finalize re-audit catches conflict in edited manuscript!
        bylaw_txt = tmp_path / "교회정관.txt"
        bylaw_txt.write_text(
            "제10조 재산 처분\n교회 부동산 재산의 처분 및 매각은 공동의회 출석 회원 2/3 의결로 결정한다. 다만, 100만원 이하 비품은 예외로 한다.\n",
            encoding="utf-8",
        )
        ingest_file(db, "mokpo-sarang-church", bylaw_txt, title="목포사랑의교회 정관", priority=95)

        b1 = client.post("/api/std/boards", headers=adm_h, json={"title": "재산관리 규정", "category": "재단관리부"}).json()
        b2 = client.post("/api/std/boards", headers=adm_h, json={"title": "후속 관리", "category": "차량관리부"}).json()

        # Test copy preserves file_hash + multi-item revert + reanalyze clears duplicate pending memories
        r_sub = client.post(
            f"/api/std/boards/{b1['id']}/submissions",
            headers=adm_h,
            data={"title": "부동산 관리안", "notes": "차량 및 주차장 부동산 매각 절차", "use_ai": "false"},
            files={"file": ("관리안.txt", "교회 부동산 재산 매각 절차 및 차량 주차 관리안".encode("utf-8"), "text/plain")},
        )
        assert r_sub.status_code == 200
        sub_id = r_sub.json()["submission"]["id"]

        # Reanalyze twice -> should NOT duplicate pending cross_memory rows
        client.patch(f"/api/std/submissions/{sub_id}", headers=adm_h, json={"reanalyze": True, "use_ai": False})
        mems_after = app.state.std_store.list_cross_memories(board_id=b1["id"], status="pending")
        cats = [m["suggested_category"] for m in mems_after]
        assert len(cats) == len(set(cats))

        copied = execute_cross_action_sync(app.state.std_store, "copy", [sub_id], b2["id"])
        assert copied is not None and copied["file_hash"]
        mem_copy = app.state.std_store.create_cross_memory(sub_id, b1["id"], b2["id"], "차량관리부", "copy", 90, "test", "applied", copied["id"], [copied["id"]])
        execute_cross_action_sync(app.state.std_store, "revert", [], "", memory_id=mem_copy["id"])
        assert app.state.std_store.get_submission(copied["id"]) is None

        # Finalize v1.0 with edited manuscript -> re-runs run_v4_law_conflict_audit even if client sends law_audit=[]
        ms_v1 = {
            "title": "재산관리 표준 규정",
            "executive_summary": "재산 매각 절차를 정리한다.",
            "chapters": [
                {
                    "title": "제1장 총칙",
                    "articles": [
                        {
                            "number": "제1조",
                            "title": "재산 처분",
                            "body": "교회 부동산 재산 처분과 매각은 부서장 단독 과반수 결정으로 처리한다.",
                        }
                    ],
                }
            ],
            "standard_forms": [{"title": "재산 처분 신청서", "fields": ["성명", "부서", "사유"]}],
            "checklists": [{"title": "점검표", "items": ["정관 확인"]}],
        }
        r_f1 = client.post(
            f"/api/std/boards/{b1['id']}/compile/finalize",
            headers=adm_h,
            json={"version_label": "v1.0", "manuscript": ms_v1, "law_audit": []},
        )
        assert r_f1.status_code == 200, r_f1.text
        pub1 = r_f1.json()["publication"]
        assert pub1["seal_sha256"]
        assert len(pub1["law_audit"]) >= 1
        assert any("충돌" in a["status"] or "보완" in a["status"] for a in pub1["law_audit"])

        # HWPX TOC parity check
        with zipfile.ZipFile(pub1["hwpx_path"], "r") as zf:
            sec0 = zf.read("Contents/section0.xml").decode("utf-8")
            assert "목 차 (Table of Contents)" in sec0

        # Seal verification + anonymous snapshot check (no voter_id leaked!)
        r_seal1 = client.get(f"/api/std/publications/{pub1['id']}/seal", headers=adm_h).json()
        assert r_seal1["valid"] is True
        assert r_seal1["currency_status"] == "current"
        assert "voter_id" not in json.dumps(r_seal1["verification_manifest"])

        # Fork v1.0 -> v1.1 (with NO request body, matching frontend/src/api.ts) and finalize -> chained prev_seal_sha256 + pub1 becomes superseded!
        r_fork = client.post(f"/api/std/publications/{pub1['id']}/fork", headers=adm_h)
        assert r_fork.status_code == 200, r_fork.text
        fork_data = r_fork.json()
        assert fork_data["version_label"] == "v1.1"
        fork_data["manuscript"]["chapters"][0]["articles"][0]["body"] = "교회 부동산 재산 처분은 공동의회 2/3 의결을 따른다."
        r_f2 = client.post(
            f"/api/std/boards/{b1['id']}/compile/finalize",
            headers=adm_h,
            json={"version_label": "v1.1", "manuscript": fork_data["manuscript"], "law_audit": []},
        )
        assert r_f2.status_code == 200
        pub2 = r_f2.json()["publication"]
        assert pub2["prev_seal_sha256"] == pub1["seal_sha256"]

        v1_after = client.post(f"/api/std/publications/{pub1['id']}/verify-seal", headers=adm_h).json()
        v2_after = client.post(f"/api/std/publications/{pub2['id']}/verify-seal", headers=adm_h).json()
        assert v1_after["valid"] is True and v1_after["currency_status"] == "superseded"
        assert v2_after["valid"] is True and v2_after["currency_status"] == "current"
        assert v2_after["chain_depth"] == 2

        # Tampering detection: alter manuscript_json directly in SQLite -> verify_publication_seal must return valid=False!
        with app.state.std_store.write_tx() as conn:
            conn.execute(
                "UPDATE std_publications SET manuscript_json = ? WHERE id = ?",
                (json.dumps({"title": "변조됨", "chapters": []}), pub2["id"]),
            )
        tampered = verify_publication_seal(app.state.std_store, pub2["id"])
        assert tampered["valid"] is False and tampered["tampered_reasons"]

        # SQLite std_jobs + retry-failed test
        store: StandardizationStore = app.state.std_store
        staging_file = get_std_dir() / "job_staging" / "stdjob_retry1" / "recovered.txt"
        staging_file.parent.mkdir(parents=True, exist_ok=True)
        staging_file.write_text("재시도로 복구된 표준화 행정 문서입니다.", encoding="utf-8")
        store.create_job("stdjob_retry1", b1["id"], kind="bulk_upload", total_count=1)
        item_ids = store.add_job_items("stdjob_retry1", [{"file_name": "recovered.txt", "temp_path": str(staging_file), "status": "failed", "error_msg": "transient"}])
        assert item_ids
        r_retry = client.post("/api/std/jobs/stdjob_retry1/retry-failed", headers=adm_h)
        assert r_retry.status_code == 200, r_retry.text
        assert r_retry.json()["succeeded"] == 1
        assert r_retry.json()["job"]["status"] == "done"


def test_flagship1_blast_radius_radar_privacy_and_deontic_linter(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path / "data"))
    app = create_app(db_path=tmp_path / "data" / "flag1.db")

    with TestClient(app) as client:
        db: Database = app.state.db
        adm_h = _login(client, "0000", "관리자", "adm_f1", "dev_adm1")
        usr_h = _login(client, "1234", "일반교역자", "usr_f1", "dev_usr1")

        # Seed constitution (Art. 15) + dependent handbook referencing 제15조 + form + private group board + lecture plan
        const_txt = tmp_path / "정관.txt"
        const_txt.write_text(
            "제15조 재산 처분 및 지출 승인\n"
            "부동산 재산 처분과 500만원 이상 지출은 당회 의결과 공동의회 2/3 승인을 받아야 하며 7일 전에 공고한다. "
            "다만, 긴급 재난 구호 지출은 당회장 선결 후 보고한다.\n",
            encoding="utf-8",
        )
        const_doc = ingest_file(db, "mokpo-sarang-church", const_txt, title="교회 정관", priority=95)[0]["id"]

        guide_txt = tmp_path / "행정부지침.txt"
        guide_txt.write_text(
            "제3조 지출 보고\n"
            "행정부는 교회 정관 제15조에 따라 재산 처분 및 고액 지출 공고 절차를 따른다.\n",
            encoding="utf-8",
        )
        ingest_file(db, "mokpo-sarang-church", guide_txt, title="행정부 실무지침", priority=60)
        db.upsert_document_forms(
            const_doc,
            "mokpo-sarang-church",
            [{"id": "frm_br1", "title": "재산 처분 신청서", "category": "서식", "page_start": 1, "page_end": 1, "sample_text": "제15조 재산 처분 승인 신청"}],
        )

        # Private group with private board & lecture plan (outsider usr_f1 is NOT a member)
        grp = db.create_group("당회비밀위원회", "비공개", "adm_f1", "관리자")
        app.state.std_store.create_board("비밀 재산 처분 TFT", category="재정부", description="제15조 재산 처분 지출 승인 검토", group_id=grp["id"])
        lstore: LectureStore = app.state.lecture_store
        lstore.create_plan(
            {
                "title": "제직 세미나: 재산 처분과 제15조",
                "doc_id": const_doc,
                "group_id": grp["id"],
                "owner_id": "adm_f1",
                "is_shared": False,
                "blocks": [{"type": "thesis", "text": "재산 처분 규정 해설", "citations": [{"doc_id": const_doc, "page": 1}]}],
            }
        )

        # Edited clause triggers downward delegation (총무 < 공동의회), numeric conflict (3일 vs 7일), quorum conflict (과반수 vs 2/3), missing proviso
        edited_clauses = [
            {
                "number": "제15조",
                "title": "재산 처분 및 지출 승인 개정안",
                "body": "부동산 재산 처분과 500만원 이상 지출은 총무 과반수 승인으로 3일 전에 공고하여 처리한다.",
            }
        ]

        # Non-member runs blast radius -> sees confirmed_refs, forms, warnings, and MASKED group board/lecture!
        r_usr = client.post(
            "/api/std/blast-radius",
            headers=usr_h,
            json={"doc_id": const_doc, "edited_clauses": edited_clauses},
        )
        assert r_usr.status_code == 200, r_usr.text
        rep = r_usr.json()
        assert len(rep["confirmed_refs"]) >= 1
        assert any(f["id"] == "frm_br1" for f in rep["impacted_forms"])
        assert any(b["masked"] is True and b["title"] == "비공개 그룹 표준화 과제" for b in rep["impacted_boards"])
        assert all("비밀 재산 처분 TFT" not in b["title"] for b in rep["impacted_boards"])
        assert any(l["masked"] is True and l["title"] == "비공개 그룹 강의안" for l in rep["impacted_lectures"])
        kinds = {w["kind"] for w in rep["deontic_warnings"]}
        assert {"downward_delegation", "numeric_conflict", "quorum_conflict", "missing_proviso"}.issubset(kinds)

        # Direct unit check of lint_deontic_clauses
        direct_w = lint_deontic_clauses(
            edited_clauses,
            [{"doc_title": "교회 정관", "page_start": 1, "content": const_txt.read_text(encoding="utf-8")}],
        )
        assert len(direct_w) >= 3


def test_flagship2_living_resolution_ledger_visibility_sunset_and_supersede(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path / "data"))
    app = create_app(db_path=tmp_path / "data" / "flag2.db")

    with TestClient(app) as client:
        db: Database = app.state.db
        adm_h = _login(client, "0000", "당회서기", "adm_f2", "dev_adm2")
        mem_h = _login(client, "1234", "교역자", "mem_f2", "dev_mem2")

        # 1. Public meeting 1 (with past sunset_date to verify auto-expiry!)
        m1 = client.post(
            "/api/admin-os/meetings",
            headers=adm_h,
            json={
                "meeting_type": "당회",
                "title": "2025년 주차장 이용 특별결의",
                "meeting_date": "2025-01-10",
                "total_members": 10,
                "present_members": 8,
                "resolution_visibility": "public",
                "agenda": [
                    {
                        "title": "제12조 주차장 외부차량 통제",
                        "result": "가결",
                        "resolution": "제12조 규정에 따라 주일 주차장 이용은 교인 등록 차량에 한하여 3시간 무료로 한다.",
                        "sunset_date": "2025-12-31",
                    }
                ],
            },
        ).json()["meeting"]
        r_pub1 = client.post(f"/api/admin-os/meetings/{m1['id']}/publish-qa", headers=adm_h)
        assert r_pub1.status_code == 200
        res1_id = r_pub1.json()["ledger_entries"][0]["id"]

        # 2. Admin-only meeting (discipline/personnel) -> NEVER indexed into public Q&A or visible to member!
        m_priv = client.post(
            "/api/admin-os/meetings",
            headers=adm_h,
            json={
                "meeting_type": "당회",
                "title": "교역자 인사·치리 비공개 당회",
                "meeting_date": "2026-06-01",
                "total_members": 10,
                "present_members": 9,
                "resolution_visibility": "admin_only",
                "agenda": [
                    {
                        "title": "홍길동 시무정지 인사조치",
                        "result": "가결",
                        "resolution": "비공개 시무정지 3개월 비밀의결TOKEN_999",
                    }
                ],
            },
        ).json()["meeting"]
        r_pub_priv = client.post(f"/api/admin-os/meetings/{m_priv['id']}/publish-qa", headers=adm_h)
        assert r_pub_priv.status_code == 200
        assert r_pub_priv.json()["visibility"] == "admin_only"
        assert r_pub_priv.json()["doc_id"] == ""

        # Confirm Q&A retrieval CANNOT find admin_only secret token
        ret_priv = retrieve(db, "mokpo-sarang-church", "비밀의결TOKEN_999", top_k=5)
        assert not any("비밀의결TOKEN_999" in c["content"] for c in ret_priv.chunks)

        # Member ledger hides admin_only, shows expired status on sunset resolution; admin sees admin_only!
        mem_ledger = client.get("/api/admin-os/resolutions/ledger", headers=mem_h).json()["resolutions"]
        adm_ledger = client.get("/api/admin-os/resolutions/ledger", headers=adm_h).json()["resolutions"]
        assert not any("비밀의결TOKEN_999" in r["summary"] for r in mem_ledger)
        assert any("비밀의결TOKEN_999" in r["summary"] for r in adm_ledger)
        res1_row = next(r for r in mem_ledger if r["id"] == res1_id)
        assert res1_row["status"] == "expired"

        # 3. Subsequent meeting 2 with active resolution -> supersede candidate detection + 1-click supersede!
        m2 = client.post(
            "/api/admin-os/meetings",
            headers=adm_h,
            json={
                "meeting_type": "당회",
                "title": "2026년 제12조 주차장 규정 개정",
                "meeting_date": "2026-12-01",
                "total_members": 10,
                "present_members": 8,
                "resolution_visibility": "public",
                "agenda": [
                    {
                        "title": "제12조 주차장 무료시간 연장 결의",
                        "result": "가결",
                        "resolution": "제12조 규정에 따라 주일 주차장 이용 무료 시간을 4시간으로 확대한다.",
                    }
                ],
            },
        ).json()["meeting"]
        r_pub2 = client.post(f"/api/admin-os/meetings/{m2['id']}/publish-qa", headers=adm_h)
        assert r_pub2.status_code == 200
        res2_id = r_pub2.json()["ledger_entries"][0]["id"]

        # Link supersede: res1 -> res2
        r_sup = client.post(
            f"/api/admin-os/resolutions/{res1_id}/supersede",
            headers=adm_h,
            json={"superseded_by_id": res2_id, "reason": "2026년 개정 결의로 대체"},
        )
        assert r_sup.status_code == 200
        assert r_sup.json()["superseded"]["status"] == "superseded"
        assert r_sup.json()["superseded"]["superseded_by_id"] == res2_id
        assert r_sup.json()["superseding"]["supersedes_id"] == res1_id
