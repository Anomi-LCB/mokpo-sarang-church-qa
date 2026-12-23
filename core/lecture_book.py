from __future__ import annotations

import asyncio
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

import pymupdf

from core.config import resolve_stored_path
from core.database import Database
from core.lecture_store import LectureStore, get_lecture_exports_dir
from core.llm import extract_json_object as parse_json_from_llm, run_ai_json_task
from core.ocr_cleaner import clean_chapter_heading, clean_ocr_text

# Comprehensive Korean Bible book names & common abbreviations for exact scripture extraction
_BIBLE_BOOKS = (
    "창세기|출애굽기|레위기|민수기|신명기|여호수아|사사기|룻기|사무엘상|사무엘하|열왕기상|열왕기하|"
    "역대상|역대하|에스라|느헤미야|에스더|욥기|시편|잠언|전도서|아가|이사야|예레미야|예레미야애가|"
    "에스겔|다니엘|호세아|요엘|아모스|오바댜|요나|미가|나훔|하박국|스바냐|학개|스가랴|말라기|"
    "마태복음|마가복음|누가복음|요한복음|사도행전|로마서|고린도전서|고린도후서|갈라디아서|에베소서|"
    "빌립보서|골로새서|데살로니가전서|데살로니가후서|디모데전서|디모데후서|디도서|빌레몬서|히브리서|"
    "야고보서|베드로전서|베드로후서|요한일서|요한이서|요한삼서|유다서|요한계시록|"
    "창|출|레|민|신|수|삿|룻|삼상|삼하|왕상|왕하|대상|대하|스|느|에|욥|시|잠|전|아|사|렘|애|겔|단|"
    "호|욜|암|옵|욘|미|나|합|습|학|슥|말|마|막|눅|요|행|롬|고전|고후|갈|엡|빌|골|살전|살후|딤전|딤후|"
    "딛|몬|히|약|벧전|벧후|요일|요이|요삼|유|계"
)
_SCRIPTURE_RE = re.compile(
    rf"(?<![가-힣A-Za-z])(?:{_BIBLE_BOOKS})\s*\d{{1,3}}\s*(?:[:장편]\s*\d{{1,3}}(?:\s*[-~–]\s*\d{{1,3}})?(?:\s*절)?|\s*장)"
)

_CHAPTER_HEADING_RE = re.compile(
    r"^(?:"
    r"제\s*\d{1,2}\s*(?:장|과|부|편|강)\b[^\n]{0,70}|"
    r"\d{1,2}\s*(?:장|과|강)\s*[.:·\-]?\s*[^\n]{2,70}|"
    r"(?:Chapter|CHAPTER|Part|PART|Lesson|LESSON)\s*\d{1,2}\b[^\n]{0,70}"
    r")$"
)

_INDESIGN_SLUG_RE = re.compile(
    r"(?im)^(?:[^\n]{0,120}\.indd\s+\d+[^\n]*|\d{4}[-./]\d{2}[-./]\d{2}\s+(?:오전|오후|AM|PM)?\s*\d{1,2}:\d{2}(?::\d{2})?\s*)$"
)
_TOC_HEADER_RE = re.compile(r"(?i)(?:^|\s)(?:차\s*례|목\s*차|contents|table\s+of\s+contents)(?:\s|$)")
_PART_HEADING_RE = re.compile(
    r"^(?:제\s*\d{1,2}\s*부|\d{1,2}\s*부|강의\s*\d{1,2}\s*강|PART\s*[0-9IVX]+|Part\s*[0-9IVX]+)\b[^\n]{0,40}$"
)

# 5 verified printed-TOC line patterns
_TOC_DOT_RE = re.compile(r"^(.{2,85}?)\s*[·•∙ㆍ\.…]{1,}\s*(\d{1,4})\s*p?\s*$", re.I)
_TOC_SLASH_RE = re.compile(r"^(.{2,85}?)\s*/\s*(\d{1,4})\s*p?\s*$", re.I)
_TOC_UNDER_RE = re.compile(r"^(.{2,85}?)\s*_\s*(\d{1,4})\s*p?\s*$", re.I)
_TOC_PAGE_WORD_RE = re.compile(r"^(\d{1,4})\s*(?:page|pages|쪽|p\.?)\s*$", re.I)
_TOC_CHAPTER_EN_RE = re.compile(r"^(chapter\s*\d{1,2}\s+.{1,80}?)\s*[·•∙ㆍ\s]+(\d{1,4})\s*p?\s*$", re.I)

_STOPWORDS = {
    "있다", "없다", "한다", "된다", "하는", "되는", "있는", "없는", "그리고", "그러나", "하지만", "또한",
    "위해", "대한", "통해", "에서", "으로", "까지", "부터", "것이다", "수있다", "우리", "자신", "사람",
    "그것", "이것", "모든", "어떤", "매우", "가장", "때문", "경우", "부분", "내용", "페이지",
}


def strip_indesign_slugs(text: str) -> str:
    """Remove InDesign bleed/slug footers (*.indd N, print timestamps) from PDF text."""
    if not text:
        return ""
    cleaned = _INDESIGN_SLUG_RE.sub("", text)
    # Remove isolated excess blank lines left behind
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def needs_v2_reparse(bp: dict[str, Any] | None) -> bool:
    """Return True if an existing unlocked blueprint should be refreshed with the v2 4-tier TOC engine."""
    if not bp:
        return True
    if bp.get("toc_locked"):
        return False
    src = str(bp.get("toc_source") or "")
    chapters = bp.get("chapters") or []
    return (not src.startswith("v2_")) or len(chapters) == 0


def extract_scriptures(text: str, limit: int = 12) -> list[str]:
    seen: list[str] = []
    for m in _SCRIPTURE_RE.finditer(text or ""):
        ref = re.sub(r"\s+", " ", m.group(0)).strip()
        if ref not in seen:
            seen.append(ref)
            if len(seen) >= limit:
                break
    return seen


def extract_keywords_offline(text: str, top_k: int = 8) -> list[str]:
    words = re.findall(r"[가-힣]{2,8}", text or "")
    counts = Counter(w for w in words if w not in _STOPWORDS and len(w) >= 2)
    return [w for w, _ in counts.most_common(top_k)]


def extract_salient_quotes(pages: list[dict[str, Any]], max_quotes: int = 4) -> list[dict[str, Any]]:
    """Extract clean, quotable original sentences with exact page numbers (Zero Hallucination)."""
    candidates: list[tuple[int, int, str]] = []
    markers = ("핵심", "중요", "목적", "의미", "복음", "하나님", "예수", "은혜", "교회", "제자", "신앙", "사랑", "기도", "말씀", "변화", "삶")
    for p in pages:
        pno = int(p.get("page_no") or 1)
        raw = re.sub(r"\s+", " ", strip_indesign_slugs(str(p.get("text") or ""))).strip()
        if not raw:
            continue
        sents = re.split(r"(?<=[.?!다요])\s+", raw)
        for s in sents:
            s = s.strip()
            if 30 <= len(s) <= 170 and not re.search(r"^\d+[\s.\-]+\d+$", s):
                score = sum(2 for mk in markers if mk in s) + (1 if any(c in s for c in ("\"", "“", "‘")) else 0)
                if score > 0:
                    candidates.append((score, pno, s))
    candidates.sort(key=lambda x: (-x[0], x[1]))
    out: list[dict[str, Any]] = []
    seen_txt: set[str] = set()
    for _, pno, s in candidates:
        key = s[:35]
        if key in seen_txt:
            continue
        seen_txt.add(key)
        out.append({"quote": s, "page": pno, "source_basis": "book_quote"})
        if len(out) >= max_quotes:
            break
    if not out and pages:
        for p in pages[:max_quotes]:
            txt = re.sub(r"\s+", " ", strip_indesign_slugs(str(p.get("text") or ""))).strip()
            if len(txt) >= 25:
                out.append({"quote": txt[:140], "page": int(p.get("page_no") or 1), "source_basis": "book_quote"})
    return out


def _get_doc_pages(db: Database, doc_id: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    doc = db.get_document(doc_id)
    if not doc:
        raise ValueError("문서를 찾을 수 없습니다.")
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT page_no, text FROM pages WHERE doc_id = ? ORDER BY page_no ASC",
            (doc_id,),
        ).fetchall()
    pages = [{"page_no": int(r["page_no"]), "text": strip_indesign_slugs(str(r["text"] or ""))} for r in rows]
    return doc, pages


# ── Tier 1: PDF Embedded Bookmarks ───────────────────────────────────────────

def _detect_chapters_from_pdf_toc(doc: dict[str, Any], total_pages: int) -> list[dict[str, Any]]:
    raw_stored = resolve_stored_path(doc.get("stored_path", ""))
    if not raw_stored:
        return []
    stored = Path(raw_stored)
    if not stored.exists() or stored.suffix.lower() != ".pdf":
        return []
    try:
        pdf = pymupdf.open(str(stored))
        try:
            toc = pdf.get_toc(simple=True) or []
        finally:
            pdf.close()
    except Exception:
        return []

    if not toc:
        return []

    min_lvl = min(int(item[0]) for item in toc)
    top = [item for item in toc if int(item[0]) == min_lvl]
    if len(top) < 2:
        top = [item for item in toc if int(item[0]) <= min_lvl + 1]

    raw_entries: list[tuple[str, int]] = []
    for _, title, pno in top:
        t = re.sub(r"\s+", " ", str(title or "")).strip()
        p = max(1, min(int(pno or 1), max(1, total_pages)))
        if t and (not raw_entries or p >= raw_entries[-1][1]):
            if raw_entries and p == raw_entries[-1][1] and t == raw_entries[-1][0]:
                continue
            raw_entries.append((t, p))

    if len(raw_entries) < 2:
        return []

    chapters: list[dict[str, Any]] = []
    for i, (title, p_start) in enumerate(raw_entries[:60]):
        p_end = (raw_entries[i + 1][1] - 1) if i + 1 < len(raw_entries) else total_pages
        p_end = max(p_start, p_end)
        chapters.append({"index": i + 1, "title": title, "page_start": p_start, "page_end": p_end, "part": ""})
    return chapters


# ── Tier 2: Printed TOC Page Parser (All 5 Real-Book Patterns + Auto Offset) ──

def _parse_toc_line(line: str) -> tuple[str, int] | None:
    s = re.sub(r"\s+", " ", line or "").strip()
    if not s or len(s) < 4 or len(s) > 105:
        return None
    if re.search(r"(?i)(?:contents|목\s*차|차\s*례)\s*\d*$", s):
        return None
    if re.search(r"(?i)\.indd", s):
        return None

    for rx in (_TOC_CHAPTER_EN_RE, _TOC_DOT_RE, _TOC_SLASH_RE, _TOC_UNDER_RE):
        m = rx.match(s)
        if m:
            title = re.sub(r"[\s·•∙ㆍ_./]+$", "", m.group(1)).strip()
            pno = int(m.group(2))
            if not title or len(title) < 1 or pno < 1:
                continue
            # Filter pure numbers or dot-leader noise
            if re.match(r"^[\d\s.\-/]+$", title):
                continue
            return title, pno
    return None


def _extract_entries_from_toc_lines(lines: list[str]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    current_part = ""
    pending_title_lines: list[str] = []

    for raw in lines:
        ln = re.sub(r"\s+", " ", raw or "").strip()
        if not ln:
            continue
        if _TOC_HEADER_RE.search(ln) and len(ln) <= 30:
            pending_title_lines.clear()
            continue
        if re.search(r"(?i)\.indd|\d{4}-\d{2}-\d{2}", ln):
            continue

        # Pattern D: multiline title ending with standalone "9 page" / "9쪽"
        m_pw = _TOC_PAGE_WORD_RE.match(ln)
        if m_pw and pending_title_lines:
            pno = int(m_pw.group(1))
            joined = " ".join(pending_title_lines[-3:]).strip()
            pending_title_lines.clear()
            if len(joined) >= 2 and pno >= 1 and not re.match(r"^[\d\s.\-]+$", joined):
                entries.append({"title": joined[:90], "printed_page": pno, "part": current_part})
                continue

        # Patterns A/B/C/E
        parsed = _parse_toc_line(ln)
        if parsed:
            title, pno = parsed
            # If the line doesn't start with a chapter marker and we have a short wrapped Roman-numeral prefix line, join it
            if (
                pending_title_lines
                and re.match(r"^[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]+\.", pending_title_lines[-1])
                and not re.match(r"^(?:[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]+\.|\d+[.과장강]|제\s*\d|chapter\s*\d)", title, re.I)
            ):
                title = f"{pending_title_lines[-1]} {title}".strip()
            pending_title_lines.clear()
            entries.append({"title": title[:90], "printed_page": pno, "part": current_part})
            continue

        # 2-level hierarchy Part headings
        if _PART_HEADING_RE.match(ln) and len(ln) <= 45:
            current_part = ln
            pending_title_lines.clear()
            continue

        # Skip pure running page numbers
        if re.match(r"^\d{1,4}$", ln):
            continue
        if 2 <= len(ln) <= 65:
            pending_title_lines.append(ln)
            if len(pending_title_lines) > 4:
                pending_title_lines = pending_title_lines[-4:]
    return entries


def _calibrate_page_offset(
    entries: list[dict[str, Any]],
    page_map: dict[int, str],
    total_pages: int,
) -> int:
    """Estimate physical PDF page offset delta in [-5..+15] using printed page numbers + title tokens."""
    if not entries or not page_map:
        return 0
    sample = entries[:12]

    def _score_delta(delta: int) -> int:
        score = 0
        for e in sample:
            pp = int(e["printed_page"])
            phys = pp + delta
            if phys < 1 or phys > total_pages:
                continue
            txt = page_map.get(phys, "")
            if not txt:
                continue
            # Strong signal: printed page number appears as standalone number in top/bottom 3 lines
            edges = "\n".join(txt.splitlines()[:4] + txt.splitlines()[-4:])
            if re.search(rf"(?<!\d){pp}(?!\d)", edges):
                score += 6
            # Title keyword match in opening zone
            tokens = [
                t for t in re.findall(r"[가-힣A-Za-z]{2,}", e["title"])
                if t not in ("제", "장", "과", "부", "편", "강", "chapter")
            ]
            if tokens:
                hits = sum(1 for tk in tokens[:5] if tk.lower() in txt[:500].lower())
                score += hits * 2
        return score

    score_zero = _score_delta(0)
    best_delta = 0
    best_score = score_zero
    for delta in range(-5, 16):
        if delta == 0:
            continue
        sc = _score_delta(delta)
        if sc > best_score:
            best_score = sc
            best_delta = delta
    # Prefer delta=0 unless an alternate offset beats it decisively
    if best_delta != 0 and best_score < score_zero + 8:
        return 0
    return best_delta


def _detect_chapters_from_printed_toc(
    pages: list[dict[str, Any]],
    doc_title: str,
    total_pages: int,
) -> tuple[list[dict[str, Any]], int]:
    if not pages:
        return [], 0
    scan_limit = min(36, total_pages)
    page_text_map = {int(p["page_no"]): str(p["text"] or "") for p in pages}

    # Find candidate TOC pages inside p.1..min(36, total_pages)
    toc_pages_set: set[int] = set()
    for p in pages:
        pno = int(p["page_no"])
        if pno > scan_limit:
            continue
        lines = [ln.strip() for ln in str(p["text"] or "").splitlines() if ln.strip()]
        if not lines:
            continue
        has_header = any(_TOC_HEADER_RE.search(ln) and len(ln) <= 36 for ln in lines[:12])
        pat_hits = sum(1 for ln in lines if _parse_toc_line(ln) is not None or _TOC_PAGE_WORD_RE.match(ln))
        if (has_header and pat_hits >= 2) or pat_hits >= 4:
            toc_pages_set.add(pno)

    if not toc_pages_set:
        return [], 0

    # Lookback 1-2 pages & forward continuation 1-2 pages (handles missing "목차" header on prev page)
    expanded = set(toc_pages_set)
    for pno in list(toc_pages_set):
        for offset in (-2, -1, 1, 2):
            cand = pno + offset
            if 1 <= cand <= scan_limit and cand in page_text_map:
                lines = [ln.strip() for ln in page_text_map[cand].splitlines() if ln.strip()]
                pat_hits = sum(1 for ln in lines if _parse_toc_line(ln) is not None or _TOC_PAGE_WORD_RE.match(ln))
                if pat_hits >= 3:
                    expanded.add(cand)

    # Guard: pick contiguous cluster around the densest TOC page block so mid-book lists aren't mixed
    sorted_tocs = sorted(expanded)
    clusters: list[list[int]] = []
    for pno in sorted_tocs:
        if not clusters or pno <= clusters[-1][-1] + 2:
            if not clusters:
                clusters.append([pno])
            else:
                clusters[-1].append(pno)
        else:
            clusters.append([pno])
    best_cluster = max(clusters, key=lambda cl: (len(cl), sum(len(_extract_entries_from_toc_lines(page_text_map.get(c, "").splitlines())) for c in cl)))
    max_toc_page = max(best_cluster)

    all_lines: list[str] = []
    for pno in best_cluster:
        all_lines.extend(page_text_map.get(pno, "").splitlines())

    raw_entries = _extract_entries_from_toc_lines(all_lines)
    # Filter running headers whose printed page <= max_toc_page and look like header/title echoes
    title_compact = re.sub(r"[\s_\-\d]+", "", (doc_title or "").lower())
    clean_entries: list[dict[str, Any]] = []
    for e in raw_entries:
        t = e["title"].strip()
        pp = int(e["printed_page"])
        if pp > total_pages + 5:
            continue
        t_compact = re.sub(r"[\s_\-\d]+", "", t.lower())
        if pp <= max_toc_page and (
            _TOC_HEADER_RE.search(t)
            or (title_compact and len(t_compact) >= 3 and (t_compact in title_compact or title_compact in t_compact))
        ):
            continue
        clean_entries.append(e)

    # Remove duplicates & non-monotonic outliers (keep longest ascending subsequence-like pass)
    dedup: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, int]] = set()
    for e in clean_entries:
        key = (e["title"][:28], int(e["printed_page"]))
        if key in seen_pairs:
            continue
        seen_pairs.add(key)
        dedup.append(e)

    # Sort by printed page only if mostly scrambled across columns, preserving original order on ties
    dedup.sort(key=lambda x: int(x["printed_page"]))

    # Remove entries colliding on exact same printed_page when title is a very short fragment
    filtered: list[dict[str, Any]] = []
    for e in dedup:
        pp = int(e["printed_page"])
        if filtered and int(filtered[-1]["printed_page"]) == pp:
            if len(e["title"]) > len(filtered[-1]["title"]):
                filtered[-1] = e
            continue
        filtered.append(e)

    if len(filtered) < 3:
        return [], 0

    delta = _calibrate_page_offset(filtered, page_text_map, total_pages)
    chapters: list[dict[str, Any]] = []
    for i, e in enumerate(filtered[:60]):
        p_start = max(1, min(total_pages, int(e["printed_page"]) + delta))
        if i + 1 < len(filtered):
            next_start = max(1, min(total_pages, int(filtered[i + 1]["printed_page"]) + delta))
            p_end = max(p_start, next_start - 1)
        else:
            p_end = total_pages
        chapters.append(
            {
                "index": i + 1,
                "title": clean_chapter_heading(e["title"]) or e["title"],
                "page_start": p_start,
                "page_end": p_end,
                "part": e.get("part", ""),
            }
        )
    return chapters, delta


# ── Tier 3: Display Font-Size Heading Detector ───────────────────────────────

def _detect_chapters_from_pdf_fonts(doc: dict[str, Any], total_pages: int) -> list[dict[str, Any]]:
    raw_stored = resolve_stored_path(doc.get("stored_path", ""))
    if not raw_stored:
        return []
    stored = Path(raw_stored)
    if not stored.exists() or stored.suffix.lower() != ".pdf":
        return []
    try:
        pdf = pymupdf.open(str(stored))
    except Exception:
        return []

    try:
        size_counts: Counter[int] = Counter()
        page_candidates: list[tuple[int, float, str]] = []
        sample_step = max(1, len(pdf) // 60)
        for idx in range(0, len(pdf), sample_step):
            for blk in (pdf[idx].get_text("dict") or {}).get("blocks", []):
                for ln in blk.get("lines", []):
                    for sp in ln.get("spans", []):
                        txt = str(sp.get("text") or "").strip()
                        if len(txt) >= 3:
                            size_counts[round(float(sp.get("size") or 0))] += len(txt)
        if not size_counts:
            return []
        body_pt = size_counts.most_common(1)[0][0]
        threshold = max(body_pt + 4, 15)

        line_freq: Counter[str] = Counter()
        for pno in range(1, len(pdf) + 1):
            page = pdf[pno - 1]
            best_txt = ""
            best_sz = 0.0
            for blk in (page.get_text("dict") or {}).get("blocks", []):
                # Skip very bottom slug zone
                bbox = blk.get("bbox", [0, 0, 0, 0])
                if bbox[1] > page.rect.height * 0.92:
                    continue
                for ln in blk.get("lines", []):
                    spans = ln.get("spans", [])
                    if not spans:
                        continue
                    max_sz = max(float(s.get("size") or 0) for s in spans)
                    txt = re.sub(r"\s+", " ", "".join(str(s.get("text") or "") for s in spans)).strip()
                    if max_sz >= threshold and 3 <= len(txt) <= 65 and not re.match(r"^[\d\s.\-/]+$", txt):
                        if max_sz > best_sz:
                            best_sz = max_sz
                            best_txt = txt
            if best_txt:
                page_candidates.append((pno, best_sz, best_txt))
                line_freq[best_txt] += 1
    finally:
        pdf.close()

    # Filter repeating running headers
    clean: list[tuple[str, int]] = []
    for pno, _, txt in page_candidates:
        if line_freq[txt] >= 4:
            continue
        if re.search(r"(?i)(?:contents|목차|차례|\.indd)", txt):
            continue
        if not clean or pno >= clean[-1][1] + 3:
            clean.append((clean_chapter_heading(txt) or txt, pno))

    if len(clean) < 2:
        return []
    chapters: list[dict[str, Any]] = []
    for i, (title, p_start) in enumerate(clean[:45]):
        p_end = (clean[i + 1][1] - 1) if i + 1 < len(clean) else total_pages
        chapters.append({"index": i + 1, "title": title, "page_start": p_start, "page_end": max(p_start, p_end), "part": ""})
    return chapters


# ── Tier 4: Refined Text Heading Fallback ────────────────────────────────────

def _detect_chapters_from_text(pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not pages:
        return []
    total_pages = int(pages[-1]["page_no"])
    found: list[tuple[str, int]] = []
    for p in pages:
        pno = int(p["page_no"])
        lines = [ln.strip() for ln in (p["text"] or "").splitlines()[:8] if ln.strip()]
        for ln in lines[:4]:
            if len(ln) <= 75 and _CHAPTER_HEADING_RE.match(ln):
                cleaned_ln = clean_chapter_heading(ln)
                if cleaned_ln and (not found or pno > found[-1][1] + 1):
                    found.append((cleaned_ln, pno))
                break

    if len(found) >= 2:
        chapters: list[dict[str, Any]] = []
        for i, (title, p_start) in enumerate(found[:40]):
            p_end = (found[i + 1][1] - 1) if i + 1 < len(found) else total_pages
            chapters.append({"index": i + 1, "title": title, "page_start": p_start, "page_end": max(p_start, p_end), "part": ""})
        return chapters

    if total_pages <= 15:
        return [{"index": 1, "title": f"전체 본문 (p.1~{total_pages})", "page_start": 1, "page_end": total_pages, "part": ""}]

    span = max(8, min(20, (total_pages + 7) // 8))
    chapters = []
    idx = 0
    cur = 1
    while cur <= total_pages:
        idx += 1
        end = min(total_pages, cur + span - 1)
        first_p = next((p for p in pages if p["page_no"] == cur), None)
        hint = ""
        if first_p:
            for ln in (first_p["text"] or "").splitlines()[:5]:
                ln = ln.strip()
                if 4 <= len(ln) <= 45 and not re.match(r"^[-–—\d\s]+$", ln):
                    hint = f" · {ln}"
                    break
        chapters.append({"index": idx, "title": f"제{idx}구간{hint}", "page_start": cur, "page_end": end, "part": ""})
        cur = end + 1
    return chapters


# ── Unified 4-Tier Hybrid Book Structure Extractor ───────────────────────────

def extract_book_structure_offline(db: Database, doc_id: str) -> dict[str, Any]:
    """Extract book chapter boundaries via 4-tier hybrid engine (PDF TOC -> Printed TOC -> Fonts -> Text)."""
    doc, pages = _get_doc_pages(db, doc_id)
    total_pages = max(int(doc.get("page_count") or 0), len(pages), 1)
    toc_source = "v2_text_fallback"
    page_offset = 0

    raw_chapters = _detect_chapters_from_pdf_toc(doc, total_pages)
    if raw_chapters:
        toc_source = "v2_pdf_toc"
    else:
        printed_chs, delta = _detect_chapters_from_printed_toc(pages, doc["title"], total_pages)
        if printed_chs:
            raw_chapters = printed_chs
            page_offset = delta
            toc_source = "v2_printed_toc"
        else:
            font_chs = _detect_chapters_from_pdf_fonts(doc, total_pages)
            if font_chs:
                raw_chapters = font_chs
                toc_source = "v2_font_headings"
            else:
                raw_chapters = _detect_chapters_from_text(pages)
                toc_source = "v2_text_fallback"

    page_map = {p["page_no"]: p for p in pages}
    all_scriptures: list[str] = []
    all_quotes: list[dict[str, Any]] = []
    enriched_chapters: list[dict[str, Any]] = []

    for ch in raw_chapters:
        ch_pages = [page_map[p] for p in range(ch["page_start"], ch["page_end"] + 1) if p in page_map]
        ch_text, _ = clean_ocr_text("\n".join(p["text"] for p in ch_pages))
        ch["title"] = clean_chapter_heading(ch["title"]) or ch["title"]
        sc = extract_scriptures(ch_text, limit=8)
        kw = extract_keywords_offline(ch_text, top_k=6)
        quotes = extract_salient_quotes(ch_pages, max_quotes=2)

        for ref in sc:
            if ref not in all_scriptures:
                all_scriptures.append(ref)
        all_quotes.extend(quotes[:1])

        snippet = re.sub(r"\s+", " ", ch_text).strip()[:220]
        enriched_chapters.append(
            {
                "index": ch["index"],
                "title": ch["title"],
                "part": ch.get("part", ""),
                "page_start": ch["page_start"],
                "page_end": ch["page_end"],
                "summary": snippet or "원문 텍스트가 적은 구간입니다.",
                "author_purpose": f"핵심 키워드({', '.join(kw[:4]) or '본문 주제'}) 중심으로 내용을 전개하는 단원입니다.",
                "key_concepts": kw[:5],
                "scriptures": sc,
                "key_quotes": quotes,
                "analyzed": False,
            }
        )

    front_text = "\n".join(p["text"] for p in pages[: min(10, len(pages))])
    book_kw = extract_keywords_offline(front_text + "\n" + "\n".join(c["summary"] for c in enriched_chapters), top_k=10)
    narrative_arc = [
        {
            "stage": f"구간 {c['index']}",
            "chapter_title": c["title"],
            "pages": f"p.{c['page_start']}~{c['page_end']}",
            "flow": c["author_purpose"],
        }
        for c in enriched_chapters[:12]
    ]

    return {
        "doc_id": doc["id"],
        "notebook_id": doc.get("notebook_id") or "mokpo-sarang-church",
        "book_title": doc["title"],
        "author_name": "",
        "analysis_mode": "offline_structure",
        "author_intent": (
            f"'{doc['title']}'(총 {total_pages}쪽, {len(enriched_chapters)}개 단원)은 "
            f"{', '.join(book_kw[:5]) or '핵심 신앙·주제'}를 체계적으로 다루는 자료입니다. "
            "AI 정밀 해부를 실행하면 저자의 집필 의도와 단원별 논지 아크를 더 깊게 추출합니다."
        ),
        "core_thesis": f"{doc['title']} 핵심 주제: {', '.join(book_kw[:6])}" if book_kw else doc["title"],
        "target_readers": "교회 성도, 양육 과정 수강생, 셀 리더 및 교역자",
        "common_misconceptions": [
            "단편적인 구절만 떼어 읽기보다 앞뒤 단원의 흐름 속에서 저자의 본래 의도를 살펴야 합니다."
        ],
        "narrative_arc": narrative_arc,
        "chapters": enriched_chapters,
        "scripture_index": all_scriptures[:30],
        "key_quotes": all_quotes[:12],
        "analyzed_pages": len(pages),
        "total_pages": total_pages,
        "status": "structure_ready",
        "ai_engine": "offline",
        "toc_source": toc_source,
        "toc_locked": False,
        "page_offset": page_offset,
    }


# ── Source Reader Helpers (Text Paragraphs & Real PDF Page PNG) ──────────────

def get_book_page_content(db: Database, doc_id: str, page_no: int) -> dict[str, Any]:
    """Return cleaned structured paragraphs & scripture refs for a single source page."""
    doc, pages = _get_doc_pages(db, doc_id)
    total_pages = max(int(doc.get("page_count") or 0), len(pages), 1)
    pno = max(1, min(int(page_no or 1), total_pages))
    page = next((p for p in pages if int(p["page_no"]) == pno), None)
    raw_text = strip_indesign_slugs(str((page or {}).get("text") or ""))
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in raw_text.splitlines()]
    lines = [ln for ln in lines if ln]

    running_header = ""
    if lines and len(lines[0]) <= 55 and re.search(r"\d", lines[0]) and len(lines) > 2:
        running_header = lines[0]

    # Merge wrapped lines into readable paragraphs, detecting scripture callouts
    paragraphs: list[dict[str, Any]] = []
    buf: list[str] = []

    def _flush() -> None:
        if not buf:
            return
        merged = " ".join(buf).strip()
        buf.clear()
        if not merged or len(merged) < 3:
            return
        sc = extract_scriptures(merged, limit=2)
        is_verse = bool(sc) and (len(merged) <= 320 and ("절" in merged[:24] or "“" in merged or ":" in merged[:24] or merged.startswith(tuple(sc))))
        paragraphs.append(
            {
                "id": f"p{pno}_{len(paragraphs) + 1}",
                "page": pno,
                "kind": "verse" if is_verse else "prose",
                "ref": sc[0] if (is_verse and sc) else "",
                "text": merged,
            }
        )

    for ln in lines:
        if buf and (
            _SCRIPTURE_RE.match(ln) and len(ln) <= 35
            or re.match(r"^(?:\d{1,2}\.|[①-⑩]|•|-)\s+", ln)
            or (buf[-1].endswith((".", "?", "!", "다.", "요.", "음.", "됨.")) and len(" ".join(buf)) >= 90)
        ):
            _flush()
        buf.append(ln)
        if len(" ".join(buf)) >= 280 and ln.endswith((".", "?", "!", "다", "요")):
            _flush()
    _flush()

    has_pdf = False
    raw_stored = resolve_stored_path(doc.get("stored_path", ""))
    if raw_stored:
        p = Path(raw_stored)
        has_pdf = p.exists() and p.suffix.lower() == ".pdf"

    return {
        "doc_id": doc["id"],
        "book_title": doc["title"],
        "page_no": pno,
        "total_pages": total_pages,
        "running_header": running_header or f"{doc['title']} · p.{pno}",
        "paragraphs": paragraphs,
        "raw_text": raw_text,
        "scriptures": extract_scriptures(raw_text, limit=12),
        "has_pdf_image": has_pdf,
    }


def render_book_page_image(db: Database, doc_id: str, page_no: int, zoom: float = 1.45) -> bytes:
    """Render an actual PDF page to PNG bytes (cached on disk under data/exports/lectures/page_cache)."""
    doc = db.get_document(doc_id)
    if not doc:
        raise ValueError("문서를 찾을 수 없습니다.")
    raw_stored = resolve_stored_path(doc.get("stored_path", ""))
    if not raw_stored:
        raise FileNotFoundError("PDF 원본 파일을 찾을 수 없습니다.")
    pdf_path = Path(raw_stored)
    if not pdf_path.exists() or pdf_path.suffix.lower() != ".pdf":
        raise FileNotFoundError("이미지 보기는 PDF 원본 파일이 있는 문서만 지원합니다.")

    zoom_clamped = max(0.8, min(2.2, float(zoom or 1.45)))
    cache_dir = get_lecture_exports_dir() / "page_cache" / doc_id
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f"p{int(page_no)}_z{int(zoom_clamped * 100)}.png"
    if cache_file.exists():
        return cache_file.read_bytes()

    pdf = pymupdf.open(str(pdf_path))
    try:
        idx = max(0, min(len(pdf) - 1, int(page_no) - 1))
        page = pdf[idx]
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom_clamped, zoom_clamped), alpha=False)
        png_bytes = pix.tobytes("png")
    finally:
        pdf.close()

    try:
        cache_file.write_bytes(png_bytes)
    except OSError:
        pass
    return png_bytes


def _pack_pages_text(pages: list[dict[str, Any]], max_chars: int = 16000) -> str:
    parts: list[str] = []
    used = 0
    for p in pages:
        txt = re.sub(r"[ \t]+", " ", strip_indesign_slugs(p.get("text") or "")).strip()
        if not txt:
            continue
        block = f"[p.{p['page_no']}]\n{txt}\n"
        if used + len(block) > max_chars:
            remain = max(0, max_chars - used)
            if remain > 200:
                parts.append(block[:remain] + "...")
            break
        parts.append(block)
        used += len(block)
    return "\n".join(parts)


async def analyze_book_blueprint(
    db: Database,
    store: LectureStore,
    doc_id: str,
    mode: str = "hybrid",  # quick | chapter | hybrid | full
    chapter_indices: list[int] | None = None,
    page_start: int | None = None,
    page_end: int | None = None,
    use_ai: bool = True,
) -> dict[str, Any]:
    """Refresh book blueprint using the 4-tier hybrid TOC engine + optional AI intent analysis."""
    doc, pages = _get_doc_pages(db, doc_id)
    existing = store.get_blueprint_by_doc(doc_id)
    if existing and not needs_v2_reparse(existing):
        base = existing
    else:
        base = extract_book_structure_offline(db, doc_id)
    page_map = {p["page_no"]: p for p in pages}

    if not use_ai:
        base["analysis_mode"] = mode
        return store.upsert_blueprint(base)

    chapters: list[dict[str, Any]] = [dict(c) for c in (base.get("chapters") or [])]

    if mode == "quick":
        p_s = max(1, int(page_start or (chapters[0]["page_start"] if chapters else 1)))
        p_e = max(p_s, int(page_end or (chapters[0]["page_end"] if chapters else min(len(pages), 15))))
        target_pages = [page_map[p] for p in range(p_s, p_e + 1) if p in page_map]
        excerpt = _pack_pages_text(target_pages, max_chars=14000)
        prompt = f"""당신은 신학·목회·교육학 전문 도서 편집장입니다.
아래 도서 발췌 원문만을 근거로 저자의 정확한 의도와 핵심 구조를 순수 JSON으로 분석하세요.
절대 원문에 없는 내용을 지어내지 말고, 인용구에는 반드시 실제 [p.XX] 쪽수를 표기하세요.

[도서명] {doc['title']}
[분석 범위] p.{p_s} ~ p.{p_e}

[원문 발췌]
{excerpt}

[출력 JSON 형식 — 순수 JSON만 출력]
{{
  "author_name": "저자명 (원문에 없으면 빈 문자열)",
  "author_intent": "이 구간에서 저자가 독자에게 전달하려는 궁극적 목적과 의도 (3~4문장)",
  "core_thesis": "핵심 명제 1문장",
  "target_readers": "저자가 염두에 둔 독자층",
  "common_misconceptions": ["저자가 바로잡으려는 흔한 오해 1", "흔한 오해 2"],
  "chapter_summary": "이 구간의 논지 요약 (3문장)",
  "key_concepts": ["핵심 개념 1", "핵심 개념 2", "핵심 개념 3"],
  "key_quotes": [{{"quote": "원문 핵심 문장", "page": {p_s}}}],
  "scriptures": ["언급된 성경구절"]
}}"""
        ai_obj, engine = await run_ai_json_task(db, prompt, timeout_sec=90)
        if ai_obj:
            base["author_name"] = ai_obj.get("author_name") or base.get("author_name", "")
            base["author_intent"] = ai_obj.get("author_intent") or base["author_intent"]
            base["core_thesis"] = ai_obj.get("core_thesis") or base["core_thesis"]
            base["target_readers"] = ai_obj.get("target_readers") or base["target_readers"]
            if ai_obj.get("common_misconceptions"):
                base["common_misconceptions"] = [str(x) for x in ai_obj["common_misconceptions"][:5]]
            for c in chapters:
                if not (c["page_end"] < p_s or c["page_start"] > p_e):
                    c["summary"] = ai_obj.get("chapter_summary") or c["summary"]
                    c["author_purpose"] = ai_obj.get("author_intent") or c["author_purpose"]
                    if ai_obj.get("key_concepts"):
                        c["key_concepts"] = [str(x) for x in ai_obj["key_concepts"][:6]]
                    if ai_obj.get("key_quotes"):
                        c["key_quotes"] = [
                            {"quote": str(q.get("quote", "")), "page": int(q.get("page") or p_s), "source_basis": "book_quote"}
                            for q in ai_obj["key_quotes"]
                            if isinstance(q, dict) and q.get("quote")
                        ][:4]
                    c["analyzed"] = True
            base["chapters"] = chapters
            base["analysis_mode"] = "quick"
            base["status"] = "partial_analyzed"
            base["ai_engine"] = engine
        return store.upsert_blueprint(base)

    if mode in ("chapter", "hybrid") and chapter_indices:
        target_idxs = set(int(i) for i in chapter_indices)
        target_chapters = [c for c in chapters if int(c["index"]) in target_idxs]
    elif mode == "full":
        target_chapters = chapters
    else:
        target_chapters = chapters[: min(3, len(chapters))]

    engine_used = base.get("ai_engine", "offline")
    batch_size = 3
    batches = [target_chapters[i : i + batch_size] for i in range(0, len(target_chapters), batch_size)]
    sem = asyncio.Semaphore(3)
    merge_lock = asyncio.Lock()

    async def _run_batch(batch: list[dict[str, Any]]) -> None:
        nonlocal engine_used
        batch_sections: list[str] = []
        per_ch_budget = max(3500, 14000 // max(1, len(batch)))
        for c in batch:
            ch_pages = [page_map[p] for p in range(c["page_start"], c["page_end"] + 1) if p in page_map]
            if len(ch_pages) > 12:
                step = max(1, len(ch_pages) // 10)
                sampled = ch_pages[::step][:10] + ([ch_pages[-1]] if ch_pages[-1] not in ch_pages[::step][:10] else [])
            else:
                sampled = ch_pages
            batch_sections.append(
                f"=== 단원 {c['index']}: {c['title']} (p.{c['page_start']}~{c['page_end']}) ===\n"
                + _pack_pages_text(sampled, max_chars=per_ch_budget)
            )

        map_prompt = f"""당신은 신학·목회 도서의 저자 의도를 정밀하게 분석하는 수석 연구위원입니다.
아래 도서 단원들의 원문만 근거로 각 단원의 저자 의도, 핵심 논지, 원문 인용구(실제 쪽수 필수), 성경구절을 순수 JSON으로 정리하세요.

[도서명] {doc['title']}
{chr(10).join(batch_sections)}

[출력 JSON — 순수 JSON 객체만 출력]
{{
  "chapters": [
    {{
      "index": 1,
      "summary": "단원 핵심 내용 요약 (2~3문장)",
      "author_purpose": "저자가 이 단원을 배치한 이유와 독자에게 일으키려는 변화 (2문장)",
      "key_concepts": ["핵심 개념 1", "핵심 개념 2", "핵심 개념 3"],
      "key_quotes": [{{"quote": "실제 원문 핵심 문장", "page": 1}}],
      "scriptures": ["성경구절"]
    }}
  ]
}}"""
        async with sem:
            ai_batch, eng = await run_ai_json_task(db, map_prompt, timeout_sec=110)
        if ai_batch and isinstance(ai_batch.get("chapters"), list):
            async with merge_lock:
                engine_used = eng
                by_idx = {int(item.get("index") or 0): item for item in ai_batch["chapters"] if isinstance(item, dict)}
                for c in chapters:
                    upd = by_idx.get(int(c["index"]))
                    if upd:
                        c["summary"] = str(upd.get("summary") or c["summary"])
                        c["author_purpose"] = str(upd.get("author_purpose") or c["author_purpose"])
                        if upd.get("key_concepts"):
                            c["key_concepts"] = [str(x) for x in upd["key_concepts"][:6]]
                        if upd.get("key_quotes"):
                            c["key_quotes"] = [
                                {"quote": str(q.get("quote", "")), "page": int(q.get("page") or c["page_start"]), "source_basis": "book_quote"}
                                for q in upd["key_quotes"]
                                if isinstance(q, dict) and q.get("quote")
                            ][:3]
                        if upd.get("scriptures"):
                            merged_sc = list(dict.fromkeys([str(s) for s in upd["scriptures"]] + (c.get("scriptures") or [])))
                            c["scriptures"] = merged_sc[:10]
                        c["analyzed"] = True
                # Incremental checkpoint save so long books never lose completed batches
                base["chapters"] = chapters
                base["ai_engine"] = engine_used
                store.upsert_blueprint(base)

    if batches:
        await asyncio.gather(*(_run_batch(b) for b in batches))

    analyzed_cnt = sum(1 for c in chapters if c.get("analyzed"))
    # Reduce pass: synthesize book-level thesis/intent/misconceptions from analyzed chapter summaries
    if analyzed_cnt > 0 and (mode == "full" or "AI 정밀 해부를 실행하면" in str(base.get("author_intent") or "")):
        ch_digest = "\n".join(
            f"- {c['index']}장 {c['title']}: {c.get('summary', '')} / 의도: {c.get('author_purpose', '')}"
            for c in chapters
            if c.get("analyzed")
        )[:10000]
        reduce_prompt = f"""아래는 도서 '{doc['title']}' 각 단원의 분석 결과입니다.
이를 종합하여 도서 전체의 저자 의도와 핵심 구조를 순수 JSON으로만 정리하세요.

[단원별 분석 요약]
{ch_digest}

[출력 JSON]
{{
  "author_name": "저자명 (모르면 빈 문자열)",
  "author_intent": "책 전체를 통해 저자가 독자에게 일으키려는 변화와 집필 의도 (3~4문장)",
  "core_thesis": "도서 전체 핵심 명제 1문장",
  "target_readers": "주요 독자층",
  "common_misconceptions": ["저자가 바로잡으려는 흔한 오해 1", "흔한 오해 2"]
}}"""
        reduce_obj, r_eng = await run_ai_json_task(db, reduce_prompt, timeout_sec=75)
        if reduce_obj:
            engine_used = r_eng or engine_used
            base["author_name"] = reduce_obj.get("author_name") or base.get("author_name", "")
            base["author_intent"] = reduce_obj.get("author_intent") or base["author_intent"]
            base["core_thesis"] = reduce_obj.get("core_thesis") or base["core_thesis"]
            base["target_readers"] = reduce_obj.get("target_readers") or base["target_readers"]
            if reduce_obj.get("common_misconceptions"):
                base["common_misconceptions"] = [str(x) for x in reduce_obj["common_misconceptions"][:5]]

    base["chapters"] = chapters
    base["analysis_mode"] = mode
    base["status"] = "full_analyzed" if (chapters and analyzed_cnt == len(chapters)) else (
        "partial_analyzed" if analyzed_cnt > 0 else "structure_ready"
    )
    base["ai_engine"] = engine_used
    return store.upsert_blueprint(base)
