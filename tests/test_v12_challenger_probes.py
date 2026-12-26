"""Gate 2 Challenger Empirical Probes & Regression Tests (v12.0).

All tests use `tmp_path` so workspace `data/` is completely untouched.
"""
from __future__ import annotations

import asyncio
import base64
import gzip
import hashlib
import io
import json
import sqlite3
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import docx
import httpx
import pymupdf
import pytest
from fastapi.testclient import TestClient
from pptx import Presentation

import core.config as cfg
from core.bible import extract_scriptures, parse_scripture_ref, search_scripture_in_db
from core.compact_storage import optimize_storage
from core.config import DEFAULT_NOTEBOOK_ID, get_markdown_dir
from core.database import Database, append_sync_log, bump_corpus_seq
from core.db_pool import shared_pool
from core.governance_seal import seal_publication, verify_publication_seal
from core.ingest import ingest_file
from core.lecture_export import (
    export_lecture_docx,
    export_lecture_hwpx,
    export_lecture_pdf,
    export_lecture_pptx,
)
from core.lecture_store import LectureStore
from core.meeting_os import MeetingStore, publish_meeting_to_qa
from core.pdf_markdown import save_document_markdown
from core.retriever import clear_retrieval_cache, retrieve
from core.std_store import StandardizationStore
from server.emergency_kit import EmergencyKitError, decrypt_lexpack_v2, encrypt_lexpack_v2
from server.main import create_app
from server.updater import (
    MAX_ZIP_ENTRIES,
    UpdateManager,
    _is_safe_download_url,
    ed25519_generate_keypair,
    sign_manifest,
    validate_and_extract_patch_zip,
    verify_manifest_signature,
)


def _reset_data_dir(monkeypatch, data_dir: Path) -> None:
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


# ── 1. Concurrency & Crash Recovery Probes ───────────────────────────────────

def test_probe_1a_shared_pool_12_thread_write_read_hammer(tmp_path: Path, monkeypatch) -> None:
    """Hammer shared_pool.write_tx() across 12 threads simultaneously with reads + bump_corpus_seq + append_sync_log."""
    data_dir = tmp_path / "data"
    _reset_data_dir(monkeypatch, data_dir)
    db_path = data_dir / "hammer.db"
    db = Database(db_path)
    db.ensure_default_notebook()
    init_seq = db.get_corpus_seq(DEFAULT_NOTEBOOK_ID)

    n_threads = 12
    iters_per_thread = 25
    errors: list[BaseException] = []
    observed_corpus_seqs: list[int] = []
    observed_sync_seqs: list[int] = []

    def _worker(tid: int) -> None:
        try:
            for j in range(iters_per_thread):
                with shared_pool.write_tx(db_path) as conn:
                    cseq = bump_corpus_seq(conn, DEFAULT_NOTEBOOK_ID)
                    sseq = append_sync_log(
                        conn,
                        DEFAULT_NOTEBOOK_ID,
                        "probe_item",
                        f"t{tid}_{j}",
                        "upsert",
                        {"tid": tid, "iter": j},
                    )
                    observed_corpus_seqs.append(cseq)
                    observed_sync_seqs.append(sseq)
                # Interleave concurrent reads
                with shared_pool.connect(db_path) as rconn:
                    row = rconn.execute(
                        "SELECT corpus_seq FROM notebooks WHERE id = ?",
                        (DEFAULT_NOTEBOOK_ID,),
                    ).fetchone()
                    assert row is not None and int(row[0]) >= cseq
        except BaseException as exc:  # pragma: no cover
            errors.append(exc)
        finally:
            shared_pool.release_thread_conn(db_path)

    with ThreadPoolExecutor(max_workers=n_threads) as pool:
        futures = [pool.submit(_worker, i) for i in range(n_threads)]
        for f in futures:
            f.result()

    assert not errors, f"Concurrency errors occurred: {errors}"
    expected_total = n_threads * iters_per_thread
    assert db.get_corpus_seq(DEFAULT_NOTEBOOK_ID) == init_seq + expected_total
    assert len(set(observed_corpus_seqs)) == expected_total
    assert sorted(observed_corpus_seqs) == list(range(init_seq + 1, init_seq + expected_total + 1))
    assert len(set(observed_sync_seqs)) == expected_total
    with db.connect() as conn:
        cnt = int(conn.execute("SELECT COUNT(*) FROM sync_log WHERE entity = 'probe_item'").fetchone()[0])
    assert cnt == expected_total
    db.close_pooled_connections()


def test_probe_1b_db_gz_auto_recovery_and_gzip_bomb_cap(tmp_path: Path, monkeypatch) -> None:
    """Corrupt/delete .db when only .db.gz backup exists -> auto-recover; gzip bomb >512MB -> rejected."""
    data_dir = tmp_path / "data"
    _reset_data_dir(monkeypatch, data_dir)
    db_path = data_dir / "church_search.db"
    backups_dir = data_dir / "backups"
    backups_dir.mkdir(parents=True, exist_ok=True)

    db = Database(db_path)
    db.ensure_default_notebook()
    db.set_setting("challenger_sentinel", "survives_crash_123")
    db.close_pooled_connections()
    shared_pool.close_all(db_path)

    valid_gz = backups_dir / "backup_20261225_010000.db.gz"
    valid_gz.write_bytes(gzip.compress(db_path.read_bytes(), compresslevel=6))

    # Case 1: Delete .db completely when only .db.gz exists
    db_path.unlink()
    for sidecar in (Path(str(db_path) + "-wal"), Path(str(db_path) + "-shm")):
        sidecar.unlink(missing_ok=True)
    db_rec1 = Database(db_path)
    assert db_rec1.get_setting("challenger_sentinel") == "survives_crash_123"
    db_rec1.close_pooled_connections()
    shared_pool.close_all(db_path)

    # Case 2: Corrupt .db with garbage bytes when only .db.gz exists
    db_path.write_bytes(b"CORRUPTED_HEADER_" * 200)
    db_rec2 = Database(db_path)
    assert db_rec2.get_setting("challenger_sentinel") == "survives_crash_123"
    db_rec2.close_pooled_connections()
    shared_pool.close_all(db_path)

    # Case 3: Gzip bomb (>512 MB decompressed) must be rejected and NOT crash or overwrite
    bomb_dir = tmp_path / "bomb_data"
    bomb_db_path = bomb_dir / "church_search.db"
    bomb_backups = bomb_dir / "backups"
    bomb_backups.mkdir(parents=True, exist_ok=True)
    bomb_gz = bomb_backups / "backup_bomb.db.gz"
    zero_1mb = b"\x00" * (1024 * 1024)
    with gzip.open(bomb_gz, "wb", compresslevel=1) as gf:
        for _ in range(513):
            gf.write(zero_1mb)

    restored = Database._restore_from_backups_dir(bomb_backups, bomb_db_path)
    assert restored is None
    assert not bomb_db_path.exists()


# ── 2. Governance & Privacy Adversarial Probes ───────────────────────────────

def test_probe_2a_multivote_shared_pin_same_device_different_client_ids(tmp_path: Path, monkeypatch) -> None:
    """Multi-vote with shared PIN + different client_ids from same device_id MUST be blocked with 409."""
    _reset_data_dir(monkeypatch, tmp_path / "data")
    app = create_app(db_path=tmp_path / "data" / "vote.db")

    with TestClient(app) as client:
        adm_h = _login(client, "0000", "관리자", "adm_v", "dev_admin_v")
        b = client.post("/api/std/boards", headers=adm_h, json={"title": "투표 보안 테스트", "quorum_target": 2}).json()
        prop = client.post(
            f"/api/std/boards/{b['id']}/proposals",
            headers=adm_h,
            json={
                "cluster_title": "안건1",
                "options": [
                    {"label": "A", "title": "찬성", "content_md": "찬성"},
                    {"label": "B", "title": "반대", "content_md": "반대"},
                ],
            },
        ).json()
        opt_a = prop["options"][0]["id"]
        opt_b = prop["options"][1]["id"]

        # Vector 1: Two sessions using shared PIN "1234" + different client_ids + same device_id
        u1_h = _login(client, "1234", "교역자1", "cid_alpha", "dev_shared_phone")
        u2_h = _login(client, "1234", "교역자2", "cid_beta", "dev_shared_phone")
        assert client.post(f"/api/std/proposals/{prop['id']}/vote", headers=u1_h, json={"option_id": opt_a}).status_code == 200
        r_dup1 = client.post(f"/api/std/proposals/{prop['id']}/vote", headers=u2_h, json={"option_id": opt_b})
        assert r_dup1.status_code == 409

        # Vector 2: Single browser cookie client logs in as cid_c1, votes, logs OUT, logs back in as cid_c2 -> MUST STILL BE 409!
        with TestClient(app) as browser_cli:
            r_l1 = browser_cli.post("/api/auth/login", json={"pin": "1234", "label": "단일브라우저1", "client_id": "cid_c1"})
            assert r_l1.status_code == 200
            assert browser_cli.post(f"/api/std/proposals/{prop['id']}/vote", json={"option_id": opt_a}).status_code == 200
            assert browser_cli.post("/api/auth/logout").status_code == 200
            r_l2 = browser_cli.post("/api/auth/login", json={"pin": "1234", "label": "단일브라우저2", "client_id": "cid_c2"})
            assert r_l2.status_code == 200
            r_dup2 = browser_cli.post(f"/api/std/proposals/{prop['id']}/vote", json={"option_id": opt_b})
            assert r_dup2.status_code == 409, (
                f"Multi-vote bypass via logout + re-login on same browser device_id! got {r_dup2.status_code}: {r_dup2.text}"
            )


def test_probe_2b_compile_blocked_below_quorum_and_on_tie(tmp_path: Path, monkeypatch) -> None:
    """Compilation below quorum_target or on a tie MUST be blocked (409) across stream/draft/finalize."""
    _reset_data_dir(monkeypatch, tmp_path / "data")
    app = create_app(db_path=tmp_path / "data" / "quorum.db")

    with TestClient(app) as client:
        adm_h = _login(client, "0000", "관리자", "adm_q", "dev_adm_q")
        u1_h = _login(client, "1234", "회원1", "u1_q", "dev_u1_q")
        u2_h = _login(client, "1234", "회원2", "u2_q", "dev_u2_q")

        b = client.post("/api/std/boards", headers=adm_h, json={"title": "정족수 테스트", "quorum_target": 3}).json()
        bid = b["id"]
        prop = client.post(
            f"/api/std/boards/{bid}/proposals",
            headers=adm_h,
            json={
                "cluster_title": "예산안",
                "options": [
                    {"label": "A", "title": "1안", "content_md": "1안"},
                    {"label": "B", "title": "2안", "content_md": "2안"},
                ],
            },
        ).json()
        opt_a, opt_b = prop["options"][0]["id"], prop["options"][1]["id"]

        # Below quorum (1 < 3)
        assert client.post(f"/api/std/proposals/{prop['id']}/vote", headers=u1_h, json={"option_id": opt_a}).status_code == 200
        assert client.post(f"/api/std/boards/{bid}/compile/stream", headers=adm_h, json={"version_label": "v1.0"}).status_code == 409
        assert client.post(f"/api/std/boards/{bid}/compile/draft-stream", headers=adm_h, json={"version_label": "v1.0"}).status_code == 409
        assert client.post(
            f"/api/std/boards/{bid}/compile/finalize",
            headers=adm_h,
            json={"version_label": "v1.0", "manuscript": {"title": "t", "chapters": []}},
        ).status_code == 409

        # Tie (1:1) even with quorum_target lowered to 2 (or override_quorum=True)
        assert client.patch(f"/api/std/boards/{bid}", headers=adm_h, json={"quorum_target": 2}).status_code == 200
        assert client.post(f"/api/std/proposals/{prop['id']}/vote", headers=u2_h, json={"option_id": opt_b}).status_code == 200
        assert client.post(f"/api/std/boards/{bid}/compile/stream", headers=adm_h, json={"version_label": "v1.0"}).status_code == 409
        assert client.post(f"/api/std/boards/{bid}/compile/draft-stream", headers=adm_h, json={"version_label": "v1.0"}).status_code == 409
        assert client.post(
            f"/api/std/boards/{bid}/compile/finalize",
            headers=adm_h,
            json={"version_label": "v1.0", "manuscript": {"title": "t", "chapters": []}},
        ).status_code == 409


def test_probe_2c_private_note_isolation_exports_patch_and_lectern(tmp_path: Path, monkeypatch) -> None:
    """private_note must NEVER leak in PPTX default, DOCX/HWPX/PDF exports, non-owner PATCH, or Lectern pushed_citation."""
    _reset_data_dir(monkeypatch, tmp_path / "data")
    app = create_app(db_path=tmp_path / "data" / "priv.db")

    secret = "CONFIDENTIAL_PASTORAL_SECRET_9911"
    with TestClient(app) as client:
        owner_h = _login(client, "1234", "홍목사", "owner_hong", "dev_hong")
        admin_h = _login(client, "0000", "관리자", "adm_priv", "dev_adm_p")
        store: LectureStore = app.state.lecture_store

        plan = store.create_plan(
            {
                "title": "비공개 보호 테스트",
                "owner_id": "owner_hong",
                "owner_label": "홍목사",
                "is_shared": True,
                "blocks": [
                    {"id": "pub1", "type": "thesis", "title": "공개1", "body": "공개 내용 1", "minutes": 10},
                    {"id": "priv1", "type": "private_note", "title": "비공개 목양메모", "body": secret, "private": True},
                    {"id": "pub2", "type": "application", "title": "공개2", "body": "공개 내용 2", "minutes": 10},
                ],
                "worksheet": {
                    "items": [
                        {"no": 1, "prompt_with_blank": "정상 문항 (   )", "answer": "은혜"},
                        {"no": 2, "prompt_with_blank": f"[비공개] {secret}", "answer": "비밀"},
                    ],
                    "reflection_questions": ["정상 질문", f"묵상 {secret}"],
                },
                "homework": {
                    "memory_verse": "요한복음 3:16",
                    "daily_missions": ["감사 기도", f"[비공개] {secret}"],
                },
            }
        )
        pid = plan["id"]

        # 1. PPTX default export (include_private_notes=False)
        pptx_path = export_lecture_pptx(plan, theme="sanctuary_dark")
        prs = Presentation(str(pptx_path))
        pptx_dump = "\n".join(
            [sh.text for sl in prs.slides for sh in sl.shapes if getattr(sh, "has_text_frame", False)]
            + [sl.notes_slide.notes_text_frame.text for sl in prs.slides if sl.has_notes_slide]
        )
        assert secret not in pptx_dump

        # 2. DOCX / HWPX / PDF worksheet & homework exports
        for variant in ("student_worksheet", "teacher_answer_key", "teacher_guide", "homework_card"):
            d_path = export_lecture_docx(plan, variant=variant)
            d_obj = docx.Document(str(d_path))
            d_txt = "\n".join(p.text for p in d_obj.paragraphs) + "\n".join(
                c.text for t in d_obj.tables for r in t.rows for c in r.cells
            )
            assert secret not in d_txt, f"secret leaked into DOCX ({variant})"

            h_path = export_lecture_hwpx(plan, variant=variant)
            with zipfile.ZipFile(h_path, "r") as zf:
                h_txt = "".join(zf.read(n).decode("utf-8", errors="ignore") for n in zf.namelist() if n.endswith(".xml"))
            assert secret not in h_txt, f"secret leaked into HWPX ({variant})"

            p_path = export_lecture_pdf(plan, variant=variant)
            pdf_doc = pymupdf.open(str(p_path))
            pdf_txt = "\n".join(pg.get_text("text") for pg in pdf_doc)
            pdf_doc.close()
            assert secret not in pdf_txt, f"secret leaked into PDF ({variant})"

        # 3. Non-owner (admin) PATCH overwrite preserves private_note
        r_patch = client.patch(
            f"/api/lecture/plans/{pid}",
            headers=admin_h,
            json={
                "blocks": [
                    {"id": "pub1", "type": "thesis", "title": "공개1 수정", "body": "수정됨", "minutes": 10},
                    {"id": "pub2", "type": "application", "title": "공개2", "body": "공개 내용 2", "minutes": 10},
                ]
            },
        )
        assert r_patch.status_code == 200
        assert all(b.get("type") != "private_note" for b in r_patch.json()["plan"]["blocks"])
        stored_after = store.get_plan(pid)
        assert stored_after is not None
        assert [b["id"] for b in stored_after["blocks"]] == ["pub1", "priv1", "pub2"]
        assert stored_after["blocks"][1]["body"] == secret

        # 4. Lectern pushed_citation blocks private_note payloads (explicit flag, block_id, or private content)
        r_lec1 = client.post(
            f"/api/lecture/lectern/{pid}/state",
            headers=owner_h,
            json={"pushed_citation": {"type": "private_note", "quote": secret}},
        )
        assert r_lec1.status_code == 200
        assert r_lec1.json()["state"]["pushed_citation"] is None

        r_lec2 = client.post(
            f"/api/lecture/lectern/{pid}/state",
            headers=owner_h,
            json={"pushed_citation": {"block_id": "priv1", "quote": secret}},
        )
        assert r_lec2.status_code == 200
        assert r_lec2.json()["state"]["pushed_citation"] is None, (
            "Lectern pushed_citation leaked private_note when block_id/text was pushed without type='private_note'!"
        )


def test_probe_2d_tampered_publication_manuscript_fails_seal_verification(tmp_path: Path, monkeypatch) -> None:
    """Tampering with std_publications manuscript_json after sealing MUST make verify_publication_seal return valid=False."""
    _reset_data_dir(monkeypatch, tmp_path / "data")
    db = Database(tmp_path / "data" / "seal.db")
    db.ensure_default_notebook()
    std_store = StandardizationStore(db_path=db.db_path)

    board = std_store.create_board("봉인 무결성 테스트")
    pub = std_store.create_publication(
        board["id"],
        "v1.0",
        "재정 규정",
        "",
        "",
        "",
        {},
        [],
        manuscript={"title": "재정 규정", "chapters": [{"title": "제1장", "articles": [{"number": "제1조", "body": "100만원 이하"}]}]},
    )
    seal_res = seal_publication(std_store, pub["id"], db=db)
    assert seal_res["valid"] is True
    assert verify_publication_seal(std_store, pub["id"])["valid"] is True

    # Tamper manuscript directly in SQLite after sealing
    tampered_ms = {"title": "재정 규정", "chapters": [{"title": "제1장", "articles": [{"number": "제1조", "body": "9999만원 이하"}]}]}
    with std_store.write_tx() as conn:
        conn.execute(
            "UPDATE std_publications SET manuscript_json = ? WHERE id = ?",
            (json.dumps(tampered_ms, ensure_ascii=False), pub["id"]),
        )
    v_after = verify_publication_seal(std_store, pub["id"])
    assert v_after["valid"] is False
    assert v_after["tampered_reasons"]
    db.close_pooled_connections()


def test_probe_2e_admin_only_resolution_never_in_member_ledger_or_qa(tmp_path: Path, monkeypatch) -> None:
    """admin_only meeting resolutions must NEVER appear in member resolution_ledger or Q&A retrieval."""
    _reset_data_dir(monkeypatch, tmp_path / "data")
    app = create_app(db_path=tmp_path / "data" / "admin_only.db")
    secret_res = "SECRET_DISCIPLINE_CASE_7744 권징 치리 비공개 안건"

    with TestClient(app) as client:
        adm_h = _login(client, "0000", "관리자", "adm_ao", "dev_adm_ao")
        mem_h = _login(client, "1234", "교인", "mem_ao", "dev_mem_ao")
        db: Database = app.state.db
        mstore: MeetingStore = app.state.meeting_store

        mtg = mstore.create_meeting(
            db,
            {
                "meeting_type": "당회",
                "title": "비공개 치리 당회",
                "meeting_date": "2026-12-25",
                "total_members": 10,
                "present_members": 8,
                "resolution_visibility": "admin_only",
                "agenda": [{"title": "권징 치리건", "result": "가결", "resolution": secret_res}],
            },
        )
        r_pub = client.post(f"/api/admin-os/meetings/{mtg['id']}/publish-qa", headers=adm_h)
        assert r_pub.status_code == 200
        assert r_pub.json()["visibility"] == "admin_only"
        assert r_pub.json()["doc_id"] == ""

        # Also test a public meeting with a mixed admin_only agenda item
        mtg2 = mstore.create_meeting(
            db,
            {
                "meeting_type": "당회",
                "title": "정기 당회",
                "meeting_date": "2026-12-26",
                "total_members": 10,
                "present_members": 8,
                "resolution_visibility": "public",
                "agenda": [
                    {"title": "주차장 안내", "result": "가결", "resolution": "주일 1부 예배 주차 봉사 배치", "visibility": "public"},
                    {"title": "인사 징계건", "result": "가결", "resolution": "SECRET_PERSONNEL_MATTER_8855", "visibility": "admin_only"},
                ],
            },
        )
        assert client.post(f"/api/admin-os/meetings/{mtg2['id']}/publish-qa", headers=adm_h).status_code == 200

        # Member ledger MUST exclude both admin_only entries
        mem_ledger = client.get("/api/admin-os/resolutions/ledger", headers=mem_h).json()["resolutions"]
        mem_dump = json.dumps(mem_ledger, ensure_ascii=False)
        assert secret_res not in mem_dump
        assert "SECRET_PERSONNEL_MATTER_8855" not in mem_dump
        assert "주차장 안내" in mem_dump

        # Admin ledger DOES see them
        adm_ledger = client.get("/api/admin-os/resolutions/ledger", headers=adm_h).json()["resolutions"]
        adm_dump = json.dumps(adm_ledger, ensure_ascii=False)
        assert secret_res in adm_dump
        assert "SECRET_PERSONNEL_MATTER_8855" in adm_dump

        # Q&A retrieval MUST NOT surface either admin_only text
        clear_retrieval_cache()
        ret1 = retrieve(db, DEFAULT_NOTEBOOK_ID, "권징 치리 비공개", top_k=5)
        assert secret_res not in json.dumps(ret1.chunks, ensure_ascii=False)
        ret2 = retrieve(db, DEFAULT_NOTEBOOK_ID, "SECRET_PERSONNEL_MATTER_8855", top_k=5)
        assert "SECRET_PERSONNEL_MATTER_8855" not in json.dumps(ret2.chunks, ensure_ascii=False)


# ── 3. Security, Crypto & Boundary Probes ────────────────────────────────────

def test_probe_3a_updater_fail_closed_security_suite(tmp_path: Path, monkeypatch) -> None:
    """Unsigned manifest, tampered version, tampered sha256, zip-slip, zip-bomb."""
    sk, pk = ed25519_generate_keypair()
    monkeypatch.setenv("LEXIA_UPDATE_PUBLIC_KEY", base64.b64encode(pk).decode("ascii"))

    # Create valid patch zip & compute hash
    good_zip = tmp_path / "good_patch.zip"
    with zipfile.ZipFile(good_zip, "w") as zf:
        zf.writestr("_internal/app.txt", b"hello")
    good_sha = hashlib.sha256(good_zip.read_bytes()).hexdigest()

    base_manifest = {
        "version": "12.0.0",
        "assets": {
            "win_patch_zip": {
                "name": "patch.zip",
                "url": "https://example.com/patch.zip",
                "sha256": good_sha,
                "size_bytes": good_zip.stat().st_size,
            }
        },
    }

    # 1. Unsigned manifest -> fail closed
    with pytest.raises(RuntimeError):
        verify_manifest_signature(base_manifest)

    # 2. Tampered version with manifest signature intact -> fail closed
    signed = sign_manifest(base_manifest, sk)
    tampered_ver = json.loads(json.dumps(signed))
    tampered_ver["version"] = "99.9.9"
    with pytest.raises(RuntimeError):
        verify_manifest_signature(tampered_ver)

    # 3. Tampered SHA-256 -> fail closed
    tampered_sha = json.loads(json.dumps(signed))
    tampered_sha["assets"]["win_patch_zip"]["sha256"] = "0" * 64
    with pytest.raises(RuntimeError):
        verify_manifest_signature(tampered_sha)

    # 4. Zip-Slip probes
    for bad_name in ("../../evil.txt", "sub/../../../evil.txt", "data/church_search.db", "C:/evil.txt"):
        slip_zip = tmp_path / "slip.zip"
        with zipfile.ZipFile(slip_zip, "w") as zf:
            zf.writestr("_internal/ok.txt", b"ok")
            zf.writestr(bad_name, b"pwn")
        with pytest.raises(ValueError):
            validate_and_extract_patch_zip(slip_zip, tmp_path / "stage_slip")

    # 5. Zip-Bomb probes (entry count AND single-file decompressed size > 256MB)
    bomb_entries_zip = tmp_path / "bomb_entries.zip"
    with zipfile.ZipFile(bomb_entries_zip, "w") as zf:
        for i in range(MAX_ZIP_ENTRIES + 2):
            zf.writestr(f"_internal/f_{i}.txt", b"x")
    with pytest.raises(ValueError):
        validate_and_extract_patch_zip(bomb_entries_zip, tmp_path / "stage_bomb1")

    bomb_size_zip = tmp_path / "bomb_size.zip"
    with zipfile.ZipFile(bomb_size_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("_internal/huge.bin", b"\x00" * (257 * 1024 * 1024))
    with pytest.raises(ValueError):
        validate_and_extract_patch_zip(bomb_size_zip, tmp_path / "stage_bomb2")


def test_probe_3a_updater_signature_strip_bypass(monkeypatch) -> None:
    """Stripping top-level manifest signature while keeping win_patch_zip.ed25519_sig MUST fail closed."""
    sk, pk = ed25519_generate_keypair()
    monkeypatch.setenv("LEXIA_UPDATE_PUBLIC_KEY", base64.b64encode(pk).decode("ascii"))

    base_manifest = {
        "version": "12.0.0",
        "assets": {
            "win_patch_zip": {
                "name": "patch.zip",
                "url": "https://example.com/patch.zip",
                "sha256": "a" * 64,
                "size_bytes": 123,
            }
        },
    }
    signed = sign_manifest(base_manifest, sk)

    stripped_sig = json.loads(json.dumps(signed))
    stripped_sig.pop("signature", None)
    stripped_sig["version"] = "99.9.9"
    stripped_sig["assets"]["win_patch_zip"]["url"] = "https://evil.attacker.example/malware.zip"
    with pytest.raises(RuntimeError):
        verify_manifest_signature(stripped_sig)


def test_probe_3a_updater_ssrf_redirect(tmp_path: Path, monkeypatch) -> None:
    """SSRF redirect target must fail closed AND not be fetched before URL safety check."""
    assert _is_safe_download_url("http://169.254.169.254/latest/meta-data") is False
    assert _is_safe_download_url("file:///etc/passwd") is False

    ssrf_reached = {"hit": False}

    def _mock_transport(request: httpx.Request) -> httpx.Response:
        if request.url.host == "169.254.169.254":
            ssrf_reached["hit"] = True
            return httpx.Response(200, json={"secret": "metadata"})
        if str(request.url) == "https://updates.example.com/manifest.json":
            return httpx.Response(
                302,
                headers={"Location": "http://169.254.169.254/latest/meta-data"},
            )
        return httpx.Response(404)

    db = Database(tmp_path / "upd_ssrf.db")
    upd = UpdateManager()
    upd.save_settings(db, channel="custom", custom_url="https://updates.example.com/manifest.json")

    orig_async_client = httpx.AsyncClient

    def _patched_client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(_mock_transport)
        return orig_async_client(*args, **kwargs)

    with patch("server.updater.httpx.AsyncClient", side_effect=_patched_client):
        res = asyncio.run(upd.check_for_updates(db, force=True))
    assert res["ok"] is False
    assert res["latest"] is None
    assert not ssrf_reached["hit"], "SSRF redirect target was actually fetched before URL safety check!"
    db.close_pooled_connections()


def test_probe_3b_emergency_kit_aead_and_bible_boundaries(tmp_path: Path, monkeypatch) -> None:
    """Test .lexpack v2 wrong passphrase & bit-flipped ciphertext, plus bible.py 요 3:1 vs 3:16 / 3:99."""
    plaintext = b"LEXIA_SECRET_VAULT_PAYLOAD" * 50
    passphrase = "Correct-Church-Passphrase!"
    enc = encrypt_lexpack_v2(plaintext, passphrase)

    # Wrong passphrase fails closed
    with pytest.raises(EmergencyKitError):
        decrypt_lexpack_v2(enc, "Wrong-Church-Passphrase!")

    # Bit-flipped ciphertext / tag / AAD fails closed
    for idx in (10, 30, 40, len(enc) - 5):
        flipped = bytearray(enc)
        flipped[idx] ^= 0x01
        with pytest.raises(EmergencyKitError):
            decrypt_lexpack_v2(bytes(flipped), passphrase)

    # core/bible.py boundary checks
    assert parse_scripture_ref("요 3:1") is not None
    assert parse_scripture_ref("요 3:16") is not None
    assert parse_scripture_ref("요 3:99") is None
    assert extract_scriptures("요 3:99 와 요 3:16 및 요 3:1") == ["요 3:16", "요 3:1"]

    _reset_data_dir(monkeypatch, tmp_path / "data")
    db = Database(tmp_path / "data" / "bible.db")
    db.ensure_default_notebook()
    f_16 = tmp_path / "j316.txt"
    f_16.write_text("하나님이 세상을 이처럼 사랑하사 (요 3:16) 독생자를 주셨으니", encoding="utf-8")
    ingest_file(db, DEFAULT_NOTEBOOK_ID, f_16, title="요한316")

    # Searching '요 3:1' MUST NOT match '요 3:16'!
    res_3_1 = search_scripture_in_db(db, "요 3:1")
    assert res_3_1["total"] == 0
    res_3_16 = search_scripture_in_db(db, "요 3:16")
    assert res_3_16["total"] == 1
    db.close_pooled_connections()


def test_probe_3c_optimize_storage_preserves_doc_pack_md_gz(tmp_path: Path, monkeypatch) -> None:
    """optimize_storage must preserve doc_pack_* .md.gz files for live documents."""
    data_dir = tmp_path / "data"
    _reset_data_dir(monkeypatch, data_dir)
    db = Database(data_dir / "church_search.db")
    db.ensure_default_notebook()

    doc_id = "doc_pack_pc_a1b2c3d4"
    db.upsert_document(
        {
            "id": doc_id,
            "notebook_id": DEFAULT_NOTEBOOK_ID,
            "title": "총회 헌법 팩",
            "original_filename": "pack.txt",
            "stored_path": "",
            "file_type": "txt",
            "category": "교단 헌법",
            "priority": 95,
            "page_count": 1,
            "total_chars": 30,
            "status": "ready",
        }
    )
    db.replace_document_content(
        doc_id,
        DEFAULT_NOTEBOOK_ID,
        [{"page_no": 1, "text": "제1조 (총칙) 총회 헌법 본문", "is_ocr": False, "has_table": False, "has_form": False}],
        [
            {
                "page_start": 1,
                "page_end": 1,
                "heading": "제1조",
                "section_path": "총칙",
                "content": "제1조 (총칙) 총회 헌법 본문",
                "parent_key": "제1조",
                "context_header": "[총회 헌법 | 제1조]",
                "parent_content": "제1조 (총칙) 총회 헌법 본문",
                "chunk_type": "clause",
            }
        ],
    )
    md_info = save_document_markdown(db, doc_id, compress=True)
    md_path = Path(md_info["path"])
    assert md_path.exists() and md_path.name.startswith("doc_pack_")

    optimize_storage(db, compact_pdfs=False, clean_exports_days=-1, compact_db=True)
    assert md_path.exists(), "doc_pack_* .md.gz file was deleted by optimize_storage!"
    db.close_pooled_connections()
