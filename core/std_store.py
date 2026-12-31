from __future__ import annotations

import json
import re
import shutil
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from core.config import get_data_dir, get_db_path, resolve_stored_path
from core.db_pool import shared_pool


class DuplicateDeviceVoteError(ValueError):
    """Raised when the same physical device tries to vote twice using different identities/sessions."""



def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def get_std_dir() -> Path:
    p = get_data_dir() / "standardization"
    p.mkdir(parents=True, exist_ok=True)
    return p


def get_std_uploads_dir(board_id: str) -> Path:
    p = get_std_dir() / "uploads" / board_id
    p.mkdir(parents=True, exist_ok=True)
    return p


def get_std_publications_dir(board_id: str) -> Path:
    p = get_std_dir() / "publications" / board_id
    p.mkdir(parents=True, exist_ok=True)
    return p


STD_SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS std_boards (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT '일반 행정',
    work_type TEXT NOT NULL DEFAULT '규정·서식 표준화',
    description TEXT NOT NULL DEFAULT '',
    guidelines TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'collecting',
    deadline TEXT NOT NULL DEFAULT '',
    vote_visibility TEXT NOT NULL DEFAULT 'named',
    submission_anonymous INTEGER NOT NULL DEFAULT 0,
    allow_vote_change INTEGER NOT NULL DEFAULT 1,
    auto_route_enabled INTEGER NOT NULL DEFAULT 0,
    group_id TEXT NOT NULL DEFAULT '',
    created_by TEXT NOT NULL DEFAULT '관리자',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS std_submissions (
    id TEXT PRIMARY KEY,
    board_id TEXT NOT NULL,
    title TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    author_label TEXT NOT NULL DEFAULT '교역자',
    owner_id TEXT NOT NULL DEFAULT '',
    is_anonymous INTEGER NOT NULL DEFAULT 0,
    file_name TEXT NOT NULL DEFAULT '',
    file_type TEXT NOT NULL DEFAULT '',
    stored_path TEXT NOT NULL DEFAULT '',
    extracted_text TEXT NOT NULL DEFAULT '',
    char_len INTEGER NOT NULL DEFAULT 0,
    ai_summary TEXT NOT NULL DEFAULT '',
    ai_tags_json TEXT NOT NULL DEFAULT '[]',
    ai_cluster_key TEXT NOT NULL DEFAULT '',
    source_origin TEXT NOT NULL DEFAULT 'direct',
    origin_submission_id TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (board_id) REFERENCES std_boards(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS std_cross_memory (
    id TEXT PRIMARY KEY,
    submission_id TEXT NOT NULL,
    source_board_id TEXT NOT NULL,
    target_board_id TEXT NOT NULL DEFAULT '',
    suggested_category TEXT NOT NULL DEFAULT '',
    action_type TEXT NOT NULL DEFAULT 'copy',
    confidence INTEGER NOT NULL DEFAULT 75,
    reason TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    applied_submission_id TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (submission_id) REFERENCES std_submissions(id) ON DELETE CASCADE,
    FOREIGN KEY (source_board_id) REFERENCES std_boards(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS std_proposals (
    id TEXT PRIMARY KEY,
    board_id TEXT NOT NULL,
    cluster_title TEXT NOT NULL,
    category_tag TEXT NOT NULL DEFAULT '공통 규격',
    summary TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open',
    winning_option_id TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (board_id) REFERENCES std_boards(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS std_proposal_options (
    id TEXT PRIMARY KEY,
    proposal_id TEXT NOT NULL,
    label TEXT NOT NULL DEFAULT 'A안',
    title TEXT NOT NULL,
    content_md TEXT NOT NULL DEFAULT '',
    source_submission_ids_json TEXT NOT NULL DEFAULT '[]',
    is_ai_improved INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (proposal_id) REFERENCES std_proposals(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS std_votes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    proposal_id TEXT NOT NULL,
    option_id TEXT NOT NULL,
    voter_id TEXT NOT NULL,
    voter_label TEXT NOT NULL DEFAULT '교역자',
    comment TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (proposal_id, voter_id),
    FOREIGN KEY (proposal_id) REFERENCES std_proposals(id) ON DELETE CASCADE,
    FOREIGN KEY (option_id) REFERENCES std_proposal_options(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS std_comments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    board_id TEXT NOT NULL,
    proposal_id TEXT NOT NULL DEFAULT '',
    submission_id TEXT NOT NULL DEFAULT '',
    author_label TEXT NOT NULL DEFAULT '교역자',
    owner_id TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'improvement',
    created_at TEXT NOT NULL,
    FOREIGN KEY (board_id) REFERENCES std_boards(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS std_publications (
    id TEXT PRIMARY KEY,
    board_id TEXT NOT NULL,
    version_label TEXT NOT NULL DEFAULT 'v1.0',
    title TEXT NOT NULL,
    pdf_path TEXT NOT NULL DEFAULT '',
    docx_path TEXT NOT NULL DEFAULT '',
    html_snapshot TEXT NOT NULL DEFAULT '',
    committee_report_json TEXT NOT NULL DEFAULT '{}',
    law_audit_json TEXT NOT NULL DEFAULT '[]',
    published_doc_id TEXT NOT NULL DEFAULT '',
    effective_date TEXT NOT NULL DEFAULT '',
    superseded_by_pub_id TEXT NOT NULL DEFAULT '',
    meeting_id TEXT NOT NULL DEFAULT '',
    seal_sha256 TEXT NOT NULL DEFAULT '',
    prev_seal_sha256 TEXT NOT NULL DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 1,
    created_by TEXT NOT NULL DEFAULT '관리자',
    created_at TEXT NOT NULL,
    FOREIGN KEY (board_id) REFERENCES std_boards(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS std_jobs (
    id TEXT PRIMARY KEY,
    board_id TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'bulk_upload',
    status TEXT NOT NULL DEFAULT 'running',
    total_count INTEGER NOT NULL DEFAULT 0,
    done_count INTEGER NOT NULL DEFAULT 0,
    error_count INTEGER NOT NULL DEFAULT 0,
    meta_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS std_job_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL,
    file_name TEXT NOT NULL,
    temp_path TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    error_msg TEXT NOT NULL DEFAULT '',
    submission_id TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (job_id) REFERENCES std_jobs(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_std_sub_board ON std_submissions(board_id, status);
CREATE INDEX IF NOT EXISTS idx_std_sub_board_owner ON std_submissions(board_id, owner_id);
CREATE INDEX IF NOT EXISTS idx_std_sub_path ON std_submissions(stored_path);
CREATE INDEX IF NOT EXISTS idx_std_mem_status ON std_cross_memory(status, target_board_id);
CREATE INDEX IF NOT EXISTS idx_std_mem_source ON std_cross_memory(source_board_id, status);
CREATE INDEX IF NOT EXISTS idx_std_prop_board ON std_proposals(board_id);
CREATE INDEX IF NOT EXISTS idx_std_opt_proposal ON std_proposal_options(proposal_id);
CREATE INDEX IF NOT EXISTS idx_std_votes_proposal ON std_votes(proposal_id);
CREATE INDEX IF NOT EXISTS idx_std_comments_board ON std_comments(board_id);
CREATE INDEX IF NOT EXISTS idx_std_pub_board ON std_publications(board_id);
CREATE INDEX IF NOT EXISTS idx_std_jobs_board ON std_jobs(board_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_std_job_items_job ON std_job_items(job_id, status);
"""


class StandardizationStore:
    def __init__(self, db_path: Path | None = None):
        self.db_path = Path(db_path) if db_path else get_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self.write_tx() as conn:
            conn.executescript(STD_SCHEMA_SQL)
            bcols = {r["name"] for r in conn.execute("PRAGMA table_info(std_boards)").fetchall()}
            if "group_id" not in bcols:
                conn.execute("ALTER TABLE std_boards ADD COLUMN group_id TEXT NOT NULL DEFAULT ''")
            if "quorum_target" not in bcols:
                conn.execute("ALTER TABLE std_boards ADD COLUMN quorum_target INTEGER NOT NULL DEFAULT 0")
            scols = {r["name"] for r in conn.execute("PRAGMA table_info(std_submissions)").fetchall()}
            if "file_hash" not in scols:
                conn.execute("ALTER TABLE std_submissions ADD COLUMN file_hash TEXT NOT NULL DEFAULT ''")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_std_sub_hash ON std_submissions(board_id, file_hash)")
            if "file_size" not in scols:
                conn.execute("ALTER TABLE std_submissions ADD COLUMN file_size INTEGER NOT NULL DEFAULT 0")
            if "meta_json" not in scols:
                conn.execute("ALTER TABLE std_submissions ADD COLUMN meta_json TEXT NOT NULL DEFAULT '{}'")

            mcols = {r["name"] for r in conn.execute("PRAGMA table_info(std_cross_memory)").fetchall()}
            if "applied_submission_ids_json" not in mcols:
                conn.execute("ALTER TABLE std_cross_memory ADD COLUMN applied_submission_ids_json TEXT NOT NULL DEFAULT '[]'")

            ocols = {r["name"] for r in conn.execute("PRAGMA table_info(std_proposal_options)").fetchall()}
            if "text_version" not in ocols:
                conn.execute("ALTER TABLE std_proposal_options ADD COLUMN text_version INTEGER NOT NULL DEFAULT 1")

            vcols = {r["name"] for r in conn.execute("PRAGMA table_info(std_votes)").fetchall()}
            if "option_version" not in vcols:
                conn.execute("ALTER TABLE std_votes ADD COLUMN option_version INTEGER NOT NULL DEFAULT 1")
            if "is_stale" not in vcols:
                conn.execute("ALTER TABLE std_votes ADD COLUMN is_stale INTEGER NOT NULL DEFAULT 0")
            if "device_id" not in vcols:
                conn.execute("ALTER TABLE std_votes ADD COLUMN device_id TEXT NOT NULL DEFAULT ''")
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_std_votes_prop_device "
                "ON std_votes(proposal_id, device_id) WHERE device_id != ''"
            )

            pcols = {r["name"] for r in conn.execute("PRAGMA table_info(std_publications)").fetchall()}
            for col_name, col_ddl in (
                ("hwpx_path", "TEXT NOT NULL DEFAULT ''"),
                ("manuscript_json", "TEXT NOT NULL DEFAULT '{}'"),
                ("diff_report_json", "TEXT NOT NULL DEFAULT '{}'"),
                ("forms_registered", "INTEGER NOT NULL DEFAULT 0"),
                ("effective_date", "TEXT NOT NULL DEFAULT ''"),
                ("superseded_by_pub_id", "TEXT NOT NULL DEFAULT ''"),
                ("meeting_id", "TEXT NOT NULL DEFAULT ''"),
                ("seal_sha256", "TEXT NOT NULL DEFAULT ''"),
                ("prev_seal_sha256", "TEXT NOT NULL DEFAULT ''"),
                ("is_active", "INTEGER NOT NULL DEFAULT 1"),
            ):
                if col_name not in pcols:
                    conn.execute(f"ALTER TABLE std_publications ADD COLUMN {col_name} {col_ddl}")

            self._has_grp = bool(
                conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='collab_groups'").fetchone()
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS std_upload_sessions (
                    id TEXT PRIMARY KEY,
                    board_id TEXT NOT NULL,
                    created_by TEXT NOT NULL DEFAULT '',
                    use_ai INTEGER NOT NULL DEFAULT 0,
                    skip_duplicates INTEGER NOT NULL DEFAULT 1,
                    total_expected INTEGER NOT NULL DEFAULT 0,
                    chunks_received INTEGER NOT NULL DEFAULT 0,
                    staged_files_json TEXT NOT NULL DEFAULT '[]',
                    skipped_items_json TEXT NOT NULL DEFAULT '[]',
                    status TEXT NOT NULL DEFAULT 'open',
                    job_id TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS std_submissions_fts USING fts5(
                    submission_id UNINDEXED,
                    board_id UNINDEXED,
                    title,
                    file_name,
                    notes,
                    ai_summary,
                    ai_cluster_key,
                    extracted_text,
                    tokenize='unicode61'
                )
                """
            )
            fts_cnt = conn.execute("SELECT COUNT(*) FROM std_submissions_fts").fetchone()[0]
            sub_cnt = conn.execute("SELECT COUNT(*) FROM std_submissions").fetchone()[0]
            if fts_cnt == 0 and sub_cnt > 0:
                conn.execute(
                    """
                    INSERT INTO std_submissions_fts(
                        submission_id, board_id, title, file_name, notes,
                        ai_summary, ai_cluster_key, extracted_text
                    )
                    SELECT id, board_id, title, file_name, notes,
                           ai_summary, ai_cluster_key, SUBSTR(extracted_text, 1, 16000)
                    FROM std_submissions
                    """
                )

    @staticmethod
    def _sync_submission_fts(conn: sqlite3.Connection, sub_id: str) -> None:
        conn.execute("DELETE FROM std_submissions_fts WHERE submission_id = ?", (sub_id,))
        row = conn.execute(
            """
            SELECT id, board_id, title, file_name, notes, ai_summary, ai_cluster_key, extracted_text
            FROM std_submissions WHERE id = ?
            """,
            (sub_id,),
        ).fetchone()
        if row:
            conn.execute(
                """
                INSERT INTO std_submissions_fts(
                    submission_id, board_id, title, file_name, notes,
                    ai_summary, ai_cluster_key, extracted_text
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    row["id"],
                    row["board_id"],
                    row["title"] or "",
                    row["file_name"] or "",
                    row["notes"] or "",
                    row["ai_summary"] or "",
                    row["ai_cluster_key"] or "",
                    (row["extracted_text"] or "")[:16000],
                ),
            )

    @staticmethod
    def _delete_submission_fts(conn: sqlite3.Connection, sub_id: str) -> None:
        conn.execute("DELETE FROM std_submissions_fts WHERE submission_id = ?", (sub_id,))

    def close_pooled_connections(self) -> None:
        shared_pool.close_all(self.db_path)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        with shared_pool.connect(self.db_path) as conn:
            yield conn

    @contextmanager
    def write_tx(self) -> Iterator[sqlite3.Connection]:
        with shared_pool.write_tx(self.db_path) as conn:
            yield conn

    # ---- Boards ----
    def create_board(
        self,
        title: str,
        category: str = "일반 행정",
        work_type: str = "규정·서식 표준화",
        description: str = "",
        guidelines: str = "",
        deadline: str = "",
        vote_visibility: str = "named",
        submission_anonymous: bool = False,
        allow_vote_change: bool = True,
        auto_route_enabled: bool = False,
        group_id: str = "",
        quorum_target: int = 0,
        created_by: str = "관리자",
    ) -> dict[str, Any]:
        bid = "brd_" + uuid.uuid4().hex[:10]
        ts = _now_iso()
        vis = vote_visibility if vote_visibility in ("named", "anonymous") else "named"
        with self.write_tx() as conn:
            conn.execute(
                """
                INSERT INTO std_boards(
                    id, title, category, work_type, description, guidelines, status, deadline,
                    vote_visibility, submission_anonymous, allow_vote_change, auto_route_enabled,
                    group_id, quorum_target, created_by, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'collecting', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    bid,
                    title.strip()[:120],
                    category.strip()[:60] or "일반 행정",
                    work_type.strip()[:60] or "규정·서식 표준화",
                    description.strip()[:2000],
                    guidelines.strip()[:3000],
                    deadline.strip()[:40],
                    vis,
                    int(bool(submission_anonymous)),
                    int(bool(allow_vote_change)),
                    int(bool(auto_route_enabled)),
                    (group_id or "").strip()[:48],
                    max(0, min(500, int(quorum_target or 0))),
                    created_by[:60],
                    ts,
                    ts,
                ),
            )
        return self.get_board(bid)  # type: ignore[return-value]

    def list_boards(
        self,
        allowed_group_ids: set[str] | None = None,
        is_admin: bool = True,
    ) -> list[dict[str, Any]]:
        with self.connect() as conn:
            grp_col = (
                "COALESCE((SELECT g.name FROM collab_groups g WHERE g.id = b.group_id), '') AS group_name,"
                if self._has_grp
                else "'' AS group_name,"
            )
            rows = conn.execute(
                f"""
                SELECT b.*,
                       {grp_col}
                       (SELECT COUNT(*) FROM std_submissions s WHERE s.board_id = b.id AND s.status = 'active') AS submission_count,
                       (SELECT COUNT(*) FROM std_proposals p WHERE p.board_id = b.id) AS proposal_count,
                       (SELECT COUNT(*) FROM std_publications pub WHERE pub.board_id = b.id) AS publication_count,
                       (SELECT COUNT(*) FROM std_cross_memory m
                        WHERE m.status = 'pending' AND (m.target_board_id = b.id OR m.source_board_id = b.id)) AS pending_memory_count
                FROM std_boards b
                ORDER BY b.updated_at DESC
                """
            ).fetchall()
            out = [dict(r) for r in rows]
            if not is_admin:
                allowed = allowed_group_ids or set()
                out = [b for b in out if not b.get("group_id") or b.get("group_id") in allowed]
            return out

    def get_board(self, board_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            grp_col = (
                "COALESCE((SELECT g.name FROM collab_groups g WHERE g.id = b.group_id), '') AS group_name,"
                if self._has_grp
                else "'' AS group_name,"
            )
            row = conn.execute(
                f"""
                SELECT b.*,
                       {grp_col}
                       (SELECT COUNT(*) FROM std_submissions s WHERE s.board_id = b.id AND s.status = 'active') AS submission_count,
                       (SELECT COUNT(*) FROM std_proposals p WHERE p.board_id = b.id) AS proposal_count,
                       (SELECT COUNT(*) FROM std_publications pub WHERE pub.board_id = b.id) AS publication_count,
                       (SELECT COUNT(*) FROM std_cross_memory m
                        WHERE m.status = 'pending' AND (m.target_board_id = b.id OR m.source_board_id = b.id)) AS pending_memory_count
                FROM std_boards b
                WHERE b.id = ?
                """,
                (board_id,),
            ).fetchone()
            return dict(row) if row else None

    def update_board(self, board_id: str, **fields: Any) -> dict[str, Any] | None:
        cur = self.get_board(board_id)
        if not cur:
            return None
        allowed = {
            "title",
            "category",
            "work_type",
            "description",
            "guidelines",
            "status",
            "deadline",
            "vote_visibility",
            "submission_anonymous",
            "allow_vote_change",
            "auto_route_enabled",
            "group_id",
            "quorum_target",
        }
        sets: list[str] = []
        vals: list[Any] = []
        for k, v in fields.items():
            if k not in allowed or v is None:
                continue
            if k in ("submission_anonymous", "allow_vote_change", "auto_route_enabled"):
                v = int(bool(v))
            elif k == "quorum_target":
                v = max(0, min(500, int(v)))
            elif k == "status" and v not in ("collecting", "voting", "published"):
                continue
            elif k == "vote_visibility" and v not in ("named", "anonymous"):
                continue
            sets.append(f"{k} = ?")
            vals.append(v)
        if not sets:
            return cur
        sets.append("updated_at = ?")
        vals.append(_now_iso())
        vals.append(board_id)
        with self.write_tx() as conn:
            conn.execute(f"UPDATE std_boards SET {', '.join(sets)} WHERE id = ?", vals)
        return self.get_board(board_id)

    def delete_board(self, board_id: str) -> bool:
        with self.write_tx() as conn:
            conn.execute("DELETE FROM std_submissions_fts WHERE board_id = ?", (board_id,))
            cur = conn.execute("DELETE FROM std_boards WHERE id = ?", (board_id,))
            deleted = cur.rowcount > 0
        if deleted:
            for folder in (get_std_dir() / "uploads" / board_id, get_std_dir() / "publications" / board_id):
                if folder.exists():
                    shutil.rmtree(folder, ignore_errors=True)
        return deleted

    # ---- Submissions ----
    def create_submission(
        self,
        board_id: str,
        title: str,
        notes: str = "",
        author_label: str = "교역자",
        owner_id: str = "",
        is_anonymous: bool = False,
        file_name: str = "",
        file_type: str = "",
        stored_path: str = "",
        extracted_text: str = "",
        ai_summary: str = "",
        ai_tags: list[str] | None = None,
        ai_cluster_key: str = "",
        source_origin: str = "direct",
        origin_submission_id: str = "",
        file_hash: str = "",
        file_size: int = 0,
        meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        sid = "sub_" + uuid.uuid4().hex[:10]
        ts = _now_iso()
        with self.write_tx() as conn:
            conn.execute(
                """
                INSERT INTO std_submissions(
                    id, board_id, title, notes, author_label, owner_id, is_anonymous,
                    file_name, file_type, stored_path, extracted_text, char_len,
                    ai_summary, ai_tags_json, ai_cluster_key, source_origin, origin_submission_id,
                    file_hash, file_size, meta_json,
                    status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)
                """,
                (
                    sid,
                    board_id,
                    title.strip()[:160],
                    notes.strip()[:5000],
                    author_label[:60],
                    owner_id[:60],
                    int(bool(is_anonymous)),
                    file_name[:200],
                    file_type[:20],
                    stored_path,
                    extracted_text,
                    len(extracted_text),
                    ai_summary[:1000],
                    json.dumps(ai_tags or [], ensure_ascii=False),
                    ai_cluster_key[:80],
                    source_origin[:20],
                    origin_submission_id[:40],
                    (file_hash or "")[:64],
                    max(0, int(file_size or 0)),
                    json.dumps(meta or {}, ensure_ascii=False),
                    ts,
                    ts,
                ),
            )
            conn.execute("UPDATE std_boards SET updated_at = ? WHERE id = ?", (ts, board_id))
            self._sync_submission_fts(conn, sid)
        return self.get_submission(sid)  # type: ignore[return-value]

    def _row_to_submission(self, row: sqlite3.Row, mask_author: bool = False) -> dict[str, Any]:
        d = dict(row)
        d["ai_tags"] = json.loads(d.pop("ai_tags_json", "[]") or "[]")
        d["meta"] = json.loads(d.pop("meta_json", "{}") or "{}")
        if "extracted_text_len" not in d:
            d["extracted_text_len"] = int(d.get("char_len") or len(d.get("extracted_text") or ""))
        if d.get("stored_path"):
            d["stored_path"] = resolve_stored_path(d["stored_path"])
        if mask_author and d.get("is_anonymous"):
            d["author_label"] = "익명 교역자"
        return d

    def get_existing_file_hashes(self, board_id: str) -> dict[str, dict[str, str]]:
        """Fetch active file_hash -> {id, title, file_name} map in 1 query for O(1) bulk duplicate detection."""
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT id, title, file_name, file_hash
                FROM std_submissions
                WHERE board_id = ? AND status = 'active' AND file_hash != ''
                ORDER BY created_at ASC
                """,
                (board_id,),
            ).fetchall()
            out: dict[str, dict[str, str]] = {}
            for r in rows:
                fh = str(r["file_hash"] or "").strip()
                if fh and fh not in out:
                    out[fh] = {"id": str(r["id"]), "title": str(r["title"]), "file_name": str(r["file_name"])}
            return out

    def find_duplicate_submission(self, board_id: str, file_hash: str) -> dict[str, Any] | None:
        if not file_hash:
            return None
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM std_submissions WHERE board_id = ? AND status = 'active' AND file_hash = ? ORDER BY created_at DESC LIMIT 1",
                (board_id, file_hash),
            ).fetchone()
            return self._row_to_submission(row) if row else None

    def update_submission(
        self,
        sub_id: str,
        title: str | None = None,
        notes: str | None = None,
        ai_cluster_key: str | None = None,
    ) -> dict[str, Any] | None:
        cur = self.get_submission(sub_id)
        if not cur:
            return None
        sets: list[str] = []
        vals: list[Any] = []
        if title is not None and title.strip():
            sets.append("title = ?")
            vals.append(title.strip()[:160])
        if notes is not None:
            sets.append("notes = ?")
            vals.append(notes.strip()[:5000])
        if ai_cluster_key is not None:
            sets.append("ai_cluster_key = ?")
            vals.append(ai_cluster_key.strip()[:80])
        if not sets:
            return cur
        sets.append("updated_at = ?")
        vals.append(_now_iso())
        vals.append(sub_id)
        with self.write_tx() as conn:
            conn.execute(f"UPDATE std_submissions SET {', '.join(sets)} WHERE id = ?", vals)
            self._sync_submission_fts(conn, sub_id)
        return self.get_submission(sub_id)

    def get_submission(self, sub_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM std_submissions WHERE id = ?", (sub_id,)).fetchone()
            return self._row_to_submission(row) if row else None

    def list_submissions(
        self,
        board_id: str,
        include_archived: bool = False,
        mask_anonymous: bool = False,
        lean: bool = False,
    ) -> list[dict[str, Any]]:
        cols = (
            """
            id, board_id, title, notes, author_label, owner_id, is_anonymous,
            file_name, file_type, stored_path,
            SUBSTR(extracted_text, 1, 600) AS extracted_text,
            LENGTH(extracted_text) AS extracted_text_len,
            char_len, ai_summary, ai_tags_json, ai_cluster_key,
            source_origin, origin_submission_id, file_hash, file_size, meta_json,
            status, created_at, updated_at
            """
            if lean
            else "*"
        )
        with self.connect() as conn:
            if include_archived:
                rows = conn.execute(
                    f"SELECT {cols} FROM std_submissions WHERE board_id = ? ORDER BY created_at DESC",
                    (board_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    f"SELECT {cols} FROM std_submissions WHERE board_id = ? AND status = 'active' ORDER BY created_at DESC",
                    (board_id,),
                ).fetchall()
            return [self._row_to_submission(r, mask_author=mask_anonymous) for r in rows]

    def bulk_delete_submissions(self, board_id: str, sub_ids: list[str]) -> int:
        clean_ids = list(dict.fromkeys(str(x).strip() for x in (sub_ids or []) if str(x).strip()))
        if not clean_ids:
            return 0
        paths_to_remove: list[str] = []
        deleted = 0
        with self.write_tx() as conn:
            ph = ",".join("?" for _ in clean_ids)
            rows = conn.execute(
                f"SELECT id, stored_path FROM std_submissions WHERE board_id = ? AND id IN ({ph})",
                [board_id, *clean_ids],
            ).fetchall()
            candidate_paths = {str(r["stored_path"] or "").strip() for r in rows if str(r["stored_path"] or "").strip()}
            cur = conn.execute(
                f"DELETE FROM std_submissions WHERE board_id = ? AND id IN ({ph})",
                [board_id, *clean_ids],
            )
            deleted = cur.rowcount
            conn.execute(
                f"DELETE FROM std_submissions_fts WHERE submission_id IN ({ph})",
                clean_ids,
            )
            for sp in candidate_paths:
                still_ref = conn.execute(
                    "SELECT 1 FROM std_submissions WHERE stored_path = ? LIMIT 1",
                    (sp,),
                ).fetchone()
                if not still_ref:
                    paths_to_remove.append(resolve_stored_path(sp))
        for resolved in paths_to_remove:
            try:
                p = Path(resolved)
                if p.exists() and p.is_file():
                    p.unlink(missing_ok=True)
            except OSError:
                pass
        return deleted

    def update_submission_ai(
        self,
        sub_id: str,
        ai_summary: str,
        ai_tags: list[str],
        ai_cluster_key: str,
    ) -> None:
        with self.write_tx() as conn:
            conn.execute(
                """
                UPDATE std_submissions
                SET ai_summary = ?, ai_tags_json = ?, ai_cluster_key = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    ai_summary[:1000],
                    json.dumps(ai_tags[:12], ensure_ascii=False),
                    ai_cluster_key[:80],
                    _now_iso(),
                    sub_id,
                ),
            )
            self._sync_submission_fts(conn, sub_id)

    def move_submission_board(self, sub_id: str, target_board_id: str, origin_tag: str = "moved") -> dict[str, Any] | None:
        ts = _now_iso()
        with self.write_tx() as conn:
            conn.execute(
                "UPDATE std_submissions SET board_id = ?, source_origin = ?, updated_at = ? WHERE id = ?",
                (target_board_id, origin_tag, ts, sub_id),
            )
            conn.execute("UPDATE std_boards SET updated_at = ? WHERE id = ?", (ts, target_board_id))
            self._sync_submission_fts(conn, sub_id)
        return self.get_submission(sub_id)

    def set_submission_status(self, sub_id: str, status: str) -> None:
        with self.write_tx() as conn:
            conn.execute(
                "UPDATE std_submissions SET status = ?, updated_at = ? WHERE id = ?",
                (status, _now_iso(), sub_id),
            )

    def delete_submission(self, sub_id: str) -> bool:
        stored_to_remove = ""
        with self.write_tx() as conn:
            row = conn.execute("SELECT stored_path FROM std_submissions WHERE id = ?", (sub_id,)).fetchone()
            cur = conn.execute("DELETE FROM std_submissions WHERE id = ?", (sub_id,))
            deleted = cur.rowcount > 0
            if deleted:
                self._delete_submission_fts(conn, sub_id)
            if deleted and row and row["stored_path"]:
                still_ref = conn.execute(
                    "SELECT 1 FROM std_submissions WHERE stored_path = ? LIMIT 1",
                    (row["stored_path"],),
                ).fetchone()
                if not still_ref:
                    stored_to_remove = resolve_stored_path(row["stored_path"])
        if stored_to_remove:
            try:
                p = Path(stored_to_remove)
                if p.exists() and p.is_file():
                    p.unlink(missing_ok=True)
            except OSError:
                pass
        return deleted

    # ---- Cross-Board Memory (AI Persistent Suggestions & Undo Log) ----
    def create_cross_memory(
        self,
        submission_id: str,
        source_board_id: str,
        target_board_id: str = "",
        suggested_category: str = "",
        action_type: str = "copy",
        confidence: int = 75,
        reason: str = "",
        status: str = "pending",
        applied_submission_id: str = "",
        applied_submission_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        mid = "mem_" + uuid.uuid4().hex[:10]
        ts = _now_iso()
        act = action_type if action_type in ("move", "copy", "merge", "deferred") else "copy"
        ids_list = list(applied_submission_ids or ([applied_submission_id] if applied_submission_id else []))
        with self.write_tx() as conn:
            conn.execute(
                """
                INSERT INTO std_cross_memory(
                    id, submission_id, source_board_id, target_board_id, suggested_category,
                    action_type, confidence, reason, status, applied_submission_id,
                    applied_submission_ids_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    mid,
                    submission_id,
                    source_board_id,
                    target_board_id,
                    suggested_category[:80],
                    act,
                    max(0, min(100, int(confidence))),
                    reason[:600],
                    status,
                    applied_submission_id,
                    json.dumps(ids_list, ensure_ascii=False),
                    ts,
                    ts,
                ),
            )
        return self.get_cross_memory(mid)  # type: ignore[return-value]

    @staticmethod
    def _row_to_memory(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        raw_ids = d.pop("applied_submission_ids_json", "[]")
        try:
            parsed_ids = json.loads(raw_ids or "[]")
            if not isinstance(parsed_ids, list):
                parsed_ids = []
        except Exception:
            parsed_ids = []
        if d.get("applied_submission_id") and d["applied_submission_id"] not in parsed_ids:
            parsed_ids.append(d["applied_submission_id"])
        d["applied_submission_ids"] = [str(x) for x in parsed_ids if str(x).strip()]
        return d

    def get_cross_memory(self, mem_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT m.*,
                       s.title AS submission_title,
                       s.file_name AS submission_file_name,
                       s.ai_summary AS submission_summary,
                       sb.title AS source_board_title,
                       sb.category AS source_board_category,
                       COALESCE(tb.title, '') AS target_board_title
                FROM std_cross_memory m
                JOIN std_submissions s ON s.id = m.submission_id
                JOIN std_boards sb ON sb.id = m.source_board_id
                LEFT JOIN std_boards tb ON tb.id = m.target_board_id
                WHERE m.id = ?
                """,
                (mem_id,),
            ).fetchone()
            return self._row_to_memory(row) if row else None

    def list_cross_memories(
        self,
        board_id: str = "",
        status: str = "",
        visible_board_ids: set[str] | None = None,
    ) -> list[dict[str, Any]]:
        if visible_board_ids is not None and not visible_board_ids:
            return []
        sql = """
            SELECT m.*,
                   s.title AS submission_title,
                   s.file_name AS submission_file_name,
                   s.ai_summary AS submission_summary,
                   sb.title AS source_board_title,
                   sb.category AS source_board_category,
                   sb.group_id AS source_board_group_id,
                   COALESCE(tb.title, '') AS target_board_title
            FROM std_cross_memory m
            JOIN std_submissions s ON s.id = m.submission_id
            JOIN std_boards sb ON sb.id = m.source_board_id
            LEFT JOIN std_boards tb ON tb.id = m.target_board_id
            WHERE 1=1
        """
        params: list[Any] = []
        if board_id:
            sql += " AND (m.source_board_id = ? OR m.target_board_id = ?)"
            params.extend([board_id, board_id])
        if status:
            sql += " AND m.status = ?"
            params.append(status)
        if visible_board_ids is not None:
            ph = ",".join("?" for _ in visible_board_ids)
            ids_list = sorted(visible_board_ids)
            sql += f" AND m.source_board_id IN ({ph}) AND (m.target_board_id = '' OR m.target_board_id IN ({ph}))"
            params.extend(ids_list)
            params.extend(ids_list)
        sql += " ORDER BY CASE WHEN m.status = 'pending' THEN 0 ELSE 1 END, m.confidence DESC, m.updated_at DESC"
        with self.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [self._row_to_memory(r) for r in rows]

    def update_cross_memory(
        self,
        mem_id: str,
        status: str | None = None,
        target_board_id: str | None = None,
        action_type: str | None = None,
        applied_submission_id: str | None = None,
        applied_submission_ids: list[str] | None = None,
    ) -> dict[str, Any] | None:
        cur = self.get_cross_memory(mem_id)
        if not cur:
            return None
        next_ids = (
            list(applied_submission_ids)
            if applied_submission_ids is not None
            else (
                [applied_submission_id]
                if applied_submission_id
                else ([] if applied_submission_id == "" else cur.get("applied_submission_ids", []))
            )
        )
        with self.write_tx() as conn:
            conn.execute(
                """
                UPDATE std_cross_memory
                SET status = ?, target_board_id = ?, action_type = ?, applied_submission_id = ?,
                    applied_submission_ids_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    status if status is not None else cur["status"],
                    target_board_id if target_board_id is not None else cur["target_board_id"],
                    action_type if action_type is not None else cur["action_type"],
                    applied_submission_id if applied_submission_id is not None else cur["applied_submission_id"],
                    json.dumps(next_ids, ensure_ascii=False),
                    _now_iso(),
                    mem_id,
                ),
            )
        return self.get_cross_memory(mem_id)

    def clear_pending_cross_memories_for_submission(self, submission_id: str) -> int:
        """Remove stale pending cross-board suggestions before reanalyzing a submission."""
        with self.write_tx() as conn:
            cur = conn.execute(
                "DELETE FROM std_cross_memory WHERE submission_id = ? AND status = 'pending'",
                (submission_id,),
            )
            return cur.rowcount

    # ---- Voting Proposals, Options, Votes, Comments ----
    def create_proposal(
        self,
        board_id: str,
        cluster_title: str,
        category_tag: str = "공통 규격",
        summary: str = "",
        options: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        pid = "prp_" + uuid.uuid4().hex[:10]
        ts = _now_iso()
        with self.write_tx() as conn:
            conn.execute(
                """
                INSERT INTO std_proposals(id, board_id, cluster_title, category_tag, summary, status, winning_option_id, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 'open', '', ?, ?)
                """,
                (pid, board_id, cluster_title.strip()[:140], category_tag.strip()[:60], summary.strip()[:1200], ts, ts),
            )
            for idx, opt in enumerate(options or []):
                oid = "opt_" + uuid.uuid4().hex[:10]
                default_lbl = f"{chr(65 + idx)}안" if idx < 6 else f"안 {idx + 1}"
                conn.execute(
                    """
                    INSERT INTO std_proposal_options(
                        id, proposal_id, label, title, content_md, source_submission_ids_json, is_ai_improved, text_version, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)
                    """,
                    (
                        oid,
                        pid,
                        str(opt.get("label") or default_lbl)[:30],
                        str(opt.get("title") or "후보안")[:160],
                        str(opt.get("content_md") or "")[:8000],
                        json.dumps(opt.get("source_submission_ids") or [], ensure_ascii=False),
                        int(bool(opt.get("is_ai_improved"))),
                        ts,
                    ),
                )
        return self.get_proposal(pid)  # type: ignore[return-value]

    def get_proposal(self, proposal_id: str, viewer_voter_id: str = "", anonymous_votes: bool = False) -> dict[str, Any] | None:
        with self.connect() as conn:
            p_row = conn.execute("SELECT * FROM std_proposals WHERE id = ?", (proposal_id,)).fetchone()
            if not p_row:
                return None
            p = dict(p_row)
            opt_rows = conn.execute(
                "SELECT * FROM std_proposal_options WHERE proposal_id = ? ORDER BY is_ai_improved ASC, created_at ASC",
                (proposal_id,),
            ).fetchall()
            vote_rows = conn.execute(
                "SELECT * FROM std_votes WHERE proposal_id = ? ORDER BY updated_at DESC",
                (proposal_id,),
            ).fetchall()

            votes_by_opt: dict[str, list[dict[str, Any]]] = {}
            my_vote_option_id = ""
            my_vote_is_stale = False
            stale_vote_count = 0
            active_total = 0
            for vr in vote_rows:
                vd = dict(vr)
                is_stale = bool(int(vd.get("is_stale") or 0))
                if vd["voter_id"] == viewer_voter_id:
                    if is_stale:
                        my_vote_is_stale = True
                    else:
                        my_vote_option_id = vd["option_id"]
                if is_stale:
                    stale_vote_count += 1
                    continue
                active_total += 1
                votes_by_opt.setdefault(vd["option_id"], []).append(
                    {
                        "voter_label": "익명" if anonymous_votes else vd["voter_label"],
                        "comment": vd["comment"],
                        "updated_at": vd["updated_at"],
                        "option_version": int(vd.get("option_version") or 1),
                        "is_stale": False,
                    }
                )

            options_out = []
            for orow in opt_rows:
                od = dict(orow)
                od["source_submission_ids"] = json.loads(od.pop("source_submission_ids_json", "[]") or "[]")
                od["text_version"] = int(od.get("text_version") or 1)
                vlist = votes_by_opt.get(od["id"], [])
                od["vote_count"] = len(vlist)
                od["vote_pct"] = round((len(vlist) / active_total) * 100) if active_total > 0 else 0
                od["voters"] = vlist
                options_out.append(od)

            p["options"] = options_out
            p["total_votes"] = active_total
            p["stale_vote_count"] = stale_vote_count
            p["my_vote_option_id"] = my_vote_option_id
            p["my_vote_is_stale"] = my_vote_is_stale
            return p

    def list_proposals(self, board_id: str, viewer_voter_id: str = "", anonymous_votes: bool = False) -> list[dict[str, Any]]:
        """Batch-fetch proposals, options, and votes in 3 constant queries (eliminates 1+3N N+1)."""
        with self.connect() as conn:
            p_rows = conn.execute(
                "SELECT * FROM std_proposals WHERE board_id = ? ORDER BY created_at ASC",
                (board_id,),
            ).fetchall()
            if not p_rows:
                return []
            pids = [str(r["id"]) for r in p_rows]
            ph = ",".join("?" for _ in pids)
            o_rows = conn.execute(
                f"SELECT * FROM std_proposal_options WHERE proposal_id IN ({ph}) ORDER BY created_at ASC",
                pids,
            ).fetchall()
            v_rows = conn.execute(
                f"SELECT * FROM std_votes WHERE proposal_id IN ({ph}) ORDER BY updated_at DESC",
                pids,
            ).fetchall()

        opts_by_pid: dict[str, list[dict[str, Any]]] = {}
        for r in o_rows:
            d = dict(r)
            d["source_submission_ids"] = json.loads(d.pop("source_submission_ids_json", "[]") or "[]")
            d["text_version"] = int(d.get("text_version") or 1)
            d["vote_count"] = 0
            d["voters"] = []
            opts_by_pid.setdefault(str(d["proposal_id"]), []).append(d)

        votes_by_pid: dict[str, list[dict[str, Any]]] = {}
        for r in v_rows:
            vd = dict(r)
            votes_by_pid.setdefault(str(vd["proposal_id"]), []).append(vd)

        out: list[dict[str, Any]] = []
        for pr in p_rows:
            p = dict(pr)
            pid = str(p["id"])
            opts = opts_by_pid.get(pid, [])
            opt_map = {str(o["id"]): o for o in opts}
            total_votes = 0
            stale_vote_count = 0
            my_vote_option_id = ""
            my_vote_is_stale = False
            for v in votes_by_pid.get(pid, []):
                oid = str(v["option_id"])
                if oid not in opt_map:
                    continue
                is_stale = bool(int(v.get("is_stale") or 0))
                if viewer_voter_id and v["voter_id"] == viewer_voter_id:
                    if is_stale:
                        my_vote_is_stale = True
                    else:
                        my_vote_option_id = oid
                if is_stale:
                    stale_vote_count += 1
                    continue
                total_votes += 1
                opt_map[oid]["vote_count"] += 1
                opt_map[oid]["voters"].append(
                    {
                        "voter_label": "익명" if anonymous_votes else v["voter_label"],
                        "comment": v["comment"],
                        "updated_at": v["updated_at"],
                        "option_version": int(v.get("option_version") or 1),
                        "is_stale": False,
                    }
                )
            for o in opts:
                o["vote_pct"] = round((o["vote_count"] / total_votes) * 100) if total_votes > 0 else 0
            p["options"] = opts
            p["total_votes"] = total_votes
            p["stale_vote_count"] = stale_vote_count
            p["my_vote_option_id"] = my_vote_option_id
            p["my_vote_is_stale"] = my_vote_is_stale
            out.append(p)
        return out

    def count_unique_board_voters(self, board_id: str) -> int:
        """Count distinct non-stale voters across proposals belonging to board_id."""
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT COUNT(DISTINCT v.voter_id)
                FROM std_votes v
                JOIN std_proposals p ON p.id = v.proposal_id
                WHERE p.board_id = ? AND COALESCE(v.is_stale, 0) = 0
                """,
                (board_id,),
            ).fetchone()
            return int(row[0]) if row else 0

    def cast_vote(
        self,
        proposal_id: str,
        option_id: str,
        voter_id: str,
        voter_label: str,
        comment: str = "",
        allow_change: bool = True,
        anonymous_votes: bool = False,
        device_id: str = "",
    ) -> dict[str, Any]:
        ts = _now_iso()
        clean_comment = comment.strip()[:500]
        clean_voter_id = voter_id[:60]
        clean_voter_label = voter_label[:60]
        clean_device_id = (device_id or "").strip()[:80]
        with self.write_tx() as conn:
            opt_row = conn.execute(
                "SELECT id, COALESCE(text_version, 1) AS text_version FROM std_proposal_options WHERE id = ? AND proposal_id = ?",
                (option_id, proposal_id),
            ).fetchone()
            if not opt_row:
                raise ValueError("해당 안건에 속하지 않는 투표 후보안입니다.")
            opt_ver = int(opt_row["text_version"] or 1)

            if clean_device_id:
                dev_row = conn.execute(
                    "SELECT voter_id FROM std_votes WHERE proposal_id = ? AND device_id = ?",
                    (proposal_id, clean_device_id),
                ).fetchone()
                if dev_row and str(dev_row["voter_id"]) != clean_voter_id:
                    raise DuplicateDeviceVoteError(
                        "동일한 기기에서는 1인 1표만 투표할 수 있습니다. 다른 세션이나 이름으로 중복 투표할 수 없습니다."
                    )

            if not allow_change:
                existing = conn.execute(
                    "SELECT id, COALESCE(is_stale, 0) AS is_stale FROM std_votes WHERE proposal_id = ? AND voter_id = ?",
                    (proposal_id, clean_voter_id),
                ).fetchone()
                if existing and not int(existing["is_stale"] or 0):
                    raise ValueError("이 게시글은 1회 확정 투표 정책이 적용되어 투표를 변경할 수 없습니다.")

            try:
                conn.execute(
                    """
                    INSERT INTO std_votes(
                        proposal_id, option_id, voter_id, voter_label, comment,
                        option_version, is_stale, device_id, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
                    ON CONFLICT(proposal_id, voter_id) DO UPDATE SET
                        option_id = excluded.option_id,
                        voter_label = excluded.voter_label,
                        comment = CASE WHEN excluded.comment != '' THEN excluded.comment ELSE std_votes.comment END,
                        option_version = excluded.option_version,
                        is_stale = 0,
                        device_id = CASE WHEN excluded.device_id != '' THEN excluded.device_id ELSE std_votes.device_id END,
                        updated_at = excluded.updated_at
                    """,
                    (proposal_id, option_id, clean_voter_id, clean_voter_label, clean_comment, opt_ver, clean_device_id, ts, ts),
                )
            except sqlite3.IntegrityError as exc:
                raise DuplicateDeviceVoteError(
                    "동일한 기기에서는 1인 1표만 투표할 수 있습니다."
                ) from exc
        return self.get_proposal(proposal_id, viewer_voter_id=clean_voter_id, anonymous_votes=anonymous_votes)  # type: ignore[return-value]

    def update_proposal(self, proposal_id: str, status: str | None = None, winning_option_id: str | None = None) -> dict[str, Any] | None:
        cur = self.get_proposal(proposal_id)
        if not cur:
            return None
        new_status = status if status in ("open", "closed", "adopted") else cur["status"]
        new_win = winning_option_id if winning_option_id is not None else cur["winning_option_id"]
        with self.write_tx() as conn:
            if winning_option_id:
                opt_row = conn.execute(
                    "SELECT id FROM std_proposal_options WHERE id = ? AND proposal_id = ?",
                    (winning_option_id, proposal_id),
                ).fetchone()
                if not opt_row:
                    raise ValueError("해당 안건에 속하지 않는 채택 후보안입니다.")
            conn.execute(
                "UPDATE std_proposals SET status = ?, winning_option_id = ?, updated_at = ? WHERE id = ?",
                (new_status, new_win, _now_iso(), proposal_id),
            )
        return self.get_proposal(proposal_id)

    def delete_proposal(self, proposal_id: str) -> bool:
        with self.write_tx() as conn:
            cur = conn.execute("DELETE FROM std_proposals WHERE id = ?", (proposal_id,))
            return cur.rowcount > 0

    def get_proposal_option(self, option_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM std_proposal_options WHERE id = ?", (option_id,)).fetchone()
            if not row:
                return None
            d = dict(row)
            d["source_submission_ids"] = json.loads(d.pop("source_submission_ids_json", "[]") or "[]")
            d["text_version"] = int(d.get("text_version") or 1)
            return d

    def add_proposal_option(
        self,
        proposal_id: str,
        label: str,
        title: str,
        content_md: str,
        source_submission_ids: list[str] | None = None,
        is_ai_improved: bool = False,
    ) -> dict[str, Any]:
        oid = "opt_" + uuid.uuid4().hex[:10]
        ts = _now_iso()
        with self.write_tx() as conn:
            conn.execute(
                """
                INSERT INTO std_proposal_options(
                    id, proposal_id, label, title, content_md, source_submission_ids_json, is_ai_improved, text_version, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (
                    oid,
                    proposal_id,
                    label[:30],
                    title[:160],
                    content_md[:8000],
                    json.dumps(source_submission_ids or [], ensure_ascii=False),
                    int(bool(is_ai_improved)),
                    ts,
                ),
            )
            conn.execute("UPDATE std_proposals SET updated_at = ? WHERE id = ?", (ts, proposal_id))
        return self.get_proposal_option(oid)  # type: ignore[return-value]

    def update_proposal_option(
        self,
        option_id: str,
        title: str | None = None,
        content_md: str | None = None,
        label: str | None = None,
    ) -> dict[str, Any] | None:
        cur = self.get_proposal_option(option_id)
        if not cur:
            return None
        new_title = title.strip()[:160] if (title is not None and title.strip()) else cur["title"]
        new_content = content_md[:12000] if content_md is not None else cur["content_md"]
        new_label = label.strip()[:30] if (label is not None and label.strip()) else cur["label"]

        old_norm_body = re.sub(r"\s+", " ", cur.get("content_md") or "").strip()
        new_norm_body = re.sub(r"\s+", " ", new_content or "").strip()
        old_norm_title = re.sub(r"\s+", " ", cur.get("title") or "").strip()
        new_norm_title = re.sub(r"\s+", " ", new_title or "").strip()
        substantive_change = (old_norm_body != new_norm_body) or (old_norm_title != new_norm_title)

        cur_ver = int(cur.get("text_version") or 1)
        next_ver = cur_ver + 1 if substantive_change else cur_ver
        ts = _now_iso()
        with self.write_tx() as conn:
            conn.execute(
                "UPDATE std_proposal_options SET label = ?, title = ?, content_md = ?, text_version = ? WHERE id = ?",
                (new_label, new_title, new_content, next_ver, option_id),
            )
            if substantive_change:
                conn.execute(
                    "UPDATE std_votes SET is_stale = 1 WHERE proposal_id = ? AND option_id = ? AND COALESCE(option_version, 1) < ?",
                    (cur["proposal_id"], option_id, next_ver),
                )
            conn.execute("UPDATE std_proposals SET updated_at = ? WHERE id = ?", (ts, cur["proposal_id"]))
        return self.get_proposal_option(option_id)

    def add_comment(
        self,
        board_id: str,
        content: str,
        author_label: str = "교역자",
        owner_id: str = "",
        proposal_id: str = "",
        submission_id: str = "",
        kind: str = "improvement",
    ) -> dict[str, Any]:
        ts = _now_iso()
        k = kind if kind in ("improvement", "question", "decision") else "improvement"
        with self.write_tx() as conn:
            cur = conn.execute(
                """
                INSERT INTO std_comments(board_id, proposal_id, submission_id, author_label, owner_id, content, kind, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (board_id, proposal_id, submission_id, author_label[:60], owner_id[:60], content.strip()[:2000], k, ts),
            )
            row = conn.execute("SELECT * FROM std_comments WHERE id = ?", (cur.lastrowid,)).fetchone()
            return dict(row)

    def list_comments(self, board_id: str, mask_anonymous: bool = False) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM std_comments WHERE board_id = ? ORDER BY id DESC LIMIT 200",
                (board_id,),
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                if mask_anonymous:
                    d["author_label"] = "익명 교역자"
                out.append(d)
            return out

    # ---- Publications ----
    def create_publication(
        self,
        board_id: str,
        version_label: str,
        title: str,
        pdf_path: str,
        docx_path: str,
        html_snapshot: str,
        committee_report: dict[str, Any],
        law_audit: list[dict[str, Any]],
        created_by: str = "관리자",
        hwpx_path: str = "",
        manuscript: dict[str, Any] | None = None,
        diff_report: dict[str, Any] | None = None,
        effective_date: str = "",
        meeting_id: str = "",
    ) -> dict[str, Any]:
        pub_id = "pub_" + uuid.uuid4().hex[:10]
        ts = _now_iso()
        with self.write_tx() as conn:
            conn.execute(
                """
                INSERT INTO std_publications(
                    id, board_id, version_label, title, pdf_path, docx_path, hwpx_path, html_snapshot,
                    committee_report_json, law_audit_json, manuscript_json, diff_report_json,
                    published_doc_id, forms_registered, effective_date, superseded_by_pub_id,
                    meeting_id, seal_sha256, prev_seal_sha256, is_active, created_by, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', 0, ?, '', ?, '', '', 1, ?, ?)
                """,
                (
                    pub_id,
                    board_id,
                    version_label[:30],
                    title[:160],
                    pdf_path,
                    docx_path,
                    hwpx_path,
                    html_snapshot,
                    json.dumps(committee_report, ensure_ascii=False),
                    json.dumps(law_audit, ensure_ascii=False),
                    json.dumps(manuscript or {}, ensure_ascii=False),
                    json.dumps(diff_report or {}, ensure_ascii=False),
                    effective_date[:40],
                    meeting_id[:48],
                    created_by[:60],
                    ts,
                ),
            )
            conn.execute("UPDATE std_boards SET status = 'published', updated_at = ? WHERE id = ?", (ts, board_id))
        return self.get_publication(pub_id)  # type: ignore[return-value]

    def _row_to_pub(self, row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["committee_report"] = json.loads(d.pop("committee_report_json", "{}") or "{}")
        d["law_audit"] = json.loads(d.pop("law_audit_json", "[]") or "[]")
        d["manuscript"] = json.loads(d.pop("manuscript_json", "{}") or "{}")
        d["diff_report"] = json.loads(d.pop("diff_report_json", "{}") or "{}")
        return d

    def get_publication(self, pub_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM std_publications WHERE id = ?", (pub_id,)).fetchone()
            return self._row_to_pub(row) if row else None

    def get_latest_publication(self, board_id: str, exclude_pub_id: str = "") -> dict[str, Any] | None:
        with self.connect() as conn:
            if exclude_pub_id:
                row = conn.execute(
                    "SELECT * FROM std_publications WHERE board_id = ? AND id != ? ORDER BY created_at DESC LIMIT 1",
                    (board_id, exclude_pub_id),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM std_publications WHERE board_id = ? ORDER BY created_at DESC LIMIT 1",
                    (board_id,),
                ).fetchone()
            return self._row_to_pub(row) if row else None

    def list_publications(self, board_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT id, board_id, version_label, title, pdf_path, docx_path, hwpx_path,
                       committee_report_json, law_audit_json, diff_report_json,
                       published_doc_id, forms_registered, effective_date, superseded_by_pub_id,
                       meeting_id, seal_sha256, prev_seal_sha256, is_active, created_by, created_at
                FROM std_publications
                WHERE board_id = ?
                ORDER BY created_at DESC
                """,
                (board_id,),
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["committee_report"] = json.loads(d.pop("committee_report_json", "{}") or "{}")
                d["law_audit"] = json.loads(d.pop("law_audit_json", "[]") or "[]")
                d["diff_report"] = json.loads(d.pop("diff_report_json", "{}") or "{}")
                out.append(d)
            return out

    def update_publication_seal(
        self,
        pub_id: str,
        seal_sha256: str,
        prev_seal_sha256: str,
        meeting_id: str = "",
        committee_report: dict[str, Any] | None = None,
    ) -> None:
        with self.write_tx() as conn:
            if committee_report is not None:
                conn.execute(
                    """
                    UPDATE std_publications
                    SET seal_sha256 = ?, prev_seal_sha256 = ?,
                        meeting_id = CASE WHEN ? != '' THEN ? ELSE meeting_id END,
                        committee_report_json = ?
                    WHERE id = ?
                    """,
                    (
                        seal_sha256,
                        prev_seal_sha256,
                        meeting_id,
                        meeting_id,
                        json.dumps(committee_report, ensure_ascii=False),
                        pub_id,
                    ),
                )
            else:
                conn.execute(
                    """
                    UPDATE std_publications
                    SET seal_sha256 = ?, prev_seal_sha256 = ?,
                        meeting_id = CASE WHEN ? != '' THEN ? ELSE meeting_id END
                    WHERE id = ?
                    """,
                    (seal_sha256, prev_seal_sha256, meeting_id, meeting_id, pub_id),
                )

    def mark_publication_superseded(self, old_pub_id: str, new_pub_id: str) -> None:
        with self.write_tx() as conn:
            conn.execute(
                "UPDATE std_publications SET superseded_by_pub_id = ?, is_active = 0 WHERE id = ?",
                (new_pub_id, old_pub_id),
            )

    def mark_publication_linked_doc(self, pub_id: str, doc_id: str) -> None:
        with self.write_tx() as conn:
            conn.execute(
                "UPDATE std_publications SET published_doc_id = ? WHERE id = ?",
                (doc_id, pub_id),
            )

    def mark_publication_forms_registered(self, pub_id: str, count: int) -> None:
        with self.write_tx() as conn:
            conn.execute(
                "UPDATE std_publications SET forms_registered = ? WHERE id = ?",
                (max(0, int(count)), pub_id),
            )

    # ---- SQLite-backed Background Jobs & Items (survive restarts + retry-failed) ----
    def create_job(
        self,
        job_id: str,
        board_id: str,
        kind: str = "bulk_upload",
        total_count: int = 0,
        meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ts = _now_iso()
        with self.write_tx() as conn:
            conn.execute(
                """
                INSERT INTO std_jobs(id, board_id, kind, status, total_count, done_count, error_count, meta_json, created_at, updated_at)
                VALUES (?, ?, ?, 'running', ?, 0, 0, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    board_id = excluded.board_id,
                    kind = excluded.kind,
                    status = excluded.status,
                    total_count = excluded.total_count,
                    meta_json = excluded.meta_json,
                    updated_at = excluded.updated_at
                """,
                (job_id, board_id, kind, max(0, int(total_count)), json.dumps(meta or {}, ensure_ascii=False), ts, ts),
            )
        return self.get_job(job_id)  # type: ignore[return-value]

    def update_job(
        self,
        job_id: str,
        *,
        status: str | None = None,
        done_count: int | None = None,
        error_count: int | None = None,
        meta: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        cur = self.get_job(job_id)
        if not cur:
            return None
        with self.write_tx() as conn:
            conn.execute(
                """
                UPDATE std_jobs
                SET status = ?, done_count = ?, error_count = ?, meta_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    status if status is not None else cur["status"],
                    done_count if done_count is not None else cur["done_count"],
                    error_count if error_count is not None else cur["error_count"],
                    json.dumps(meta if meta is not None else cur["meta"], ensure_ascii=False),
                    _now_iso(),
                    job_id,
                ),
            )
        return self.get_job(job_id)

    def upsert_job_checkpoint(
        self,
        job_id: str,
        *,
        board_id: str = "",
        job_type: str = "std_bulk",
        status: str = "running",
        stage: str = "",
        progress_done: int = 0,
        progress_total: int = 0,
        error_count: int = 0,
        message: str = "",
        meta: dict[str, Any] | None = None,
    ) -> None:
        ts = _now_iso()
        merged_meta = dict(meta or {})
        if stage:
            merged_meta["stage"] = stage
        if message:
            merged_meta["message"] = message
        with self.write_tx() as conn:
            existing = conn.execute("SELECT meta_json, board_id, kind FROM std_jobs WHERE id = ?", (job_id,)).fetchone()
            if existing:
                old_meta = json.loads(existing["meta_json"] or "{}")
                old_meta.update(merged_meta)
                conn.execute(
                    """
                    UPDATE std_jobs
                    SET status = ?, total_count = ?, done_count = ?, error_count = ?, meta_json = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        status,
                        max(0, int(progress_total)),
                        max(0, int(progress_done)),
                        max(0, int(error_count)),
                        json.dumps(old_meta, ensure_ascii=False),
                        ts,
                        job_id,
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO std_jobs(id, board_id, kind, status, total_count, done_count, error_count, meta_json, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        job_id,
                        board_id,
                        job_type,
                        status,
                        max(0, int(progress_total)),
                        max(0, int(progress_done)),
                        max(0, int(error_count)),
                        json.dumps(merged_meta, ensure_ascii=False),
                        ts,
                        ts,
                    ),
                )

    def _format_job_checkpoint(self, row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        meta = json.loads(d.pop("meta_json", "{}") or "{}")
        total = int(d.get("total_count") or 0)
        done = int(d.get("done_count") or 0)
        pct = min(100, int((done / max(1, total)) * 100)) if total > 0 else (100 if d.get("status") == "done" else 0)
        return {
            "id": d["id"],
            "board_id": d["board_id"],
            "kind": d["kind"],
            "status": d["status"],
            "stage": str(meta.get("stage") or ""),
            "progress": pct,
            "processed": done,
            "total": total,
            "failed": int(d.get("error_count") or 0),
            "message": str(meta.get("message") or ""),
            "error": str(meta.get("error") or ""),
            "meta": meta,
            "persisted": True,
            "created_at": d.get("created_at") or "",
            "updated_at": d.get("updated_at") or "",
        }

    def get_job_checkpoint(self, job_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM std_jobs WHERE id = ?", (job_id,)).fetchone()
            if not row:
                return None
            return self._format_job_checkpoint(row)

    def list_recent_jobs(self, board_id: str | None = None, limit: int = 30) -> list[dict[str, Any]]:
        lim = max(1, min(200, int(limit or 30)))
        with self.connect() as conn:
            if board_id:
                rows = conn.execute(
                    "SELECT * FROM std_jobs WHERE board_id = ? ORDER BY updated_at DESC LIMIT ?",
                    (board_id, lim),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM std_jobs ORDER BY updated_at DESC LIMIT ?",
                    (lim,),
                ).fetchall()
            return [self._format_job_checkpoint(r) for r in rows]

    def mark_interrupted_jobs_on_startup(self) -> int:
        ts = _now_iso()
        with self.write_tx() as conn:
            rows = conn.execute(
                "SELECT id, meta_json FROM std_jobs WHERE status IN ('running', 'queued')"
            ).fetchall()
            for r in rows:
                meta = json.loads(r["meta_json"] or "{}")
                meta["message"] = "서버 재시작으로 중단됨 — 이어서 다시 실행할 수 있습니다."
                meta["interrupted_at"] = ts
                conn.execute(
                    "UPDATE std_jobs SET status = 'interrupted', meta_json = ?, updated_at = ? WHERE id = ?",
                    (json.dumps(meta, ensure_ascii=False), ts, r["id"]),
                )
            return len(rows)

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM std_jobs WHERE id = ?", (job_id,)).fetchone()
            if not row:
                return None
            d = dict(row)
            d["meta"] = json.loads(d.pop("meta_json", "{}") or "{}")
            items = conn.execute("SELECT * FROM std_job_items WHERE job_id = ? ORDER BY id ASC", (job_id,)).fetchall()
            d["items"] = [dict(it) for it in items]
            return d

    def add_job_items(self, job_id: str, items: list[dict[str, Any]]) -> list[int]:
        if not items:
            return []
        ids: list[int] = []
        with self.write_tx() as conn:
            for it in items:
                cur = conn.execute(
                    """
                    INSERT INTO std_job_items(job_id, file_name, temp_path, status, error_msg, submission_id)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        job_id,
                        str(it.get("file_name") or ""),
                        str(it.get("temp_path") or ""),
                        str(it.get("status") or "pending"),
                        str(it.get("error_msg") or ""),
                        str(it.get("submission_id") or ""),
                    ),
                )
                ids.append(int(cur.lastrowid or 0))
        return ids

    def update_job_item(
        self,
        item_id: int,
        *,
        status: str,
        error_msg: str = "",
        submission_id: str = "",
        temp_path: str | None = None,
    ) -> None:
        with self.write_tx() as conn:
            if temp_path is not None:
                conn.execute(
                    "UPDATE std_job_items SET status = ?, error_msg = ?, submission_id = ?, temp_path = ? WHERE id = ?",
                    (status, error_msg[:500], submission_id, temp_path, item_id),
                )
            else:
                conn.execute(
                    "UPDATE std_job_items SET status = ?, error_msg = ?, submission_id = ? WHERE id = ?",
                    (status, error_msg[:500], submission_id, item_id),
                )

    def list_failed_job_items(self, job_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM std_job_items WHERE job_id = ? AND status = 'failed' ORDER BY id ASC",
                (job_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    # ---- LV.14: FTS5 Server-Paginated Submissions Search ----
    def search_submissions_paginated(
        self,
        board_id: str,
        query: str = "",
        cluster: str = "",
        status: str = "active",
        page: int = 1,
        page_size: int = 50,
        sort: str = "newest",
        mask_author: bool = False,
    ) -> dict[str, Any]:
        safe_page = max(1, int(page or 1))
        safe_size = max(1, min(200, int(page_size or 50)))
        offset = (safe_page - 1) * safe_size
        order_map = {
            "newest": "s.created_at DESC",
            "oldest": "s.created_at ASC",
            "title": "s.title ASC, s.created_at DESC",
            "size": "s.char_len DESC, s.created_at DESC",
        }
        order_sql = order_map.get(sort, "s.created_at DESC")

        where_parts = ["s.board_id = ?"]
        params: list[Any] = [board_id]
        if status and status != "all":
            where_parts.append("s.status = ?")
            params.append(status)
        if cluster and cluster != "all":
            where_parts.append("s.ai_cluster_key = ?")
            params.append(cluster)

        clean_q = (query or "").strip()
        fts_tokens = re.findall(r"[가-힣A-Za-z0-9]+", clean_q)
        fts_expr = " ".join(f'"{t}"' for t in fts_tokens[:8]) if fts_tokens else ""

        lean_cols = (
            "s.id, s.board_id, s.title, s.notes, s.author_label, s.owner_id, s.is_anonymous, "
            "s.file_name, s.file_type, s.stored_path, "
            "SUBSTR(s.extracted_text, 1, 240) AS extracted_text, "
            "LENGTH(s.extracted_text) AS extracted_text_len, "
            "s.char_len, s.ai_summary, s.ai_tags_json, s.ai_cluster_key, "
            "s.source_origin, s.origin_submission_id, s.file_hash, s.file_size, s.meta_json, "
            "s.status, s.created_at, s.updated_at"
        )

        with self.connect() as conn:
            cluster_rows = conn.execute(
                """
                SELECT COALESCE(NULLIF(TRIM(ai_cluster_key), ''), '미분류') AS ckey, COUNT(*) AS cnt
                FROM std_submissions
                WHERE board_id = ? AND (? = 'all' OR status = ?)
                GROUP BY ckey
                ORDER BY cnt DESC, ckey ASC
                LIMIT 60
                """,
                (board_id, status or "active", status or "active"),
            ).fetchall()
            clusters = [{"key": str(r["ckey"]), "count": int(r["cnt"])} for r in cluster_rows]

            rows: list[sqlite3.Row] = []
            total = 0
            used_fts = False

            if fts_expr:
                try:
                    fts_where = ["s.board_id = ?", "std_submissions_fts MATCH ?"]
                    fts_params: list[Any] = [board_id, fts_expr]
                    if status and status != "all":
                        fts_where.append("s.status = ?")
                        fts_params.append(status)
                    if cluster and cluster != "all":
                        fts_where.append("s.ai_cluster_key = ?")
                        fts_params.append(cluster)
                    w_sql = " AND ".join(fts_where)
                    total = int(
                        conn.execute(
                            f"""
                            SELECT COUNT(*)
                            FROM std_submissions_fts
                            JOIN std_submissions s ON s.id = std_submissions_fts.submission_id
                            WHERE {w_sql}
                            """,
                            fts_params,
                        ).fetchone()[0]
                    )
                    if total > 0:
                        used_fts = True
                        rows = conn.execute(
                            f"""
                            SELECT {lean_cols}
                            FROM std_submissions_fts
                            JOIN std_submissions s ON s.id = std_submissions_fts.submission_id
                            WHERE {w_sql}
                            ORDER BY {order_sql}
                            LIMIT ? OFFSET ?
                            """,
                            [*fts_params, safe_size, offset],
                        ).fetchall()
                except sqlite3.OperationalError:
                    used_fts = False

            if not used_fts:
                if clean_q:
                    like_pat = f"%{clean_q}%"
                    where_parts.append(
                        "(s.title LIKE ? OR s.file_name LIKE ? OR s.notes LIKE ? "
                        "OR s.ai_summary LIKE ? OR s.ai_cluster_key LIKE ? OR s.extracted_text LIKE ?)"
                    )
                    params.extend([like_pat] * 6)
                w_sql = " AND ".join(where_parts)
                total = int(
                    conn.execute(f"SELECT COUNT(*) FROM std_submissions s WHERE {w_sql}", params).fetchone()[0]
                )
                rows = conn.execute(
                    f"""
                    SELECT {lean_cols}
                    FROM std_submissions s
                    WHERE {w_sql}
                    ORDER BY {order_sql}
                    LIMIT ? OFFSET ?
                    """,
                    [*params, safe_size, offset],
                ).fetchall()

        items = [self._row_to_submission(r, mask_author=mask_author) for r in rows]
        for it in items:
            it["extracted_text_preview"] = str(it.get("extracted_text") or "")[:240]
            it.pop("extracted_text", None)

        total_pages = max(1, (total + safe_size - 1) // safe_size)
        return {
            "items": items,
            "total": total,
            "page": min(safe_page, total_pages),
            "page_size": safe_size,
            "total_pages": total_pages,
            "clusters": clusters,
            "search_engine": "fts5" if used_fts else ("like" if clean_q else "index"),
        }

    # ---- LV.14: Unified Single-Session 3,000-File Upload Intake ----
    def create_upload_session(
        self,
        board_id: str,
        created_by: str = "",
        use_ai: bool = False,
        skip_duplicates: bool = True,
        total_expected: int = 0,
    ) -> dict[str, Any]:
        sid = "stdups_" + uuid.uuid4().hex[:10]
        ts = _now_iso()
        with self.write_tx() as conn:
            conn.execute(
                """
                INSERT INTO std_upload_sessions(
                    id, board_id, created_by, use_ai, skip_duplicates,
                    total_expected, chunks_received, staged_files_json,
                    skipped_items_json, status, job_id, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 0, '[]', '[]', 'open', '', ?, ?)
                """,
                (sid, board_id, created_by[:60], int(bool(use_ai)), int(bool(skip_duplicates)), max(0, int(total_expected or 0)), ts, ts),
            )
        return self.get_upload_session(sid)  # type: ignore[return-value]

    def get_upload_session(self, session_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM std_upload_sessions WHERE id = ?", (session_id,)).fetchone()
            if not row:
                return None
            d = dict(row)
            d["use_ai"] = bool(d.get("use_ai"))
            d["skip_duplicates"] = bool(d.get("skip_duplicates"))
            d["staged_files"] = json.loads(d.pop("staged_files_json", "[]") or "[]")
            d["skipped_items"] = json.loads(d.pop("skipped_items_json", "[]") or "[]")
            return d

    def append_upload_session_chunk(
        self,
        session_id: str,
        staged_add: list[dict[str, Any]],
        skipped_add: list[dict[str, Any]],
    ) -> dict[str, Any] | None:
        ts = _now_iso()
        with self.write_tx() as conn:
            row = conn.execute(
                "SELECT staged_files_json, skipped_items_json, chunks_received FROM std_upload_sessions WHERE id = ?",
                (session_id,),
            ).fetchone()
            if not row:
                return None
            staged = json.loads(row["staged_files_json"] or "[]")
            skipped = json.loads(row["skipped_items_json"] or "[]")
            staged.extend(staged_add)
            skipped.extend(skipped_add)
            conn.execute(
                """
                UPDATE std_upload_sessions
                SET staged_files_json = ?, skipped_items_json = ?, chunks_received = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    json.dumps(staged, ensure_ascii=False),
                    json.dumps(skipped[:300], ensure_ascii=False),
                    int(row["chunks_received"] or 0) + 1,
                    ts,
                    session_id,
                ),
            )
        return self.get_upload_session(session_id)

    def finalize_upload_session(self, session_id: str, status: str = "committed", job_id: str = "") -> None:
        with self.write_tx() as conn:
            conn.execute(
                "UPDATE std_upload_sessions SET status = ?, job_id = ?, updated_at = ? WHERE id = ?",
                (status, job_id, _now_iso(), session_id),
            )
