from __future__ import annotations

import copy
import hashlib
import json
import re
import sqlite3
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any

import numpy as np


def _normalize_query(q: str) -> str:
    s = re.sub(r"\s+", " ", (q or "").strip().lower())
    s = re.sub(r"[?!.,~]+$", "", s).strip()
    return s


def _unit_vec(v: np.ndarray | None) -> np.ndarray | None:
    if v is None or v.size == 0:
        return None
    f = v.astype(np.float32, copy=False)
    norm = float(np.linalg.norm(f))
    if norm <= 1e-9:
        return None
    return (f / norm).astype(np.float32)


class TwoLayerAnswerCache:
    """
    Ultra-fast Two-Layer Grounded Answer Cache:
    - Layer 1: Exact normalized query cache (<1ms hit, 0 LLM latency)
    - Layer 2: Semantic cosine-similarity cache (>=0.955 when local ONNX embedder is active)
    - Automatically scoped by (notebook_id, corpus_fingerprint, selected_doc_ids, mode, double_verify)
      so any document add/update/delete invalidates stale answers immediately.
    """

    def __init__(self, max_entries: int = 240, ttl_sec: int = 86400, db_path: Path | None = None) -> None:
        self._lock = threading.Lock()
        self._max = max_entries
        self._ttl = ttl_sec
        self._db_path = Path(db_path) if db_path else None
        self._exact: OrderedDict[str, dict[str, Any]] = OrderedDict()
        # scope_key -> list of (unit_vec_fp32, exact_key)
        self._semantic: dict[str, list[tuple[np.ndarray, str]]] = {}
        self.hits = 0
        self.misses = 0
        if self._db_path is not None:
            self._init_and_load_db()

    def _init_and_load_db(self) -> None:
        if self._db_path is None:
            return
        try:
            self._db_path.parent.mkdir(parents=True, exist_ok=True)
            now = time.time()
            with sqlite3.connect(str(self._db_path), timeout=5.0) as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS answer_cache (
                        exact_key TEXT PRIMARY KEY,
                        scope_key TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        ts REAL NOT NULL
                    )
                    """
                )
                conn.execute("DELETE FROM answer_cache WHERE ? - ts > ?", (now, self._ttl))
                rows = conn.execute(
                    "SELECT exact_key, scope_key, payload_json, ts FROM answer_cache ORDER BY ts ASC LIMIT ?",
                    (self._max,),
                ).fetchall()
                for ekey, scope, pjson, ts in rows:
                    try:
                        rec = json.loads(pjson)
                        if isinstance(rec, dict):
                            rec["ts"] = float(ts)
                            rec["scope"] = str(scope)
                            self._exact[str(ekey)] = rec
                    except Exception:
                        continue
        except Exception:
            pass

    def _persist_entry(self, ekey: str, scope: str, payload: dict[str, Any], ts: float) -> None:
        if self._db_path is None:
            return
        try:
            with sqlite3.connect(str(self._db_path), timeout=5.0) as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO answer_cache (exact_key, scope_key, payload_json, ts) VALUES (?, ?, ?, ?)",
                    (ekey, scope, json.dumps(payload, ensure_ascii=False), ts),
                )
        except Exception:
            pass

    def get_exact(
        self,
        notebook_id: str,
        corpus_fp: str,
        doc_ids: list[str] | None,
        mode: str,
        double_verify: bool,
        query: str,
        provider: str = "",
        model: str = "",
        rules_hash: str = "",
    ) -> dict[str, Any] | None:
        """Ultra-fast (<1ms) Layer-1 exact match lookup without calling ONNX embeddings."""
        norm_q = _normalize_query(query)
        if not norm_q:
            return None
        scope = self._scope_key(notebook_id, corpus_fp, doc_ids, mode, double_verify, provider=provider, model=model, rules_hash=rules_hash)
        ekey = self._exact_key(scope, norm_q)
        now = time.time()
        with self._lock:
            entry = self._exact.get(ekey)
            if entry and (now - entry["ts"]) <= self._ttl:
                self._exact.move_to_end(ekey)
                self.hits += 1
                return copy.deepcopy(entry)
        return None

    def _scope_key(
        self,
        notebook_id: str,
        corpus_fp: str,
        doc_ids: list[str] | None,
        mode: str,
        double_verify: bool,
        provider: str = "",
        model: str = "",
        rules_hash: str = "",
    ) -> str:
        docs_part = ",".join(sorted(doc_ids)) if doc_ids else "ALL"
        raw = f"{notebook_id}|{corpus_fp}|{docs_part}|{mode}|{int(bool(double_verify))}|{provider}|{model}|{rules_hash}"
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]

    def _exact_key(self, scope: str, norm_q: str) -> str:
        return hashlib.sha1(f"{scope}::{norm_q}".encode("utf-8")).hexdigest()[:24]

    def get(
        self,
        notebook_id: str,
        corpus_fp: str,
        doc_ids: list[str] | None,
        mode: str,
        double_verify: bool,
        query: str,
        query_vec: np.ndarray | None = None,
        provider: str = "",
        model: str = "",
        rules_hash: str = "",
    ) -> dict[str, Any] | None:
        norm_q = _normalize_query(query)
        if not norm_q:
            return None
        scope = self._scope_key(notebook_id, corpus_fp, doc_ids, mode, double_verify, provider=provider, model=model, rules_hash=rules_hash)
        ekey = self._exact_key(scope, norm_q)
        now = time.time()
        q_unit = _unit_vec(query_vec)

        with self._lock:
            entry = self._exact.get(ekey)
            if entry and (now - entry["ts"]) <= self._ttl:
                self._exact.move_to_end(ekey)
                self.hits += 1
                return copy.deepcopy(entry)

            # Layer 2: Semantic near-duplicate lookup
            if q_unit is not None and scope in self._semantic:
                best_sim = 0.0
                best_key = ""
                for vec, cand_key in self._semantic[scope]:
                    if vec.shape == q_unit.shape:
                        sim = float(np.dot(vec, q_unit))
                        if sim > best_sim:
                            best_sim = sim
                            best_key = cand_key
                if best_sim >= 0.955 and best_key in self._exact:
                    sem_entry = self._exact[best_key]
                    if (now - sem_entry["ts"]) <= self._ttl:
                        self._exact.move_to_end(best_key)
                        self.hits += 1
                        out = copy.deepcopy(sem_entry)
                        out["semantic_hit"] = round(best_sim, 4)
                        return out

            self.misses += 1
            return None

    def put(
        self,
        notebook_id: str,
        corpus_fp: str,
        doc_ids: list[str] | None,
        mode: str,
        double_verify: bool,
        query: str,
        payload: dict[str, Any],
        query_vec: np.ndarray | None = None,
        provider: str = "",
        model: str = "",
        rules_hash: str = "",
    ) -> None:
        norm_q = _normalize_query(query)
        if not norm_q:
            return
        scope = self._scope_key(notebook_id, corpus_fp, doc_ids, mode, double_verify, provider=provider, model=model, rules_hash=rules_hash)
        ekey = self._exact_key(scope, norm_q)
        q_unit = _unit_vec(query_vec)

        ts_now = time.time()
        with self._lock:
            rec = {**payload, "ts": ts_now, "scope": scope}
            self._exact[ekey] = rec
            self._exact.move_to_end(ekey)
            if q_unit is not None:
                lst = [item for item in self._semantic.get(scope, []) if item[1] != ekey]
                lst.append((q_unit, ekey))
                if len(lst) > 64:
                    del lst[: len(lst) - 64]
                self._semantic[scope] = lst
            while len(self._exact) > self._max:
                old_k, old_v = self._exact.popitem(last=False)
                old_scope = old_v.get("scope", "")
                if old_scope in self._semantic:
                    self._semantic[old_scope] = [
                        item for item in self._semantic[old_scope] if item[1] != old_k
                    ]
        self._persist_entry(ekey, scope, payload, ts_now)

    def clear(self) -> None:
        with self._lock:
            self._exact.clear()
            self._semantic.clear()
        if self._db_path is not None:
            try:
                with sqlite3.connect(str(self._db_path), timeout=5.0) as conn:
                    conn.execute("DELETE FROM answer_cache")
            except Exception:
                pass

    def stats(self) -> dict[str, Any]:
        with self._lock:
            return {
                "entries": len(self._exact),
                "hits": self.hits,
                "misses": self.misses,
            }
