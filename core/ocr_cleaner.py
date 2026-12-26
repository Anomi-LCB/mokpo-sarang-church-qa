from __future__ import annotations

import re
from typing import Any

from core.database import (
    Database,
    append_sync_log,
    build_search_tokens,
    bump_corpus_seq,
    fts_delete_by_chunk,
    fts_insert_chunk,
)

# Curated high-confidence OCR fix dictionary specifically observed in Korean church scanned PDFs
_EXACT_OCR_REPLACEMENTS: list[tuple[str, str]] = [
    ("무임(細집사", "무임(無任)집사"),
    ("무임(細장로", "무임(無任)장로"),
    ("서리집人h", "서리집사"),
    ("집人K執事)", "집사(執事)"),
    ("집사<執事)", "집사(執事)"),
    ("권人[", "권사"),
    ("人卜무", "사무"),
    ("호ᅵ집하여", "회집하여"),
    ("호1계", "회계"),
    ("당회톡", "당회록"),
    ("성친예식", "성찬예식"),
    ("장림집사", "장립집사"),
    ("받。H야", "받아야"),
    ("7 ]능하다", "가능하다"),
    ("7)능하다", "가능하다"),
    ("복종서악", "복종서약"),
    ("원리獅", "원리"),
    ("성례麵", "성례"),
    ("학습<學習)", "학습(學習)"),
    ("임무<任務*", "임무(任務)"),
    ("협동장로<協同長老)", "협동장로(協同長老)"),
    ("언권회원(言權舍員)", "언권회원(言權會員)"),
    ("권찰# *)", "권찰"),
    ("권찰®", "권찰"),
    ("권징2 례", "권징조례"),
    ("정기(SW)권찰회", "정기(월례)권찰회"),
    ("일정기간ffi개월", "일정기간(6개월"),
    ("신:a 없이", "신고 없이"),
    ("목시를", "목사를"),
    ("당회원이 지는", "당회원된 자는"),
    ("당회원된 지는", "당회원된 자는"),
    ("정문계", "정문제"),
    ("법조문 ᅭ", "법조문 -"),
    ("있으■.", "있으리라."),
    ("임직^ 다.", "임직한다."),
]

# Regex structural repairs (article/chapter numbers, spaced digits, stray hangul jamo)
_REGEX_OCR_REPAIRS: list[tuple[re.Pattern[str], str]] = [
    # "저19조", "계4조", "재10조" -> "제19조", "제4조", "제10조"
    (re.compile(r"(?<![가-힣])(?:저|계|재)\s*([0-9]{1,3})\s*조"), r"제\1조"),
    # "제1 0조", "제 1 2 조" -> "제10조", "제12조"
    (re.compile(r"제\s*(\d)\s+(\d)\s*조"), r"제\1\2조"),
    (re.compile(r"제\s*(\d{1,3})\s*조"), r"제\1조"),
    # "제I I 조" -> "제11조"
    (re.compile(r"제\s*I\s*I\s*조"), "제11조"),
    # "제 3 장" -> "제3장"
    (re.compile(r"제\s*(\d{1,2})\s*장"), r"제\1장"),
    # "만2 년", "2 0 0명", "6 개월" -> "만 2년", "200명", "6개월"
    (re.compile(r"(\d)\s+(\d)\s+(\d)\s*(명|원|일|년|개월)"), r"\1\2\3\4"),
    (re.compile(r"(\d{1,3})\s+(년|개월|일|명|항|호)"), r"\1\2"),
    # Remove stray isolated archaic Hangul compatibility jamo or mojibake symbols adjacent to Korean text
    (re.compile(r"[\u1100-\u11ff\u3131-\u318e](?=[가-힣])"), ""),
    (re.compile(r"(?<=[가-힣])[\u1100-\u11ff]"), ""),
    # Normalize weird punctuation artifacts
    (re.compile(r"[■●◆▶▷※]{2,}"), " "),
    (re.compile(r"[ \t]{2,}"), " "),
]


def clean_ocr_text(text: str) -> tuple[str, int]:
    """Deterministically clean common Korean church PDF OCR artifacts.
    Returns (cleaned_text, total_fix_count).
    """
    if not text:
        return "", 0
    cur = text
    fixes = 0

    for bad, good in _EXACT_OCR_REPLACEMENTS:
        if bad in cur:
            cnt = cur.count(bad)
            cur = cur.replace(bad, good)
            fixes += cnt

    for pat, repl in _REGEX_OCR_REPAIRS:
        new_cur, cnt = pat.subn(repl, cur)
        if cnt > 0 and new_cur != cur:
            cur = new_cur
            fixes += cnt

    return cur, fixes


def clean_chapter_heading(heading: str) -> str:
    """Clean OCR gibberish trailing a chapter title (e.g. '제3장 교회 직원 02회셾틶화장')."""
    txt, _ = clean_ocr_text(heading or "")
    # Trim trailing OCR nonsense clusters (mixed digits + rare Hangul syllables at end of a heading)
    txt = re.sub(r"\s+\d{1,3}[가-힣]{1,2}[셾틶뷁궭]+.*$", "", txt)
    txt = re.sub(r"\s+[■●•·\-–—]{2,}.*$", "", txt)
    txt = re.sub(r"\s{2,}", " ", txt).strip()
    return txt[:80]


def clean_document_ocr_in_db(db: Database, doc_id: str) -> dict[str, Any]:
    """Run deterministic OCR cleanup across pages, chunks & chunk_parents; refresh FTS5, embeddings & caches."""
    doc = db.get_document(doc_id)
    if not doc:
        raise ValueError("문서를 찾을 수 없습니다.")

    pages_fixed = 0
    chunks_fixed = 0
    parents_fixed = 0
    total_fixes = 0
    embeddings_invalidated = 0
    notebook_id = str(doc.get("notebook_id") or "")

    with db.write_tx() as conn:
        doc_row = conn.execute("SELECT id, notebook_id, title FROM documents WHERE id = ?", (doc_id,)).fetchone()
        if doc_row:
            notebook_id = str(doc_row["notebook_id"])
        page_rows = conn.execute("SELECT id, text FROM pages WHERE doc_id = ?", (doc_id,)).fetchall()
        for r in page_rows:
            cleaned, cnt = clean_ocr_text(str(r["text"] or ""))
            if cnt > 0:
                conn.execute("UPDATE pages SET text = ? WHERE id = ?", (cleaned, r["id"]))
                pages_fixed += 1
                total_fixes += cnt

        # Clean chunk_parents.content (P0-03)
        dirty_parent_keys: set[str] = set()
        parent_rows = conn.execute(
            "SELECT parent_key, content FROM chunk_parents WHERE doc_id = ?",
            (doc_id,),
        ).fetchall()
        for pr in parent_rows:
            p_raw = str(pr["content"] or "")
            p_clean, p_cnt = clean_ocr_text(p_raw)
            if p_cnt > 0 and p_clean != p_raw:
                conn.execute(
                    "UPDATE chunk_parents SET content = ? WHERE doc_id = ? AND parent_key = ?",
                    (p_clean, doc_id, pr["parent_key"]),
                )
                dirty_parent_keys.add(str(pr["parent_key"] or ""))
                parents_fixed += 1
                total_fixes += p_cnt

        chunk_rows = conn.execute(
            "SELECT id, heading, section_path, context_header, content, parent_content, parent_key, chunk_type FROM chunks WHERE doc_id = ?",
            (doc_id,),
        ).fetchall()
        from core.korean_nlp import extract_legal_references

        changed_chunk_ids: list[int] = []
        for r in chunk_rows:
            raw_head = str(r["heading"] or "")
            raw_sec = str(r["section_path"] or "")
            raw_ctx = str(r["context_header"] or "")
            raw_body = str(r["content"] or "")
            raw_par = str(r["parent_content"] or "")
            pkey = str(r["parent_key"] or "")
            ctype = str(r["chunk_type"] or "clause")

            c_head, f1 = clean_ocr_text(raw_head)
            if re.match(r"^제\s*\d+\s*장", c_head):
                c_head_norm = clean_chapter_heading(c_head)
                if c_head_norm != c_head:
                    c_head = c_head_norm
                    f1 += 1
            c_sec, f2 = clean_ocr_text(raw_sec)
            if ">" in c_sec or re.search(r"제\s*\d+\s*장", c_sec):
                parts = [
                    clean_chapter_heading(part) if re.search(r"제\s*\d+\s*장", part) else part.strip()
                    for part in c_sec.split(">")
                ]
                c_sec_norm = " > ".join(p for p in parts if p)
                if c_sec_norm != c_sec:
                    c_sec = c_sec_norm
                    f2 += 1
            c_ctx, f_ctx = clean_ocr_text(raw_ctx)
            c_body, f3 = clean_ocr_text(raw_body)
            c_par, f4 = clean_ocr_text(raw_par)
            c_sum = f1 + f2 + f_ctx + f3 + f4
            parent_touched = pkey in dirty_parent_keys

            if c_sum > 0 or parent_touched:
                cid = int(r["id"])
                changed_chunk_ids.append(cid)
                new_tokens = build_search_tokens(f"{c_ctx} {c_head} {c_sec} {c_body}")
                fts_content = f"{c_ctx}\n{c_body}".strip() if c_ctx else c_body
                fts_heading = " · ".join(x for x in (c_sec, c_head) if x).strip() or c_head
                conn.execute(
                    """
                    UPDATE chunks
                    SET heading = ?, section_path = ?, context_header = ?, content = ?, parent_content = ?, search_tokens = ?, char_len = ?
                    WHERE id = ?
                    """,
                    (c_head, c_sec, c_ctx, c_body, c_par, "", len(c_body), cid),
                )
                # Keep FTS5 index synchronized preserving context_header & section_path
                fts_delete_by_chunk(conn, cid)
                fts_insert_chunk(conn, cid, fts_content, fts_heading, new_tokens, doc_id, notebook_id)
                # Rebuild legal cross-references for cleaned chunk
                conn.execute("DELETE FROM chunk_refs WHERE source_chunk_id = ?", (cid,))
                for ref in extract_legal_references(c_body, self_article=c_head):
                    conn.execute(
                        """
                        INSERT INTO chunk_refs(source_chunk_id, doc_id, notebook_id, ref_type, ref_target, target_doc_hint, is_proviso)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            cid,
                            doc_id,
                            notebook_id,
                            ref.get("ref_type", "article"),
                            ref.get("ref_target", ""),
                            ref.get("target_doc_hint", ""),
                            1 if (ctype == "proviso" or "다만" in c_body or "단," in c_body) else 0,
                        ),
                    )
                if c_sum > 0:
                    chunks_fixed += 1
                    total_fixes += c_sum

        if changed_chunk_ids:
            ph = ",".join("?" for _ in changed_chunk_ids)
            del_cur = conn.execute(f"DELETE FROM chunk_embeddings WHERE chunk_id IN ({ph})", changed_chunk_ids)
            embeddings_invalidated = max(0, int(del_cur.rowcount or 0))

        if pages_fixed > 0:
            total_row = conn.execute(
                "SELECT COALESCE(SUM(LENGTH(text)), 0) AS tc FROM pages WHERE doc_id = ?",
                (doc_id,),
            ).fetchone()
            conn.execute(
                "UPDATE documents SET total_chars = ? WHERE id = ?",
                (int(total_row["tc"] if total_row else 0), doc_id),
            )

        if pages_fixed > 0 or chunks_fixed > 0 or parents_fixed > 0:
            bump_corpus_seq(conn, notebook_id)
            append_sync_log(
                conn,
                notebook_id,
                "document",
                doc_id,
                "ocr_cleaned",
                {"pages_fixed": pages_fixed, "chunks_fixed": chunks_fixed, "parents_fixed": parents_fixed},
            )

    if pages_fixed > 0 or chunks_fixed > 0 or parents_fixed > 0:
        try:
            from core.retriever import clear_retrieval_cache

            clear_retrieval_cache()
        except Exception:
            pass
        try:
            from core.neural_engine import neural_engine

            neural_engine.invalidate_cache(notebook_id)
        except Exception:
            pass
        try:
            from core.pdf_markdown import save_document_markdown

            save_document_markdown(db, doc_id)
        except Exception:
            pass

    return {
        "doc_id": doc_id,
        "doc_title": doc["title"],
        "pages_fixed": pages_fixed,
        "chunks_fixed": chunks_fixed,
        "parents_fixed": parents_fixed,
        "embeddings_invalidated": embeddings_invalidated,
        "total_fixes": total_fixes,
    }
