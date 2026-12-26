from __future__ import annotations

import fnmatch
import uuid
from collections import defaultdict, deque
from typing import Any

from core.database import Database, append_sync_log, bump_corpus_seq, fts_delete_by_doc, now_iso


def _norm_str(val: str | None) -> str:
    return (val or "").strip()


def _parse_exclude_patterns(raw: str | None) -> list[str]:
    if not raw:
        return []
    parts = [p.strip().lower() for p in raw.replace("\n", ",").split(",")]
    return [p for p in parts if p]


def should_exclude_relpath(
    rel_path: str,
    exclude_patterns: str = "",
    max_depth: int = 0,
) -> tuple[bool, str]:
    """Check whether a relative PC file path (e.g. '2026/당회/회의록.pdf') should be skipped.

    Directory depth is the number of folder segments above the file:
      - 'a.pdf' -> dir depth 0
      - 'root/a.pdf' -> dir depth 1
      - 'root/sub/a.pdf' -> dir depth 2
    When max_depth > 0, paths whose folder depth exceeds max_depth are excluded.
    """
    norm = rel_path.replace("\\", "/").strip("/")
    segments = [s for s in norm.split("/") if s and s != "."]
    if not segments:
        return True, "빈 경로"
    dir_segments = segments[:-1]
    filename = segments[-1]

    # Always ignore hidden macOS/OS metadata junk
    for seg in segments:
        if seg in {"__MACOSX", ".git", ".svn", ".DS_Store", "Thumbs.db"} or seg.startswith("~$"):
            return True, f"시스템 임시 파일({seg})"

    if max_depth > 0 and len(dir_segments) > max_depth:
        return True, f"최대 탐색 깊이({max_depth}단계) 초과"

    patterns = _parse_exclude_patterns(exclude_patterns)
    if patterns:
        lower_dirs = [s.lower() for s in dir_segments]
        lower_file = filename.lower()
        lower_rel = "/".join(s.lower() for s in segments)
        for pat in patterns:
            has_glob = any(ch in pat for ch in ("*", "?", "["))
            if has_glob:
                if (
                    fnmatch.fnmatchcase(lower_file, pat)
                    or fnmatch.fnmatchcase(lower_rel, pat)
                    or any(fnmatch.fnmatchcase(d, pat) for d in lower_dirs)
                ):
                    return True, f"제외 패턴({pat}) 일치"
            elif any(pat in d for d in lower_dirs) or pat in lower_file:
                return True, f"제외 패턴({pat}) 일치"

    return False, ""


def _row_to_folder(row: Any) -> dict[str, Any]:
    d = dict(row)
    return {
        "id": str(d["id"]),
        "notebook_id": str(d["notebook_id"]),
        "parent_id": str(d.get("parent_id") or ""),
        "name": str(d["name"]),
        "sort_order": int(d.get("sort_order") or 0),
        "recursive_include": bool(int(d.get("recursive_include") if d.get("recursive_include") is not None else 1)),
        "inherit_rules": bool(int(d.get("inherit_rules") or 0)),
        "default_category": str(d.get("default_category") or ""),
        "default_priority": int(d["default_priority"]) if d.get("default_priority") is not None else None,
        "auto_pin": bool(int(d["auto_pin"])) if d.get("auto_pin") is not None else None,
        "exclude_patterns": str(d.get("exclude_patterns") or ""),
        "max_depth": int(d.get("max_depth") or 0),
        "created_at": str(d.get("created_at") or ""),
        "updated_at": str(d.get("updated_at") or ""),
    }


def get_folder(db: Database, folder_id: str) -> dict[str, Any] | None:
    if not folder_id:
        return None
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM library_folders WHERE id = ?", (folder_id,)).fetchone()
        return _row_to_folder(row) if row else None


def list_folders(db: Database, notebook_id: str) -> list[dict[str, Any]]:
    """Return all folders for a notebook enriched with depth, full path, and direct/recursive doc counts."""
    with db.connect() as conn:
        f_rows = conn.execute(
            """
            SELECT * FROM library_folders
            WHERE notebook_id = ?
            ORDER BY sort_order ASC, name ASC, created_at ASC
            """,
            (notebook_id,),
        ).fetchall()
        doc_counts_rows = conn.execute(
            """
            SELECT folder_id, COUNT(*) AS cnt
            FROM documents
            WHERE notebook_id = ?
            GROUP BY folder_id
            """,
            (notebook_id,),
        ).fetchall()

    folders = [_row_to_folder(r) for r in f_rows]
    by_id: dict[str, dict[str, Any]] = {f["id"]: f for f in folders}
    children_map: dict[str, list[str]] = defaultdict(list)
    for f in folders:
        pid = f["parent_id"] if f["parent_id"] in by_id else ""
        f["parent_id"] = pid
        children_map[pid].append(f["id"])

    direct_counts: dict[str, int] = {str(r["folder_id"] or ""): int(r["cnt"] or 0) for r in doc_counts_rows}

    # Compute recursive doc counts and tree paths safely (cycle-proof)
    recursive_cache: dict[str, int] = {}

    def _rec_count(fid: str, seen: set[str]) -> int:
        if fid in recursive_cache:
            return recursive_cache[fid]
        if fid in seen:
            return 0
        seen.add(fid)
        total = direct_counts.get(fid, 0)
        for cid in children_map.get(fid, []):
            total += _rec_count(cid, seen)
        recursive_cache[fid] = total
        return total

    def _build_path(fid: str) -> tuple[int, str]:
        names: list[str] = []
        cur = fid
        visited: set[str] = set()
        while cur and cur in by_id and cur not in visited:
            visited.add(cur)
            names.append(by_id[cur]["name"])
            cur = by_id[cur]["parent_id"]
        names.reverse()
        return max(0, len(names) - 1), " / ".join(names)

    # Emit in depth-first tree order (respecting sibling sort_order) for effortless UI rendering
    ordered_ids: list[str] = []
    emitted: set[str] = set()

    def _dfs(parent_id: str) -> None:
        for cid in children_map.get(parent_id, []):
            if cid in emitted:
                continue
            emitted.add(cid)
            ordered_ids.append(cid)
            _dfs(cid)

    _dfs("")
    for f in folders:
        if f["id"] not in emitted:
            ordered_ids.append(f["id"])

    result: list[dict[str, Any]] = []
    for fid in ordered_ids:
        f = by_id[fid]
        depth, path = _build_path(fid)
        f["depth"] = depth
        f["path"] = path
        f["child_count"] = len(children_map.get(fid, []))
        f["direct_doc_count"] = direct_counts.get(fid, 0)
        f["recursive_doc_count"] = _rec_count(fid, set())
        result.append(f)

    return result


def get_descendant_folder_ids(
    db: Database,
    notebook_id: str,
    folder_id: str,
    include_self: bool = True,
    max_depth: int = 0,
) -> list[str]:
    """Cycle-safe BFS returning folder_id (optional) and all descendant folder IDs up to max_depth (0 = unlimited)."""
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT id, parent_id FROM library_folders WHERE notebook_id = ? ORDER BY sort_order ASC, name ASC",
            (notebook_id,),
        ).fetchall()

    children: dict[str, list[str]] = defaultdict(list)
    exists = False
    for r in rows:
        rid = str(r["id"])
        pid = str(r["parent_id"] or "")
        if rid == folder_id:
            exists = True
        children[pid].append(rid)

    if not exists:
        return []

    out: list[str] = [folder_id] if include_self else []
    visited: set[str] = {folder_id}
    queue: deque[tuple[str, int]] = deque([(folder_id, 0)])

    while queue:
        cur, depth = queue.popleft()
        if max_depth > 0 and depth >= max_depth:
            continue
        for cid in children.get(cur, []):
            if cid in visited:
                continue
            visited.add(cid)
            out.append(cid)
            queue.append((cid, depth + 1))

    return out


def _resolve_effective_rules(db: Database, folder_id: str) -> dict[str, Any]:
    """Walk up ancestors to inherit category / priority / auto_pin when inherit_rules is enabled."""
    chain: list[dict[str, Any]] = []
    visited: set[str] = set()
    cur = folder_id
    while cur and cur not in visited:
        visited.add(cur)
        f = get_folder(db, cur)
        if not f:
            break
        chain.append(f)
        if not f.get("inherit_rules"):
            break
        cur = f.get("parent_id") or ""

    # Apply from furthest ancestor down to target folder (closest folder wins when non-empty)
    eff: dict[str, Any] = {
        "default_category": "",
        "default_priority": None,
        "auto_pin": None,
        "exclude_patterns": "",
    }
    for f in reversed(chain):
        if f.get("default_category"):
            eff["default_category"] = f["default_category"]
        if f.get("default_priority") is not None:
            eff["default_priority"] = f["default_priority"]
        if f.get("auto_pin") is not None:
            eff["auto_pin"] = f["auto_pin"]
        if f.get("exclude_patterns"):
            eff["exclude_patterns"] = f["exclude_patterns"]
    return eff


def _clear_retrieval_cache_safe() -> None:
    try:
        from core.retriever import clear_retrieval_cache

        clear_retrieval_cache()
    except Exception:
        pass


def create_folder(
    db: Database,
    notebook_id: str,
    name: str,
    parent_id: str = "",
    recursive_include: bool = True,
    inherit_rules: bool = False,
    default_category: str = "",
    default_priority: int | None = None,
    auto_pin: bool | None = None,
    exclude_patterns: str = "",
    max_depth: int = 0,
) -> dict[str, Any]:
    clean_name = _norm_str(name)
    if not clean_name:
        raise ValueError("폴더 이름을 입력해 주세요.")

    clean_parent = _norm_str(parent_id)
    if clean_parent:
        parent = get_folder(db, clean_parent)
        if not parent or parent["notebook_id"] != notebook_id:
            raise ValueError("상위 폴더를 찾을 수 없습니다.")

    fid = "fld_" + uuid.uuid4().hex[:10]
    ts = now_iso()

    with db.write_tx() as conn:
        mx = conn.execute(
            "SELECT COALESCE(MAX(sort_order), 0) AS mx FROM library_folders WHERE notebook_id = ? AND parent_id = ?",
            (notebook_id, clean_parent),
        ).fetchone()
        next_order = int(mx["mx"] or 0) + 10
        conn.execute(
            """
            INSERT INTO library_folders(
                id, notebook_id, parent_id, name, sort_order,
                recursive_include, inherit_rules, default_category,
                default_priority, auto_pin, exclude_patterns, max_depth,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                fid,
                notebook_id,
                clean_parent,
                clean_name[:80],
                next_order,
                int(bool(recursive_include)),
                int(bool(inherit_rules)),
                _norm_str(default_category)[:40],
                int(default_priority) if default_priority is not None else None,
                int(bool(auto_pin)) if auto_pin is not None else None,
                _norm_str(exclude_patterns)[:240],
                max(0, min(20, int(max_depth or 0))),
                ts,
                ts,
            ),
        )
        append_sync_log(conn, notebook_id, "folder", fid, "create", {"name": clean_name[:80]})
    return get_folder(db, fid)  # type: ignore[return-value]


def update_folder(
    db: Database,
    folder_id: str,
    name: str | None = None,
    parent_id: str | None = None,
    recursive_include: bool | None = None,
    inherit_rules: bool | None = None,
    default_category: str | None = None,
    default_priority: int | None = None,
    clear_default_priority: bool = False,
    auto_pin: bool | None = None,
    clear_auto_pin: bool = False,
    exclude_patterns: str | None = None,
    max_depth: int | None = None,
) -> dict[str, Any]:
    existing = get_folder(db, folder_id)
    if not existing:
        raise KeyError("폴더를 찾을 수 없습니다.")

    new_name = _norm_str(name) if name is not None else existing["name"]
    if not new_name:
        raise ValueError("폴더 이름은 비워둘 수 없습니다.")

    new_parent = _norm_str(parent_id) if parent_id is not None else existing["parent_id"]
    if new_parent != existing["parent_id"]:
        if new_parent == folder_id:
            raise ValueError("자기 자신을 상위 폴더로 지정할 수 없습니다.")
        if new_parent:
            target_parent = get_folder(db, new_parent)
            if not target_parent or target_parent["notebook_id"] != existing["notebook_id"]:
                raise ValueError("대상 상위 폴더를 찾을 수 없습니다.")
            descendants = set(
                get_descendant_folder_ids(db, existing["notebook_id"], folder_id, include_self=True)
            )
            if new_parent in descendants:
                raise ValueError("하위 폴더 안으로 이동할 수 없습니다 (순환 구조 방지).")

    new_rec = int(bool(recursive_include)) if recursive_include is not None else int(existing["recursive_include"])
    new_inh = int(bool(inherit_rules)) if inherit_rules is not None else int(existing["inherit_rules"])
    new_cat = _norm_str(default_category)[:40] if default_category is not None else existing["default_category"]

    if clear_default_priority:
        new_prio = None
    elif default_priority is not None:
        new_prio = max(0, min(100, int(default_priority)))
    else:
        new_prio = existing["default_priority"]

    if clear_auto_pin:
        new_pin = None
    elif auto_pin is not None:
        new_pin = int(bool(auto_pin))
    else:
        new_pin = int(existing["auto_pin"]) if existing["auto_pin"] is not None else None

    new_excl = _norm_str(exclude_patterns)[:240] if exclude_patterns is not None else existing["exclude_patterns"]
    new_depth = max(0, min(20, int(max_depth))) if max_depth is not None else int(existing["max_depth"])

    with db.write_tx() as conn:
        conn.execute(
            """
            UPDATE library_folders
            SET parent_id = ?, name = ?, recursive_include = ?, inherit_rules = ?,
                default_category = ?, default_priority = ?, auto_pin = ?,
                exclude_patterns = ?, max_depth = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                new_parent,
                new_name[:80],
                new_rec,
                new_inh,
                new_cat,
                new_prio,
                new_pin,
                new_excl,
                new_depth,
                now_iso(),
                folder_id,
            ),
        )
        append_sync_log(conn, existing["notebook_id"], "folder", folder_id, "update", {"name": new_name[:80]})
    return get_folder(db, folder_id)  # type: ignore[return-value]


def delete_folder(
    db: Database,
    folder_id: str,
    mode: str = "move_to_parent",
) -> dict[str, Any]:
    existing = get_folder(db, folder_id)
    if not existing:
        raise KeyError("폴더를 찾을 수 없습니다.")

    nb_id = existing["notebook_id"]
    parent_id = existing["parent_id"]

    if mode == "delete_recursive":
        desc_ids = get_descendant_folder_ids(db, nb_id, folder_id, include_self=True)
        deleted_docs = 0
        deleted_paths: list[str] = []
        deleted_doc_ids: list[str] = []
        with db.write_tx() as conn:
            placeholders = ",".join("?" for _ in desc_ids)
            doc_rows = conn.execute(
                f"SELECT id, stored_path FROM documents WHERE notebook_id = ? AND folder_id IN ({placeholders})",
                [nb_id, *desc_ids],
            ).fetchall()
            for r in doc_rows:
                did = str(r["id"])
                deleted_doc_ids.append(did)
                sp = str(r["stored_path"] or "").strip()
                if sp:
                    deleted_paths.append(sp)
                fts_delete_by_doc(conn, did)
                conn.execute("DELETE FROM documents WHERE id = ?", (did,))
                deleted_docs += 1
            conn.execute(
                f"DELETE FROM library_folders WHERE notebook_id = ? AND id IN ({placeholders})",
                [nb_id, *desc_ids],
            )
            if deleted_docs > 0:
                bump_corpus_seq(conn, nb_id)
                append_sync_log(
                    conn,
                    nb_id,
                    "folder",
                    folder_id,
                    "delete_recursive",
                    {"deleted_docs": deleted_docs, "doc_ids": deleted_doc_ids},
                )
        if deleted_docs > 0:
            _clear_retrieval_cache_safe()
        return {
            "ok": True,
            "mode": mode,
            "deleted_folders": len(desc_ids),
            "deleted_docs": deleted_docs,
            "deleted_stored_paths": deleted_paths,
            "deleted_doc_ids": deleted_doc_ids,
        }

    # Default safe mode: move child folders & docs to parent_id
    with db.write_tx() as conn:
        conn.execute(
            "UPDATE library_folders SET parent_id = ?, updated_at = ? WHERE notebook_id = ? AND parent_id = ?",
            (parent_id, now_iso(), nb_id, folder_id),
        )
        cur_docs = conn.execute(
            "UPDATE documents SET folder_id = ? WHERE notebook_id = ? AND folder_id = ?",
            (parent_id, nb_id, folder_id),
        )
        conn.execute("DELETE FROM library_folders WHERE id = ?", (folder_id,))
        moved_cnt = int(cur_docs.rowcount or 0)
        if moved_cnt > 0:
            bump_corpus_seq(conn, nb_id)
        append_sync_log(conn, nb_id, "folder", folder_id, "delete_move_to_parent", {"moved_docs": moved_cnt})
    if moved_cnt > 0:
        _clear_retrieval_cache_safe()
    return {
        "ok": True,
        "mode": "move_to_parent",
        "deleted_folders": 1,
        "moved_docs": moved_cnt,
    }


def reorder_folders(
    db: Database,
    notebook_id: str,
    parent_id: str,
    ordered_folder_ids: list[str],
) -> list[dict[str, Any]]:
    clean_parent = _norm_str(parent_id)
    with db.write_tx() as conn:
        for idx, fid in enumerate(ordered_folder_ids):
            conn.execute(
                "UPDATE library_folders SET sort_order = ?, updated_at = ? WHERE id = ? AND notebook_id = ? AND parent_id = ?",
                ((idx + 1) * 10, now_iso(), fid, notebook_id, clean_parent),
            )
        append_sync_log(conn, notebook_id, "folder", clean_parent or "root", "reorder", {"count": len(ordered_folder_ids)})
    return list_folders(db, notebook_id)


def reorder_documents(
    db: Database,
    notebook_id: str,
    ordered_doc_ids: list[str],
) -> list[dict[str, Any]]:
    """Persist explicit PDF/document ordering (sort_order = 10, 20, 30, ...) across the notebook.

    Any documents not included in ordered_doc_ids keep their relative order right after the ordered slice.
    """
    existing = db.list_documents(notebook_id)
    existing_ids = [str(d["id"]) for d in existing]
    valid_set = set(existing_ids)

    dedup_ordered: list[str] = []
    seen: set[str] = set()
    for did in ordered_doc_ids:
        if did in valid_set and did not in seen:
            dedup_ordered.append(did)
            seen.add(did)

    # Preserve remaining docs cleanly
    full_order = dedup_ordered + [did for did in existing_ids if did not in seen]

    with db.write_tx() as conn:
        for idx, did in enumerate(full_order):
            conn.execute(
                "UPDATE documents SET sort_order = ? WHERE id = ? AND notebook_id = ?",
                ((idx + 1) * 10, did, notebook_id),
            )
        append_sync_log(conn, notebook_id, "document", notebook_id, "reorder", {"count": len(full_order)})
    return db.list_documents(notebook_id)


def move_documents_to_folder(
    db: Database,
    notebook_id: str,
    doc_ids: list[str],
    folder_id: str = "",
    apply_folder_rules: bool = True,
) -> dict[str, Any]:
    clean_folder = _norm_str(folder_id)
    eff_rules: dict[str, Any] = {}
    if clean_folder:
        target = get_folder(db, clean_folder)
        if not target or target["notebook_id"] != notebook_id:
            raise ValueError("대상 폴더를 찾을 수 없습니다.")
        if apply_folder_rules:
            eff_rules = _resolve_effective_rules(db, clean_folder)

    moved = 0
    moved_ids: list[str] = []
    with db.write_tx() as conn:
        for did in doc_ids:
            row = conn.execute(
                "SELECT id, category, priority, is_pinned_default FROM documents WHERE id = ? AND notebook_id = ?",
                (did, notebook_id),
            ).fetchone()
            if not row:
                continue
            new_cat = eff_rules.get("default_category") or row["category"]
            new_prio = eff_rules["default_priority"] if eff_rules.get("default_priority") is not None else row["priority"]
            new_pin = int(bool(eff_rules["auto_pin"])) if eff_rules.get("auto_pin") is not None else row["is_pinned_default"]
            conn.execute(
                "UPDATE documents SET folder_id = ?, category = ?, priority = ?, is_pinned_default = ? WHERE id = ?",
                (clean_folder, new_cat, new_prio, new_pin, did),
            )
            moved += 1
            moved_ids.append(str(did))
        if moved > 0:
            bump_corpus_seq(conn, notebook_id)
            append_sync_log(
                conn,
                notebook_id,
                "document",
                clean_folder or "unfiled",
                "move_folder",
                {"moved": moved, "doc_ids": moved_ids, "folder_id": clean_folder},
            )
    if moved > 0:
        _clear_retrieval_cache_safe()
    return {"ok": True, "moved": moved, "folder_id": clean_folder, "applied_rules": eff_rules}


def get_folder_documents(
    db: Database,
    notebook_id: str,
    folder_id: str,
    recursive: bool = True,
    max_depth: int = 0,
) -> list[dict[str, Any]]:
    if folder_id == "__unfiled__":
        target_ids = {""}
    elif not folder_id or folder_id == "__all__":
        return db.list_documents(notebook_id)
    else:
        if recursive:
            target_ids = set(
                get_descendant_folder_ids(db, notebook_id, folder_id, include_self=True, max_depth=max_depth)
            )
        else:
            target_ids = {folder_id}

    return [d for d in db.list_documents(notebook_id) if str(d.get("folder_id") or "") in target_ids]


def apply_folder_rules_recursively(
    db: Database,
    folder_id: str,
    include_subfolders: bool = True,
    max_depth: int = 0,
) -> dict[str, Any]:
    """Recursively propagate a folder's rules (category, priority, auto_pin, recursive_include) to descendants and docs."""
    root = get_folder(db, folder_id)
    if not root:
        raise KeyError("폴더를 찾을 수 없습니다.")

    nb_id = root["notebook_id"]
    effective_depth = max_depth if max_depth > 0 else int(root.get("max_depth") or 0)
    target_folder_ids = (
        get_descendant_folder_ids(db, nb_id, folder_id, include_self=True, max_depth=effective_depth)
        if include_subfolders
        else [folder_id]
    )

    eff = _resolve_effective_rules(db, folder_id)
    folders_updated = 0
    docs_updated = 0
    ts = now_iso()

    with db.write_tx() as conn:
        # Update child folder inheritance flags & rules when include_subfolders=True
        for fid in target_folder_ids:
            if fid != folder_id:
                sets: list[str] = ["recursive_include = ?", "inherit_rules = 1", "updated_at = ?"]
                params: list[Any] = [int(bool(root["recursive_include"])), ts]
                if eff.get("default_category"):
                    sets.append("default_category = ?")
                    params.append(eff["default_category"])
                if eff.get("default_priority") is not None:
                    sets.append("default_priority = ?")
                    params.append(int(eff["default_priority"]))
                if eff.get("auto_pin") is not None:
                    sets.append("auto_pin = ?")
                    params.append(int(bool(eff["auto_pin"])))
                if eff.get("exclude_patterns"):
                    sets.append("exclude_patterns = ?")
                    params.append(eff["exclude_patterns"])
                params.append(fid)
                conn.execute(f"UPDATE library_folders SET {', '.join(sets)} WHERE id = ?", params)
                folders_updated += 1

        # Update all documents inside the resolved folder set
        if target_folder_ids:
            placeholders = ",".join("?" for _ in target_folder_ids)
            doc_sets: list[str] = []
            doc_params: list[Any] = []
            if eff.get("default_category"):
                doc_sets.append("category = ?")
                doc_params.append(eff["default_category"])
            if eff.get("default_priority") is not None:
                doc_sets.append("priority = ?")
                doc_params.append(int(eff["default_priority"]))
            if eff.get("auto_pin") is not None:
                doc_sets.append("is_pinned_default = ?")
                doc_params.append(int(bool(eff["auto_pin"])))

            if doc_sets:
                cur = conn.execute(
                    f"UPDATE documents SET {', '.join(doc_sets)} WHERE notebook_id = ? AND folder_id IN ({placeholders})",
                    [*doc_params, nb_id, *target_folder_ids],
                )
                docs_updated = int(cur.rowcount or 0)

        if docs_updated > 0:
            bump_corpus_seq(conn, nb_id)
        if docs_updated > 0 or folders_updated > 0:
            append_sync_log(
                conn,
                nb_id,
                "folder",
                folder_id,
                "apply_rules",
                {"folders_updated": folders_updated, "docs_updated": docs_updated},
            )

    if docs_updated > 0:
        _clear_retrieval_cache_safe()

    return {
        "ok": True,
        "folder_id": folder_id,
        "target_folders": len(target_folder_ids),
        "folders_updated": folders_updated,
        "docs_updated": docs_updated,
        "applied_rules": eff,
    }


def ensure_folder_path(
    db: Database,
    notebook_id: str,
    relative_segments: list[str],
    base_parent_id: str = "",
) -> str:
    """Ensure nested folders exist for relative_segments under base_parent_id; returns leaf folder_id."""
    cur_parent = _norm_str(base_parent_id)
    if cur_parent:
        p = get_folder(db, cur_parent)
        if not p or p["notebook_id"] != notebook_id:
            cur_parent = ""

    for raw_seg in relative_segments:
        seg = _norm_str(raw_seg)[:80]
        if not seg or seg in {".", ".."}:
            continue
        with db.connect() as conn:
            row = conn.execute(
                "SELECT id FROM library_folders WHERE notebook_id = ? AND parent_id = ? AND name = ?",
                (notebook_id, cur_parent, seg),
            ).fetchone()
        if row:
            cur_parent = str(row["id"])
        else:
            parent_obj = get_folder(db, cur_parent) if cur_parent else None
            created = create_folder(
                db=db,
                notebook_id=notebook_id,
                name=seg,
                parent_id=cur_parent,
                recursive_include=parent_obj["recursive_include"] if parent_obj else True,
                inherit_rules=bool(parent_obj["inherit_rules"]) if parent_obj else False,
                default_category=parent_obj["default_category"] if (parent_obj and parent_obj["inherit_rules"]) else "",
                default_priority=parent_obj["default_priority"] if (parent_obj and parent_obj["inherit_rules"]) else None,
                auto_pin=parent_obj["auto_pin"] if (parent_obj and parent_obj["inherit_rules"]) else None,
                exclude_patterns=parent_obj["exclude_patterns"] if (parent_obj and parent_obj["inherit_rules"]) else "",
                max_depth=parent_obj["max_depth"] if (parent_obj and parent_obj["inherit_rules"]) else 0,
            )
            cur_parent = created["id"]
    return cur_parent


def filter_documents_smart(
    db: Database,
    notebook_id: str,
    query_expr: str = "",
) -> list[dict[str, Any]]:
    """
    Filter documents using Smart View tokens:
    `tag:<tag>`, `folder:<name_or_id>`, `ocr:true|false`, `has:forms`, `review:overdue`,
    plus free-text substring matching on title/category/tags.
    """
    from datetime import date

    docs = db.list_documents(notebook_id)
    expr = (query_expr or "").strip()
    if not expr:
        return docs

    folders = list_folders(db, notebook_id)
    folder_name_map = {str(f["id"]): f"{f['name']} {f.get('path', '')}".lower() for f in folders}
    today_iso = date.today().isoformat()

    tokens = [t for t in expr.split() if t]
    out: list[dict[str, Any]] = []
    for d in docs:
        ok = True
        tags = [str(t).lower() for t in (d.get("tags") or [])]
        title_l = str(d.get("title") or "").lower()
        cat_l = str(d.get("category") or "").lower()
        fid = str(d.get("folder_id") or "")
        for tok in tokens:
            tl = tok.lower()
            if tl.startswith("tag:"):
                val = tl[4:]
                if not any(val in t for t in tags):
                    ok = False
                    break
            elif tl.startswith("folder:"):
                val = tl[7:]
                fname = folder_name_map.get(fid, "")
                if val != fid.lower() and val not in fname:
                    ok = False
                    break
            elif tl == "ocr:true":
                if int(d.get("ocr_pages") or 0) <= 0:
                    ok = False
                    break
            elif tl == "ocr:false":
                if int(d.get("ocr_pages") or 0) > 0:
                    ok = False
                    break
            elif tl == "has:forms":
                if int(d.get("form_count") or 0) <= 0:
                    ok = False
                    break
            elif tl == "review:overdue":
                nr = str(d.get("next_review_at") or "").strip()
                if not nr or nr >= today_iso:
                    ok = False
                    break
            else:
                if tl not in title_l and tl not in cat_l and not any(tl in t for t in tags):
                    ok = False
                    break
        if ok:
            out.append(d)
    return out
