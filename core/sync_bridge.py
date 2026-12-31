from __future__ import annotations

import hashlib
import json
import re
import secrets
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from core.config import get_data_dir

_MIRROR_CFG_KEY = "cloud_mirror_config"
_ICAL_TOKEN_KEY = "unified_ical_token"
_ISO_DATE_RE = re.compile(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})")


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def get_mirror_config(db: Any) -> dict[str, Any]:
    raw = db.get_setting(_MIRROR_CFG_KEY, "")
    defaults: dict[str, Any] = {
        "enabled": False,
        "target_dir": "",
        "keep_last": 7,
        "include_markdown": True,
        "last_mirror_at": "",
        "last_mirror_file": "",
        "last_mirror_sha256": "",
        "last_mirror_bytes": 0,
        "last_error": "",
    }
    if not raw:
        return defaults
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            defaults.update(parsed)
    except Exception:
        pass
    defaults["keep_last"] = max(1, min(50, int(defaults.get("keep_last") or 7)))
    defaults["enabled"] = bool(defaults.get("enabled"))
    defaults["include_markdown"] = bool(defaults.get("include_markdown", True))
    return defaults


def save_mirror_config(
    db: Any,
    *,
    enabled: bool | None = None,
    target_dir: str | None = None,
    keep_last: int | None = None,
    include_markdown: bool | None = None,
) -> dict[str, Any]:
    cfg = get_mirror_config(db)
    if enabled is not None:
        cfg["enabled"] = bool(enabled)
    if target_dir is not None:
        cleaned = str(target_dir).strip()
        if cleaned:
            p = Path(cleaned)
            if not p.exists() or not p.is_dir():
                raise ValueError(f"대상 폴더가 존재하지 않거나 디렉터리가 아닙니다: {cleaned}")
        cfg["target_dir"] = cleaned
    if keep_last is not None:
        cfg["keep_last"] = max(1, min(50, int(keep_last)))
    if include_markdown is not None:
        cfg["include_markdown"] = bool(include_markdown)
    db.set_setting(_MIRROR_CFG_KEY, json.dumps(cfg, ensure_ascii=False))
    return cfg


def _collect_counts(db_path: Path) -> dict[str, int]:
    counts: dict[str, int] = {"documents": 0, "std_boards": 0, "lecture_plans": 0, "meeting_records": 0}
    try:
        conn = sqlite3.connect(str(db_path))
        try:
            for tbl in tuple(counts.keys()):
                exists = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name=? LIMIT 1", (tbl,)
                ).fetchone()
                if exists:
                    counts[tbl] = int(conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0])
        finally:
            conn.close()
    except Exception:
        pass
    return counts


def run_cloud_mirror_backup(
    db: Any,
    target_dir: str | None = None,
    keep_last: int | None = None,
    include_markdown: bool | None = None,
) -> dict[str, Any]:
    """Create a consistent SQLite + optional markdown mirror zip in a user cloud-synced folder."""
    cfg = get_mirror_config(db)
    eff_dir_str = str(target_dir if target_dir is not None else cfg.get("target_dir") or "").strip()
    eff_keep = max(1, min(50, int(keep_last if keep_last is not None else cfg.get("keep_last") or 7)))
    eff_md = bool(include_markdown if include_markdown is not None else cfg.get("include_markdown", True))

    if not eff_dir_str:
        raise ValueError("미러 백업 대상 폴더 경로를 먼저 지정해 주세요. (예: Google Drive / OneDrive / NAS)")
    dest_dir = Path(eff_dir_str)
    if not dest_dir.exists() or not dest_dir.is_dir():
        raise ValueError(f"대상 폴더가 존재하지 않습니다: {eff_dir_str}")

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:18]
    zip_name = f"lexia_mirror_{stamp}.zip"
    dest_zip = dest_dir / zip_name

    tmp_dir = Path(tempfile.mkdtemp(prefix="lexia_mirror_"))
    try:
        # 1. Online consistent SQLite snapshot
        snap_db = tmp_dir / "church_search.db"
        src_conn = sqlite3.connect(str(db.db_path), timeout=30.0)
        dst_conn = sqlite3.connect(str(snap_db))
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()

        db_sha = _sha256_file(snap_db)
        db_size = snap_db.stat().st_size
        counts = _collect_counts(snap_db)

        md_files: list[Path] = []
        if eff_md:
            data_dir = get_data_dir()
            for folder_name in ("markdown", "markdown_archive", "md_archive"):
                cand = data_dir / folder_name
                if cand.exists() and cand.is_dir():
                    for f in cand.rglob("*.md"):
                        if f.is_file():
                            md_files.append(f)

        manifest = {
            "app": "LEXIA",
            "created_at": _now_iso(),
            "archive_name": zip_name,
            "db_bytes": db_size,
            "db_sha256": db_sha,
            "markdown_count": len(md_files),
            "counts": counts,
        }

        tmp_zip = tmp_dir / zip_name
        with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            zf.write(snap_db, arcname="church_search.db")
            zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            if md_files:
                data_dir = get_data_dir()
                for mf in md_files[:5000]:
                    try:
                        rel = mf.relative_to(data_dir)
                        zf.write(mf, arcname=f"archive/{rel.as_posix()}")
                    except Exception:
                        continue

        zip_sha = _sha256_file(tmp_zip)
        zip_bytes = tmp_zip.stat().st_size
        shutil.move(str(tmp_zip), str(dest_zip))

        # Rotation: keep newest `eff_keep` lexia_mirror_*.zip files
        existing = sorted(
            (p for p in dest_dir.glob("lexia_mirror_*.zip") if p.is_file()),
            key=lambda p: p.name,
            reverse=True,
        )
        pruned: list[str] = []
        for old in existing[eff_keep:]:
            try:
                old.unlink()
                pruned.append(old.name)
            except Exception:
                pass

        cfg["target_dir"] = eff_dir_str
        cfg["keep_last"] = eff_keep
        cfg["include_markdown"] = eff_md
        cfg["last_mirror_at"] = manifest["created_at"]
        cfg["last_mirror_file"] = str(dest_zip)
        cfg["last_mirror_sha256"] = zip_sha
        cfg["last_mirror_bytes"] = zip_bytes
        cfg["last_error"] = ""
        db.set_setting(_MIRROR_CFG_KEY, json.dumps(cfg, ensure_ascii=False))

        return {
            "ok": True,
            "path": str(dest_zip),
            "name": zip_name,
            "bytes": zip_bytes,
            "sha256": zip_sha,
            "pruned": pruned,
            "manifest": manifest,
        }
    except Exception as exc:
        cfg["last_error"] = str(exc)[:300]
        try:
            db.set_setting(_MIRROR_CFG_KEY, json.dumps(cfg, ensure_ascii=False))
        except Exception:
            pass
        raise
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


# ---- Unified Church Calendar RFC 5545 iCal Feed ----
def get_or_create_ical_token(db: Any) -> str:
    tok = (db.get_setting(_ICAL_TOKEN_KEY, "") or "").strip()
    if len(tok) >= 16:
        return tok
    new_tok = secrets.token_urlsafe(24)
    db.set_setting(_ICAL_TOKEN_KEY, new_tok)
    return new_tok


def rotate_ical_token(db: Any) -> str:
    new_tok = secrets.token_urlsafe(24)
    db.set_setting(_ICAL_TOKEN_KEY, new_tok)
    return new_tok


def _ical_escape(val: str) -> str:
    s = str(val or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    s = s.replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\n")
    return s


def _parse_iso_date(raw: str) -> date | None:
    m = _ISO_DATE_RE.search(str(raw or ""))
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def _add_all_day_event(
    lines: list[str],
    *,
    uid: str,
    dt: date,
    summary: str,
    description: str = "",
    location: str = "",
    category: str = "",
    dtstamp: str,
) -> None:
    dstr = dt.strftime("%Y%m%d")
    lines.extend(
        [
            "BEGIN:VEVENT",
            f"UID:{_ical_escape(uid)}",
            f"DTSTAMP:{dtstamp}",
            f"DTSTART;VALUE=DATE:{dstr}",
            f"SUMMARY:{_ical_escape(summary)}",
        ]
    )
    if description:
        lines.append(f"DESCRIPTION:{_ical_escape(description[:600])}")
    if location:
        lines.append(f"LOCATION:{_ical_escape(location[:160])}")
    if category:
        lines.append(f"CATEGORIES:{_ical_escape(category)}")
    lines.append("END:VEVENT")


def build_unified_ical_feed(
    db: Any,
    std_store: Any = None,
    lecture_store: Any = None,
    meeting_store: Any = None,
) -> str:
    """Aggregate Standardization deadlines, Lecture dates, and Meeting OS dates into RFC 5545 .ics."""
    dtstamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines: list[str] = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//LEXIA//Church Ops Calendar//KO",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "X-WR-CALNAME:LEXIA 교회 일정",
        "X-WR-TIMEZONE:Asia/Seoul",
    ]

    # 1. Standardization board deadlines
    if std_store is not None:
        try:
            boards = std_store.list_boards(is_admin=True)
        except Exception:
            boards = []
        for b in boards:
            dt = _parse_iso_date(str(b.get("deadline") or ""))
            if not dt:
                continue
            _add_all_day_event(
                lines,
                uid=f"std-{b['id']}@lexia",
                dt=dt,
                summary=f"[표준화 마감] {b.get('title') or '표준화 안건'}",
                description=f"분류: {b.get('category') or ''} · 상태: {b.get('status') or ''}\n{b.get('description') or ''}",
                category="표준화실",
                dtstamp=dtstamp,
            )

    # 2. Lecture scheduled dates
    if lecture_store is not None:
        try:
            plans = lecture_store.list_plans(is_admin=True)
        except Exception:
            plans = []
        for p in plans:
            dt = _parse_iso_date(str(p.get("scheduled_date") or ""))
            if not dt:
                continue
            _add_all_day_event(
                lines,
                uid=f"lecture-{p['id']}@lexia",
                dt=dt,
                summary=f"[강의] {p.get('title') or '강의안'}",
                description=f"대상: {p.get('audience_preset') or ''} · {p.get('duration_minutes') or 50}분",
                category="강의준비실",
                dtstamp=dtstamp,
            )

    # 3. Meeting OS records
    if meeting_store is not None:
        try:
            meetings = meeting_store.list_meetings()
        except Exception:
            meetings = []
        for m in meetings:
            dt = _parse_iso_date(str(m.get("meeting_date") or ""))
            if not dt:
                continue
            _add_all_day_event(
                lines,
                uid=f"meeting-{m['id']}@lexia",
                dt=dt,
                summary=f"[회의] {m.get('title') or '회의'}",
                description=f"구분: {m.get('meeting_type') or ''} · 의장: {m.get('chairperson') or ''}",
                location=str(m.get("location") or ""),
                category="회의 OS",
                dtstamp=dtstamp,
            )

    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
