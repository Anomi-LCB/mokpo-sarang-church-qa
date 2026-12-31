from __future__ import annotations

import io
import json
import re
import subprocess
import tempfile
import time
import uuid
from collections import defaultdict
from html import escape as html_escape
from pathlib import Path
from typing import Any

from core.database import Database, now_iso
from core.lecture_export import (
    _resolve_block_image_path,
    build_lecture_flagship_deck_artifact,
)
from core.lecture_store import (
    BLOCK_TYPE_LABELS,
    LectureStore,
    convert_v1_segments_to_blocks,
    normalize_blocks,
)
from core.retriever import retrieve
from core.std_publisher import _find_headless_browser
from core.studio_generator import (
    _clean_snippet,
    _DEADLINE_RE,
    _make_citation,
    _target_count_by_length,
    ensure_studio_schema,
    list_studio_artifacts,
)

from core.lecture_studio_pack.catalog import *

_SCRIPTURE_REF_RE = re.compile(
    r"(?:창세기|출애굽기|레위기|민수기|신명기|여호수아|사사기|룻기|사무엘상|사무엘하|열왕기상|열왕기하|"
    r"역대상|역대하|에스라|느헤미야|에스더|욥기|시편|잠언|전도서|아가|이사야|예레미야|예레미야애가|"
    r"에스겔|다니엘|호세아|요엘|아모스|오바댜|요나|미가|나훔|하박국|스바냐|학개|스가랴|말라기|"
    r"마태복음|마가복음|누가복음|요한복음|사도행전|로마서|고린도전서|고린도후서|갈라디아서|에베소서|"
    r"빌립보서|골로새서|데살로니가전서|데살로니가후서|디모데전서|디모데후서|디도서|빌레몬서|히브리서|"
    r"야고보서|베드로전서|베드로후서|요한일서|요한이서|요한삼서|유다서|요한계시록|"
    r"창|출|레|민|신|수|삿|룻|삼상|삼하|왕상|왕하|대상|대하|스|느|에|욥|시|잠|전|아|사|렘|애|"
    r"겔|단|호|욜|암|옵|욘|미|나|합|습|학|슥|말|마|막|눅|요|행|롬|고전|고후|갈|엡|빌|골|살전|살후|"
    r"딤전|딤후|딛|몬|히|약|벧전|벧후|요일|요이|요삼|유|계)\s*\d+\s*[:장]\s*\d*(?:\s*[-~]\s*\d+)?(?:\s*절)?"
)

_STOPWORDS_KO = {
    "그리고", "하지만", "그러나", "따라서", "그러므로", "때문에", "위해서", "통해서", "대한", "있는", "없는",
    "하는", "되는", "같은", "이런", "저런", "우리", "자신", "모든", "어떤", "가장", "함께", "오늘", "바로",
    "이것", "그것", "여기", "거기", "매우", "정말", "항상", "다시", "먼저", "다음", "또한", "부분", "경우",
    "핵심", "요약", "저자", "의도", "내용", "모두", "사람", "자체", "부분", "정도", "방식", "때문", "사이",
    "안녕하세요", "반갑습니다", "감사합니다", "살펴보겠습니다", "보겠습니다", "알아보겠습니다", "정리합니다",
    "고릅니다", "고르고", "나눕니다", "풀어주세요", "있을까요", "무엇일까요", "어떻게", "어디서", "언제나",
    "떠오르", "되었는지", "이어진다고", "능력이나", "해보기", "보시죠", "합니다", "됩니다", "있습니다", "없습니다",
    "그리스도인", "이야기", "중요한", "필요한", "새로운", "다양한", "구체적", "실천적", "기본적", "원래의",
}

_NON_NOUN_END_RE = re.compile(
    r"(?:습니다|ㅂ니다|세요|까요|는지|도록|면서|하고|하며|해서|지만|인데|에도|에게|이나|다고|라고|처럼|보다|"
    r"까지|부터|에서|으로|라는|되는|하는|있는|없는|했던|해보기|겠습니다|봅니다|냅니다|줍니다|드립니다|"
    r"고르고|나눕니다|고릅니다|이라고|됩니다|합니다|있습니다|없습니다|입니다|하자고|되도록|되기도|하시고|"
    r"하신|받은|주는|오는|가는|보는|쓰는|읽는|듣는|맞는|크게|작게|쉽게|깊게|바르게|함께|다시|특히|먼저|"
    r"니다|세요|네요|군요|어요|아요|해요|돼요|면서|으나|거나|든지|마다|조차|마저|밖에|대로|만큼|"
    r"이냐|냐고|자고|으며|으면|려면|하기|되기|보기|쓰기|읽기|듣기|찾기|알기|살기|가기|오기|"
    r"하다|되다|이다|오다|가다|보다|주다|나다|르다|누다|꾸다|놓다|지다|한다|된다|온다|간다|"
    r"지면|지자|시면|하지|적인|로운|스러운)$"
)

_PARTICLE_END_RE = re.compile(
    r"(?:에서부터|으로부터|이라는|라는|에서는|에서도|에게는|에게도|으로서|로써|로서|으로|에서|에게|부터|까지|처럼|보다|이며|이고|이다|의한|대한|은|는|이|가|을|를|의|에|로|와|과|도|만)$"
)

_STRUCTURAL_BLOCK_LABELS = (
    "핵심 요약", "저자의 의도", "도입", "마무리", "결론", "서론", "본론", "개요", "질문", "적용", "실천", "비공개", "강사 메모",
)


def _clean_quote_line(raw: str) -> str:
    """Strip leading bullets/list markers and collapse whitespace for clean devotional/card quotes."""
    txt = str(raw or "").strip()
    txt = re.sub(r"^(?:[•·\-*▪▸■□●○※◆◇]\s*)+", "", txt)
    txt = re.sub(r"^\d+[.)]\s*", "", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt


def _detect_lecture_domain_theme(ctx: dict[str, Any]) -> str:
    blob = " ".join([
        ctx.get("plan_title", ""),
        ctx.get("plan_subtitle", ""),
        ctx.get("primary_doc_title", ""),
        " ".join(str(b.get("title") or "") for b in ctx.get("public_blocks", [])[:6]),
    ])
    if any(k in blob for k in ("헌법", "노회", "당회", "정관", "세칙", "직분", "치리", "제직회", "공동의회", "규정", "장로", "집사")):
        return "governance"
    if any(k in blob for k in ("사랑", "신부", "신랑", "계시록", "회개", "회복", "처음", "이겨야", "은혜", "화해")):
        return "love_renewal"
    if any(k in blob for k in ("제자", "훈련", "리더", "성숙", "섬김", "사명", "소그룹", "양육")):
        return "discipleship"
    return "general_bible"


def _is_valid_korean_concept_noun(word: str) -> bool:
    w = (word or "").strip()
    if not (2 <= len(w) <= 7):
        return False
    if w in _STOPWORDS_KO:
        return False
    if _NON_NOUN_END_RE.search(w):
        return False
    # Reject single-syllable-root + common verb suffixes leftover
    if w.endswith(("하여", "되어", "하길", "되길", "하며", "되며", "했던", "됐던", "보던", "가던", "오던", "같아", "않아", "싶어")):
        return False
    return True


def _pick_meaningful_qa_topic(heading: str, content: str, fallback_idx: int) -> str:
    h = _clean_quote_line(heading)
    is_generic = not h or any(lbl in h for lbl in _STRUCTURAL_BLOCK_LABELS)
    if not is_generic and len(h) >= 3:
        return h[:36]
    # Pull concrete noun phrase or quoted phrase from body
    cleaned = _clean_quote_line(content)
    qm = re.search(r"['\"‘“]([^'\"’”]{2,26})['\"’”]", cleaned)
    if qm:
        return qm.group(1).strip()
    nouns = []
    for tok in re.findall(r"[가-힣]{2,9}", cleaned):
        base = _PARTICLE_END_RE.sub("", tok)
        if _is_valid_korean_concept_noun(base) and base not in nouns:
            nouns.append(base)
        if len(nouns) >= 2:
            break
    if nouns:
        return " · ".join(nouns)
    first_sent = re.split(r"(?<=[.!?다요])\s+", cleaned)[0]
    return first_sent[:28].strip() or f"핵심 주제 {fallback_idx}"


def lecture_studio_scope(plan_id: str) -> str:
    return f"lecture:{plan_id}"


def _audience_label(preset: str) -> str:
    return {
        "discipleship": "제자훈련 · 소그룹",
        "sunday_school": "주일학교 · 다음세대",
        "youth": "청년부",
        "newcomers": "새가족반",
        "leaders": "직분자 · 리더십",
        "general": "전교인 · 일반",
        "congregation": "온 성도",
    }.get(str(preset or ""), str(preset or "수강생"))


def _resolve_options(artifact_type: str, options: dict[str, Any] | None) -> dict[str, Any]:
    preset = LECTURE_STUDIO_PRESETS.get(artifact_type) or LECTURE_STUDIO_PRESETS["lecture_workbook"]
    raw = options if isinstance(options, dict) else {}
    formats = preset["formats"]
    fmt_id = str(raw.get("format_id") or "").strip()
    chosen = next((f for f in formats if f["id"] == fmt_id), formats[0])
    tone = str(raw.get("tone") or preset["tones"][0]).strip()
    if tone not in preset["tones"]:
        tone = preset["tones"][0]
    length = str(raw.get("length") or "기본값").strip()
    if length not in ("간결", "기본값", "상세"):
        length = "기본값"
    return {
        "format_id": chosen["id"],
        "format_label": chosen["label"],
        "tone": tone,
        "length": length,
        "focus_prompt": str(raw.get("focus_prompt") or "").strip()[:400],
    }


# ── 2. 4-Source Grounded Corpus Gatherer ─────────────────────────────────────

def _normalize_plan_blocks(plan: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    raw_blocks = plan.get("blocks") or []
    all_blks = normalize_blocks(raw_blocks) if raw_blocks else normalize_blocks(convert_v1_segments_to_blocks(plan))
    public_blocks: list[dict[str, Any]] = []
    private_notes: list[dict[str, Any]] = []
    for b in all_blks:
        if b.get("type") == "private_note" or bool(b.get("private")):
            private_notes.append(b)
        else:
            public_blocks.append(b)
    return public_blocks, private_notes


def gather_lecture_studio_corpus(
    db: Database,
    lecture_store: LectureStore,
    plan: dict[str, Any],
    topic: str = "",
    include_private: bool = False,
) -> dict[str, Any]:
    """Assemble 4-source grounded context:
    1) Public lecture blocks (private_note strictly isolated!)
    2) User's source highlights (`lecture_source_highlights`)
    3) Bound book pages & retrieval chunks
    4) Plan visual assets & block images
    """
    plan_id = str(plan.get("id") or "")
    public_blocks, private_notes = _normalize_plan_blocks(plan)
    highlights: list[dict[str, Any]] = []
    try:
        raw_hls = lecture_store.list_source_highlights(plan_id)
        for h in raw_hls:
            item = dict(h)
            if str(item.get("note") or "").startswith("__pdf_rect__:"):
                continue
            item.setdefault("text", str(item.get("quote") or item.get("text") or "").strip())
            if item["text"]:
                highlights.append(item)
    except Exception:
        highlights = []

    bound_docs = list(plan.get("bound_docs") or [])
    doc_ids: list[str] = []
    doc_meta_map: dict[str, dict[str, Any]] = {}
    for bd in bound_docs:
        did = str(bd.get("doc_id") or "").strip()
        if did and did not in doc_ids:
            doc_ids.append(did)
            doc_meta_map[did] = {
                "id": did,
                "title": str(bd.get("title") or bd.get("doc_title") or "연결 교재"),
                "category": "연결 교재",
                "page_count": int(bd.get("page_count") or 0),
            }
    primary_doc_id = str(plan.get("doc_id") or "").strip()
    if primary_doc_id and primary_doc_id not in doc_ids:
        doc_ids.insert(0, primary_doc_id)
        doc_meta_map[primary_doc_id] = {
            "id": primary_doc_id,
            "title": str(plan.get("doc_title") or "주 교재"),
            "category": "주 교재",
            "page_count": int(plan.get("page_end") or 0),
        }

    # Build docs list enriched from DB when available
    docs: list[dict[str, Any]] = []
    for did in doc_ids:
        db_doc = db.get_document(did)
        if db_doc:
            docs.append({
                "id": did,
                "title": str(db_doc.get("title") or doc_meta_map[did]["title"]),
                "category": str(db_doc.get("category") or "교재"),
                "page_count": int(db_doc.get("page_count") or doc_meta_map[did]["page_count"] or 0),
            })
        else:
            docs.append(doc_meta_map[did])

    # Build unified chunks list (compatible with studio_generator helpers)
    chunks: list[dict[str, Any]] = []
    scripture_refs: list[str] = []
    seen_scripture: set[str] = set()

    def _collect_scripture(txt: str) -> None:
        for m in _SCRIPTURE_REF_RE.findall(txt or ""):
            mm = re.sub(r"\s+", " ", m).strip()
            if mm and mm not in seen_scripture:
                seen_scripture.add(mm)
                scripture_refs.append(mm)

    primary_doc_title = str(plan.get("doc_title") or (docs[0]["title"] if docs else plan.get("title") or "강의안"))

    # Priority 1: Lecture public blocks (NEVER private_note)
    for bi, b in enumerate(public_blocks, 1):
        btype = str(b.get("type") or "thesis")
        btitle = str(b.get("title") or BLOCK_TYPE_LABELS.get(btype, "핵심")).strip()
        bquote = str(b.get("quote") or "").strip()
        bbody = str(b.get("body") or "").strip()
        cites = b.get("citations") or []
        c0 = cites[0] if cites and isinstance(cites[0], dict) else {}
        cdoc_id = str(c0.get("doc_id") or primary_doc_id)
        cdoc_title = str(c0.get("book_title") or c0.get("doc_title") or primary_doc_title)
        cpage = int(c0.get("page") or c0.get("page_start") or plan.get("page_start") or 1)
        combined = "\n".join(x for x in (bquote, bbody) if x).strip() or btitle
        _collect_scripture(f"{btitle} {combined}")
        chunks.append({
            "doc_id": cdoc_id,
            "doc_title": cdoc_title,
            "category": BLOCK_TYPE_LABELS.get(btype, "강의 블록"),
            "heading": btitle,
            "section_path": f"{bi:02d}. {BLOCK_TYPE_LABELS.get(btype, btype)}",
            "page_start": cpage,
            "page_end": cpage,
            "content": combined,
            "source_kind": "block",
            "block_type": btype,
            "block_id": str(b.get("id") or f"blk_{bi}"),
            "minutes": int(b.get("minutes") or 5),
        })

    # Priority 2: User source highlights
    for hi, h in enumerate(highlights[:20], 1):
        htext = str(h.get("text") or "").strip()
        if not htext:
            continue
        _collect_scripture(htext)
        hdoc_id = str(h.get("doc_id") or primary_doc_id)
        hdoc_title = doc_meta_map.get(hdoc_id, {}).get("title") or primary_doc_title
        hpage = int(h.get("page_no") or 1)
        hnote = str(h.get("note") or "").strip()
        chunks.append({
            "doc_id": hdoc_id,
            "doc_title": hdoc_title,
            "category": "형광펜 하이라이트",
            "heading": hnote or f"중요 표시 구절 {hi}",
            "section_path": f"형광펜 p.{hpage}",
            "page_start": hpage,
            "page_end": hpage,
            "content": htext,
            "source_kind": "highlight",
        })

    # Priority 3: Bound book retrieval chunks if topic or small block count
    if doc_ids and (len(chunks) < 8 or topic.strip()):
        nb_id = str(plan.get("notebook_id") or "mokpo-sarang-church")
        q_str = topic.strip() or str(plan.get("title") or "핵심 내용")
        try:
            res = retrieve(db, nb_id, q_str, doc_ids=doc_ids, top_k=10)
            hits = getattr(res, "chunks", None) or []
            seen_keys = {(c["doc_id"], c["page_start"], c["content"][:40]) for c in chunks}
            for h in hits:
                key = (h.get("doc_id", ""), int(h.get("page_start") or 1), str(h.get("content") or "")[:40])
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                txt = str(h.get("content") or "").strip()
                if not txt:
                    continue
                _collect_scripture(txt)
                chunks.append({
                    "doc_id": str(h.get("doc_id") or primary_doc_id),
                    "doc_title": str(h.get("doc_title") or primary_doc_title),
                    "category": "교재 원문",
                    "heading": str(h.get("heading") or ""),
                    "section_path": str(h.get("section_path") or ""),
                    "page_start": int(h.get("page_start") or 1),
                    "page_end": int(h.get("page_end") or h.get("page_start") or 1),
                    "content": txt,
                    "source_kind": "book",
                })
        except Exception:
            pass

    visual_assets = list(plan.get("visual_assets") or [])
    block_images = [
        {
            "block_id": str(b.get("id") or ""),
            "title": str(b.get("image_caption") or b.get("title") or ""),
            "url": str(b.get("image_url") or ""),
            "asset_id": str(b.get("image_asset_id") or ""),
        }
        for b in public_blocks
        if b.get("image_url")
    ]

    return {
        "plan": plan,
        "plan_id": plan_id,
        "plan_title": str(plan.get("title") or "강의안"),
        "plan_subtitle": str(plan.get("subtitle") or ""),
        "audience_label": _audience_label(str(plan.get("audience_preset") or "discipleship")),
        "duration_minutes": int(plan.get("duration_minutes") or 50),
        "topic": (topic or "").strip(),
        "public_blocks": public_blocks,
        "private_notes": private_notes if include_private else [],
        "include_private": bool(include_private),
        "highlights": highlights,
        "docs": docs or [{"id": primary_doc_id, "title": primary_doc_title, "category": "강의안", "page_count": 1}],
        "chunks": chunks,
        "scripture_refs": scripture_refs[:10],
        "visual_assets": visual_assets,
        "block_images": block_images,
        "primary_doc_id": primary_doc_id,
        "primary_doc_title": primary_doc_title,
    }


def _extract_pure_nouns_kiwi(text: str) -> list[str]:
    """Extract pure Korean nouns (NNG/NNP) via Kiwi when available, skipping all verbs/adjectives."""
    try:
        from core.korean_nlp import get_kiwi
        kiwi = get_kiwi()
        if kiwi is not None:
            out: list[str] = []
            for tok in kiwi.tokenize(text or ""):
                if tok.tag in ("NNG", "NNP") and len(tok.form) >= 2:
                    out.append(tok.form)
            return out
    except Exception:
        pass
    return []


def _extract_cloze_target(sentence: str, used: set[str]) -> str | None:
    """Pick a meaningful pure Korean concept noun (2-7 chars), filtering out verbs/greetings/particles."""
    kiwi_nouns = _extract_pure_nouns_kiwi(sentence)
    kiwi_set = set(kiwi_nouns)
    candidates: list[tuple[int, str]] = []
    # Quoted / bold terms first (highest signal!), verified against Kiwi when available
    for m in re.findall(r"['\"‘“*]{1,2}([가-힣]{2,7})['\"’”*]{1,2}", sentence):
        base = _PARTICLE_END_RE.sub("", m.strip())
        if base not in used and _is_valid_korean_concept_noun(base):
            if not kiwi_set or base in kiwi_set:
                candidates.append((0, base))
    # Kiwi strict NNG/NNP nouns (zero verbs/adjectives!)
    for noun in kiwi_nouns:
        if noun not in used and _is_valid_korean_concept_noun(noun):
            candidates.append((1 if 3 <= len(noun) <= 5 else 2, noun))
    # Regex fallback only when Kiwi returns no nouns
    if not candidates and not kiwi_nouns:
        for tok in re.findall(r"[가-힣]{2,9}", sentence):
            base = _PARTICLE_END_RE.sub("", tok)
            if base not in used and _is_valid_korean_concept_noun(base):
                candidates.append((3 if 3 <= len(base) <= 5 else 4, base))
    if not candidates:
        return None
    candidates.sort(key=lambda pair: (pair[0], -len(pair[1])))
    return candidates[0][1]


def _pick_distractors(answers: list[str], extra_text: str) -> list[str]:
    pool: list[str] = []
    ans_set = set(answers)
    toks = _extract_pure_nouns_kiwi(extra_text) or [
        _PARTICLE_END_RE.sub("", t) for t in re.findall(r"[가-힣]{2,7}", extra_text)
    ]
    for tok in toks:
        base = tok.strip()
        if base not in ans_set and base not in pool and _is_valid_korean_concept_noun(base):
            pool.append(base)
        if len(pool) >= 4:
            break
    fallbacks = ["기복주의", "형식주의", "율법주의", "개인주의"]
    for fb in fallbacks:
        if len(pool) >= 2:
            break
        if fb not in ans_set and fb not in pool:
            pool.append(fb)
    return pool[:2]


# ── 3. Nine Specialized Offline-First Lecture Studio Builders ────────────────

