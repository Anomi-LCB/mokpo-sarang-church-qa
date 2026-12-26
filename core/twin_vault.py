"""LEXIA Twin-Vault: Bidirectional .md <-> SQLite/FTS5 sync & Triple-Context Knowledge Graph."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from core.config import get_twin_vault_dir
from core.database import Database, append_sync_log, bump_corpus_seq
from core.ingest import chunk_pages, clean_text, ingest_file
from core.pdf_markdown import (
    _collect_doc_extra_meta,
    _safe_md_stem,
    build_document_markdown,
    get_document_markdown_path,
    save_document_markdown,
)
from core.retriever import clear_retrieval_cache

_FRONTMATTER_RE = re.compile(r"^---\s*\n([\s\S]*?)\n---\s*\n?", re.M)
_PAGE_MARKER_RE = re.compile(r"<!--\s*page:\s*(\d+)\s*-->")
_PAGE_QUOTE_HDR_RE = re.compile(r"^\s*>\s*\*\*p\.\d+\*\*(?:\s*\*\(OCR\)\*)?\s*$", re.M)
_SCRIPTURE_MENTION_RE = re.compile(
    r"(?<![가-힣A-Za-z])(창세기|출애굽기|레위기|민수기|신명기|여호수아|사사기|룻기|사무엘상|사무엘하|"
    r"열왕기상|열왕기하|역대상|역대하|에스라|느헤미야|에스더|욥기|시편|잠언|전도서|아가|이사야|"
    r"예레미야애가|예레미야|에스겔|다니엘|호세아|요엘|아모스|오바댜|요나|미가|나훔|하박국|스바냐|"
    r"학개|스가랴|말라기|마태복음|마가복음|누가복음|요한복음|사도행전|로마서|고린도전서|고린도후서|"
    r"갈라디아서|에베소서|빌립보서|골로새서|데살로니가전서|데살로니가후서|디모데전서|디모데후서|"
    r"디도서|빌레몬서|히브리서|야고보서|베드로전서|베드로후서|요한일서|요한이서|요한삼서|유다서|요한계시록|"
    r"창|출|레|민|신|수|삿|룻|삼상|삼하|왕상|왕하|대상|대하|스|느|에|욥|시|잠|전|아|사|"
    r"렘|애|겔|단|호|욜|암|옵|욘|미|나|합|습|학|슥|말|마|막|눅|요|행|롬|고전|고후|"
    r"갈|엡|빌|골|살전|살후|딤전|딤후|딛|몬|히|약|벧전|벧후|요일|요이|요삼|유|계)\s*"
    r"(\d{1,3})\s*[:장편]\s*(\d{1,3})?(?:\s*[-~–]\s*(\d{1,3}))?"
)


def _sha256_text(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def _parse_yaml_scalar(raw: str) -> str:
    s = raw.strip()
    if (s.startswith('"') and s.endswith('"')) or (s.startswith("'") and s.endswith("'")):
        s = s[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return s.strip()


def _parse_yaml_list(raw: str) -> list[str]:
    s = raw.strip()
    if s.startswith("[") and s.endswith("]"):
        inner = s[1:-1].strip()
        if not inner:
            return []
        return [_parse_yaml_scalar(part) for part in inner.split(",") if _parse_yaml_scalar(part)]
    return []


def parse_twin_vault_markdown(md_text: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Parse Twin-Vault YAML frontmatter and page sections back into structured doc metadata + pages."""
    meta: dict[str, Any] = {}
    body = md_text
    fm = _FRONTMATTER_RE.match(md_text)
    if fm:
        for ln in fm.group(1).splitlines():
            if ":" not in ln:
                continue
            k, v = ln.split(":", 1)
            key = k.strip()
            val = v.strip()
            if val.startswith("[") and val.endswith("]"):
                meta[key] = _parse_yaml_list(val)
            elif key in ("priority", "page_count", "ocr_pages", "total_chars", "page_offset"):
                try:
                    meta[key] = int(_parse_yaml_scalar(val))
                except ValueError:
                    meta[key] = 0
            else:
                meta[key] = _parse_yaml_scalar(val)
        body = md_text[fm.end() :]

    # Strip leading H1 title, meta summary blockquote, TOC, and cross-ref summary before first page marker
    markers = list(_PAGE_MARKER_RE.finditer(body))
    pages: list[dict[str, Any]] = []
    if markers:
        for idx, m in enumerate(markers):
            pno = int(m.group(1))
            start = m.end()
            end = markers[idx + 1].start() if idx + 1 < len(markers) else len(body)
            seg = body[start:end]
            is_ocr = bool(re.search(r">\s*\*\*p\.\d+\*\*\s*\*\(OCR\)\*", seg))
            seg = _PAGE_QUOTE_HDR_RE.sub("", seg)
            seg = re.sub(r"(?:^|\n)\s*---\s*(?:\n|$)", "\n", seg)
            # Demote markdown heading hashes inserted by format_page_to_markdown back to clean article lines
            clean_lines: list[str] = []
            for raw_ln in seg.splitlines():
                s = raw_ln.strip()
                if not s or s == "*(추출된 본문 없음)*":
                    continue
                if s == "#### 표":
                    clean_lines.append("[구조화 표]")
                    continue
                s = re.sub(r"^#{2,4}\s+", "", s)
                clean_lines.append(s)
            txt = clean_text("\n".join(clean_lines))
            pages.append(
                {
                    "page_no": pno,
                    "text": txt,
                    "is_ocr": is_ocr,
                    "has_table": "|" in txt or "[구조화 표]" in txt,
                    "has_form": False,
                }
            )
    else:
        # Standalone plain markdown without <!-- page: N --> markers
        clean_lines = []
        for raw_ln in body.splitlines():
            s = re.sub(r"^#{1,6}\s+", "", raw_ln).strip()
            if s and not s.startswith("> **분류**"):
                clean_lines.append(s)
        txt = clean_text("\n".join(clean_lines))
        pages.append({"page_no": 1, "text": txt, "is_ocr": False, "has_table": "|" in txt, "has_form": False})

    return meta, pages


def _compute_db_doc_sig(doc: dict[str, Any], pages: list[dict[str, Any]]) -> str:
    payload = {
        "title": doc.get("title") or "",
        "category": doc.get("category") or "",
        "priority": int(doc.get("priority") or 50),
        "tags": doc.get("tags") or [],
        "effective_from": doc.get("effective_from") or "",
        "effective_to": doc.get("effective_to") or "",
        "superseded_by": doc.get("superseded_by") or "",
        "page_offset": int(doc.get("page_offset") or 0),
        "pages": [(int(p.get("page_no") or 1), str(p.get("text") or "")) for p in pages],
    }
    return _sha256_text(json.dumps(payload, ensure_ascii=False, sort_keys=True))


def _load_vault_state(state_file: Path) -> dict[str, dict[str, str]]:
    if state_file.exists():
        try:
            data = json.loads(state_file.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {str(k): dict(v) for k, v in data.items() if isinstance(v, dict)}
        except Exception:
            pass
    return {}


def _save_vault_state(state_file: Path, state: dict[str, dict[str, str]]) -> None:
    state_file.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def sync_twin_vault(
    db: Database,
    notebook_id: str,
    vault_dir: Path | None = None,
) -> dict[str, Any]:
    """
    Bidirectional 3-way hash sync between plain .md files in Twin-Vault and SQLite FTS5/chunks.
    - Detects external edits to .md files, records a `document_versions` snapshot, re-chunks & updates FTS5
      without re-OCR, refreshes .md.gz, and bumps `corpus_seq`.
    - Imports brand-new .md files placed in `vault_dir`.
    - Exports missing or DB-updated documents cleanly as plain .md files.
    """
    vdir = Path(vault_dir) if vault_dir is not None else get_twin_vault_dir(notebook_id)
    vdir.mkdir(parents=True, exist_ok=True)
    state_file = vdir / ".twin_vault_state.json"
    state = _load_vault_state(state_file)

    docs = [d for d in db.list_documents(notebook_id) if d.get("status") == "ready"]
    doc_by_id = {str(d["id"]): d for d in docs}

    # Index existing .md files in vault_dir by parsed frontmatter doc_id or filename prefix
    md_files = sorted(p for p in vdir.glob("*.md") if p.is_file() and not p.name.startswith("."))
    file_by_doc_id: dict[str, Path] = {}
    new_md_files: list[Path] = []
    parsed_cache: dict[Path, tuple[dict[str, Any], list[dict[str, Any]], str]] = {}

    for mf in md_files:
        raw = mf.read_text(encoding="utf-8")
        meta, parsed_pages = parse_twin_vault_markdown(raw)
        fhash = _sha256_text(raw)
        parsed_cache[mf] = (meta, parsed_pages, fhash)
        did = str(meta.get("doc_id") or "").strip()
        if not did:
            for known_id in doc_by_id:
                if mf.name.startswith(f"{known_id}_"):
                    did = known_id
                    break
        if did and did in doc_by_id:
            file_by_doc_id[did] = mf
        else:
            new_md_files.append(mf)

    exported_docs = 0
    imported_docs = 0
    updated_docs = 0
    unchanged_docs = 0
    conflicts: list[dict[str, Any]] = []

    for doc in docs:
        did = str(doc["id"])
        pages = db.get_document_pages(did)
        db_sig = _compute_db_doc_sig(doc, pages)
        prev = state.get(did)
        mf = file_by_doc_id.get(did)

        if mf is None:
            extra_meta = _collect_doc_extra_meta(db, doc)
            rendered = build_document_markdown(doc, pages, include_toc=True, extra_meta=extra_meta)
            target = vdir / f"{did}_{_safe_md_stem(doc['title'])}.md"
            target.write_text(rendered, encoding="utf-8")
            state[did] = {
                "md_sha256": _sha256_text(rendered),
                "db_sig": db_sig,
                "file_name": target.name,
            }
            exported_docs += 1
            continue

        meta, parsed_pages, cur_md_sha = parsed_cache[mf]
        if prev is None:
            # First time pairing an existing .md file: compare normalized page text against DB
            db_texts = [(int(p["page_no"]), clean_text(str(p.get("text") or ""))) for p in pages]
            md_texts = [(int(p["page_no"]), clean_text(str(p.get("text") or ""))) for p in parsed_pages]
            if db_texts == md_texts and meta.get("tags", doc.get("tags", [])) == (doc.get("tags") or []):
                state[did] = {"md_sha256": cur_md_sha, "db_sig": db_sig, "file_name": mf.name}
                unchanged_docs += 1
                continue
            md_changed = True
            db_changed = False
        else:
            md_changed = cur_md_sha != prev.get("md_sha256", "")
            db_changed = db_sig != prev.get("db_sig", "")

        if not md_changed and not db_changed:
            unchanged_docs += 1
            continue

        if md_changed and db_changed:
            conflicts.append(
                {
                    "doc_id": did,
                    "title": doc["title"],
                    "file_name": mf.name,
                    "reason": "both_modified",
                }
            )
            continue

        if db_changed and not md_changed:
            extra_meta = _collect_doc_extra_meta(db, doc)
            rendered = build_document_markdown(doc, pages, include_toc=True, extra_meta=extra_meta)
            mf.write_text(rendered, encoding="utf-8")
            state[did] = {"md_sha256": _sha256_text(rendered), "db_sig": db_sig, "file_name": mf.name}
            exported_docs += 1
            continue

        # md_changed and not db_changed -> incremental DB update with version snapshot!
        old_md_gz = get_document_markdown_path(doc)
        db.record_document_version(
            doc_id=did,
            content_hash=str(doc.get("content_hash") or ""),
            note="Twin-Vault 외부 .md 편집 동기화 전 자동 스냅샷",
            diff_summary=f"pages={len(pages)} -> {len(parsed_pages)}",
            snapshot_md_gz_path=str(old_md_gz) if old_md_gz else "",
        )

        # Preserve existing ocr_bboxes_json per page_no where available
        old_bbox_by_pno = {int(p["page_no"]): p.get("ocr_bboxes_json", "[]") for p in pages}
        for p in parsed_pages:
            p["ocr_bboxes_json"] = old_bbox_by_pno.get(int(p["page_no"]), "[]")

        new_title = str(meta.get("title") or doc["title"]).strip() or doc["title"]
        new_cat = str(meta.get("category") or doc["category"]).strip() or doc["category"]
        new_prio = int(meta.get("priority") if meta.get("priority") is not None else doc["priority"])
        new_tags = meta.get("tags") if isinstance(meta.get("tags"), list) else (doc.get("tags") or [])

        new_chunks = chunk_pages(parsed_pages, doc_title=new_title, doc_category=new_cat)
        total_chars = sum(len(str(p.get("text") or "")) for p in parsed_pages)
        db.replace_document_content(did, notebook_id, parsed_pages, new_chunks)

        updated_doc = dict(doc)
        updated_doc["title"] = new_title
        updated_doc["category"] = new_cat
        updated_doc["priority"] = new_prio
        updated_doc["page_count"] = len(parsed_pages)
        updated_doc["total_chars"] = total_chars
        updated_doc["content_hash"] = cur_md_sha
        if "effective_from" in meta:
            updated_doc["effective_from"] = str(meta["effective_from"] or "")
        if "effective_to" in meta:
            updated_doc["effective_to"] = str(meta["effective_to"] or "")
        if "superseded_by" in meta:
            updated_doc["superseded_by"] = str(meta["superseded_by"] or "")
        if "next_review_at" in meta:
            updated_doc["next_review_at"] = str(meta["next_review_at"] or "")
        if "page_offset" in meta:
            updated_doc["page_offset"] = int(meta["page_offset"] or 0)
        db.upsert_document(updated_doc)
        db.update_document_library_meta(did, tags=[str(t) for t in new_tags])

        try:
            save_document_markdown(db, did, pages=parsed_pages)
        except Exception:
            pass

        refreshed_doc = db.get_document(did) or updated_doc
        refreshed_pages = db.get_document_pages(did)
        new_db_sig = _compute_db_doc_sig(refreshed_doc, refreshed_pages)
        state[did] = {"md_sha256": cur_md_sha, "db_sig": new_db_sig, "file_name": mf.name}
        updated_docs += 1

    # Import brand-new .md files added to vault_dir
    for mf in new_md_files:
        meta, _parsed_pages, cur_md_sha = parsed_cache[mf]
        res_docs = ingest_file(
            db=db,
            notebook_id=notebook_id,
            source_path=mf,
            title=str(meta.get("title") or mf.stem),
            category=str(meta.get("category") or "일반 자료"),
            priority=int(meta.get("priority") or 50),
        )
        for nd in res_docs:
            nd_id = str(nd["id"])
            if isinstance(meta.get("tags"), list):
                db.update_document_library_meta(nd_id, tags=[str(t) for t in meta["tags"]])
            nd_full = db.get_document(nd_id) or nd
            nd_pages = db.get_document_pages(nd_id)
            state[nd_id] = {
                "md_sha256": cur_md_sha,
                "db_sig": _compute_db_doc_sig(nd_full, nd_pages),
                "file_name": mf.name,
            }
            imported_docs += 1

    if updated_docs > 0 or imported_docs > 0:
        with db.write_tx() as conn:
            bump_corpus_seq(conn, notebook_id)
            append_sync_log(
                conn,
                notebook_id,
                "twin_vault",
                notebook_id,
                "sync",
                {"updated": updated_docs, "imported": imported_docs, "exported": exported_docs},
            )
        clear_retrieval_cache()

    _save_vault_state(state_file, state)
    return {
        "ok": True,
        "notebook_id": notebook_id,
        "vault_dir": str(vdir),
        "exported_docs": exported_docs,
        "imported_docs": imported_docs,
        "updated_docs": updated_docs,
        "unchanged_docs": unchanged_docs,
        "conflicts": conflicts,
    }


def build_triple_context_graph(
    db: Database,
    notebook_id: str,
    doc_id: str | None = None,
) -> dict[str, Any]:
    """
    Build Triple-Context Knowledge Graph (`chunk_refs` + Scripture refs + `forms_catalog`)
    for either the whole notebook (`doc_id=None`) or a local document ego-graph (`doc_id=...`).
    """
    docs = [d for d in db.list_documents(notebook_id) if d.get("status") == "ready"]
    doc_map = {str(d["id"]): d for d in docs}

    nodes: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, Any]] = []
    seen_edges: set[tuple[str, str, str]] = set()

    def _add_node(nid: str, **attrs: Any) -> None:
        if nid not in nodes:
            nodes[nid] = {"id": nid, **attrs}

    def _add_edge(src: str, dst: str, kind: str, **attrs: Any) -> None:
        key = (src, dst, kind)
        if key in seen_edges:
            return
        seen_edges.add(key)
        edges.append({"source": src, "target": dst, "kind": kind, **attrs})

    target_docs = [doc_map[doc_id]] if (doc_id and doc_id in doc_map) else docs
    for d in target_docs:
        did = str(d["id"])
        _add_node(
            did,
            type="doc",
            label=d["title"],
            category=d.get("category") or "",
            priority=int(d.get("priority") or 50),
            superseded_by=str(d.get("superseded_by") or ""),
        )

    with db.connect() as conn:
        # 1. Legal Cross-References (chunk_refs)
        if doc_id:
            ref_rows = conn.execute(
                """
                SELECT r.*, c.heading AS src_heading, c.parent_key AS src_parent_key, c.page_start
                FROM chunk_refs r
                JOIN chunks c ON c.id = r.source_chunk_id
                WHERE r.notebook_id = ? AND r.doc_id = ?
                LIMIT 250
                """,
                (notebook_id, doc_id),
            ).fetchall()
        else:
            ref_rows = conn.execute(
                """
                SELECT r.*, c.heading AS src_heading, c.parent_key AS src_parent_key, c.page_start
                FROM chunk_refs r
                JOIN chunks c ON c.id = r.source_chunk_id
                WHERE r.notebook_id = ?
                LIMIT 400
                """,
                (notebook_id,),
            ).fetchall()

        for r in ref_rows:
            src_did = str(r["doc_id"])
            src_pk = str(r["src_parent_key"] or r["src_heading"] or f"p{r['page_start']}")
            src_cid = f"{src_did}#{src_pk}"
            _add_node(
                src_cid,
                type="clause",
                label=str(r["src_heading"] or src_pk),
                doc_id=src_did,
                page=int(r["page_start"] or 1),
            )
            _add_edge(src_did, src_cid, "has_clause")

            hint = str(r["target_doc_hint"] or "")
            target_did = src_did
            if hint:
                for cand_id, cand_d in doc_map.items():
                    if hint in cand_d["title"]:
                        target_did = cand_id
                        _add_node(
                            target_did,
                            type="doc",
                            label=cand_d["title"],
                            category=cand_d.get("category") or "",
                            priority=int(cand_d.get("priority") or 50),
                        )
                        break
            target_ref = str(r["ref_target"] or "")
            if target_ref:
                dst_cid = f"{target_did}#{target_ref}"
                _add_node(dst_cid, type="clause", label=target_ref, doc_id=target_did)
                _add_edge(
                    src_cid,
                    dst_cid,
                    f"ref_{r['ref_type'] or 'article'}",
                    is_proviso=bool(int(r["is_proviso"] or 0)),
                )

        # 2. Forms Catalog links
        if doc_id:
            f_rows = conn.execute(
                "SELECT id, doc_id, title, category, page_start FROM forms_catalog WHERE notebook_id = ? AND doc_id = ?",
                (notebook_id, doc_id),
            ).fetchall()
        else:
            f_rows = conn.execute(
                "SELECT id, doc_id, title, category, page_start FROM forms_catalog WHERE notebook_id = ?",
                (notebook_id,),
            ).fetchall()
        for fr in f_rows:
            fid = str(fr["id"])
            fdid = str(fr["doc_id"])
            _add_node(
                fid,
                type="form",
                label=str(fr["title"]),
                category=str(fr["category"] or "서식"),
                doc_id=fdid,
                page=int(fr["page_start"] or 1),
            )
            if fdid in nodes:
                _add_edge(fdid, fid, "contains_form")

        # 3. Scripture / Bible mentions across target docs
        for d in target_docs:
            did = str(d["id"])
            p_rows = conn.execute(
                "SELECT page_no, text FROM pages WHERE doc_id = ? ORDER BY page_no ASC LIMIT 120",
                (did,),
            ).fetchall()
            seen_refs_for_doc: set[str] = set()
            for pr in p_rows:
                txt = str(pr["text"] or "")
                for sm in _SCRIPTURE_MENTION_RE.finditer(txt):
                    bk, ch = sm.group(1), sm.group(2)
                    v1 = sm.group(3)
                    ref_lbl = f"{bk} {ch}:{v1}" if v1 else f"{bk} {ch}장"
                    if ref_lbl in seen_refs_for_doc:
                        continue
                    seen_refs_for_doc.add(ref_lbl)
                    sid = f"bible:{ref_lbl}"
                    _add_node(sid, type="scripture", label=ref_lbl)
                    _add_edge(did, sid, "cites_scripture", page=int(pr["page_no"] or 1))
                    if len(seen_refs_for_doc) >= 24:
                        break
                if len(seen_refs_for_doc) >= 24:
                    break

        # 4. Annotations summary per document
        for d in target_docs:
            did = str(d["id"])
            ann_cnt = int(
                conn.execute("SELECT COUNT(*) FROM annotations WHERE doc_id = ?", (did,)).fetchone()[0]
            )
            if did in nodes:
                nodes[did]["annotation_count"] = ann_cnt

    return {
        "notebook_id": notebook_id,
        "doc_id": doc_id,
        "nodes": list(nodes.values()),
        "edges": edges,
    }
