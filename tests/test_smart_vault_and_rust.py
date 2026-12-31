"""Lossless Smart Vault + Pure Rust Native Accelerator verification suite."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.compact_storage import compact_pdf_file, optimize_image_file_to_webp
from core.database import Database
from core.db_pool import shared_pool
from core.smart_vault import (
    deduplicate_data_vault_cas,
    find_rust_vault_binary,
    hash_files_fast,
    verify_vault_integrity,
)
from server.auth import DEFAULT_ADMIN_PIN


def test_rust_sha256_matches_python_exactly(tmp_path: Path) -> None:
    bin_path = find_rust_vault_binary()
    assert bin_path is not None and bin_path.exists(), "Rust lexia-vault release binary should be compiled"

    f1 = tmp_path / "sample_kr.txt"
    f2 = tmp_path / "sample_bin.dat"
    f1.write_text("목포사랑의교회 무손실 스마트 볼트 테스트\n" * 400, encoding="utf-8")
    f2.write_bytes(bytes(range(256)) * 512)

    got_map, accel = hash_files_fast([f1, f2])
    assert accel == "rust_native"
    for fp in (f1, f2):
        exp = hashlib.sha256(fp.read_bytes()).hexdigest()
        got_sha, got_sz = got_map[str(fp)]
        assert got_sha == exp
        assert got_sz == fp.stat().st_size


def test_strict_lossless_image_preserves_jpeg_and_png_resolution(tmp_path: Path) -> None:
    from PIL import Image

    # JPEG must remain untouched under strict_lossless=True
    jpg = tmp_path / "photo.jpg"
    im = Image.new("RGB", (640, 480), color=(40, 90, 140))
    im.save(jpg, format="JPEG", quality=92)
    orig_bytes = jpg.read_bytes()
    out_p, before, after = optimize_image_file_to_webp(jpg, strict_lossless=True)
    assert out_p == jpg and before == after and jpg.read_bytes() == orig_bytes

    # Large PNG should remain exact pixel dimensions even if converted to lossless WebP
    png = tmp_path / "diagram.png"
    im2 = Image.new("RGB", (1800, 1200), color=(240, 240, 235))
    im2.save(png, format="PNG")
    out_png, _b, _a = optimize_image_file_to_webp(png, max_dim=800, strict_lossless=True)
    with Image.open(out_png) as check_im:
        assert check_im.size == (1800, 1200), "strict_lossless must NEVER downscale pixels"


def test_lossless_pdf_compaction_keeps_page_count_and_text(tmp_path: Path) -> None:
    import pymupdf

    pdf = tmp_path / "sample.pdf"
    doc = pymupdf.open()
    for i in range(3):
        page = doc.new_page()
        page.insert_text((72, 72), f"LEXIA lossless test page {i + 1} - content intact.")
    doc.save(str(pdf))
    doc.close()

    def _fp(p: Path) -> tuple[int, str]:
        d = pymupdf.open(str(p))
        try:
            txt = "\n".join(pg.get_text("text") for pg in d)
            return d.page_count, hashlib.sha256(txt.encode("utf-8")).hexdigest()
        finally:
            d.close()

    before_fp = _fp(pdf)
    compact_pdf_file(pdf, verify_lossless=True)
    after_fp = _fp(pdf)
    assert after_fp == before_fp


def test_cas_hardlink_dedup_and_bit_rot_detection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path))
    db = Database(db_path=tmp_path / "church_search.db")
    try:
        d1 = tmp_path / "notebooks" / "nb1" / "docs"
        d2 = tmp_path / "standardization" / "uploads" / "brd1"
        d1.mkdir(parents=True)
        d2.mkdir(parents=True)
        payload = (b"LEXIA-CHURCH-ARCHIVE-CONTENT-" * 600)
        f1 = d1 / "doc_a.bin"
        f2 = d2 / "doc_b.bin"
        f1.write_bytes(payload)
        f2.write_bytes(payload)

        cas = deduplicate_data_vault_cas(db)
        assert cas["ok"] is True
        assert cas["deduped_files"] >= 1
        assert cas["bytes_saved"] >= len(payload)
        assert f1.stat().st_ino == f2.stat().st_ino, "Identical files should share the same CAS inode"
        assert f1.read_bytes() == payload and f2.read_bytes() == payload

        # Integrity OK before corruption
        v1 = verify_vault_integrity(db)
        assert v1["ok"] is True and v1["valid"] == 2 and v1["corrupted_count"] == 0

        # Simulate bit-rot by replacing f2 with altered bytes (break hardlink first)
        f2.unlink()
        f2.write_bytes(b"CORRUPTED-" + payload[10:])
        v2 = verify_vault_integrity(db)
        assert v2["ok"] is False and v2["corrupted_count"] == 1
    finally:
        shared_pool.close_all()


def test_smart_vault_api_routes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path))
    from server.main import create_app

    app = create_app()
    with TestClient(app) as client:
        login = client.post("/api/auth/login", json={"pin": DEFAULT_ADMIN_PIN, "label": "볼트관리자"})
        assert login.status_code == 200

        st = client.get("/api/storage/vault-status")
        assert st.status_code == 200
        assert st.json()["rust_accelerator"]["mode"] == "rust_native"
        assert st.json()["policy"]["strict_lossless"] is True

        opt = client.post("/api/storage/vault-optimize")
        assert opt.status_code == 200
        assert opt.json()["ok"] is True
        assert opt.json()["strict_lossless"] is True
        assert opt.json()["integrity"]["ok"] is True

        ver = client.post("/api/storage/vault-verify")
        assert ver.status_code == 200
        assert ver.json()["ok"] is True
    shared_pool.close_all()
