from __future__ import annotations

import gzip
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import shutil
import tempfile
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urljoin, urlparse

import httpx

from core.config import (
    APP_VERSION,
    DEFAULT_NOTEBOOK_ID,
    DEFAULT_PACK_CATALOG_URL,
    get_data_dir,
    get_docs_dir,
    get_packs_dir,
    resolve_stored_path,
)
from core.database import Database
from core.ingest import ingest_file
from server.emergency_kit import (
    EmergencyKitError,
    LEXPACK_V2_MAGIC,
    decrypt_lexpack_v2,
    encrypt_lexpack_v2,
)

PACK_MAGIC = b"MSQP01\x00\x00"  # Mokpo Sarang QA Encrypted Pack v1 (legacy decrypt supported)
PACK_MAGIC_V2 = LEXPACK_V2_MAGIC  # LEXIA v2 AES-256-GCM AEAD
PBKDF2_ROUNDS = 200_000
CHUNK_SIZE = 1024 * 1024  # 1 MiB streaming keystream blocks
PENDING_PACKS_FILENAME = "pending_pdf_packs.json"

# Official 4 Church PDF Pack Definitions (plaintext unlock codes are NEVER stored in source control!)
DEFAULT_CHURCH_PACKS: list[dict[str, Any]] = [
    {
        "pack_id": "a1",
        "code_prefix": "a1-",
        "code_hint": "a1-교회이름-문서명",
        "match_title": "대한예수교장로회 총회헌법",
        "title": "대한예수교장로회 총회헌법 (2000)",
        "category": "교단 헌법",
        "priority": 100,
        "description": "대한예수교장로회 총회헌법 원문 전체 (신조·요리문답·정치·권징·예배모범 · 344쪽)",
    },
    {
        "pack_id": "a2",
        "code_prefix": "a2-",
        "code_hint": "a2-교회이름-문서명",
        "match_title": "목포사랑의교회 정관",
        "title": "목포사랑의교회 정관",
        "category": "개교회 정관",
        "priority": 90,
        "description": "목포사랑의교회 정관 원문 전체 (개교회 최고 자치법규 · 26쪽)",
    },
    {
        "pack_id": "a3",
        "code_prefix": "a3-",
        "code_hint": "a3-교회이름-문서명",
        "match_title": "시행세칙",
        "title": "2025년 사랑의교회 시행세칙",
        "category": "행정·실무 규정",
        "priority": 80,
        "description": "행정·인사·취업규칙·차량·교육·선교·셀 매뉴얼 및 행정 서식 포함 (228쪽)",
    },
    {
        "pack_id": "a4",
        "code_prefix": "a4-",
        "code_hint": "a4-교회이름-문서명",
        "match_title": "총회헌법해설서",
        "title": "총회헌법해설서 (2012)",
        "category": "헌법 해설·서식",
        "priority": 70,
        "description": "총회헌법 조항별 유권해석·문답 해설 및 행정·권징 서식 포함 (321쪽)",
    },
]


class InvalidPackCodeError(ValueError):
    """Raised when the user-provided download code fails authenticated decryption."""


def normalize_pack_code(code: str) -> str:
    """Normalize download code: strip surrounding whitespace and lowercase ASCII prefix safely."""
    clean = re.sub(r"\s+", "", (code or "").strip())
    return "".join(ch.lower() if "A" <= ch <= "Z" else ch for ch in clean)


def _derive_keys(code: str, salt: bytes) -> tuple[bytes, bytes]:
    norm = normalize_pack_code(code)
    if len(norm) < 3:
        raise InvalidPackCodeError("다운로드 코드가 너무 짧습니다.")
    mat = hashlib.pbkdf2_hmac("sha256", norm.encode("utf-8"), salt, PBKDF2_ROUNDS, dklen=64)
    return mat[:32], mat[32:]


def _xor_stream(data: bytes, enc_key: bytes, nonce: bytes) -> bytes:
    """Fast OpenSSL-backed SHAKE256 CTR stream XOR (1 MiB blocks, ~200+ MB/s)."""
    out = bytearray()
    total = len(data)
    idx = 0
    for offset in range(0, total, CHUNK_SIZE):
        block = data[offset : offset + CHUNK_SIZE]
        ks = hashlib.shake_256(enc_key + nonce + idx.to_bytes(8, "big")).digest(len(block))
        xored = int.from_bytes(block, "big") ^ int.from_bytes(ks, "big")
        out.extend(xored.to_bytes(len(block), "big"))
        idx += 1
    return bytes(out)


def encrypt_pack_bytes(plain_bytes: bytes, code: str, *, version: int = 2) -> bytes:
    """Encrypt pack archive: v2 uses AES-256-GCM AEAD (LEXPK02); v1 uses SHAKE256-CTR + HMAC-SHA256."""
    norm = normalize_pack_code(code)
    if len(norm) < 3:
        raise InvalidPackCodeError("다운로드 코드가 너무 짧습니다.")
    if version == 2:
        return encrypt_lexpack_v2(plain_bytes, norm)
    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(16)
    enc_key, mac_key = _derive_keys(norm, salt)
    ciphertext = _xor_stream(plain_bytes, enc_key, nonce)
    header = PACK_MAGIC + salt + nonce
    tag = hmac.new(mac_key, header + ciphertext, hashlib.sha256).digest()
    return header + tag + ciphertext


def decrypt_pack_bytes(enc_bytes: bytes, code: str) -> bytes:
    """Decrypt and authenticate pack archive (supports both v2 AES-256-GCM AEAD and v1 MSQP01)."""
    if enc_bytes.startswith(PACK_MAGIC_V2):
        norm = normalize_pack_code(code)
        if len(norm) < 3:
            raise InvalidPackCodeError("다운로드 코드가 너무 짧습니다.")
        try:
            return decrypt_lexpack_v2(enc_bytes, norm)
        except EmergencyKitError as exc:
            raise InvalidPackCodeError(
                "다운로드 코드가 일치하지 않습니다. 대소문자·교회이름·번호를 다시 확인해 주세요."
            ) from exc

    min_len = len(PACK_MAGIC) + 16 + 16 + 32
    if len(enc_bytes) < min_len or not enc_bytes.startswith(PACK_MAGIC):
        raise ValueError("손상되었거나 지원하지 않는 PDF 팩 파일 형식입니다.")
    salt = enc_bytes[8:24]
    nonce = enc_bytes[24:40]
    expected_tag = enc_bytes[40:72]
    ciphertext = enc_bytes[72:]

    enc_key, mac_key = _derive_keys(code, salt)
    actual_tag = hmac.new(mac_key, enc_bytes[:40] + ciphertext, hashlib.sha256).digest()
    if not hmac.compare_digest(actual_tag, expected_tag):
        raise InvalidPackCodeError("다운로드 코드가 일치하지 않습니다. 대소문자·교회이름·번호를 다시 확인해 주세요.")
    return _xor_stream(ciphertext, enc_key, nonce)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().lower()


def _optimize_scanned_pdf_bytes(pdf_path: Path, max_width: int = 1150, quality: int = 68) -> bytes:
    """Return crisp grayscale-optimized PDF bytes for large scanned-book PDFs (>10 MB), else raw bytes."""
    raw_size = pdf_path.stat().st_size
    if pdf_path.suffix.lower() != ".pdf" or raw_size < 10 * 1024 * 1024:
        return pdf_path.read_bytes()

    import pymupdf
    from PIL import Image

    orig = pymupdf.open(str(pdf_path))
    try:
        sample_idx = min(10, len(orig) - 1)
        if not orig[sample_idx].get_images(full=True):
            return pdf_path.read_bytes()
        out = pymupdf.open()
        try:
            for page in orig:
                rect = page.rect
                scale = max_width / max(1.0, float(rect.width))
                mat = pymupdf.Matrix(scale, scale)
                pix = page.get_pixmap(matrix=mat, colorspace=pymupdf.csGRAY, alpha=False)
                img = Image.frombytes("L", (pix.width, pix.height), pix.samples)
                buf = io.BytesIO()
                img.save(buf, format="JPEG", quality=quality, optimize=True)
                np = out.new_page(width=rect.width, height=rect.height)
                np.insert_image(rect, stream=buf.getvalue())
            assert len(out) == len(orig)
            opt_bytes = out.tobytes(garbage=4, deflate=True)
            return opt_bytes if len(opt_bytes) < raw_size * 0.9 else pdf_path.read_bytes()
        finally:
            out.close()
    finally:
        orig.close()


def _extract_doc_index_dump(db: Database, doc_id: str) -> dict[str, Any]:
    """Export all indexed SQLite tables for a single document so recipients get 0-second instant search."""
    with db.connect() as conn:
        doc = conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
        if not doc:
            raise ValueError(f"문서를 찾을 수 없습니다: {doc_id}")
        pages = [
            dict(r)
            for r in conn.execute(
                "SELECT page_no, text, is_ocr, has_table, has_form FROM pages WHERE doc_id = ? ORDER BY page_no",
                (doc_id,),
            ).fetchall()
        ]
        chunks = [
            dict(r)
            for r in conn.execute(
                """
                SELECT c.id, c.page_start, c.page_end, c.heading, c.section_path, c.content, c.search_tokens,
                       c.char_len, c.parent_key, c.context_header,
                       COALESCE(NULLIF(cp.content, ''), c.parent_content) AS parent_content,
                       c.chunk_type
                FROM chunks c
                LEFT JOIN chunk_parents cp ON cp.doc_id = c.doc_id AND cp.parent_key = c.parent_key
                WHERE c.doc_id = ? ORDER BY c.id
                """,
                (doc_id,),
            ).fetchall()
        ]
        forms = [
            dict(r)
            for r in conn.execute(
                """
                SELECT id, title, category, form_type, page_start, page_end,
                       has_table, sample_text, fields_json, created_at
                FROM forms_catalog WHERE doc_id = ? ORDER BY page_start
                """,
                (doc_id,),
            ).fetchall()
        ]
        refs = [
            dict(r)
            for r in conn.execute(
                """
                SELECT source_chunk_id, ref_type, ref_target, target_doc_hint
                FROM chunk_refs WHERE doc_id = ? ORDER BY id
                """,
                (doc_id,),
            ).fetchall()
        ]
    return {
        "document": dict(doc),
        "pages": pages,
        "chunks": chunks,
        "forms": forms,
        "chunk_refs": refs,
    }


def _safe_pack_id(raw: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9_-]+", "", (raw or "").strip().lower())
    return clean[:32] or f"p_{uuid.uuid4().hex[:6]}"


def _load_local_catalog(packs_dir: Path) -> dict[str, Any]:
    cat_path = packs_dir / "pdf-catalog.json"
    if cat_path.exists():
        try:
            data = json.loads(cat_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("packs"), list):
                return data
        except Exception:
            pass
    return {"version": 1, "updated_at": "", "packs": []}


def _save_local_catalog(packs_dir: Path, catalog: dict[str, Any]) -> Path:
    packs_dir.mkdir(parents=True, exist_ok=True)
    catalog["updated_at"] = datetime.now(timezone.utc).isoformat()
    cat_path = packs_dir / "pdf-catalog.json"
    cat_path.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
    return cat_path


def _upsert_catalog_entry(packs_dir: Path, entry: dict[str, Any]) -> dict[str, Any]:
    cat = _load_local_catalog(packs_dir)
    packs: list[dict[str, Any]] = [p for p in cat.get("packs", []) if p.get("pack_id") != entry["pack_id"]]
    packs.append(entry)
    packs.sort(key=lambda x: (str(x.get("pack_id", "")), -int(x.get("priority", 50))))
    cat["packs"] = packs
    _save_local_catalog(packs_dir, cat)
    return cat


def remove_hosted_pack(pack_id: str, packs_dir: Path | None = None) -> bool:
    pdir = packs_dir or get_packs_dir()
    pid = _safe_pack_id(pack_id)
    cat = _load_local_catalog(pdir)
    before = len(cat.get("packs", []))
    kept = []
    for p in cat.get("packs", []):
        if p.get("pack_id") == pid:
            fname = str(p.get("filename") or f"pack_{pid}.qapack")
            (pdir / Path(fname).name).unlink(missing_ok=True)
        else:
            kept.append(p)
    cat["packs"] = kept
    _save_local_catalog(pdir, cat)
    return len(kept) < before


def export_document_to_encrypted_pack(
    db: Database,
    doc_id: str,
    pack_id: str,
    code: str,
    *,
    title: str = "",
    category: str = "",
    priority: int | None = None,
    description: str = "",
    out_dir: Path | None = None,
    download_base_url: str = "",
    optimize_scanned: bool = True,
) -> dict[str, Any]:
    """Export an indexed DB document (PDF + pre-indexed OCR/chunks/forms/xrefs) to a code-locked .qapack."""
    pid = _safe_pack_id(pack_id)
    dump = _extract_doc_index_dump(db, doc_id)
    doc_row = dump["document"]
    pdf_path = Path(resolve_stored_path(str(doc_row["stored_path"]), str(doc_row["notebook_id"])))
    if not pdf_path.exists():
        raise FileNotFoundError(f"원본 PDF 파일을 찾을 수 없습니다: {pdf_path}")

    pdf_bytes = _optimize_scanned_pdf_bytes(pdf_path) if optimize_scanned else pdf_path.read_bytes()
    doc_title = title.strip() or str(doc_row["title"])
    doc_cat = category.strip() or str(doc_row.get("category") or "일반 자료")
    doc_prio = int(priority if priority is not None else doc_row.get("priority") or 50)
    orig_fname = str(doc_row.get("original_filename") or pdf_path.name)

    prefix_match = re.match(r"^([a-zA-Z0-9]+-)", code.strip())
    code_prefix = prefix_match.group(1).lower() if prefix_match else f"{pid}-"

    manifest = {
        "pack_version": 1,
        "pack_id": pid,
        "doc_id": doc_id,
        "title": doc_title,
        "category": doc_cat,
        "priority": doc_prio,
        "description": description.strip(),
        "original_filename": orig_fname,
        "page_count": int(doc_row.get("page_count") or len(dump["pages"])),
        "form_count": len(dump["forms"]),
        "has_preindex": True,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"))
        zf.writestr("document.pdf", pdf_bytes, compress_type=zipfile.ZIP_STORED)
        zf.writestr(
            "index_dump.json.gz",
            gzip.compress(json.dumps(dump, ensure_ascii=False).encode("utf-8"), compresslevel=6),
            compress_type=zipfile.ZIP_STORED,
        )

    enc_bytes = encrypt_pack_bytes(zbuf.getvalue(), code)
    target_dir = out_dir or get_packs_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    fname = f"pack_{pid}.qapack"
    out_file = target_dir / fname
    out_file.write_bytes(enc_bytes)

    dl_url = (
        f"{download_base_url.rstrip('/')}/{fname}"
        if download_base_url.strip()
        else f"/api/packs/files/{fname}"
    )

    entry = {
        "pack_id": pid,
        "code_prefix": code_prefix,
        "code_hint": f"{code_prefix}교회이름-문서명",
        "doc_id": doc_id,
        "title": doc_title,
        "category": doc_cat,
        "priority": doc_prio,
        "description": description.strip() or f"{doc_cat} · {manifest['page_count']}쪽",
        "page_count": manifest["page_count"],
        "form_count": manifest["form_count"],
        "size_bytes": len(enc_bytes),
        "sha256": _sha256_bytes(enc_bytes),
        "filename": fname,
        "download_url": dl_url,
        "updated_at": manifest["created_at"],
    }
    _upsert_catalog_entry(target_dir, entry)
    return entry


def create_encrypted_pack_from_pdf(
    pdf_path: Path,
    pack_id: str,
    code: str,
    *,
    title: str = "",
    category: str = "일반 자료",
    priority: int = 60,
    description: str = "",
    out_dir: Path | None = None,
    download_base_url: str = "",
    optimize_scanned: bool = True,
) -> dict[str, Any]:
    """Create a code-locked .qapack directly from any uploaded raw PDF (no pre-existing DB row required)."""
    import pymupdf

    pid = _safe_pack_id(pack_id)
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF 파일을 찾을 수 없습니다: {pdf_path}")

    doc_title = title.strip() or pdf_path.stem
    d = pymupdf.open(str(pdf_path))
    try:
        page_count = len(d)
    finally:
        d.close()

    pdf_bytes = _optimize_scanned_pdf_bytes(pdf_path) if optimize_scanned else pdf_path.read_bytes()
    doc_id = f"doc_pack_{pid}_{hashlib.sha256(doc_title.encode('utf-8')).hexdigest()[:8]}"

    prefix_match = re.match(r"^([a-zA-Z0-9]+-)", code.strip())
    code_prefix = prefix_match.group(1).lower() if prefix_match else f"{pid}-"

    manifest = {
        "pack_version": 1,
        "pack_id": pid,
        "doc_id": doc_id,
        "title": doc_title,
        "category": category.strip() or "일반 자료",
        "priority": int(priority),
        "description": description.strip(),
        "original_filename": pdf_path.name,
        "page_count": page_count,
        "form_count": 0,
        "has_preindex": False,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"))
        zf.writestr("document.pdf", pdf_bytes, compress_type=zipfile.ZIP_STORED)

    enc_bytes = encrypt_pack_bytes(zbuf.getvalue(), code)
    target_dir = out_dir or get_packs_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    fname = f"pack_{pid}.qapack"
    out_file = target_dir / fname
    out_file.write_bytes(enc_bytes)

    dl_url = (
        f"{download_base_url.rstrip('/')}/{fname}"
        if download_base_url.strip()
        else f"/api/packs/files/{fname}"
    )

    entry = {
        "pack_id": pid,
        "code_prefix": code_prefix,
        "code_hint": f"{code_prefix}교회이름-문서명",
        "doc_id": doc_id,
        "title": doc_title,
        "category": manifest["category"],
        "priority": manifest["priority"],
        "description": description.strip() or f"{manifest['category']} · {page_count}쪽",
        "page_count": page_count,
        "form_count": 0,
        "size_bytes": len(enc_bytes),
        "sha256": _sha256_bytes(enc_bytes),
        "filename": fname,
        "download_url": dl_url,
        "updated_at": manifest["created_at"],
    }
    _upsert_catalog_entry(target_dir, entry)
    return entry


def import_decrypted_pack_into_db(
    db: Database,
    plain_zip_bytes: bytes,
    notebook_id: str = DEFAULT_NOTEBOOK_ID,
) -> dict[str, Any]:
    """Import a decrypted .qapack ZIP cleanly into local SQLite (instant if pre-indexed, else full ingest)."""
    if not zipfile.is_zipfile(io.BytesIO(plain_zip_bytes)):
        raise ValueError("복호화된 팩 파일이 유효한 ZIP 형식이 아닙니다.")

    with zipfile.ZipFile(io.BytesIO(plain_zip_bytes), "r") as zf:
        names = set(zf.namelist())
        if "manifest.json" not in names or "document.pdf" not in names:
            raise ValueError("PDF 팩 구성 요소(manifest.json / document.pdf)가 누락되었습니다.")
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        pdf_bytes = zf.read("document.pdf")
        dump: dict[str, Any] | None = None
        if "index_dump.json.gz" in names:
            dump = json.loads(gzip.decompress(zf.read("index_dump.json.gz")).decode("utf-8"))

    if notebook_id == DEFAULT_NOTEBOOK_ID and not db.get_notebook(notebook_id):
        db.ensure_default_notebook()

    doc_id = str(manifest.get("doc_id") or f"doc_pack_{uuid.uuid4().hex[:10]}")
    orig_fname = Path(str(manifest.get("original_filename") or f"{manifest.get('pack_id', 'doc')}.pdf")).name
    if not orig_fname.lower().endswith(".pdf"):
        orig_fname = orig_fname + ".pdf"

    docs_dir = get_docs_dir(notebook_id)
    safe_fname = f"{doc_id}_{orig_fname}" if not orig_fname.startswith(doc_id) else orig_fname
    stored_file = docs_dir / safe_fname
    stored_file.write_bytes(pdf_bytes)
    portable_rel = f"notebooks/{notebook_id}/docs/{safe_fname}"

    if dump is None:
        # Raw PDF pack without pre-index dump -> run full Engine v4.0 ingestion locally
        res_docs = ingest_file(
            db,
            notebook_id,
            stored_file,
            title=str(manifest.get("title") or stored_file.stem),
            category=str(manifest.get("category") or "일반 자료"),
            priority=int(manifest.get("priority") or 60),
        )
        first = res_docs[0] if res_docs else {}
        return {
            "ok": True,
            "pack_id": manifest.get("pack_id", ""),
            "doc_id": first.get("id", doc_id),
            "title": manifest.get("title", ""),
            "page_count": int(first.get("page_count") or manifest.get("page_count") or 0),
            "form_count": int(first.get("form_count") or 0),
            "mode": "ingested",
        }

    # Instant zero-OCR pre-indexed import (remaps chunk IDs cleanly so FTS5 & chunk_refs stay 100% valid!)
    doc_row = dump["document"]
    pages = dump.get("pages") or []
    chunks = dump.get("chunks") or []
    forms = dump.get("forms") or []
    refs = dump.get("chunk_refs") or []
    now = datetime.now(timezone.utc).isoformat()

    with db.write_tx() as conn:
        from core.database import (
            append_sync_log,
            bump_corpus_seq,
            fts_delete_by_doc,
            is_chunks_fts_contentless,
        )

        contentless = is_chunks_fts_contentless(conn)
        # Cleanly replace any prior copy of this same document ID (FTS MUST delete before chunks!)
        fts_delete_by_doc(conn, doc_id)
        conn.execute("DELETE FROM chunk_refs WHERE doc_id = ?", (doc_id,))
        conn.execute("DELETE FROM chunk_parents WHERE doc_id = ?", (doc_id,))
        conn.execute("DELETE FROM chunks WHERE doc_id = ?", (doc_id,))
        conn.execute("DELETE FROM pages WHERE doc_id = ?", (doc_id,))
        conn.execute("DELETE FROM forms_catalog WHERE doc_id = ?", (doc_id,))
        conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))

        conn.execute(
            """
            INSERT INTO documents (
                id, notebook_id, title, original_filename, stored_path, file_type,
                category, priority, page_count, ocr_pages, total_chars, status,
                error_msg, created_at, is_pinned_default, tags_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ready', '', ?, 1, ?)
            """,
            (
                doc_id,
                notebook_id,
                str(manifest.get("title") or doc_row.get("title") or orig_fname),
                orig_fname,
                portable_rel,
                str(doc_row.get("file_type") or "pdf"),
                str(manifest.get("category") or doc_row.get("category") or "일반 자료"),
                int(manifest.get("priority") or doc_row.get("priority") or 60),
                int(doc_row.get("page_count") or len(pages)),
                int(doc_row.get("ocr_pages") or 0),
                int(doc_row.get("total_chars") or 0),
                str(doc_row.get("created_at") or now),
                str(doc_row.get("tags_json") or "[]"),
            ),
        )

        if pages:
            conn.executemany(
                """
                INSERT INTO pages (doc_id, notebook_id, page_no, text, is_ocr, has_table, has_form)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        doc_id,
                        notebook_id,
                        int(p["page_no"]),
                        str(p.get("text") or ""),
                        int(p.get("is_ocr") or 0),
                        int(p.get("has_table") or 0),
                        int(p.get("has_form") or 0),
                    )
                    for p in pages
                ],
            )

        old_to_new_chunk_id: dict[int, int] = {}
        fts_rows: list[tuple[Any, ...]] = []
        parent_map: dict[str, str] = {}
        for ch in chunks:
            tok_val = str(ch.get("search_tokens") or "")
            if not tok_val:
                from core.database import build_search_tokens

                tok_val = build_search_tokens(
                    f"{ch.get('context_header') or ''} {ch.get('heading') or ''} {ch.get('section_path') or ''} {ch.get('content') or ''}"
                )
            p_key = str(ch.get("parent_key") or "")
            p_txt = str(ch.get("parent_content") or "")
            inline_parent = ""
            if p_txt:
                if p_key:
                    if len(p_txt) > len(parent_map.get(p_key, "")):
                        parent_map[p_key] = p_txt
                else:
                    inline_parent = p_txt
            cur = conn.execute(
                """
                INSERT INTO chunks (
                    doc_id, notebook_id, page_start, page_end, heading, section_path,
                    content, search_tokens, char_len, parent_key, context_header,
                    parent_content, chunk_type
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    doc_id,
                    notebook_id,
                    int(ch["page_start"]),
                    int(ch["page_end"]),
                    str(ch.get("heading") or ""),
                    str(ch.get("section_path") or ""),
                    str(ch.get("content") or ""),
                    "",
                    int(ch.get("char_len") or len(str(ch.get("content") or ""))),
                    p_key,
                    str(ch.get("context_header") or ""),
                    inline_parent,
                    str(ch.get("chunk_type") or "clause"),
                ),
            )
            new_cid = int(cur.lastrowid or 0)
            old_to_new_chunk_id[int(ch["id"])] = new_cid
            if contentless:
                fts_rows.append(
                    (
                        new_cid,
                        str(ch.get("content") or ""),
                        str(ch.get("heading") or ""),
                        tok_val,
                    )
                )
            else:
                fts_rows.append(
                    (
                        new_cid,
                        str(ch.get("content") or ""),
                        str(ch.get("heading") or ""),
                        tok_val,
                        doc_id,
                        notebook_id,
                        new_cid,
                    )
                )

        if parent_map:
            conn.executemany(
                "INSERT OR REPLACE INTO chunk_parents(doc_id, parent_key, content) VALUES (?, ?, ?)",
                [(doc_id, pk, pt) for pk, pt in parent_map.items()],
            )

        if fts_rows:
            if contentless:
                conn.executemany(
                    "INSERT INTO chunks_fts (rowid, content, heading, search_tokens) VALUES (?, ?, ?, ?)",
                    fts_rows,
                )
            else:
                conn.executemany(
                    "INSERT INTO chunks_fts (rowid, content, heading, search_tokens, doc_id, notebook_id, chunk_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    fts_rows,
                )

        if refs:
            mapped_refs = [
                (
                    old_to_new_chunk_id[int(r["source_chunk_id"])],
                    doc_id,
                    notebook_id,
                    str(r.get("ref_type") or "article"),
                    str(r.get("ref_target") or ""),
                    str(r.get("target_doc_hint") or ""),
                )
                for r in refs
                if int(r["source_chunk_id"]) in old_to_new_chunk_id
            ]
            if mapped_refs:
                conn.executemany(
                    "INSERT INTO chunk_refs (source_chunk_id, doc_id, notebook_id, ref_type, ref_target, target_doc_hint) VALUES (?, ?, ?, ?, ?, ?)",
                    mapped_refs,
                )

        if forms:
            conn.executemany(
                """
                INSERT OR REPLACE INTO forms_catalog (
                    id, doc_id, notebook_id, title, category, form_type,
                    page_start, page_end, has_table, sample_text, fields_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        str(f["id"]),
                        doc_id,
                        notebook_id,
                        str(f["title"]),
                        str(f.get("category") or "서식"),
                        str(f.get("form_type") or "form"),
                        int(f["page_start"]),
                        int(f["page_end"]),
                        int(f.get("has_table") or 0),
                        str(f.get("sample_text") or ""),
                        str(f.get("fields_json") or "[]"),
                        str(f.get("created_at") or now),
                    )
                    for f in forms
                ],
            )

        bump_corpus_seq(conn, notebook_id)
        append_sync_log(
            conn,
            notebook_id,
            "document",
            doc_id,
            "pack_import",
            {
                "pack_id": manifest.get("pack_id", ""),
                "title": str(manifest.get("title") or doc_row.get("title") or ""),
                "chunks": len(chunks),
            },
        )

    from core.retriever import clear_retrieval_cache

    clear_retrieval_cache()

    return {
        "ok": True,
        "pack_id": manifest.get("pack_id", ""),
        "doc_id": doc_id,
        "title": str(manifest.get("title") or doc_row.get("title") or ""),
        "page_count": int(doc_row.get("page_count") or len(pages)),
        "chunk_count": len(chunks),
        "form_count": len(forms),
        "mode": "preindexed_instant",
    }


def _is_safe_pack_url(url: str) -> bool:
    try:
        u = urlparse(url.strip())
    except Exception:
        return False
    if u.scheme == "https":
        return True
    if u.scheme == "http":
        host = (u.hostname or "").lower()
        return (
            host in {"127.0.0.1", "localhost", "::1"}
            or host.startswith("192.168.")
            or host.startswith("10.")
            or host.startswith("100.")
            or host.endswith(".local")
        )
    return False


async def fetch_remote_catalog(catalog_url: str = "") -> dict[str, Any]:
    """Fetch available PDF packs from a server catalog URL (falls back to locally hosted packs if present)."""
    url = (catalog_url or "").strip() or DEFAULT_PACK_CATALOG_URL
    if not _is_safe_pack_url(url):
        raise ValueError("안전한 HTTPS 또는 로컬/내부 네트워크 서버 주소만 사용할 수 있습니다.")

    headers = {"User-Agent": f"MokpoSarangChurchQA/{APP_VERSION}", "Accept": "application/json"}
    timeout = httpx.Timeout(connect=8.0, read=15.0, write=8.0, pool=8.0)
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True, headers=headers) as client:
            resp = await client.get(url)
            if resp.status_code >= 400:
                raise RuntimeError(f"자료 서버 응답 오류 (HTTP {resp.status_code})")
            data = resp.json()
            if not isinstance(data, dict) or not isinstance(data.get("packs"), list):
                raise RuntimeError("서버 카탈로그 형식이 올바르지 않습니다.")
            # Resolve relative download_url values against the catalog URL
            resolved_packs: list[dict[str, Any]] = []
            for p in data["packs"]:
                if not isinstance(p, dict):
                    continue
                item = dict(p)
                raw_dl = str(item.get("download_url") or item.get("filename") or "").strip()
                if raw_dl and not raw_dl.startswith(("http://", "https://")):
                    item["download_url"] = urljoin(url, raw_dl)
                resolved_packs.append(item)
            return {
                "ok": True,
                "catalog_url": url,
                "updated_at": str(data.get("updated_at") or ""),
                "packs": resolved_packs,
            }
    except Exception as exc:
        # Graceful fallback to locally hosted packs if user hasn't published yet or is offline
        local_cat = _load_local_catalog(get_packs_dir())
        if local_cat.get("packs"):
            return {
                "ok": True,
                "catalog_url": url,
                "updated_at": str(local_cat.get("updated_at") or ""),
                "packs": local_cat["packs"],
                "fallback_local": True,
                "warning": f"원격 서버 연결 불가({exc}) — 로컬 팩 목록을 표시합니다.",
            }
        raise RuntimeError(f"자료 서버에 연결하지 못했습니다: {exc}") from exc


async def download_and_install_pack(
    db: Database,
    pack_entry: dict[str, Any],
    code: str,
    notebook_id: str = DEFAULT_NOTEBOOK_ID,
    progress_cb: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """Download encrypted .qapack from server (or local disk), verify SHA-256, decrypt with code, and import."""
    dl_url = str(pack_entry.get("download_url") or "").strip()
    fname = Path(str(pack_entry.get("filename") or f"pack_{pack_entry.get('pack_id', 'x')}.qapack")).name
    title = str(pack_entry.get("title") or fname)
    expected_sha = str(pack_entry.get("sha256") or "").strip().lower()

    if progress_cb:
        progress_cb(5, f"'{title}' 암호화 팩 내려받는 중...")

    # Check if served locally from our own data/packs/ folder
    local_candidate = get_packs_dir() / fname
    if dl_url.startswith("/api/packs/files/") and local_candidate.exists():
        enc_bytes = local_candidate.read_bytes()
    else:
        if not _is_safe_pack_url(dl_url):
            raise ValueError(f"안전하지 않은 다운로드 주소입니다: {dl_url}")
        headers = {"User-Agent": f"MokpoSarangChurchQA/{APP_VERSION}"}
        timeout = httpx.Timeout(connect=12.0, read=180.0, write=15.0, pool=12.0)
        chunks_buf = bytearray()
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True, headers=headers) as client:
            async with client.stream("GET", dl_url) as resp:
                if resp.status_code >= 400:
                    raise RuntimeError(f"'{title}' 다운로드 실패 (HTTP {resp.status_code})")
                total = int(resp.headers.get("content-length") or pack_entry.get("size_bytes") or 0)
                done = 0
                async for piece in resp.aiter_bytes(chunk_size=128 * 1024):
                    chunks_buf.extend(piece)
                    done += len(piece)
                    if progress_cb and total > 0:
                        pct = min(75, 5 + int((done / total) * 70))
                        progress_cb(pct, f"'{title}' 다운로드 중 ({done / (1024*1024):.1f} / {total / (1024*1024):.1f} MB)")
        enc_bytes = bytes(chunks_buf)

    if expected_sha and _sha256_bytes(enc_bytes) != expected_sha:
        raise RuntimeError(f"'{title}' 파일 무결성 검증(SHA-256)에 실패했습니다. 다시 시도해 주세요.")

    if progress_cb:
        progress_cb(82, f"'{title}' 코드 검증 및 복호화 중...")

    plain_zip = decrypt_pack_bytes(enc_bytes, code)

    if progress_cb:
        progress_cb(90, f"'{title}' 로컬 검색 색인 등록 중...")

    res = import_decrypted_pack_into_db(db, plain_zip, notebook_id=notebook_id)
    if progress_cb:
        progress_cb(100, f"'{title}' 설치 완료 ({res.get('page_count', 0)}쪽)")
    return res


def get_pending_pack_requests(data_dir: Path | None = None) -> dict[str, Any] | None:
    p = (data_dir or get_data_dir()) / PENDING_PACKS_FILENAME
    if not p.exists():
        return None
    for enc in ("utf-8-sig", "utf-8", "cp949"):
        try:
            raw = json.loads(p.read_text(encoding=enc))
            if isinstance(raw, dict) and isinstance(raw.get("items"), list) and len(raw["items"]) > 0:
                return raw
        except Exception:
            continue
    return None


def clear_pending_pack_requests(data_dir: Path | None = None) -> None:
    p = (data_dir or get_data_dir()) / PENDING_PACKS_FILENAME
    try:
        p.unlink(missing_ok=True)
    except OSError:
        pass
