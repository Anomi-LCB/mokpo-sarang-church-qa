"""LEXIA Lossless Smart Vault Engine with optional Rust Native Accelerator.

Designed for always-on church PC / mini-PC / NAS deployments:
- 100% lossless defaults (never deletes or degrades original content)
- SHA-256 Content-Addressable Storage (CAS) hardlink deduplication
- Unified Markdown (.md.gz) canonical mirror for notebooks & standardization submissions
- Lossless media optimization (PNG/BMP/TIFF -> lossless WebP; WAV -> FLAC & MP4 faststart via ffmpeg)
- Bit-rot integrity auditing accelerated by pure zero-dependency Rust CLI (`lexia-vault`)
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.compact_storage import load_storage_policy, optimize_image_file_to_webp, optimize_storage
from core.config import get_data_dir, get_notebooks_dir
from core.database import Database

_LAST_RUN_KEY = "smart_vault_last_run"
_LAST_VERIFY_KEY = "smart_vault_last_verify"
_MIN_CAS_BYTES = 4096

_IMAGE_LOSSLESS_EXTS = {".png", ".bmp", ".tif", ".tiff"}
_MEDIA_AUDIO_EXTS = {".wav", ".flac", ".mp3", ".m4a", ".ogg", ".opus"}
_MEDIA_VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi"}
_DOC_EXTS = {".pdf", ".docx", ".doc", ".hwpx", ".hwp", ".xlsx", ".xls", ".pptx", ".txt", ".md", ".gz"}

_VAULT_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS vault_cas_blobs (
    sha256 TEXT PRIMARY KEY,
    blob_path TEXT NOT NULL,
    size_bytes INTEGER NOT NULL DEFAULT 0,
    media_kind TEXT NOT NULL DEFAULT 'other',
    original_ext TEXT NOT NULL DEFAULT '',
    ref_count INTEGER NOT NULL DEFAULT 1,
    verified_at TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS vault_file_ledger (
    rel_path TEXT PRIMARY KEY,
    sha256 TEXT NOT NULL,
    size_bytes INTEGER NOT NULL DEFAULT 0,
    media_kind TEXT NOT NULL DEFAULT 'other',
    md_path TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_vault_ledger_sha ON vault_file_ledger(sha256);
"""


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def ensure_vault_schema(db: Database) -> None:
    with db.write_tx() as conn:
        conn.executescript(_VAULT_SCHEMA_SQL)


def _classify_media_kind(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in _IMAGE_LOSSLESS_EXTS or ext in {".jpg", ".jpeg", ".webp", ".gif"}:
        return "image"
    if ext in _MEDIA_AUDIO_EXTS:
        return "audio"
    if ext in _MEDIA_VIDEO_EXTS:
        return "video"
    if ext in _DOC_EXTS:
        return "document"
    return "other"


def find_rust_vault_binary() -> Path | None:
    repo_root = Path(__file__).resolve().parent.parent
    exe_name = "lexia-vault.exe" if os.name == "nt" else "lexia-vault"
    candidates = [
        repo_root / "rust" / "lexia-vault-cli" / "target" / "release" / exe_name,
        Path("/usr/local/bin") / exe_name,
    ]
    for c in candidates:
        if c.exists() and c.is_file():
            return c
    found = shutil.which(exe_name) or shutil.which("lexia-vault")
    return Path(found) if found else None


def _python_sha256_file(path: Path) -> tuple[str, int]:
    h = hashlib.sha256()
    total = 0
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(256 * 1024), b""):
            h.update(chunk)
            total += len(chunk)
    return h.hexdigest(), total


def hash_files_fast(paths: list[Path]) -> tuple[dict[str, tuple[str, int]], str]:
    """Hash files using native multi-threaded Rust binary when available, falling back to Python."""
    if not paths:
        return {}, "rust_native" if find_rust_vault_binary() else "python_hashlib"

    bin_path = find_rust_vault_binary()
    if bin_path is not None:
        try:
            payload = "\n".join(str(p) for p in paths) + "\n"
            proc = subprocess.run(
                [str(bin_path), "hash-files", "--stdin"],
                input=payload,
                text=True,
                encoding="utf-8",
                capture_output=True,
                timeout=300,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                data = json.loads(proc.stdout)
                if data.get("ok"):
                    out: dict[str, tuple[str, int]] = {}
                    for item in data.get("files") or []:
                        if "sha256" in item:
                            out[str(item["path"])] = (str(item["sha256"]), int(item.get("size_bytes") or 0))
                    return out, "rust_native"
        except Exception:
            pass

    out_py: dict[str, tuple[str, int]] = {}
    with ThreadPoolExecutor(max_workers=min(8, max(2, os.cpu_count() or 4))) as pool:
        futs = {str(p): pool.submit(_python_sha256_file, p) for p in paths if p.exists() and p.is_file()}
        for k, fut in futs.items():
            try:
                out_py[k] = fut.result()
            except Exception:
                continue
    return out_py, "python_hashlib"


def _collect_managed_files() -> list[Path]:
    data_dir = get_data_dir()
    roots = [
        get_notebooks_dir(),
        data_dir / "standardization" / "uploads",
        data_dir / "standardization" / "markdown",
        data_dir / "lecture_exports" / "assets",
    ]
    files: list[Path] = []
    for root in roots:
        if not root.exists():
            continue
        for f in root.rglob("*"):
            if not f.is_file():
                continue
            if f.name.startswith("."):
                continue
            files.append(f)
    return files


def sync_all_documents_to_markdown(db: Database) -> dict[str, Any]:
    """Ensure every notebook doc and text-bearing standardization submission has a lossless .md.gz mirror."""
    from core.pdf_markdown import sync_notebook_markdowns

    nb_converted = 0
    for nb in db.list_notebooks():
        res = sync_notebook_markdowns(db, nb["id"], doc_ids=None, force=False)
        nb_converted += int(res.get("converted") or 0)

    std_converted = 0
    std_md_dir = get_data_dir() / "standardization" / "markdown"
    try:
        with db.connect() as conn:
            has_tbl = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='std_submissions' LIMIT 1"
            ).fetchone()
            if has_tbl:
                rows = conn.execute(
                    "SELECT id, board_id, title, file_name, extracted_text, created_at FROM std_submissions "
                    "WHERE extracted_text != '' AND status != 'deleted'"
                ).fetchall()
                if rows:
                    std_md_dir.mkdir(parents=True, exist_ok=True)
                    for r in rows:
                        sid = str(r["id"])
                        gz_path = std_md_dir / f"{sid}.md.gz"
                        if gz_path.exists() and gz_path.stat().st_size > 0:
                            continue
                        header = (
                            "---\n"
                            f"id: {sid}\n"
                            f"board_id: {r['board_id']}\n"
                            f"title: {json.dumps(str(r['title'] or ''), ensure_ascii=False)}\n"
                            f"file_name: {json.dumps(str(r['file_name'] or ''), ensure_ascii=False)}\n"
                            f"created_at: {r['created_at']}\n"
                            "---\n\n"
                        )
                        body = header + str(r["extracted_text"] or "")
                        tmp = std_md_dir / f".{sid}.tmp"
                        tmp.write_bytes(gzip.compress(body.encode("utf-8"), compresslevel=6))
                        os.replace(str(tmp), str(gz_path))
                        std_converted += 1
    except Exception:
        pass

    return {
        "notebook_md_synced": nb_converted,
        "std_md_synced": std_converted,
    }


def _ffprobe_duration(path: Path) -> float | None:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return None
    try:
        proc = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return float(proc.stdout.strip())
    except Exception:
        pass
    return None


def optimize_media_files_lossless(db: Database) -> dict[str, Any]:
    """Losslessly optimize PNG/BMP/TIFF -> lossless WebP, WAV -> FLAC, and MP4/MOV -> +faststart."""
    policy = load_storage_policy(db)
    strict = bool(policy.get("strict_lossless", True))
    ffmpeg = shutil.which("ffmpeg")
    stats: dict[str, Any] = {
        "ffmpeg_available": bool(ffmpeg),
        "images_optimized": 0,
        "audio_flac_converted": 0,
        "video_faststart_remuxed": 0,
        "bytes_saved": 0,
    }

    scan_roots = [
        get_data_dir() / "standardization" / "uploads",
        get_data_dir() / "lecture_exports" / "assets",
    ]
    for root in scan_roots:
        if not root.exists():
            continue
        for f in list(root.rglob("*")):
            if not f.is_file() or f.name.startswith("."):
                continue
            ext = f.suffix.lower()
            if ext in _IMAGE_LOSSLESS_EXTS and policy.get("compact_images_webp", True):
                # Skip if stored_path in std_submissions references it directly? Wait: only convert if not referenced by exact path or skip safely
                # Actually preserve original filename safely only inside lecture assets; for std uploads, keep path stable!
                if "lecture_exports" in str(root):
                    new_p, before, after = optimize_image_file_to_webp(f, strict_lossless=strict)
                    if after < before:
                        stats["images_optimized"] += 1
                        stats["bytes_saved"] += before - after
            elif ffmpeg and policy.get("media_lossless_remux", True):
                if ext == ".wav" and f.stat().st_size >= 64 * 1024:
                    dur_before = _ffprobe_duration(f)
                    tmp_flac = f.with_suffix(".tmp.flac")
                    dest_flac = f.with_suffix(".flac")
                    try:
                        proc = subprocess.run(
                            [ffmpeg, "-y", "-i", str(f), "-c:a", "flac", "-compression_level", "8", str(tmp_flac)],
                            capture_output=True,
                            timeout=180,
                            check=False,
                        )
                        if proc.returncode == 0 and tmp_flac.exists() and tmp_flac.stat().st_size < f.stat().st_size:
                            dur_after = _ffprobe_duration(tmp_flac)
                            if dur_before is None or dur_after is None or abs(dur_after - dur_before) <= 0.25:
                                saved = f.stat().st_size - tmp_flac.stat().st_size
                                os.replace(str(tmp_flac), str(dest_flac))
                                f.unlink(missing_ok=True)
                                stats["audio_flac_converted"] += 1
                                stats["bytes_saved"] += saved
                            else:
                                tmp_flac.unlink(missing_ok=True)
                        else:
                            tmp_flac.unlink(missing_ok=True)
                    except Exception:
                        tmp_flac.unlink(missing_ok=True)
                elif ext in (".mp4", ".mov") and f.stat().st_size >= 128 * 1024:
                    dur_before = _ffprobe_duration(f)
                    fd, tmp_name = tempfile.mkstemp(prefix=".remux_", suffix=ext, dir=str(f.parent))
                    os.close(fd)
                    tmp_vid = Path(tmp_name)
                    try:
                        proc = subprocess.run(
                            [ffmpeg, "-y", "-i", str(f), "-c", "copy", "-movflags", "+faststart", str(tmp_vid)],
                            capture_output=True,
                            timeout=180,
                            check=False,
                        )
                        if proc.returncode == 0 and tmp_vid.exists() and 0 < tmp_vid.stat().st_size <= f.stat().st_size:
                            dur_after = _ffprobe_duration(tmp_vid)
                            if dur_before is None or dur_after is None or abs(dur_after - dur_before) <= 0.25:
                                saved = max(0, f.stat().st_size - tmp_vid.stat().st_size)
                                if saved > 0:
                                    os.replace(str(tmp_vid), str(f))
                                    stats["video_faststart_remuxed"] += 1
                                    stats["bytes_saved"] += saved
                                else:
                                    tmp_vid.unlink(missing_ok=True)
                            else:
                                tmp_vid.unlink(missing_ok=True)
                        else:
                            tmp_vid.unlink(missing_ok=True)
                    except Exception:
                        tmp_vid.unlink(missing_ok=True)
    return stats


def deduplicate_data_vault_cas(db: Database) -> dict[str, Any]:
    """Deduplicate identical files (>=4KB) via atomic SHA-256 CAS hardlinks with zero content loss."""
    ensure_vault_schema(db)
    data_dir = get_data_dir()
    cas_root = data_dir / "vault_cas"
    cas_root.mkdir(parents=True, exist_ok=True)

    files = _collect_managed_files()
    hash_map, accel = hash_files_fast(files)
    ts = _now_iso()

    deduped_files = 0
    bytes_saved = 0
    seen_counts: dict[str, int] = {}
    ledger_rows: list[tuple[str, str, int, str, str, str]] = []
    blob_rows: dict[str, tuple[str, str, int, str, str, str]] = {}

    for f in files:
        key = str(f)
        if key not in hash_map:
            continue
        sha, size = hash_map[key]
        kind = _classify_media_kind(f)
        try:
            rel = f.resolve().relative_to(data_dir.resolve()).as_posix()
        except Exception:
            rel = f.name

        seen_counts[sha] = seen_counts.get(sha, 0) + 1

        if size >= _MIN_CAS_BYTES:
            blob_dir = cas_root / sha[:2]
            blob_path = blob_dir / f"{sha}.blob"
            try:
                if not blob_path.exists():
                    blob_dir.mkdir(parents=True, exist_ok=True)
                    os.link(str(f), str(blob_path))
                else:
                    src_stat = f.stat()
                    blob_stat = blob_path.stat()
                    if src_stat.st_ino != blob_stat.st_ino or src_stat.st_dev != blob_stat.st_dev:
                        fd, tmp_name = tempfile.mkstemp(prefix=".caslink_", dir=str(f.parent))
                        os.close(fd)
                        tmp_link = Path(tmp_name)
                        tmp_link.unlink(missing_ok=True)
                        try:
                            os.link(str(blob_path), str(tmp_link))
                            os.replace(str(tmp_link), str(f))
                            deduped_files += 1
                            bytes_saved += size
                        except OSError:
                            tmp_link.unlink(missing_ok=True)
                blob_rows[sha] = (
                    sha,
                    blob_path.relative_to(data_dir).as_posix(),
                    size,
                    kind,
                    f.suffix.lower(),
                    ts,
                )
            except OSError:
                pass

        ledger_rows.append((rel, sha, size, kind, "", ts))

    with db.write_tx() as conn:
        for sha, bpath, sz, kind, ext, cts in blob_rows.values():
            conn.execute(
                """
                INSERT INTO vault_cas_blobs(sha256, blob_path, size_bytes, media_kind, original_ext, ref_count, verified_at, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(sha256) DO UPDATE SET
                    ref_count = excluded.ref_count,
                    verified_at = excluded.verified_at
                """,
                (sha, bpath, sz, kind, ext, seen_counts.get(sha, 1), cts, cts),
            )
        for rel, sha, sz, kind, md_p, uts in ledger_rows:
            conn.execute(
                """
                INSERT INTO vault_file_ledger(rel_path, sha256, size_bytes, media_kind, md_path, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(rel_path) DO UPDATE SET
                    sha256 = excluded.sha256,
                    size_bytes = excluded.size_bytes,
                    media_kind = excluded.media_kind,
                    updated_at = excluded.updated_at
                """,
                (rel, sha, sz, kind, md_p, uts),
            )

    return {
        "ok": True,
        "accelerator": accel,
        "files_indexed": len(ledger_rows),
        "cas_blobs_count": len(blob_rows),
        "deduped_files": deduped_files,
        "bytes_saved": bytes_saved,
    }


def verify_vault_integrity(db: Database) -> dict[str, Any]:
    """Re-hash every file recorded in vault_file_ledger & detect missing or bit-rotted files."""
    ensure_vault_schema(db)
    t0 = time.perf_counter()
    data_dir = get_data_dir()
    with db.connect() as conn:
        rows = conn.execute("SELECT rel_path, sha256 FROM vault_file_ledger").fetchall()

    expected_map: dict[str, str] = {}
    targets: list[Path] = []
    missing: list[str] = []
    for r in rows:
        rel = str(r["rel_path"])
        abs_p = data_dir / rel
        expected_map[str(abs_p)] = str(r["sha256"]).lower()
        if abs_p.exists() and abs_p.is_file():
            targets.append(abs_p)
        else:
            missing.append(rel)

    actual_map, accel = hash_files_fast(targets)
    valid = 0
    corrupted: list[dict[str, str]] = []
    for abs_p in targets:
        k = str(abs_p)
        exp = expected_map[k]
        got = actual_map.get(k, ("", 0))[0].lower()
        if not got:
            missing.append(abs_p.relative_to(data_dir).as_posix())
        elif got == exp:
            valid += 1
        else:
            corrupted.append(
                {
                    "path": abs_p.relative_to(data_dir).as_posix(),
                    "expected": exp,
                    "actual": got,
                }
            )

    result = {
        "ok": len(corrupted) == 0 and len(missing) == 0,
        "accelerator": accel,
        "checked": len(rows),
        "valid": valid,
        "missing_count": len(missing),
        "missing": missing[:50],
        "corrupted_count": len(corrupted),
        "corrupted": corrupted[:50],
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        "verified_at": _now_iso(),
    }
    db.set_setting(_LAST_VERIFY_KEY, json.dumps(result, ensure_ascii=False))
    return result


def run_full_smart_vault_optimize(db: Database, trigger: str = "manual") -> dict[str, Any]:
    """Full lossless optimization pipeline: DB/PDF -> MD.gz mirror -> media -> CAS dedup -> integrity -> cloud mirror."""
    ensure_vault_schema(db)
    t0 = time.perf_counter()
    policy = load_storage_policy(db)

    core_opt = optimize_storage(
        db,
        compact_pdfs=bool(policy.get("compact_pdf_streams", True)),
        clean_exports_days=7,
        compact_db=True,
    )
    md_sync = sync_all_documents_to_markdown(db)
    media_opt = optimize_media_files_lossless(db)
    cas_res = (
        deduplicate_data_vault_cas(db)
        if policy.get("cas_dedup_enabled", True)
        else {"deduped_files": 0, "bytes_saved": 0, "accelerator": "rust_native" if find_rust_vault_binary() else "python_hashlib"}
    )
    verify_res = verify_vault_integrity(db)

    mirror_res: dict[str, Any] | None = None
    if policy.get("auto_mirror_on_optimize", True):
        try:
            from core.sync_bridge import get_mirror_config, run_cloud_mirror_backup

            mcfg = get_mirror_config(db)
            if mcfg.get("target_dir"):
                mirror_res = run_cloud_mirror_backup(db)
        except Exception as exc:
            mirror_res = {"ok": False, "error": str(exc)[:200]}

    total_saved = (
        int(core_opt.get("saved_bytes") or 0)
        + int(media_opt.get("bytes_saved") or 0)
        + int(cas_res.get("bytes_saved") or 0)
    )
    summary = {
        "ok": True,
        "trigger": trigger,
        "strict_lossless": bool(policy.get("strict_lossless", True)),
        "total_saved_bytes": total_saved,
        "core_optimize": {
            "saved_bytes": core_opt.get("saved_bytes", 0),
            "details": core_opt.get("details", {}),
        },
        "markdown_sync": md_sync,
        "media_optimize": media_opt,
        "cas_dedup": cas_res,
        "integrity": verify_res,
        "cloud_mirror": mirror_res,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        "finished_at": _now_iso(),
    }
    db.set_setting(_LAST_RUN_KEY, json.dumps(summary, ensure_ascii=False))
    return summary


def get_smart_vault_status(db: Database) -> dict[str, Any]:
    ensure_vault_schema(db)
    rust_bin = find_rust_vault_binary()
    ffmpeg_bin = shutil.which("ffmpeg")
    policy = load_storage_policy(db)

    cas_count = 0
    cas_saved_est = 0
    ledger_count = 0
    try:
        with db.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(size_bytes * CASE WHEN ref_count > 1 THEN ref_count - 1 ELSE 0 END), 0) "
                "FROM vault_cas_blobs"
            ).fetchone()
            if row:
                cas_count = int(row[0] or 0)
                cas_saved_est = int(row[1] or 0)
            row2 = conn.execute("SELECT COUNT(*) FROM vault_file_ledger").fetchone()
            if row2:
                ledger_count = int(row2[0] or 0)
    except Exception:
        pass

    last_run = None
    last_verify = None
    try:
        raw_r = db.get_setting(_LAST_RUN_KEY, "")
        if raw_r:
            last_run = json.loads(raw_r)
        raw_v = db.get_setting(_LAST_VERIFY_KEY, "")
        if raw_v:
            last_verify = json.loads(raw_v)
    except Exception:
        pass

    return {
        "rust_accelerator": {
            "available": rust_bin is not None,
            "binary": str(rust_bin) if rust_bin else "",
            "mode": "rust_native" if rust_bin else "python_hashlib",
        },
        "ffmpeg_available": bool(ffmpeg_bin),
        "cas_blobs_count": cas_count,
        "cas_saved_bytes": cas_saved_est,
        "ledger_files_count": ledger_count,
        "policy": policy,
        "last_run": last_run,
        "last_verify": last_verify,
    }
