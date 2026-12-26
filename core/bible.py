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

# Exact 66-book chapter max-verse lookup table (keyed by full Korean book name).
# Allows 3 John 15 (Korean 개역개정/KRV) and 2 Cor 13:14 (standard split).
BIBLE_CHAPTER_VERSES: dict[str, tuple[int, ...]] = {
    "창세기": (31,25,24,26,32,22,24,22,29,32,32,20,18,24,21,16,27,33,38,18,34,24,20,67,34,35,46,22,35,43,55,32,20,31,29,43,36,30,23,23,57,38,34,34,28,34,31,22,33,26),
    "출애굽기": (22,25,22,31,23,30,25,32,35,29,10,51,22,31,27,36,16,27,25,26,36,31,33,18,40,37,21,43,46,38,18,35,23,35,35,38,29,31,43,38),
    "레위기": (17,16,17,35,19,30,38,36,24,20,47,8,59,57,33,34,16,30,37,27,24,33,44,23,55,46,34),
    "민수기": (54,34,51,49,31,27,89,26,23,36,35,16,33,45,41,50,13,32,22,29,35,41,30,25,18,65,23,31,40,16,54,42,56,29,34,13),
    "신명기": (46,37,29,49,33,25,26,20,29,22,32,32,18,29,23,22,20,22,21,20,23,30,25,22,19,19,26,68,29,20,30,52,29,12),
    "여호수아": (18,24,17,24,15,27,26,35,27,43,23,24,33,15,63,10,18,28,51,9,45,34,16,33),
    "사사기": (36,23,31,24,31,40,25,35,57,18,40,15,25,20,20,31,13,31,30,48,25),
    "룻기": (22,23,18,22),
    "사무엘상": (28,36,21,22,12,21,17,22,27,27,15,25,23,52,35,23,58,30,24,42,15,23,29,22,44,25,12,25,11,31,13),
    "사무엘하": (27,32,39,12,25,23,29,18,13,19,27,31,39,33,37,23,29,33,43,26,22,51,39,25),
    "열왕기상": (53,46,28,34,18,38,51,66,28,29,43,33,34,31,34,34,24,46,21,43,29,53),
    "열왕기하": (18,25,27,44,27,33,20,29,37,36,21,21,25,29,38,20,41,37,37,21,26,20,37,20,30),
    "역대상": (54,55,24,43,26,81,40,40,44,14,47,40,14,17,29,43,27,17,19,8,30,19,32,31,31,32,34,21,30),
    "역대하": (17,18,17,22,14,42,22,18,31,19,23,16,22,15,19,14,19,34,11,37,20,12,21,27,28,23,9,27,36,27,21,33,25,33,27,23),
    "에스라": (11,70,13,24,17,22,28,36,15,44),
    "느헤미야": (11,20,32,23,19,19,73,18,38,39,36,47,31),
    "에스더": (22,23,15,17,14,14,10,17,32,3),
    "욥기": (22,13,26,21,27,30,21,22,35,22,20,25,28,22,35,22,16,21,29,29,34,30,17,25,6,14,23,28,25,31,40,22,33,37,16,33,24,41,30,24,34,17),
    "시편": (6,12,8,8,12,10,17,9,20,18,7,8,6,7,5,11,15,50,14,9,13,31,6,10,22,12,14,9,11,12,24,11,22,22,28,12,40,22,13,17,13,11,5,26,17,11,9,14,20,23,19,9,6,7,23,13,11,11,17,12,8,12,11,10,13,20,7,35,36,5,24,20,28,23,10,12,20,72,13,19,16,8,18,12,13,17,7,18,52,17,16,15,5,23,11,13,12,9,9,5,8,28,22,35,45,48,43,13,31,7,10,10,9,8,18,19,2,29,176,7,8,9,4,8,5,6,5,6,8,8,3,18,3,3,21,26,9,8,24,13,10,7,12,15,21,10,20,14,9,6),
    "잠언": (33,22,35,27,23,35,27,36,18,32,31,28,25,35,33,33,28,24,29,30,31,29,35,34,28,28,27,28,27,33,31),
    "전도서": (18,26,22,16,20,12,29,17,18,20,10,14),
    "아가": (17,17,11,16,16,13,13,14),
    "이사야": (31,22,26,6,30,13,25,22,21,34,16,6,22,32,9,14,14,7,25,6,17,25,18,23,12,21,13,29,24,33,9,20,24,17,10,22,38,22,8,31,29,25,28,28,25,13,15,22,26,11,23,15,12,17,13,12,21,14,21,22,11,12,19,12,25,24),
    "예레미야": (19,37,25,31,31,30,34,22,26,25,23,17,27,22,21,21,27,23,15,18,14,30,40,10,38,24,22,17,32,24,40,44,26,22,19,32,21,28,18,16,18,22,13,30,5,28,7,47,39,46,64,34),
    "예레미야애가": (22,22,66,22,22),
    "에스겔": (28,10,27,17,17,14,27,18,11,22,25,28,23,23,8,63,24,32,14,49,32,31,49,27,17,21,36,26,21,26,18,32,33,31,15,38,28,23,29,49,26,20,27,31,25,24,23,35),
    "다니엘": (21,49,30,37,31,28,28,27,27,21,45,13),
    "호세아": (11,23,5,19,15,11,16,14,17,15,12,14,16,9),
    "요엘": (20,32,21),
    "아모스": (15,16,15,13,27,14,17,14,15),
    "오바댜": (21,),
    "요나": (17,10,10,11),
    "미가": (16,13,12,13,15,16,20),
    "나훔": (15,13,19),
    "하박국": (17,20,19),
    "스바냐": (18,15,20),
    "학개": (15,23),
    "스가랴": (21,13,10,14,11,15,14,23,17,12,17,14,9,21),
    "말라기": (14,17,18,6),
    "마태복음": (25,23,17,25,48,34,29,34,38,42,30,50,58,36,39,28,27,35,30,34,46,46,39,51,46,75,66,20),
    "마가복음": (45,28,35,41,43,56,37,38,50,52,33,44,37,72,47,20),
    "누가복음": (80,52,38,44,39,49,50,56,62,42,54,59,35,35,32,31,37,43,48,47,38,71,56,53),
    "요한복음": (51,25,36,54,47,71,53,59,41,42,57,50,38,31,27,33,26,40,42,31,25),
    "사도행전": (26,47,26,37,42,15,60,40,43,48,30,25,52,28,41,40,34,28,41,38,40,30,35,27,27,32,44,31),
    "로마서": (32,29,31,25,21,23,25,39,33,21,36,21,14,23,33,27),
    "고린도전서": (31,16,23,21,13,20,40,13,27,33,34,31,13,40,58,24),
    "고린도후서": (24,17,18,18,21,18,16,24,15,18,33,21,14),
    "갈라디아서": (24,21,29,31,26,18),
    "에베소서": (23,22,21,32,33,24),
    "빌립보서": (30,30,21,23),
    "골로새서": (29,23,25,18),
    "데살로니가전서": (10,20,13,18,28),
    "데살로니가후서": (12,17,18),
    "디모데전서": (20,15,16,16,25,21),
    "디모데후서": (18,26,17,22),
    "디도서": (16,15,15),
    "빌레몬서": (25,),
    "히브리서": (14,18,19,16,14,20,28,13,28,39,40,29,25),
    "야고보서": (27,26,18,17,20),
    "베드로전서": (25,25,22,19,14),
    "베드로후서": (21,22,18),
    "요한일서": (10,29,24,21,21),
    "요한이서": (13,),
    "요한삼서": (15,),
    "유다서": (25,),
    "요한계시록": (20,29,22,11,14,17,17,13,21,11,19,17,18,20,8,21,18,24,21,15,27,21),
}

_SINGLE_CHAPTER_BOOKS: frozenset[str] = frozenset(
    meta[1] for meta in BIBLE_BOOKS_META if meta[5] == 1
)
_SINGLE_CHAPTER_TOKENS: tuple[str, ...] = tuple(
    sorted(
        {tok for meta in BIBLE_BOOKS_META if meta[5] == 1 for tok in (meta[1], meta[2])},
        key=len,
        reverse=True,
    )
)
_SINGLE_CHAPTER_ALT = "|".join(re.escape(name) for name in _SINGLE_CHAPTER_TOKENS)

# Put longer names first so e.g. '예레미야애가' matches before '예레미야', '요한복음' before '요'
_ALL_BOOK_NAMES_SORTED = sorted(_BOOK_LOOKUP.keys(), key=len, reverse=True)
_BIBLE_BOOKS_ALT = "|".join(re.escape(name) for name in _ALL_BOOK_NAMES_SORTED)

_SCRIPTURE_RE = re.compile(
    rf"(?<![가-힣A-Za-z])(?:"
    rf"(?P<book>{_BIBLE_BOOKS_ALT})\s*"
    rf"(?P<chapter>\d{{1,3}})\s*"
    rf"(?:"
    rf"[:장편]\s*(?P<verse_start>\d{{1,3}})"
    rf"(?:"
    rf"\s*[-~–]\s*(?:(?P<chapter_end>\d{{1,3}})\s*[:장편]\s*)?(?P<verse_end>\d{{1,3}})"
    rf"|(?P<comma_tail>(?:\s*,\s*\d{{1,3}})+)"
    rf")?(?:\s*절)?(?![0-9])"
    rf"|\s*(?P<chap_unit>[장편])(?![0-9])"
    rf")"
    rf"|(?P<sbook>{_SINGLE_CHAPTER_ALT})\s*(?P<sverse>\d{{1,3}})"
    rf"(?:\s*[-~–]\s*(?P<sverse_end>\d{{1,3}})|(?P<scomma_tail>(?:\s*,\s*\d{{1,3}})+))?\s*절(?![0-9])"
    rf")"
)

_SCRIPTURE_SHORT_RE = re.compile(
    rf"(?<![가-힣A-Za-z])(?P<book>{_BIBLE_BOOKS_ALT})\s*(?P<chapter>\d{{1,3}})\s*$"
)


def get_chapter_max_verse(book_name_or_abbr: str, chapter: int) -> int | None:
    """Return exact max verse count for (book, chapter), or None if invalid."""
    meta = _BOOK_LOOKUP.get((book_name_or_abbr or "").strip())
    if not meta:
        return None
    full_name = meta[1]
    counts = BIBLE_CHAPTER_VERSES.get(full_name)
    if not counts or chapter < 1 or chapter > len(counts):
        return None
    return counts[chapter - 1]


def _validate_verse_bounds(full_name: str, ch: int, verse: int) -> bool:
    counts = BIBLE_CHAPTER_VERSES.get(full_name)
    if not counts or ch < 1 or ch > len(counts):
        return False
    return 1 <= verse <= counts[ch - 1]


def parse_scripture_ref(raw: str) -> dict[str, Any] | None:
    """Parse and validate a Korean Bible reference string against exact 66-book chapter & verse bounds."""
    s = (raw or "").strip()
    if not s:
        return None

    m = _SCRIPTURE_RE.search(s)
    ch_end: int | None = None
    extra_verses: list[int] = []
    is_single_chap_verse = False

    if m:
        if m.group("sbook"):
            book_tok = m.group("sbook")
            ch = 1
            vs = int(m.group("sverse"))
            ve = int(m.group("sverse_end")) if m.group("sverse_end") else None
            comma_raw = m.group("scomma_tail") or ""
            is_single_chap_verse = True
        else:
            book_tok = m.group("book")
            ch = int(m.group("chapter"))
            vs = int(m.group("verse_start")) if m.group("verse_start") else None
            ch_end = int(m.group("chapter_end")) if m.group("chapter_end") else None
            ve = int(m.group("verse_end")) if m.group("verse_end") else None
            comma_raw = m.group("comma_tail") or ""
        if comma_raw and vs is not None:
            extra_verses = [int(x) for x in re.findall(r"\d{1,3}", comma_raw)]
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

    if vs is not None:
        if not _validate_verse_bounds(full_name, ch, vs):
            return None

    if ch_end is not None:
        if ch_end < ch or ch_end > max_chapters:
            return None
        if ve is None or not _validate_verse_bounds(full_name, ch_end, ve):
            return None
        if ch_end == ch and vs is not None and ve < vs:
            return None
    elif ve is not None:
        if vs is None or ve < vs:
            return None
        if not _validate_verse_bounds(full_name, ch, ve):
            return None

    valid_extras: list[int] = []
    if extra_verses:
        for ev in extra_verses:
            if not _validate_verse_bounds(full_name, ch, ev):
                return None
            if ev not in valid_extras and ev != vs:
                valid_extras.append(ev)

    verses_list: list[int] = []
    if vs is not None:
        verses_list = [vs, *valid_extras]

    unit = "편" if full_name == "시편" else "장"
    if vs is not None:
        if ch_end is not None and ch_end != ch and ve is not None:
            canonical = f"{full_name} {ch}:{vs}-{ch_end}:{ve}"
            short = f"{abbr} {ch}:{vs}-{ch_end}:{ve}"
        elif valid_extras:
            tail = ", ".join(str(v) for v in verses_list)
            canonical = f"{full_name} {ch}:{tail}"
            short = f"{abbr} {ch}:{tail}"
        elif ve is not None and ve != vs:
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
        "chapter_end": ch_end,
        "verse_start": vs,
        "verse_end": ve,
        "verses": verses_list,
        "is_single_chapter_book": full_name in _SINGLE_CHAPTER_BOOKS,
        "is_single_chapter_shorthand": is_single_chap_verse,
        "canonical": canonical,
        "short": short,
        "raw": matched_raw,
    }


def extract_scriptures(text: str, limit: int = 12, normalize: bool = False) -> list[str]:
    """Extract validated Bible references from text, expanding comma lists and deduplicating canonical equivalents."""
    seen_canonical: set[str] = set()
    out: list[str] = []
    for m in _SCRIPTURE_RE.finditer(text or ""):
        raw = re.sub(r"\s+", " ", m.group(0)).strip()
        parsed = parse_scripture_ref(raw)
        if not parsed:
            continue
        verses = parsed.get("verses") or []
        if len(verses) > 1:
            # Expand comma list e.g. '요 3:16, 18' -> ['요한복음 3:16', '요한복음 3:18']
            full_book = parsed["book"]
            abbr = parsed["abbr"]
            ch = parsed["chapter"]
            for idx_v, v in enumerate(verses):
                canon_v = f"{full_book} {ch}:{v}"
                if canon_v in seen_canonical:
                    continue
                seen_canonical.add(canon_v)
                out.append(canon_v if normalize else (f"{abbr} {ch}:{v}" if idx_v > 0 else raw))
                if len(out) >= limit:
                    return out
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


def _build_boundary_regex_for_parsed(parsed: dict[str, Any]) -> re.Pattern[str]:
    """Build exact regex enforcing (?<![가-힣A-Za-z]) before book and (?![0-9]) after verse."""
    full = re.escape(parsed["book"])
    abbr = re.escape(parsed["abbr"])
    book_alt = f"(?:{full}|{abbr})"
    ch = int(parsed["chapter"])
    vs = parsed["verse_start"]
    ve = parsed.get("verse_end")
    ch_end = parsed.get("chapter_end")
    verses = parsed.get("verses") or ([] if vs is None else [vs])

    if vs is None:
        return re.compile(
            rf"(?<![가-힣A-Za-z]){book_alt}\s*{ch}\s*(?:[:장편](?![0-9])|\s*[장편])"
        )

    verse_parts: list[str] = []
    if ch_end is not None and ch_end != ch and ve is not None:
        verse_parts.append(rf"{ch}\s*[:장편]\s*{vs}\s*[-~–]\s*{ch_end}\s*[:장편]\s*{ve}(?![0-9])")
    elif ve is not None and ve > vs:
        verse_parts.append(rf"{ch}\s*[:장편]\s*{vs}\s*[-~–]\s*{ve}(?![0-9])")
        for v in range(vs, min(ve + 1, vs + 30)):
            verse_parts.append(rf"{ch}\s*[:장편]\s*{v}(?![0-9])")
            if parsed.get("is_single_chapter_book"):
                verse_parts.append(rf"{v}\s*절(?![0-9])")
    else:
        for v in verses:
            verse_parts.append(rf"{ch}\s*[:장편]\s*{v}(?![0-9])")
            if parsed.get("is_single_chapter_book"):
                verse_parts.append(rf"{v}\s*절(?![0-9])")

    return re.compile(rf"(?<![가-힣A-Za-z]){book_alt}\s*(?:{'|'.join(verse_parts)})")


def search_scripture_in_db(
    db: Database,
    ref_query: str,
    notebook_id: str | None = None,
    doc_id: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    """Search indexed document chunks for a Bible reference across full and abbreviated forms with strict verse boundaries."""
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
        if parsed.get("is_single_chapter_book"):
            raw_needles.extend([
                f"{full} {vs}절",
                f"{full}{vs}절",
                f"{abbr} {vs}절",
                f"{abbr}{vs}절",
            ])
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
    params.append(max(1, min(limit * 4, 200)))

    with db.connect() as conn:
        rows = conn.execute(sql, params).fetchall()

    boundary_re = _build_boundary_regex_for_parsed(parsed)
    hits: list[dict[str, Any]] = []
    seen_loc: set[tuple[str, int]] = set()
    for r in rows:
        loc = (str(r["doc_id"]), int(r["page_start"] or 0))
        if loc in seen_loc:
            continue
        text = str(r["content"] or "")
        # P0-16: Strictly enforce (?![0-9]) boundary so '요 3:1' NEVER matches '요 3:16' or '요 3:10'
        if not boundary_re.search(text):
            continue
        matched_refs = extract_scriptures(text, limit=10, normalize=True)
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
