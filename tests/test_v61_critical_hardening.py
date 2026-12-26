from __future__ import annotations

import asyncio
import sqlite3
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from core.config import get_data_dir
from core.database import Database
from core.ingest import ingest_file
from core.lecture_store import LectureStore
from core.ocr_cleaner import clean_document_ocr_in_db
from server.auth import get_client_ip
from server.main import create_app
from server.queue_manager import QueryQueueManager


def _make_fake_request(client_host: str, headers: dict[str, str] | None = None):
    hdrs = {k.lower(): v for k, v in (headers or {}).items()}
    return SimpleNamespace(
        client=SimpleNamespace(host=client_host),
        headers=hdrs,
    )


def test_spa_path_traversal_blocked(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path / "data"))
    db_path = tmp_path / "data" / "test_spa.db"
    app = create_app(db_path=db_path)

    # Locate the catch-all serve_spa route directly so client URL normalization can't mask traversal bugs
    spa_endpoint = next(
        (r.endpoint for r in app.routes if getattr(r, "path", None) == "/{full_path:path}"),
        None,
    )
    assert spa_endpoint is not None

    from fastapi import HTTPException

    dummy_req = _make_fake_request("127.0.0.1", {"Host": "127.0.0.1:17865"})
    for raw_bad in (
        "../church_search.db",
        "..\\..\\Windows\\win.ini",
        "C:/Windows/win.ini",
        "assets/../../core/config.py",
    ):
        with pytest.raises(HTTPException) as exc_info:
            spa_endpoint(raw_bad, dummy_req)
        assert exc_info.value.status_code == 404, f"Expected 404 for {raw_bad}"

    with TestClient(app) as client:
        for bad_path in (
            "/%2e%2e/church_search.db",
            "/..%5C..%5CWindows%5Cwin.ini",
            "/C:/Windows/win.ini",
            "/assets/%2e%2e/%2e%2e/core/config.py",
        ):
            res = client.get(bad_path)
            assert res.status_code in (400, 404), f"Expected 400/404 for {bad_path}, got {res.status_code}"
        # Even if client pre-normalizes /../church_search.db -> /church_search.db, it must never leak SQLite bytes
        norm_res = client.get("/../church_search.db")
        assert not norm_res.content.startswith(b"SQLite format 3")


def test_cors_blocks_wildcard_trycloudflare_and_allows_loopback(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path / "data"))
    db_path = tmp_path / "data" / "test_cors.db"
    app = create_app(db_path=db_path)
    with TestClient(app) as client:
        evil = client.options(
            "/api/auth/me",
            headers={
                "Origin": "https://evil-attacker.trycloudflare.com",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert evil.headers.get("access-control-allow-origin") != "https://evil-attacker.trycloudflare.com"

        evil_ts = client.options(
            "/api/auth/me",
            headers={
                "Origin": "https://evil-attacker.ts.net",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert evil_ts.headers.get("access-control-allow-origin") != "https://evil-attacker.ts.net"

        ok = client.options(
            "/api/auth/me",
            headers={
                "Origin": "http://127.0.0.1:17865",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert ok.headers.get("access-control-allow-origin") == "http://127.0.0.1:17865"


def test_loopback_auto_login_blocks_spoofed_host_and_origin(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path / "data"))
    db_path = tmp_path / "data" / "test_loopback.db"
    app = create_app(db_path=db_path)

    with TestClient(app, client=("127.0.0.1", 50000)) as client:
        spoof_host = client.get("/api/auth/me", headers={"Host": "evil.example.com"})
        assert spoof_host.status_code == 200
        assert spoof_host.json()["authenticated"] is False

        spoof_origin = client.get(
            "/api/auth/me",
            headers={"Host": "127.0.0.1:17865", "Origin": "https://evil.trycloudflare.com"},
        )
        assert spoof_origin.status_code == 200
        assert spoof_origin.json()["authenticated"] is False

        legit = client.get(
            "/api/auth/me",
            headers={"Host": "127.0.0.1:17865", "Origin": "http://127.0.0.1:17865"},
        )
        assert legit.status_code == 200
        assert legit.json()["authenticated"] is True
        assert legit.headers.get("x-frame-options") == "SAMEORIGIN"


def test_member_cannot_impersonate_admin_or_local_owner(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path / "data"))
    db_path = tmp_path / "data" / "test_impersonation.db"
    app = create_app(db_path=db_path)

    with TestClient(app) as client:
        # Admin logs in and establishes a protected admin identity
        r_admin = client.post(
            "/api/auth/login",
            json={"pin": "0000", "label": "담임목사", "client_id": "pastor_admin_id"},
        )
        assert r_admin.status_code == 200

        # Member attempts to claim local_pc_owner -> gets randomized non-admin owner_id
        r_local = client.post(
            "/api/auth/login",
            json={"pin": "1234", "label": "사칭자", "client_id": "local_pc_owner"},
        )
        assert r_local.status_code == 200
        assert r_local.json()["owner_id"] != "local_pc_owner"
        assert r_local.json()["role"] == "member"

        # Member attempts to claim existing admin owner_id -> blocked with 403
        r_impersonate = client.post(
            "/api/auth/login",
            json={"pin": "1234", "label": "가짜관리자", "client_id": "pastor_admin_id"},
        )
        assert r_impersonate.status_code == 403

        # Direct upsert_member call with member role must not downgrade existing admin
        db: Database = app.state.db
        db.upsert_member("pastor_admin_id", "덮어쓰기시도", "member")
        row = db.get_member("pastor_admin_id")
        assert row is not None
        assert row["role"] == "admin"
        assert row["label"] == "담임목사"


def test_get_client_ip_trusts_proxy_headers_only_from_loopback():
    req_lan = _make_fake_request(
        "192.168.1.50",
        {"X-Forwarded-For": "203.0.113.9", "CF-Connecting-IP": "198.51.100.7"},
    )
    assert get_client_ip(req_lan) == "192.168.1.50"

    req_local_xff = _make_fake_request("127.0.0.1", {"X-Forwarded-For": "203.0.113.9, 10.0.0.1"})
    assert get_client_ip(req_local_xff) == "203.0.113.9"

    req_local_cf = _make_fake_request("127.0.0.1", {"CF-Connecting-IP": "198.51.100.7", "X-Forwarded-For": "203.0.113.9"})
    assert get_client_ip(req_local_cf) == "198.51.100.7"


def test_lecture_idor_group_visibility_and_silent_bug_fixes(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path / "data"))
    db_path = tmp_path / "data" / "test_lecture_sec.db"
    db = Database(db_path=db_path)
    db.ensure_default_notebook()

    sample = tmp_path / "sample_book.txt"
    sample.write_text("목차\n1. 은혜의 시작 · 1\n\n--- p.1 ---\n은혜와 평강이 넘치는 삶입니다.\n", encoding="utf-8")
    docs = ingest_file(db=db, notebook_id="mokpo-sarang-church", source_path=sample, title="은혜 교재", category="강의자료", priority=60)
    doc_id = str(docs[0].get("doc_id") or docs[0].get("id"))

    app = create_app(db_path=db_path)
    with TestClient(app) as client:
        # Pastor A (admin) and Member B
        a_login = client.post("/api/auth/login", json={"pin": "0000", "label": "목사A", "client_id": "pastor_a"})
        b_login = client.post("/api/auth/login", json={"pin": "1234", "label": "팀원B", "client_id": "member_b"})
        assert a_login.status_code == 200 and b_login.status_code == 200
        a_hdr = {"Authorization": f"Bearer {a_login.json()['token']}"}
        b_hdr = {"Authorization": f"Bearer {b_login.json()['token']}"}

        # Member B cannot edit global book TOC
        r_toc_b = client.put(
            f"/api/lecture/books/{doc_id}/toc",
            json={"chapters": [{"title": "변조목차", "page_start": 1, "page_end": 1}], "lock": True},
            headers=b_hdr,
        )
        assert r_toc_b.status_code == 403

        # Pastor A creates a PRIVATE plan with a private_note and a snapshot
        r_gen = client.post(
            "/api/lecture/plans/generate",
            json={"doc_id": doc_id, "is_shared": False, "use_ai": False},
            headers=a_hdr,
        )
        assert r_gen.status_code == 200
        plan = r_gen.json()["plan"]
        plan_id = plan["id"]
        first_blk_id = plan["blocks"][0]["id"]
        secret = "SECRET_PRIVATE_NOTE_7711"

        blocks = [
            *plan["blocks"],
            {"id": "priv_1", "type": "private_note", "title": "사적 메모", "body": secret, "minutes": 0, "private": True},
        ]
        assert client.patch(f"/api/lecture/plans/{plan_id}/blocks", json={"blocks": blocks}, headers=a_hdr).status_code == 200
        r_snap = client.post(f"/api/lecture/plans/{plan_id}/snapshots", json={"label": "초안"}, headers=a_hdr)
        assert r_snap.status_code == 200
        snap_id = r_snap.json()["snapshot"]["id"]

        # Member B must get 403 on ALL read/write/export/snapshot/fork/ai endpoints for Pastor A's private plan
        assert client.get(f"/api/lecture/plans/{plan_id}", headers=b_hdr).status_code == 403
        assert client.get(f"/api/lecture/plans/{plan_id}/export?format=docx", headers=b_hdr).status_code == 403
        assert client.get(f"/api/lecture/plans/{plan_id}/export/docx", headers=b_hdr).status_code == 403
        assert client.get(f"/api/lecture/plans/{plan_id}/handout/html", headers=b_hdr).status_code == 403
        assert client.get(f"/api/lecture/plans/{plan_id}/kakao", headers=b_hdr).status_code == 403
        assert client.get(f"/api/lecture/plans/{plan_id}/infographic/html", headers=b_hdr).status_code == 403
        assert client.get(f"/api/lecture/plans/{plan_id}/snapshots", headers=b_hdr).status_code == 403
        assert client.post(f"/api/lecture/plans/{plan_id}/snapshots", json={"label": "x"}, headers=b_hdr).status_code == 403
        assert client.post(f"/api/lecture/plans/{plan_id}/snapshots/{snap_id}/restore", headers=b_hdr).status_code == 403
        assert client.post(f"/api/lecture/plans/{plan_id}/fork", json={}, headers=b_hdr).status_code == 403
        assert client.post(f"/api/lecture/plans/{plan_id}/clone", headers=b_hdr).status_code == 403
        assert client.post(
            f"/api/lecture/plans/{plan_id}/blocks/{first_blk_id}/ai-refine",
            json={"action": "add_questions", "use_ai": False},
            headers=b_hdr,
        ).status_code == 403
        assert client.post(
            f"/api/lecture/plans/{plan_id}/transform-density",
            json={"density": "outline", "use_ai": False},
            headers=b_hdr,
        ).status_code == 403
        assert client.post(f"/api/lecture/plans/{plan_id}/infographic/illustrate", headers=b_hdr).status_code == 403

        # Create a collaboration group, share plan with that group, and add Member B
        grp = app.state.db.create_group("교육국", "교재 공유", "pastor_a", "목사A")
        assert client.patch(
            f"/api/lecture/plans/{plan_id}",
            json={"group_id": grp["id"], "is_shared": False},
            headers=a_hdr,
        ).status_code == 200
        app.state.db.add_group_member(grp["id"], "member_b", "팀원B", role="member")

        # Now _user_group_ids works: Member B can READ the group-shared plan and snapshots WITHOUT private_note!
        r_read_b = client.get(f"/api/lecture/plans/{plan_id}", headers=b_hdr)
        assert r_read_b.status_code == 200
        assert secret not in str(r_read_b.json()["plan"]["blocks"])

        r_snaps_b = client.get(f"/api/lecture/plans/{plan_id}/snapshots", headers=b_hdr)
        assert r_snaps_b.status_code == 200
        assert secret not in str(r_snaps_b.json()["snapshots"])

        # Member B still CANNOT mutate Pastor A's group-shared plan
        assert client.post(f"/api/lecture/plans/{plan_id}/snapshots", json={"label": "bad"}, headers=b_hdr).status_code == 403
        assert client.post(
            f"/api/lecture/plans/{plan_id}/transform-density",
            json={"density": "outline", "use_ai": False},
            headers=b_hdr,
        ).status_code == 403

        # Silent bug fixes: events.publish(**kwargs) and answer_cache.clear() run without error
        from server.lecture_routes import _broadcast
        from server.std_routes import _invalidate_qa_cache_and_notify

        fake_req = SimpleNamespace(app=app)
        _broadcast(fake_req, "test_action", plan_id)
        _invalidate_qa_cache_and_notify(fake_req, "mokpo-sarang-church", "목사A")


def test_query_queue_manager_no_lock_across_yield_and_idempotent_release():
    async def _run():
        q = QueryQueueManager(max_concurrent=1)

        # Acquire first slot
        gen1 = q.wait_turn("t1")
        st1 = await gen1.__anext__()
        assert st1["stage"] == "acquired"
        assert not q._notify_cond.locked()

        # Second waiter yields queued status WITHOUT holding _notify_cond
        gen2 = q.wait_turn("t2")
        st2 = await gen2.__anext__()
        assert st2["stage"] == "queued"
        assert st2["position"] == 1
        assert not q._notify_cond.locked()

        # Double-releasing t1 must NOT decrement _active below 1 (or corrupt waiter slot)
        await q.release("t1")
        await q.release("t1")
        assert q.status()["active"] == 1
        assert q.status()["queued"] == 0

        # Waiter t2 is woken and acquires cleanly
        st2_next = await gen2.__anext__()
        assert st2_next["stage"] == "acquired"
        assert not q._notify_cond.locked()

        await q.release("t2")
        assert q.status()["active"] == 0

        # Cancel a queued waiter cleanly
        gen_hold = q.wait_turn("hold")
        await gen_hold.__anext__()
        gen_cancel = q.wait_turn("cancel_me")
        st_c = await gen_cancel.__anext__()
        assert st_c["stage"] == "queued"
        with pytest.raises(asyncio.CancelledError):
            await gen_cancel.athrow(asyncio.CancelledError)
        assert q.status()["queued"] == 0
        await q.release("hold")
        assert q.status()["active"] == 0

    asyncio.run(_run())


def test_clean_document_ocr_refreshes_fts5(tmp_path: Path):
    db_path = tmp_path / "ocr_fts.db"
    db = Database(db_path=db_path)
    db.ensure_default_notebook()

    dirty = tmp_path / "dirty_ocr.txt"
    # Includes OCR artifact that clean_ocr_text deterministically fixes ("저 12 조" -> "제12조")
    dirty.write_text("저 12 조 총회장은 교회를 대표한다. 고유검색어알파\n", encoding="utf-8")
    docs = ingest_file(db=db, notebook_id="mokpo-sarang-church", source_path=dirty, title="OCR 테스트", category="교단 헌법", priority=80)
    doc_id = str(docs[0].get("doc_id") or docs[0].get("id"))

    res = clean_document_ocr_in_db(db, doc_id)
    assert res["total_fixes"] >= 1
    assert res["chunks_fixed"] >= 1

    with db.connect() as conn:
        from core.database import fts_join_column

        jcol = fts_join_column(conn)
        fts_rows = conn.execute(
            f"SELECT c.id AS chunk_id, c.content FROM chunks_fts "
            f"JOIN chunks c ON c.id = chunks_fts.{jcol} WHERE c.doc_id = ? AND chunks_fts MATCH ?",
            (doc_id, "고유검색어알파"),
        ).fetchall()
        assert len(fts_rows) == 1
        assert "제12조" in fts_rows[0]["content"]


def test_get_data_dir_thread_safe(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path / "shared_data"))
    results: list[Path] = []
    errors: list[Exception] = []

    def _worker():
        try:
            for _ in range(25):
                results.append(get_data_dir())
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=_worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors
    assert len(set(results)) == 1
    assert results[0] == (tmp_path / "shared_data").resolve()


def test_sqlite_health_distinguishes_locked_from_corrupt(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "locked_test.db"
    db = Database(db_path=db_file)
    wal_file = Path(f"{db_file}-wal")
    wal_file.write_bytes(b"simulated_wal")

    orig_connect = sqlite3.connect

    def _locked_connect(path, *args, **kwargs):
        if Path(path) == db_file:
            raise sqlite3.OperationalError("database is locked")
        return orig_connect(path, *args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", _locked_connect)
    assert Database._check_sqlite_health(db_file) == "locked"
    # _ensure_healthy_db_file must NOT quarantine the DB or touch WAL sidecar when locked
    db._ensure_healthy_db_file()
    assert db_file.exists()
    assert wal_file.exists()


# ── Batch B Regression Tests (Exporters, AI Illustration, Blanks, Course Sync) ──

def test_lecture_hwpx_is_valid_ksx6101_package(tmp_path: Path, monkeypatch):
    import xml.etree.ElementTree as ET
    import zipfile

    from core.lecture_export import export_lecture_hwpx

    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path / "data"))
    plan = {
        "id": "lec_hwpx_check",
        "title": "한컴 규격 검증 강의",
        "doc_title": "테스트 교재",
        "page_start": 1,
        "page_end": 5,
        "duration_minutes": 45,
        "updated_at": "2026-12-23T00:00:00+09:00",
        "blocks": [
            {"id": "b1", "type": "scripture", "title": "핵심 본문", "body": "요한복음 3장 16절 말씀입니다.", "minutes": 10},
            {"id": "b2", "type": "discussion", "title": "나눔 질문", "body": "가장 와닿은 은혜는 무엇인가요?", "minutes": 15},
            {"id": "b3", "type": "thesis", "title": "교리 정리", "body": "소그룹 가이드에서 제외되어야 함", "minutes": 15},
        ],
    }
    hwpx_path = export_lecture_hwpx(plan, variant="group_guide")
    expected_entries = {
        "mimetype",
        "version.xml",
        "META-INF/container.xml",
        "META-INF/manifest.xml",
        "Contents/content.hpf",
        "Contents/header.xml",
        "Contents/section0.xml",
    }
    with zipfile.ZipFile(hwpx_path, "r") as zf:
        names = set(zf.namelist())
        assert expected_entries.issubset(names), f"Missing HWPX entries: {expected_entries - names}"
        version_xml = zf.read("version.xml").decode("utf-8")
        assert 'targetApplication="WORDPROCESSOR"' in version_xml
        assert "tagetApplication" not in version_xml
        header_xml = zf.read("Contents/header.xml").decode("utf-8")
        assert "<hh:styles" in header_xml
        sec_xml = zf.read("Contents/section0.xml").decode("utf-8")
        assert "교리 정리" not in sec_xml
        assert "01. 핵심 본문" in sec_xml
        assert "02. 나눔 질문" in sec_xml
        # Ensure all XML entries parse cleanly
        for entry in expected_entries - {"mimetype"}:
            ET.fromstring(zf.read(entry))


def test_lecture_pptx_pagination_korean_labels_ea_font_and_adjacent_notes(tmp_path: Path, monkeypatch):
    from pptx import Presentation

    from core.lecture_export import export_lecture_pptx

    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path / "data"))
    long_body = ("이 단락은 길어도 절대로 잘리지 않고 다음 슬라이드로 이어져야 합니다. " * 22).strip()
    marker_tail = "끝문장_보존_확인_9988"
    long_body = f"{long_body} {marker_tail}"
    priv_1 = "PRIVATE_NOTE_FOR_BLOCK_1"
    priv_2 = "PRIVATE_NOTE_FOR_BLOCK_2"
    plan = {
        "id": "lec_pptx_v61",
        "title": "PPTX 품질 검증",
        "doc_title": "테스트 교재",
        "page_start": 1,
        "page_end": 10,
        "duration_minutes": 50,
        "updated_at": "2026-12-23T00:00:00+09:00",
        "blocks": [
            {"id": "b1", "type": "thesis", "title": "긴 핵심 명제", "quote": "인용문입니다.", "body": long_body, "minutes": 20},
            {"id": "n1", "type": "private_note", "title": "1번 뒤 메모", "body": priv_1, "minutes": 0, "private": True},
            {"id": "b2", "type": "application", "title": "실천 적용", "body": "이번 주 실천할 한 걸음입니다.", "minutes": 10},
            {"id": "n2", "type": "private_note", "title": "2번 뒤 메모", "body": priv_2, "minutes": 0, "private": True},
        ],
    }
    # Default PPTX export excludes private_note from BOTH slide shapes AND speaker notes (P0-04)
    pptx_path = export_lecture_pptx(plan, theme="sanctuary_dark")
    prs = Presentation(str(pptx_path))
    # Must paginate long block into >=2 continuation slides (+ cover + b2 >= 4 slides total)
    assert len(prs.slides) >= 4
    all_shape_text = "\n".join(sh.text for sl in prs.slides for sh in sl.shapes if sh.has_text_frame)
    all_notes_text = "\n".join(sl.notes_slide.notes_text_frame.text for sl in prs.slides if sl.has_notes_slide)
    assert marker_tail in all_shape_text
    assert "THESIS" not in all_shape_text
    assert "핵심 명제" in all_shape_text
    assert priv_1 not in all_shape_text and priv_2 not in all_shape_text
    assert priv_1 not in all_notes_text and priv_2 not in all_notes_text
    # Check East Asian font tag <a:ea> exists in slide XML
    slide_xml = prs.slides[1]._element.xml
    assert "a:ea" in slide_xml

    # Explicit opt-in include_private_notes=True keeps priv_1/priv_2 off slide shapes & attaches to adjacent speaker notes
    pptx_optin = export_lecture_pptx(plan, theme="sanctuary_dark", include_private_notes=True)
    prs_optin = Presentation(str(pptx_optin))
    optin_shape_text = "\n".join(sh.text for sl in prs_optin.slides for sh in sl.shapes if sh.has_text_frame)
    assert priv_1 not in optin_shape_text and priv_2 not in optin_shape_text
    # Private note 1 attached to b1's first slide (index 1), private note 2 attached to b2's slide (last)
    assert priv_1 in prs_optin.slides[1].notes_slide.notes_text_frame.text
    assert priv_2 in prs_optin.slides[-1].notes_slide.notes_text_frame.text
    assert priv_1 not in prs_optin.slides[0].notes_slide.notes_text_frame.text


def test_infographic_renders_illustration_sanitizes_css_and_survives_derive():
    from core.infographic import render_infographic_html
    from core.lecture_studio import _make_blank_sentence, derive_aux_from_blocks

    valid_uri = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    evil_uri = "javascript:alert(1)"

    plan = {
        "title": "삽화 검증 강의",
        "doc_title": "교재",
        "page_start": 1,
        "page_end": 2,
        "blocks": [{"id": "b1", "type": "thesis", "title": "핵심", "body": "우리는 [[하나님의은혜]]로 살아갑니다.", "minutes": 5}],
        "infographic": {"template": "academy_quadrant", "illustration_data_uri": valid_uri},
    }
    html_acad = render_infographic_html(plan, template_id="academy_quadrant", illustration_data_uri=valid_uri)
    html_sanc = render_infographic_html(plan, template_id="sanctuary_card", illustration_data_uri=valid_uri)
    html_evil = render_infographic_html(plan, template_id="academy_quadrant", illustration_data_uri=evil_uri)
    assert valid_uri in html_acad
    assert valid_uri in html_sanc
    assert evil_uri not in html_evil

    aux = derive_aux_from_blocks(plan)
    assert aux["infographic"]["illustration_data_uri"] == valid_uri

    # Explicit [[정답]] marker and verb-ending exclusion
    p_blank, ans = _make_blank_sentence("우리는 [[십자가의사랑]]을 깊이 묵상합시다.", "")
    assert ans == "십자가의사랑"
    assert "(          )" in p_blank

    p_blank2, ans2 = _make_blank_sentence("매일 기도와 순종을 생각해보시기 바랍니다", "")
    assert not ans2.endswith(("보시기", "바랍니다", "합시다"))


def test_course_update_syncs_linked_plans_and_detaches_orphans(tmp_path: Path):
    db_path = tmp_path / "course_sync.db"
    Database(db_path=db_path).ensure_default_notebook()
    store = LectureStore(db_path=db_path)

    course = store.create_course({
        "title": "시리즈 동기화 테스트",
        "doc_id": "d1",
        "doc_title": "교재1",
        "curriculum": [
            {"week_no": 1, "title": "1주차", "page_start": 1, "page_end": 10, "plan_id": "", "status": "draft"},
            {"week_no": 2, "title": "2주차", "page_start": 11, "page_end": 20, "plan_id": "", "status": "draft"},
        ],
    })
    p1 = store.create_plan({"doc_id": "d1", "doc_title": "교재1", "title": "강의1", "course_id": course["id"], "week_no": 1, "status": "draft"})
    p2 = store.create_plan({"doc_id": "d1", "doc_title": "교재1", "title": "강의2", "course_id": course["id"], "week_no": 2, "status": "draft"})

    # Keep p2 moved to week 1 (confirmed) and remove p1 (merge/delete orphan scenario)
    store.update_course(course["id"], {
        "curriculum": [
            {"week_no": 1, "title": "통합 1주차", "page_start": 1, "page_end": 20, "plan_id": p2["id"], "status": "confirmed", "scheduled_date": "2027-02-01"},
        ]
    })
    p1_after = store.get_plan(p1["id"])
    p2_after = store.get_plan(p2["id"])
    assert p1_after is not None and p1_after["course_id"] == ""
    with store.connect() as conn:
        raw_wk = conn.execute("SELECT week_no FROM lecture_plans WHERE id = ?", (p1["id"],)).fetchone()["week_no"]
    assert raw_wk == 0
    assert p2_after is not None and p2_after["week_no"] == 1 and p2_after["status"] == "confirmed" and p2_after["scheduled_date"] == "2027-02-01"

