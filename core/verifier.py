from __future__ import annotations

import re
from typing import Any

from core.keycite import build_claim_ledger
from core.retriever import RetrievalResult

_CITE_ARTICLE_RE = re.compile(r"제\s*(\d+)\s*조(?:\s*의\s*(\d+))?")
_CITE_PAGE_RE = re.compile(r"(?:p\.?|P\.?|쪽)\s*(\d{1,3})")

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


def detect_hierarchy_notes(retrieval: RetrievalResult) -> list[str]:
    """
    Detect when retrieved evidence spans multiple church-law authority tiers
    (총회헌법 > 목포사랑의교회 정관 > 2025년 사랑의교회 시행세칙 > 총회헌법해설서)
    so both the AI prompt and UI clearly preserve hierarchy precedence.
    """
    if not retrieval.chunks:
        return []
    titles = list(dict.fromkeys(c.get("doc_title", "") for c in retrieval.chunks))
    if len(titles) < 2:
        return []

    has_const = any("헌법" in t and "해설" not in t for t in titles)
    has_bylaw = any("정관" in t for t in titles)
    has_rule = any("시행세칙" in t for t in titles)

    notes: list[str] = []
    if has_bylaw and has_rule:
        bylaw_title = next((t for t in titles if "정관" in t), "개교회 정관")
        notes.append(
            f"개교회 최고 자치법규인 [{bylaw_title}]과 세부 규정인 [시행세칙]이 함께 검색되었습니다. "
            "두 규정의 기준(임기·정족수·절차)이 다를 경우 정관 규정이 최우선 적용됩니다."
        )
    if has_const and (has_bylaw or has_rule):
        notes.append(
            "교단 최상위 [대한예수교장로회 총회헌법]과 개교회 규정이 함께 검색되었습니다. "
            "교단 헌법 원칙과 개교회 위임·세부 규정의 위계 차이를 구분하여 안내하세요."
        )
    return notes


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

    # 3. Verify concrete factual quantities (ages, durations, quorums, money, %)
    verified_numbers: list[str] = []
    unverified_numbers: list[str] = []
    seen_qty: set[str] = set()
    for m in _FACT_QTY_RE.finditer(check_text):
        q_raw = re.sub(r"\s+", " ", m.group(1)).strip()
        if q_raw in seen_qty:
            continue
        # Skip document year numbers like "2025년", "2000년", "2012년"
        if re.match(r"^(19|20)\d{2}\s*년$", q_raw):
            continue
        seen_qty.add(q_raw)
        if _number_exists_in_corpus(q_raw, corpus_nospace):
            verified_numbers.append(q_raw)
        else:
            unverified_numbers.append(q_raw)

    # 4. Build Claim-to-Span Ledger & check negation polarity
    claim_ledger = build_claim_ledger(
        check_text,
        retrieval,
        page_bboxes or {},
        page_offsets=offsets,
    )
    polarity_conflicts = [c["claim"] for c in claim_ledger if not c.get("polarity_ok", True)]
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
