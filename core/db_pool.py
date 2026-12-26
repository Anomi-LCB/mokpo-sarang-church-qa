"""Unified SQLite connection pool and single-writer BEGIN IMMEDIATE transaction coordinator."""
from __future__ import annotations

import logging
import sqlite3
import threading
import weakref
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

logger = logging.getLogger(__name__)


class _LocalConnBox:
    """Thread-local wrapper that closes its SQLite connection automatically on thread exit."""

    __slots__ = ("conn", "db_key", "__weakref__")

    def __init__(self, conn: sqlite3.Connection, db_key: str) -> None:
        self.conn: sqlite3.Connection | None = conn
        self.db_key = db_key

    def close(self) -> None:
        conn = self.conn
        if conn is not None:
            self.conn = None  # type: ignore[assignment]
            try:
                if conn.in_transaction:
                    conn.rollback()
            except Exception:
                pass
            try:
                conn.close()
            except Exception as exc:
                logger.debug("SQLite connection close ignored error: %s", exc)

    def __del__(self) -> None:
        self.close()


class SharedSqlitePool:
    """Process-wide SQLite connection pool with WAL, busy_timeout=15000, and serialized write_tx()."""

    def __init__(self, busy_timeout_ms: int = 15000) -> None:
        self.busy_timeout_ms = int(busy_timeout_ms)
        self._local = threading.local()
        self._meta_lock = threading.Lock()
        self._write_locks: dict[str, threading.RLock] = {}
        self._live_boxes: dict[str, weakref.WeakSet[_LocalConnBox]] = {}
        self._savepoint_seq = 0

    @staticmethod
    def _norm_key(db_path: Path | str) -> str:
        return str(Path(db_path).resolve())

    def _get_write_lock(self, key: str) -> threading.RLock:
        with self._meta_lock:
            lk = self._write_locks.get(key)
            if lk is None:
                lk = threading.RLock()
                self._write_locks[key] = lk
            return lk

    def _open_conn(self, db_path: Path | str) -> sqlite3.Connection:
        p = Path(db_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(p), timeout=max(5.0, self.busy_timeout_ms / 1000.0), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = NORMAL;")
        conn.execute("PRAGMA temp_store = MEMORY;")
        conn.execute("PRAGMA cache_size = -32000;")
        conn.execute("PRAGMA mmap_size = 134217728;")
        conn.execute(f"PRAGMA busy_timeout = {self.busy_timeout_ms};")
        return conn

    def _get_thread_boxes(self) -> dict[str, _LocalConnBox]:
        boxes = getattr(self._local, "boxes", None)
        if boxes is None:
            boxes = {}
            self._local.boxes = boxes
        return boxes

    def get_conn(self, db_path: Path | str) -> sqlite3.Connection:
        key = self._norm_key(db_path)
        boxes = self._get_thread_boxes()
        box = boxes.get(key)
        if box is not None and box.conn is not None:
            try:
                # Lightweight liveness probe only if closed externally
                _ = box.conn.in_transaction
                return box.conn
            except sqlite3.ProgrammingError:
                boxes.pop(key, None)

        conn = self._open_conn(db_path)
        box = _LocalConnBox(conn, key)
        boxes[key] = box
        with self._meta_lock:
            ws = self._live_boxes.get(key)
            if ws is None:
                ws = weakref.WeakSet()
                self._live_boxes[key] = ws
            ws.add(box)
        return conn

    @contextmanager
    def connect(self, db_path: Path | str) -> Iterator[sqlite3.Connection]:
        """Yield thread-local pooled connection, committing if caller opened a transaction."""
        conn = self.get_conn(db_path)
        try:
            yield conn
            if conn.in_transaction:
                conn.commit()
        except sqlite3.ProgrammingError:
            self.release_thread_conn(db_path)
            raise
        except Exception:
            try:
                if conn.in_transaction:
                    conn.rollback()
            except Exception as rb_exc:
                logger.debug("SQLite rollback failed: %s", rb_exc)
            raise

    @contextmanager
    def write_tx(self, db_path: Path | str) -> Iterator[sqlite3.Connection]:
        """Serialize writers per DB path via RLock and acquire immediate write lock (BEGIN IMMEDIATE)."""
        key = self._norm_key(db_path)
        wlock = self._get_write_lock(key)
        with wlock:
            conn = self.get_conn(db_path)
            if conn.in_transaction:
                # Re-entrant write_tx on the same thread uses a named SAVEPOINT
                with self._meta_lock:
                    self._savepoint_seq += 1
                    sp = f"sp_lexia_{self._savepoint_seq}"
                conn.execute(f"SAVEPOINT {sp}")
                try:
                    yield conn
                    conn.execute(f"RELEASE SAVEPOINT {sp}")
                except Exception:
                    try:
                        conn.execute(f"ROLLBACK TO SAVEPOINT {sp}")
                        conn.execute(f"RELEASE SAVEPOINT {sp}")
                    except Exception as rb_exc:
                        logger.debug("Savepoint rollback failed: %s", rb_exc)
                    raise
                return

            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
                if conn.in_transaction:
                    conn.commit()
            except sqlite3.ProgrammingError:
                self.release_thread_conn(db_path)
                raise
            except Exception:
                try:
                    if conn.in_transaction:
                        conn.rollback()
                except Exception as rb_exc:
                    logger.debug("BEGIN IMMEDIATE rollback failed: %s", rb_exc)
                raise

    def release_thread_conn(self, db_path: Path | str | None = None) -> None:
        """Close current thread's pooled connection(s). Call in ThreadPoolExecutor worker finally blocks."""
        boxes = getattr(self._local, "boxes", None)
        if not boxes:
            return
        if db_path is not None:
            key = self._norm_key(db_path)
            box = boxes.pop(key, None)
            if box is not None:
                box.close()
        else:
            for key in list(boxes.keys()):
                box = boxes.pop(key, None)
                if box is not None:
                    box.close()

    def close_all(self, db_path: Path | str | None = None) -> None:
        """Run WAL TRUNCATE checkpoint and close all live pooled connections for db_path (or all DBs)."""
        with self._meta_lock:
            if db_path is not None:
                key = self._norm_key(db_path)
                targets = [(key, list(self._live_boxes.get(key, ())))]
                self._live_boxes.pop(key, None)
            else:
                targets = [(k, list(ws)) for k, ws in self._live_boxes.items()]
                self._live_boxes.clear()

        for _key, boxes_list in targets:
            checkpointed = False
            for box in boxes_list:
                c = box.conn
                if c is not None and not checkpointed:
                    try:
                        c.execute("PRAGMA wal_checkpoint(TRUNCATE);")
                        checkpointed = True
                    except Exception as exc:
                        logger.debug("WAL checkpoint failed during close_all: %s", exc)
                box.close()
        self.release_thread_conn(db_path)

    def active_connection_count(self, db_path: Path | str | None = None) -> int:
        with self._meta_lock:
            if db_path is not None:
                ws = self._live_boxes.get(self._norm_key(db_path))
                return sum(1 for b in ws if b.conn is not None) if ws is not None else 0
            return sum(1 for ws in self._live_boxes.values() for b in ws if b.conn is not None)


shared_pool = SharedSqlitePool()
