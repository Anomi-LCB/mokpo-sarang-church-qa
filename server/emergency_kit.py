"""LEXIA Church Vault Emergency Kit: AES-256-GCM .lexpack v2 Export/Restore + Printable Recovery Card."""
from __future__ import annotations

import asyncio
import ctypes
import ctypes.util
import gzip
import hashlib
import html as _html
import io
import json
import os
import re
import secrets
import shutil
import sqlite3
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

from core.config import APP_NAME, APP_VERSION, get_data_dir, get_exports_dir
from core.church_profile import load_church_profile
from core.database import Database
from core.db_pool import shared_pool
from core.neural_engine import neural_engine
from core.retriever import clear_retrieval_cache
from server.auth import AuthUser, get_client_ip, require_admin
from server.backup import create_backup
from server.tunnel import make_qr_data_uri

LEXPACK_V2_MAGIC = b"LEXPK02\x00"  # 8 bytes
PBKDF2_ROUNDS_V2 = 200_000
MAX_RESTORE_DB_BYTES = 512 * 1024 * 1024  # 512 MB cap
MAX_KIT_ZIP_BYTES = 1024 * 1024 * 1024  # 1 GiB cap

_EVP_CTRL_GCM_SET_IVLEN = 0x9
_EVP_CTRL_GCM_GET_TAG = 0x10
_EVP_CTRL_GCM_SET_TAG = 0x11

_LIBCRYPTO_LOCK_INIT = False
_LIBCRYPTO: Any = None


def _get_libcrypto() -> Any:
    global _LIBCRYPTO, _LIBCRYPTO_LOCK_INIT
    if _LIBCRYPTO_LOCK_INIT:
        return _LIBCRYPTO
    cands: list[str] = []
    if sys.platform == "win32":
        for base in (Path(sys.base_prefix) / "DLLs", Path(sys.prefix) / "DLLs"):
            for name in ("libcrypto-3-x64.dll", "libcrypto-3.dll", "libcrypto-1_1-x64.dll"):
                p = base / name
                if p.exists():
                    cands.append(str(p))
    for name in ("libcrypto.so.3", "libcrypto.so", "libcrypto.dylib", "libcrypto-3-x64.dll", "libcrypto-3.dll"):
        cands.append(name)
    found = ctypes.util.find_library("crypto")
    if found:
        cands.append(found)

    for cand in cands:
        try:
            lib = ctypes.CDLL(cand)
            lib.EVP_aes_256_gcm.restype = ctypes.c_void_p
            lib.EVP_CIPHER_CTX_new.restype = ctypes.c_void_p
            lib.EVP_CIPHER_CTX_free.argtypes = [ctypes.c_void_p]
            lib.EVP_EncryptInit_ex.argtypes = [
                ctypes.c_void_p,
                ctypes.c_void_p,
                ctypes.c_void_p,
                ctypes.c_char_p,
                ctypes.c_char_p,
            ]
            lib.EVP_EncryptUpdate.argtypes = [
                ctypes.c_void_p,
                ctypes.c_char_p,
                ctypes.POINTER(ctypes.c_int),
                ctypes.c_char_p,
                ctypes.c_int,
            ]
            lib.EVP_EncryptFinal_ex.argtypes = [
                ctypes.c_void_p,
                ctypes.c_char_p,
                ctypes.POINTER(ctypes.c_int),
            ]
            lib.EVP_CIPHER_CTX_ctrl.argtypes = [
                ctypes.c_void_p,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_void_p,
            ]
            lib.EVP_DecryptInit_ex.argtypes = [
                ctypes.c_void_p,
                ctypes.c_void_p,
                ctypes.c_void_p,
                ctypes.c_char_p,
                ctypes.c_char_p,
            ]
            lib.EVP_DecryptUpdate.argtypes = [
                ctypes.c_void_p,
                ctypes.c_char_p,
                ctypes.POINTER(ctypes.c_int),
                ctypes.c_char_p,
                ctypes.c_int,
            ]
            lib.EVP_DecryptFinal_ex.argtypes = [
                ctypes.c_void_p,
                ctypes.c_char_p,
                ctypes.POINTER(ctypes.c_int),
            ]
            _LIBCRYPTO = lib
            break
        except Exception:
            continue
    _LIBCRYPTO_LOCK_INIT = True
    return _LIBCRYPTO


class EmergencyKitError(ValueError):
    """Raised on decryption failure, tampering, or corrupt emergency kit bundle."""


def _derive_aead_key(passphrase: str, salt: bytes) -> bytes:
    clean = (passphrase or "").strip()
    if len(clean) < 4:
        raise EmergencyKitError("복구 암호(패스프레이즈)는 최소 4자 이상이어야 합니다.")
    return hashlib.pbkdf2_hmac("sha256", clean.encode("utf-8"), salt, PBKDF2_ROUNDS_V2, dklen=32)


def aes256_gcm_encrypt(plaintext: bytes, key: bytes, nonce: bytes, aad: bytes = b"") -> tuple[bytes, bytes]:
    """Authenticate-and-encrypt with NIST AES-256-GCM via OpenSSL EVP."""
    lib = _get_libcrypto()
    if lib is None:
        raise RuntimeError("OpenSSL libcrypto AES-256-GCM 엔진을 찾을 수 없습니다.")
    ctx = lib.EVP_CIPHER_CTX_new()
    if not ctx:
        raise RuntimeError("EVP_CIPHER_CTX_new failed")
    try:
        out_len = ctypes.c_int(0)
        if lib.EVP_EncryptInit_ex(ctx, lib.EVP_aes_256_gcm(), None, None, None) != 1:
            raise RuntimeError("EVP_EncryptInit_ex cipher init failed")
        if lib.EVP_CIPHER_CTX_ctrl(ctx, _EVP_CTRL_GCM_SET_IVLEN, len(nonce), None) != 1:
            raise RuntimeError("EVP_CTRL_GCM_SET_IVLEN failed")
        if lib.EVP_EncryptInit_ex(ctx, None, None, key, nonce) != 1:
            raise RuntimeError("EVP_EncryptInit_ex key/nonce failed")
        if aad:
            if lib.EVP_EncryptUpdate(ctx, None, ctypes.byref(out_len), aad, len(aad)) != 1:
                raise RuntimeError("EVP_EncryptUpdate AAD failed")
        ct_parts: list[bytes] = []
        if plaintext:
            ct_buf = ctypes.create_string_buffer(len(plaintext) + 16)
            if lib.EVP_EncryptUpdate(ctx, ct_buf, ctypes.byref(out_len), plaintext, len(plaintext)) != 1:
                raise RuntimeError("EVP_EncryptUpdate data failed")
            ct_parts.append(ct_buf.raw[: out_len.value])
        fin_buf = ctypes.create_string_buffer(16)
        if lib.EVP_EncryptFinal_ex(ctx, fin_buf, ctypes.byref(out_len)) != 1:
            raise RuntimeError("EVP_EncryptFinal_ex failed")
        ct_parts.append(fin_buf.raw[: out_len.value])
        tag_buf = ctypes.create_string_buffer(16)
        if lib.EVP_CIPHER_CTX_ctrl(ctx, _EVP_CTRL_GCM_GET_TAG, 16, tag_buf) != 1:
            raise RuntimeError("EVP_CTRL_GCM_GET_TAG failed")
        return b"".join(ct_parts), tag_buf.raw[:16]
    finally:
        lib.EVP_CIPHER_CTX_free(ctx)


def aes256_gcm_decrypt(ciphertext: bytes, tag: bytes, key: bytes, nonce: bytes, aad: bytes = b"") -> bytes:
    """Verify AES-256-GCM authentication tag and decrypt ciphertext (fails closed on mismatch)."""
    if len(tag) != 16:
        raise EmergencyKitError("유효하지 않은 GCM 인증 태그 길이입니다.")
    lib = _get_libcrypto()
    if lib is None:
        raise RuntimeError("OpenSSL libcrypto AES-256-GCM 엔진을 찾을 수 없습니다.")
    ctx = lib.EVP_CIPHER_CTX_new()
    if not ctx:
        raise RuntimeError("EVP_CIPHER_CTX_new failed")
    try:
        out_len = ctypes.c_int(0)
        if lib.EVP_DecryptInit_ex(ctx, lib.EVP_aes_256_gcm(), None, None, None) != 1:
            raise RuntimeError("EVP_DecryptInit_ex cipher init failed")
        if lib.EVP_CIPHER_CTX_ctrl(ctx, _EVP_CTRL_GCM_SET_IVLEN, len(nonce), None) != 1:
            raise RuntimeError("EVP_CTRL_GCM_SET_IVLEN failed")
        if lib.EVP_DecryptInit_ex(ctx, None, None, key, nonce) != 1:
            raise RuntimeError("EVP_DecryptInit_ex key/nonce failed")
        if aad:
            if lib.EVP_DecryptUpdate(ctx, None, ctypes.byref(out_len), aad, len(aad)) != 1:
                raise EmergencyKitError("AAD 인증 초기화 실패")
        pt_parts: list[bytes] = []
        if ciphertext:
            pt_buf = ctypes.create_string_buffer(len(ciphertext) + 16)
            if lib.EVP_DecryptUpdate(ctx, pt_buf, ctypes.byref(out_len), ciphertext, len(ciphertext)) != 1:
                raise EmergencyKitError("복호화 스트림 처리 실패")
            pt_parts.append(pt_buf.raw[: out_len.value])
        tag_buf = ctypes.create_string_buffer(tag, 16)
        if lib.EVP_CIPHER_CTX_ctrl(ctx, _EVP_CTRL_GCM_SET_TAG, 16, tag_buf) != 1:
            raise EmergencyKitError("GCM 태그 설정 실패")
        fin_buf = ctypes.create_string_buffer(16)
        if lib.EVP_DecryptFinal_ex(ctx, fin_buf, ctypes.byref(out_len)) != 1:
            raise EmergencyKitError("복구 키가 일치하지 않거나 비상 키트 파일이 변조되었습니다 (AES-GCM 인증 실패).")
        pt_parts.append(fin_buf.raw[: out_len.value])
        return b"".join(pt_parts)
    finally:
        lib.EVP_CIPHER_CTX_free(ctx)


def encrypt_lexpack_v2(plain_bytes: bytes, passphrase: str) -> bytes:
    """Encrypt arbitrary payload into .lexpack v2 format: MAGIC(8) + SALT(16) + NONCE(12) + TAG(16) + CT."""
    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(12)
    key = _derive_aead_key(passphrase, salt)
    aad = LEXPACK_V2_MAGIC + salt + nonce
    ct, tag = aes256_gcm_encrypt(plain_bytes, key, nonce, aad=aad)
    return aad + tag + ct


def decrypt_lexpack_v2(enc_bytes: bytes, passphrase: str) -> bytes:
    """Decrypt & authenticate .lexpack v2 payload."""
    hdr_len = len(LEXPACK_V2_MAGIC) + 16 + 12 + 16  # 52 bytes
    if len(enc_bytes) < hdr_len or not enc_bytes.startswith(LEXPACK_V2_MAGIC):
        raise EmergencyKitError("유효한 .lexpack v2 파일 형식이 아닙니다.")
    salt = enc_bytes[8:24]
    nonce = enc_bytes[24:36]
    tag = enc_bytes[36:52]
    ct = enc_bytes[52:]
    key = _derive_aead_key(passphrase, salt)
    aad = enc_bytes[:36]
    return aes256_gcm_decrypt(ct, tag, key, nonce, aad=aad)


def generate_recovery_key() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    groups = ["".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(4)]
    return "LEXIA-" + "-".join(groups)


def get_emergency_kit_dir() -> Path:
    p = get_exports_dir() / "emergency_kit"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _build_recovery_card_html(
    *,
    church_name: str,
    kit_filename: str,
    recovery_key: str,
    sha256_hex: str,
    doc_count: int,
    created_at: str,
    qr_data_uri: str,
) -> str:
    safe_church = _html.escape(church_name or "우리 교회")
    safe_file = _html.escape(kit_filename)
    safe_key = _html.escape(recovery_key)
    safe_sha = _html.escape(sha256_hex)
    safe_ts = _html.escape(created_at)
    return f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="UTF-8" />
<title>{_html.escape(APP_NAME)} 교회 금고 비상 복구 카드</title>
<style>
  @page {{ size: A4 portrait; margin: 16mm; }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: "Noto Serif KR", "Malgun Gothic", serif; background: #fbf9f4; color: #1b2430; padding: 28px; }}
  .card {{ max-width: 680px; margin: 0 auto; background: #fffdf8; border: 2px solid #1e3a5f; border-radius: 10px; padding: 28px 32px; }}
  .eyebrow {{ font-size: 12px; letter-spacing: 0.08em; text-transform: uppercase; color: #8c6d2f; font-weight: 700; }}
  h1 {{ margin: 6px 0 4px; font-size: 24px; color: #142842; }}
  .sub {{ margin: 0 0 20px; font-size: 13px; color: #475569; line-height: 1.6; }}
  .key-box {{ background: #f3efe4; border: 1.5px solid #b6944c; border-radius: 8px; padding: 16px 18px; margin-bottom: 18px; }}
  .key-label {{ font-size: 12px; font-weight: 700; color: #6c5320; margin-bottom: 6px; }}
  .key-val {{ font-family: "Consolas", "Courier New", monospace; font-size: 20px; font-weight: 700; letter-spacing: 0.06em; color: #102136; word-break: break-all; }}
  .grid {{ display: flex; gap: 20px; align-items: flex-start; }}
  .meta {{ flex: 1; font-size: 12.5px; line-height: 1.75; }}
  .meta dt {{ font-weight: 700; color: #1e3a5f; }}
  .meta dd {{ margin: 0 0 8px; font-family: "Consolas", monospace; font-size: 12px; word-break: break-all; color: #334155; }}
  .qr {{ width: 156px; text-align: center; }}
  .qr img {{ width: 148px; height: 148px; border: 1px solid #cbd5e1; background: #fff; padding: 4px; }}
  .qr span {{ display: block; margin-top: 6px; font-size: 11.5px; color: #475569; }}
  .warn {{ margin-top: 18px; border-top: 1px solid #e2dfd5; padding-top: 12px; font-size: 12px; color: #475569; line-height: 1.65; }}
  @media print {{ body {{ background: #fff; padding: 0; }} .card {{ box-shadow: none; }} }}
</style>
</head>
<body>
  <div class="card">
    <div class="eyebrow">LEXIA CHURCH VAULT · EMERGENCY RECOVERY CARD</div>
    <h1>{safe_church} 비상 금고 복구 카드</h1>
    <p class="sub">이 카드는 AES-256-GCM으로 봉인된 <strong>.lexpack</strong> 전체 백업을 새 PC 또는 재난 복구 시 1클릭으로 복원하기 위한 핵심 인증서입니다.</p>
    <div class="key-box">
      <div class="key-label">비상 복구 키 (Recovery Key — 타인에게 공유 금지)</div>
      <div class="key-val">{safe_key}</div>
    </div>
    <div class="grid">
      <dl class="meta">
        <dt>키트 파일명</dt><dd>{safe_file}</dd>
        <dt>SHA-256 무결성 해시</dt><dd>{safe_sha}</dd>
        <dt>포함 문서 / 생성 시각</dt><dd>{doc_count}건 · {safe_ts}</dd>
        <dt>암호화 규격</dt><dd>LEXPK02 · PBKDF2-SHA256(200k) + AES-256-GCM</dd>
      </dl>
      <div class="qr">
        <img src="{qr_data_uri}" alt="비상 복구 메타 QR" />
        <span>복구 검증 QR</span>
      </div>
    </div>
    <div class="warn">
      <strong>보관 지침:</strong> 복구 키트(.lexpack) 파일은 USB 또는 교회 클라우드 백업 폴더에 저장하고,
      이 인쇄 카드는 당회 금고 등 오프라인 안전한 곳에 별도 보관하십시오.
      복구 키를 분실하면 암호화된 금고 파일은 복호화할 수 없습니다.
    </div>
  </div>
</body>
</html>"""


def export_emergency_kit(
    db: Database,
    *,
    passphrase: str = "",
    include_originals: bool = True,
) -> dict[str, Any]:
    """Export WAL-safe DB snapshot + .md.gz + notebooks + std_uploads into an AES-256-GCM .lexpack v2 kit."""
    recovery_key = (passphrase or "").strip() or generate_recovery_key()
    if len(recovery_key) < 4:
        raise EmergencyKitError("복구 암호는 최소 4자 이상이어야 합니다.")

    profile = load_church_profile(db)
    church_name = str(profile.get("church_name") or "우리 교회")
    notebooks = db.list_notebooks()
    doc_count = sum(int(nb.get("doc_count") or 0) for nb in notebooks)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    created_at = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")

    kit_dir = get_emergency_kit_dir()
    kit_filename = f"lexia_emergency_kit_{stamp}.lexpack"
    card_filename = f"lexia_recovery_card_{stamp}.html"

    # 1. WAL-safe SQLite snapshot via sqlite3 online backup API
    fd, tmp_db_name = tempfile.mkstemp(prefix=".kit_db_", suffix=".db", dir=str(kit_dir))
    os.close(fd)
    tmp_db = Path(tmp_db_name)
    try:
        src = sqlite3.connect(str(db.db_path), timeout=30.0)
        dst = sqlite3.connect(str(tmp_db))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        db_gz_bytes = gzip.compress(tmp_db.read_bytes(), compresslevel=6)
    finally:
        tmp_db.unlink(missing_ok=True)

    manifest = {
        "format": "lexia-emergency-kit-v2",
        "app_name": APP_NAME,
        "app_version": APP_VERSION,
        "church_name": church_name,
        "created_at": created_at,
        "doc_count": doc_count,
        "notebooks": [{"id": n["id"], "name": n["name"]} for n in notebooks],
        "include_originals": bool(include_originals),
    }

    zbuf = io.BytesIO()
    data_root = get_data_dir()
    included_files = 0
    with zipfile.ZipFile(zbuf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        zf.writestr("kit_manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"))
        zf.writestr("database/church_search.db.gz", db_gz_bytes, compress_type=zipfile.ZIP_STORED)

        for folder_name in ("notebooks", "std_uploads"):
            sub_dir = data_root / folder_name
            if not sub_dir.exists():
                continue
            for fp in sorted(sub_dir.rglob("*")):
                if not fp.is_file():
                    continue
                if not include_originals and fp.suffix.lower() not in (".gz", ".md", ".json"):
                    continue
                rel = fp.relative_to(data_root).as_posix()
                zf.write(fp, arcname=f"data_files/{rel}")
                included_files += 1

    enc_bytes = encrypt_lexpack_v2(zbuf.getvalue(), recovery_key)
    sha256_hex = hashlib.sha256(enc_bytes).hexdigest().lower()

    kit_path = kit_dir / kit_filename
    kit_path.write_bytes(enc_bytes)

    qr_payload = json.dumps(
        {
            "app": "LEXIA",
            "kit": kit_filename,
            "sha256": sha256_hex[:24],
            "docs": doc_count,
            "created_at": created_at,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
    qr_uri = make_qr_data_uri(qr_payload)
    card_html = _build_recovery_card_html(
        church_name=church_name,
        kit_filename=kit_filename,
        recovery_key=recovery_key,
        sha256_hex=sha256_hex,
        doc_count=doc_count,
        created_at=created_at,
        qr_data_uri=qr_uri,
    )
    card_path = kit_dir / card_filename
    card_path.write_text(card_html, encoding="utf-8")

    dl_url = f"/api/vault/emergency-kit/download/{quote(kit_filename)}"
    return {
        "ok": True,
        "filename": kit_filename,
        "download_url": dl_url,
        "bundle_download_url": dl_url,
        "card_filename": card_filename,
        "card_download_url": f"/api/vault/emergency-kit/download/{quote(card_filename)}",
        "recovery_key": recovery_key,
        "sha256": sha256_hex,
        "size_bytes": len(enc_bytes),
        "included_files": included_files,
        "doc_count": doc_count,
        "recovery_card_html": card_html,
    }


def _safe_zip_relpath(raw_name: str) -> list[str] | None:
    norm = raw_name.replace("\\", "/").lstrip("/")
    if not norm or norm.endswith("/"):
        return None
    parts = [p for p in norm.split("/") if p]
    if not parts or any(p in {".", ".."} for p in parts) or ":" in parts[0]:
        raise EmergencyKitError(f"안전하지 않은 경로가 포함된 비상 키트입니다: {raw_name}")
    return parts


def restore_emergency_kit(
    db: Database,
    lexpack_bytes: bytes,
    recovery_key: str,
    *,
    extra_stores: list[Any] | None = None,
) -> dict[str, Any]:
    """Verify AES-256-GCM tag, validate PRAGMA quick_check, and atomically restore .lexpack v2 kit."""
    plain_zip = decrypt_lexpack_v2(lexpack_bytes, recovery_key)
    if len(plain_zip) > MAX_KIT_ZIP_BYTES or not zipfile.is_zipfile(io.BytesIO(plain_zip)):
        raise EmergencyKitError("복호화된 비상 키트가 유효한 ZIP 아카이브가 아닙니다.")

    kit_dir = get_emergency_kit_dir()
    fd, tmp_db_name = tempfile.mkstemp(prefix=".kit_restore_", suffix=".db", dir=str(kit_dir))
    os.close(fd)
    tmp_db = Path(tmp_db_name)
    data_root = get_data_dir()
    restored_files = 0
    manifest: dict[str, Any] = {}

    try:
        with zipfile.ZipFile(io.BytesIO(plain_zip), "r") as zf:
            names = set(zf.namelist())
            if "database/church_search.db.gz" not in names:
                raise EmergencyKitError("비상 키트에 데이터베이스 스냅샷(database/church_search.db.gz)이 없습니다.")
            if "kit_manifest.json" in names:
                manifest = json.loads(zf.read("kit_manifest.json").decode("utf-8"))

            # Decompress SQLite snapshot with size cap & PRAGMA quick_check
            with zf.open("database/church_search.db.gz", "r") as gz_src, gzip.GzipFile(fileobj=gz_src, mode="rb") as gz_in, tmp_db.open("wb") as out_f:
                total_db = 0
                while True:
                    chunk = gz_in.read(1024 * 1024)
                    if not chunk:
                        break
                    total_db += len(chunk)
                    if total_db > MAX_RESTORE_DB_BYTES:
                        raise EmergencyKitError("복원 DB 크기가 허용 한도(512MB)를 초과했습니다.")
                    out_f.write(chunk)

            if tmp_db.stat().st_size < 16:
                raise EmergencyKitError("복원할 데이터베이스 파일이 비어 있습니다.")
            with tmp_db.open("rb") as f:
                if f.read(16) != b"SQLite format 3\x00":
                    raise EmergencyKitError("유효한 SQLite 데이터베이스 헤더가 아닙니다.")

            check_conn = sqlite3.connect(str(tmp_db), timeout=10.0)
            try:
                qc_rows = check_conn.execute("PRAGMA quick_check;").fetchall()
                if not qc_rows or len(qc_rows) != 1 or str(qc_rows[0][0]).lower() != "ok":
                    raise EmergencyKitError("데이터베이스 무결성 검사(PRAGMA quick_check)에 실패했습니다.")
            finally:
                check_conn.close()

            # Pre-restore safety backup of current DB
            safety = create_backup(db.db_path, reason="pre_kit_restore")

            # Close all pooled SQLite connections cleanly before replacing DB file
            for st in extra_stores or []:
                if st is not None and hasattr(st, "close_pooled_connections"):
                    st.close_pooled_connections()
            db.close_pooled_connections()
            shared_pool.close_all(db.db_path)

            # Remove stale WAL/SHM sidecars if present and atomically replace DB
            for suffix in ("-wal", "-shm"):
                Path(str(db.db_path) + suffix).unlink(missing_ok=True)
            os.replace(str(tmp_db), str(db.db_path))

            # Restore data_files/* safely into get_data_dir()
            for info in zf.infolist():
                parts = _safe_zip_relpath(info.filename)
                if not parts or parts[0] != "data_files" or len(parts) < 2:
                    continue
                if parts[1] not in ("notebooks", "std_uploads"):
                    continue
                target = (data_root / Path(*parts[1:])).resolve()
                if not target.is_relative_to(data_root.resolve()):
                    raise EmergencyKitError("복원 파일 경로 이탈이 감지되었습니다.")
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
                restored_files += 1

        # Re-verify live DB quick_check after swap
        live_conn = sqlite3.connect(str(db.db_path), timeout=10.0)
        try:
            qc_live = live_conn.execute("PRAGMA quick_check;").fetchall()
            if not qc_live or str(qc_live[0][0]).lower() != "ok":
                raise EmergencyKitError("복원 후 live DB PRAGMA quick_check 검증에 실패했습니다.")
        finally:
            live_conn.close()

        clear_retrieval_cache()
        neural_engine.invalidate_cache()
        return {
            "ok": True,
            "quick_check": "ok",
            "restored_files": restored_files,
            "safety_backup": safety["name"],
            "manifest": manifest,
        }
    finally:
        tmp_db.unlink(missing_ok=True)


# ---- FastAPI Router ----
router = APIRouter(prefix="/api/vault/emergency-kit", tags=["emergency-kit"])


class EmergencyKitExportReq(BaseModel):
    passphrase: str = Field(default="", max_length=128)
    include_originals: bool = True


@router.post("/export")
async def api_export_emergency_kit(
    request: Request,
    body: EmergencyKitExportReq | None = None,
    user: AuthUser = Depends(require_admin),
) -> dict[str, Any]:
    db: Database = request.app.state.db
    req_body = body or EmergencyKitExportReq()
    try:
        res = await asyncio.to_thread(
            export_emergency_kit,
            db,
            passphrase=req_body.passphrase,
            include_originals=req_body.include_originals,
        )
    except EmergencyKitError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        shared_pool.release_thread_conn()

    db.log_audit(
        "emergency_kit_export",
        user.role,
        user.label,
        get_client_ip(request),
        f"비상 키트 생성: {res['filename']} ({res['doc_count']}문서)",
    )
    return res


@router.get("/download/{filename}")
def api_download_emergency_kit(
    filename: str,
    _: AuthUser = Depends(require_admin),
) -> FileResponse:
    safe_name = Path(filename).name
    if not (safe_name.endswith(".lexpack") or safe_name.endswith(".html")):
        raise HTTPException(status_code=400, detail="지원하지 않는 파일 형식입니다.")
    target = get_emergency_kit_dir() / safe_name
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="비상 키트 파일을 찾을 수 없습니다.")
    media = "text/html; charset=utf-8" if safe_name.endswith(".html") else "application/octet-stream"
    return FileResponse(
        path=str(target),
        media_type=media,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(safe_name)}"},
    )


@router.post("/restore")
async def api_restore_emergency_kit(
    request: Request,
    file: UploadFile = File(...),
    recovery_key: str = Form(""),
    passphrase: str = Form(""),
    user: AuthUser = Depends(require_admin),
) -> dict[str, Any]:
    db: Database = request.app.state.db
    key_val = (recovery_key or passphrase or "").strip()
    if not key_val:
        raise HTTPException(status_code=400, detail="복구 키(recovery_key)를 입력해 주세요.")

    raw_bytes = await file.read()
    if len(raw_bytes) > MAX_KIT_ZIP_BYTES:
        raise HTTPException(status_code=413, detail="업로드된 비상 키트 용량이 최대 한도를 초과했습니다.")

    extra_stores = [
        getattr(request.app.state, attr, None)
        for attr in ("std_store", "lecture_store", "meeting_store")
    ]
    try:
        res = await asyncio.to_thread(
            restore_emergency_kit,
            db,
            raw_bytes,
            key_val,
            extra_stores=extra_stores,
        )
    except EmergencyKitError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        shared_pool.release_thread_conn()

    request.app.state.answer_cache.clear()
    if hasattr(request.app.state, "offline_bundle_cache"):
        request.app.state.offline_bundle_cache.clear()
    db.log_audit(
        "emergency_kit_restore",
        user.role,
        user.label,
        get_client_ip(request),
        f"비상 키트 복원 완료 (파일 {res['restored_files']}건, quick_check={res['quick_check']})",
    )
    return res
