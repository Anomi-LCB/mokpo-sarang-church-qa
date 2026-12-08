from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

import pymupdf

from core.config import resolve_stored_path
from core.database import Database
from core.lecture_store import LectureStore
from core.ocr_cleaner import clean_chapter_heading, clean_ocr_text
from server.cli_providers import load_ai_config, stream_cli_with_failover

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
    r"(?:Chapter|CHAPTER|Part|PART|Lesson|LESSON)\s*\d{1,2}\b[^\n]{0,70}|"
    r"(?:서문|머리말|프롤로그|들어가며|여는\s*글|결론|에필로그|나가는\s*글|맺는\s*말)\b[^\n]{0,50}"
    r")$"
)

_STOPWORDS = {
    "있다", "없다", "한다", "된다", "하는", "되는", "있는", "없는", "그리고", "그러나", "하지만", "또한",
    "위해", "대한", "통해", "에서", "으로", "까지", "부터", "것이다", "수있다", "우리", "자신", "사람",
    "그것", "이것", "모든", "어떤", "매우", "가장", "때문", "경우", "부분", "내용", "페이지",
}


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
        raw = re.sub(r"\s+", " ", str(p.get("text") or "")).strip()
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
            txt = re.sub(r"\s+", " ", str(p.get("text") or "")).strip()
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
    pages = [{"page_no": int(r["page_no"]), "text": str(r["text"] or "")} for r in rows]
    return doc, pages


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

    # Use top-level (or level <= 2 if level 1 is sparse) entries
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
    for i, (title, p_start) in enumerate(raw_entries[:40]):
        p_end = (raw_entries[i + 1][1] - 1) if i + 1 < len(raw_entries) else total_pages
        p_end = max(p_start, p_end)
        chapters.append(
            {
                "index": i + 1,
                "title": title,
                "page_start": p_start,
                "page_end": p_end,
            }
        )
    return chapters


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
                if cleaned_ln and (not found or pno > found[-1][1]):
                    found.append((cleaned_ln, pno))
                break

    if len(found) >= 2:
        chapters: list[dict[str, Any]] = []
        for i, (title, p_start) in enumerate(found[:40]):
            p_end = (found[i + 1][1] - 1) if i + 1 < len(found) else total_pages
            p_end = max(p_start, p_end)
            chapters.append({"index": i + 1, "title": title, "page_start": p_start, "page_end": p_end})
        return chapters

    # Fallback: smart fixed-size section slicing so even unheaded PDFs work cleanly
    if total_pages <= 15:
        return [{"index": 1, "title": f"전체 본문 (p.1~{total_pages})", "page_start": 1, "page_end": total_pages}]

    span = max(8, min(20, (total_pages + 7) // 8))
    chapters = []
    idx = 0
    cur = 1
    while cur <= total_pages:
        idx += 1
        end = min(total_pages, cur + span - 1)
        # Try picking first meaningful line as title hint
        first_p = next((p for p in pages if p["page_no"] == cur), None)
        hint = ""
        if first_p:
            for ln in (first_p["text"] or "").splitlines()[:5]:
                ln = ln.strip()
                if 4 <= len(ln) <= 45 and not re.match(r"^[-–—\d\s]+$", ln):
                    hint = f" · {ln}"
                    break
        chapters.append(
            {
                "index": idx,
                "title": f"제{idx}구간{hint}",
                "page_start": cur,
                "page_end": end,
            }
        )
        cur = end + 1
    return chapters


def extract_book_structure_offline(db: Database, doc_id: str) -> dict[str, Any]:
    """Instantly extract book chapter boundaries, scriptures, keywords, and quotes offline (0 won, <0.2s)."""
    doc, pages = _get_doc_pages(db, doc_id)
    total_pages = max(int(doc.get("page_count") or 0), len(pages), 1)
    raw_chapters = _detect_chapters_from_pdf_toc(doc, total_pages)
    if not raw_chapters:
        raw_chapters = _detect_chapters_from_text(pages)

    page_map = {p["page_no"]: p for p in pages}
    all_scriptures: list[str] = []
    all_quotes: list[dict[str, Any]] = []
    enriched_chapters: list[dict[str, Any]] = []

    for ch in raw_chapters:
        ch_pages = [page_map[p] for p in range(ch["page_start"], ch["page_end"] + 1) if p in page_map]
        ch_text, _ = clean_ocr_text("\n".join(p["text"] for p in ch_pages))
        ch["title"] = clean_chapter_heading(ch["title"])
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
            f"{', '.join(book_kw[:5]) or '핵심 신앙·행정 주제'}를 체계적으로 다루는 자료입니다. "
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
    }


def parse_json_from_llm(raw_text: str) -> dict[str, Any] | None:
    text = (raw_text or "").strip()
    if not text:
        return None
    # Strip markdown code fence if present
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    if fenced:
        try:
            obj = json.loads(fenced.group(1))
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        try:
            obj = json.loads(text[start : end + 1])
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
    return None


async def run_ai_json_task(db: Database, prompt: str, timeout_sec: int = 120) -> tuple[dict[str, Any] | None, str]:
    """Call configured AI engine (CLI/API/Ollama failover) and parse structured JSON safely."""
    cfg = load_ai_config(db)
    chunks: list[str] = []
    engine_used = "offline"
    try:
        async for engine_label, chunk in stream_cli_with_failover(
            primary_id=cfg.cli_provider or "claude",
            prompt=prompt,
            model=cfg.cli_model or None,
            failover_enabled=cfg.failover_enabled,
            timeout_sec=timeout_sec,
            ai_config=cfg,
        ):
            engine_used = str(engine_label or engine_used)
            if chunk:
                chunks.append(str(chunk))
        parsed = parse_json_from_llm("".join(chunks))
        if parsed is not None:
            return parsed, engine_used
    except Exception:
        return None, "offline"
    return None, "offline"


def _pack_pages_text(pages: list[dict[str, Any]], max_chars: int = 16000) -> str:
    parts: list[str] = []
    used = 0
    for p in pages:
        txt = re.sub(r"[ \t]+", " ", (p.get("text") or "")).strip()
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
    """3-Tier Book Intent Blueprint Analyzer:
    - quick: Fast 30s intent analysis of specific page range / chapter
    - chapter / hybrid: Offline TOC structure + selective deep AI dissection merged into blueprint
    - full: Whole-book Map-Reduce intent dissection (preface to conclusion) saved permanently
    """
    doc, pages = _get_doc_pages(db, doc_id)
    existing = store.get_blueprint_by_doc(doc_id)
    base = existing if existing and existing.get("chapters") else extract_book_structure_offline(db, doc_id)
    page_map = {p["page_no"]: p for p in pages}

    if not use_ai:
        base["analysis_mode"] = mode
        return store.upsert_blueprint(base)

    chapters: list[dict[str, Any]] = [dict(c) for c in (base.get("chapters") or [])]

    # Mode 1: Quick range analysis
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
  "key_concepts": ["핵심 개념 1", "핵심 개념 2", "핵심 개념 3", "핵심 개념 4"],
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

    # Mode 2 & 3: Chapter/Hybrid OR Full Book Map-Reduce
    if mode in ("chapter", "hybrid") and chapter_indices:
        target_idxs = set(int(i) for i in chapter_indices)
        target_chapters = [c for c in chapters if int(c["index"]) in target_idxs]
    elif mode == "full":
        target_chapters = chapters
    else:
        target_chapters = chapters[: min(3, len(chapters))]

    engine_used = base.get("ai_engine", "offline")

    # Group chapters in batches of up to 3 so even a 15-chapter book finishes cleanly in 3~5 LLM calls
    batch_size = 3
    for i in range(0, len(target_chapters), batch_size):
        batch = target_chapters[i : i + batch_size]
        batch_sections: list[str] = []
        per_ch_budget = max(3500, 14000 // max(1, len(batch)))
        for c in batch:
            ch_pages = [page_map[p] for p in range(c["page_start"], c["page_end"] + 1) if p in page_map]
            # Sample beginning, middle, and ending pages if chapter is very long to capture full arc
            if len(ch_pages) > 10:
                mid = len(ch_pages) // 2
                sampled = ch_pages[:4] + ch_pages[mid - 1 : mid + 2] + ch_pages[-3:]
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
        ai_batch, eng = await run_ai_json_task(db, map_prompt, timeout_sec=110)
        if ai_batch and isinstance(ai_batch.get("chapters"), list):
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
                            {
                                "quote": str(q.get("quote", "")),
                                "page": int(q.get("page") or c["page_start"]),
                                "source_basis": "book_quote",
                            }
                            for q in upd["key_quotes"]
                            if isinstance(q, dict) and q.get("quote")
                        ][:3]
                    if upd.get("scriptures"):
                        merged_sc = list(dict.fromkeys([str(s) for s in upd["scriptures"]] + (c.get("scriptures") or [])))
                        c["scriptures"] = merged_sc[:10]
                    c["analyzed"] = True

    # Reduce step: synthesize whole-book author intent, misconceptions, and narrative arc
    preface_pages = pages[: min(6, len(pages))]
    preface_text = _pack_pages_text(preface_pages, max_chars=4500)
    ch_digest = "\n".join(
        f"- 단원 {c['index']} [{c['title']} (p.{c['page_start']}~{c['page_end']})]: {c['summary']} | 의도: {c['author_purpose']}"
        for c in chapters[:24]
    )
    reduce_prompt = f"""당신은 교회 양육·강의 설계를 돕는 최고 수준의 도서 해부 전문가입니다.
아래 서문 발췌와 전 단원 요약을 종합해, 이 책 전체에 담긴 저자의 궁극적 의도와 논지 구조를 순수 JSON으로 완성하세요.

[도서명] {doc['title']}
[서문/앞부분 발췌]
{preface_text}

[전체 단원 요약]
{ch_digest}

[출력 JSON — 순수 JSON만 출력]
{{
  "author_name": "저자명 (확인 불가 시 빈 문자열)",
  "author_intent": "저자가 이 책을 집필한 궁극적 목적, 문제의식, 독자에게 주고 싶은 영적·실천적 변화 (4~5문장)",
  "core_thesis": "이 책 전체를 관통하는 단 하나의 핵심 명제 (1~2문장)",
  "target_readers": "저자가 주 대상으로 삼은 독자와 상황",
  "common_misconceptions": [
    "이 주제에 대해 성도들이 흔히 빠지지만 저자가 바로잡으려는 오해 1",
    "흔한 오해 2",
    "흔한 오해 3"
  ],
  "narrative_arc": [
    {{"stage": "1단계: 문제제기/기초", "chapter_title": "해당 단원명", "pages": "p.X~Y", "flow": "전체 논지 속 역할"}}
  ]
}}"""
    ai_reduce, eng_r = await run_ai_json_task(db, reduce_prompt, timeout_sec=100)
    if ai_reduce:
        engine_used = eng_r
        base["author_name"] = str(ai_reduce.get("author_name") or base.get("author_name", ""))
        base["author_intent"] = str(ai_reduce.get("author_intent") or base["author_intent"])
        base["core_thesis"] = str(ai_reduce.get("core_thesis") or base["core_thesis"])
        base["target_readers"] = str(ai_reduce.get("target_readers") or base["target_readers"])
        if ai_reduce.get("common_misconceptions"):
            base["common_misconceptions"] = [str(x) for x in ai_reduce["common_misconceptions"][:6]]
        if ai_reduce.get("narrative_arc"):
            base["narrative_arc"] = [x for x in ai_reduce["narrative_arc"] if isinstance(x, dict)][:12]

    # Rebuild global scripture & key quotes index from updated chapters
    all_sc: list[str] = []
    all_q: list[dict[str, Any]] = []
    for c in chapters:
        for s in c.get("scriptures") or []:
            if s not in all_sc:
                all_sc.append(s)
        for q in (c.get("key_quotes") or [])[:2]:
            all_q.append(q)

    analyzed_cnt = sum(1 for c in chapters if c.get("analyzed"))
    base["chapters"] = chapters
    base["scripture_index"] = all_sc[:40]
    base["key_quotes"] = all_q[:20]
    base["analysis_mode"] = mode
    base["status"] = "full_analyzed" if (chapters and analyzed_cnt == len(chapters)) else (
        "partial_analyzed" if analyzed_cnt > 0 else "structure_ready"
    )
    base["ai_engine"] = engine_used
    return store.upsert_blueprint(base)
