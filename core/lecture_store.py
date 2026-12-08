from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from core.config import get_data_dir, get_db_path


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def get_lecture_exports_dir() -> Path:
    p = get_data_dir() / "exports" / "lectures"
    p.mkdir(parents=True, exist_ok=True)
    return p


LECTURE_SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS lecture_blueprints (
    id TEXT PRIMARY KEY,
    doc_id TEXT NOT NULL UNIQUE,
    notebook_id TEXT NOT NULL DEFAULT 'mokpo-sarang-church',
    book_title TEXT NOT NULL,
    author_name TEXT NOT NULL DEFAULT '',
    analysis_mode TEXT NOT NULL DEFAULT 'hybrid',
    author_intent TEXT NOT NULL DEFAULT '',
    core_thesis TEXT NOT NULL DEFAULT '',
    target_readers TEXT NOT NULL DEFAULT '',
    common_misconceptions_json TEXT NOT NULL DEFAULT '[]',
    narrative_arc_json TEXT NOT NULL DEFAULT '[]',
    chapters_json TEXT NOT NULL DEFAULT '[]',
    scripture_index_json TEXT NOT NULL DEFAULT '[]',
    key_quotes_json TEXT NOT NULL DEFAULT '[]',
    analyzed_pages INTEGER NOT NULL DEFAULT 0,
    total_pages INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'ready',
    ai_engine TEXT NOT NULL DEFAULT 'offline',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_lecture_blueprints_doc ON lecture_blueprints(doc_id);

CREATE TABLE IF NOT EXISTS lecture_courses (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    doc_id TEXT NOT NULL DEFAULT '',
    doc_title TEXT NOT NULL DEFAULT '',
    course_type TEXT NOT NULL DEFAULT 'series',
    audience_preset TEXT NOT NULL DEFAULT 'discipleship',
    total_weeks INTEGER NOT NULL DEFAULT 8,
    duration_minutes INTEGER NOT NULL DEFAULT 60,
    description TEXT NOT NULL DEFAULT '',
    curriculum_json TEXT NOT NULL DEFAULT '[]',
    group_id TEXT NOT NULL DEFAULT '',
    is_shared INTEGER NOT NULL DEFAULT 0,
    owner_id TEXT NOT NULL DEFAULT '',
    owner_label TEXT NOT NULL DEFAULT '교역자',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_lecture_courses_group ON lecture_courses(group_id, is_shared, updated_at);

CREATE TABLE IF NOT EXISTS lecture_plans (
    id TEXT PRIMARY KEY,
    course_id TEXT NOT NULL DEFAULT '',
    week_no INTEGER NOT NULL DEFAULT 1,
    doc_id TEXT NOT NULL DEFAULT '',
    doc_title TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    subtitle TEXT NOT NULL DEFAULT '',
    prep_mode TEXT NOT NULL DEFAULT 'standard',
    audience_preset TEXT NOT NULL DEFAULT 'discipleship',
    duration_minutes INTEGER NOT NULL DEFAULT 50,
    page_start INTEGER NOT NULL DEFAULT 1,
    page_end INTEGER NOT NULL DEFAULT 1,
    chapter_title TEXT NOT NULL DEFAULT '',
    author_intent_note TEXT NOT NULL DEFAULT '',
    core_summary_3lines_json TEXT NOT NULL DEFAULT '[]',
    segments_json TEXT NOT NULL DEFAULT '[]',
    anticipated_qa_json TEXT NOT NULL DEFAULT '[]',
    homework_json TEXT NOT NULL DEFAULT '{}',
    hymns_json TEXT NOT NULL DEFAULT '[]',
    worksheet_json TEXT NOT NULL DEFAULT '{}',
    infographic_json TEXT NOT NULL DEFAULT '{}',
    kakao_cards_json TEXT NOT NULL DEFAULT '{}',
    group_id TEXT NOT NULL DEFAULT '',
    is_shared INTEGER NOT NULL DEFAULT 0,
    owner_id TEXT NOT NULL DEFAULT '',
    owner_label TEXT NOT NULL DEFAULT '교역자',
    version INTEGER NOT NULL DEFAULT 1,
    ai_engine TEXT NOT NULL DEFAULT 'offline',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_lecture_plans_course ON lecture_plans(course_id, week_no);
CREATE INDEX IF NOT EXISTS idx_lecture_plans_group ON lecture_plans(group_id, is_shared, updated_at);

CREATE TABLE IF NOT EXISTS custom_hymns (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL DEFAULT 'ccm',
    number TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    artist TEXT NOT NULL DEFAULT '',
    themes_json TEXT NOT NULL DEFAULT '[]',
    mood TEXT NOT NULL DEFAULT '경배·은혜',
    timing TEXT NOT NULL DEFAULT '여는 찬양',
    note TEXT NOT NULL DEFAULT '',
    doc_id TEXT NOT NULL DEFAULT '',
    created_by TEXT NOT NULL DEFAULT '교역자',
    created_at TEXT NOT NULL
);
"""


def _loads_safe(raw: Any, default: Any) -> Any:
    if isinstance(raw, (list, dict)):
        return raw
    if not raw:
        return default
    try:
        val = json.loads(str(raw))
        return val if isinstance(val, type(default)) else default
    except Exception:
        return default


def _dumps(val: Any) -> str:
    return json.dumps(val, ensure_ascii=False)


class LectureStore:
    """SQLite persistence layer for Book Blueprints, Series Courses, Lecture Plans, and Custom Hymns."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else get_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._lock, self.connect() as conn:
            conn.executescript(LECTURE_SCHEMA_SQL)

    # ── Book Blueprints ──────────────────────────────────────────────────────

    def _row_to_blueprint(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "doc_id": row["doc_id"],
            "notebook_id": row["notebook_id"],
            "book_title": row["book_title"],
            "author_name": row["author_name"],
            "analysis_mode": row["analysis_mode"],
            "author_intent": row["author_intent"],
            "core_thesis": row["core_thesis"],
            "target_readers": row["target_readers"],
            "common_misconceptions": _loads_safe(row["common_misconceptions_json"], []),
            "narrative_arc": _loads_safe(row["narrative_arc_json"], []),
            "chapters": _loads_safe(row["chapters_json"], []),
            "scripture_index": _loads_safe(row["scripture_index_json"], []),
            "key_quotes": _loads_safe(row["key_quotes_json"], []),
            "analyzed_pages": int(row["analyzed_pages"] or 0),
            "total_pages": int(row["total_pages"] or 0),
            "status": row["status"],
            "ai_engine": row["ai_engine"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def get_blueprint_by_doc(self, doc_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM lecture_blueprints WHERE doc_id = ?", (doc_id,)).fetchone()
            return self._row_to_blueprint(row) if row else None

    def list_blueprints(self, notebook_id: str | None = None) -> list[dict[str, Any]]:
        with self.connect() as conn:
            if notebook_id:
                rows = conn.execute(
                    "SELECT * FROM lecture_blueprints WHERE notebook_id = ? ORDER BY updated_at DESC",
                    (notebook_id,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM lecture_blueprints ORDER BY updated_at DESC").fetchall()
            return [self._row_to_blueprint(r) for r in rows]

    def upsert_blueprint(self, data: dict[str, Any]) -> dict[str, Any]:
        now = _now_iso()
        doc_id = str(data["doc_id"]).strip()
        existing = self.get_blueprint_by_doc(doc_id)
        bp_id = existing["id"] if existing else f"bp_{uuid.uuid4().hex[:12]}"
        created_at = existing["created_at"] if existing else now

        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO lecture_blueprints (
                    id, doc_id, notebook_id, book_title, author_name, analysis_mode,
                    author_intent, core_thesis, target_readers,
                    common_misconceptions_json, narrative_arc_json, chapters_json,
                    scripture_index_json, key_quotes_json,
                    analyzed_pages, total_pages, status, ai_engine, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(doc_id) DO UPDATE SET
                    book_title = excluded.book_title,
                    author_name = excluded.author_name,
                    analysis_mode = excluded.analysis_mode,
                    author_intent = excluded.author_intent,
                    core_thesis = excluded.core_thesis,
                    target_readers = excluded.target_readers,
                    common_misconceptions_json = excluded.common_misconceptions_json,
                    narrative_arc_json = excluded.narrative_arc_json,
                    chapters_json = excluded.chapters_json,
                    scripture_index_json = excluded.scripture_index_json,
                    key_quotes_json = excluded.key_quotes_json,
                    analyzed_pages = excluded.analyzed_pages,
                    total_pages = excluded.total_pages,
                    status = excluded.status,
                    ai_engine = excluded.ai_engine,
                    updated_at = excluded.updated_at
                """,
                (
                    bp_id,
                    doc_id,
                    str(data.get("notebook_id") or "mokpo-sarang-church"),
                    str(data.get("book_title") or "무제 도서"),
                    str(data.get("author_name") or ""),
                    str(data.get("analysis_mode") or "hybrid"),
                    str(data.get("author_intent") or ""),
                    str(data.get("core_thesis") or ""),
                    str(data.get("target_readers") or ""),
                    _dumps(data.get("common_misconceptions") or []),
                    _dumps(data.get("narrative_arc") or []),
                    _dumps(data.get("chapters") or []),
                    _dumps(data.get("scripture_index") or []),
                    _dumps(data.get("key_quotes") or []),
                    int(data.get("analyzed_pages") or 0),
                    int(data.get("total_pages") or 0),
                    str(data.get("status") or "ready"),
                    str(data.get("ai_engine") or "offline"),
                    created_at,
                    now,
                ),
            )
        res = self.get_blueprint_by_doc(doc_id)
        assert res is not None
        return res

    # ── Series Courses ───────────────────────────────────────────────────────

    def _row_to_course(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "title": row["title"],
            "doc_id": row["doc_id"],
            "doc_title": row["doc_title"],
            "course_type": row["course_type"],
            "audience_preset": row["audience_preset"],
            "total_weeks": int(row["total_weeks"] or 1),
            "duration_minutes": int(row["duration_minutes"] or 60),
            "description": row["description"],
            "curriculum": _loads_safe(row["curriculum_json"], []),
            "group_id": row["group_id"],
            "is_shared": bool(row["is_shared"]),
            "owner_id": row["owner_id"],
            "owner_label": row["owner_label"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def create_course(self, data: dict[str, Any]) -> dict[str, Any]:
        now = _now_iso()
        cid = f"crs_{uuid.uuid4().hex[:12]}"
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO lecture_courses (
                    id, title, doc_id, doc_title, course_type, audience_preset,
                    total_weeks, duration_minutes, description, curriculum_json,
                    group_id, is_shared, owner_id, owner_label, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    cid,
                    str(data.get("title") or "새 강의 과정").strip(),
                    str(data.get("doc_id") or ""),
                    str(data.get("doc_title") or ""),
                    str(data.get("course_type") or "series"),
                    str(data.get("audience_preset") or "discipleship"),
                    max(1, int(data.get("total_weeks") or 8)),
                    max(10, int(data.get("duration_minutes") or 60)),
                    str(data.get("description") or ""),
                    _dumps(data.get("curriculum") or []),
                    str(data.get("group_id") or ""),
                    1 if data.get("is_shared") else 0,
                    str(data.get("owner_id") or ""),
                    str(data.get("owner_label") or "교역자"),
                    now,
                    now,
                ),
            )
        course = self.get_course(cid)
        assert course is not None
        return course

    def get_course(self, course_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM lecture_courses WHERE id = ?", (course_id,)).fetchone()
            return self._row_to_course(row) if row else None

    def list_courses(
        self,
        owner_id: str = "",
        member_group_ids: list[str] | None = None,
        is_admin: bool = False,
        group_id: str | None = None,
    ) -> list[dict[str, Any]]:
        gset = set(member_group_ids or [])
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM lecture_courses ORDER BY updated_at DESC").fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            c = self._row_to_course(r)
            if group_id is not None and group_id != "" and c["group_id"] != group_id:
                continue
            visible = (
                is_admin
                or c["is_shared"]
                or (owner_id and c["owner_id"] == owner_id)
                or (c["group_id"] and c["group_id"] in gset)
                or (not c["owner_id"] and not c["group_id"])
            )
            if visible:
                out.append(c)
        return out

    def update_course(self, course_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        existing = self.get_course(course_id)
        if not existing:
            return None
        now = _now_iso()
        merged = {**existing, **updates}
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                UPDATE lecture_courses SET
                    title = ?, audience_preset = ?, total_weeks = ?, duration_minutes = ?,
                    description = ?, curriculum_json = ?, group_id = ?, is_shared = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    str(merged["title"]),
                    str(merged["audience_preset"]),
                    max(1, int(merged["total_weeks"])),
                    max(10, int(merged["duration_minutes"])),
                    str(merged["description"]),
                    _dumps(merged["curriculum"]),
                    str(merged["group_id"]),
                    1 if merged["is_shared"] else 0,
                    now,
                    course_id,
                ),
            )
        return self.get_course(course_id)

    def delete_course(self, course_id: str) -> bool:
        with self._lock, self.connect() as conn:
            cur = conn.execute("DELETE FROM lecture_courses WHERE id = ?", (course_id,))
            conn.execute("UPDATE lecture_plans SET course_id = '' WHERE course_id = ?", (course_id,))
            return cur.rowcount > 0

    # ── Lecture Plans ────────────────────────────────────────────────────────

    def _row_to_plan(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "course_id": row["course_id"],
            "week_no": int(row["week_no"] or 1),
            "doc_id": row["doc_id"],
            "doc_title": row["doc_title"],
            "title": row["title"],
            "subtitle": row["subtitle"],
            "prep_mode": row["prep_mode"],
            "audience_preset": row["audience_preset"],
            "duration_minutes": int(row["duration_minutes"] or 50),
            "page_start": int(row["page_start"] or 1),
            "page_end": int(row["page_end"] or 1),
            "chapter_title": row["chapter_title"],
            "author_intent_note": row["author_intent_note"],
            "core_summary_3lines": _loads_safe(row["core_summary_3lines_json"], []),
            "segments": _loads_safe(row["segments_json"], []),
            "anticipated_qa": _loads_safe(row["anticipated_qa_json"], []),
            "homework": _loads_safe(row["homework_json"], {}),
            "hymns": _loads_safe(row["hymns_json"], []),
            "worksheet": _loads_safe(row["worksheet_json"], {}),
            "infographic": _loads_safe(row["infographic_json"], {}),
            "kakao_cards": _loads_safe(row["kakao_cards_json"], {}),
            "group_id": row["group_id"],
            "is_shared": bool(row["is_shared"]),
            "owner_id": row["owner_id"],
            "owner_label": row["owner_label"],
            "version": int(row["version"] or 1),
            "ai_engine": row["ai_engine"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def create_plan(self, data: dict[str, Any]) -> dict[str, Any]:
        now = _now_iso()
        pid = f"lec_{uuid.uuid4().hex[:12]}"
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO lecture_plans (
                    id, course_id, week_no, doc_id, doc_title, title, subtitle,
                    prep_mode, audience_preset, duration_minutes, page_start, page_end,
                    chapter_title, author_intent_note, core_summary_3lines_json,
                    segments_json, anticipated_qa_json, homework_json, hymns_json,
                    worksheet_json, infographic_json, kakao_cards_json,
                    group_id, is_shared, owner_id, owner_label, version, ai_engine,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pid,
                    str(data.get("course_id") or ""),
                    max(1, int(data.get("week_no") or 1)),
                    str(data.get("doc_id") or ""),
                    str(data.get("doc_title") or ""),
                    str(data.get("title") or "새 강의안").strip(),
                    str(data.get("subtitle") or ""),
                    str(data.get("prep_mode") or "standard"),
                    str(data.get("audience_preset") or "discipleship"),
                    max(10, int(data.get("duration_minutes") or 50)),
                    max(1, int(data.get("page_start") or 1)),
                    max(1, int(data.get("page_end") or 1)),
                    str(data.get("chapter_title") or ""),
                    str(data.get("author_intent_note") or ""),
                    _dumps(data.get("core_summary_3lines") or []),
                    _dumps(data.get("segments") or []),
                    _dumps(data.get("anticipated_qa") or []),
                    _dumps(data.get("homework") or {}),
                    _dumps(data.get("hymns") or []),
                    _dumps(data.get("worksheet") or {}),
                    _dumps(data.get("infographic") or {}),
                    _dumps(data.get("kakao_cards") or {}),
                    str(data.get("group_id") or ""),
                    1 if data.get("is_shared") else 0,
                    str(data.get("owner_id") or ""),
                    str(data.get("owner_label") or "교역자"),
                    max(1, int(data.get("version") or 1)),
                    str(data.get("ai_engine") or "offline"),
                    now,
                    now,
                ),
            )
        plan = self.get_plan(pid)
        assert plan is not None
        return plan

    def get_plan(self, plan_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM lecture_plans WHERE id = ?", (plan_id,)).fetchone()
            return self._row_to_plan(row) if row else None

    def list_plans(
        self,
        owner_id: str = "",
        member_group_ids: list[str] | None = None,
        is_admin: bool = False,
        course_id: str | None = None,
        doc_id: str | None = None,
        scope: str = "all",  # all | mine | bank | group
        group_id: str = "",
    ) -> list[dict[str, Any]]:
        gset = set(member_group_ids or [])
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM lecture_plans ORDER BY updated_at DESC").fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            p = self._row_to_plan(r)
            if course_id and p["course_id"] != course_id:
                continue
            if doc_id and p["doc_id"] != doc_id:
                continue
            visible = (
                is_admin
                or p["is_shared"]
                or (owner_id and p["owner_id"] == owner_id)
                or (p["group_id"] and p["group_id"] in gset)
                or (not p["owner_id"] and not p["group_id"])
            )
            if not visible:
                continue
            if scope == "mine":
                if owner_id and p["owner_id"] and p["owner_id"] != owner_id:
                    continue
            elif scope == "bank":
                if not p["is_shared"] and not p["group_id"]:
                    continue
            elif scope == "group":
                if not group_id or p["group_id"] != group_id:
                    continue
            out.append(p)
        return out

    def update_plan(self, plan_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        existing = self.get_plan(plan_id)
        if not existing:
            return None
        now = _now_iso()
        merged = {**existing, **updates}
        next_version = int(existing.get("version") or 1) + (1 if updates.get("bump_version") else 0)
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                UPDATE lecture_plans SET
                    course_id = ?, week_no = ?, title = ?, subtitle = ?,
                    prep_mode = ?, audience_preset = ?, duration_minutes = ?,
                    page_start = ?, page_end = ?, chapter_title = ?,
                    author_intent_note = ?, core_summary_3lines_json = ?,
                    segments_json = ?, anticipated_qa_json = ?, homework_json = ?,
                    hymns_json = ?, worksheet_json = ?, infographic_json = ?,
                    kakao_cards_json = ?, group_id = ?, is_shared = ?,
                    version = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    str(merged["course_id"]),
                    max(1, int(merged["week_no"])),
                    str(merged["title"]),
                    str(merged["subtitle"]),
                    str(merged["prep_mode"]),
                    str(merged["audience_preset"]),
                    max(10, int(merged["duration_minutes"])),
                    max(1, int(merged["page_start"])),
                    max(1, int(merged["page_end"])),
                    str(merged["chapter_title"]),
                    str(merged["author_intent_note"]),
                    _dumps(merged["core_summary_3lines"]),
                    _dumps(merged["segments"]),
                    _dumps(merged["anticipated_qa"]),
                    _dumps(merged["homework"]),
                    _dumps(merged["hymns"]),
                    _dumps(merged["worksheet"]),
                    _dumps(merged["infographic"]),
                    _dumps(merged["kakao_cards"]),
                    str(merged["group_id"]),
                    1 if merged["is_shared"] else 0,
                    next_version,
                    now,
                    plan_id,
                ),
            )
        return self.get_plan(plan_id)

    def clone_plan(self, plan_id: str, owner_id: str, owner_label: str, group_id: str = "") -> dict[str, Any] | None:
        src = self.get_plan(plan_id)
        if not src:
            return None
        cloned = dict(src)
        cloned["title"] = f"{src['title']} (복제본)"
        cloned["owner_id"] = owner_id
        cloned["owner_label"] = owner_label
        cloned["group_id"] = group_id
        cloned["is_shared"] = False
        cloned["version"] = 1
        return self.create_plan(cloned)

    def delete_plan(self, plan_id: str) -> bool:
        with self._lock, self.connect() as conn:
            cur = conn.execute("DELETE FROM lecture_plans WHERE id = ?", (plan_id,))
            return cur.rowcount > 0

    # ── Custom Church Hymns ──────────────────────────────────────────────────

    def _row_to_hymn(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "kind": row["kind"],
            "number": row["number"],
            "title": row["title"],
            "artist": row["artist"],
            "themes": _loads_safe(row["themes_json"], []),
            "mood": row["mood"],
            "timing": row["timing"],
            "note": row["note"],
            "doc_id": row["doc_id"],
            "created_by": row["created_by"],
            "created_at": row["created_at"],
            "verified": True,
            "source": "교회 등록 애창곡",
        }

    def list_custom_hymns(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM custom_hymns ORDER BY created_at DESC").fetchall()
            return [self._row_to_hymn(r) for r in rows]

    def add_custom_hymn(self, data: dict[str, Any]) -> dict[str, Any]:
        now = _now_iso()
        hid = f"hym_{uuid.uuid4().hex[:10]}"
        themes = data.get("themes") or []
        if isinstance(themes, str):
            themes = [t.strip() for t in themes.replace(",", " ").split() if t.strip()]
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO custom_hymns (
                    id, kind, number, title, artist, themes_json, mood, timing, note, doc_id, created_by, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    hid,
                    str(data.get("kind") or "ccm"),
                    str(data.get("number") or "").strip(),
                    str(data.get("title") or "").strip(),
                    str(data.get("artist") or "").strip(),
                    _dumps(themes),
                    str(data.get("mood") or "경배·은혜"),
                    str(data.get("timing") or "여는 찬양"),
                    str(data.get("note") or ""),
                    str(data.get("doc_id") or ""),
                    str(data.get("created_by") or "교역자"),
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM custom_hymns WHERE id = ?", (hid,)).fetchone()
        assert row is not None
        return self._row_to_hymn(row)

    def delete_custom_hymn(self, hymn_id: str) -> bool:
        with self._lock, self.connect() as conn:
            cur = conn.execute("DELETE FROM custom_hymns WHERE id = ?", (hymn_id,))
            return cur.rowcount > 0
