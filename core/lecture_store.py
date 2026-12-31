from __future__ import annotations

import json
import logging
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

logger = logging.getLogger(__name__)

from core.config import get_data_dir, get_db_path
from core.db_pool import shared_pool


class PlanVersionConflictError(ValueError):
    """Raised when optimistic locking expected_version does not match stored lecture_plans.version."""
    def __init__(self, current_version: int, expected_version: int) -> None:
        self.current_version = int(current_version)
        self.expected_version = int(expected_version)
        super().__init__(
            f"다른 사용자가 먼저 강의안을 수정했습니다 (현재 v{self.current_version}, 요청 v{self.expected_version}). 새로고침 후 다시 저장하세요."
        )

BLOCK_TYPES: tuple[str, ...] = (
    "thesis",
    "quote",
    "scripture",
    "discussion",
    "illustration",
    "application",
    "private_note",
)

BLOCK_TYPE_LABELS: dict[str, str] = {
    "thesis": "핵심 논지",
    "quote": "원문 인용",
    "scripture": "성경 본문",
    "discussion": "질문 · 소그룹 나눔",
    "illustration": "예화 · 비유",
    "application": "적용 · 생활 과제",
    "private_note": "강사 전용 메모",
}

VALID_ORIGINS: tuple[str, ...] = (
    "book_quote",
    "ai_draft",
    "human_edited",
    "human_authored",
)

PLAN_STATUSES: tuple[str, ...] = (
    "unwritten",
    "draft",
    "confirmed",
    "completed",
)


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
    toc_source TEXT NOT NULL DEFAULT 'legacy',
    toc_locked INTEGER NOT NULL DEFAULT 0,
    page_offset INTEGER NOT NULL DEFAULT 0,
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
    bound_docs_json TEXT NOT NULL DEFAULT '[]',
    lecture_mode TEXT NOT NULL DEFAULT 'discipleship',
    start_date TEXT NOT NULL DEFAULT '',
    forked_from_id TEXT NOT NULL DEFAULT '',
    forked_from_author TEXT NOT NULL DEFAULT '',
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
    quality_report_json TEXT NOT NULL DEFAULT '{}',
    visual_assets_json TEXT NOT NULL DEFAULT '[]',
    schema_version INTEGER NOT NULL DEFAULT 2,
    lecture_mode TEXT NOT NULL DEFAULT 'expository',
    density TEXT NOT NULL DEFAULT 'pulpit_spoken',
    bound_docs_json TEXT NOT NULL DEFAULT '[]',
    blocks_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'draft',
    scheduled_date TEXT NOT NULL DEFAULT '',
    forked_from_id TEXT NOT NULL DEFAULT '',
    forked_from_author TEXT NOT NULL DEFAULT '',
    last_opened_at TEXT NOT NULL DEFAULT '',
    group_id TEXT NOT NULL DEFAULT '',
    is_shared INTEGER NOT NULL DEFAULT 0,
    owner_id TEXT NOT NULL DEFAULT '',
    owner_label TEXT NOT NULL DEFAULT '교역자',
    version INTEGER NOT NULL DEFAULT 1,
    ai_engine TEXT NOT NULL DEFAULT 'offline',
    drift_status TEXT NOT NULL DEFAULT 'verified',
    source_pub_id TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_lecture_plans_course ON lecture_plans(course_id, week_no);
CREATE INDEX IF NOT EXISTS idx_lecture_plans_group ON lecture_plans(group_id, is_shared, updated_at);

CREATE TABLE IF NOT EXISTS lecture_lectern_states (
    plan_id TEXT PRIMARY KEY,
    active_block_idx INTEGER NOT NULL DEFAULT 0,
    active_block_id TEXT NOT NULL DEFAULT '',
    black_screen INTEGER NOT NULL DEFAULT 0,
    pushed_citation_json TEXT NOT NULL DEFAULT 'null',
    updated_by TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS lecture_source_highlights (
    id TEXT PRIMARY KEY,
    plan_id TEXT NOT NULL,
    doc_id TEXT NOT NULL,
    page_no INTEGER NOT NULL DEFAULT 1,
    quote TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    color TEXT NOT NULL DEFAULT 'amber',
    owner_id TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_lecture_hl_plan_doc ON lecture_source_highlights(plan_id, doc_id, page_no);

CREATE TABLE IF NOT EXISTS lecture_snapshots (
    id TEXT PRIMARY KEY,
    plan_id TEXT NOT NULL,
    label TEXT NOT NULL DEFAULT '',
    trigger_kind TEXT NOT NULL DEFAULT 'manual',
    blocks_json TEXT NOT NULL DEFAULT '[]',
    meta_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_lecture_snapshots_plan ON lecture_snapshots(plan_id, created_at DESC);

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
    except Exception as exc:
        logger.debug("LectureStore JSON decode fallback: %s", exc)
        return default


def _dumps(val: Any) -> str:
    return json.dumps(val, ensure_ascii=False)


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, col_def: str) -> None:
    cols = {str(r[1]) for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_def}")


def _normalize_citations(raw_cites: Any) -> list[dict[str, Any]]:
    if not isinstance(raw_cites, list):
        return []
    out: list[dict[str, Any]] = []
    for c in raw_cites:
        if not isinstance(c, dict):
            continue
        page_raw = c.get("page")
        try:
            page_num = max(1, int(page_raw or 1))
        except Exception:
            page_num = 1
        out.append(
            {
                "doc_id": str(c.get("doc_id") or "").strip(),
                "book_title": str(c.get("book_title") or "").strip(),
                "page": page_num,
                "excerpt": str(c.get("excerpt") or "").strip(),
                "verified": bool(c.get("verified", False)),
            }
        )
    return out


def normalize_blocks(blocks: Any) -> list[dict[str, Any]]:
    """Normalize a list of Lecture Studio v2 blocks into canonical JSON shape."""
    if not isinstance(blocks, list):
        return []
    out: list[dict[str, Any]] = []
    for idx, b in enumerate(blocks):
        if not isinstance(b, dict):
            continue
        btype = str(b.get("type") or "thesis").strip()
        if btype not in BLOCK_TYPES:
            btype = "thesis"
        is_private = bool(b.get("private")) or btype == "private_note"
        if is_private:
            btype = "private_note"
        origin = str(b.get("origin") or "ai_draft").strip()
        if origin not in VALID_ORIGINS:
            origin = "ai_draft"
        try:
            mins = max(0, min(180, int(b.get("minutes") if b.get("minutes") is not None else 0)))
        except Exception:
            mins = 0
        locked_explicit = (
            bool(b.get("locked_by_human"))
            if "locked_by_human" in b
            else origin in ("human_edited", "human_authored")
        )
        item: dict[str, Any] = {
            "id": str(b.get("id") or f"blk_{uuid.uuid4().hex[:10]}"),
            "type": btype,
            "order": idx,
            "title": str(b.get("title") or "").strip(),
            "body": str(b.get("body") or ""),
            "quote": str(b.get("quote") or "").strip(),
            "minutes": mins,
            "citations": _normalize_citations(b.get("citations")),
            "origin": origin,
            "locked_by_human": locked_explicit,
            "private": is_private,
        }
        if b.get("image_asset_id"):
            item["image_asset_id"] = str(b["image_asset_id"]).strip()
        if b.get("image_url"):
            item["image_url"] = str(b["image_url"]).strip()
        if b.get("image_caption"):
            item["image_caption"] = str(b["image_caption"]).strip()[:200]
        out.append(item)
    return out


def strip_private_blocks(blocks: Any) -> list[dict[str, Any]]:
    """Always exclude instructor-only private blocks from audience-facing outputs & sharing."""
    normalized = normalize_blocks(blocks)
    filtered = [b for b in normalized if b.get("type") != "private_note" and not b.get("private")]
    for idx, b in enumerate(filtered):
        b["order"] = idx
    return filtered


def convert_v1_segments_to_blocks(plan: dict[str, Any]) -> list[dict[str, Any]]:
    """Lazy non-destructive upgrade from legacy v5.0 segments_json into editable v2 7-type blocks."""
    doc_id = str(plan.get("doc_id") or "")
    doc_title = str(plan.get("doc_title") or "")
    blocks: list[dict[str, Any]] = []

    intent = str(plan.get("author_intent_note") or "").strip()
    summary_lines = plan.get("core_summary_3lines") or []
    if intent or summary_lines:
        body_parts = []
        if summary_lines:
            body_parts.extend(f"• {str(s).strip()}" for s in summary_lines if str(s).strip())
        if intent:
            body_parts.append(intent)
        blocks.append(
            {
                "id": f"blk_v1_intro",
                "type": "thesis",
                "order": len(blocks),
                "title": "핵심 요약 및 저자의 의도",
                "body": "\n".join(body_parts),
                "quote": "",
                "minutes": 4,
                "citations": [{"doc_id": doc_id, "book_title": doc_title, "page": int(plan.get("page_start") or 1), "excerpt": "", "verified": False}] if doc_id else [],
                "origin": "ai_draft",
                "locked_by_human": False,
                "private": False,
            }
        )

    for idx, seg in enumerate(plan.get("segments") or [], start=1):
        if not isinstance(seg, dict):
            continue
        evs = seg.get("book_evidence") or []
        cites = []
        first_quote = ""
        for ev in evs:
            if isinstance(ev, dict) and ev.get("quote"):
                q = str(ev["quote"]).strip()
                if not first_quote:
                    first_quote = q
                cites.append(
                    {
                        "doc_id": doc_id,
                        "book_title": doc_title,
                        "page": int(ev.get("page") or plan.get("page_start") or 1),
                        "excerpt": q[:220],
                        "verified": False,
                    }
                )
        body_lines = []
        if seg.get("teaching_script"):
            body_lines.append(str(seg["teaching_script"]).strip())
        if seg.get("insight_aha"):
            body_lines.append(f"핵심 통찰: {str(seg['insight_aha']).strip()}")
        blocks.append(
            {
                "id": f"blk_v1_seg_{idx}",
                "type": "quote" if (first_quote and not body_lines) else "thesis",
                "order": len(blocks),
                "title": str(seg.get("title") or f"단락 {idx}"),
                "body": "\n\n".join(body_lines),
                "quote": first_quote,
                "minutes": max(0, int(seg.get("minutes") or 5)),
                "citations": cites,
                "origin": "ai_draft",
                "locked_by_human": False,
                "private": False,
            }
        )
        act = seg.get("activity")
        if isinstance(act, dict) and (act.get("title") or act.get("steps")):
            steps = [f"{si}. {str(st).strip()}" for si, st in enumerate(act.get("steps") or [], start=1) if str(st).strip()]
            tip = f"\n인도자 팁: {act['facilitator_tip']}" if act.get("facilitator_tip") else ""
            blocks.append(
                {
                    "id": f"blk_v1_act_{idx}",
                    "type": "discussion",
                    "order": len(blocks),
                    "title": str(act.get("title") or "소그룹 나눔"),
                    "body": ("\n".join(steps) + tip).strip(),
                    "quote": "",
                    "minutes": max(0, int(act.get("minutes") or 5)),
                    "citations": [],
                    "origin": "ai_draft",
                    "locked_by_human": False,
                    "private": False,
                }
            )

    hw = plan.get("homework")
    if isinstance(hw, dict) and (hw.get("daily_missions") or hw.get("memory_verse")):
        hw_lines = []
        if hw.get("memory_verse"):
            hw_lines.append(f"암송·묵상 구절: {hw['memory_verse']}")
        for m in hw.get("daily_missions") or []:
            if str(m).strip():
                hw_lines.append(f"☐ {str(m).strip()}")
        if hw.get("next_week_share_prompt"):
            hw_lines.append(f"다음 모임 나눔: {hw['next_week_share_prompt']}")
        blocks.append(
            {
                "id": "blk_v1_hw",
                "type": "application",
                "order": len(blocks),
                "title": str(hw.get("theme") or "한 주간 생활 적용"),
                "body": "\n".join(hw_lines),
                "quote": "",
                "minutes": 5,
                "citations": [],
                "origin": "ai_draft",
                "locked_by_human": False,
                "private": False,
            }
        )

    qa_list = plan.get("anticipated_qa") or []
    if isinstance(qa_list, list) and qa_list:
        qa_lines = []
        for qi, qa in enumerate(qa_list, start=1):
            if not isinstance(qa, dict) or not qa.get("question"):
                continue
            pg = f" (p.{qa['page_ref']})" if qa.get("page_ref") else ""
            qa_lines.append(f"Q{qi}. {str(qa['question']).strip()}{pg}\n→ {str(qa.get('answer') or '').strip()}")
        if qa_lines:
            blocks.append(
                {
                    "id": "blk_v1_qa",
                    "type": "discussion",
                    "order": len(blocks),
                    "title": "예상 질문 & 답변 가이드 (Q&A)",
                    "body": "\n\n".join(qa_lines),
                    "quote": "",
                    "minutes": 5,
                    "citations": [],
                    "origin": "ai_draft",
                    "locked_by_human": False,
                    "private": False,
                }
            )

    return normalize_blocks(blocks)


def merge_preserving_private_blocks(existing_blocks: Any, incoming_blocks: Any) -> list[dict[str, Any]]:
    """Preserve existing private_note blocks in their original relative positions when a non-owner edits public blocks."""
    existing = normalize_blocks(existing_blocks or [])
    incoming_public = strip_private_blocks(incoming_blocks or [])

    priv_entries: list[dict[str, Any]] = []
    for idx, b in enumerate(existing):
        if b.get("type") == "private_note" or b.get("private"):
            prev_pub_id = ""
            for j in range(idx - 1, -1, -1):
                if existing[j].get("type") != "private_note" and not existing[j].get("private"):
                    prev_pub_id = str(existing[j].get("id") or "")
                    break
            next_pub_id = ""
            for j in range(idx + 1, len(existing)):
                if existing[j].get("type") != "private_note" and not existing[j].get("private"):
                    next_pub_id = str(existing[j].get("id") or "")
                    break
            priv_entries.append(
                {
                    "block": dict(b),
                    "orig_idx": idx,
                    "prev_pub_id": prev_pub_id,
                    "next_pub_id": next_pub_id,
                }
            )

    if not priv_entries:
        return incoming_public

    merged: list[dict[str, Any]] = [dict(b) for b in incoming_public]
    # Insert in forward original order; anchor by prev_pub_id -> next_pub_id -> clamped orig_idx
    for entry in priv_entries:
        p_blk = entry["block"]
        prev_id = entry["prev_pub_id"]
        next_id = entry["next_pub_id"]
        insert_at: int | None = None
        if prev_id:
            for k, mb in enumerate(merged):
                if str(mb.get("id") or "") == prev_id:
                    insert_at = k + 1
                    # Keep consecutive private notes in order right after anchor
                    while insert_at < len(merged) and (
                        merged[insert_at].get("type") == "private_note" or merged[insert_at].get("private")
                    ):
                        insert_at += 1
                    break
        if insert_at is None and next_id:
            for k, mb in enumerate(merged):
                if str(mb.get("id") or "") == next_id:
                    insert_at = k
                    break
        if insert_at is None:
            insert_at = min(len(merged), int(entry["orig_idx"]))
        merged.insert(insert_at, p_blk)

    for idx, b in enumerate(merged):
        b["order"] = idx
    return merged


def sanitize_plan_for_viewer(
    plan: dict[str, Any],
    viewer_owner_id: str = "",
    is_admin: bool = False,
    force_strip_private: bool = False,
) -> dict[str, Any]:
    """Return a copy of plan with private_note blocks stripped for non-owners or forced export/share."""
    out = dict(plan)
    owner_id = str(plan.get("owner_id") or "")
    is_owner = (not owner_id) or (viewer_owner_id and viewer_owner_id == owner_id)
    blocks = normalize_blocks(plan.get("blocks") or [])
    if force_strip_private or (not is_owner and not is_admin):
        out["blocks"] = strip_private_blocks(blocks)
        out["private_notes_hidden"] = len(blocks) - len(out["blocks"])
    else:
        out["blocks"] = blocks
        out["private_notes_hidden"] = 0
    return out


class LectureStore:
    """SQLite persistence layer for Lecture Studio v2 (Blueprints, Series Courses, Block Plans, Snapshots)."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else get_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()

    def close_pooled_connections(self) -> None:
        shared_pool.close_all(self.db_path)

    def release_thread_conn(self) -> None:
        shared_pool.release_thread_conn(self.db_path)

    def get_conn(self) -> sqlite3.Connection:
        return shared_pool.get_conn(self.db_path)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        with shared_pool.connect(self.db_path) as conn:
            yield conn

    @contextmanager
    def write_tx(self) -> Iterator[sqlite3.Connection]:
        with shared_pool.write_tx(self.db_path) as conn:
            yield conn

    def _init_schema(self) -> None:
        with self.write_tx() as conn:
            conn.executescript(LECTURE_SCHEMA_SQL)
            # Non-destructive v2/v3 column migrations for existing databases
            _ensure_column(conn, "lecture_blueprints", "toc_source", "TEXT NOT NULL DEFAULT 'legacy'")
            _ensure_column(conn, "lecture_blueprints", "toc_locked", "INTEGER NOT NULL DEFAULT 0")
            _ensure_column(conn, "lecture_blueprints", "page_offset", "INTEGER NOT NULL DEFAULT 0")

            _ensure_column(conn, "lecture_courses", "bound_docs_json", "TEXT NOT NULL DEFAULT '[]'")
            _ensure_column(conn, "lecture_courses", "lecture_mode", "TEXT NOT NULL DEFAULT 'discipleship'")
            _ensure_column(conn, "lecture_courses", "start_date", "TEXT NOT NULL DEFAULT ''")
            _ensure_column(conn, "lecture_courses", "forked_from_id", "TEXT NOT NULL DEFAULT ''")
            _ensure_column(conn, "lecture_courses", "forked_from_author", "TEXT NOT NULL DEFAULT ''")

            _ensure_column(conn, "lecture_plans", "schema_version", "INTEGER NOT NULL DEFAULT 1")
            _ensure_column(conn, "lecture_plans", "lecture_mode", "TEXT NOT NULL DEFAULT 'expository'")
            _ensure_column(conn, "lecture_plans", "density", "TEXT NOT NULL DEFAULT 'pulpit_spoken'")
            _ensure_column(conn, "lecture_plans", "bound_docs_json", "TEXT NOT NULL DEFAULT '[]'")
            _ensure_column(conn, "lecture_plans", "blocks_json", "TEXT NOT NULL DEFAULT '[]'")
            _ensure_column(conn, "lecture_plans", "status", "TEXT NOT NULL DEFAULT 'draft'")
            _ensure_column(conn, "lecture_plans", "scheduled_date", "TEXT NOT NULL DEFAULT ''")
            _ensure_column(conn, "lecture_plans", "forked_from_id", "TEXT NOT NULL DEFAULT ''")
            _ensure_column(conn, "lecture_plans", "forked_from_author", "TEXT NOT NULL DEFAULT ''")
            _ensure_column(conn, "lecture_plans", "last_opened_at", "TEXT NOT NULL DEFAULT ''")
            _ensure_column(conn, "lecture_plans", "quality_report_json", "TEXT NOT NULL DEFAULT '{}'")
            _ensure_column(conn, "lecture_plans", "visual_assets_json", "TEXT NOT NULL DEFAULT '[]'")
            _ensure_column(conn, "lecture_plans", "drift_status", "TEXT NOT NULL DEFAULT 'verified'")
            _ensure_column(conn, "lecture_plans", "source_pub_id", "TEXT NOT NULL DEFAULT ''")

    # ── Book Blueprints ──────────────────────────────────────────────────────

    def _row_to_blueprint(self, row: sqlite3.Row) -> dict[str, Any]:
        keys = set(row.keys())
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
            "toc_source": str(row["toc_source"]) if "toc_source" in keys else "legacy",
            "toc_locked": bool(row["toc_locked"]) if "toc_locked" in keys else False,
            "page_offset": int(row["page_offset"] or 0) if "page_offset" in keys else 0,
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

        # Respect locked user TOC unless explicitly unlocked by caller
        toc_locked = bool(data.get("toc_locked")) if "toc_locked" in data else bool(existing and existing.get("toc_locked"))
        chapters_val = data.get("chapters") if data.get("chapters") is not None else ((existing or {}).get("chapters") or [])
        toc_source_val = str(data.get("toc_source") or ((existing or {}).get("toc_source") or "legacy"))
        page_offset_val = int(data.get("page_offset") if data.get("page_offset") is not None else ((existing or {}).get("page_offset") or 0))
        if existing and existing.get("toc_locked") and not data.get("force_overwrite_toc"):
            chapters_val = existing.get("chapters") or chapters_val
            toc_source_val = str(existing.get("toc_source") or "user_locked")
            page_offset_val = int(existing.get("page_offset") or 0)
            toc_locked = True

        with self.write_tx() as conn:
            conn.execute(
                """
                INSERT INTO lecture_blueprints (
                    id, doc_id, notebook_id, book_title, author_name, analysis_mode,
                    author_intent, core_thesis, target_readers,
                    common_misconceptions_json, narrative_arc_json, chapters_json,
                    scripture_index_json, key_quotes_json,
                    analyzed_pages, total_pages, status, ai_engine,
                    toc_source, toc_locked, page_offset, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    toc_source = excluded.toc_source,
                    toc_locked = excluded.toc_locked,
                    page_offset = excluded.page_offset,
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
                    _dumps(chapters_val),
                    _dumps(data.get("scripture_index") or []),
                    _dumps(data.get("key_quotes") or []),
                    int(data.get("analyzed_pages") or 0),
                    int(data.get("total_pages") or 0),
                    str(data.get("status") or "ready"),
                    str(data.get("ai_engine") or "offline"),
                    toc_source_val,
                    1 if toc_locked else 0,
                    page_offset_val,
                    created_at,
                    now,
                ),
            )
        res = self.get_blueprint_by_doc(doc_id)
        assert res is not None
        return res

    def update_blueprint_toc(
        self,
        doc_id: str,
        chapters: list[dict[str, Any]],
        page_offset: int = 0,
        lock: bool = True,
        toc_source: str = "user_locked",
    ) -> dict[str, Any] | None:
        existing = self.get_blueprint_by_doc(doc_id)
        if not existing:
            return None
        clean_chapters: list[dict[str, Any]] = []
        total_pages = max(1, int(existing.get("total_pages") or 1))
        for idx, ch in enumerate(chapters, start=1):
            if not isinstance(ch, dict):
                continue
            title = str(ch.get("title") or f"단원 {idx}").strip()
            p_s = max(1, min(total_pages, int(ch.get("page_start") or 1)))
            p_e = max(p_s, min(total_pages, int(ch.get("page_end") or p_s)))
            clean_chapters.append(
                {
                    **{k: v for k, v in ch.items() if k not in ("index", "title", "page_start", "page_end")},
                    "index": idx,
                    "title": title,
                    "page_start": p_s,
                    "page_end": p_e,
                    "part": str(ch.get("part") or "").strip(),
                }
            )
        now = _now_iso()
        with self.write_tx() as conn:
            conn.execute(
                """
                UPDATE lecture_blueprints
                SET chapters_json = ?, page_offset = ?, toc_locked = ?, toc_source = ?, updated_at = ?
                WHERE doc_id = ?
                """,
                (_dumps(clean_chapters), int(page_offset), 1 if lock else 0, toc_source, now, doc_id),
            )
        return self.get_blueprint_by_doc(doc_id)

    # ── Series Courses ───────────────────────────────────────────────────────

    def _row_to_course(self, row: sqlite3.Row) -> dict[str, Any]:
        keys = set(row.keys())
        bound_docs = _loads_safe(row["bound_docs_json"], []) if "bound_docs_json" in keys else []
        if not bound_docs and row["doc_id"]:
            bound_docs = [{"doc_id": row["doc_id"], "title": row["doc_title"]}]
        return {
            "id": row["id"],
            "title": row["title"],
            "doc_id": row["doc_id"],
            "doc_title": row["doc_title"],
            "course_type": row["course_type"],
            "audience_preset": row["audience_preset"],
            "lecture_mode": str(row["lecture_mode"]) if "lecture_mode" in keys else "discipleship",
            "total_weeks": int(row["total_weeks"] or 1),
            "duration_minutes": int(row["duration_minutes"] or 60),
            "description": row["description"],
            "curriculum": _loads_safe(row["curriculum_json"], []),
            "bound_docs": bound_docs,
            "start_date": str(row["start_date"]) if "start_date" in keys else "",
            "forked_from_id": str(row["forked_from_id"]) if "forked_from_id" in keys else "",
            "forked_from_author": str(row["forked_from_author"]) if "forked_from_author" in keys else "",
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
        bound_docs = data.get("bound_docs") or []
        if not bound_docs and data.get("doc_id"):
            bound_docs = [{"doc_id": str(data["doc_id"]), "title": str(data.get("doc_title") or "")}]
        with self.write_tx() as conn:
            conn.execute(
                """
                INSERT INTO lecture_courses (
                    id, title, doc_id, doc_title, course_type, audience_preset,
                    total_weeks, duration_minutes, description, curriculum_json,
                    bound_docs_json, lecture_mode, start_date, forked_from_id, forked_from_author,
                    group_id, is_shared, owner_id, owner_label, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    cid,
                    str(data.get("title") or "새 강의 과정").strip(),
                    str(data.get("doc_id") or (bound_docs[0]["doc_id"] if bound_docs else "")),
                    str(data.get("doc_title") or (bound_docs[0].get("title", "") if bound_docs else "")),
                    str(data.get("course_type") or "series"),
                    str(data.get("audience_preset") or "discipleship"),
                    max(1, int(data.get("total_weeks") or 8)),
                    max(10, int(data.get("duration_minutes") or 60)),
                    str(data.get("description") or ""),
                    _dumps(data.get("curriculum") or []),
                    _dumps(bound_docs),
                    str(data.get("lecture_mode") or "discipleship"),
                    str(data.get("start_date") or ""),
                    str(data.get("forked_from_id") or ""),
                    str(data.get("forked_from_author") or ""),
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
        curriculum = list(merged.get("curriculum") or [])
        total_weeks = max(1, int(updates.get("total_weeks") or len(curriculum) or merged["total_weeks"]))
        with self.write_tx() as conn:
            conn.execute(
                """
                UPDATE lecture_courses SET
                    title = ?, audience_preset = ?, lecture_mode = ?, total_weeks = ?,
                    duration_minutes = ?, description = ?, curriculum_json = ?,
                    bound_docs_json = ?, start_date = ?, group_id = ?, is_shared = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    str(merged["title"]),
                    str(merged["audience_preset"]),
                    str(merged.get("lecture_mode") or "discipleship"),
                    total_weeks,
                    max(10, int(merged["duration_minutes"])),
                    str(merged["description"]),
                    _dumps(curriculum),
                    _dumps(merged.get("bound_docs") or []),
                    str(merged.get("start_date") or ""),
                    str(merged["group_id"]),
                    1 if merged["is_shared"] else 0,
                    now,
                    course_id,
                ),
            )
            if "curriculum" in updates:
                valid_statuses = {"unwritten", "draft", "confirmed", "completed"}
                linked_ids: list[str] = []
                for wk in curriculum:
                    pid = str(wk.get("plan_id") or "").strip()
                    if not pid:
                        continue
                    linked_ids.append(pid)
                    wk_no = max(1, int(wk.get("week_no") or 1))
                    wk_date = str(wk.get("scheduled_date") or "")
                    wk_status = str(wk.get("status") or "")
                    if wk_status in valid_statuses:
                        conn.execute(
                            "UPDATE lecture_plans SET week_no = ?, scheduled_date = ?, status = ?, updated_at = ? WHERE id = ? AND course_id = ?",
                            (wk_no, wk_date, wk_status, now, pid, course_id),
                        )
                    else:
                        conn.execute(
                            "UPDATE lecture_plans SET week_no = ?, scheduled_date = ?, updated_at = ? WHERE id = ? AND course_id = ?",
                            (wk_no, wk_date, now, pid, course_id),
                        )
                if linked_ids:
                    placeholders = ",".join("?" for _ in linked_ids)
                    conn.execute(
                        f"UPDATE lecture_plans SET course_id = '', week_no = 0, updated_at = ? WHERE course_id = ? AND id NOT IN ({placeholders})",
                        (now, course_id, *linked_ids),
                    )
                else:
                    conn.execute(
                        "UPDATE lecture_plans SET course_id = '', week_no = 0, updated_at = ? WHERE course_id = ?",
                        (now, course_id),
                    )
        return self.get_course(course_id)

    def fork_course(self, course_id: str, owner_id: str, owner_label: str, group_id: str = "") -> dict[str, Any] | None:
        """Clone a shared course and all linked plans into the caller's workspace (private blocks stripped)."""
        src = self.get_course(course_id)
        if not src:
            return None
        new_course = self.create_course(
            {
                **src,
                "title": f"{src['title']} (복제본)",
                "owner_id": owner_id,
                "owner_label": owner_label,
                "group_id": group_id,
                "is_shared": False,
                "forked_from_id": src["id"],
                "forked_from_author": src.get("owner_label") or "교역자",
                "curriculum": [],
            }
        )
        new_curr: list[dict[str, Any]] = []
        for wk in src.get("curriculum") or []:
            wk_copy = dict(wk)
            old_pid = str(wk.get("plan_id") or "")
            if old_pid:
                forked_plan = self.fork_plan(old_pid, owner_id=owner_id, owner_label=owner_label, group_id=group_id, course_id=new_course["id"])
                wk_copy["plan_id"] = forked_plan["id"] if forked_plan else ""
            new_curr.append(wk_copy)
        return self.update_course(new_course["id"], {"curriculum": new_curr, "total_weeks": len(new_curr) or src["total_weeks"]})

    def delete_course(self, course_id: str) -> bool:
        with self.write_tx() as conn:
            cur = conn.execute("DELETE FROM lecture_courses WHERE id = ?", (course_id,))
            conn.execute("UPDATE lecture_plans SET course_id = '' WHERE course_id = ?", (course_id,))
            return cur.rowcount > 0

    # ── Lecture Plans ────────────────────────────────────────────────────────

    def _row_to_plan(self, row: sqlite3.Row) -> dict[str, Any]:
        keys = set(row.keys())
        segments = _loads_safe(row["segments_json"], [])
        raw_blocks = _loads_safe(row["blocks_json"], []) if "blocks_json" in keys else []
        bound_docs = _loads_safe(row["bound_docs_json"], []) if "bound_docs_json" in keys else []
        if not bound_docs and row["doc_id"]:
            bound_docs = [{"doc_id": row["doc_id"], "title": row["doc_title"]}]
        plan: dict[str, Any] = {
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
            "segments": segments,
            "anticipated_qa": _loads_safe(row["anticipated_qa_json"], []),
            "homework": _loads_safe(row["homework_json"], {}),
            "hymns": _loads_safe(row["hymns_json"], []),
            "worksheet": _loads_safe(row["worksheet_json"], {}),
            "infographic": _loads_safe(row["infographic_json"], {}),
            "kakao_cards": _loads_safe(row["kakao_cards_json"], {}),
            "quality_report": (
                (lambda qr: qr if isinstance(qr, dict) and isinstance(qr.get("overall_score"), (int, float)) else None)(
                    _loads_safe(row["quality_report_json"], {})
                )
                if "quality_report_json" in keys
                else None
            ),
            "visual_assets": _loads_safe(row["visual_assets_json"], []) if "visual_assets_json" in keys else [],
            "schema_version": int(row["schema_version"] or 1) if "schema_version" in keys else 1,
            "lecture_mode": str(row["lecture_mode"]) if "lecture_mode" in keys else "expository",
            "density": str(row["density"]) if "density" in keys else "pulpit_spoken",
            "bound_docs": bound_docs,
            "blocks": normalize_blocks(raw_blocks),
            "status": str(row["status"]) if "status" in keys else "draft",
            "scheduled_date": str(row["scheduled_date"]) if "scheduled_date" in keys else "",
            "forked_from_id": str(row["forked_from_id"]) if "forked_from_id" in keys else "",
            "forked_from_author": str(row["forked_from_author"]) if "forked_from_author" in keys else "",
            "last_opened_at": str(row["last_opened_at"]) if "last_opened_at" in keys else "",
            "group_id": row["group_id"],
            "is_shared": bool(row["is_shared"]),
            "owner_id": row["owner_id"],
            "owner_label": row["owner_label"],
            "version": int(row["version"] or 1),
            "ai_engine": row["ai_engine"],
            "drift_status": str(row["drift_status"] or "verified") if "drift_status" in keys else "verified",
            "source_pub_id": str(row["source_pub_id"] or "") if "source_pub_id" in keys else "",
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
        # Lazy v1 -> v2 block conversion (zero data loss for existing plans)
        if not plan["blocks"] and (segments or plan["author_intent_note"] or plan["core_summary_3lines"]):
            plan["blocks"] = convert_v1_segments_to_blocks(plan)
            plan["schema_version"] = 2
        return plan

    def create_plan(self, data: dict[str, Any]) -> dict[str, Any]:
        now = _now_iso()
        pid = f"lec_{uuid.uuid4().hex[:12]}"
        bound_docs = data.get("bound_docs") or []
        if not bound_docs and data.get("doc_id"):
            bound_docs = [{"doc_id": str(data["doc_id"]), "title": str(data.get("doc_title") or "")}]
        blocks = normalize_blocks(data.get("blocks") or [])
        drift_val = str(data.get("drift_status") or "verified")
        if drift_val not in ("verified", "shifted", "missing"):
            drift_val = "verified"
        with self.write_tx() as conn:
            conn.execute(
                """
                INSERT INTO lecture_plans (
                    id, course_id, week_no, doc_id, doc_title, title, subtitle,
                    prep_mode, audience_preset, duration_minutes, page_start, page_end,
                    chapter_title, author_intent_note, core_summary_3lines_json,
                    segments_json, anticipated_qa_json, homework_json, hymns_json,
                    worksheet_json, infographic_json, kakao_cards_json,
                    quality_report_json, visual_assets_json,
                    schema_version, lecture_mode, density, bound_docs_json, blocks_json,
                    status, scheduled_date, forked_from_id, forked_from_author, last_opened_at,
                    group_id, is_shared, owner_id, owner_label, version, ai_engine,
                    drift_status, source_pub_id, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pid,
                    str(data.get("course_id") or ""),
                    max(1, int(data.get("week_no") or 1)),
                    str(data.get("doc_id") or ""),
                    str(data.get("doc_title") or ""),
                    str(data.get("title") or "새 강의안").strip(),
                    str(data.get("subtitle") or ""),
                    str(data.get("prep_mode") or "fast_draft"),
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
                    _dumps(data.get("quality_report") or {}),
                    _dumps(data.get("visual_assets") or []),
                    2,
                    str(data.get("lecture_mode") or "expository"),
                    str(data.get("density") or "pulpit_spoken"),
                    _dumps(bound_docs),
                    _dumps(blocks),
                    str(data.get("status") or "draft"),
                    str(data.get("scheduled_date") or ""),
                    str(data.get("forked_from_id") or ""),
                    str(data.get("forked_from_author") or ""),
                    str(data.get("last_opened_at") or now),
                    str(data.get("group_id") or ""),
                    1 if data.get("is_shared") else 0,
                    str(data.get("owner_id") or ""),
                    str(data.get("owner_label") or "교역자"),
                    max(1, int(data.get("version") or 1)),
                    str(data.get("ai_engine") or "offline"),
                    drift_val,
                    str(data.get("source_pub_id") or ""),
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
            rows = conn.execute(
                "SELECT * FROM lecture_plans ORDER BY COALESCE(NULLIF(last_opened_at, ''), updated_at) DESC"
            ).fetchall()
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
            # Strip heavy inline base64 data URIs from list responses
            ig = p.get("infographic")
            if isinstance(ig, dict) and ig.get("illustration_data_uri"):
                ig_copy = dict(ig)
                ig_copy["has_illustration"] = True
                ig_copy.pop("illustration_data_uri", None)
                p["infographic"] = ig_copy
            out.append(p)
        return out

    def touch_plan_opened(self, plan_id: str) -> None:
        now = _now_iso()
        with self.write_tx() as conn:
            conn.execute("UPDATE lecture_plans SET last_opened_at = ? WHERE id = ?", (now, plan_id))

    def update_plan(
        self,
        plan_id: str,
        updates: dict[str, Any],
        expected_version: int | None = None,
    ) -> dict[str, Any] | None:
        now = _now_iso()
        with self.write_tx() as conn:
            row = conn.execute("SELECT * FROM lecture_plans WHERE id = ?", (plan_id,)).fetchone()
            if not row:
                return None
            existing = self._row_to_plan(row)
            cur_ver = int(existing.get("version") or 1)
            if expected_version is not None and cur_ver != int(expected_version):
                raise PlanVersionConflictError(cur_ver, int(expected_version))
            merged = {**existing, **updates}
            should_bump = bool(updates.get("bump_version")) or (expected_version is not None)
            next_version = cur_ver + (1 if should_bump else 0)
            blocks = normalize_blocks(merged.get("blocks") if "blocks" in updates else existing.get("blocks") or [])
            status_val = str(merged.get("status") or "draft")
            if status_val not in PLAN_STATUSES:
                status_val = "draft"
            drift_val = str(merged.get("drift_status") or existing.get("drift_status") or "verified")
            if drift_val not in ("verified", "shifted", "missing"):
                drift_val = "verified"
            conn.execute(
                """
                UPDATE lecture_plans SET
                    course_id = ?, week_no = ?, title = ?, subtitle = ?,
                    prep_mode = ?, audience_preset = ?, duration_minutes = ?,
                    page_start = ?, page_end = ?, chapter_title = ?,
                    author_intent_note = ?, core_summary_3lines_json = ?,
                    segments_json = ?, anticipated_qa_json = ?, homework_json = ?,
                    hymns_json = ?, worksheet_json = ?, infographic_json = ?,
                    kakao_cards_json = ?, quality_report_json = ?, visual_assets_json = ?,
                    schema_version = ?, lecture_mode = ?,
                    density = ?, bound_docs_json = ?, blocks_json = ?,
                    status = ?, scheduled_date = ?, last_opened_at = ?,
                    group_id = ?, is_shared = ?, version = ?,
                    drift_status = ?, source_pub_id = ?, updated_at = ?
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
                    _dumps(merged.get("quality_report") or {}),
                    _dumps(merged.get("visual_assets") or []),
                    2,
                    str(merged.get("lecture_mode") or "expository"),
                    str(merged.get("density") or "pulpit_spoken"),
                    _dumps(merged.get("bound_docs") or []),
                    _dumps(blocks),
                    status_val,
                    str(merged.get("scheduled_date") or ""),
                    str(merged.get("last_opened_at") or now),
                    str(merged["group_id"]),
                    1 if merged["is_shared"] else 0,
                    next_version,
                    drift_val,
                    str(merged.get("source_pub_id") or ""),
                    now,
                    plan_id,
                ),
            )
        return self.get_plan(plan_id)

    def fork_plan(
        self,
        plan_id: str,
        owner_id: str,
        owner_label: str,
        group_id: str = "",
        course_id: str | None = None,
    ) -> dict[str, Any] | None:
        """Safely fork a plan into the caller's workspace while ALWAYS stripping private_note blocks."""
        src = self.get_plan(plan_id)
        if not src:
            return None
        safe_blocks = strip_private_blocks(src.get("blocks") or [])
        forked = dict(src)
        forked["title"] = f"{src['title']} (복제본)"
        forked["blocks"] = safe_blocks
        forked["owner_id"] = owner_id
        forked["owner_label"] = owner_label
        forked["group_id"] = group_id
        forked["course_id"] = src["course_id"] if course_id is None else course_id
        forked["is_shared"] = False
        forked["status"] = "draft"
        forked["version"] = 1
        forked["forked_from_id"] = src["id"]
        forked["forked_from_author"] = src.get("owner_label") or "교역자"
        new_plan = self.create_plan(forked)

        # Copy physical visual assets and rewrite URLs to the new plan ID so forked images never 403/404
        try:
            import shutil
            from core.lecture_media import get_plan_assets_dir

            old_id = str(src["id"])
            new_id = str(new_plan["id"])
            old_prefix = f"/api/lecture/plans/{old_id}/assets/"
            new_prefix = f"/api/lecture/plans/{new_id}/assets/"
            src_assets_dir = get_plan_assets_dir(old_id)
            if src_assets_dir.exists() and any(src_assets_dir.iterdir()):
                dst_assets_dir = get_plan_assets_dir(new_id)
                dst_assets_dir.mkdir(parents=True, exist_ok=True)
                for f in src_assets_dir.iterdir():
                    if f.is_file():
                        shutil.copy2(str(f), str(dst_assets_dir / f.name))

            def _rewrite_url(val: Any) -> Any:
                return val.replace(old_prefix, new_prefix) if isinstance(val, str) and old_prefix in val else val

            new_assets = [
                {**a, "url": _rewrite_url(a.get("url"))} if isinstance(a, dict) else a
                for a in (new_plan.get("visual_assets") or [])
            ]
            new_blocks = [
                {**b, "image_url": _rewrite_url(b.get("image_url"))} if isinstance(b, dict) else b
                for b in (new_plan.get("blocks") or [])
            ]
            new_info = dict(new_plan.get("infographic") or {})
            if "illustration_url" in new_info:
                new_info["illustration_url"] = _rewrite_url(new_info.get("illustration_url"))
            refreshed = self.update_plan(
                new_id,
                {"visual_assets": new_assets, "blocks": new_blocks, "infographic": new_info},
            )
            if refreshed:
                return refreshed
        except Exception:
            pass
        return new_plan

    def clone_plan(self, plan_id: str, owner_id: str, owner_label: str, group_id: str = "") -> dict[str, Any] | None:
        return self.fork_plan(plan_id, owner_id=owner_id, owner_label=owner_label, group_id=group_id)

    def delete_plan(self, plan_id: str) -> bool:
        with self.write_tx() as conn:
            conn.execute("DELETE FROM lecture_snapshots WHERE plan_id = ?", (plan_id,))
            conn.execute("DELETE FROM lecture_lectern_states WHERE plan_id = ?", (plan_id,))
            cur = conn.execute("DELETE FROM lecture_plans WHERE id = ?", (plan_id,))
            return cur.rowcount > 0

    # ── Dual-Screen Lectern Broadcast State ──────────────────────────────────

    def get_lectern_state(self, plan_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM lecture_lectern_states WHERE plan_id = ?", (plan_id,)).fetchone()
        if not row:
            return {
                "plan_id": plan_id,
                "active_block_idx": 0,
                "active_block_id": "",
                "black_screen": False,
                "pushed_citation": None,
                "updated_by": "",
                "updated_at": "",
            }
        return {
            "plan_id": row["plan_id"],
            "active_block_idx": max(0, int(row["active_block_idx"] or 0)),
            "active_block_id": str(row["active_block_id"] or "") if "active_block_id" in row.keys() else "",
            "black_screen": bool(row["black_screen"]),
            "pushed_citation": _loads_safe(row["pushed_citation_json"], {}) if row["pushed_citation_json"] not in ("", "null", None) else None,
            "updated_by": str(row["updated_by"] or ""),
            "updated_at": str(row["updated_at"] or ""),
        }

    def set_lectern_state(
        self,
        plan_id: str,
        *,
        active_block_idx: int | None = None,
        active_block_id: str | None = None,
        black_screen: bool | None = None,
        pushed_citation: dict[str, Any] | None = None,
        clear_citation: bool = False,
        updated_by: str = "",
    ) -> dict[str, Any]:
        cur = self.get_lectern_state(plan_id)
        next_idx = max(0, int(active_block_idx)) if active_block_idx is not None else cur["active_block_idx"]
        next_bid = str(active_block_id or "").strip() if active_block_id is not None else str(cur.get("active_block_id") or "")
        next_black = bool(black_screen) if black_screen is not None else cur["black_screen"]
        if clear_citation:
            next_cite = None
        elif pushed_citation is not None:
            next_cite = pushed_citation
        else:
            next_cite = cur["pushed_citation"]
        now = _now_iso()
        with self.write_tx() as conn:
            _ensure_column(conn, "lecture_lectern_states", "active_block_id", "TEXT NOT NULL DEFAULT ''")
            conn.execute(
                """
                INSERT INTO lecture_lectern_states (
                    plan_id, active_block_idx, active_block_id, black_screen, pushed_citation_json, updated_by, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(plan_id) DO UPDATE SET
                    active_block_idx = excluded.active_block_idx,
                    active_block_id = excluded.active_block_id,
                    black_screen = excluded.black_screen,
                    pushed_citation_json = excluded.pushed_citation_json,
                    updated_by = excluded.updated_by,
                    updated_at = excluded.updated_at
                """,
                (
                    plan_id,
                    next_idx,
                    next_bid,
                    1 if next_black else 0,
                    json.dumps(next_cite, ensure_ascii=False) if next_cite is not None else "null",
                    str(updated_by or ""),
                    now,
                ),
            )
        return self.get_lectern_state(plan_id)

    # ── Version Snapshots ────────────────────────────────────────────────────

    def create_snapshot(
        self,
        plan_id: str,
        label: str = "",
        trigger_kind: str = "manual",
        blocks: list[dict[str, Any]] | None = None,
        meta: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        plan = self.get_plan(plan_id)
        if not plan:
            return None
        now = _now_iso()
        sid = f"snp_{uuid.uuid4().hex[:12]}"
        snap_blocks = normalize_blocks(blocks if blocks is not None else (plan.get("blocks") or []))
        snap_meta = meta if isinstance(meta, dict) else {"density": plan.get("density"), "title": plan.get("title")}
        lbl = (label or "").strip() or (
            "자동 백업" if trigger_kind != "manual" else f"스냅샷 ({datetime.now().strftime('%m/%d %H:%M')})"
        )
        with self.write_tx() as conn:
            conn.execute(
                """
                INSERT INTO lecture_snapshots (id, plan_id, label, trigger_kind, blocks_json, meta_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (sid, plan_id, lbl, str(trigger_kind or "manual"), _dumps(snap_blocks), _dumps(snap_meta), now),
            )
            # Keep last 40 snapshots per plan so DB stays compact
            conn.execute(
                """
                DELETE FROM lecture_snapshots
                WHERE plan_id = ? AND id NOT IN (
                    SELECT id FROM lecture_snapshots WHERE plan_id = ? ORDER BY created_at DESC LIMIT 40
                )
                """,
                (plan_id, plan_id),
            )
        return self.get_snapshot(sid)

    def get_snapshot(self, snap_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM lecture_snapshots WHERE id = ?", (snap_id,)).fetchone()
            if not row:
                return None
            return {
                "id": row["id"],
                "plan_id": row["plan_id"],
                "label": row["label"],
                "trigger_kind": row["trigger_kind"],
                "blocks": normalize_blocks(_loads_safe(row["blocks_json"], [])),
                "meta": _loads_safe(row["meta_json"], {}),
                "created_at": row["created_at"],
            }

    def list_snapshots(self, plan_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM lecture_snapshots WHERE plan_id = ? ORDER BY created_at DESC",
                (plan_id,),
            ).fetchall()
        return [
            {
                "id": r["id"],
                "plan_id": r["plan_id"],
                "label": r["label"],
                "trigger_kind": r["trigger_kind"],
                "blocks": normalize_blocks(_loads_safe(r["blocks_json"], [])),
                "meta": _loads_safe(r["meta_json"], {}),
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    def restore_snapshot(self, plan_id: str, snap_id: str) -> dict[str, Any] | None:
        snap = self.get_snapshot(snap_id)
        if not snap or snap["plan_id"] != plan_id:
            return None
        # Always save a safety snapshot before restoring
        self.create_snapshot(plan_id, label="복원 직전 자동 백업", trigger_kind="pre_restore")
        meta = snap.get("meta") if isinstance(snap.get("meta"), dict) else {}
        updates: dict[str, Any] = {"blocks": snap["blocks"], "bump_version": True}
        if meta.get("title"):
            updates["title"] = str(meta["title"])
        if meta.get("density"):
            updates["density"] = str(meta["density"])
        try:
            from core.lecture_studio import derive_aux_from_blocks
            plan_cur = self.get_plan(plan_id) or {}
            updates.update(derive_aux_from_blocks({**plan_cur, **updates}))
        except Exception:
            pass
        return self.update_plan(plan_id, updates)

    # ── Custom Church Hymns (legacy DB compatibility only; no UI) ────────────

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
        with self.write_tx() as conn:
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
        with self.write_tx() as conn:
            cur = conn.execute("DELETE FROM custom_hymns WHERE id = ?", (hymn_id,))
            return cur.rowcount > 0

    # ---- LV.15: Logos Source Highlights & Margin Notes ----
    def list_source_highlights(
        self,
        plan_id: str,
        doc_id: str = "",
        page_no: int | None = None,
    ) -> list[dict[str, Any]]:
        clauses = ["plan_id = ?"]
        params: list[Any] = [plan_id]
        if doc_id:
            clauses.append("doc_id = ?")
            params.append(doc_id)
        if page_no is not None:
            clauses.append("page_no = ?")
            params.append(int(page_no))
        with self.connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM lecture_source_highlights WHERE {' AND '.join(clauses)} ORDER BY page_no ASC, created_at ASC",
                params,
            ).fetchall()
        return [dict(r) for r in rows]

    def create_source_highlight(
        self,
        plan_id: str,
        doc_id: str,
        page_no: int,
        quote: str,
        note: str = "",
        color: str = "amber",
        owner_id: str = "",
    ) -> dict[str, Any]:
        safe_color = color if color in ("amber", "sky", "emerald", "rose", "violet") else "amber"
        hid = f"hl_{uuid.uuid4().hex[:10]}"
        now = _now_iso()
        with self.write_tx() as conn:
            conn.execute(
                """
                INSERT INTO lecture_source_highlights (id, plan_id, doc_id, page_no, quote, note, color, owner_id, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (hid, plan_id, doc_id, max(1, int(page_no)), quote.strip()[:1200], note.strip()[:600], safe_color, owner_id, now),
            )
            row = conn.execute("SELECT * FROM lecture_source_highlights WHERE id = ?", (hid,)).fetchone()
        assert row is not None
        return dict(row)

    def delete_source_highlight(self, plan_id: str, highlight_id: str) -> bool:
        with self.write_tx() as conn:
            cur = conn.execute(
                "DELETE FROM lecture_source_highlights WHERE id = ? AND plan_id = ?",
                (highlight_id, plan_id),
            )
            return cur.rowcount > 0
