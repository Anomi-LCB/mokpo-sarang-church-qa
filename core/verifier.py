from __future__ import annotations

import re
from typing import Any

from core.keycite import build_claim_ledger
from core.retriever import RetrievalResult

_CITE_ARTICLE_RE = re.compile(r"제\s*(\d+)\s*조(?:\s*의\s*(\d+))?")
_CITE_PAGE_RE = re.compile(r"(?:p\.?|P\.?|쪽)\s*(\d{1,4})")

# Deterministic factual quantity extractor (ages, durations, quorums, percentages, KRW amounts)
_FACT_QTY_RE = re.compile(
    r"(만\s*\d+\s*세|\d+\s*세\s*(?:이상|이하|미만)|"
    r"\d+\s*분의\s*\d+|"
    r"\d+\s*(?:년|개월|주일|일간|일\s*이내|일\s*전)|"
    r"\d+(?:,\d{3})*\s*만?\s*원|"
    r"\d+\s*%)"
)

_KOR_FRACTION_ALIASES: dict[str, list[str]] = {
    "3분의2": ["2/3", "삼분의이", "3분의2"],
    "2분의1": ["1/2", "과반수", "이분의일", "2분의1"],
    "3분의1": ["1/3", "삼분의일", "3분의1"],
    "4분의3": ["3/4", "사분의삼", "4분의3"],
}


_CONFLICT_TOPIC_WORDS = (
    "장로", "집사", "권사", "목사", "전도사", "유급직원", "직원", "당회", "제직회", "공동의회",
    "선거", "임직", "정년", "은퇴", "임기", "휴직", "복직", "징계", "감사", "예산", "재정",
    "청원", "청빙", "추천", "소집", "결의", "의결", "정족수", "후보", "교사", "셀지기",
)

_CONSTRAINT_PATTERNS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    ("age", "연령", re.compile(r"(?:만\s*)?(\d{2})\s*세")),
    ("quorum", "정족수", re.compile(r"(\d+\s*분의\s*\d+|과반수)")),
    ("term", "임기·기간", re.compile(r"(\d{1,2})\s*년")),
    ("deadline", "기한", re.compile(r"(\d{1,3})\s*일(?:\s*(?:이내|전))?")),
)


def _rank_doc_tier(title: str, priority: int, hierarchy: list[dict[str, Any]] | None = None) -> tuple[int, str]:
    """Resolve effective authority priority and tier label dynamically from hierarchy_json + doc metadata."""
    t_norm = re.sub(r"\s+", "", (title or "").lower())
    best_p = int(priority or 50)
    tier_label = ""
    if hierarchy:
        for h in hierarchy:
            if not isinstance(h, dict):
                continue
            hk = re.sub(r"\s+", "", str(h.get("key") or h.get("title") or "").lower())
            if hk and hk in t_norm:
                hp = int(h.get("priority") or 0)
                if hp >= best_p:
                    best_p = hp
                    tier_label = str(h.get("label") or h.get("key") or "").strip()
    if not tier_label:
        if "헌법" in title and "해설" not in title:
            best_p = max(best_p, 100)
            tier_label = "상위 헌법"
        elif "정관" in title:
            best_p = max(best_p, 85)
            tier_label = "개교회 정관"
        elif "시행세칙" in title or "세칙" in title:
            best_p = max(best_p, 65)
            tier_label = "시행세칙"
        else:
            tier_label = "참고·일반 규정"
    return best_p, tier_label


def resolve_hierarchy_conflicts(
    retrieval: RetrievalResult,
    hierarchy: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Detect concrete cross-tier numeric/quorum/deadline conflicts across retrieved documents."""
    if not retrieval.chunks:
        return []
    extracted: list[dict[str, Any]] = []
    for ch in retrieval.chunks:
        title = str(ch.get("doc_title") or "")
        prio = int(ch.get("doc_priority") or ch.get("priority") or 50)
        eff_p, tier_label = _rank_doc_tier(title, prio, hierarchy)
        body = str(ch.get("parent_content") or ch.get("content") or "")
        if not body:
            continue
        topics = {tw for tw in _CONFLICT_TOPIC_WORDS if tw in body or tw in str(ch.get("heading") or "")}
        if not topics:
            continue
        for c_kind, c_label, pat in _CONSTRAINT_PATTERNS:
            for m in pat.finditer(body):
                raw_val = re.sub(r"\s+", "", m.group(0))
                norm_val = re.sub(r"\s+", "", m.group(1))
                # Skip calendar years
                if c_kind == "term" and re.match(r"^(19|20)\d{2}년$", raw_val):
                    continue
                extracted.append(
                    {
                        "doc_id": str(ch.get("doc_id") or ""),
                        "doc_title": title,
                        "page_start": int(ch.get("page_start") or 1),
                        "heading": str(ch.get("heading") or ""),
                        "priority": eff_p,
                        "tier_label": tier_label,
                        "kind": c_kind,
                        "kind_label": c_label,
                        "raw_value": raw_val,
                        "norm_value": norm_val,
                        "topics": topics,
                    }
                )

    conflicts: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str, str, str]] = set()
    for i in range(len(extracted)):
        a = extracted[i]
        for j in range(i + 1, len(extracted)):
            b = extracted[j]
            if a["doc_id"] == b["doc_id"] or a["kind"] != b["kind"]:
                continue
            if a["norm_value"] == b["norm_value"]:
                continue
            shared = sorted(a["topics"] & b["topics"])
            if not shared:
                continue
            high, low = (a, b) if a["priority"] >= b["priority"] else (b, a)
            if high["priority"] == low["priority"]:
                continue
            dedup_key = (high["doc_id"], low["doc_id"], high["kind"], f"{high['norm_value']}:{low['norm_value']}")
            if dedup_key in seen_pairs:
                continue
            seen_pairs.add(dedup_key)
            topic_str = ", ".join(shared[:2])
            conflicts.append(
                {
                    "topic": f"{topic_str} ({high['kind_label']})",
                    "kind": high["kind"],
                    "higher_doc": high["doc_title"],
                    "higher_doc_id": high["doc_id"],
                    "higher_page": high["page_start"],
                    "higher_tier": high["tier_label"],
                    "higher_value": high["raw_value"],
                    "lower_doc": low["doc_title"],
                    "lower_doc_id": low["doc_id"],
                    "lower_page": low["page_start"],
                    "lower_tier": low["tier_label"],
                    "lower_value": low["raw_value"],
                    "prevailing_rule": f"{high['doc_title']} p.{high['page_start']} ({high['raw_value']})",
                    "summary": (
                        f"{topic_str} {high['kind_label']} 기준 차이: "
                        f"[{high['doc_title']} p.{high['page_start']}] {high['raw_value']} "
                        f"vs [{low['doc_title']} p.{low['page_start']}] {low['raw_value']} "
                        f"→ 상위 [{high['tier_label']}] 기준 우선 적용"
                    ),
                }
            )
            if len(conflicts) >= 5:
                return conflicts
    return conflicts


def detect_hierarchy_notes(
    retrieval: RetrievalResult,
    hierarchy: list[dict[str, Any]] | None = None,
) -> list[str]:
    """
    Detect when retrieved evidence spans multiple authority tiers dynamically using
    notebook hierarchy_json + document priorities, surfacing concrete value conflicts first.
    """
    if not retrieval.chunks:
        return []
    docs_seen: dict[str, tuple[int, str]] = {}
    for ch in retrieval.chunks:
        t = str(ch.get("doc_title") or "")
        if not t or t in docs_seen:
            continue
        eff_p, label = _rank_doc_tier(t, int(ch.get("doc_priority") or ch.get("priority") or 50), hierarchy)
        docs_seen[t] = (eff_p, label)
    if len(docs_seen) < 2:
        return []

    conflicts = resolve_hierarchy_conflicts(retrieval, hierarchy)
    if conflicts:
        return [c["summary"] for c in conflicts[:3]]

    ranked = sorted(docs_seen.items(), key=lambda kv: (-kv[1][0], kv[0]))
    if ranked[0][1][0] - ranked[-1][1][0] >= 10:
        high_t, (_, high_lbl) = ranked[0]
        low_t, (_, low_lbl) = ranked[-1]
        return [
            f"상위 [{high_lbl}: {high_t}]과 하위 [{low_lbl}: {low_t}] 문서가 함께 검색되었습니다. "
            f"기준이 상충할 경우 [{high_t}] 조항을 우선 적용하여 안내하세요."
        ]
    return []


def _number_exists_in_corpus(raw_qty: str, corpus_nospace: str) -> bool:
    norm = re.sub(r"\s+", "", raw_qty)
    # 1. Explicit exact match with left digit boundary when starting with a digit
    if norm and norm[0].isdigit():
        if re.search(rf"(?<!\d){re.escape(norm)}", corpus_nospace):
            return True
    elif norm in corpus_nospace:
        return True

    # 2. Check fraction aliases (e.g., 3분의2 <-> 2/3)
    for k, aliases in _KOR_FRACTION_ALIASES.items():
        if norm == k and any(a in corpus_nospace for a in aliases):
            return True

    # 3. Korean magnitude units (만원 / 억원 / 천원): NEVER strip multiplier to match bare 원!
    m_mag = re.search(r"(\d+(?:,\d{3})*)(억|만|천)원", norm)
    if m_mag:
        base_num = int(m_mag.group(1).replace(",", ""))
        mult = {"천": 1_000, "만": 10_000, "억": 100_000_000}[m_mag.group(2)]
        raw_digits = m_mag.group(1).replace(",", "")
        unit_char = m_mag.group(2)
        if re.search(rf"(?<!\d){re.escape(raw_digits)}{unit_char}원", corpus_nospace):
            return True
        expanded = base_num * mult
        expanded_plain = f"{expanded}원"
        expanded_comma = f"{expanded:,}원"
        if re.search(rf"(?<!\d){re.escape(expanded_plain)}", corpus_nospace):
            return True
        if expanded_comma in corpus_nospace:
            return True
        return False

    # 4. Bare age prefix "만40세" -> "40세" (only strip leading 만 before 세)
    if norm.startswith("만") and norm.endswith("세"):
        stripped = norm[1:]
        if stripped and re.search(rf"(?<!\d){re.escape(stripped)}", corpus_nospace):
            return True

    # 5. Plain digits + unit with strict left digit boundary (blocks "3년" matching "13년")
    m_num = re.search(r"(\d+(?:,\d{3})*)", norm)
    if m_num:
        digits = m_num.group(1).replace(",", "")
        unit_m = re.search(r"(세|년|개월|일|원|%|분)", norm)
        if unit_m:
            u = unit_m.group(1)
            if re.search(rf"(?<!\d){re.escape(digits)}{re.escape(u)}", corpus_nospace):
                return True
            with_comma = f"{int(digits):,}{u}" if digits.isdigit() else ""
            if with_comma and re.search(rf"(?<!\d){re.escape(with_comma)}", corpus_nospace):
                return True
    return False


def verify_citations(
    answer: str,
    retrieval: RetrievalResult,
    page_bboxes: dict[tuple[str, int], list[dict[str, Any]]] | None = None,
    page_offsets: dict[str, int] | None = None,
) -> dict[str, Any]:
    """
    Deterministically verify:
    1) Cited article numbers (제N조)
    2) Strict cited page numbers (physical pages & printed page via page_offset, no ±1 fuzz)
    3) Concrete factual quantities (age, term, quorum, days, money, %) against retrieved RAG chunks
    4) Per-document attribution (both bracketed and unbracketed) & negation polarity consistency
    5) Claim-to-Span Ledger with optional scanned OCR/PDF bounding boxes
    6) Legal hierarchy overlap notices (헌법 ↔ 정관 ↔ 시행세칙)
    """
    if not answer or not retrieval.has_evidence or not retrieval.chunks:
        return {
            "status": "no_evidence",
            "verified_count": 0,
            "unverified_refs": [],
            "checked_refs": [],
            "unverified_numbers": [],
            "hierarchy_notes": [],
            "polarity_conflicts": [],
            "claim_ledger": [],
            "summary": "근거 미발견 차단 응답",
        }

    offsets = dict(page_offsets or {})
    # Build ground-truth corpus globally AND per document title (for cross-doc attribution verification)
    corpus_parts: list[str] = []
    doc_corpus_nospace: dict[str, str] = {}
    doc_valid_pages: dict[str, set[int]] = {}
    doc_aliases: list[tuple[str, str]] = []  # (alias_nospace, canonical_title_nospace)

    for c in retrieval.chunks:
        dtitle = str(c["doc_title"] or "")
        did = str(c.get("doc_id") or "")
        if did and did not in offsets and c.get("page_offset") is not None:
            offsets[did] = int(c.get("page_offset") or 0)
        p_off = int(offsets.get(did, 0) or 0)
        dkey = re.sub(r"\s+", "", dtitle).lower()
        piece = (
            f"{dtitle} {c.get('section_path', '')} {c.get('heading', '')} "
            f"{c.get('parent_content') or ''} {c['content']}"
        )
        corpus_parts.append(piece)
        doc_corpus_nospace[dkey] = doc_corpus_nospace.get(dkey, "") + re.sub(r"\s+", "", piece)
        pset = doc_valid_pages.setdefault(dkey, set())
        for p in range(int(c["page_start"]), int(c["page_end"]) + 1):
            pset.add(p)
            if p_off != 0:
                printed_p = p - p_off
                if printed_p >= 1:
                    pset.add(printed_p)

    for dkey in doc_corpus_nospace:
        doc_aliases.append((dkey, dkey))
        for kw in ("총회헌법해설서", "헌법해설서", "총회헌법", "시행세칙", "취업규칙", "위임전결규정", "정관", "헌법"):
            if kw in dkey:
                doc_aliases.append((kw, dkey))
    # Sort longest alias first so "헌법해설서" matches before "헌법"
    doc_aliases.sort(key=lambda x: -len(x[0]))

    corpus_text = "\n".join(corpus_parts)
    corpus_nospace = re.sub(r"\s+", "", corpus_text)

    valid_pages: set[int] = set()
    for c in retrieval.chunks:
        did = str(c.get("doc_id") or "")
        p_off = int(offsets.get(did, 0) or 0)
        for p in range(int(c["page_start"]), int(c["page_end"]) + 1):
            valid_pages.add(p)
            if p_off != 0:
                printed_p = p - p_off
                if printed_p >= 1:
                    valid_pages.add(printed_p)
    for f in retrieval.forms:
        did = str(f.get("doc_id") or "")
        p_off = int(offsets.get(did, 0) or 0)
        for p in range(int(f["page_start"]), int(f["page_end"]) + 1):
            valid_pages.add(p)
            if p_off != 0 and (p - p_off) >= 1:
                valid_pages.add(p - p_off)

    # For advisory mode, focus strict checks on grounded sections rather than speculative draft clauses
    check_text = answer
    m_draft = re.search(r"###\s*3\.\s*규정\s*개정|###\s*3\.\s*개정", answer)
    if m_draft:
        before_draft = answer[: m_draft.start()]
        m_refs = re.search(r"###\s*참고\s*출처[\s\S]*$", answer)
        check_text = before_draft + ("\n" + m_refs.group(0) if m_refs else "")

    checked_refs: list[str] = []
    verified_refs: list[str] = []
    unverified_refs: list[str] = []

    # 1. Verify cited articles (제N조)
    seen_art: set[str] = set()
    for m in _CITE_ARTICLE_RE.finditer(check_text):
        art_label = f"제{m.group(1)}조" + (f"의{m.group(2)}" if m.group(2) else "")
        if art_label in seen_art:
            continue
        seen_art.add(art_label)
        checked_refs.append(art_label)
        if art_label in corpus_nospace:
            verified_refs.append(art_label)
        else:
            unverified_refs.append(art_label)

    # 2. Verify cited page numbers (p.N) — strict physical/printed page match
    seen_pg: set[int] = set()
    for m in _CITE_PAGE_RE.finditer(check_text):
        pno = int(m.group(1))
        if pno in seen_pg or pno == 0:
            continue
        seen_pg.add(pno)
        label = f"p.{pno}"
        checked_refs.append(label)
        if pno in valid_pages or f"-{pno}-" in corpus_nospace or f"•{pno}" in corpus_nospace:
            verified_refs.append(label)
        else:
            unverified_refs.append(label)

    # 2b. Verify paired cross-document attributions BOTH bracketed ([정관 제5조]) AND unbracketed (정관 제5조)
    _paired_bracket_re = re.compile(r"\[([^\[\]]{2,40}?)\s+(제\s*\d+\s*조(?:\s*의\s*\d+)?|(?:p\.?|쪽)\s*\d{1,3})\]")
    _paired_prose_re = re.compile(
        r"(총회\s*헌법\s*해설서|헌법\s*해설서|총회\s*헌법|시행\s*세칙|취업\s*규칙|위임\s*전결\s*규정|정관|헌법)"
        r"\s*(제\s*\d+\s*조(?:\s*의\s*\d+)?|(?:p\.?|쪽)\s*\d{1,3})"
    )
    seen_pair_labels: set[str] = set()
    for pat in (_paired_bracket_re, _paired_prose_re):
        for pm in pat.finditer(check_text):
            cited_doc_raw = pm.group(1).strip()
            cited_doc_ns = re.sub(r"\s+", "", cited_doc_raw).lower()
            cited_ref_raw = re.sub(r"\s+", "", pm.group(2))
            matched_dkey = ""
            for alias, canon in doc_aliases:
                if alias in cited_doc_ns or (len(cited_doc_ns) >= 2 and cited_doc_ns in canon):
                    matched_dkey = canon
                    break
            if not matched_dkey:
                continue
            pair_label = f"{cited_doc_raw} {cited_ref_raw}"
            if pair_label in seen_pair_labels or pair_label in unverified_refs:
                continue
            seen_pair_labels.add(pair_label)
            if cited_ref_raw.startswith("제"):
                if cited_ref_raw not in doc_corpus_nospace.get(matched_dkey, ""):
                    unverified_refs.append(pair_label)
            else:
                pm_num = re.search(r"(\d+)", cited_ref_raw)
                if pm_num:
                    pg_n = int(pm_num.group(1))
                    d_corp = doc_corpus_nospace.get(matched_dkey, "")
                    if pg_n not in doc_valid_pages.get(matched_dkey, set()) and f"-{pg_n}-" not in d_corp:
                        unverified_refs.append(pair_label)

    # 3. Verify concrete factual quantities PER CLAIM (blocks cross-doc Franken-numbers!)
    verified_numbers: list[str] = []
    unverified_numbers: list[str] = []
    seen_qty: set[str] = set()
    claim_chunks = [
        {
            "doc_id": ch.get("doc_id"),
            "doc_title": str(ch.get("doc_title") or ""),
            "nospace": re.sub(r"\s+", "", str(ch.get("parent_content") or ch.get("content") or "")),
            "tokens": set(re.findall(r"[가-힣]{2,}", f"{ch.get('heading', '')} {ch.get('parent_content') or ch.get('content') or ''}")),
        }
        for ch in retrieval.chunks
    ]
    for sent in re.split(r"(?<=[.?!다요])\s+|\n+", check_text):
        sent_s = sent.strip()
        if not sent_s:
            continue
        sent_toks = set(re.findall(r"[가-힣]{2,}", sent_s)) - {"기준", "규정", "경우", "내용", "문서", "조항", "이상", "이하", "이내"}
        # Identify chunk(s) most relevant to this specific claim sentence
        scored_sc = sorted(
            (
                (len(sent_toks & cc["tokens"]) + (3 if cc["doc_title"] and cc["doc_title"][:4] in sent_s else 0), cc["nospace"])
                for cc in claim_chunks
            ),
            key=lambda x: -x[0],
        )
        # If the sentence clearly targets specific chunk(s), scope verification strictly to them
        if scored_sc and scored_sc[0][0] >= 2:
            top_score = scored_sc[0][0]
            scoped_ns = " ".join(ns for sc, ns in scored_sc[:3] if sc >= max(2, top_score - 1))
        else:
            scoped_ns = corpus_nospace

        for m in _FACT_QTY_RE.finditer(sent_s):
            q_raw = re.sub(r"\s+", " ", m.group(1)).strip()
            if q_raw in seen_qty:
                continue
            if re.match(r"^(19|20)\d{2}\s*년$", q_raw):
                continue
            seen_qty.add(q_raw)
            if _number_exists_in_corpus(q_raw, scoped_ns):
                verified_numbers.append(q_raw)
            else:
                unverified_numbers.append(q_raw)

    # 4. Build Claim-to-Span Ledger & check negation polarity + hierarchy conflicts
    claim_ledger = build_claim_ledger(
        check_text,
        retrieval,
        page_bboxes or {},
        page_offsets=offsets,
    )
    polarity_conflicts = [c["claim"] for c in claim_ledger if not c.get("polarity_ok", True)]
    hierarchy_conflicts = resolve_hierarchy_conflicts(retrieval)
    hierarchy_notes = detect_hierarchy_notes(retrieval)

    if not checked_refs and not verified_numbers:
        doc_mentioned = any(c["doc_title"][:6] in answer for c in retrieval.chunks)
        if polarity_conflicts:
            status = "unverified"
        elif unverified_numbers:
            status = "partial"
        else:
            status = "verified" if doc_mentioned else "partial"
        return {
            "status": status,
            "verified_count": 1 if doc_mentioned else 0,
            "unverified_refs": unverified_refs[:8],
            "checked_refs": [],
            "unverified_numbers": unverified_numbers[:6],
            "hierarchy_notes": hierarchy_notes,
            "hierarchy_conflicts": hierarchy_conflicts,
            "polarity_conflicts": polarity_conflicts[:4],
            "claim_ledger": claim_ledger,
            "summary": (
                f"부정·허용 극성 불일치 {len(polarity_conflicts)}건 감지 — 원문 확인 필요"
                if polarity_conflicts
                else (
                    f"원문 근거 기반 검증 완료 (미확인 수치 {len(unverified_numbers)}건)"
                    if unverified_numbers
                    else ("원문 근거 기반 검증 완료" if doc_mentioned else "세부 조항·쪽수 표기 확인 권장")
                )
            ),
        }

    total_verified = len(verified_refs) + len(verified_numbers)
    total_unverified = len(unverified_refs) + len(unverified_numbers) + len(polarity_conflicts)

    if total_unverified == 0:
        status = "verified"
        num_suffix = f" · 수치 {len(verified_numbers)}건 일치" if verified_numbers else ""
        summary = f"인용 조항·쪽수 {len(verified_refs)}건 원문 대조 완료{num_suffix}"
    elif total_verified > total_unverified and not polarity_conflicts:
        status = "partial"
        summary = f"{total_verified}건 일치 · {total_unverified}건 원문 재확인 권장"
    elif total_verified >= total_unverified and len(polarity_conflicts) == 1:
        status = "partial"
        summary = f"{total_verified}건 일치 · 극성/인용 {total_unverified}건 원문 재확인 권장"
    else:
        status = "unverified"
        summary = f"미확인 인용·수치·극성 오류 {total_unverified}건 감지 — 하단 원문 확인 필요"

    return {
        "status": status,
        "verified_count": total_verified,
        "unverified_refs": unverified_refs[:8],
        "checked_refs": checked_refs[:12],
        "unverified_numbers": unverified_numbers[:6],
        "hierarchy_notes": hierarchy_notes,
        "hierarchy_conflicts": hierarchy_conflicts,
        "polarity_conflicts": polarity_conflicts[:4],
        "claim_ledger": claim_ledger,
        "summary": summary,
    }


def build_double_verify_prompt(query: str, draft_answer: str, retrieval: RetrievalResult) -> str:
    """Build a concise 2nd-pass verification prompt so the CLI/API audits every number/clause against raw RAG chunks."""
    evidence_blocks: list[str] = []
    for idx, ch in enumerate(retrieval.chunks, start=1):
        loc = f"p.{ch['page_start']}" if ch["page_start"] == ch["page_end"] else f"p.{ch['page_start']}~{ch['page_end']}"
        body = ch.get("parent_content") or ch["content"]
        evidence_blocks.append(f"[원본 {idx}] {ch['doc_title']} ({ch.get('heading', '')}, {loc})\n{body}")

    h_notes = detect_hierarchy_notes(retrieval)
    h_block = ("\n[법규 위계 유의]\n- " + "\n- ".join(h_notes) + "\n") if h_notes else ""

    return f"""당신은 교회 법규 원문 감수 전문가입니다.
아래 [초안 답변]의 모든 조항 번호, 숫자(나이·임기·정족수·일수·금액), 쪽수, 단서 예외 조항을 [원본 근거 자료]와 1:1로 엄격히 대조하세요.
{h_block}
[감수 규칙]
1. [원본 근거 자료]에 없는 숫자·조항·조건이 초안에 섞여 있다면 즉시 삭제하거나 "제공된 자료에서 확인되지 않습니다"로 수정하세요.
2. 조항 번호나 쪽수가 원본과 다르면 원본 기준으로 정확히 교정하세요.
3. 초안이 '적용·개정 제안' 모드여서 '개정 초안/제안' 섹션이 있다면, 그 제안이 원본 조항과 혼동되지 않도록 명확히 구분되어 있는지 확인하세요.
4. AI 상투어("알아보겠습니다", "결론적으로", "중요한 역할을 합니다", "도움이 되셨기를 바랍니다")와 장식용 이모지를 모두 제거하고, 간결·명확한 전문가 문체로 다듬으세요.
5. 메타 해설("검수 결과...")을 붙이지 말고, 최종 교정된 완성 답변 본문만 깔끔하게 출력하세요.

[사용자 질문]
{query}

[원본 근거 자료]
{"\n\n---\n\n".join(evidence_blocks)}

[초안 답변]
{draft_answer}
"""
