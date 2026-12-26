"""Milestone 4 Regression & Feature Suite: P0-05/06/07/08/09/11/13/18, Domain 1/4/6/7 Wiring, Sync, Watchtower & Emergency Kit."""
from __future__ import annotations

import base64
import hashlib
import importlib.util
import io
import json
import sqlite3
import zipfile
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import core.config as cfg
from core.config import APP_VERSION, DEFAULT_NOTEBOOK_ID
from core.database import Database
from server.auth import COOKIE_NAME, DEVICE_COOKIE_NAME
from server.emergency_kit import EmergencyKitError, decrypt_lexpack_v2, encrypt_lexpack_v2
from server.main import create_app
from server.pdf_packs import PACK_MAGIC, _derive_keys, _xor_stream, decrypt_pack_bytes, encrypt_pack_bytes
from server.updater import (
    MAX_ZIP_ENTRIES,
    UpdateManager,
    _is_safe_download_url,
    ed25519_generate_keypair,
    sign_manifest,
    validate_and_extract_patch_zip,
    verify_manifest_signature,
)

ROOT = Path(__file__).resolve().parent.parent


def _reset_data_dir(monkeypatch, data_dir: Path) -> None:
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(data_dir))
    cfg._CACHED_DATA_DIR = None
    cfg._CACHED_OVERRIDE = None


def _load_launcher_module():
    spec = importlib.util.spec_from_file_location("launcher_m4_test", ROOT / "packaging" / "windows" / "launcher.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ── P0-05 & P0-13: Loopback Default, LAN Default-PIN 403, QR Pairing, Device Revoke, Origin CSRF ──
def test_p0_05_p0_13_lan_pin_policy_qr_pairing_device_revoke_and_csrf(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "data"
    _reset_data_dir(monkeypatch, data_dir)
    app = create_app(db_path=data_dir / "m4_sec.db")

    # 1. Real non-loopback LAN client: GET /api/auth/me returns 200 {"authenticated": false}
    with TestClient(app, base_url="http://127.0.0.1:17865", client=("192.168.0.77", 51001)) as lan_cli:
        r_me = lan_cli.get("/api/auth/me")
        assert r_me.status_code == 200
        assert r_me.json()["authenticated"] is False
        # Attempting PIN login from real LAN while default PINs are active MUST fail with 403!
        r_login_blocked = lan_cli.post("/api/auth/login", json={"pin": "0000", "label": "외부기기"})
        assert r_login_blocked.status_code == 403

    # 2. Loopback admin client: security headers, token/device_id issuance, LAN opt-in blocked until PIN changed
    with TestClient(app, base_url="http://127.0.0.1:17865", client=("127.0.0.1", 51002)) as local_cli:
        r_login = local_cli.post("/api/auth/login", json={"pin": "0000", "label": "관리자PC"})
        assert r_login.status_code == 200
        lj = r_login.json()
        assert lj["token"]
        assert lj["device_id"].startswith("dev_")
        assert DEVICE_COOKIE_NAME in r_login.cookies
        assert "content-security-policy" in {k.lower() for k in r_login.headers}
        assert r_login.headers.get("x-content-type-options") == "nosniff"
        assert r_login.headers.get("x-frame-options") == "SAMEORIGIN"

        # LAN opt-in blocked while default PINs remain
        r_lan_block = local_cli.put("/api/admin/network/mobile-host", json={"lan_opt_in": True})
        assert r_lan_block.status_code == 403

        # Origin/Referer CSRF check on cookie-authenticated mutation
        r_csrf_bad_origin = local_cli.post(
            "/api/notebooks",
            json={"name": "악성노트북"},
            headers={"Origin": "https://evil.example.com"},
        )
        assert r_csrf_bad_origin.status_code == 403
        r_csrf_bad_fetch = local_cli.post(
            "/api/notebooks",
            json={"name": "악성노트북"},
            headers={"Sec-Fetch-Site": "cross-site"},
        )
        assert r_csrf_bad_fetch.status_code == 403
        # Same-origin succeeds
        r_csrf_ok = local_cli.post(
            "/api/notebooks",
            json={"name": "정상노트북"},
            headers={"Origin": "http://127.0.0.1:17865"},
        )
        assert r_csrf_ok.status_code == 200

        # Change default PINs -> now LAN opt-in & real LAN logins are permitted
        r_pin = local_cli.put(
            "/api/admin/pins",
            json={"member_pin": "5678", "admin_pin": "9876", "revoke_existing": False},
        )
        assert r_pin.status_code == 200
        assert r_pin.json()["is_default_pin"] is False
        assert local_cli.put("/api/admin/network/mobile-host", json={"lan_opt_in": True}).status_code == 200

        # Create 1-time QR pairing token
        r_qr = local_cli.post("/api/auth/qr-pair/create", json={"role": "member", "label": "태블릿서기"})
        assert r_qr.status_code == 200
        qr_data = r_qr.json()
        pair_code = qr_data["code"]
        assert qr_data["qr_data_url"].startswith("data:image/png;base64,")
        assert qr_data["qr_data_uri"] == qr_data["qr_data_url"]
        assert qr_data["pair_url"] and qr_data["qr_url"] == qr_data["pair_url"]

        # Redeem once from mobile LAN client (testing client_id fallback) -> succeeds + issues device_id & cookie
        with TestClient(app, base_url="http://127.0.0.1:17865", client=("192.168.0.88", 51003)) as mob_cli:
            r_red1 = mob_cli.post(
                "/api/auth/qr-pair/redeem",
                json={"code": pair_code, "device_name": "갤럭시탭", "client_id": "mob_cid_1"},
            )
            assert r_red1.status_code == 200
            mob_data = r_red1.json()
            mob_tok = mob_data["token"]
            mob_dev_id = mob_data["device_id"]
            assert mob_tok and mob_dev_id == "mob_cid_1"

            # Single-use: second redeem MUST fail with 401
            assert mob_cli.post("/api/auth/qr-pair/redeem", json={"code": pair_code}).status_code == 401

            # Authenticated LAN call works & /api/auth/me includes token & device_id
            me_mob = mob_cli.get("/api/auth/me", headers={"Authorization": f"Bearer {mob_tok}"})
            assert me_mob.status_code == 200
            assert me_mob.json()["authenticated"] is True
            assert me_mob.json()["token"]
            assert me_mob.json()["device_id"] == mob_dev_id

        # Admin lists devices & revokes ONLY the mobile device
        devs = local_cli.get("/api/auth/devices").json()["devices"]
        assert any(d["device_id"] == mob_dev_id and not d["revoked"] for d in devs)
        r_del_dev = local_cli.delete(f"/api/auth/devices/{mob_dev_id}")
        assert r_del_dev.status_code == 200

        # Revoked mobile device gets 401 + X-Lexia-Wipe-Offline: 1
        with TestClient(app, base_url="http://127.0.0.1:17865", client=("192.168.0.88", 51004)) as mob_rev:
            r_blocked = mob_rev.get("/api/notebooks", headers={"Authorization": f"Bearer {mob_tok}"})
            assert r_blocked.status_code == 401
            assert r_blocked.headers.get("x-lexia-wipe-offline") == "1"

        # Logout emits X-Lexia-Wipe-Offline: 1
        r_out = local_cli.post("/api/auth/logout")
        assert r_out.status_code == 200
        assert r_out.headers.get("x-lexia-wipe-offline") == "1"

    # Verify launcher bind host logic: default 127.0.0.1, blocked on default PIN, 0.0.0.0 only after PIN change + opt-in
    launcher_mod = _load_launcher_module()
    assert launcher_mod._resolve_bind_host(db_path=data_dir / "m4_sec.db") == "0.0.0.0"
    db_check = Database(data_dir / "m4_sec.db")
    db_check.set_setting("lan_opt_in", "0")
    assert launcher_mod._resolve_bind_host(db_path=data_dir / "m4_sec.db") == "127.0.0.1"
    db_check.close_pooled_connections()


# ── P0-06: Ed25519 Signed Manifest, ZIP Bomb Guard, SSRF URL Check ────────────
def test_p0_06_ed25519_verification_and_zip_bomb_limits(tmp_path: Path, monkeypatch) -> None:
    sk, pk = ed25519_generate_keypair()
    monkeypatch.setenv("LEXIA_UPDATE_PUBLIC_KEY", base64.b64encode(pk).decode("ascii"))

    manifest = {
        "version": "99.0.0",
        "assets": {
            "win_patch_zip": {
                "name": "patch.zip",
                "url": "https://example.com/patch.zip",
                "sha256": "a" * 64,
                "size_bytes": 1234,
            }
        },
    }
    # Unsigned fails closed
    with pytest.raises(RuntimeError, match="서명"):
        verify_manifest_signature(manifest)

    signed = sign_manifest(manifest, sk)
    verify_manifest_signature(signed)

    # Tampered version invalidates signature
    tampered = json.loads(json.dumps(signed))
    tampered["version"] = "99.0.1"
    with pytest.raises(RuntimeError, match="서명"):
        verify_manifest_signature(tampered)

    # Missing SHA-256 in start_download fails closed
    no_sha = json.loads(json.dumps(manifest))
    no_sha["assets"]["win_patch_zip"]["sha256"] = ""
    no_sha_signed = sign_manifest(no_sha, sk)
    import asyncio

    upd = UpdateManager()
    db = Database(tmp_path / "upd.db")
    with pytest.raises(RuntimeError, match="SHA-256"):
        asyncio.run(upd.start_download(db, manifest_override=no_sha_signed))
    db.close_pooled_connections()

    # SSRF redirect URL guard
    assert _is_safe_download_url("https://github.com/org/repo/file.zip") is True
    assert _is_safe_download_url("http://169.254.169.254/latest/meta-data") is False
    assert _is_safe_download_url("file:///C:/Windows/System32") is False

    # ZIP bomb entry count limit
    bomb_zip = tmp_path / "bomb.zip"
    with zipfile.ZipFile(bomb_zip, "w") as zf:
        for i in range(MAX_ZIP_ENTRIES + 5):
            zf.writestr(f"_internal/f_{i}.txt", b"x")
    with pytest.raises(ValueError, match="엔트리"):
        validate_and_extract_patch_zip(bomb_zip, tmp_path / "stage")


# ── P0-07: WebView2 Code Cache & Cache Preserved Across Launches ──────────────
def test_p0_07_webview2_preserves_code_cache_and_http_cache(tmp_path: Path) -> None:
    mod = _load_launcher_module()
    prof = tmp_path / "webview2_profile"
    default_dir = prof / "EBWebView" / "Default"
    sw_file = default_dir / "Service Worker" / "ScriptCache" / "sw.bin"
    cc_file = default_dir / "Code Cache" / "js" / "bundle.code"
    hc_file = default_dir / "Cache" / "Cache_Data" / "data_0"
    for f in (sw_file, cc_file, hc_file):
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"cached_bytes")

    # First launch: version marker missing -> Service Worker cleared once, Code Cache & Cache PRESERVED
    mod._clean_stale_webview_service_worker(prof)
    assert not (default_dir / "Service Worker").exists()
    assert cc_file.exists(), "Code Cache MUST be preserved!"
    assert hc_file.exists(), "HTTP Cache MUST be preserved!"

    # Second launch on SAME version: even Service Worker stays intact!
    sw_file.parent.mkdir(parents=True, exist_ok=True)
    sw_file.write_bytes(b"fresh_sw")
    mod._clean_stale_webview_service_worker(prof)
    assert sw_file.exists(), "Service Worker should not be wiped when version marker matches!"
    assert cc_file.exists() and hc_file.exists()


# ── P0-08, P0-11 & Domain 1 Wiring: KeyCite, Bbox, Claim Ledger, Partial Cache Guard, Perf-Stats ──
def test_p0_08_p0_11_domain1_wiring_and_perf_stats(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "data"
    _reset_data_dir(monkeypatch, data_dir)
    app = create_app(db_path=data_dir / "m4_qa.db")

    doc_id = "doc_m4_qa"
    text = "제10조(장로 자격) 시무장로는 만 40세 이상이며 무흠 세례교인으로 7년 이상 경과한 자로 한다."
    bboxes = [{"text": "만 40세 이상이며 무흠 세례교인", "bbox": [0.1, 0.2, 0.6, 0.05]}]

    with TestClient(app, base_url="http://127.0.0.1:17865", client=("127.0.0.1", 52001)) as client:
        assert client.get("/api/auth/me").json()["authenticated"] is True
        db: Database = app.state.db
        db.upsert_document(
            {
                "id": doc_id,
                "notebook_id": DEFAULT_NOTEBOOK_ID,
                "title": "목포사랑의교회 정관",
                "original_filename": "bylaw.txt",
                "stored_path": "",
                "file_type": "txt",
                "category": "개교회 정관",
                "priority": 90,
                "page_count": 10,
                "ocr_pages": 0,
                "total_chars": len(text),
                "status": "ready",
                "page_offset": 2,
            }
        )
        db.replace_document_content(
            doc_id,
            DEFAULT_NOTEBOOK_ID,
            [{"page_no": 5, "text": text, "is_ocr": True, "has_table": False, "has_form": False, "ocr_bboxes": bboxes}],
            [
                {
                    "page_start": 5,
                    "page_end": 5,
                    "heading": "제10조",
                    "section_path": "제3장 직원",
                    "content": text,
                    "parent_key": "제10조",
                    "context_header": "[목포사랑의교회 정관 | 제10조]",
                    "parent_content": text,
                    "chunk_type": "clause",
                }
            ],
        )

        # Page detail endpoint includes bboxes, page_offset, printed_page, and keycite
        r_pg = client.get(f"/api/documents/{doc_id}/page/5")
        assert r_pg.status_code == 200
        pg = r_pg.json()
        assert pg["page_offset"] == 2
        assert pg["printed_page"] == "3"
        assert pg["bboxes"] == bboxes
        assert pg["keycite"]["status"] in ("valid", "has_proviso", "hierarchy_override", "review_overdue", "superseded")
        assert "server-timing" in {k.lower() for k in r_pg.headers}

        # P0-11: Mock LLM returns unverified number ("만 99세") -> status == "partial"/"unverified" -> MUST NOT be cached!
        llm_calls = {"count": 0}

        async def _mock_partial_then_verified(*args, **kwargs):
            llm_calls["count"] += 1
            if llm_calls["count"] <= 2:
                yield "api:gemini_api", "목포사랑의교회 정관 제10조 p.5에 따라 장로는 만 40세 이상이고 임기는 만 99세까지입니다."
            else:
                yield "api:gemini_api", "목포사랑의교회 정관 제10조 p.5에 따라 장로는 만 40세 이상이고 무흠 세례교인 7년 이상입니다."

        with patch("server.main.stream_cli_with_failover", side_effect=_mock_partial_then_verified):
            r1 = client.post(
                "/api/chat/stream",
                json={"notebook_id": DEFAULT_NOTEBOOK_ID, "query": "시무장로 자격 나이가 어떻게 되나요?", "mode": "strict"},
            )
            assert r1.status_code == 200
            assert app.state.answer_cache.stats()["entries"] == 0, "Partial/unverified answer MUST NOT be cached!"

            # Call 2 still hits LLM (not cache!)
            r2 = client.post(
                "/api/chat/stream",
                json={"notebook_id": DEFAULT_NOTEBOOK_ID, "query": "시무장로 자격 나이가 어떻게 되나요?", "mode": "strict"},
            )
            assert r2.status_code == 200
            assert llm_calls["count"] == 2

            # Call 3 returns verified answer -> NOW cached!
            r3 = client.post(
                "/api/chat/stream",
                json={"notebook_id": DEFAULT_NOTEBOOK_ID, "query": "시무장로 자격 나이가 어떻게 되나요?", "mode": "strict"},
            )
            assert r3.status_code == 200
            assert "claim_ledger" in r3.text
            assert '"keycite":' in r3.text
            assert app.state.answer_cache.stats()["entries"] == 1

            # Call 4 hits cache -> LLM NOT called again, original citations replayed!
            r4 = client.post(
                "/api/chat/stream",
                json={"notebook_id": DEFAULT_NOTEBOOK_ID, "query": "시무장로 자격 나이가 어떻게 되나요?", "mode": "strict"},
            )
            assert r4.status_code == 200
            assert llm_calls["count"] == 3
            assert "cache_hit" in r4.text
            assert doc_id in r4.text

        # /api/internal/perf-stats works cleanly
        r_perf = client.get("/api/internal/perf-stats")
        assert r_perf.status_code == 200
        pj = r_perf.json()
        assert pj["ok"] is True
        assert pj["request_count"] >= 4
        assert pj["cache"]["entries"] == 1


# ── Domain 4, 6 & 7: /api/sync, Watchtower, Twin-Vault, Graph, Annotations, Emergency Kit, .lexpack v2 ──
def test_domain4_6_7_sync_watchtower_twinvault_annotations_and_emergency_kit(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "data"
    _reset_data_dir(monkeypatch, data_dir)
    app = create_app(db_path=data_dir / "m4_ops.db")

    doc_id = "doc_tv_1"

    with TestClient(app, base_url="http://127.0.0.1:17865", client=("127.0.0.1", 52100)) as client:
        assert client.get("/api/auth/me").json()["authenticated"] is True
        db: Database = app.state.db
        db.upsert_document(
            {
                "id": doc_id,
                "notebook_id": DEFAULT_NOTEBOOK_ID,
                "title": "교회 운영 세칙",
                "original_filename": "ops.txt",
                "stored_path": "",
                "file_type": "txt",
                "category": "행정·실무 규정",
                "priority": 80,
                "page_count": 1,
                "total_chars": 40,
                "status": "ready",
            }
        )
        db.replace_document_content(
            doc_id,
            DEFAULT_NOTEBOOK_ID,
            [{"page_no": 1, "text": "제1조 (예산) 제2조를 준용하며 마태복음 5:16을 따른다.", "is_ocr": False, "has_table": False, "has_form": False}],
            [
                {
                    "page_start": 1,
                    "page_end": 1,
                    "heading": "제1조",
                    "section_path": "총칙",
                    "content": "제1조 (예산) 제2조를 준용하며 마태복음 5:16을 따른다.",
                    "parent_key": "제1조",
                    "context_header": "[운영 세칙 | 제1조]",
                    "parent_content": "제1조 (예산) 제2조를 준용하며 마태복음 5:16을 따른다.",
                    "chunk_type": "clause",
                }
            ],
        )

        # 1. Watchtower 5 health traffic lights
        wt = client.get("/api/admin/watchtower")
        assert wt.status_code == 200
        wtj = wt.json()
        assert len(wtj["lights"]) == 5
        assert all("title" in l and "label" in l for l in wtj["lights"])
        assert {l["id"] for l in wtj["lights"]} == {
            "pin_changed",
            "backup_verified",
            "update_signature_valid",
            "network_security",
            "db_integrity",
        }
        assert wtj["overall_status"] == "red"  # default PINs active

        # 2. Annotations CRUD (bbox_json + query delete parity) + Delta Sync
        sync0 = client.get(f"/api/sync?since=0&notebook_id={DEFAULT_NOTEBOOK_ID}").json()
        seq_before = sync0["latest_seq"]

        r_ann = client.post(
            f"/api/documents/{doc_id}/annotations",
            json={"page_no": 1, "quote_selector": "제2조를 준용", "bbox_json": "[0.1, 0.2, 0.3, 0.04]", "color": "brass", "note": "당회 확인"},
        )
        assert r_ann.status_code == 200
        ann_id = r_ann.json()["annotation"]["id"]
        assert r_ann.json()["annotation"]["bbox"] == [0.1, 0.2, 0.3, 0.04]
        anns = client.get(f"/api/documents/{doc_id}/annotations").json()
        assert len(anns) == 1 and anns[0]["note"] == "당회 확인"

        sync1 = client.get(f"/api/sync?since={seq_before}&notebook_id={DEFAULT_NOTEBOOK_ID}").json()
        assert any(e["entity"] == "annotation" and e["entity_id"] == ann_id for e in sync1["events"])

        assert client.delete(f"/api/documents/{doc_id}/annotations?annotation_id={ann_id}").status_code == 200

        # 3. Twin-Vault sync + Triple-Context Graph + Versions
        tv_res = client.post("/api/library/twin-vault/sync", json={"notebook_id": DEFAULT_NOTEBOOK_ID})
        assert tv_res.status_code == 200
        assert tv_res.json()["exported_docs"] >= 1

        graph = client.get(f"/api/library/graph?notebook_id={DEFAULT_NOTEBOOK_ID}").json()
        assert any(n["id"] == doc_id for n in graph["nodes"])
        assert any(n["type"] == "scripture" for n in graph["nodes"])

        vers = client.get(f"/api/documents/{doc_id}/versions").json()
        assert vers["doc_id"] == doc_id

        # 4. Church Vault Emergency Kit Export -> Tamper Fail-Closed -> Valid Restore
        exp = client.post("/api/vault/emergency-kit/export", json={"passphrase": "Church-Vault-2026!"}).json()
        assert exp["ok"] is True
        assert exp["filename"].endswith(".lexpack")
        assert exp["bundle_download_url"] == exp["download_url"]
        assert "LEXIA" in exp["recovery_card_html"]
        assert "data:image/png;base64," in exp["recovery_card_html"]

        dl_kit = client.get(exp["download_url"])
        assert dl_kit.status_code == 200
        kit_bytes = dl_kit.content

        # Wrong passphrase MUST fail with 400
        r_bad_key = client.post(
            "/api/vault/emergency-kit/restore",
            data={"recovery_key": "WRONG-KEY-9999"},
            files={"file": (exp["filename"], kit_bytes, "application/octet-stream")},
        )
        assert r_bad_key.status_code == 400

        # Tampered ciphertext MUST fail with 400
        tampered = bytearray(kit_bytes)
        tampered[-10] ^= 0xAA
        r_tamper = client.post(
            "/api/vault/emergency-kit/restore",
            data={"recovery_key": "Church-Vault-2026!"},
            files={"file": (exp["filename"], bytes(tampered), "application/octet-stream")},
        )
        assert r_tamper.status_code == 400

        # Mutate DB after export, then restore -> original state recovered + quick_check == ok
        db.set_setting("sentinel_after_export", "should_be_wiped_on_restore")
        r_restore = client.post(
            "/api/vault/emergency-kit/restore",
            data={"recovery_key": "Church-Vault-2026!"},
            files={"file": (exp["filename"], kit_bytes, "application/octet-stream")},
        )
        assert r_restore.status_code == 200
        assert r_restore.json()["quick_check"] == "ok"
        assert db.get_setting("sentinel_after_export") is None


def test_lexpack_v2_aead_and_legacy_v1_pack_compatibility() -> None:
    payload = b"LEXIA_TEST_PACK_ARCHIVE_DATA_" * 300
    code = "a1-목포사랑의교회-테스트"
    # v2 AEAD roundtrip
    enc_v2 = encrypt_pack_bytes(payload, code, version=2)
    assert enc_v2.startswith(b"LEXPK02\x00")
    assert decrypt_pack_bytes(enc_v2, code) == payload
    # Direct Emergency Kit v2 AEAD tamper check
    with pytest.raises(EmergencyKitError):
        decrypt_lexpack_v2(enc_v2[:-1] + bytes([enc_v2[-1] ^ 1]), code)

    # v1 legacy compatibility
    enc_v1 = encrypt_pack_bytes(payload, code, version=1)
    assert enc_v1.startswith(PACK_MAGIC)
    assert decrypt_pack_bytes(enc_v1, code) == payload


def test_p0_09_ci_and_android_hardening_guards(tmp_path: Path, monkeypatch) -> None:
    import gzip
    from server.backup import get_backups_dir, restore_backup

    wf = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "test_v110_perf_and_quality.py" in wf
    assert "pytest -q" in wf
    assert "npm run build" in wf

    manifest = (ROOT / "android" / "app" / "src" / "main" / "AndroidManifest.xml").read_text(encoding="utf-8")
    assert 'android:allowBackup="false"' in manifest
    assert 'android:networkSecurityConfig="@xml/network_security_config"' in manifest
    assert 'android:usesCleartextTraffic="true"' not in manifest
    assert 'android:versionName="11.0.0"' in manifest

    nsc = (ROOT / "android" / "app" / "src" / "main" / "res" / "xml" / "network_security_config.xml").read_text(
        encoding="utf-8"
    )
    assert 'cleartextTrafficPermitted="false"' in nsc

    main_java = (
        ROOT / "android" / "app" / "src" / "main" / "java" / "org" / "churchsearch" / "app" / "MainActivity.java"
    ).read_text(encoding="utf-8")
    assert "MIXED_CONTENT_NEVER_ALLOW" in main_java
    assert "setAllowUniversalAccessFromFileURLs(false)" in main_java
    assert "isSafeServerUrl" in main_java

    build_apk_src = (ROOT / "android" / "build_apk.py").read_text(encoding="utf-8")
    assert "churchsearch2026" not in build_apk_src
    assert "LEXIA_ANDROID_KEYSTORE_PASS" in build_apk_src

    dockerfile_src = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "USER lexia" in dockerfile_src

    # Verify backup.restore_backup rejects corrupt backup before touching live DB
    data_dir = tmp_path / "bak_data"
    _reset_data_dir(monkeypatch, data_dir)
    live_db = Database(data_dir / "church_search.db")
    live_db.set_setting("keep_intact", "yes")
    corrupt_bak = get_backups_dir() / "backup_20261225_corrupt.db.gz"
    corrupt_bak.write_bytes(gzip.compress(b"CORRUPT_NOT_SQLITE"))
    with pytest.raises(ValueError, match="SQLite|quick_check"):
        restore_backup(live_db.db_path, corrupt_bak.name)
    assert live_db.get_setting("keep_intact") == "yes"
    live_db.close_pooled_connections()


def test_gate2_shard_a_and_challenger_regressions(tmp_path: Path, monkeypatch) -> None:
    import asyncio
    import httpx
    from scripts.publish_release import write_manifest
    from server.pdf_packs import import_decrypted_pack_into_db
    from server.updater import ed25519_sign

    # 1. Logout + re-login on same browser preserves device_id while invalidating old session;
    #    admin device revocation blocks PIN login on that device_id until QR re-paired.
    data_dir = tmp_path / "auth_data"
    _reset_data_dir(monkeypatch, data_dir)
    app = create_app(db_path=data_dir / "auth_reg.db")
    with TestClient(app, base_url="http://127.0.0.1:17865", client=("127.0.0.1", 52001)) as cli:
        r1 = cli.post("/api/auth/login", json={"pin": "0000", "label": "테스터", "client_id": "cid_a"})
        assert r1.status_code == 200
        d1 = r1.json()
        tok1 = d1["token"]
        dev1 = d1["device_id"]

        # Logout invalidates old token (401 + wipe header), keeps lexia_device_id cookie
        r_out = cli.post("/api/auth/logout")
        assert r_out.status_code == 200
        assert r_out.headers.get("x-lexia-wipe-offline") == "1"
        r_old_tok = cli.get("/api/notebooks", headers={"Authorization": f"Bearer {tok1}"})
        assert r_old_tok.status_code == 401
        assert r_old_tok.headers.get("x-lexia-wipe-offline") == "1"

        # Re-login from same browser preserves device_id
        r2 = cli.post("/api/auth/login", json={"pin": "0000", "label": "테스터", "client_id": "cid_b"})
        assert r2.status_code == 200
        assert r2.json()["device_id"] == dev1
        assert r2.json()["session_id"] != d1["session_id"]

        # Admin device revocation blocks further PIN login with that device_id
        assert cli.delete(f"/api/auth/devices/{dev1}").status_code == 200
        r3 = cli.post("/api/auth/login", json={"pin": "0000", "label": "테스터", "device_id": dev1})
        assert r3.status_code == 401
        assert r3.headers.get("x-lexia-wipe-offline") == "1"

    # 2. Manifest signature stripping bypass: stripping top-level signature MUST fail even if ed25519_sig exists
    sk, pk = ed25519_generate_keypair()
    monkeypatch.setenv("LEXIA_UPDATE_PUBLIC_KEY", base64.b64encode(pk).decode("ascii"))
    sha_hex = "b" * 64
    asset_sig = base64.b64encode(ed25519_sign(sha_hex.encode("ascii"), sk, pk)).decode("ascii")
    stripped_manifest = {
        "version": "99.9.9",
        "assets": {
            "win_patch_zip": {
                "name": "patch.zip",
                "url": "https://example.com/patch.zip",
                "sha256": sha_hex,
                "size_bytes": 123,
                "ed25519_sig": asset_sig,
            }
        },
    }
    with pytest.raises(RuntimeError, match="최상위|signature|서명"):
        verify_manifest_signature(stripped_manifest)

    # 3. SSRF redirect MUST be checked BEFORE hitting redirected internal IP
    visited_urls: list[str] = []

    class _SsrfTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            visited_urls.append(str(request.url))
            return httpx.Response(302, headers={"Location": "http://169.254.169.254/latest/meta-data/"})

    orig_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: orig_async_client(transport=_SsrfTransport(), **{k: v for k, v in kw.items() if k != "transport"}),
    )
    mgr = UpdateManager()
    db_upd = Database(tmp_path / "upd.db")
    db_upd.set_setting("update_channel", "custom")
    db_upd.set_setting("update_custom_url", "https://updates.example.com/update-manifest.json")
    res_upd = asyncio.run(mgr.check_for_updates(db_upd, force=True))
    assert res_upd["ok"] is False
    assert "차단" in res_upd["error"]
    assert all("169.254.169.254" not in u for u in visited_urls)
    db_upd.close_pooled_connections()

    # 4. Pre-indexed pack import uses write_tx and bumps corpus_seq + sync_log
    import gzip
    data_pack = tmp_path / "pack_data"
    _reset_data_dir(monkeypatch, data_pack)
    db_pack = Database(data_pack / "pack.db")
    db_pack.ensure_default_notebook()
    seq_before = db_pack.get_corpus_seq(DEFAULT_NOTEBOOK_ID)
    pack_buf = io.BytesIO()
    with zipfile.ZipFile(pack_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps({"pack_id": "pk_test", "doc_id": "doc_pk1", "title": "규정팩"}))
        zf.writestr("document.pdf", b"%PDF-1.4\n%test\n")
        zf.writestr(
            "index_dump.json.gz",
            gzip.compress(
                json.dumps(
                    {
                        "document": {"title": "규정팩", "file_type": "pdf", "page_count": 1, "total_chars": 12},
                        "pages": [{"page_no": 1, "text": "정관 제1조 목적", "char_count": 10}],
                        "chunks": [{"id": 1, "page_start": 1, "page_end": 1, "content": "정관 제1조 목적"}],
                        "forms": [],
                        "chunk_refs": [],
                    }
                ).encode("utf-8")
            ),
        )
    imp_res = import_decrypted_pack_into_db(db_pack, pack_buf.getvalue(), DEFAULT_NOTEBOOK_ID)
    assert imp_res["mode"] == "preindexed_instant"
    assert db_pack.get_corpus_seq(DEFAULT_NOTEBOOK_ID) == seq_before + 1
    with db_pack.connect() as conn:
        sl = conn.execute(
            "SELECT entity, entity_id, op FROM sync_log WHERE entity_id = 'doc_pk1' ORDER BY seq DESC LIMIT 1"
        ).fetchone()
    assert sl is not None and sl["op"] == "pack_import"
    db_pack.close_pooled_connections()

    # 5. publish_release fail-closed without LEXIA_UPDATE_PRIVATE_KEY when require_signature=True
    monkeypatch.delenv("LEXIA_UPDATE_PRIVATE_KEY", raising=False)
    dummy_zip = tmp_path / "patch.zip"
    dummy_zip.write_bytes(b"PK\x05\x06" + b"\x00" * 18)
    with pytest.raises(RuntimeError, match="LEXIA_UPDATE_PRIVATE_KEY"):
        write_manifest(
            version="11.0.1",
            notes_md="- test",
            repo="owner/repo",
            patch_zip=dummy_zip,
            out_path=tmp_path / "update-manifest.json",
            require_signature=True,
        )

    wf = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "secrets.LEXIA_UPDATE_PRIVATE_KEY" in wf
    main_java = (
        ROOT / "android" / "app" / "src" / "main" / "java" / "org" / "churchsearch" / "app" / "MainActivity.java"
    ).read_text(encoding="utf-8")
    assert "isHttpsOrLocalMdns" in main_java
