"""Stage 2 Black-Box End-to-End Acceptance & Frontend-Backend Route Parity Suite (v12.0)."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

import core.config as cfg
from core.config import DEFAULT_NOTEBOOK_ID, get_twin_vault_dir
from core.database import Database, append_sync_log, bump_corpus_seq
from core.db_pool import shared_pool
from core.ingest import ingest_file
from core.std_publisher import build_manuscript_diff_report
from server.main import create_app


def _reset_env(monkeypatch, data_dir: Path) -> None:
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(data_dir))
    cfg._CACHED_DATA_DIR = None
    cfg._CACHED_OVERRIDE = None


def _login(
    client: TestClient,
    pin: str,
    label: str,
    client_id: str,
    device_id: str = "",
) -> dict[str, str]:
    payload: dict[str, str] = {"pin": pin, "label": label, "client_id": client_id}
    req_hdrs: dict[str, str] = {}
    if device_id:
        payload["device_id"] = device_id
        req_hdrs["X-Device-Id"] = device_id
    r = client.post("/api/auth/login", json=payload, headers=req_hdrs)
    assert r.status_code == 200, r.text
    hdrs = {"Authorization": f"Bearer {r.json()['token']}"}
    if device_id:
        hdrs["X-Device-Id"] = device_id
    return hdrs


def _seed_e2e_corpus(db: Database, tmp_path: Path) -> tuple[str, str]:
    txt1 = tmp_path / "정관_e2e.txt"
    txt1.write_text(
        "제1조 (명칭) 본 교회는 목포사랑의교회라 한다.\n"
        "제10조 (재산 처분) 교회 부동산 재산의 처분은 공동의회 출석 회원 2/3 결의로 한다. "
        "다만, 100만원 이하 소모품은 예외로 한다. 요 3:16 말씀을 따른다.\n",
        encoding="utf-8",
    )
    res1 = ingest_file(db, DEFAULT_NOTEBOOK_ID, txt1, title="목포사랑의교회 정관", category="개교회 정관", priority=90)
    doc_polity = str(res1[0]["id"])

    # Attach OCR bboxes in WinRT format ([{"text": ..., "bbox": [x, y, w, h]}]) and page_offset
    with db.write_tx() as conn:
        conn.execute("UPDATE documents SET page_offset = 2 WHERE id = ?", (doc_polity,))
        conn.execute(
            "UPDATE pages SET is_ocr = 1, ocr_bboxes_json = ? WHERE doc_id = ? AND page_no = 1",
            (json.dumps([{"text": "재산 처분", "bbox": [0.1, 0.2, 0.4, 0.05]}], ensure_ascii=False), doc_polity),
        )

    txt2 = tmp_path / "시행세칙_e2e.txt"
    txt2.write_text(
        "제2조 (위임전결) 목포사랑의교회 정관 제10조에 따라 재산 처분 신청은 재정부 심의를 거친다.\n"
        "제3조 (신청서) 재산처분신청서 서식을 제출한다.\n",
        encoding="utf-8",
    )
    res2 = ingest_file(db, DEFAULT_NOTEBOOK_ID, txt2, title="시행세칙", category="시행세칙", priority=70)
    doc_bylaw = str(res2[0]["id"])
    return doc_polity, doc_bylaw


# ── 1. Library, KeyCite/Bbox, Twin-Vault, Triple-Context Graph, Annotations, Versions ──
def test_v12_e2e_library_keycite_twin_vault_graph_annotations_versions(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "data"
    _reset_env(monkeypatch, data_dir)
    app = create_app(db_path=tmp_path / "e2e.db")

    try:
        with TestClient(app) as client:
            db: Database = app.state.db
            adm_h = _login(client, "0000", "관리자", "e2e_adm_1", "dev_e2e_adm_1")
            doc_polity, doc_bylaw = _seed_e2e_corpus(db, tmp_path)

            # KeyCite + bbox page endpoints (/page/{no} and /page/{no}/text)
            r_page = client.get(f"/api/documents/{doc_polity}/page/1", headers=adm_h)
            assert r_page.status_code == 200, r_page.text
            pj = r_page.json()
            assert pj["doc_id"] == doc_polity
            assert pj["page_offset"] == 2
            assert len(pj["bboxes"]) == 1
            assert isinstance(pj["keycite"], dict)
            assert pj["keycite"].get("status")

            r_page_txt = client.get(f"/api/documents/{doc_polity}/page/1/text", headers=adm_h)
            assert r_page_txt.status_code == 200
            assert r_page_txt.json()["bboxes"] == pj["bboxes"]

            # Twin-Vault export -> external edit -> re-sync -> document version history
            r_tv1 = client.post("/api/library/twin-vault/sync", headers=adm_h, json={"notebook_id": DEFAULT_NOTEBOOK_ID})
            assert r_tv1.status_code == 200, r_tv1.text
            assert r_tv1.json()["ok"] is True
            assert r_tv1.json()["exported_docs"] >= 2

            vault_dir = get_twin_vault_dir(DEFAULT_NOTEBOOK_ID)
            md_files = sorted(vault_dir.glob(f"{doc_bylaw}_*.md"))
            assert len(md_files) == 1
            md_files[0].write_text(
                md_files[0].read_text(encoding="utf-8") + "\n\n제4조 (부칙) 개정 즉시 시행한다.\n",
                encoding="utf-8",
            )
            r_tv2 = client.post("/api/library/twin-vault/sync", headers=adm_h, json={"notebook_id": DEFAULT_NOTEBOOK_ID})
            assert r_tv2.status_code == 200
            assert r_tv2.json()["updated_docs"] == 1

            r_vers = client.get(f"/api/documents/{doc_bylaw}/versions", headers=adm_h)
            assert r_vers.status_code == 200
            assert len(r_vers.json()["versions"]) >= 1

            # Triple-Context Graph
            r_graph = client.get(f"/api/library/graph?notebook_id={DEFAULT_NOTEBOOK_ID}", headers=adm_h)
            assert r_graph.status_code == 200
            gj = r_graph.json()
            assert len(gj["nodes"]) >= 2
            assert isinstance(gj["edges"], list)

            # Annotations CRUD (backend contract)
            r_ann_post = client.post(
                f"/api/documents/{doc_polity}/annotations",
                headers=adm_h,
                json={
                    "page_no": 1,
                    "quote_selector": "출석 회원 2/3 결의",
                    "bbox": [0.1, 0.2, 0.3, 0.04],
                    "color": "brass",
                    "note": "공동의회 특별정족수 확인",
                },
            )
            assert r_ann_post.status_code == 200, r_ann_post.text
            ann_id = r_ann_post.json()["annotation"]["id"]

            r_ann_list = client.get(f"/api/documents/{doc_polity}/annotations", headers=adm_h)
            assert r_ann_list.status_code == 200
            listed = r_ann_list.json()
            assert any(a["id"] == ann_id for a in (listed if isinstance(listed, list) else listed.get("annotations", [])))

            r_ann_del = client.delete(f"/api/documents/{doc_polity}/annotations/{ann_id}", headers=adm_h)
            assert r_ann_del.status_code == 200
            assert r_ann_del.json()["ok"] is True
    finally:
        shared_pool.close_all()


# ── 2. Standardization Flagships, Job Retry & Resolution Ledger ─────────────────
def test_v12_e2e_governance_blast_radius_seal_compare_fork_job_retry_ledger(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "data"
    _reset_env(monkeypatch, data_dir)
    app = create_app(db_path=tmp_path / "e2e.db")

    try:
        with TestClient(app) as client:
            db: Database = app.state.db
            adm_h = _login(client, "0000", "관리자", "e2e_adm_2", "dev_e2e_adm_2")
            mem_h = _login(client, "1234", "성도", "e2e_mem_2", "dev_e2e_mem_2")
            doc_polity, _ = _seed_e2e_corpus(db, tmp_path)

            # Create board + submissions
            b = client.post(
                "/api/std/boards",
                headers=adm_h,
                json={"title": "E2E 정관 개정", "category": "재정부"},
            ).json()
            bid = b["id"]
            client.post(
                f"/api/std/boards/{bid}/submissions",
                headers=adm_h,
                data={"title": "재산 처분 개정안", "notes": "정관 제10조 개정", "use_ai": "false"},
                files={"file": ("안건.txt", "목포사랑의교회 정관 제10조 개정 시안".encode("utf-8"), "text/plain")},
            )

            # Blast-Radius Radar
            r_br = client.post(
                "/api/std/blast-radius",
                headers=adm_h,
                json={"doc_id": doc_polity, "board_id": bid},
            )
            assert r_br.status_code == 200, r_br.text
            brj = r_br.json()
            assert brj["ok"] is True
            assert "confirmed_refs" in brj and "deontic_warnings" in brj and "impacted_boards" in brj

            # Finalize two publications (v1.0 & v1.1)
            ms1 = {
                "title": "개정 규정집",
                "chapters": [{"title": "총칙", "articles": [{"article_uid": "u1", "number": "제1조", "title": "목적", "body": "초판 본문"}]}],
            }
            ms2 = {
                "title": "개정 규정집",
                "chapters": [{"title": "총칙", "articles": [{"article_uid": "u1", "number": "제1조", "title": "목적", "body": "수정된 본문"}]}],
            }
            pub1 = client.post(
                f"/api/std/boards/{bid}/compile/finalize",
                headers=adm_h,
                json={"version_label": "v1.0", "manuscript": ms1, "law_audit": [], "vote_summary": []},
            ).json()["publication"]
            pub2 = client.post(
                f"/api/std/boards/{bid}/compile/finalize",
                headers=adm_h,
                json={"version_label": "v1.1", "manuscript": ms2, "law_audit": [], "vote_summary": []},
            ).json()["publication"]

            # Seal / Verify-Seal / Compare / Fork
            r_seal = client.post(f"/api/std/publications/{pub1['id']}/seal", headers=adm_h, json={"meeting_id": ""})
            assert r_seal.status_code == 200 and r_seal.json()["valid"] is True
            r_get_seal = client.get(f"/api/std/publications/{pub1['id']}/seal", headers=adm_h)
            assert r_get_seal.status_code == 200 and r_get_seal.json()["seal_sha256"]

            r_seal2 = client.post(f"/api/std/publications/{pub2['id']}/seal", headers=adm_h, json={"meeting_id": ""})
            assert r_seal2.status_code == 200 and r_seal2.json()["valid"] is True
            assert r_seal2.json()["prev_seal_sha256"] == r_seal.json()["seal_sha256"]
            r_ver_seal = client.post(f"/api/std/publications/{pub2['id']}/verify-seal", headers=adm_h)
            assert r_ver_seal.status_code == 200 and r_ver_seal.json()["valid"] is True

            r_cmp = client.get(
                f"/api/std/publications/compare?left_id={pub1['id']}&right_id={pub2['id']}",
                headers=adm_h,
            )
            assert r_cmp.status_code == 200
            assert r_cmp.json()["diff_report"]["modified_count"] == 1

            r_fork = client.post(
                f"/api/std/publications/{pub2['id']}/fork",
                headers=adm_h,
                json={},
            )
            assert r_fork.status_code == 200
            assert r_fork.json()["version_label"] == "v1.2"

            # Job retry-failed (seeded failed SQLite job item with temp file)
            retry_src = tmp_path / "retry_doc.txt"
            retry_src.write_text("재시도 성공 본문입니다.", encoding="utf-8")
            job = app.state.std_store.create_job("job_e2e_retry_1", bid, kind="bulk_submit", total_count=1, meta={"notes": "재시도"})
            app.state.std_store.add_job_items(
                job["id"],
                [{"file_name": "retry_doc.txt", "temp_path": str(retry_src), "status": "failed", "error_msg": "일시 오류"}],
            )
            r_retry = client.post(f"/api/std/jobs/{job['id']}/retry-failed", headers=adm_h)
            assert r_retry.status_code == 200, r_retry.text
            assert r_retry.json()["succeeded"] == 1

            # Resolution Ledger & Supersede (public vs admin_only isolation)
            m_pub = client.post(
                "/api/admin-os/meetings",
                headers=adm_h,
                json={
                    "meeting_type": "당회",
                    "title": "제1차 당회",
                    "meeting_date": "2026-01-10",
                    "agenda": [{"title": "예산 결의", "result": "가결", "summary": "통과", "resolution": "예산 확정"}],
                },
            ).json()["meeting"]
            m_priv = client.post(
                "/api/admin-os/meetings",
                headers=adm_h,
                json={
                    "meeting_type": "당회",
                    "title": "인사 비공개 당회",
                    "meeting_date": "2026-01-15",
                    "visibility": "admin_only",
                    "agenda": [{"title": "비공개 인사", "result": "가결", "summary": "대외비", "resolution": "비밀 인사 안건"}],
                },
            ).json()["meeting"]
            assert client.post(f"/api/admin-os/meetings/{m_pub['id']}/publish-qa", headers=adm_h).status_code == 200
            assert client.post(f"/api/admin-os/meetings/{m_priv['id']}/publish-qa", headers=adm_h).status_code == 200

            r_led_mem = client.get("/api/admin-os/resolutions/ledger", headers=mem_h)
            assert r_led_mem.status_code == 200
            assert all("비밀 인사" not in x["title"] for x in r_led_mem.json()["resolutions"])

            r_led_adm = client.get("/api/admin-os/resolutions/ledger", headers=adm_h)
            res_list = r_led_adm.json()["resolutions"]
            assert len(res_list) >= 2
            old_res_id = next(x["id"] for x in res_list if x["meeting_id"] == m_pub["id"])
            new_res_id = next(x["id"] for x in res_list if x["meeting_id"] == m_priv["id"])
            r_sup = client.post(
                f"/api/admin-os/resolutions/{old_res_id}/supersede",
                headers=adm_h,
                json={"superseded_by_id": new_res_id, "reason": "후속 결의"},
            )
            assert r_sup.status_code == 200
            assert r_sup.json()["ok"] is True
    finally:
        shared_pool.close_all()


# ── 3. Lecture Tri-Pillar Graph, Policy-to-Pulpit Transpiler & Lectern State ────
def test_v12_e2e_lecture_tri_pillar_transpiler_and_lectern_state(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "data"
    _reset_env(monkeypatch, data_dir)
    app = create_app(db_path=tmp_path / "e2e.db")

    try:
        with TestClient(app) as client:
            db: Database = app.state.db
            adm_h = _login(client, "0000", "관리자", "e2e_adm_3", "dev_e2e_adm_3")
            doc_polity, _ = _seed_e2e_corpus(db, tmp_path)

            # Tri-Pillar Graph
            r_tp = client.get(f"/api/lecture/tri-pillar-graph?ref=요%203:16&doc_id={doc_polity}", headers=adm_h)
            assert r_tp.status_code == 200, r_tp.text
            tpj = r_tp.json()
            assert tpj["ok"] is True
            assert "nodes" in tpj and "edges" in tpj and "hymns" in tpj

            # Policy-to-Pulpit Transpiler from compiled publication
            b = client.post("/api/std/boards", headers=adm_h, json={"title": "직분자 훈련 규정", "category": "교육부"}).json()
            pub = client.post(
                f"/api/std/boards/{b['id']}/compile/finalize",
                headers=adm_h,
                json={
                    "version_label": "v1.0",
                    "manuscript": {
                        "title": "직분자 훈련 수칙",
                        "chapters": [
                            {
                                "title": "제1장 직분자의 자세",
                                "articles": [
                                    {
                                        "number": "제1조",
                                        "title": "출석 및 봉사",
                                        "body": "임직 후 7일 이내 등록하고 연 2회 훈련에 참석하며 출석 회원 과반수 찬성으로 결정한다. 요 3:16.",
                                    }
                                ],
                            }
                        ],
                    },
                },
            ).json()["publication"]

            r_trans = client.post(
                "/api/lecture/transpile-from-policy",
                headers=adm_h,
                json={"pub_id": pub["id"], "target_audience": "officer_training", "duration_minutes": 40},
            )
            assert r_trans.status_code == 200, r_trans.text
            tj = r_trans.json()
            assert tj["ok"] is True
            plan_id = tj["plan"]["id"]

            # Lectern Broadcast State (including private_note strip guard)
            r_post_blk = client.post(
                f"/api/lecture/lectern/{plan_id}/state",
                headers=adm_h,
                json={
                    "active_block_idx": 1,
                    "black_screen": False,
                    "pushed_citation": {"type": "private_note", "private": True, "title": "SECRET"},
                },
            )
            assert r_post_blk.status_code == 200
            assert r_post_blk.json()["state"]["pushed_citation"] is None

            r_post_ok = client.post(
                f"/api/lecture/lectern/{plan_id}/state",
                headers=adm_h,
                json={
                    "active_block_idx": 2,
                    "black_screen": True,
                    "pushed_citation": {"title": "직분자 수칙", "page": 1, "excerpt": "연 2회 훈련"},
                },
            )
            assert r_post_ok.status_code == 200
            r_get_st = client.get(f"/api/lecture/lectern/{plan_id}/state", headers=adm_h)
            assert r_get_st.status_code == 200
            assert r_get_st.json()["state"]["active_block_idx"] == 2
            assert r_get_st.json()["state"]["black_screen"] is True
    finally:
        shared_pool.close_all()


# ── 4. /api/sync, QR Pairing, Device Sessions, Watchtower, Emergency Kit ──────
def test_v12_e2e_sync_qr_pairing_devices_watchtower_and_emergency_kit(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "data"
    _reset_env(monkeypatch, data_dir)
    app = create_app(db_path=tmp_path / "e2e.db")

    try:
        with TestClient(app) as client:
            db: Database = app.state.db
            adm_h = _login(client, "0000", "관리자", "e2e_adm_4", "dev_e2e_adm_4")
            _seed_e2e_corpus(db, tmp_path)

            # /api/sync delta stream
            with db.write_tx() as conn:
                seq1 = append_sync_log(conn, DEFAULT_NOTEBOOK_ID, "document", "d1", "upsert", {"title": "sync_check"})
                bump_corpus_seq(conn, DEFAULT_NOTEBOOK_ID)
            r_sync = client.get(f"/api/sync?since={max(0, seq1 - 1)}&notebook_id={DEFAULT_NOTEBOOK_ID}", headers=adm_h)
            assert r_sync.status_code == 200
            sj = r_sync.json()
            assert sj["latest_seq"] >= seq1
            assert sj["corpus_seq"] >= 1
            assert any(ev["seq"] == seq1 for ev in sj["events"])

            # QR Pairing Create -> Redeem -> Device List -> Device Revoke
            r_qr = client.post("/api/auth/qr-pair/create", headers=adm_h, json={"role": "member", "label": "태블릿"})
            assert r_qr.status_code == 200, r_qr.text
            pair_code = r_qr.json()["code"]
            assert pair_code

            r_red = client.post(
                "/api/auth/qr-pair/redeem",
                json={"code": pair_code, "device_name": "강단 iPad", "device_id": "dev_ipad_e2e"},
            )
            assert r_red.status_code == 200, r_red.text
            assert r_red.json()["device_id"] == "dev_ipad_e2e"

            # Reusing single-use QR code must fail
            r_red_again = client.post(
                "/api/auth/qr-pair/redeem",
                json={"code": pair_code, "device_name": "재사용", "device_id": "dev_ipad_e2e_2"},
            )
            assert r_red_again.status_code in (400, 401, 403, 404)

            r_devs = client.get("/api/auth/devices", headers=adm_h)
            assert r_devs.status_code == 200
            assert any(d["device_id"] == "dev_ipad_e2e" for d in r_devs.json()["devices"])

            r_rev = client.delete("/api/auth/devices/dev_ipad_e2e", headers=adm_h)
            assert r_rev.status_code == 200 and r_rev.json()["revoked"] is True

            # Watchtower 5 traffic lights
            r_wt = client.get("/api/admin/watchtower", headers=adm_h)
            assert r_wt.status_code == 200
            wtj = r_wt.json()
            assert wtj["ok"] is True
            assert len(wtj["lights"]) == 5

            # Emergency Kit Export -> Download -> Restore
            r_exp = client.post(
                "/api/vault/emergency-kit/export",
                headers=adm_h,
                json={"passphrase": "e2e-kit-passphrase"},
            )
            assert r_exp.status_code == 200, r_exp.text
            expj = r_exp.json()
            assert expj["ok"] is True
            dl_url = expj["download_url"]
            r_dl = client.get(dl_url, headers=adm_h)
            assert r_dl.status_code == 200
            lexpack_bytes = r_dl.content

            r_rst = client.post(
                "/api/vault/emergency-kit/restore",
                headers=adm_h,
                data={"passphrase": "e2e-kit-passphrase"},
                files={"file": (expj["filename"], lexpack_bytes, "application/octet-stream")},
            )
            assert r_rst.status_code == 200, r_rst.text
            assert r_rst.json()["ok"] is True
            assert r_rst.json()["quick_check"] == "ok"
    finally:
        shared_pool.close_all()


# ── 5. Frontend api.ts <-> Backend Route & JSON Schema Parity Check ───────────
def test_v12_frontend_api_route_and_schema_parity(tmp_path: Path, monkeypatch) -> None:
    """Black-box contract test verifying exact paths, methods, payloads & response keys consumed by frontend/src/api.ts."""
    data_dir = tmp_path / "data"
    _reset_env(monkeypatch, data_dir)
    app = create_app(db_path=tmp_path / "e2e_parity.db")

    api_ts = (Path(__file__).resolve().parents[1] / "frontend" / "src" / "api.ts").read_text(encoding="utf-8")
    mismatches: list[str] = []
    try:
        with TestClient(app) as client:
            db: Database = app.state.db
            adm_h = _login(client, "0000", "관리자", "e2e_adm_p", "dev_e2e_adm_p")
            doc_polity, _ = _seed_e2e_corpus(db, tmp_path)

            # A. Annotations:
            #    - createDocAnnotation: frontend sends bbox_json vs backend expects bbox
            #    - listDocAnnotations: GET intentionally returns JSON list; api.ts must wrap/normalize to {annotations: [...]}
            #    - deleteDocAnnotation: frontend path vs backend path
            r_ann_create = client.post(
                f"/api/documents/{doc_polity}/annotations",
                headers=adm_h,
                json={
                    "notebook_id": DEFAULT_NOTEBOOK_ID,
                    "page_no": 1,
                    "quote_selector": "본 교회는",
                    "color": "brass",
                    "note": "테스트 주석",
                    "bbox_json": "[0.1,0.2,0.3,0.05]",
                },
            )
            ann_id = r_ann_create.json()["annotation"]["id"]
            if not r_ann_create.json()["annotation"].get("bbox"):
                mismatches.append("POST /api/documents/{doc_id}/annotations: frontend sends 'bbox_json' but backend ignores it (expects 'bbox: list[float]')")

            r_ann_list = client.get(f"/api/documents/{doc_polity}/annotations", headers=adm_h).json()
            assert isinstance(r_ann_list, list)
            ann_fn_seg = api_ts[api_ts.find("listDocAnnotations:") : api_ts.find("createDocAnnotation:")]
            if "Array.isArray" not in ann_fn_seg and ".annotations" not in ann_fn_seg.split("reqJson", 1)[-1]:
                mismatches.append("frontend/src/api.ts listDocAnnotations: backend intentionally returns list, but api.ts does not wrap/normalize it into {annotations: [...]}")

            r_ann_del_q = client.delete(
                f"/api/documents/{doc_polity}/annotations?annotation_id={ann_id}",
                headers=adm_h,
            )
            if r_ann_del_q.status_code != 200:
                mismatches.append(f"DELETE /api/documents/{{doc_id}}/annotations?annotation_id=...: returned {r_ann_del_q.status_code} (backend route uses path param /annotations/{{annotation_id}})")

            # B. Fork publication: api.ts stdForkPublication sends POST with NO body
            b = client.post("/api/std/boards", headers=adm_h, json={"title": "패리티", "category": "재정부"}).json()
            pub = client.post(
                f"/api/std/boards/{b['id']}/compile/finalize",
                headers=adm_h,
                json={"version_label": "v1.0", "manuscript": {"title": "패리티", "chapters": []}},
            ).json()["publication"]
            r_fork_nobody = client.post(f"/api/std/publications/{pub['id']}/fork", headers=adm_h)
            if r_fork_nobody.status_code != 200:
                mismatches.append(f"POST /api/std/publications/{{pub_id}}/fork (no body): returned {r_fork_nobody.status_code} (backend requires JSON body)")

            # C. Tri-Pillar Graph: TriPillarGraphDrawer.tsx expects scripture[] array and book_hits[].title / polity_hits[].title & .snippet
            r_tp = client.get(f"/api/lecture/tri-pillar-graph?doc_id={doc_polity}", headers=adm_h).json()
            if not isinstance(r_tp.get("scripture"), list):
                mismatches.append(f"GET /api/lecture/tri-pillar-graph: frontend expects 'scripture' as array, got {type(r_tp.get('scripture')).__name__} (crashes TriPillarGraphDrawer on .length)")
            if r_tp.get("book_hits") and "title" not in r_tp["book_hits"][0]:
                mismatches.append("GET /api/lecture/tri-pillar-graph: book_hits missing 'title' key expected by TriPillarGraphDrawer (backend returns 'doc_title')")
            if r_tp.get("polity_hits") and ("title" not in r_tp["polity_hits"][0] or "snippet" not in r_tp["polity_hits"][0]):
                mismatches.append("GET /api/lecture/tri-pillar-graph: polity_hits missing 'title'/'snippet' keys expected by TriPillarGraphDrawer (backend returns 'doc_title'/'excerpt')")

            # D. Lectern state: backend intentionally returns {'ok': True, 'state': {...}}; api.ts must unwrap .state
            r_trans = client.post(
                "/api/lecture/transpile-from-policy",
                headers=adm_h,
                json={"pub_id": pub["id"], "target_audience": "officer_training", "duration_minutes": 30},
            ).json()
            plan_id = r_trans["plan"]["id"]
            r_lec = client.get(f"/api/lecture/lectern/{plan_id}/state", headers=adm_h).json()
            assert isinstance(r_lec.get("state"), dict) and "active_block_idx" in r_lec["state"]
            lec_get_seg = api_ts[api_ts.find("lectureGetLecternState:") : api_ts.find("lectureSetLecternState:")]
            lec_set_seg = api_ts[api_ts.find("lectureSetLecternState:") : api_ts.find("lectureAutosaveBlocksVersioned:")]
            if ".state" not in lec_get_seg or ".state" not in lec_set_seg:
                mismatches.append("frontend/src/api.ts lectureGetLecternState/lectureSetLecternState: backend returns {'ok': True, 'state': {...}}, but api.ts does not unwrap .state")

            # E. QR Pair Create: api.ts & AdminModal.tsx read qr_data_uri / qr_url, backend returns qr_data_url / pair_url
            r_qr = client.post("/api/auth/qr-pair/create", headers=adm_h, json={"role": "member", "label": "테스트"}).json()
            if "qr_data_uri" not in r_qr:
                mismatches.append("POST /api/auth/qr-pair/create: frontend reads 'qr_data_uri', backend returns 'qr_data_url'")

            # F. Watchtower: types.ts & AdminModal.tsx read light.label, backend returns light.title
            r_wt = client.get("/api/admin/watchtower", headers=adm_h).json()
            if r_wt.get("lights") and "label" not in r_wt["lights"][0]:
                mismatches.append("GET /api/admin/watchtower: frontend reads light.label, backend returns light.title")

            # G. Emergency Kit Export: api.ts & AdminModal.tsx read bundle_download_url, backend returns download_url
            r_kit = client.post("/api/vault/emergency-kit/export", headers=adm_h, json={"passphrase": "pass"}).json()
            if "bundle_download_url" not in r_kit:
                mismatches.append("POST /api/vault/emergency-kit/export: frontend reads 'bundle_download_url', backend returns 'download_url'")

        assert mismatches == [], "Frontend-Backend route/schema parity mismatches detected:\n- " + "\n- ".join(mismatches)
    finally:
        shared_pool.close_all()
