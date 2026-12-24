from __future__ import annotations

import gzip
import os
import re
import shutil
import sqlite3
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

from core.config import get_data_dir

MAX_BACKUPS = 12


def get_backups_dir() -> Path:
    p = get_data_dir() / "backups"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _list_backup_files(bdir: Path) -> list[Path]:
    files = [
        p
        for p in bdir.glob("backup_*")
        if p.is_file() and (p.name.endswith(".db.gz") or p.name.endswith(".db"))
    ]
    return sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)


def create_backup(db_path: Path, reason: str = "manual") -> dict[str, Any]:
    """Safely snapshot SQLite DB (WAL-safe via online backup API) and store gzip-compressed."""
    bdir = get_backups_dir()
    safe_reason = re.sub(r"[^a-zA-Z0-9_-]+", "", reason)[:20] or "manual"
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = bdir / f"backup_{stamp}_{safe_reason}.db.gz"

    fd, tmp_db_name = tempfile.mkstemp(prefix=".bak_tmp_", suffix=".db", dir=str(bdir))
    os.close(fd)
    tmp_db = Path(tmp_db_name)
    src = sqlite3.connect(str(db_path), timeout=30.0)
    dst = sqlite3.connect(str(tmp_db))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()

    try:
        with tmp_db.open("rb") as rf, gzip.open(out_path, "wb", compresslevel=6) as gf:
            shutil.copyfileobj(rf, gf, length=1024 * 1024)
    finally:
        tmp_db.unlink(missing_ok=True)

    # Rotate keeping newest MAX_BACKUPS files
    for old in _list_backup_files(bdir)[MAX_BACKUPS:]:
        try:
            old.unlink(missing_ok=True)
        except OSError:
            pass

    st = out_path.stat()
    return {
        "name": out_path.name,
        "size_bytes": st.st_size,
        "created_at": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"),
    }


def ensure_daily_backup(db_path: Path) -> None:
    if not db_path.exists() or db_path.stat().st_size < 4096:
        return
    today_prefix = f"backup_{datetime.now().strftime('%Y%m%d')}_"
    bdir = get_backups_dir()
    if any(p.name.startswith(today_prefix) for p in _list_backup_files(bdir)):
        return
    try:
        create_backup(db_path, reason="daily")
    except Exception:
        pass


def list_backups() -> list[dict[str, Any]]:
    bdir = get_backups_dir()
    out = []
    for f in _list_backup_files(bdir):
        st = f.stat()
        out.append(
            {
                "name": f.name,
                "size_bytes": st.st_size,
                "created_at": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"),
            }
        )
    return out


def get_backup_path(name: str) -> Path | None:
    safe_name = Path(name).name
    if not safe_name.startswith("backup_") or not (safe_name.endswith(".db.gz") or safe_name.endswith(".db")):
        return None
    cand = get_backups_dir() / safe_name
    return cand if cand.exists() and cand.is_file() else None


def restore_backup(db_path: Path, name: str) -> dict[str, Any]:
    target = get_backup_path(name)
    if not target:
        raise FileNotFoundError("백업 파일을 찾을 수 없습니다.")
    # Always snapshot current state before overwriting
    safety = create_backup(db_path, reason="pre_restore")
    temp_restore: Path | None = None
    src_path = target
    if target.name.endswith(".db.gz"):
        fd, tmp_name = tempfile.mkstemp(prefix=".restore_tmp_", suffix=".db", dir=str(get_backups_dir()))
        os.close(fd)
        temp_restore = Path(tmp_name)
        with gzip.open(target, "rb") as gf, temp_restore.open("wb") as wf:
            shutil.copyfileobj(gf, wf, length=1024 * 1024)
        src_path = temp_restore

    try:
        src = sqlite3.connect(str(src_path))
        dst = sqlite3.connect(str(db_path), timeout=30.0)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
    finally:
        if temp_restore is not None:
            temp_restore.unlink(missing_ok=True)
    return {"restored": target.name, "safety_backup": safety["name"]}
