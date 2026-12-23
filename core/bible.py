from __future__ import annotations

import re
from typing import Any

from core.database import Database

# (order, full_name, abbr, code, testament, chapters)
BIBLE_BOOKS_META: tuple[tuple[int, str, str, str, str, int], ...] = (
    # Old Testament (39)
    (1, "창세기", "창", "Gen", "OT", 50),
    (2, "출애굽기", "출", "Exo", "OT", 40),
    (3, "레위기", "레", "Lev", "OT", 27),
    (4, "민수기", "민", "Num", "OT", 36),
    (5, "신명기", "신", "Deu", "OT", 34),
    (6, "여호수아", "수", "Jos", "OT", 24),
    (7, "사사기", "삿", "Jdg", "OT", 21),
    (8, "룻기", "룻", "Rut", "OT", 4),
    (9, "사무엘상", "삼상", "1Sa", "OT", 31),
    (10, "사무엘하", "삼하", "2Sa", "OT", 24),
    (11, "열왕기상", "왕상", "1Ki", "OT", 22),
    (12, "열왕기하", "왕하", "2Ki", "OT", 25),
    (13, "역대상", "대상", "1Ch", "OT", 29),
    (14, "역대하", "대하", "2Ch", "OT", 36),
    (15, "에스라", "스", "Ezr", "OT", 10),
    (16, "느헤미야", "느", "Neh", "OT", 13),
    (17, "에스더", "에", "Est", "OT", 10),
    (18, "욥기", "욥", "Job", "OT", 42),
    (19, "시편", "시", "Psa", "OT", 150),
    (20, "잠언", "잠", "Pro", "OT", 31),
    (21, "전도서", "전", "Ecc", "OT", 12),
    (22, "아가", "아", "Sng", "OT", 8),
    (23, "이사야", "사", "Isa", "OT", 66),
    (24, "예레미야", "렘", "Jer", "OT", 52),
    (25, "예레미야애가", "애", "Lam", "OT", 5),
    (26, "에스겔", "겔", "Eze", "OT", 48),
    (27, "다니엘", "단", "Dan", "OT", 12),
    (28, "호세아", "호", "Hos", "OT", 14),
    (29, "요엘", "욜", "Jol", "OT", 3),
    (30, "아모스", "암", "Amo", "OT", 9),
    (31, "오바댜", "옵", "Oba", "OT", 1),
    (32, "요나", "욘", "Jon", "OT", 4),
    (33, "미가", "미", "Mic", "OT", 7),
    (34, "나훔", "나", "Nah", "OT", 3),
    (35, "하박국", "합", "Hab", "OT", 3),
    (36, "스바냐", "습", "Zep", "OT", 3),
    (37, "학개", "학", "Hag", "OT", 2),
    (38, "스가랴", "슥", "Zec", "OT", 14),
    (39, "말라기", "말", "Mal", "OT", 4),
    # New Testament (27)
    (40, "마태복음", "마", "Mat", "NT", 28),
    (41, "마가복음", "막", "Mrk", "NT", 16),
    (42, "누가복음", "눅", "Luk", "NT", 24),
    (43, "요한복음", "요", "Jhn", "NT", 21),
    (44, "사도행전", "행", "Act", "NT", 28),
    (45, "로마서", "롬", "Rom", "NT", 16),
    (46, "고린도전서", "고전", "1Co", "NT", 16),
    (47, "고린도후서", "고후", "2Co", "NT", 13),
    (48, "갈라디아서", "갈", "Gal", "NT", 6),
    (49, "에베소서", "엡", "Eph", "NT", 6),
    (50, "빌립보서", "빌", "Php", "NT", 4),
    (51, "골로새서", "골", "Col", "NT", 4),
    (52, "데살로니가전서", "살전", "1Th", "NT", 5),
    (53, "데살로니가후서", "살후", "2Th", "NT", 3),
    (54, "디모데전서", "딤전", "1Ti", "NT", 6),
    (55, "디모데후서", "딤후", "2Ti", "NT", 4),
    (56, "디도서", "딛", "Tit", "NT", 3),
    (57, "빌레몬서", "몬", "Phm", "NT", 1),
    (58, "히브리서", "히", "Heb", "NT", 13),
    (59, "야고보서", "약", "Jas", "NT", 5),
    (60, "베드로전서", "벧전", "1Pe", "NT", 5),
    (61, "베드로후서", "벧후", "2Pe", "NT", 3),
    (62, "요한일서", "요일", "1Jn", "NT", 5),
    (63, "요한이서", "요이", "2Jn", "NT", 1),
    (64, "요한삼서", "요삼", "3Jn", "NT", 1),
    (65, "유다서", "유", "Jud", "NT", 1),
    (66, "요한계시록", "계", "Rev", "NT", 22),
)

_BOOK_LOOKUP: dict[str, tuple[int, str, str, str, str, int]] = {}
for _meta in BIBLE_BOOKS_META:
    _BOOK_LOOKUP[_meta[1]] = _meta
    _BOOK_LOOKUP[_meta[2]] = _meta

# Put longer names first so e.g. '예레미야애가' matches before '예레미야', '요한복음' before '요'
_ALL_BOOK_NAMES_SORTED = sorted(_BOOK_LOOKUP.keys(), key=len, reverse=True)
_BIBLE_BOOKS_ALT = "|".join(re.escape(name) for name in _ALL_BOOK_NAMES_SORTED)

_SCRIPTURE_RE = re.compile(
    rf"(?<![가-힣A-Za-z])(?P<book>{_BIBLE_BOOKS_ALT})\s*"
    rf"(?P<chapter>\d{{1,3}})\s*"
    rf"(?:"
    rf"[:장편]\s*(?P<verse_start>\d{{1,3}})(?:\s*[-~–]\s*(?P<verse_end>\d{{1,3}}))?(?:\s*절)?"
    rf"|\s*(?P<chap_unit>[장편])"
    rf")"
)

_SCRIPTURE_SHORT_RE = re.compile(
    rf"(?<![가-힣A-Za-z])(?P<book>{_BIBLE_BOOKS_ALT})\s*(?P<chapter>\d{{1,3}})\s*$"
)


def parse_scripture_ref(raw: str) -> dict[str, Any] | None:
    """Parse and validate a Korean Bible reference string against exact 66-book chapter bounds."""
    s = (raw or "").strip()
    if not s:
        return None
    m = _SCRIPTURE_RE.search(s)
    if m:
        book_tok = m.group("book")
        ch = int(m.group("chapter"))
        vs = int(m.group("verse_start")) if m.group("verse_start") else None
        ve = int(m.group("verse_end")) if m.group("verse_end") else None
        matched_raw = re.sub(r"\s+", " ", m.group(0)).strip()
    else:
        m2 = _SCRIPTURE_SHORT_RE.match(s)
        if not m2:
            return None
        book_tok = m2.group("book")
        ch = int(m2.group("chapter"))
        vs = None
        ve = None
        matched_raw = re.sub(r"\s+", " ", m2.group(0)).strip()

    meta = _BOOK_LOOKUP.get(book_tok)
    if not meta:
        return None
    order, full_name, abbr, code, testament, max_chapters = meta
    if ch < 1 or ch > max_chapters:
        return None
    if vs is not None and vs < 1:
        return None
    if ve is not None and (vs is None or ve < vs):
        ve = None

    unit = "편" if full_name == "시편" else "장"
    if vs is not None:
        if ve is not None and ve != vs:
            canonical = f"{full_name} {ch}:{vs}-{ve}"
            short = f"{abbr} {ch}:{vs}-{ve}"
        else:
            canonical = f"{full_name} {ch}:{vs}"
            short = f"{abbr} {ch}:{vs}"
    else:
        canonical = f"{full_name} {ch}{unit}"
        short = f"{abbr} {ch}{unit}"

    return {
        "order": order,
        "book": full_name,
        "abbr": abbr,
        "code": code,
        "testament": testament,
        "chapter": ch,
        "verse_start": vs,
        "verse_end": ve,
        "canonical": canonical,
        "short": short,
        "raw": matched_raw,
    }


def extract_scriptures(text: str, limit: int = 12, normalize: bool = False) -> list[str]:
    """Extract validated Bible references from text, deduplicating canonical equivalents."""
    seen_canonical: set[str] = set()
    out: list[str] = []
    for m in _SCRIPTURE_RE.finditer(text or ""):
        raw = re.sub(r"\s+", " ", m.group(0)).strip()
        parsed = parse_scripture_ref(raw)
        if not parsed:
            continue
        key = parsed["canonical"]
        if key in seen_canonical:
            continue
        seen_canonical.add(key)
        out.append(parsed["canonical"] if normalize else raw)
        if len(out) >= limit:
            break
    return out


def sort_scriptures_canonically(refs: list[str]) -> list[str]:
    """Sort Bible reference strings in canonical 66-book order, placing unparsed items last."""
    def _sort_key(ref: str) -> tuple[int, int, int, int, str]:
        p = parse_scripture_ref(ref)
        if not p:
            return (999, 0, 0, 0, ref)
        return (
            p["order"],
            p["chapter"],
            p["verse_start"] or 0,
            p["verse_end"] or 0,
            ref,
        )

    return sorted(refs, key=_sort_key)


def _make_snippet(text: str, needles: list[str], radius: int = 110) -> str:
    clean = re.sub(r"\s+", " ", text or "").strip()
    if not clean:
        return ""
    idx = -1
    for n in needles:
        pos = clean.find(n)
        if pos >= 0 and (idx == -1 or pos < idx):
            idx = pos
    if idx < 0:
        return clean[: radius * 2].strip()
    start = max(0, idx - radius)
    end = min(len(clean), idx + radius + 30)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(clean) else ""
    return f"{prefix}{clean[start:end].strip()}{suffix}"


def search_scripture_in_db(
    db: Database,
    ref_query: str,
    notebook_id: str | None = None,
    doc_id: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    """Search indexed document chunks for a Bible reference across full and abbreviated forms."""
    parsed = parse_scripture_ref(ref_query)
    if not parsed:
        return {"parsed": None, "query": ref_query, "hits": [], "total": 0}

    full = parsed["book"]
    abbr = parsed["abbr"]
    ch = parsed["chapter"]
    vs = parsed["verse_start"]

    patterns: list[str] = []
    if vs is not None:
        raw_needles = [
            f"{full} {ch}:{vs}",
            f"{full}{ch}:{vs}",
            f"{abbr} {ch}:{vs}",
            f"{abbr}{ch}:{vs}",
            f"{full} {ch}장 {vs}",
            f"{full} {ch}장{vs}",
            f"{abbr} {ch}장 {vs}",
            f"{full} {ch}편 {vs}",
            f"{abbr} {ch}편 {vs}",
        ]
    else:
        raw_needles = [
            f"{full} {ch}:",
            f"{full}{ch}:",
            f"{abbr} {ch}:",
            f"{abbr}{ch}:",
            f"{full} {ch}장",
            f"{full} {ch}편",
            f"{abbr} {ch}장",
            f"{abbr} {ch}편",
        ]
    seen_n: set[str] = set()
    for n in raw_needles:
        if n not in seen_n:
            seen_n.add(n)
            patterns.append(n)

    where_clauses: list[str] = []
    params: list[Any] = []
    like_parts = ["c.content LIKE ?" for _ in patterns]
    where_clauses.append("(" + " OR ".join(like_parts) + ")")
    params.extend(f"%{p}%" for p in patterns)

    if notebook_id:
        where_clauses.append("c.notebook_id = ?")
        params.append(notebook_id)
    if doc_id:
        where_clauses.append("c.doc_id = ?")
        params.append(doc_id)

    sql = (
        "SELECT c.doc_id, d.title AS doc_title, c.page_start, c.page_end, c.content "
        "FROM chunks c "
        "JOIN documents d ON d.id = c.doc_id "
        "WHERE " + " AND ".join(where_clauses) + " "
        "ORDER BY d.title, c.page_start "
        "LIMIT ?"
    )
    params.append(max(1, min(limit * 2, 100)))

    with db.connect() as conn:
        rows = conn.execute(sql, params).fetchall()

    hits: list[dict[str, Any]] = []
    seen_loc: set[tuple[str, int]] = set()
    for r in rows:
        loc = (str(r["doc_id"]), int(r["page_start"] or 0))
        if loc in seen_loc:
            continue
        text = str(r["content"] or "")
        matched_refs = extract_scriptures(text, limit=10, normalize=True)
        # Double-check against word boundaries for short abbreviations like '요 3:16'
        if not any(n in text for n in patterns):
            continue
        seen_loc.add(loc)
        hits.append(
            {
                "doc_id": str(r["doc_id"]),
                "doc_title": str(r["doc_title"] or ""),
                "page_start": int(r["page_start"] or 0),
                "page_end": int(r["page_end"] or 0),
                "snippet": _make_snippet(text, patterns),
                "matched_refs": matched_refs,
            }
        )
        if len(hits) >= limit:
            break

    return {
        "parsed": parsed,
        "query": ref_query,
        "hits": hits,
        "total": len(hits),
    }
