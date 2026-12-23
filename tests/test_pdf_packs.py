from __future__ import annotations

import json
import time
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient

from core.config import APP_VERSION
from core.database import Database
from server.main import app
from server.pdf_packs import (
    DEFAULT_CHURCH_PACKS,
    InvalidPackCodeError,
    create_encrypted_pack_from_pdf,
    decrypt_pack_bytes,
    encrypt_pack_bytes,
    export_document_to_encrypted_pack,
    get_pending_pack_requests,
    import_decrypted_pack_into_db,
    normalize_pack_code,
)

ROOT = Path(__file__).resolve().parent.parent


def _make_sample_pdf(path: Path, text_pages: list[str]) -> Path:
    doc = pymupdf.open()
    try:
        for txt in text_pages:
            page = doc.new_page(width=595, height=842)
            page.insert_text((72, 96), txt, fontsize=12)
        doc.save(str(path))
    finally:
        doc.close()
    return path


def test_pack_authenticated_encryption_roundtrip_and_tamper_rejection() -> None:
    payload = b"PK\x03\x04mock-zip-payload-" + (b"church-admin-qa" * 400)
    code = "a1-목포사랑의교회-테스트2026"
    enc = encrypt_pack_bytes(payload, code)

    # Exact code (and ASCII-case / whitespace variant) decrypts identically
    assert decrypt_pack_bytes(enc, code) == payload
    assert decrypt_pack_bytes(enc, "  A1-목포사랑의교회-테스트2026  ") == payload
    assert normalize_pack_code(" A2-목포사랑의교회-샘플테스트 ") == "a2-목포사랑의교회-샘플테스트"

    # Wrong code is rejected via HMAC authentication
    with pytest.raises(InvalidPackCodeError):
        decrypt_pack_bytes(enc, "a1-목포사랑의교회-틀린코드")

    # Tampered ciphertext byte is rejected via HMAC authentication
    tampered = bytearray(enc)
    tampered[-5] ^= 0xFF
    with pytest.raises(InvalidPackCodeError):
        decrypt_pack_bytes(bytes(tampered), code)


def test_preindexed_pack_export_and_instant_import_into_empty_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src_data = tmp_path / "src_data"
    dst_data = tmp_path / "dst_data"
    packs_dir = tmp_path / "packs"
    src_data.mkdir()
    dst_data.mkdir()
    packs_dir.mkdir()

    # Build source DB with a sample PDF, pages, chunks, forms, and cross-references
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(src_data))
    src_db = Database(db_path=src_data / "church_search.db")
    src_db.ensure_default_notebook()
    pdf_file = _make_sample_pdf(
        src_data / "notebooks" / "mokpo-sarang-church" / "docs" / "sample_bylaws.pdf"
        if False
        else tmp_path / "sample_bylaws.pdf",
        ["Article 10 Elder election quorum and procedure", "Form 1 Application for baptism"],
    )
    doc_dir = src_data / "notebooks" / "mokpo-sarang-church" / "docs"
    doc_dir.mkdir(parents=True, exist_ok=True)
    stored_pdf = doc_dir / "sample_bylaws.pdf"
    stored_pdf.write_bytes(pdf_file.read_bytes())

    doc_id = "doc_pack_test_01"
    src_db.upsert_document(
        {
            "id": doc_id,
            "notebook_id": "mokpo-sarang-church",
            "title": "목포사랑의교회 정관 테스트",
            "original_filename": "sample_bylaws.pdf",
            "stored_path": "notebooks/mokpo-sarang-church/docs/sample_bylaws.pdf",
            "file_type": "pdf",
            "category": "개교회 정관",
            "priority": 90,
            "page_count": 2,
            "ocr_pages": 0,
            "total_chars": 90,
            "is_pinned_default": 1,
            "status": "ready",
        }
    )
    src_db.replace_document_content(
        doc_id,
        "mokpo-sarang-church",
        pages=[
            {"page_no": 1, "text": "제10조 장로 임직 및 피택 절차는 제12조를 준용한다.", "is_ocr": 0},
            {"page_no": 2, "text": "[서식 제1호] 학습세례 신청서 양식 및 제출 안내", "is_ocr": 0},
        ],
        chunks=[
            {
                "page_start": 1,
                "page_end": 1,
                "heading": "제10조 장로 임직",
                "section_path": "제2장 직원 > 제10조 장로 임직",
                "content": "제10조 장로 임직 및 피택 절차는 제12조를 준용한다.",
                "chunk_type": "clause",
            },
            {
                "page_start": 2,
                "page_end": 2,
                "heading": "서식 제1호 학습세례 신청서",
                "section_path": "부록 > 서식 제1호",
                "content": "[서식 제1호] 학습세례 신청서 양식 및 제출 안내",
                "chunk_type": "form",
            },
        ],
    )
    src_db.replace_document_forms(
        doc_id,
        "mokpo-sarang-church",
        [
            {
                "id": "form_test_01",
                "title": "학습세례 신청서",
                "category": "행정 서식",
                "form_type": "pdf_page",
                "page_start": 2,
                "page_end": 2,
                "has_table": 1,
                "sample_text": "성명 / 생년월일 / 구역",
                "fields": [{"key": "name", "label": "성명", "type": "text"}],
            }
        ],
    )

    unlock_code = "a2-목포사랑의교회-정관테스트"
    entry = export_document_to_encrypted_pack(
        src_db,
        doc_id=doc_id,
        pack_id="a2",
        code=unlock_code,
        out_dir=packs_dir,
        download_base_url="https://example.com/packs",
        optimize_scanned=False,
    )
    src_db.close_pooled_connections()

    # Catalog metadata MUST NEVER contain the plaintext unlock code
    catalog_txt = (packs_dir / "pdf-catalog.json").read_text(encoding="utf-8")
    assert unlock_code not in catalog_txt
    assert entry["pack_id"] == "a2"
    assert entry["page_count"] == 2
    assert entry["form_count"] == 1

    # Import into a brand-new completely EMPTY destination DB
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(dst_data))
    dst_db = Database(db_path=dst_data / "church_search.db")
    dst_db.ensure_default_notebook()
    assert dst_db.list_documents("mokpo-sarang-church") == []

    enc_bytes = (packs_dir / entry["filename"]).read_bytes()
    with pytest.raises(InvalidPackCodeError):
        decrypt_pack_bytes(enc_bytes, "a2-wrong-code")

    plain_zip = decrypt_pack_bytes(enc_bytes, unlock_code)
    res = import_decrypted_pack_into_db(dst_db, plain_zip, notebook_id="mokpo-sarang-church")
    assert res["doc_id"] == doc_id
    assert res["page_count"] == 2
    assert res["form_count"] == 1

    docs = dst_db.list_documents("mokpo-sarang-church")
    assert len(docs) == 1
    assert docs[0]["title"] == "목포사랑의교회 정관 테스트"

    # Verify full Engine v4.0 retrieval works immediately with zero OCR!
    from core.retriever import retrieve

    ret = retrieve(dst_db, "mokpo-sarang-church", "장로 임직 피택 절차", doc_ids=[doc_id])
    assert len(ret.chunks) >= 1
    assert "제10조" in ret.chunks[0]["content"]

    forms = dst_db.list_forms("mokpo-sarang-church")
    assert len(forms) == 1
    assert forms[0]["title"] == "학습세례 신청서"
    dst_db.close_pooled_connections()


def test_raw_pdf_pack_create_and_import_and_api_routes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data_dir = tmp_path / "app_data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(data_dir))

    # Create a standalone raw PDF (5th document added later by admin)
    raw_pdf = _make_sample_pdf(
        tmp_path / "new_manual_2026.pdf",
        ["2026 Church Office Manual: Weekly vehicle reservation rule."],
    )
    packs_dir = data_dir / "packs"
    packs_dir.mkdir(parents=True, exist_ok=True)
    code_a5 = "a5-목포사랑의교회-차량규정2026"
    entry = create_encrypted_pack_from_pdf(
        raw_pdf,
        pack_id="a5",
        code=code_a5,
        title="2026 차량 운영 매뉴얼",
        category="행정·실무 규정",
        out_dir=packs_dir,
        download_base_url="",
        optimize_scanned=False,
    )
    assert entry["pack_id"] == "a5"

    # Also test installer handoff UTF-8 pending_pdf_packs.json
    pending_file = data_dir / "pending_pdf_packs.json"
    pending_file.write_text(
        json.dumps({"catalog_url": "", "items": [{"pack_id": "a5", "code": code_a5}]}, ensure_ascii=False),
        encoding="utf-8-sig",
    )
    loaded_pending = get_pending_pack_requests(data_dir)
    assert loaded_pending is not None
    assert loaded_pending["items"][0]["code"] == code_a5

    # Swap app.state.db temporarily to isolated empty DB & test FastAPI /api/packs routes
    test_db = Database(db_path=data_dir / "church_search.db")
    test_db.ensure_default_notebook()
    old_db = getattr(app.state, "db", None)
    try:
        with TestClient(app) as client:
            app.state.db = test_db
            r_login = client.post("/api/auth/login", json={"pin": "0000", "label": "관리자"})
            assert r_login.status_code == 200
            # 1) Hosted catalog serves metadata safely without unlock codes
            r_cat = client.get("/api/packs/catalog")
            assert r_cat.status_code == 200
            cat_body = r_cat.json()
            assert len(cat_body["packs"]) == 1
            assert code_a5 not in r_cat.text

            # 2) Remote catalog (using local hosted fallback / local file) sees pending installer request
            r_rem = client.get("/api/packs/remote-catalog", params={"notebook_id": "mokpo-sarang-church", "url": "http://127.0.0.1:9/unreachable"})
            assert r_rem.status_code == 200
            rem_body = r_rem.json()
            assert rem_body["ok"] is True
            assert rem_body["fallback_local"] is True
            assert rem_body["pending_installer_request"]["items"][0]["pack_id"] == "a5"

            # 3) Wrong code download returns job error
            r_bad = client.post(
                "/api/packs/download",
                json={
                    "notebook_id": "mokpo-sarang-church",
                    "catalog_url": "http://127.0.0.1:9/unreachable",
                    "items": [{"pack_id": "a5", "code": "a5-잘못된코드"}],
                },
            )
            assert r_bad.status_code == 200
            bad_jid = r_bad.json()["job_id"]
            for _ in range(40):
                st = client.get(f"/api/jobs/{bad_jid}").json()
                if st["status"] in ("done", "error"):
                    break
                time.sleep(0.05)
            assert st["status"] == "error"
            assert st["results"][0]["status"] == "wrong_code"

            # 4) Correct code downloads, decrypts, ingests, and clears pending_pdf_packs.json!
            r_ok = client.post(
                "/api/packs/download",
                json={
                    "notebook_id": "mokpo-sarang-church",
                    "catalog_url": "http://127.0.0.1:9/unreachable",
                    "items": [{"pack_id": "a5", "code": code_a5}],
                },
            )
            assert r_ok.status_code == 200
            ok_jid = r_ok.json()["job_id"]
            for _ in range(80):
                st = client.get(f"/api/jobs/{ok_jid}").json()
                if st["status"] in ("done", "error"):
                    break
                time.sleep(0.08)
            assert st["status"] == "done", f"Unexpected job state: {st}"
            assert st["results"][0]["status"] == "ok"
            assert not pending_file.exists()

            docs = test_db.list_documents("mokpo-sarang-church")
            assert len(docs) == 1
            assert docs[0]["title"] == "2026 차량 운영 매뉴얼"

            # 5) Admin 1-click publish a6 via multipart upload + delete hosted pack
            with raw_pdf.open("rb") as fh:
                r_pub = client.post(
                    "/api/packs/publish",
                    data={
                        "pack_id": "a6",
                        "code": "a6-목포사랑의교회-새문서2026",
                        "title": "2026 새 규정",
                        "category": "일반 자료",
                        "sync_github": "false",
                    },
                    files={"file": ("new_manual_2026.pdf", fh, "application/pdf")},
                )
            assert r_pub.status_code == 200
            assert r_pub.json()["entry"]["pack_id"] == "a6"

            r_del = client.delete("/api/packs/hosted/a6")
            assert r_del.status_code == 200
    finally:
        if old_db is not None:
            app.state.db = old_db
        test_db.close_pooled_connections()


def test_no_plaintext_unlock_codes_committed_and_installer_v460_ready() -> None:
    # Ensure git-tracked source code NEVER embeds the church's plaintext unlock codes
    for spec in DEFAULT_CHURCH_PACKS:
        assert "code" not in spec
        assert spec["code_prefix"].startswith("a")

    pdf_packs_src = (ROOT / "server" / "pdf_packs.py").read_text(encoding="utf-8")
    iss_src = (ROOT / "packaging" / "windows" / "installer.iss").read_text(encoding="utf-8-sig")
    local_codes_file = ROOT / "data" / "pdf_pack_codes.local.json"
    if local_codes_file.exists():
        local_codes = json.loads(local_codes_file.read_text(encoding="utf-8-sig"))
        for secret_code in local_codes.values():
            assert secret_code not in pdf_packs_src
            assert secret_code not in iss_src

    assert f"AppVersion={APP_VERSION}" in iss_src
    assert "PdfSelectPage" in iss_src
    assert "PdfCodePage" in iss_src
    assert "SaveStringsToUTF8File" in iss_src
    assert "pending_pdf_packs.json" in iss_src
    assert "notebooks\\*" not in iss_src


def test_mobile_host_startup_toggle_and_api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import types
    import server.tunnel as tunnel_mod
    from server.tunnel import get_windows_startup_status, set_windows_startup_enabled

    fake_appdata = tmp_path / "roaming"
    monkeypatch.setenv("APPDATA", str(fake_appdata))

    # Isolate Windows HKCU Run registry in memory so tests never mutate the real OS startup entry
    fake_reg: dict[str, str] = {}

    class _FakeKey:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    fake_winreg = types.SimpleNamespace(
        HKEY_CURRENT_USER=0,
        KEY_READ=1,
        KEY_SET_VALUE=2,
        REG_SZ=1,
        OpenKey=lambda *a, **kw: _FakeKey(),
        CreateKey=lambda *a, **kw: _FakeKey(),
        QueryValueEx=lambda _k, name: (fake_reg[name], 1) if name in fake_reg else (_ for _ in ()).throw(OSError("missing")),
        SetValueEx=lambda _k, name, _r, _t, val: fake_reg.__setitem__(name, val),
        DeleteValue=lambda _k, name: fake_reg.pop(name, None) if name in fake_reg else (_ for _ in ()).throw(FileNotFoundError()),
    )
    monkeypatch.setitem(__import__("sys").modules, "winreg", fake_winreg)
    monkeypatch.setattr(tunnel_mod, "_windows_startup_status_registry", lambda: bool(fake_reg.get(tunnel_mod._STARTUP_REG_NAME)))

    st0 = get_windows_startup_status()
    assert st0["supported"] is True
    assert st0["enabled"] is False

    # Simulate Inno Setup .lnk already existing -> detected and cleanly removed when toggled off
    startup_dir = fake_appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    startup_dir.mkdir(parents=True, exist_ok=True)
    fake_lnk = startup_dir / "목포사랑의교회 행정Q&A.lnk"
    fake_lnk.write_bytes(b"lnk")
    assert get_windows_startup_status()["enabled"] is True

    off_res = set_windows_startup_enabled(False)
    assert off_res["ok"] is True
    assert off_res["enabled"] is False
    assert not fake_lnk.exists()

    # Toggle ON via FastAPI endpoint /api/admin/network/mobile-host
    data_dir = tmp_path / "mobile_host_data"
    data_dir.mkdir()
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(data_dir))
    test_db = Database(db_path=data_dir / "church_search.db")
    test_db.ensure_default_notebook()
    old_db = getattr(app.state, "db", None)
    try:
        with TestClient(app) as client:
            app.state.db = test_db
            assert client.post("/api/auth/login", json={"pin": "0000", "label": "관리자"}).status_code == 200
            r_on = client.put(
                "/api/admin/network/mobile-host",
                json={"windows_startup": True, "keep_tray_on_close": True},
            )
            assert r_on.status_code == 200
            body = r_on.json()
            assert body["windows_startup"]["enabled"] is True
            assert body["keep_tray_on_close"] is True
            assert tunnel_mod._STARTUP_REG_NAME in fake_reg
            assert not (startup_dir / "목포사랑의교회 행정Q&A.vbs").exists()

            r_off = client.put(
                "/api/admin/network/mobile-host",
                json={"windows_startup": False, "keep_tray_on_close": False},
            )
            assert r_off.status_code == 200
            assert r_off.json()["windows_startup"]["enabled"] is False
            assert r_off.json()["keep_tray_on_close"] is False
    finally:
        if old_db is not None:
            app.state.db = old_db
        test_db.close_pooled_connections()
