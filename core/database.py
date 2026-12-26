from __future__ import annotations

import gzip
import json
import logging
import os
import re
import shutil
import sqlite3
import tempfile
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

logger = logging.getLogger(__name__)

from core.config import (
    DEFAULT_HIERARCHY,
    DEFAULT_NOTEBOOK_DESC,
    DEFAULT_NOTEBOOK_ID,
    DEFAULT_NOTEBOOK_NAME,
    DEFAULT_SYSTEM_RULES,
    get_db_path,
    resolve_stored_path,
)
from core.db_pool import shared_pool
from core.korean_nlp import build_search_tokens_v4, extract_legal_references


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def bump_corpus_seq(conn: sqlite3.Connection, notebook_id: str) -> int:
    """Atomically increment notebooks.corpus_seq inside caller's write_tx and return the new sequence."""
    if not notebook_id:
        return 0
    conn.execute(
        "UPDATE notebooks SET corpus_seq = COALESCE(corpus_seq, 0) + 1, updated_at = ? WHERE id = ?",
        (now_iso(), notebook_id),
    )
    row = conn.execute("SELECT corpus_seq FROM notebooks WHERE id = ?", (notebook_id,)).fetchone()
    return int(row[0]) if row else 0


def append_sync_log(
    conn: sqlite3.Connection,
    scope: str,
    entity: str,
    entity_id: str,
    op: str,
    payload: dict[str, Any] | None = None,
) -> int:
    """Append a structured delta event into sync_log inside caller's transaction and return seq."""
    cur = conn.execute(
        """
        INSERT INTO sync_log(scope, entity, entity_id, op, payload_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            scope or "global",
            entity,
            entity_id,
            op,
            json.dumps(payload or {}, ensure_ascii=False),
            now_iso(),
        ),
    )
    return int(cur.lastrowid or 0)


_KOR_PARTICLES = re.compile(
    r"(으로서|으로써|에서부터|으로부터|에게는|에서는|으로는|이라도|까지도|"
    r"에서|에게|으로|부터|까지|처럼|만큼|보다|라도|마저|조차|이나|든지|"
    r"은|는|이|가|을|를|의|에|로|과|와|도|만|께|며|고|서)$"
)
_WORD_RE = re.compile(r"[가-힣A-Za-z0-9]+")


def build_search_tokens(text: str) -> str:
    """Create hybrid Korean Kiwi morpheme + compound + stem + character bigram tokens for FTS5."""
    return build_search_tokens_v4(text)


def supports_contentless_fts5() -> bool:
    """Return True when the bundled SQLite supports contentless_delete=1 (SQLite >= 3.43.0)."""
    return sqlite3.sqlite_version_info >= (3, 43, 0)


def is_chunks_fts_contentless(conn: sqlite3.Connection) -> bool:
    """Detect whether chunks_fts is configured as a contentless FTS5 virtual table."""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='chunks_fts'"
    ).fetchone()
    if not row or not row[0]:
        return False
    sql_norm = re.sub(r"\s+", "", str(row[0]).lower())
    return "content=''" in sql_norm or 'content=""' in sql_norm


def fts_join_column(conn: sqlite3.Connection) -> str:
    """Return the join column on chunks_fts matching chunks.id (rowid for contentless, chunk_id for legacy)."""
    return "rowid" if is_chunks_fts_contentless(conn) else "chunk_id"


def fts_insert_chunk(
    conn: sqlite3.Connection,
    chunk_id: int,
    content: str,
    heading: str,
    search_tokens: str,
    doc_id: str,
    notebook_id: str,
) -> None:
    """Insert a chunk into chunks_fts aligned by rowid == chunk_id."""
    if is_chunks_fts_contentless(conn):
        conn.execute(
            "INSERT INTO chunks_fts(rowid, content, heading, search_tokens) VALUES (?, ?, ?, ?)",
            (chunk_id, content, heading, search_tokens),
        )
    else:
        conn.execute(
            "INSERT INTO chunks_fts(rowid, content, heading, search_tokens, doc_id, notebook_id, chunk_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (chunk_id, content, heading, search_tokens, doc_id, notebook_id, chunk_id),
        )


def fts_delete_by_doc(conn: sqlite3.Connection, doc_id: str) -> None:
    """Delete all FTS entries for a document. MUST be called before deleting rows from chunks."""
    if is_chunks_fts_contentless(conn):
        conn.execute(
            "DELETE FROM chunks_fts WHERE rowid IN (SELECT id FROM chunks WHERE doc_id = ?)",
            (doc_id,),
        )
    else:
        conn.execute("DELETE FROM chunks_fts WHERE doc_id = ?", (doc_id,))


def fts_delete_by_notebook(conn: sqlite3.Connection, notebook_id: str) -> None:
    """Delete all FTS entries for a notebook. MUST be called before deleting rows from notebooks/chunks."""
    if is_chunks_fts_contentless(conn):
        conn.execute(
            "DELETE FROM chunks_fts WHERE rowid IN (SELECT id FROM chunks WHERE notebook_id = ?)",
            (notebook_id,),
        )
    else:
        conn.execute("DELETE FROM chunks_fts WHERE notebook_id = ?", (notebook_id,))


def fts_delete_by_chunk(conn: sqlite3.Connection, chunk_id: int) -> None:
    """Delete a single chunk entry from chunks_fts."""
    if is_chunks_fts_contentless(conn):
        conn.execute("DELETE FROM chunks_fts WHERE rowid = ?", (chunk_id,))
    else:
        conn.execute("DELETE FROM chunks_fts WHERE chunk_id = ?", (chunk_id,))


def migrate_chunks_fts_to_contentless(conn: sqlite3.Connection) -> int:
    """Losslessly migrate a legacy chunks_fts table to content='', contentless_delete=1."""
    if not supports_contentless_fts5() or is_chunks_fts_contentless(conn):
        return 0

    existing: dict[int, tuple[str, str, str]] = {}
    has_fts = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='chunks_fts'"
    ).fetchone()
    if has_fts:
        try:
            for r in conn.execute(
                """
                SELECT c.id, f.content, f.heading, f.search_tokens
                FROM chunks_fts f
                JOIN chunks c ON c.id = f.chunk_id
                """
            ).fetchall():
                tok = str(r[3] or "")
                if tok:
                    existing[int(r[0])] = (str(r[1] or ""), str(r[2] or ""), tok)
        except sqlite3.Error as exc:
            logger.debug("Legacy chunks_fts read fallback to rebuild from chunks: %s", exc)

    rows_to_insert: list[tuple[int, str, str, str]] = []
    chunk_rows = conn.execute(
        "SELECT id, content, heading, section_path, context_header, search_tokens FROM chunks ORDER BY id"
    ).fetchall()
    for r in chunk_rows:
        cid = int(r[0])
        if cid in existing:
            fc, fh, ft = existing[cid]
            rows_to_insert.append((cid, fc, fh, ft))
        else:
            content = str(r[1] or "")
            heading = str(r[2] or "")
            sec_path = str(r[3] or "")
            ctx_hdr = str(r[4] or "")
            stored_tok = str(r[5] or "")
            fts_content = f"{ctx_hdr}\n{content}".strip() if ctx_hdr else content
            fts_heading = f"{heading} {sec_path}".strip()
            tok = stored_tok or build_search_tokens(f"{ctx_hdr} {heading} {sec_path} {content}")
            rows_to_insert.append((cid, fts_content, fts_heading, tok))

    conn.execute("DROP TABLE IF EXISTS chunks_fts")
    conn.execute(
        """
        CREATE VIRTUAL TABLE chunks_fts USING fts5(
            content,
            heading,
            search_tokens,
            content='',
            contentless_delete=1,
            tokenize='unicode61'
        )
        """
    )
    batch_size = 1000
    for i in range(0, len(rows_to_insert), batch_size):
        conn.executemany(
            "INSERT INTO chunks_fts(rowid, content, heading, search_tokens) VALUES (?, ?, ?, ?)",
            rows_to_insert[i : i + batch_size],
        )
    return len(rows_to_insert)


SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS notebooks (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    system_rules TEXT NOT NULL DEFAULT '',
    hierarchy_json TEXT NOT NULL DEFAULT '[]',
    corpus_seq INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS library_folders (
    id TEXT PRIMARY KEY,
    notebook_id TEXT NOT NULL,
    parent_id TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0,
    recursive_include INTEGER NOT NULL DEFAULT 1,
    inherit_rules INTEGER NOT NULL DEFAULT 0,
    default_category TEXT NOT NULL DEFAULT '',
    default_priority INTEGER,
    auto_pin INTEGER,
    exclude_patterns TEXT NOT NULL DEFAULT '',
    max_depth INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (notebook_id) REFERENCES notebooks(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_library_folders_nb_parent
    ON library_folders(notebook_id, parent_id, sort_order);

CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    notebook_id TEXT NOT NULL,
    title TEXT NOT NULL,
    original_filename TEXT NOT NULL,
    stored_path TEXT NOT NULL,
    file_type TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT '일반 자료',
    priority INTEGER NOT NULL DEFAULT 50,
    folder_id TEXT NOT NULL DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 0,
    page_count INTEGER NOT NULL DEFAULT 0,
    ocr_pages INTEGER NOT NULL DEFAULT 0,
    total_chars INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'ready',
    error_msg TEXT NOT NULL DEFAULT '',
    content_hash TEXT NOT NULL DEFAULT '',
    effective_from TEXT NOT NULL DEFAULT '',
    effective_to TEXT NOT NULL DEFAULT '',
    superseded_by TEXT NOT NULL DEFAULT '',
    next_review_at TEXT NOT NULL DEFAULT '',
    page_offset INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (notebook_id) REFERENCES notebooks(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS pages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id TEXT NOT NULL,
    notebook_id TEXT NOT NULL,
    page_no INTEGER NOT NULL,
    text TEXT NOT NULL DEFAULT '',
    is_ocr INTEGER NOT NULL DEFAULT 0,
    has_table INTEGER NOT NULL DEFAULT 0,
    has_form INTEGER NOT NULL DEFAULT 0,
    ocr_bboxes_json TEXT NOT NULL DEFAULT '[]',
    UNIQUE (doc_id, page_no),
    FOREIGN KEY (doc_id) REFERENCES documents(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id TEXT NOT NULL,
    notebook_id TEXT NOT NULL,
    page_start INTEGER NOT NULL,
    page_end INTEGER NOT NULL,
    heading TEXT NOT NULL DEFAULT '',
    section_path TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL,
    search_tokens TEXT NOT NULL DEFAULT '',
    char_len INTEGER NOT NULL DEFAULT 0,
    parent_key TEXT NOT NULL DEFAULT '',
    context_header TEXT NOT NULL DEFAULT '',
    parent_content TEXT NOT NULL DEFAULT '',
    chunk_type TEXT NOT NULL DEFAULT 'clause',
    FOREIGN KEY (doc_id) REFERENCES documents(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS chunk_parents (
    doc_id TEXT NOT NULL,
    parent_key TEXT NOT NULL,
    content TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (doc_id, parent_key),
    FOREIGN KEY (doc_id) REFERENCES documents(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS chunk_refs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_chunk_id INTEGER NOT NULL,
    doc_id TEXT NOT NULL,
    notebook_id TEXT NOT NULL,
    ref_type TEXT NOT NULL DEFAULT 'article',
    ref_target TEXT NOT NULL,
    target_doc_hint TEXT NOT NULL DEFAULT '',
    is_proviso INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (source_chunk_id) REFERENCES chunks(id) ON DELETE CASCADE,
    FOREIGN KEY (doc_id) REFERENCES documents(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_chunk_refs_target ON chunk_refs(notebook_id, ref_target);
CREATE INDEX IF NOT EXISTS idx_chunk_refs_source ON chunk_refs(source_chunk_id);

CREATE TABLE IF NOT EXISTS chunk_embeddings (
    chunk_id INTEGER PRIMARY KEY,
    model_id TEXT NOT NULL,
    dim INTEGER NOT NULL,
    vec BLOB NOT NULL,
    FOREIGN KEY (chunk_id) REFERENCES chunks(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_chunk_embeddings_model ON chunk_embeddings(model_id);

CREATE TABLE IF NOT EXISTS forms_catalog (
    id TEXT PRIMARY KEY,
    doc_id TEXT NOT NULL,
    notebook_id TEXT NOT NULL,
    title TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT '서식',
    form_type TEXT NOT NULL DEFAULT 'form',
    page_start INTEGER NOT NULL,
    page_end INTEGER NOT NULL,
    has_table INTEGER NOT NULL DEFAULT 0,
    sample_text TEXT NOT NULL DEFAULT '',
    fields_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    FOREIGN KEY (doc_id) REFERENCES documents(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS chat_sessions (
    id TEXT PRIMARY KEY,
    notebook_id TEXT NOT NULL,
    user_label TEXT NOT NULL DEFAULT '팀원',
    owner_id TEXT NOT NULL DEFAULT '',
    is_shared INTEGER NOT NULL DEFAULT 0,
    title TEXT NOT NULL DEFAULT '새 대화',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (notebook_id) REFERENCES notebooks(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type TEXT NOT NULL,
    actor_role TEXT NOT NULL DEFAULT '',
    actor_label TEXT NOT NULL DEFAULT '',
    client_ip TEXT NOT NULL DEFAULT '',
    detail TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    mode TEXT NOT NULL DEFAULT 'practical',
    citations_json TEXT NOT NULL DEFAULT '[]',
    forms_json TEXT NOT NULL DEFAULT '[]',
    verification_json TEXT NOT NULL DEFAULT '{}',
    provider TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (session_id) REFERENCES chat_sessions(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS feedback_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category TEXT NOT NULL DEFAULT 'bug',
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    reporter_label TEXT NOT NULL DEFAULT '사용자',
    reporter_role TEXT NOT NULL DEFAULT 'member',
    client_ip TEXT NOT NULL DEFAULT '',
    device_info TEXT NOT NULL DEFAULT '',
    app_version TEXT NOT NULL DEFAULT '',
    context_info TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open',
    creator_note TEXT NOT NULL DEFAULT '',
    relayed_remote INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS member_directory (
    owner_id TEXT PRIMARY KEY,
    label TEXT NOT NULL DEFAULT '교역자',
    role TEXT NOT NULL DEFAULT 'member',
    can_create_group INTEGER NOT NULL DEFAULT 0,
    recovery_code_hash TEXT NOT NULL DEFAULT '',
    last_seen_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS collab_groups (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    invite_code TEXT NOT NULL UNIQUE,
    created_by_owner_id TEXT NOT NULL DEFAULT '',
    created_by_label TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS collab_group_members (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    member_label TEXT NOT NULL DEFAULT '교역자',
    role TEXT NOT NULL DEFAULT 'member',
    joined_at TEXT NOT NULL,
    UNIQUE (group_id, owner_id),
    FOREIGN KEY (group_id) REFERENCES collab_groups(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_docs_notebook ON documents(notebook_id);
CREATE INDEX IF NOT EXISTS idx_docs_nb_folder_status ON documents(notebook_id, folder_id, status);
CREATE INDEX IF NOT EXISTS idx_pages_doc ON pages(doc_id, page_no);
CREATE INDEX IF NOT EXISTS idx_chunks_notebook_doc ON chunks(notebook_id, doc_id);
CREATE INDEX IF NOT EXISTS idx_chunks_doc_id ON chunks(doc_id);
CREATE INDEX IF NOT EXISTS idx_chunks_nb_doc_parent ON chunks(notebook_id, doc_id, parent_key);
CREATE INDEX IF NOT EXISTS idx_forms_notebook ON forms_catalog(notebook_id);
CREATE INDEX IF NOT EXISTS idx_forms_doc ON forms_catalog(doc_id);
CREATE INDEX IF NOT EXISTS idx_sessions_nb_updated ON chat_sessions(notebook_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_sessions_owner ON chat_sessions(owner_id, notebook_id);
CREATE INDEX IF NOT EXISTS idx_messages_session ON chat_messages(session_id);
CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_logs(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_feedback_created ON feedback_reports(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_group_members_owner ON collab_group_members(owner_id);

CREATE TABLE IF NOT EXISTS sync_log (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    scope TEXT NOT NULL DEFAULT 'global',
    entity TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    op TEXT NOT NULL,
    payload_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sync_log_scope_seq ON sync_log(scope, seq);

CREATE TABLE IF NOT EXISTS document_versions (
    id TEXT PRIMARY KEY,
    doc_id TEXT NOT NULL,
    version_no INTEGER NOT NULL DEFAULT 1,
    content_hash TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    diff_summary TEXT NOT NULL DEFAULT '',
    snapshot_md_gz_path TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (doc_id) REFERENCES documents(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_doc_versions_doc ON document_versions(doc_id, version_no DESC);

CREATE TABLE IF NOT EXISTS annotations (
    id TEXT PRIMARY KEY,
    doc_id TEXT NOT NULL,
    notebook_id TEXT NOT NULL,
    page_no INTEGER NOT NULL DEFAULT 1,
    parent_key TEXT NOT NULL DEFAULT '',
    quote_selector TEXT NOT NULL DEFAULT '',
    bbox_json TEXT NOT NULL DEFAULT '[]',
    color TEXT NOT NULL DEFAULT 'brass',
    note TEXT NOT NULL DEFAULT '',
    owner_id TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (doc_id) REFERENCES documents(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_annotations_doc_page ON annotations(doc_id, page_no);

CREATE TABLE IF NOT EXISTS device_sessions (
    session_id TEXT PRIMARY KEY,
    device_id TEXT NOT NULL,
    device_name TEXT NOT NULL DEFAULT '',
    owner_id TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'member',
    approved INTEGER NOT NULL DEFAULT 1,
    revoked_at TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_device_sessions_dev ON device_sessions(device_id);

CREATE TABLE IF NOT EXISTS qr_pairing_tokens (
    token_hash TEXT PRIMARY KEY,
    role TEXT NOT NULL DEFAULT 'member',
    label TEXT NOT NULL DEFAULT '',
    expires_at REAL NOT NULL,
    used_at TEXT NOT NULL DEFAULT '',
    created_by TEXT NOT NULL DEFAULT ''
);
"""


_MAX_BACKUP_GZ_BYTES = 512 * 1024 * 1024  # 512 MB gzip bomb cap


class Database:
    def __init__(self, db_path: Path | None = None):
        self.db_path = Path(db_path) if db_path else get_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._ensure_healthy_db_file()
        self._init_schema()

    @staticmethod
    def _check_sqlite_health(path: Path) -> str:
        """Verify SQLite health while distinguishing transient lock/busy states ('locked') from corruption ('corrupt')."""
        if not path.exists() or path.stat().st_size == 0:
            return "ok"
        try:
            with path.open("rb") as f:
                hdr = f.read(16)
            if hdr != b"SQLite format 3\x00":
                return "corrupt"
        except OSError:
            return "corrupt"
        conn: sqlite3.Connection | None = None
        try:
            conn = sqlite3.connect(str(path), timeout=5.0)
            rows = conn.execute("PRAGMA quick_check;").fetchall()
            if rows and len(rows) == 1 and str(rows[0][0]).lower() == "ok":
                return "ok"
            return "corrupt"
        except sqlite3.OperationalError as exc:
            msg = str(exc).lower()
            if "locked" in msg or "busy" in msg:
                return "locked"
            return "corrupt"
        except sqlite3.Error:
            return "corrupt"
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception as exc:
                    logger.debug("Failed to close SQLite health-check connection: %s", exc)

    @classmethod
    def _is_sqlite_file_healthy(cls, path: Path) -> bool:
        """Verify that a SQLite file opens cleanly and passes PRAGMA quick_check."""
        return cls._check_sqlite_health(path) == "ok"

    @classmethod
    def _restore_from_backups_dir(cls, backups_dir: Path, target_db: Path) -> Path | None:
        """Scan backups_dir for *.db and *.db.gz sorted newest-first, verify, and atomically restore."""
        if not backups_dir.exists() or not backups_dir.is_dir():
            return None
        candidates = sorted(
            (
                p
                for p in backups_dir.iterdir()
                if p.is_file() and p.stat().st_size > 0 and (p.name.endswith(".db") or p.name.endswith(".db.gz"))
            ),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        for cand in candidates:
            fd, tmp_name = tempfile.mkstemp(prefix=".restore_", suffix=".db", dir=str(target_db.parent))
            os.close(fd)
            tmp_path = Path(tmp_name)
            try:
                if cand.name.endswith(".db.gz"):
                    total = 0
                    with gzip.open(cand, "rb") as gz_in, tmp_path.open("wb") as out_f:
                        while True:
                            chunk = gz_in.read(1024 * 1024)
                            if not chunk:
                                break
                            total += len(chunk)
                            if total > _MAX_BACKUP_GZ_BYTES:
                                raise ValueError(f"Backup {cand.name} exceeds max decompressed cap")
                            out_f.write(chunk)
                else:
                    shutil.copy2(cand, tmp_path)

                if tmp_path.stat().st_size > 0 and cls._is_sqlite_file_healthy(tmp_path):
                    os.replace(str(tmp_path), str(target_db))
                    return cand
                tmp_path.unlink(missing_ok=True)
            except Exception as exc:
                logger.warning("Skipping invalid backup %s: %s", cand.name, exc)
                tmp_path.unlink(missing_ok=True)
        return None

    def _ensure_healthy_db_file(self) -> None:
        """Auto-heal missing/corrupted SQLite files or stale WAL/SHM sidecars without clobbering locked DBs."""
        backups_dir = self.db_path.parent / "backups"
        if not self.db_path.exists() or self.db_path.stat().st_size == 0:
            if backups_dir.exists():
                restored = self._restore_from_backups_dir(backups_dir, self.db_path)
                if restored is not None:
                    print(
                        f"[AUTO-HEAL] Missing/empty DB {self.db_path.name}; "
                        f"automatically restored healthy backup {restored.name}.",
                        flush=True,
                    )
            return

        state = self._check_sqlite_health(self.db_path)
        if state in ("ok", "locked"):
            return

        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        wal_path = Path(str(self.db_path) + "-wal")
        shm_path = Path(str(self.db_path) + "-shm")

        # Step 1: Sometimes an abrupt process kill leaves only an orphaned/mismatched -wal/-shm sidecar.
        if wal_path.exists() or shm_path.exists():
            for sidecar in (wal_path, shm_path):
                if sidecar.exists():
                    try:
                        sidecar.replace(Path(f"{sidecar}.stale_{ts}"))
                    except OSError:
                        sidecar.unlink(missing_ok=True)
            if self._is_sqlite_file_healthy(self.db_path):
                print(f"[AUTO-HEAL] Cleared stale WAL/SHM sidecar; DB {self.db_path.name} is healthy.", flush=True)
                return

        # Step 2: Quarantine the corrupted DB file so forensic recovery remains possible.
        corrupt_bak = self.db_path.parent / f"{self.db_path.name}.corrupt_{ts}"
        try:
            self.db_path.replace(corrupt_bak)
        except OSError:
            shutil.copy2(self.db_path, corrupt_bak)
            self.db_path.unlink(missing_ok=True)
        for sidecar in (wal_path, shm_path):
            sidecar.unlink(missing_ok=True)

        # Step 3: Automatically restore the newest verified healthy backup (*.db or *.db.gz)
        restored = self._restore_from_backups_dir(backups_dir, self.db_path)
        if restored is not None:
            print(
                f"[AUTO-HEAL] Corrupted DB quarantined to {corrupt_bak.name}; "
                f"automatically restored healthy backup {restored.name}.",
                flush=True,
            )
            return

        print(
            f"[AUTO-HEAL] Corrupted DB quarantined to {corrupt_bak.name}; initializing fresh database.",
            flush=True,
        )

    def close_pooled_connections(self) -> None:
        """Checkpoint WAL and close all thread-local pooled SQLite handles cleanly on shutdown/restore."""
        shared_pool.close_all(self.db_path)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        with shared_pool.connect(self.db_path) as conn:
            yield conn

    @contextmanager
    def write_tx(self) -> Iterator[sqlite3.Connection]:
        with shared_pool.write_tx(self.db_path) as conn:
            yield conn

    @staticmethod
    def _ensure_chunks_fts(conn: sqlite3.Connection) -> None:
        exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='chunks_fts'"
        ).fetchone()
        if exists:
            return
        if supports_contentless_fts5():
            conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
                    content,
                    heading,
                    search_tokens,
                    content='',
                    contentless_delete=1,
                    tokenize='unicode61'
                )
                """
            )
        else:
            conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
                    content,
                    heading,
                    search_tokens,
                    doc_id UNINDEXED,
                    notebook_id UNINDEXED,
                    chunk_id UNINDEXED,
                    tokenize='unicode61'
                )
                """
            )

    def _init_schema(self) -> None:
        with self.write_tx() as conn:
            conn.executescript(SCHEMA_SQL)
            self._ensure_chunks_fts(conn)
            # Safe idempotent column migrations for pre-existing DBs
            nb_cols = {r["name"] for r in conn.execute("PRAGMA table_info(notebooks)").fetchall()}
            if "corpus_seq" not in nb_cols:
                conn.execute("ALTER TABLE notebooks ADD COLUMN corpus_seq INTEGER NOT NULL DEFAULT 0")

            doc_cols = {r["name"] for r in conn.execute("PRAGMA table_info(documents)").fetchall()}
            if "is_pinned_default" not in doc_cols:
                conn.execute("ALTER TABLE documents ADD COLUMN is_pinned_default INTEGER NOT NULL DEFAULT 0")
                # Pin high-priority core church books by default on first upgrade
                conn.execute("UPDATE documents SET is_pinned_default = 1 WHERE priority >= 70")
            if "tags_json" not in doc_cols:
                conn.execute("ALTER TABLE documents ADD COLUMN tags_json TEXT NOT NULL DEFAULT '[]'")
            if "folder_id" not in doc_cols:
                conn.execute("ALTER TABLE documents ADD COLUMN folder_id TEXT NOT NULL DEFAULT ''")
            if "sort_order" not in doc_cols:
                conn.execute("ALTER TABLE documents ADD COLUMN sort_order INTEGER NOT NULL DEFAULT 0")
                # Seed sequential sort_order per notebook preserving priority/created order
                nb_rows = conn.execute("SELECT DISTINCT notebook_id FROM documents").fetchall()
                for nbr in nb_rows:
                    d_rows = conn.execute(
                        "SELECT id FROM documents WHERE notebook_id = ? ORDER BY priority DESC, created_at ASC",
                        (nbr["notebook_id"],),
                    ).fetchall()
                    for idx, dr in enumerate(d_rows):
                        conn.execute(
                            "UPDATE documents SET sort_order = ? WHERE id = ?",
                            ((idx + 1) * 10, dr["id"]),
                        )
            for col_name, col_ddl in (
                ("content_hash", "TEXT NOT NULL DEFAULT ''"),
                ("effective_from", "TEXT NOT NULL DEFAULT ''"),
                ("effective_to", "TEXT NOT NULL DEFAULT ''"),
                ("superseded_by", "TEXT NOT NULL DEFAULT ''"),
                ("next_review_at", "TEXT NOT NULL DEFAULT ''"),
                ("page_offset", "INTEGER NOT NULL DEFAULT 0"),
            ):
                if col_name not in doc_cols:
                    conn.execute(f"ALTER TABLE documents ADD COLUMN {col_name} {col_ddl}")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_docs_content_hash ON documents(notebook_id, content_hash)")

            page_cols = {r["name"] for r in conn.execute("PRAGMA table_info(pages)").fetchall()}
            if "ocr_bboxes_json" not in page_cols:
                conn.execute("ALTER TABLE pages ADD COLUMN ocr_bboxes_json TEXT NOT NULL DEFAULT '[]'")

            ref_cols = {r["name"] for r in conn.execute("PRAGMA table_info(chunk_refs)").fetchall()}
            if "is_proviso" not in ref_cols:
                conn.execute("ALTER TABLE chunk_refs ADD COLUMN is_proviso INTEGER NOT NULL DEFAULT 0")

            sess_cols = {r["name"] for r in conn.execute("PRAGMA table_info(chat_sessions)").fetchall()}
            if "owner_id" not in sess_cols:
                conn.execute("ALTER TABLE chat_sessions ADD COLUMN owner_id TEXT NOT NULL DEFAULT ''")
            if "is_shared" not in sess_cols:
                conn.execute("ALTER TABLE chat_sessions ADD COLUMN is_shared INTEGER NOT NULL DEFAULT 1")
            if "group_id" not in sess_cols:
                conn.execute("ALTER TABLE chat_sessions ADD COLUMN group_id TEXT NOT NULL DEFAULT ''")
            msg_cols = {r["name"] for r in conn.execute("PRAGMA table_info(chat_messages)").fetchall()}
            if "verification_json" not in msg_cols:
                conn.execute("ALTER TABLE chat_messages ADD COLUMN verification_json TEXT NOT NULL DEFAULT '{}'")
            if "author_label" not in msg_cols:
                conn.execute("ALTER TABLE chat_messages ADD COLUMN author_label TEXT NOT NULL DEFAULT ''")
            if "author_owner_id" not in msg_cols:
                conn.execute("ALTER TABLE chat_messages ADD COLUMN author_owner_id TEXT NOT NULL DEFAULT ''")
            chunk_cols = {r["name"] for r in conn.execute("PRAGMA table_info(chunks)").fetchall()}
            if "parent_key" not in chunk_cols:
                conn.execute("ALTER TABLE chunks ADD COLUMN parent_key TEXT NOT NULL DEFAULT ''")
            if "context_header" not in chunk_cols:
                conn.execute("ALTER TABLE chunks ADD COLUMN context_header TEXT NOT NULL DEFAULT ''")
            if "parent_content" not in chunk_cols:
                conn.execute("ALTER TABLE chunks ADD COLUMN parent_content TEXT NOT NULL DEFAULT ''")
            if "chunk_type" not in chunk_cols:
                conn.execute("ALTER TABLE chunks ADD COLUMN chunk_type TEXT NOT NULL DEFAULT 'clause'")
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

    def ensure_default_notebook(self) -> dict[str, Any]:
        nb = self.get_notebook(DEFAULT_NOTEBOOK_ID)
        if nb:
            return nb
        return self.create_notebook(
            notebook_id=DEFAULT_NOTEBOOK_ID,
            name=DEFAULT_NOTEBOOK_NAME,
            description=DEFAULT_NOTEBOOK_DESC,
            system_rules=DEFAULT_SYSTEM_RULES,
            hierarchy=DEFAULT_HIERARCHY,
        )

    # ---- Settings ----
    def get_setting(self, key: str, default: str | None = None) -> str | None:
        with self.connect() as conn:
            row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
            return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self.write_tx() as conn:
            conn.execute(
                "INSERT INTO app_settings(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    # ---- Notebooks ----
    def list_notebooks(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT n.*,
                       (SELECT COUNT(*) FROM documents d WHERE d.notebook_id = n.id) AS doc_count,
                       (SELECT COUNT(*) FROM forms_catalog f WHERE f.notebook_id = n.id) AS form_count
                FROM notebooks n
                ORDER BY CASE WHEN n.id = ? THEN 0 ELSE 1 END, n.created_at ASC
                """,
                (DEFAULT_NOTEBOOK_ID,),
            ).fetchall()
            return [self._row_to_notebook(r) for r in rows]

    def get_notebook(self, notebook_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT n.*,
                       (SELECT COUNT(*) FROM documents d WHERE d.notebook_id = n.id) AS doc_count,
                       (SELECT COUNT(*) FROM forms_catalog f WHERE f.notebook_id = n.id) AS form_count
                FROM notebooks n WHERE n.id = ?
                """,
                (notebook_id,),
            ).fetchone()
            return self._row_to_notebook(row) if row else None

    def create_notebook(
        self,
        notebook_id: str,
        name: str,
        description: str = "",
        system_rules: str = "",
        hierarchy: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        ts = now_iso()
        rules = system_rules.strip() or (
            "반드시 제공된 [근거 자료] 안에서만 답변하세요. "
            "자료에 없는 내용은 지어내지 말고 '제공된 자료에서 해당 정보를 찾을 수 없습니다.'라고 명확히 답하세요. "
            "근거가 있다면 실무적으로 이해하기 쉽게 정리하고 정확한 출처(문서명, 페이지/항목)를 밝히세요."
        )
        with self.write_tx() as conn:
            conn.execute(
                """
                INSERT INTO notebooks(id, name, description, system_rules, hierarchy_json, corpus_seq, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 0, ?, ?)
                """,
                (notebook_id, name, description, rules, json.dumps(hierarchy or [], ensure_ascii=False), ts, ts),
            )
            append_sync_log(conn, notebook_id, "notebook", notebook_id, "create", {"name": name})
        return self.get_notebook(notebook_id)  # type: ignore[return-value]

    def update_notebook(
        self,
        notebook_id: str,
        name: str | None = None,
        description: str | None = None,
        system_rules: str | None = None,
        hierarchy: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any] | None:
        existing = self.get_notebook(notebook_id)
        if not existing:
            return None
        with self.write_tx() as conn:
            conn.execute(
                """
                UPDATE notebooks
                SET name = ?, description = ?, system_rules = ?, hierarchy_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    name if name is not None else existing["name"],
                    description if description is not None else existing["description"],
                    system_rules if system_rules is not None else existing["system_rules"],
                    json.dumps(hierarchy if hierarchy is not None else existing["hierarchy"], ensure_ascii=False),
                    now_iso(),
                    notebook_id,
                ),
            )
            bump_corpus_seq(conn, notebook_id)
            append_sync_log(conn, notebook_id, "notebook", notebook_id, "update", {})
        return self.get_notebook(notebook_id)

    def delete_notebook(self, notebook_id: str) -> bool:
        with self.write_tx() as conn:
            fts_delete_by_notebook(conn, notebook_id)
            cur = conn.execute("DELETE FROM notebooks WHERE id = ?", (notebook_id,))
            if cur.rowcount > 0:
                append_sync_log(conn, "global", "notebook", notebook_id, "delete", {})
            return cur.rowcount > 0

    def _row_to_notebook(self, row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["hierarchy"] = json.loads(d.pop("hierarchy_json", "[]") or "[]")
        return d

    # ---- Documents ----
    def upsert_document(self, doc: dict[str, Any]) -> None:
        with self.write_tx() as conn:
            existing = conn.execute(
                "SELECT folder_id, sort_order, content_hash, effective_from, effective_to, "
                "superseded_by, next_review_at, page_offset FROM documents WHERE id = ?",
                (doc["id"],),
            ).fetchone()
            folder_id = (
                str(doc["folder_id"])
                if "folder_id" in doc and doc["folder_id"] is not None
                else (str(existing["folder_id"]) if existing else "")
            )
            if "sort_order" in doc and doc["sort_order"] is not None:
                sort_order = int(doc["sort_order"])
            elif existing is not None:
                sort_order = int(existing["sort_order"] or 0)
            else:
                mx = conn.execute(
                    "SELECT COALESCE(MAX(sort_order), 0) AS mx FROM documents WHERE notebook_id = ?",
                    (doc["notebook_id"],),
                ).fetchone()
                sort_order = int(mx["mx"] or 0) + 10

            content_hash = (
                str(doc["content_hash"])
                if "content_hash" in doc and doc["content_hash"] is not None
                else (str(existing["content_hash"]) if existing else "")
            )
            effective_from = (
                str(doc["effective_from"])
                if "effective_from" in doc and doc["effective_from"] is not None
                else (str(existing["effective_from"]) if existing else "")
            )
            effective_to = (
                str(doc["effective_to"])
                if "effective_to" in doc and doc["effective_to"] is not None
                else (str(existing["effective_to"]) if existing else "")
            )
            superseded_by = (
                str(doc["superseded_by"])
                if "superseded_by" in doc and doc["superseded_by"] is not None
                else (str(existing["superseded_by"]) if existing else "")
            )
            next_review_at = (
                str(doc["next_review_at"])
                if "next_review_at" in doc and doc["next_review_at"] is not None
                else (str(existing["next_review_at"]) if existing else "")
            )
            page_offset = (
                int(doc["page_offset"])
                if "page_offset" in doc and doc["page_offset"] is not None
                else (int(existing["page_offset"] or 0) if existing else 0)
            )

            conn.execute(
                """
                INSERT INTO documents(
                    id, notebook_id, title, original_filename, stored_path, file_type,
                    category, priority, folder_id, sort_order, page_count, ocr_pages,
                    total_chars, status, error_msg, content_hash, effective_from, effective_to,
                    superseded_by, next_review_at, page_offset, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    title=excluded.title,
                    original_filename=excluded.original_filename,
                    stored_path=excluded.stored_path,
                    file_type=excluded.file_type,
                    category=excluded.category,
                    priority=excluded.priority,
                    folder_id=excluded.folder_id,
                    sort_order=excluded.sort_order,
                    page_count=excluded.page_count,
                    ocr_pages=excluded.ocr_pages,
                    total_chars=excluded.total_chars,
                    status=excluded.status,
                    error_msg=excluded.error_msg,
                    content_hash=excluded.content_hash,
                    effective_from=excluded.effective_from,
                    effective_to=excluded.effective_to,
                    superseded_by=excluded.superseded_by,
                    next_review_at=excluded.next_review_at,
                    page_offset=excluded.page_offset
                """,
                (
                    doc["id"],
                    doc["notebook_id"],
                    doc["title"],
                    doc["original_filename"],
                    doc["stored_path"],
                    doc["file_type"],
                    doc.get("category", "일반 자료"),
                    doc.get("priority", 50),
                    folder_id,
                    sort_order,
                    doc.get("page_count", 0),
                    doc.get("ocr_pages", 0),
                    doc.get("total_chars", 0),
                    doc.get("status", "ready"),
                    doc.get("error_msg", ""),
                    content_hash,
                    effective_from,
                    effective_to,
                    superseded_by,
                    next_review_at,
                    page_offset,
                    doc.get("created_at") or now_iso(),
                ),
            )
            if doc.get("status", "ready") == "ready":
                bump_corpus_seq(conn, doc["notebook_id"])
                append_sync_log(conn, doc["notebook_id"], "document", doc["id"], "upsert", {"title": doc["title"]})

    def list_documents(self, notebook_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT d.*,
                       (SELECT COUNT(*) FROM chunks c WHERE c.doc_id = d.id) AS chunk_count,
                       (SELECT COUNT(*) FROM forms_catalog f WHERE f.doc_id = d.id) AS form_count
                FROM documents d
                WHERE d.notebook_id = ?
                ORDER BY d.sort_order ASC, d.priority DESC, d.created_at ASC
                """,
                (notebook_id,),
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["stored_path"] = resolve_stored_path(d.get("stored_path", ""), d.get("notebook_id"))
                d["tags"] = json.loads(d.pop("tags_json", "[]") or "[]")
                d["is_pinned_default"] = int(d.get("is_pinned_default", 0) or 0)
                d["folder_id"] = str(d.get("folder_id", "") or "")
                d["sort_order"] = int(d.get("sort_order", 0) or 0)
                out.append(d)
            return out

    def get_document(self, doc_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
            if not row:
                return None
            d = dict(row)
            d["stored_path"] = resolve_stored_path(d.get("stored_path", ""), d.get("notebook_id"))
            d["tags"] = json.loads(d.pop("tags_json", "[]") or "[]")
            d["is_pinned_default"] = int(d.get("is_pinned_default", 0) or 0)
            d["folder_id"] = str(d.get("folder_id", "") or "")
            d["sort_order"] = int(d.get("sort_order", 0) or 0)
            return d

    def update_document_library_meta(
        self,
        doc_id: str,
        is_pinned_default: bool | None = None,
        tags: list[str] | None = None,
    ) -> dict[str, Any] | None:
        existing = self.get_document(doc_id)
        if not existing:
            return None
        new_pin = int(bool(is_pinned_default)) if is_pinned_default is not None else int(existing.get("is_pinned_default", 0))
        new_tags = [str(t).strip()[:24] for t in tags if str(t).strip()][:12] if tags is not None else existing.get("tags", [])
        with self.write_tx() as conn:
            conn.execute(
                "UPDATE documents SET is_pinned_default = ?, tags_json = ? WHERE id = ?",
                (new_pin, json.dumps(new_tags, ensure_ascii=False), doc_id),
            )
            append_sync_log(conn, existing["notebook_id"], "document", doc_id, "meta", {"tags": new_tags})
        return self.get_document(doc_id)

    def delete_document(self, doc_id: str) -> bool:
        with self.write_tx() as conn:
            row = conn.execute("SELECT notebook_id FROM documents WHERE id = ?", (doc_id,)).fetchone()
            nb_id = str(row["notebook_id"]) if row else ""
            fts_delete_by_doc(conn, doc_id)
            cur = conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
            if cur.rowcount > 0 and nb_id:
                bump_corpus_seq(conn, nb_id)
                append_sync_log(conn, nb_id, "document", doc_id, "delete", {})
            return cur.rowcount > 0

    def replace_document_content(
        self,
        doc_id: str,
        notebook_id: str,
        pages: list[dict[str, Any]],
        chunks: list[dict[str, Any]],
    ) -> None:
        with self.write_tx() as conn:
            fts_delete_by_doc(conn, doc_id)
            conn.execute("DELETE FROM pages WHERE doc_id = ?", (doc_id,))
            conn.execute("DELETE FROM chunk_refs WHERE doc_id = ?", (doc_id,))
            conn.execute("DELETE FROM chunk_parents WHERE doc_id = ?", (doc_id,))
            conn.execute("DELETE FROM chunks WHERE doc_id = ?", (doc_id,))

            conn.executemany(
                """
                INSERT INTO pages(doc_id, notebook_id, page_no, text, is_ocr, has_table, has_form, ocr_bboxes_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        doc_id,
                        notebook_id,
                        p["page_no"],
                        p["text"],
                        int(bool(p.get("is_ocr"))),
                        int(bool(p.get("has_table"))),
                        int(bool(p.get("has_form"))),
                        p.get("ocr_bboxes_json")
                        if isinstance(p.get("ocr_bboxes_json"), str)
                        else json.dumps(p.get("ocr_bboxes") or [], ensure_ascii=False),
                    )
                    for p in pages
                ],
            )

            parent_map: dict[str, str] = {}
            for ch in chunks:
                ctx_hdr = ch.get("context_header", "") or ""
                heading = ch.get("heading", "") or ""
                sec_path = ch.get("section_path", "") or ""
                content = ch["content"]
                parent_key = ch.get("parent_key", "") or ""
                raw_parent = ch.get("parent_content", "") or ""
                useful_parent = (
                    raw_parent
                    if (len(raw_parent) > len(content) + 60 and len(raw_parent) <= 4000)
                    else ""
                )
                inline_parent = ""
                if useful_parent:
                    if parent_key:
                        if len(useful_parent) > len(parent_map.get(parent_key, "")):
                            parent_map[parent_key] = useful_parent
                    else:
                        inline_parent = useful_parent
                chunk_type = ch.get("chunk_type", "clause") or "clause"

                tok = build_search_tokens(f"{ctx_hdr} {heading} {sec_path} {content}")
                cur = conn.execute(
                    """
                    INSERT INTO chunks(
                        doc_id, notebook_id, page_start, page_end, heading, section_path,
                        content, search_tokens, char_len, parent_key, context_header, parent_content, chunk_type
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        doc_id,
                        notebook_id,
                        ch["page_start"],
                        ch["page_end"],
                        heading,
                        sec_path,
                        content,
                        "",  # Full search tokens live exclusively in chunks_fts (eliminates ~20MB duplicate text)
                        len(content),
                        parent_key,
                        ctx_hdr,
                        inline_parent,
                        chunk_type,
                    ),
                )
                chunk_id = cur.lastrowid
                fts_content = f"{ctx_hdr}\n{content}".strip() if ctx_hdr else content
                fts_heading = f"{heading} {sec_path}".strip()
                fts_insert_chunk(
                    conn,
                    int(chunk_id),
                    fts_content,
                    fts_heading,
                    tok,
                    doc_id,
                    notebook_id,
                )
                # Populate Legal Cross-Reference Graph edges
                self_art_m = re.search(r"제\s*\d+\s*조(?:\s*의\s*\d+)?", heading)
                self_art = self_art_m.group(0) if self_art_m else ""
                refs = extract_legal_references(content, self_article=self_art)
                if refs:
                    conn.executemany(
                        """
                        INSERT INTO chunk_refs(source_chunk_id, doc_id, notebook_id, ref_type, ref_target, target_doc_hint, is_proviso)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        [
                            (
                                chunk_id,
                                doc_id,
                                notebook_id,
                                r["ref_type"],
                                r["ref_target"],
                                r["target_doc_hint"],
                                1 if (chunk_type == "proviso" or "다만" in content or "단," in content) else 0,
                            )
                            for r in refs
                        ],
                    )
            if parent_map:
                conn.executemany(
                    "INSERT OR REPLACE INTO chunk_parents(doc_id, parent_key, content) VALUES (?, ?, ?)",
                    [(doc_id, pk, ptxt) for pk, ptxt in parent_map.items()],
                )
            bump_corpus_seq(conn, notebook_id)
            append_sync_log(conn, notebook_id, "document", doc_id, "content_replaced", {"chunks": len(chunks), "pages": len(pages)})

    # ---- v4.0 / v12.0 Corpus Sequence, Fingerprint, Legal Cross-References & Embeddings ----
    def get_corpus_seq(self, notebook_id: str) -> int:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT corpus_seq FROM notebooks WHERE id = ?",
                (notebook_id,),
            ).fetchone()
            return int(row[0]) if row and row[0] is not None else 0

    def get_corpus_fingerprint(self, notebook_id: str) -> str:
        with self.connect() as conn:
            seq_row = conn.execute("SELECT corpus_seq FROM notebooks WHERE id = ?", (notebook_id,)).fetchone()
            seq = int(seq_row[0]) if seq_row and seq_row[0] is not None else 0
            d = conn.execute(
                "SELECT COUNT(*) AS cnt, COALESCE(SUM(total_chars), 0) AS chars, COALESCE(MAX(created_at), '') AS mx "
                "FROM documents WHERE notebook_id = ? AND status = 'ready'",
                (notebook_id,),
            ).fetchone()
            return f"{seq}:{d['cnt']}:{d['chars']}:{d['mx']}"

    def get_chunk_refs_for_sources(self, chunk_ids: list[int]) -> list[dict[str, Any]]:
        if not chunk_ids:
            return []
        ph = ",".join("?" for _ in chunk_ids)
        with self.connect() as conn:
            rows = conn.execute(
                f"SELECT source_chunk_id, doc_id, ref_type, ref_target, target_doc_hint, is_proviso "
                f"FROM chunk_refs WHERE source_chunk_id IN ({ph})",
                chunk_ids,
            ).fetchall()
            return [dict(r) for r in rows]

    def get_chunks_by_ids(self, chunk_ids: list[int]) -> list[dict[str, Any]]:
        if not chunk_ids:
            return []
        ph = ",".join("?" for _ in chunk_ids)
        with self.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT c.id, c.doc_id, c.page_start, c.page_end, c.heading, c.section_path, c.content,
                       c.parent_key, c.context_header,
                       COALESCE(NULLIF(cp.content, ''), c.parent_content) AS parent_content,
                       c.chunk_type
                FROM chunks c
                LEFT JOIN chunk_parents cp ON cp.doc_id = c.doc_id AND cp.parent_key = c.parent_key
                WHERE c.id IN ({ph})
                """,
                chunk_ids,
            ).fetchall()
            return [dict(r) for r in rows]

    def get_embedding_coverage(self, notebook_id: str, model_id: str) -> tuple[int, int]:
        with self.connect() as conn:
            tot = conn.execute("SELECT COUNT(*) FROM chunks WHERE notebook_id = ?", (notebook_id,)).fetchone()[0]
            emb = conn.execute(
                """
                SELECT COUNT(*) FROM chunk_embeddings e
                JOIN chunks c ON c.id = e.chunk_id
                WHERE c.notebook_id = ? AND e.model_id = ?
                """,
                (notebook_id, model_id),
            ).fetchone()[0]
            return int(emb), int(tot)

    def get_embeddings_fingerprint(self, notebook_id: str, model_id: str) -> str:
        with self.connect() as conn:
            r = conn.execute(
                """
                SELECT COUNT(*) AS cnt, COALESCE(MAX(e.chunk_id), 0) AS mx
                FROM chunk_embeddings e
                JOIN chunks c ON c.id = e.chunk_id
                WHERE c.notebook_id = ? AND e.model_id = ?
                """,
                (notebook_id, model_id),
            ).fetchone()
            return f"{r['cnt']}:{r['mx']}"

    def load_notebook_embeddings(self, notebook_id: str, model_id: str) -> list[tuple[int, bytes]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT e.chunk_id, e.vec
                FROM chunk_embeddings e
                JOIN chunks c ON c.id = e.chunk_id
                WHERE c.notebook_id = ? AND e.model_id = ?
                ORDER BY e.chunk_id ASC
                """,
                (notebook_id, model_id),
            ).fetchall()
            return [(int(r[0]), bytes(r[1])) for r in rows]

    def get_chunk_ids_for_docs(self, notebook_id: str, doc_ids: list[str]) -> set[int]:
        if not doc_ids:
            return set()
        ph = ",".join("?" for _ in doc_ids)
        with self.connect() as conn:
            rows = conn.execute(
                f"SELECT id FROM chunks WHERE notebook_id = ? AND doc_id IN ({ph})",
                [notebook_id, *doc_ids],
            ).fetchall()
            return {int(r[0]) for r in rows}

    def list_chunks_missing_embeddings(self, notebook_id: str, model_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT c.id, c.context_header, c.heading, c.content
                FROM chunks c
                LEFT JOIN chunk_embeddings e ON e.chunk_id = c.id AND e.model_id = ?
                WHERE c.notebook_id = ? AND e.chunk_id IS NULL
                ORDER BY c.id ASC
                """,
                (model_id, notebook_id),
            ).fetchall()
            return [dict(r) for r in rows]

    def upsert_chunk_embeddings(self, rows: list[tuple[int, str, int, bytes]]) -> None:
        if not rows:
            return
        with self.write_tx() as conn:
            conn.executemany(
                """
                INSERT INTO chunk_embeddings(chunk_id, model_id, dim, vec)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(chunk_id) DO UPDATE SET
                    model_id = excluded.model_id,
                    dim = excluded.dim,
                    vec = excluded.vec
                """,
                rows,
            )

    def clear_embeddings(self) -> None:
        with self.write_tx() as conn:
            conn.execute("DELETE FROM chunk_embeddings")

    def get_engine_stats(self, notebook_id: str) -> dict[str, int]:
        with self.connect() as conn:
            docs = int(
                conn.execute(
                    "SELECT COUNT(*) FROM documents WHERE notebook_id = ? AND status = 'ready'",
                    (notebook_id,),
                ).fetchone()[0]
            )
            chunks = int(
                conn.execute("SELECT COUNT(*) FROM chunks WHERE notebook_id = ?", (notebook_id,)).fetchone()[0]
            )
            parents = int(
                conn.execute(
                    "SELECT COUNT(DISTINCT doc_id || ':' || parent_key) FROM chunks "
                    "WHERE notebook_id = ? AND parent_key != ''",
                    (notebook_id,),
                ).fetchone()[0]
            )
            xrefs = int(
                conn.execute("SELECT COUNT(*) FROM chunk_refs WHERE notebook_id = ?", (notebook_id,)).fetchone()[0]
            )
            tables = int(
                conn.execute(
                    "SELECT COUNT(*) FROM chunks WHERE notebook_id = ? AND chunk_type = 'table'",
                    (notebook_id,),
                ).fetchone()[0]
            )
            forms = int(
                conn.execute("SELECT COUNT(*) FROM forms_catalog WHERE notebook_id = ?", (notebook_id,)).fetchone()[0]
            )
            return {
                "documents": docs,
                "chunks": chunks,
                "parent_articles": parents,
                "cross_refs": xrefs,
                "structured_tables": tables,
                "forms": forms,
            }

    def get_page_text(self, doc_id: str, page_no: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM pages WHERE doc_id = ? AND page_no = ?",
                (doc_id, page_no),
            ).fetchone()
            return dict(row) if row else None

    def get_document_pages(self, doc_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM pages WHERE doc_id = ? ORDER BY page_no ASC",
                (doc_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    # ---- Forms Catalog ----
    def replace_document_forms(self, doc_id: str, notebook_id: str, forms: list[dict[str, Any]]) -> None:
        with self.write_tx() as conn:
            conn.execute("DELETE FROM forms_catalog WHERE doc_id = ?", (doc_id,))
            ts = now_iso()
            conn.executemany(
                """
                INSERT INTO forms_catalog(
                    id, doc_id, notebook_id, title, category, form_type,
                    page_start, page_end, has_table, sample_text, fields_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        f["id"],
                        doc_id,
                        notebook_id,
                        f["title"],
                        f.get("category", "서식"),
                        f.get("form_type", "form"),
                        f["page_start"],
                        f["page_end"],
                        int(bool(f.get("has_table"))),
                        f.get("sample_text", ""),
                        json.dumps(f.get("fields", []), ensure_ascii=False),
                        ts,
                    )
                    for f in forms
                ],
            )
            bump_corpus_seq(conn, notebook_id)
            append_sync_log(conn, notebook_id, "forms", doc_id, "replace", {"count": len(forms)})

    def upsert_document_forms(self, doc_id: str, notebook_id: str, forms: list[dict[str, Any]]) -> int:
        if not forms:
            return 0
        with self.write_tx() as conn:
            ts = now_iso()
            conn.executemany(
                """
                INSERT INTO forms_catalog(
                    id, doc_id, notebook_id, title, category, form_type,
                    page_start, page_end, has_table, sample_text, fields_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    doc_id = excluded.doc_id,
                    notebook_id = excluded.notebook_id,
                    title = excluded.title,
                    category = excluded.category,
                    form_type = excluded.form_type,
                    page_start = excluded.page_start,
                    page_end = excluded.page_end,
                    has_table = excluded.has_table,
                    sample_text = excluded.sample_text,
                    fields_json = excluded.fields_json
                """,
                [
                    (
                        f["id"],
                        doc_id,
                        notebook_id,
                        f["title"],
                        f.get("category", "표준 서식"),
                        f.get("form_type", "form"),
                        f["page_start"],
                        f["page_end"],
                        int(bool(f.get("has_table", True))),
                        f.get("sample_text", ""),
                        json.dumps(f.get("fields", []), ensure_ascii=False),
                        ts,
                    )
                    for f in forms
                ],
            )
            bump_corpus_seq(conn, notebook_id)
            return len(forms)

    def list_forms(
        self,
        notebook_id: str,
        query: str = "",
        doc_ids: list[str] | None = None,
        include_paths: bool = True,
    ) -> list[dict[str, Any]]:
        with self.connect() as conn:
            sql = """
                SELECT f.*, d.title AS doc_title, d.file_type AS doc_file_type, d.stored_path AS doc_path
                FROM forms_catalog f
                JOIN documents d ON d.id = f.doc_id
                WHERE f.notebook_id = ?
            """
            params: list[Any] = [notebook_id]
            if doc_ids:
                placeholders = ",".join("?" for _ in doc_ids)
                sql += f" AND f.doc_id IN ({placeholders})"
                params.extend(doc_ids)
            if query.strip():
                sql += " AND (f.title LIKE ? OR f.category LIKE ? OR f.sample_text LIKE ?)"
                q = f"%{query.strip()}%"
                params.extend([q, q, q])
            sql += " ORDER BY d.priority DESC, f.page_start ASC"
            rows = conn.execute(sql, params).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["fields"] = json.loads(d.pop("fields_json", "[]") or "[]")
                if include_paths:
                    d["doc_path"] = resolve_stored_path(d.get("doc_path", ""), d.get("notebook_id"))
                out.append(d)
            return out

    def get_form(self, form_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT f.*, d.title AS doc_title, d.file_type AS doc_file_type, d.stored_path AS doc_path
                FROM forms_catalog f
                JOIN documents d ON d.id = f.doc_id
                WHERE f.id = ?
                """,
                (form_id,),
            ).fetchone()
            if not row:
                return None
            d = dict(row)
            d["fields"] = json.loads(d.pop("fields_json", "[]") or "[]")
            d["doc_path"] = resolve_stored_path(d.get("doc_path", ""), d.get("notebook_id"))
            return d

    # ---- Chat History (Private + Group Collaborative + Team-Shared) ----
    def create_session(
        self,
        session_id: str,
        notebook_id: str,
        user_label: str = "팀원",
        title: str = "새 대화",
        owner_id: str = "",
        is_shared: bool = False,
        group_id: str = "",
    ) -> dict[str, Any]:
        ts = now_iso()
        with self.write_tx() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO chat_sessions(id, notebook_id, user_label, owner_id, is_shared, group_id, title, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (session_id, notebook_id, user_label, owner_id, int(bool(is_shared)), group_id or "", title, ts, ts),
            )
            row = conn.execute("SELECT * FROM chat_sessions WHERE id = ?", (session_id,)).fetchone()
            return dict(row)

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT s.*, COALESCE(g.name, '') AS group_name
                FROM chat_sessions s
                LEFT JOIN collab_groups g ON g.id = s.group_id
                WHERE s.id = ?
                """,
                (session_id,),
            ).fetchone()
            return dict(row) if row else None

    def list_sessions(
        self,
        notebook_id: str,
        owner_id: str = "",
        is_admin: bool = False,
        limit: int = 80,
    ) -> list[dict[str, Any]]:
        group_ids = list(self.get_user_group_ids(owner_id)) if owner_id else []
        with self.connect() as conn:
            if is_admin:
                rows = conn.execute(
                    """
                    SELECT s.*,
                           COALESCE(g.name, '') AS group_name,
                           (SELECT COUNT(*) FROM chat_messages m WHERE m.session_id = s.id) AS message_count
                    FROM chat_sessions s
                    LEFT JOIN collab_groups g ON g.id = s.group_id
                    WHERE s.notebook_id = ?
                      AND (s.is_shared = 1 OR s.group_id != '' OR s.owner_id = '' OR s.owner_id = ?)
                    ORDER BY CASE WHEN s.group_id != '' THEN 0 WHEN s.is_shared = 1 THEN 1 ELSE 2 END, s.updated_at DESC
                    LIMIT ?
                    """,
                    (notebook_id, owner_id, limit),
                ).fetchall()
            elif group_ids:
                ph = ",".join("?" for _ in group_ids)
                rows = conn.execute(
                    f"""
                    SELECT s.*,
                           COALESCE(g.name, '') AS group_name,
                           (SELECT COUNT(*) FROM chat_messages m WHERE m.session_id = s.id) AS message_count
                    FROM chat_sessions s
                    LEFT JOIN collab_groups g ON g.id = s.group_id
                    WHERE s.notebook_id = ?
                      AND (s.is_shared = 1 OR s.owner_id = ? OR s.group_id IN ({ph}))
                    ORDER BY CASE WHEN s.group_id != '' THEN 0 WHEN s.is_shared = 1 THEN 1 ELSE 2 END, s.updated_at DESC
                    LIMIT ?
                    """,
                    (notebook_id, owner_id, *group_ids, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT s.*,
                           COALESCE(g.name, '') AS group_name,
                           (SELECT COUNT(*) FROM chat_messages m WHERE m.session_id = s.id) AS message_count
                    FROM chat_sessions s
                    LEFT JOIN collab_groups g ON g.id = s.group_id
                    WHERE s.notebook_id = ?
                      AND (s.is_shared = 1 OR s.owner_id = ?)
                    ORDER BY s.is_shared DESC, s.updated_at DESC
                    LIMIT ?
                    """,
                    (notebook_id, owner_id, limit),
                ).fetchall()
            return [dict(r) for r in rows]

    def update_session(
        self,
        session_id: str,
        title: str | None = None,
        is_shared: bool | None = None,
        group_id: str | None = None,
    ) -> dict[str, Any] | None:
        existing = self.get_session(session_id)
        if not existing:
            return None
        new_title = title.strip()[:80] if title is not None and title.strip() else existing["title"]
        new_group = group_id.strip() if group_id is not None else str(existing.get("group_id") or "")
        if new_group:
            # Group-scoped chat should not simultaneously be leaked to non-members via team-wide flag
            new_shared = 0
        else:
            new_shared = int(bool(is_shared)) if is_shared is not None else int(existing.get("is_shared", 0))
        with self.write_tx() as conn:
            conn.execute(
                "UPDATE chat_sessions SET title = ?, is_shared = ?, group_id = ?, updated_at = ? WHERE id = ?",
                (new_title, new_shared, new_group, now_iso(), session_id),
            )
        return self.get_session(session_id)

    def rename_session(self, session_id: str, title: str) -> dict[str, Any] | None:
        return self.update_session(session_id, title=title)

    def delete_session(self, session_id: str) -> bool:
        with self.write_tx() as conn:
            cur = conn.execute("DELETE FROM chat_sessions WHERE id = ?", (session_id,))
            return cur.rowcount > 0

    def add_message(
        self,
        session_id: str,
        role: str,
        content: str,
        mode: str = "practical",
        citations: list[dict[str, Any]] | None = None,
        forms: list[dict[str, Any]] | None = None,
        verification: dict[str, Any] | None = None,
        provider: str = "",
        author_label: str = "",
        author_owner_id: str = "",
    ) -> int:
        ts = now_iso()
        with self.write_tx() as conn:
            cur = conn.execute(
                """
                INSERT INTO chat_messages(
                    session_id, role, content, mode, citations_json, forms_json,
                    verification_json, provider, author_label, author_owner_id, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    role,
                    content,
                    mode,
                    json.dumps(citations or [], ensure_ascii=False),
                    json.dumps(forms or [], ensure_ascii=False),
                    json.dumps(verification or {}, ensure_ascii=False),
                    provider,
                    author_label[:60],
                    author_owner_id[:48],
                    ts,
                ),
            )
            conn.execute("UPDATE chat_sessions SET updated_at = ? WHERE id = ?", (ts, session_id))
            return int(cur.lastrowid)

    def get_session_messages(self, session_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM chat_messages WHERE session_id = ? ORDER BY id ASC",
                (session_id,),
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["citations"] = json.loads(d.pop("citations_json", "[]") or "[]")
                d["forms"] = json.loads(d.pop("forms_json", "[]") or "[]")
                v_raw = d.pop("verification_json", "{}") or "{}"
                d["verification"] = json.loads(v_raw) if v_raw else {}
                out.append(d)
            return out

    # ---- Security Audit Logs ----
    def log_audit(
        self,
        event_type: str,
        actor_role: str = "",
        actor_label: str = "",
        client_ip: str = "",
        detail: str = "",
    ) -> None:
        if self.get_setting("audit_log_enabled", "1") != "1":
            return
        with self.write_tx() as conn:
            conn.execute(
                """
                INSERT INTO audit_logs(event_type, actor_role, actor_label, client_ip, detail, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (event_type, actor_role, actor_label, client_ip, detail[:300], now_iso()),
            )
            # Prune only every ~50 writes via indexed range delete (avoids anti-join full scan per action)
            cnt = getattr(self, "_audit_write_count", 0) + 1
            self._audit_write_count = cnt
            if cnt % 50 == 0:
                conn.execute(
                    "DELETE FROM audit_logs WHERE id < (SELECT id FROM audit_logs ORDER BY id DESC LIMIT 1 OFFSET 999)"
                )

    def list_audit_logs(self, limit: int = 80) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM audit_logs ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def clear_audit_logs(self) -> None:
        with self.write_tx() as conn:
            conn.execute("DELETE FROM audit_logs")

    # ---- Creator-Only Feedback / Bug / Improvement Reports ----
    def create_feedback(
        self,
        category: str,
        title: str,
        description: str,
        reporter_label: str = "사용자",
        reporter_role: str = "member",
        client_ip: str = "",
        device_info: str = "",
        app_version: str = "",
        context_info: str = "",
        relayed_remote: bool = False,
    ) -> dict[str, Any]:
        ts = now_iso()
        cat = category if category in ("bug", "ux", "feature", "doc") else "bug"
        with self.write_tx() as conn:
            cur = conn.execute(
                """
                INSERT INTO feedback_reports(
                    category, title, description, reporter_label, reporter_role,
                    client_ip, device_info, app_version, context_info,
                    status, creator_note, relayed_remote, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', '', ?, ?, ?)
                """,
                (
                    cat,
                    title.strip()[:160],
                    description.strip()[:5000],
                    reporter_label[:60],
                    reporter_role[:20],
                    client_ip[:60],
                    device_info[:300],
                    app_version[:40],
                    context_info[:500],
                    int(bool(relayed_remote)),
                    ts,
                    ts,
                ),
            )
            row = conn.execute("SELECT * FROM feedback_reports WHERE id = ?", (cur.lastrowid,)).fetchone()
            return dict(row)

    def list_feedback(self, status: str = "", limit: int = 200) -> list[dict[str, Any]]:
        with self.connect() as conn:
            if status in ("open", "reviewing", "resolved"):
                rows = conn.execute(
                    "SELECT * FROM feedback_reports WHERE status = ? ORDER BY id DESC LIMIT ?",
                    (status, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM feedback_reports ORDER BY id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return [dict(r) for r in rows]

    def update_feedback(
        self,
        feedback_id: int,
        status: str | None = None,
        creator_note: str | None = None,
        relayed_remote: bool | None = None,
    ) -> dict[str, Any] | None:
        with self.write_tx() as conn:
            row = conn.execute("SELECT * FROM feedback_reports WHERE id = ?", (feedback_id,)).fetchone()
            if not row:
                return None
            cur_d = dict(row)
            new_status = status if status in ("open", "reviewing", "resolved") else cur_d["status"]
            new_note = creator_note[:2000] if creator_note is not None else cur_d["creator_note"]
            new_relay = int(bool(relayed_remote)) if relayed_remote is not None else cur_d["relayed_remote"]
            conn.execute(
                "UPDATE feedback_reports SET status = ?, creator_note = ?, relayed_remote = ?, updated_at = ? WHERE id = ?",
                (new_status, new_note, new_relay, now_iso(), feedback_id),
            )
            out = conn.execute("SELECT * FROM feedback_reports WHERE id = ?", (feedback_id,)).fetchone()
            return dict(out) if out else None

    def delete_feedback(self, feedback_id: int) -> bool:
        with self.write_tx() as conn:
            cur = conn.execute("DELETE FROM feedback_reports WHERE id = ?", (feedback_id,))
            return cur.rowcount > 0

    def count_open_feedback(self) -> int:
        with self.connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS c FROM feedback_reports WHERE status != 'resolved'").fetchone()
            return int(row["c"]) if row else 0

    # ---- Member Directory, Group Creator Grants & Collaboration Groups ----
    def upsert_member(self, owner_id: str, label: str, role: str = "member") -> dict[str, Any]:
        oid = (owner_id or "").strip()[:48]
        if not oid:
            return {"owner_id": "", "label": label, "role": role, "can_create_group": int(role == "admin")}
        ts = now_iso()
        clean_label = (label or "교역자").strip()[:40]
        clean_role = "admin" if role == "admin" else "member"
        with self.write_tx() as conn:
            conn.execute(
                """
                INSERT INTO member_directory(owner_id, label, role, can_create_group, last_seen_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(owner_id) DO UPDATE SET
                    label = CASE
                        WHEN member_directory.role = 'admin' AND excluded.role != 'admin' THEN member_directory.label
                        WHEN excluded.label != '' THEN excluded.label
                        ELSE member_directory.label
                    END,
                    role = CASE
                        WHEN member_directory.role = 'admin' THEN 'admin'
                        ELSE excluded.role
                    END,
                    last_seen_at = excluded.last_seen_at
                """,
                (oid, clean_label, clean_role, 1 if clean_role == "admin" else 0, ts),
            )
            row = conn.execute("SELECT * FROM member_directory WHERE owner_id = ?", (oid,)).fetchone()
            return dict(row)

    def get_member(self, owner_id: str) -> dict[str, Any] | None:
        if not owner_id:
            return None
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM member_directory WHERE owner_id = ?", (owner_id,)).fetchone()
            return dict(row) if row else None

    def list_members(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT m.owner_id, m.label, m.role, m.can_create_group,
                       (CASE WHEN m.recovery_code_hash != '' THEN 1 ELSE 0 END) AS has_recovery_code,
                       m.last_seen_at,
                       (SELECT COUNT(*) FROM collab_group_members gm WHERE gm.owner_id = m.owner_id) AS group_count
                FROM member_directory m
                ORDER BY CASE WHEN m.role = 'admin' THEN 0 ELSE 1 END, m.last_seen_at DESC
                """
            ).fetchall()
            return [dict(r) for r in rows]

    def set_member_group_permission(self, owner_id: str, can_create_group: bool) -> dict[str, Any] | None:
        with self.write_tx() as conn:
            cur = conn.execute(
                "UPDATE member_directory SET can_create_group = ? WHERE owner_id = ?",
                (int(bool(can_create_group)), owner_id),
            )
            if cur.rowcount == 0:
                return None
            row = conn.execute(
                "SELECT owner_id, label, role, can_create_group, last_seen_at FROM member_directory WHERE owner_id = ?",
                (owner_id,),
            ).fetchone()
            return dict(row) if row else None

    def can_user_create_group(self, owner_id: str, role: str) -> bool:
        if role == "admin":
            return True
        m = self.get_member(owner_id)
        return bool(m and int(m.get("can_create_group", 0)) == 1)

    def set_member_recovery_hash(self, owner_id: str, code_hash: str) -> None:
        with self.write_tx() as conn:
            conn.execute(
                "UPDATE member_directory SET recovery_code_hash = ? WHERE owner_id = ?",
                (code_hash, owner_id),
            )

    def find_member_by_recovery_code(self, verifier: Any) -> dict[str, Any] | None:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM member_directory WHERE recovery_code_hash != ''"
            ).fetchall()
            for r in rows:
                d = dict(r)
                if verifier(d["recovery_code_hash"]):
                    return d
            return None

    @staticmethod
    def _gen_invite_code() -> str:
        import secrets as _sec
        alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
        return "".join(_sec.choice(alphabet) for _ in range(6))

    def create_group(
        self,
        name: str,
        description: str,
        creator_owner_id: str,
        creator_label: str,
    ) -> dict[str, Any]:
        import uuid as _uuid
        gid = "grp_" + _uuid.uuid4().hex[:10]
        ts = now_iso()
        with self.write_tx() as conn:
            code = self._gen_invite_code()
            for _ in range(10):
                exists = conn.execute("SELECT 1 FROM collab_groups WHERE invite_code = ?", (code,)).fetchone()
                if not exists:
                    break
                code = self._gen_invite_code()
            conn.execute(
                """
                INSERT INTO collab_groups(id, name, description, invite_code, created_by_owner_id, created_by_label, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (gid, name.strip()[:60], description.strip()[:300], code, creator_owner_id, creator_label[:40], ts, ts),
            )
            if creator_owner_id:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO collab_group_members(group_id, owner_id, member_label, role, joined_at)
                    VALUES (?, ?, ?, 'leader', ?)
                    """,
                    (gid, creator_owner_id, creator_label[:40], ts),
                )
        return self.get_group(gid)  # type: ignore[return-value]

    def get_group(self, group_id: str) -> dict[str, Any] | None:
        if not group_id:
            return None
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM collab_groups WHERE id = ?", (group_id,)).fetchone()
            if not row:
                return None
            d = dict(row)
            mrows = conn.execute(
                "SELECT owner_id, member_label, role, joined_at FROM collab_group_members WHERE group_id = ? ORDER BY CASE WHEN role='leader' THEN 0 ELSE 1 END, joined_at ASC",
                (group_id,),
            ).fetchall()
            d["members"] = [dict(m) for m in mrows]
            d["member_count"] = len(d["members"])
            return d

    def get_group_by_invite_code(self, code: str) -> dict[str, Any] | None:
        clean = re.sub(r"[^A-Za-z0-9]", "", (code or "").strip()).upper()
        if not clean:
            return None
        with self.connect() as conn:
            row = conn.execute("SELECT id FROM collab_groups WHERE UPPER(invite_code) = ?", (clean,)).fetchone()
            return self.get_group(row["id"]) if row else None

    def get_user_group_ids(self, owner_id: str) -> set[str]:
        if not owner_id:
            return set()
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT group_id FROM collab_group_members WHERE owner_id = ?",
                (owner_id,),
            ).fetchall()
            return {str(r["group_id"]) for r in rows}

    def is_group_member(self, group_id: str, owner_id: str) -> bool:
        if not group_id or not owner_id:
            return False
        with self.connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM collab_group_members WHERE group_id = ? AND owner_id = ?",
                (group_id, owner_id),
            ).fetchone()
            return row is not None

    def get_group_member_role(self, group_id: str, owner_id: str) -> str:
        if not group_id or not owner_id:
            return ""
        with self.connect() as conn:
            row = conn.execute(
                "SELECT role FROM collab_group_members WHERE group_id = ? AND owner_id = ?",
                (group_id, owner_id),
            ).fetchone()
            return str(row["role"]) if row else ""

    def list_ready_documents_meta(self, notebook_id: str) -> list[dict[str, Any]]:
        """Lightweight metadata query for retrieval without COUNT(*) subqueries."""
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT id, notebook_id, title, original_filename, stored_path, file_type,
                       category, priority, page_count, status, is_pinned_default, tags_json, folder_id,
                       content_hash, effective_from, effective_to, superseded_by, next_review_at, page_offset
                FROM documents
                WHERE notebook_id = ? AND status = 'ready'
                ORDER BY priority DESC, created_at ASC
                """,
                (notebook_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_page_range(self, doc_id: str, page_start: int, page_end: int) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT doc_id, page_no, text, is_ocr, has_table, has_form, ocr_bboxes_json
                FROM pages
                WHERE doc_id = ? AND page_no >= ? AND page_no <= ?
                ORDER BY page_no ASC
                """,
                (doc_id, int(page_start), int(page_end)),
            ).fetchall()
            return [dict(r) for r in rows]

    def list_groups(self, owner_id: str, is_admin: bool = False) -> list[dict[str, Any]]:
        with self.connect() as conn:
            if is_admin:
                g_rows = conn.execute("SELECT * FROM collab_groups ORDER BY updated_at DESC").fetchall()
            else:
                g_rows = conn.execute(
                    """
                    SELECT g.* FROM collab_groups g
                    JOIN collab_group_members gm ON gm.group_id = g.id
                    WHERE gm.owner_id = ?
                    ORDER BY g.updated_at DESC
                    """,
                    (owner_id,),
                ).fetchall()
            if not g_rows:
                return []
            gids = [str(r["id"]) for r in g_rows]
            ph = ",".join("?" for _ in gids)
            m_rows = conn.execute(
                f"SELECT * FROM collab_group_members WHERE group_id IN ({ph}) ORDER BY joined_at ASC",
                gids,
            ).fetchall()
        members_by_gid: dict[str, list[dict[str, Any]]] = {}
        for mr in m_rows:
            d = dict(mr)
            members_by_gid.setdefault(str(d["group_id"]), []).append(d)
        out: list[dict[str, Any]] = []
        for gr in g_rows:
            g = dict(gr)
            members = members_by_gid.get(str(g["id"]), [])
            g["members"] = members
            g["member_count"] = len(members)
            my_m = next((m for m in members if m["owner_id"] == owner_id), None)
            g["is_member"] = bool(my_m)
            g["my_role"] = my_m["role"] if my_m else ("admin" if is_admin else "")
            out.append(g)
        return out

    def add_group_member(
        self,
        group_id: str,
        owner_id: str,
        member_label: str,
        role: str = "member",
    ) -> dict[str, Any] | None:
        ts = now_iso()
        with self.write_tx() as conn:
            conn.execute(
                """
                INSERT INTO collab_group_members(group_id, owner_id, member_label, role, joined_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(group_id, owner_id) DO UPDATE SET
                    member_label = CASE WHEN excluded.member_label != '' THEN excluded.member_label ELSE collab_group_members.member_label END
                """,
                (group_id, owner_id, member_label[:40], role if role in ("leader", "member") else "member", ts),
            )
            conn.execute("UPDATE collab_groups SET updated_at = ? WHERE id = ?", (ts, group_id))
        return self.get_group(group_id)

    def remove_group_member(self, group_id: str, owner_id: str) -> bool:
        with self.write_tx() as conn:
            cur = conn.execute(
                "DELETE FROM collab_group_members WHERE group_id = ? AND owner_id = ?",
                (group_id, owner_id),
            )
            conn.execute("UPDATE collab_groups SET updated_at = ? WHERE id = ?", (now_iso(), group_id))
            return cur.rowcount > 0

    def regenerate_group_invite_code(self, group_id: str) -> dict[str, Any] | None:
        with self.write_tx() as conn:
            code = self._gen_invite_code()
            for _ in range(10):
                if not conn.execute("SELECT 1 FROM collab_groups WHERE invite_code = ?", (code,)).fetchone():
                    break
                code = self._gen_invite_code()
            cur = conn.execute(
                "UPDATE collab_groups SET invite_code = ?, updated_at = ? WHERE id = ?",
                (code, now_iso(), group_id),
            )
            if cur.rowcount == 0:
                return None
        return self.get_group(group_id)

    def delete_group(self, group_id: str) -> bool:
        with self.write_tx() as conn:
            # Unlink sessions, standardization boards, and lecture courses/plans when a group is deleted
            conn.execute("UPDATE chat_sessions SET group_id = '' WHERE group_id = ?", (group_id,))
            for tbl in ("std_boards", "lecture_courses", "lecture_plans"):
                try:
                    conn.execute(f"UPDATE {tbl} SET group_id = '' WHERE group_id = ?", (group_id,))
                except sqlite3.OperationalError:
                    pass
            cur = conn.execute("DELETE FROM collab_groups WHERE id = ?", (group_id,))
            return cur.rowcount > 0

    # ---- v12.0 Deduplication, Validity, Versions, Annotations & Delta Sync ----
    def find_duplicate_documents(self, notebook_id: str, content_hash: str) -> list[dict[str, Any]]:
        if not content_hash:
            return []
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT id, notebook_id, title, original_filename, content_hash, status, created_at "
                "FROM documents WHERE notebook_id = ? AND content_hash = ? ORDER BY created_at ASC",
                (notebook_id, content_hash),
            ).fetchall()
            return [dict(r) for r in rows]

    def update_document_validity(
        self,
        doc_id: str,
        *,
        effective_from: str | None = None,
        effective_to: str | None = None,
        superseded_by: str | None = None,
        next_review_at: str | None = None,
        page_offset: int | None = None,
    ) -> dict[str, Any] | None:
        existing = self.get_document(doc_id)
        if not existing:
            return None
        ef = effective_from if effective_from is not None else str(existing.get("effective_from") or "")
        et = effective_to if effective_to is not None else str(existing.get("effective_to") or "")
        sb = superseded_by if superseded_by is not None else str(existing.get("superseded_by") or "")
        nr = next_review_at if next_review_at is not None else str(existing.get("next_review_at") or "")
        po = int(page_offset) if page_offset is not None else int(existing.get("page_offset") or 0)
        with self.write_tx() as conn:
            conn.execute(
                """
                UPDATE documents
                SET effective_from = ?, effective_to = ?, superseded_by = ?, next_review_at = ?, page_offset = ?
                WHERE id = ?
                """,
                (ef, et, sb, nr, po, doc_id),
            )
            bump_corpus_seq(conn, existing["notebook_id"])
            append_sync_log(conn, existing["notebook_id"], "document", doc_id, "validity_updated", {"superseded_by": sb})
        return self.get_document(doc_id)

    def record_document_version(
        self,
        doc_id: str,
        content_hash: str = "",
        note: str = "",
        diff_summary: str = "",
        snapshot_md_gz_path: str = "",
    ) -> dict[str, Any]:
        vid = "ver_" + uuid.uuid4().hex[:12]
        ts = now_iso()
        with self.write_tx() as conn:
            mx = conn.execute(
                "SELECT COALESCE(MAX(version_no), 0) FROM document_versions WHERE doc_id = ?",
                (doc_id,),
            ).fetchone()
            vno = int(mx[0] or 0) + 1
            conn.execute(
                """
                INSERT INTO document_versions(id, doc_id, version_no, content_hash, note, diff_summary, snapshot_md_gz_path, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (vid, doc_id, vno, content_hash, note[:240], diff_summary[:500], snapshot_md_gz_path, ts),
            )
            row = conn.execute("SELECT * FROM document_versions WHERE id = ?", (vid,)).fetchone()
            return dict(row)

    def list_document_versions(self, doc_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM document_versions WHERE doc_id = ? ORDER BY version_no DESC",
                (doc_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def list_annotations(self, doc_id: str, page_no: int | None = None) -> list[dict[str, Any]]:
        with self.connect() as conn:
            if page_no is not None:
                rows = conn.execute(
                    "SELECT * FROM annotations WHERE doc_id = ? AND page_no = ? ORDER BY created_at ASC",
                    (doc_id, int(page_no)),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM annotations WHERE doc_id = ? ORDER BY page_no ASC, created_at ASC",
                    (doc_id,),
                ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["bbox"] = json.loads(d.pop("bbox_json", "[]") or "[]")
                out.append(d)
            return out

    def upsert_annotation(
        self,
        *,
        doc_id: str,
        notebook_id: str,
        page_no: int = 1,
        parent_key: str = "",
        quote_selector: str = "",
        bbox: list[float] | None = None,
        color: str = "brass",
        note: str = "",
        owner_id: str = "",
        annotation_id: str | None = None,
    ) -> dict[str, Any]:
        aid = (annotation_id or "").strip() or ("ann_" + uuid.uuid4().hex[:12])
        ts = now_iso()
        bbox_json = json.dumps(bbox or [], ensure_ascii=False)
        with self.write_tx() as conn:
            conn.execute(
                """
                INSERT INTO annotations(id, doc_id, notebook_id, page_no, parent_key, quote_selector, bbox_json, color, note, owner_id, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    page_no = excluded.page_no,
                    parent_key = excluded.parent_key,
                    quote_selector = excluded.quote_selector,
                    bbox_json = excluded.bbox_json,
                    color = excluded.color,
                    note = excluded.note,
                    updated_at = excluded.updated_at
                """,
                (aid, doc_id, notebook_id, int(page_no), parent_key, quote_selector[:500], bbox_json, color[:24], note[:2000], owner_id[:48], ts, ts),
            )
            append_sync_log(conn, notebook_id, "annotation", aid, "upsert", {"doc_id": doc_id, "page_no": int(page_no)})
            row = conn.execute("SELECT * FROM annotations WHERE id = ?", (aid,)).fetchone()
            d = dict(row)
            d["bbox"] = json.loads(d.pop("bbox_json", "[]") or "[]")
            return d

    def delete_annotation(self, annotation_id: str, owner_id: str = "", is_admin: bool = False) -> bool:
        with self.write_tx() as conn:
            row = conn.execute("SELECT notebook_id, owner_id FROM annotations WHERE id = ?", (annotation_id,)).fetchone()
            if not row:
                return False
            if not is_admin and owner_id and row["owner_id"] and row["owner_id"] != owner_id:
                raise PermissionError("본인이 작성한 주석만 삭제할 수 있습니다.")
            cur = conn.execute("DELETE FROM annotations WHERE id = ?", (annotation_id,))
            if cur.rowcount > 0:
                append_sync_log(conn, str(row["notebook_id"]), "annotation", annotation_id, "delete", {})
            return cur.rowcount > 0

    def list_sync_events(self, since_seq: int = 0, notebook_id: str = "", limit: int = 200) -> list[dict[str, Any]]:
        with self.connect() as conn:
            if notebook_id:
                rows = conn.execute(
                    "SELECT * FROM sync_log WHERE seq > ? AND (scope = ? OR scope = 'global') ORDER BY seq ASC LIMIT ?",
                    (int(since_seq), notebook_id, int(limit)),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM sync_log WHERE seq > ? ORDER BY seq ASC LIMIT ?",
                    (int(since_seq), int(limit)),
                ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["payload"] = json.loads(d.pop("payload_json", "{}") or "{}")
                out.append(d)
            return out

    # ---- Compact Offline Bundle Export (for iOS PWA IndexedDB & Android APK) ----
    def export_offline_bundle(self, notebook_id: str) -> dict[str, Any] | None:
        nb = self.get_notebook(notebook_id)
        if not nb:
            return None
        docs = [
            {
                "id": d["id"],
                "title": d["title"],
                "category": d["category"],
                "file_type": d["file_type"],
                "page_count": d["page_count"],
                "priority": d["priority"],
                "status": d["status"],
            }
            for d in self.list_documents(notebook_id)
            if d["status"] == "ready"
        ]
        with self.connect() as conn:
            chunk_rows = conn.execute(
                """
                SELECT c.id, c.doc_id, c.page_start, c.page_end, c.heading, c.section_path, c.content
                FROM chunks c
                JOIN documents d ON d.id = c.doc_id
                WHERE c.notebook_id = ? AND d.status = 'ready'
                ORDER BY d.priority DESC, c.doc_id ASC, c.id ASC
                """,
                (notebook_id,),
            ).fetchall()
            chunks = [dict(r) for r in chunk_rows]
        forms = [
            {
                "id": f["id"],
                "doc_id": f["doc_id"],
                "doc_title": f["doc_title"],
                "title": f["title"],
                "category": f["category"],
                "form_type": f["form_type"],
                "page_start": f["page_start"],
                "page_end": f["page_end"],
                "fields": f["fields"],
                "sample_text": (f.get("sample_text") or "")[:1200],
            }
            for f in self.list_forms(notebook_id)
        ]
        return {
            "version": 1,
            "generated_at": now_iso(),
            "notebook": {
                "id": nb["id"],
                "name": nb["name"],
                "description": nb["description"],
            },
            "documents": docs,
            "chunks": chunks,
            "forms": forms,
        }
