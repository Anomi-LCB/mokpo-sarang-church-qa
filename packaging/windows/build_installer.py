from __future__ import annotations

import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.database import Database

BUILD_SEED = ROOT / "build" / "installer_seed"
APP_EXEC_NAME = "목포사랑의교회 행정Q&A"


def _find_iscc() -> Path:
    candidates = [
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
        Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
        Path(r"C:\Program Files\Inno Setup 6\ISCC.exe"),
    ]
    which = shutil.which("ISCC")
    if which:
        candidates.insert(0, Path(which))
    for c in candidates:
        if c.exists():
            return c
    raise FileNotFoundError("Inno Setup 6 (ISCC.exe)를 찾을 수 없습니다.")


def _prepare_clean_empty_seed() -> Path:
    """Create an ultra-slim, clean empty SQLite schema DB (~120 KB, zero church PDFs baked into installer).

    Users choose 0..4 code-locked PDFs during installation (or anytime inside Library -> Server Code Download),
    keeping the Windows installer under ~170 MB and never bundling private PDFs inside the public setup binary.
    """
    if BUILD_SEED.exists():
        shutil.rmtree(BUILD_SEED)
    BUILD_SEED.mkdir(parents=True, exist_ok=True)

    dst_db = BUILD_SEED / "church_search.db"
    db = Database(db_path=dst_db)
    db.ensure_default_notebook()
    db.close_pooled_connections()

    # Compact into a single clean non-WAL file
    conn = sqlite3.connect(str(dst_db))
    try:
        conn.execute("PRAGMA journal_mode=DELETE")
        conn.execute("VACUUM")
    finally:
        conn.close()

    for suffix in ("-wal", "-shm"):
        p = Path(str(dst_db) + suffix)
        if p.exists():
            p.unlink(missing_ok=True)

    print(
        f"[installer-seed] ultra-slim clean empty DB ready: {dst_db.stat().st_size / 1024:.1f} KB (0 bundled PDFs)",
        flush=True,
    )
    return BUILD_SEED


def main() -> None:
    exe_dir = ROOT / "dist" / APP_EXEC_NAME
    if not (exe_dir / f"{APP_EXEC_NAME}.exe").exists():
        raise FileNotFoundError(f"dist/{APP_EXEC_NAME}/{APP_EXEC_NAME}.exe 가 없습니다. 먼저 build_exe.py 를 실행하세요.")

    apk_path = ROOT / "dist" / "목포사랑의교회-행정Q&A.apk"
    if not apk_path.exists():
        raise FileNotFoundError(f"{apk_path} 가 없습니다. 먼저 android/build_apk.py 를 실행하세요.")

    iscc = _find_iscc()
    _prepare_clean_empty_seed()

    # Ensure UTF-8 BOM on installer.iss so Korean renders crisply in Inno Setup UI
    iss_path = ROOT / "packaging" / "windows" / "installer.iss"
    iss_txt = iss_path.read_text(encoding="utf-8-sig")
    iss_path.write_text(iss_txt, encoding="utf-8-sig")

    kor_isl = iscc.parent / "Languages" / "Korean.isl"
    define_args = [
        f"/DProjectRoot={ROOT}",
        f"/DSeedDir={BUILD_SEED}",
        f"/DHasKoreanIsl={'1' if kor_isl.exists() else '0'}",
    ]
    cmd = [str(iscc), *define_args, str(iss_path)]
    print("Running ISCC:", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=str(ROOT), check=True)

    out_setup = ROOT / "dist" / "목포사랑의교회 행정Q&A 설치.exe"
    if not out_setup.exists():
        raise RuntimeError(f"설치 파일이 생성되지 않았습니다: {out_setup}")
    size_mb = out_setup.stat().st_size / (1024 * 1024)
    print(f"\nOfficial Windows Installer ready: {out_setup} ({out_setup.stat().st_size:,} bytes / {size_mb:.2f} MB)", flush=True)


if __name__ == "__main__":
    main()
