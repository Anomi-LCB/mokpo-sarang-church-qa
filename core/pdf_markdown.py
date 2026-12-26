"""LEXIA Native PDF -> Markdown (.md) conversion & persistent archive engine."""
from __future__ import annotations

import gzip
import io
import os
import re
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.config import get_markdown_dir
from core.database import Database

_PART_RE = re.compile(r"^(제\s*\d+\s*편[^\n]{0,40}|(?:[ⅠⅡⅢⅣⅤⅥ]+|IV|VI|III|II|I|V)\.\s+[^\n]{2,40})$")
_CHAPTER_RE = re.compile(r"^(제\s*\d+\s*장[^\n]{0,50})$")
_ARTICLE_RE = re.compile(
    r"^(제\s*\d+\s*조(?:\s*의\s*\d+)?[^\n]{0,65}|"
    r"문\s*\d+\.\s*[^\n]{2,80}|"
    r"\[?별표\s*\d*\]?[^\n]{0,60}|"
    r"부\s*칙[^\n]{0,40})$"
)
_LIST_ITEM_RE = re.compile(r"^(?:[-*•·]\s+|\d+[.)]\s+|[①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮]\s*|[가-하][.)]\s+|\(\d+\)\s+)")
_SENTENCE_END_RE = re.compile(r"[.!?。:：다요음함됨임”\"')」』]$")


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _safe_md_stem(title: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", str(title or "")).strip()
    cleaned = re.sub(r"\s+", "_", cleaned).strip("._")
    return (cleaned[:80] if cleaned else "document")


def _yaml_scalar(value: Any) -> str:
    s = str(value if value is not None else "")
    s = s.replace("\r", " ").replace("\n", " ").strip()
    if not s or any(ch in s for ch in ':#{}[]&*!|>%@`"\''):
        escaped = s.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    return s


def format_page_to_markdown(
    page_text: str,
    page_no: int,
    is_ocr: bool = False,
) -> tuple[str, list[tuple[int, str, int]]]:
    """Convert raw extracted page text (including Markdown tables) into clean Markdown."""
    headings: list[tuple[int, str, int]] = []
    if not page_text or not page_text.strip():
        return "", headings

    raw_lines = page_text.replace("\r\n", "\n").replace("\r", "\n").splitlines()
    blocks: list[str] = []
    para_buf: list[str] = []
    table_buf: list[str] = []

    def _flush_para() -> None:
        if not para_buf:
            return
        joined = para_buf[0]
        for nxt in para_buf[1:]:
            if joined.endswith("-"):
                joined = joined[:-1] + nxt
            else:
                joined = joined + " " + nxt
        blocks.append(joined.strip())
        para_buf.clear()

    def _flush_table() -> None:
        if not table_buf:
            return
        blocks.append("\n".join(table_buf))
        table_buf.clear()

    for raw in raw_lines:
        ln = raw.strip()
        if not ln:
            _flush_para()
            _flush_table()
            continue

        # Preserve Markdown table blocks verbatim
        if ln.startswith("|") and ln.endswith("|") and ln.count("|") >= 2:
            _flush_para()
            table_buf.append(ln)
            continue
        if table_buf:
            _flush_table()

        if ln == "[구조화 표]":
            _flush_para()
            blocks.append("#### 표")
            continue

        # Promote Korean structural headings
        norm_h = re.sub(r"제\s*(\d+)\s*([편장절조항관])", r"제\1\2", ln)
        if _PART_RE.match(norm_h) and len(norm_h) <= 60:
            _flush_para()
            blocks.append(f"## {norm_h}")
            headings.append((2, norm_h, page_no))
            continue
        if _CHAPTER_RE.match(norm_h) and len(norm_h) <= 70:
            _flush_para()
            blocks.append(f"### {norm_h}")
            headings.append((3, norm_h, page_no))
            continue
        if _ARTICLE_RE.match(norm_h) and len(norm_h) <= 85:
            _flush_para()
            blocks.append(f"#### {norm_h}")
            headings.append((4, norm_h, page_no))
            continue

        # Keep existing Markdown headings untouched
        if re.match(r"^#{1,6}\s+", ln):
            _flush_para()
            blocks.append(ln)
            continue

        # Preserve list / numbered / bullet items on their own lines
        if _LIST_ITEM_RE.match(ln):
            _flush_para()
            if ln.startswith(("• ", "· ")):
                ln = "- " + ln[2:].strip()
            blocks.append(ln)
            continue

        # Smart paragraph merging for broken PDF mid-sentence line wraps
        if para_buf and _SENTENCE_END_RE.search(para_buf[-1]) and len(para_buf[-1]) >= 28:
            _flush_para()
        para_buf.append(ln)

    _flush_para()
    _flush_table()
    return "\n\n".join(b for b in blocks if b.strip()), headings


def build_document_markdown(
    doc: dict[str, Any],
    pages: list[dict[str, Any]],
    include_toc: bool = True,
    extra_meta: dict[str, Any] | None = None,
) -> str:
    """Build a complete archival Markdown document with lossless Twin-Vault YAML frontmatter, full TOC, and page markers."""
    title = str(doc.get("title") or doc.get("original_filename") or "문서").strip()
    page_count = len(pages) if pages else int(doc.get("page_count") or 0)
    ocr_pages = sum(1 for p in pages if p.get("is_ocr")) if pages else int(doc.get("ocr_pages") or 0)
    total_chars = sum(len(str(p.get("text") or "")) for p in pages) if pages else int(doc.get("total_chars") or 0)
    generated_at = _now_iso()
    meta = extra_meta or {}

    page_sections: list[str] = []
    all_headings: list[tuple[int, str, int]] = []
    for p in pages:
        pno = int(p.get("page_no") or 1)
        is_ocr = bool(p.get("is_ocr"))
        raw_txt = str(p.get("text") or "")
        body_md, p_headings = format_page_to_markdown(raw_txt, pno, is_ocr=is_ocr)
        all_headings.extend(p_headings)
        marker = f"> **p.{pno}** *(OCR)*" if is_ocr else f"> **p.{pno}**"
        if body_md:
            page_sections.append(f"<!-- page: {pno} -->\n{marker}\n\n{body_md}")
        else:
            page_sections.append(f"<!-- page: {pno} -->\n{marker}\n\n*(추출된 본문 없음)*")

    tags = meta.get("tags") if "tags" in meta else (doc.get("tags") or [])
    folder_path = str(meta.get("folder_path") or "")
    content_hash = str(meta.get("content_hash") if "content_hash" in meta else (doc.get("content_hash") or ""))
    effective_from = str(doc.get("effective_from") or "")
    effective_to = str(doc.get("effective_to") or "")
    superseded_by = str(doc.get("superseded_by") or "")
    next_review_at = str(doc.get("next_review_at") or "")
    page_offset = int(doc.get("page_offset") or 0)
    form_titles: list[str] = list(meta.get("forms") or [])
    chunk_ref_links: list[str] = list(meta.get("chunk_refs") or [])

    fm_lines = [
        "---",
        f"title: {_yaml_scalar(title)}",
        f"doc_id: {_yaml_scalar(doc.get('id') or '')}",
        f"notebook_id: {_yaml_scalar(doc.get('notebook_id') or '')}",
        f"category: {_yaml_scalar(doc.get('category') or '일반 자료')}",
        f"priority: {int(doc.get('priority') or 50)}",
        f"tags: [{', '.join(_yaml_scalar(t) for t in tags)}]",
        f"folder_path: {_yaml_scalar(folder_path)}",
        f"content_hash: {_yaml_scalar(content_hash)}",
        f"effective_from: {_yaml_scalar(effective_from)}",
        f"effective_to: {_yaml_scalar(effective_to)}",
        f"superseded_by: {_yaml_scalar(superseded_by)}",
        f"next_review_at: {_yaml_scalar(next_review_at)}",
        f"page_offset: {page_offset}",
        f"forms: [{', '.join(_yaml_scalar(ft) for ft in form_titles)}]",
        f"chunk_refs: [{', '.join(_yaml_scalar(lk) for lk in chunk_ref_links)}]",
        f"file_type: {_yaml_scalar(doc.get('file_type') or 'pdf')}",
        f"source_file: {_yaml_scalar(doc.get('original_filename') or '')}",
        f"page_count: {page_count}",
        f"ocr_pages: {ocr_pages}",
        f"total_chars: {total_chars}",
        f"generated_at: {_yaml_scalar(generated_at)}",
        'generator: "LEXIA Markdown Engine"',
        "---",
    ]

    meta_summary = (
        f"> **분류**: {doc.get('category') or '일반 자료'} · "
        f"**원본**: `{doc.get('original_filename') or '-'}` · "
        f"**분량**: {page_count}쪽"
        + (f" (OCR {ocr_pages}쪽)" if ocr_pages else "")
        + f" · **변환**: {generated_at[:10]}"
    )

    parts = ["\n".join(fm_lines), f"# {title}", meta_summary]

    if include_toc and all_headings:
        toc_lines = ["## 목차", ""]
        for lvl, htxt, pno in all_headings:
            indent = "  " * max(0, lvl - 2)
            toc_lines.append(f"{indent}- {htxt} *(p.{pno})*")
        parts.append("\n".join(toc_lines))

    if chunk_ref_links:
        ref_lines = ["## 조항 교차참조", ""] + [f"- {lk}" for lk in chunk_ref_links]
        parts.append("\n".join(ref_lines))

    if page_sections:
        parts.append("\n\n---\n\n".join(page_sections))
    else:
        parts.append("*(추출된 페이지 본문이 없습니다.)*")

    return "\n\n".join(parts).strip() + "\n"


def _read_markdown_file(path: Path) -> str:
    if path.name.endswith(".gz"):
        with gzip.open(path, "rt", encoding="utf-8") as gf:
            return gf.read()
    return path.read_text(encoding="utf-8")


def get_document_markdown_path(doc: dict[str, Any]) -> Path | None:
    nb_id = str(doc.get("notebook_id") or "").strip()
    doc_id = str(doc.get("id") or "").strip()
    if not nb_id or not doc_id:
        return None
    md_dir = get_markdown_dir(nb_id)
    gz_matches = sorted(
        (p for p in md_dir.glob(f"{doc_id}_*.md.gz") if p.is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if gz_matches:
        return gz_matches[0]
    raw_matches = sorted(
        (p for p in md_dir.glob(f"{doc_id}_*.md") if p.is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return raw_matches[0] if raw_matches else None


def _collect_doc_extra_meta(db: Database, doc: dict[str, Any]) -> dict[str, Any]:
    """Gather lossless Twin-Vault metadata (folder_path, forms, [[doc#clause]] wikilinks)."""
    nb_id = str(doc.get("notebook_id") or "")
    doc_id = str(doc.get("id") or "")
    folder_path = ""
    fid = str(doc.get("folder_id") or "")
    if fid and nb_id:
        try:
            from core.library_folders import list_folders

            for f in list_folders(db, nb_id):
                if f["id"] == fid:
                    folder_path = str(f.get("path") or f.get("name") or "")
                    break
        except Exception:
            pass

    forms: list[str] = []
    chunk_refs: list[str] = []
    try:
        with db.connect() as conn:
            f_rows = conn.execute(
                "SELECT title FROM forms_catalog WHERE doc_id = ? ORDER BY page_start ASC",
                (doc_id,),
            ).fetchall()
            forms = [str(r["title"]) for r in f_rows if r["title"]]
            r_rows = conn.execute(
                "SELECT DISTINCT ref_target, target_doc_hint FROM chunk_refs WHERE doc_id = ? ORDER BY id ASC",
                (doc_id,),
            ).fetchall()
            seen_links: set[str] = set()
            for r in r_rows:
                target = str(r["ref_target"] or "").strip()
                hint = str(r["target_doc_hint"] or "").strip() or str(doc.get("title") or doc_id)
                if target:
                    wl = f"[[{hint}#{target}]]"
                    if wl not in seen_links:
                        seen_links.add(wl)
                        chunk_refs.append(wl)
    except Exception:
        pass

    return {
        "tags": doc.get("tags") or [],
        "folder_path": folder_path,
        "content_hash": str(doc.get("content_hash") or ""),
        "forms": forms,
        "chunk_refs": chunk_refs,
    }


def save_document_markdown(
    db: Database,
    doc_id: str,
    pages: list[dict[str, Any]] | None = None,
    compress: bool | None = None,
) -> dict[str, Any]:
    doc = db.get_document(doc_id)
    if not doc:
        raise ValueError(f"문서를 찾을 수 없습니다: {doc_id}")
    if compress is None:
        try:
            from core.compact_storage import load_storage_policy

            compress = bool(load_storage_policy(db).get("compact_markdown_gzip", True))
        except Exception:
            compress = True

    page_rows = pages if pages is not None else db.get_document_pages(doc_id)
    extra_meta = _collect_doc_extra_meta(db, doc)
    md_text = build_document_markdown(doc, page_rows, include_toc=True, extra_meta=extra_meta)
    raw_bytes = md_text.encode("utf-8")

    md_dir = get_markdown_dir(doc["notebook_id"])
    ext = ".md.gz" if compress else ".md"
    target = md_dir / f"{doc['id']}_{_safe_md_stem(doc['title'])}{ext}"

    # Clean stale renamed or legacy-format .md / .md.gz files for the same doc_id
    for pattern in (f"{doc['id']}_*.md", f"{doc['id']}_*.md.gz"):
        for old in md_dir.glob(pattern):
            if old.resolve() != target.resolve():
                try:
                    old.unlink(missing_ok=True)
                except OSError:
                    pass

    # Atomic write
    fd, tmp_name = tempfile.mkstemp(prefix=".md_tmp_", suffix=ext, dir=str(md_dir))
    try:
        payload = gzip.compress(raw_bytes, compresslevel=9) if compress else raw_bytes
        with os.fdopen(fd, "wb") as f:
            f.write(payload)
        os.replace(tmp_name, str(target))
    except Exception:
        try:
            Path(tmp_name).unlink(missing_ok=True)
        except OSError:
            pass
        raise

    st = target.stat()
    return {
        "doc_id": doc["id"],
        "title": doc["title"],
        "file_name": target.name,
        "path": str(target),
        "size_bytes": st.st_size,
        "raw_bytes": len(raw_bytes),
        "compressed": bool(compress),
        "char_count": len(md_text),
        "page_count": len(page_rows),
        "updated_at": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).astimezone().isoformat(timespec="seconds"),
    }


def ensure_document_markdown(
    db: Database,
    doc_id: str,
    refresh: bool = False,
) -> dict[str, Any]:
    doc = db.get_document(doc_id)
    if not doc:
        raise ValueError(f"문서를 찾을 수 없습니다: {doc_id}")

    if not refresh:
        existing = get_document_markdown_path(doc)
        if existing is not None and existing.exists() and existing.stat().st_size > 0:
            content = _read_markdown_file(existing)
            st = existing.stat()
            return {
                "doc_id": doc["id"],
                "title": doc["title"],
                "file_name": existing.name,
                "path": str(existing),
                "size_bytes": st.st_size,
                "raw_bytes": len(content.encode("utf-8")),
                "compressed": existing.name.endswith(".gz"),
                "char_count": len(content),
                "page_count": int(doc.get("page_count") or 0),
                "updated_at": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).astimezone().isoformat(timespec="seconds"),
                "content": content,
            }

    info = save_document_markdown(db, doc_id)
    content = _read_markdown_file(Path(info["path"]))
    return {**info, "content": content}


def delete_document_markdown(notebook_id: str, doc_id: str) -> int:
    if not notebook_id or not doc_id:
        return 0
    md_dir = get_markdown_dir(notebook_id)
    deleted = 0
    for pattern in (f"{doc_id}_*.md", f"{doc_id}_*.md.gz"):
        for p in md_dir.glob(pattern):
            try:
                p.unlink(missing_ok=True)
                deleted += 1
            except OSError:
                pass
    return deleted


def convert_pdf_file_to_markdown(
    pdf_path: Path,
    title: str = "",
    category: str = "일반 자료",
    ocr_dpi: int = 200,
) -> tuple[str, dict[str, Any]]:
    """Convert any standalone PDF file on disk into structured Markdown."""
    from core.ingest import _extract_pdf_pages

    pages, ocr_cnt = _extract_pdf_pages(pdf_path, ocr_dpi=ocr_dpi)
    doc_title = (title or pdf_path.stem).strip() or "document"
    pseudo_doc = {
        "id": "",
        "notebook_id": "",
        "title": doc_title,
        "original_filename": pdf_path.name,
        "file_type": "pdf",
        "category": category,
        "priority": 50,
        "page_count": len(pages),
        "ocr_pages": ocr_cnt,
        "total_chars": sum(len(str(p.get("text") or "")) for p in pages),
    }
    md_text = build_document_markdown(pseudo_doc, pages, include_toc=True)
    return md_text, {
        "title": doc_title,
        "page_count": len(pages),
        "ocr_pages": ocr_cnt,
        "char_count": len(md_text),
    }


def sync_notebook_markdowns(
    db: Database,
    notebook_id: str,
    doc_ids: list[str] | None = None,
    force: bool = False,
) -> dict[str, Any]:
    docs = [d for d in db.list_documents(notebook_id) if d.get("status") == "ready"]
    if doc_ids:
        id_set = set(doc_ids)
        docs = [d for d in docs if d["id"] in id_set]

    converted = 0
    skipped = 0
    failed = 0
    files: list[dict[str, Any]] = []
    for d in docs:
        try:
            existing = get_document_markdown_path(d)
            if not force and existing is not None and existing.exists() and existing.stat().st_size > 0 and existing.name.endswith(".gz"):
                skipped += 1
                st = existing.stat()
                files.append(
                    {
                        "doc_id": d["id"],
                        "title": d["title"],
                        "file_name": existing.name,
                        "size_bytes": st.st_size,
                        "status": "skipped",
                    }
                )
                continue
            info = save_document_markdown(db, d["id"], compress=True)
            converted += 1
            files.append(
                {
                    "doc_id": info["doc_id"],
                    "title": info["title"],
                    "file_name": info["file_name"],
                    "size_bytes": info["size_bytes"],
                    "status": "converted",
                }
            )
        except Exception:
            failed += 1
    return {
        "notebook_id": notebook_id,
        "output_dir": str(get_markdown_dir(notebook_id)),
        "total": len(docs),
        "converted": converted,
        "skipped": skipped,
        "failed": failed,
        "files": files,
    }


def get_notebook_markdown_status(db: Database, notebook_id: str) -> dict[str, Any]:
    docs = [d for d in db.list_documents(notebook_id) if d.get("status") == "ready"]
    total_bytes = 0
    files: list[dict[str, Any]] = []
    for d in docs:
        p = get_document_markdown_path(d)
        if p is not None and p.exists():
            st = p.stat()
            total_bytes += st.st_size
            files.append(
                {
                    "doc_id": d["id"],
                    "title": d["title"],
                    "file_name": p.name,
                    "size_bytes": st.st_size,
                    "updated_at": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).astimezone().isoformat(timespec="seconds"),
                }
            )
    return {
        "notebook_id": notebook_id,
        "output_dir": str(get_markdown_dir(notebook_id)),
        "total_docs": len(docs),
        "converted_count": len(files),
        "total_bytes": total_bytes,
        "files": files,
    }


def build_markdown_export_zip(
    db: Database,
    notebook_id: str,
    doc_ids: list[str] | None = None,
) -> tuple[bytes, int]:
    """Ensure .md archives exist for target documents and bundle them into a folder-organized ZIP."""
    docs = [d for d in db.list_documents(notebook_id) if d.get("status") == "ready"]
    if doc_ids:
        id_set = set(doc_ids)
        docs = [d for d in docs if d["id"] in id_set]

    folder_path_map: dict[str, str] = {}
    if hasattr(db, "list_library_folders"):
        try:
            for f in db.list_library_folders(notebook_id):
                fid = str(f.get("id") or "")
                fpath = str(f.get("path") or f.get("name") or "").strip()
                if fid and fpath:
                    safe_parts = [_safe_md_stem(p) for p in fpath.split("/") if p.strip()]
                    if safe_parts:
                        folder_path_map[fid] = "/".join(safe_parts)
        except Exception:
            pass

    buf = io.BytesIO()
    index_lines = [
        f"# LEXIA Markdown 아카이브 ({notebook_id})",
        "",
        f"- 생성 일시: {_now_iso()}",
        f"- 수록 문서: {len(docs)}권",
        "",
        "| 번호 | 문서명 | 분류 | 쪽수 | 파일 경로 |",
        "| --- | --- | --- | ---: | --- |",
    ]
    used_arcnames: set[str] = set()
    written = 0

    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for idx, d in enumerate(docs, start=1):
            info = ensure_document_markdown(db, d["id"], refresh=False)
            folder_prefix = folder_path_map.get(str(d.get("folder_id") or ""), "")
            base_name = f"{_safe_md_stem(d['title'])}.md"
            arcname = f"{folder_prefix}/{base_name}" if folder_prefix else base_name
            if arcname in used_arcnames:
                arcname = f"{folder_prefix}/{_safe_md_stem(d['title'])}_{d['id'][-6:]}.md" if folder_prefix else f"{_safe_md_stem(d['title'])}_{d['id'][-6:]}.md"
            used_arcnames.add(arcname)
            zf.writestr(arcname, info["content"].encode("utf-8"))
            written += 1
            index_lines.append(
                f"| {idx} | {d['title']} | {d.get('category') or '일반 자료'} | {int(d.get('page_count') or 0)} | `{arcname}` |"
            )

        zf.writestr("INDEX.md", ("\n".join(index_lines) + "\n").encode("utf-8"))

    return buf.getvalue(), written
