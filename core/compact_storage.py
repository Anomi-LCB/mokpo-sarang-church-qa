"""LEXIA Unified Ultra-Compact Datafication & Storage Optimization Engine."""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import time
from pathlib import Path
from typing import Any

from core.config import get_data_dir, get_exports_dir, get_notebooks_dir, resolve_stored_path
from core.database import (
    Database,
    is_chunks_fts_contentless,
    migrate_chunks_fts_to_contentless,
    supports_contentless_fts5,
)

STORAGE_POLICY_KEY = "storage_policy"

DEFAULT_STORAGE_POLICY: dict[str, bool | int] = {
    "compact_markdown_gzip": True,
    "compact_pdf_streams": True,
    "compact_images_webp": True,
    "prune_original_after_index": False,
    "strict_lossless": True,
    "cas_dedup_enabled": True,
    "auto_optimize_enabled": True,
    "auto_optimize_interval_hours": 24,
    "auto_mirror_on_optimize": True,
    "media_lossless_remux": True,
}


def load_storage_policy(db: Database) -> dict[str, Any]:
    policy: dict[str, Any] = dict(DEFAULT_STORAGE_POLICY)
    try:
        raw = db.get_setting(STORAGE_POLICY_KEY, "")
        if raw:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                for k, default_v in DEFAULT_STORAGE_POLICY.items():
                    if k not in parsed:
                        continue
                    if isinstance(default_v, bool):
                        policy[k] = bool(parsed[k])
                    else:
                        policy[k] = max(1, min(168, int(parsed[k] or default_v)))
    except Exception:
        pass
    return policy


def save_storage_policy(db: Database, patch: dict[str, Any]) -> dict[str, Any]:
    cur = load_storage_policy(db)
    for k, default_v in DEFAULT_STORAGE_POLICY.items():
        if k in patch and patch[k] is not None:
            if isinstance(default_v, bool):
                cur[k] = bool(patch[k])
            else:
                cur[k] = max(1, min(168, int(patch[k])))
    db.set_setting(STORAGE_POLICY_KEY, json.dumps(cur, ensure_ascii=False))
    return cur


def _dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    total = 0
    for f in path.rglob("*"):
        if f.is_file():
            try:
                total += f.stat().st_size
            except OSError:
                pass
    return total


def _pdf_text_fingerprint(pdf_path: Path) -> tuple[int, str]:
    import pymupdf

    h = hashlib.sha256()
    doc = pymupdf.open(str(pdf_path))
    try:
        pages = doc.page_count
        for p in doc:
            h.update((p.get_text("text") or "").encode("utf-8"))
            h.update(b"\x00")
        return pages, h.hexdigest()
    finally:
        doc.close()


def compact_pdf_file(pdf_path: Path, verify_lossless: bool = True) -> tuple[int, int]:
    """Losslessly compact PDF internal streams/xref via PyMuPDF; verify page count & text hash before replacing."""
    if not pdf_path.exists() or pdf_path.suffix.lower() != ".pdf":
        return 0, 0
    before = pdf_path.stat().st_size
    if before < 4096:
        return before, before

    fd, tmp_name = tempfile.mkstemp(prefix=".pdfopt_", suffix=".pdf", dir=str(pdf_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        import pymupdf

        before_fp: tuple[int, str] | None = None
        doc = pymupdf.open(str(pdf_path))
        try:
            if verify_lossless:
                h = hashlib.sha256()
                for p in doc:
                    h.update((p.get_text("text") or "").encode("utf-8"))
                    h.update(b"\x00")
                before_fp = (doc.page_count, h.hexdigest())
            doc.save(str(tmp_path), garbage=4, deflate=True, clean=True)
        finally:
            doc.close()
        after = tmp_path.stat().st_size
        if 0 < after < before:
            if verify_lossless and before_fp is not None:
                after_fp = _pdf_text_fingerprint(tmp_path)
                if after_fp != before_fp:
                    tmp_path.unlink(missing_ok=True)
                    return before, before
            os.replace(str(tmp_path), str(pdf_path))
            return before, after
        tmp_path.unlink(missing_ok=True)
        return before, before
    except Exception:
        tmp_path.unlink(missing_ok=True)
        return before, before


def optimize_image_file_to_webp(
    src_path: Path,
    max_dim: int = 1600,
    quality: int = 82,
    min_bytes_to_convert: int = 48 * 1024,
    strict_lossless: bool = False,
) -> tuple[Path, int, int]:
    """Convert image files to WebP; in strict_lossless mode preserve JPEGs untouched and use lossless full-res WebP."""
    if not src_path.exists():
        return src_path, 0, 0
    before = src_path.stat().st_size
    ext = src_path.suffix.lower()
    if strict_lossless and ext in (".jpg", ".jpeg"):
        return src_path, before, before
    if before < min_bytes_to_convert and ext == ".webp":
        return src_path, before, before
    if before < 16 * 1024:
        return src_path, before, before

    dest = src_path.with_suffix(".webp")
    same_target = dest.resolve() == src_path.resolve()
    fd, tmp_name = tempfile.mkstemp(prefix=".imgopt_", suffix=".webp", dir=str(src_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        from PIL import Image, ImageOps

        orig_size: tuple[int, int] = (0, 0)
        with Image.open(str(src_path)) as im:
            if getattr(im, "is_animated", False):
                tmp_path.unlink(missing_ok=True)
                return src_path, before, before
            im = ImageOps.exif_transpose(im)
            orig_size = im.size
            w, h = im.size
            if not strict_lossless and max(w, h) > max_dim:
                im.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
            if im.mode not in ("RGB", "RGBA"):
                im = im.convert("RGBA" if "A" in im.getbands() else "RGB")
            if strict_lossless:
                im.save(str(tmp_path), format="WEBP", lossless=True, quality=100, method=6)
            else:
                im.save(str(tmp_path), format="WEBP", quality=quality, method=6)

        after = tmp_path.stat().st_size
        if 0 < after < before:
            if strict_lossless:
                with Image.open(str(tmp_path)) as check_im:
                    if check_im.size != orig_size:
                        tmp_path.unlink(missing_ok=True)
                        return src_path, before, before
            os.replace(str(tmp_path), str(dest))
            if not same_target:
                try:
                    src_path.unlink(missing_ok=True)
                except OSError:
                    pass
            return dest, before, after
        tmp_path.unlink(missing_ok=True)
        return src_path, before, before
    except Exception:
        tmp_path.unlink(missing_ok=True)
        return src_path, before, before


def prune_document_original_to_markdown_only(db: Database, doc_id: str) -> dict[str, Any]:
    """Safely drop heavy original file after verifying its .md.gz archive & indexed pages exist."""
    from core.pdf_markdown import ensure_document_markdown

    doc = db.get_document(doc_id)
    if not doc:
        raise ValueError(f"문서를 찾을 수 없습니다: {doc_id}")

    md_info = ensure_document_markdown(db, doc_id, refresh=False)
    md_path = Path(md_info["path"])
    if not md_path.exists() or md_path.stat().st_size == 0:
        raise RuntimeError(f"Markdown 아카이브 확인 실패로 원본을 유지합니다: {doc['title']}")

    raw_sp = str(doc.get("stored_path") or "").strip()
    reclaimed = 0
    if raw_sp:
        resolved = Path(resolve_stored_path(raw_sp, doc.get("notebook_id")))
        if resolved.exists() and resolved.is_file():
            reclaimed = resolved.stat().st_size
            resolved.unlink(missing_ok=True)
        updated = dict(doc)
        updated["stored_path"] = ""
        db.upsert_document(updated)

    return {
        "doc_id": doc["id"],
        "title": doc["title"],
        "reclaimed_bytes": reclaimed,
        "markdown_bytes": md_info["size_bytes"],
        "markdown_file": md_info["file_name"],
    }


def _collect_std_orphan_dirs(db: Database) -> list[Path]:
    data_dir = get_data_dir()
    std_dir = data_dir / "standardization"
    if not std_dir.exists():
        return []
    live_boards: set[str] = set()
    try:
        with db.connect() as conn:
            has_tbl = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='std_boards'"
            ).fetchone()
            if has_tbl:
                live_boards = {str(r[0]) for r in conn.execute("SELECT id FROM std_boards").fetchall()}
    except Exception:
        return []

    orphans: list[Path] = []
    for sub in ("uploads", "publications"):
        sd = std_dir / sub
        if not sd.exists():
            continue
        for child in sd.iterdir():
            if child.is_dir() and child.name not in live_boards:
                orphans.append(child)
    return orphans


def get_storage_audit(db: Database) -> dict[str, Any]:
    data_dir = get_data_dir()
    db_path = Path(db.db_path)
    db_bytes = db_path.stat().st_size if db_path.exists() else 0
    for suffix in ("-wal", "-shm"):
        p = Path(str(db_path) + suffix)
        if p.exists():
            db_bytes += p.stat().st_size

    db_freelist_bytes = 0
    db_redundant_bytes = 0
    fts_contentless = False
    fts_redundant_bytes = 0
    try:
        with db.connect() as conn:
            fc = int(conn.execute("PRAGMA freelist_count").fetchone()[0] or 0)
            ps = int(conn.execute("PRAGMA page_size").fetchone()[0] or 4096)
            db_freelist_bytes = fc * ps
            fts_contentless = is_chunks_fts_contentless(conn)
            if not fts_contentless and supports_contentless_fts5():
                try:
                    row_fts = conn.execute(
                        "SELECT COALESCE(SUM(LENGTH(CAST(c0 AS BLOB)) + LENGTH(CAST(c1 AS BLOB)) + LENGTH(CAST(c2 AS BLOB))), 0) "
                        "FROM chunks_fts_content"
                    ).fetchone()
                    fts_redundant_bytes = int(row_fts[0] if row_fts else 0)
                except sqlite3.Error:
                    fts_redundant_bytes = 0
            row_tok = conn.execute(
                "SELECT COALESCE(SUM(LENGTH(CAST(search_tokens AS BLOB))), 0) FROM chunks WHERE search_tokens != ''"
            ).fetchone()
            row_par = conn.execute(
                "SELECT COALESCE(SUM(LENGTH(CAST(parent_content AS BLOB))), 0) FROM chunks "
                "WHERE parent_content != '' AND (LENGTH(parent_content) <= LENGTH(content) + 60 OR LENGTH(parent_content) > 4000)"
            ).fetchone()
            row_dup_par_tot = conn.execute(
                "SELECT COALESCE(SUM(LENGTH(CAST(parent_content AS BLOB))), 0) FROM chunks "
                "WHERE parent_content != '' AND parent_key != '' AND LENGTH(parent_content) > LENGTH(content) + 60 AND LENGTH(parent_content) <= 4000"
            ).fetchone()
            row_dup_par_uniq = conn.execute(
                "SELECT COALESCE(SUM(mx), 0) FROM ("
                "  SELECT MAX(LENGTH(CAST(parent_content AS BLOB))) AS mx FROM chunks "
                "  WHERE parent_content != '' AND parent_key != '' AND LENGTH(parent_content) > LENGTH(content) + 60 AND LENGTH(parent_content) <= 4000 "
                "  GROUP BY doc_id, parent_key"
                ")"
            ).fetchone()
            dup_par_waste = max(0, int((row_dup_par_tot[0] if row_dup_par_tot else 0) - (row_dup_par_uniq[0] if row_dup_par_uniq else 0)))
            db_redundant_bytes = int(
                (row_tok[0] if row_tok else 0)
                + (row_par[0] if row_par else 0)
                + dup_par_waste
                + fts_redundant_bytes
            )
    except Exception:
        pass

    docs_active_bytes = 0
    docs_active_count = 0
    docs_pruned_count = 0
    docs_orphan_bytes = 0
    docs_orphan_count = 0
    markdown_bytes = 0
    markdown_gzip_count = 0
    markdown_raw_count = 0

    active_names_by_nb: dict[str, set[str]] = {}
    for nb in db.list_notebooks():
        nb_id = nb["id"]
        active_names_by_nb[nb_id] = set()
        for d in db.list_documents(nb_id):
            raw_sp = str(d.get("stored_path") or "").strip()
            if not raw_sp:
                docs_pruned_count += 1
                continue
            rp = Path(resolve_stored_path(raw_sp, nb_id))
            if rp.exists() and rp.is_file():
                active_names_by_nb[nb_id].add(rp.name)
                docs_active_bytes += rp.stat().st_size
                docs_active_count += 1
            else:
                docs_pruned_count += 1

    nb_root = get_notebooks_dir()
    if nb_root.exists():
        for nb_dir in nb_root.iterdir():
            if not nb_dir.is_dir():
                continue
            docs_dir = nb_dir / "docs"
            active_set = active_names_by_nb.get(nb_dir.name, set())
            if docs_dir.exists():
                for f in docs_dir.iterdir():
                    if f.is_file() and f.name not in active_set:
                        docs_orphan_bytes += f.stat().st_size
                        docs_orphan_count += 1
            md_dir = nb_dir / "markdown"
            if md_dir.exists():
                for f in md_dir.iterdir():
                    if not f.is_file():
                        continue
                    markdown_bytes += f.stat().st_size
                    if f.name.endswith(".md.gz"):
                        markdown_gzip_count += 1
                    elif f.name.endswith(".md"):
                        markdown_raw_count += 1

    orphan_std_dirs = _collect_std_orphan_dirs(db)
    std_orphan_bytes = sum(_dir_size_bytes(d) for d in orphan_std_dirs)
    std_total_bytes = _dir_size_bytes(data_dir / "standardization")
    std_active_bytes = max(0, std_total_bytes - std_orphan_bytes)

    exports_bytes = _dir_size_bytes(get_exports_dir())
    backups_dir = data_dir / "backups"
    backups_bytes = _dir_size_bytes(backups_dir)
    # Read-only informational sizes (never auto-deleted)
    packs_bytes = _dir_size_bytes(data_dir / "packs")
    releases_bytes = _dir_size_bytes(data_dir / "releases")
    raw_backup_bytes = 0
    if backups_dir.exists():
        for f in backups_dir.glob("backup_*.db"):
            raw_backup_bytes += f.stat().st_size

    est_md_gzip_save = int(markdown_bytes * 0.68) if markdown_raw_count > 0 else 0
    est_backup_gzip_save = int(raw_backup_bytes * 0.65)
    reclaimable_safe_bytes = (
        docs_orphan_bytes
        + std_orphan_bytes
        + db_freelist_bytes
        + db_redundant_bytes
        + est_md_gzip_save
        + est_backup_gzip_save
    )
    total_bytes = (
        db_bytes
        + docs_active_bytes
        + docs_orphan_bytes
        + markdown_bytes
        + std_total_bytes
        + exports_bytes
        + backups_bytes
    )

    return {
        "db_bytes": db_bytes,
        "db_freelist_bytes": db_freelist_bytes,
        "db_redundant_bytes": db_redundant_bytes,
        "fts_contentless": fts_contentless,
        "fts_redundant_bytes": fts_redundant_bytes,
        "docs_active_bytes": docs_active_bytes,
        "docs_active_count": docs_active_count,
        "docs_pruned_count": docs_pruned_count,
        "docs_orphan_bytes": docs_orphan_bytes,
        "docs_orphan_count": docs_orphan_count,
        "markdown_bytes": markdown_bytes,
        "markdown_gzip_count": markdown_gzip_count,
        "markdown_raw_count": markdown_raw_count,
        "std_active_bytes": std_active_bytes,
        "std_orphan_bytes": std_orphan_bytes,
        "std_orphan_dirs": len(orphan_std_dirs),
        "exports_bytes": exports_bytes,
        "backups_bytes": backups_bytes,
        "packs_bytes": packs_bytes,
        "releases_bytes": releases_bytes,
        "total_bytes": total_bytes,
        "reclaimable_safe_bytes": reclaimable_safe_bytes,
        "reclaimable_prune_originals_bytes": docs_active_bytes,
        "policy": load_storage_policy(db),
    }


def optimize_storage(
    db: Database,
    compact_pdfs: bool = False,
    clean_exports_days: int = 7,
    compact_db: bool = True,
) -> dict[str, Any]:
    """Run safe, 100%-lossless storage optimization (zero active original documents deleted)."""
    from core.pdf_markdown import sync_notebook_markdowns

    before_audit = get_storage_audit(db)
    details: dict[str, Any] = {
        "orphan_docs_removed": 0,
        "orphan_docs_bytes": 0,
        "orphan_std_dirs_removed": 0,
        "orphan_std_bytes": 0,
        "md_upgraded_to_gzip": 0,
        "backups_compressed": 0,
        "stale_exports_removed": 0,
        "pdfs_compacted": 0,
        "pdf_bytes_saved": 0,
        "db_rows_deduped": 0,
        "db_parents_normalized": 0,
        "fts_migrated_contentless": False,
        "fts_migrated_chunks": 0,
    }

    # 1. Remove orphaned files inside notebooks/*/docs/
    active_by_nb: dict[str, set[str]] = {}
    for nb in db.list_notebooks():
        nb_id = nb["id"]
        active_by_nb[nb_id] = set()
        for d in db.list_documents(nb_id):
            sp = str(d.get("stored_path") or "").strip()
            if sp:
                active_by_nb[nb_id].add(Path(resolve_stored_path(sp, nb_id)).name)
    nb_root = get_notebooks_dir()
    if nb_root.exists():
        for nb_dir in nb_root.iterdir():
            docs_dir = nb_dir / "docs"
            if not nb_dir.is_dir() or not docs_dir.exists():
                continue
            active_set = active_by_nb.get(nb_dir.name, set())
            for f in docs_dir.iterdir():
                if f.is_file() and f.name not in active_set:
                    try:
                        details["orphan_docs_bytes"] += f.stat().st_size
                        f.unlink(missing_ok=True)
                        details["orphan_docs_removed"] += 1
                    except OSError:
                        pass

    # 2. Remove orphaned standardization board dirs
    for d in _collect_std_orphan_dirs(db):
        try:
            details["orphan_std_bytes"] += _dir_size_bytes(d)
            shutil.rmtree(d, ignore_errors=True)
            details["orphan_std_dirs_removed"] += 1
        except OSError:
            pass

    # 3. Upgrade any legacy uncompressed .md archives to .md.gz & remove orphaned .md/.md.gz files
    for nb in db.list_notebooks():
        nb_id = nb["id"]
        live_doc_ids = {str(d["id"]) for d in db.list_documents(nb_id)}
        md_dir = nb_root / nb_id / "markdown"
        if md_dir.exists():
            for mf in list(md_dir.iterdir()):
                if mf.is_file() and (mf.name.endswith(".md") or mf.name.endswith(".md.gz")):
                    is_live = any(mf.name.startswith(f"{did}_") for did in live_doc_ids)
                    if mf.name.startswith("doc_") and not is_live:
                        try:
                            mf.unlink(missing_ok=True)
                        except OSError:
                            pass
        res_md = sync_notebook_markdowns(db, nb_id, doc_ids=None, force=False)
        details["md_upgraded_to_gzip"] += int(res_md.get("converted") or 0)

    # 4. Compress legacy raw backup_*.db files to .db.gz
    bdir = get_data_dir() / "backups"
    if bdir.exists():
        for raw_db in sorted(bdir.glob("backup_*.db")):
            gz_path = Path(str(raw_db) + ".gz")
            try:
                with raw_db.open("rb") as src_f, gzip.open(gz_path, "wb", compresslevel=6) as dst_f:
                    shutil.copyfileobj(src_f, dst_f, length=1024 * 1024)
                if gz_path.exists() and 0 < gz_path.stat().st_size < raw_db.stat().st_size:
                    raw_db.unlink(missing_ok=True)
                    details["backups_compressed"] += 1
                else:
                    gz_path.unlink(missing_ok=True)
            except OSError:
                gz_path.unlink(missing_ok=True)

    # 5. Clean stale exports & lecture page caches older than clean_exports_days
    if clean_exports_days >= 0:
        cutoff = time.time() - (clean_exports_days * 86400)
        for scan_root in (get_exports_dir(), get_data_dir() / "lecture_exports" / "page_cache"):
            if not scan_root.exists():
                continue
            for f in list(scan_root.rglob("*")):
                if f.is_file():
                    try:
                        if f.stat().st_mtime < cutoff:
                            f.unlink(missing_ok=True)
                            details["stale_exports_removed"] += 1
                    except OSError:
                        pass

    # 6. Optional lossless PDF stream compaction on active PDFs
    if compact_pdfs:
        for nb in db.list_notebooks():
            for d in db.list_documents(nb["id"]):
                sp = str(d.get("stored_path") or "").strip()
                if not sp:
                    continue
                rp = Path(resolve_stored_path(sp, nb["id"]))
                if rp.exists() and rp.suffix.lower() == ".pdf":
                    b, a = compact_pdf_file(rp)
                    if a < b:
                        details["pdfs_compacted"] += 1
                        details["pdf_bytes_saved"] += b - a

    # 7. Deduplicate redundant SQLite columns (keeps chunks_fts 100% intact) & VACUUM
    if compact_db:
        try:
            with db.write_tx() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS chunk_parents (
                        doc_id TEXT NOT NULL,
                        parent_key TEXT NOT NULL,
                        content TEXT NOT NULL DEFAULT '',
                        PRIMARY KEY (doc_id, parent_key),
                        FOREIGN KEY (doc_id) REFERENCES documents(id) ON DELETE CASCADE
                    )
                    """
                )
                c1 = conn.execute(
                    "UPDATE chunks SET search_tokens = '' WHERE search_tokens != ''"
                )
                c2 = conn.execute(
                    "UPDATE chunks SET parent_content = '' "
                    "WHERE parent_content != '' AND (LENGTH(parent_content) <= LENGTH(content) + 60 OR LENGTH(parent_content) > 4000)"
                )
                conn.execute(
                    """
                    INSERT OR REPLACE INTO chunk_parents(doc_id, parent_key, content)
                    SELECT doc_id, parent_key, parent_content
                    FROM (
                        SELECT doc_id, parent_key, parent_content,
                               ROW_NUMBER() OVER (
                                   PARTITION BY doc_id, parent_key
                                   ORDER BY LENGTH(parent_content) DESC, id ASC
                               ) AS rn
                        FROM chunks
                        WHERE parent_content != '' AND parent_key != ''
                          AND LENGTH(parent_content) > LENGTH(content) + 60
                          AND LENGTH(parent_content) <= 4000
                    )
                    WHERE rn = 1
                    """
                )
                c3 = conn.execute(
                    "UPDATE chunks SET parent_content = '' WHERE parent_content != '' AND parent_key != ''"
                )
                details["db_rows_deduped"] = max(0, c1.rowcount) + max(0, c2.rowcount)
                details["db_parents_normalized"] = max(0, c3.rowcount)
                if supports_contentless_fts5() and not is_chunks_fts_contentless(conn):
                    migrated = migrate_chunks_fts_to_contentless(conn)
                    details["fts_migrated_contentless"] = True
                    details["fts_migrated_chunks"] = migrated
                conn.execute("INSERT INTO chunks_fts(chunks_fts) VALUES('optimize')")
        except Exception:
            pass

        vac_con = sqlite3.connect(str(db.db_path), timeout=60.0, isolation_level=None)
        try:
            vac_con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            vac_con.execute("VACUUM")
            vac_con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            vac_con.execute("PRAGMA optimize")
        finally:
            vac_con.close()

    after_audit = get_storage_audit(db)
    before_bytes = int(before_audit["total_bytes"])
    after_bytes = int(after_audit["total_bytes"])
    return {
        "before_bytes": before_bytes,
        "after_bytes": after_bytes,
        "saved_bytes": max(0, before_bytes - after_bytes),
        "details": details,
        "audit": after_audit,
    }
