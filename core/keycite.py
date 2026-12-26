"""Church KeyCite legal authority/currency analyzer & Claim-to-Span Bbox Ledger."""
from __future__ import annotations

import re
from datetime import date
from typing import Any

from core.database import Database
from core.korean_nlp import tokenize_korean_morphemes

_PRINTED_PAGE_RE = re.compile(r"(?:^|\n)\s*(?:-\s*(\d{1,4})\s*-|•\s*(\d{1,4}))\s*(?:\n|$)")
_NEG_CUE_RE = re.compile(
    r"(할\s*수\s*없|없다|없으며|없음|아니다|아니하며|아니한다|금지|불가|불허|제외|면제|무효|해선\s*안|해서는\s*안|못한다|못함|불가능|않는다|않음)"
)
_POS_CUE_RE = re.compile(
    r"(할\s*수\s*있|가능하(?!지\s*않)|가능함|허용(?!되지\s*않)|허가(?!되지\s*않)|포함|유효|하여야\s*한다|해야\s*한다|인정한다)"
)
_FACT_QTY_RE = re.compile(
    r"(만\s*\d+\s*세|\d+\s*세\s*(?:이상|이하|미만)|\d+\s*분의\s*\d+|\d+\s*(?:년|개월|주일|일간|일\s*이내|일\s*전)|\d+(?:,\d{3})*\s*만?\s*원|\d+\s*%)"
)
_CITE_REF_RE = re.compile(r"제\s*(\d+)\s*조(?:\s*의\s*(\d+))?")
_CITE_PAGE_RE = re.compile(r"(?:p\.?|P\.?|쪽)\s*(\d{1,4})")


def _resolve_tier(
    doc_title: str,
    doc_category: str,
    doc_priority: int,
    hierarchy: list[dict[str, Any]],
) -> tuple[str, int]:
    """Resolve authoritative hierarchy tier label and priority from notebook hierarchy_json."""
    best_label = doc_category or "일반 자료"
    best_prio = int(doc_priority or 50)
    t_norm = re.sub(r"\s+", "", doc_title or "").lower()
    for item in hierarchy or []:
        key = re.sub(r"\s+", "", str(item.get("key") or "")).lower()
        lbl = str(item.get("label") or item.get("category") or "").strip()
        prio = int(item.get("priority") or 0)
        if key and key in t_norm:
            if "해설" in t_norm and key == "헌법":
                continue
            return (str(item.get("category") or lbl or best_label), max(best_prio, prio))
    return best_label, best_prio


def _today_iso() -> str:
    return date.today().isoformat()


def enrich_citations_with_keycite(
    db: Database,
    notebook_id: str,
    chunks: list[dict[str, Any]],
) -> dict[int, dict[str, Any]]:
    """Compute KeyCite legal status, hierarchy tier, supersession, and proviso notes per retrieved chunk."""
    if not chunks:
        return {}

    nb = db.get_notebook(notebook_id) if notebook_id else None
    hierarchy = (nb.get("hierarchy") if nb else None) or []

    doc_ids = list({str(c.get("doc_id") or "") for c in chunks if c.get("doc_id")})
    doc_meta_map: dict[str, dict[str, Any]] = {}
    if doc_ids:
        ph = ",".join("?" for _ in doc_ids)
        with db.connect() as conn:
            for r in conn.execute(
                f"""
                SELECT id, title, category, priority, effective_from, effective_to,
                       superseded_by, next_review_at, page_offset
                FROM documents WHERE id IN ({ph})
                """,
                doc_ids,
            ).fetchall():
                doc_meta_map[str(r["id"])] = dict(r)

    chunk_ids = [int(c["id"]) for c in chunks if c.get("id") is not None]
    refs_by_chunk: dict[int, list[dict[str, Any]]] = {}
    if chunk_ids:
        for ref in db.get_chunk_refs_for_sources(chunk_ids):
            refs_by_chunk.setdefault(int(ref["source_chunk_id"]), []).append(ref)

    # Also detect proviso chunks sharing the same (doc_id, parent_key)
    parent_provisos: dict[tuple[str, str], list[str]] = {}
    parent_pairs = [
        (str(c["doc_id"]), str(c.get("parent_key") or ""))
        for c in chunks
        if c.get("doc_id") and c.get("parent_key")
    ]
    if parent_pairs:
        with db.connect() as conn:
            for did, pkey in set(parent_pairs):
                p_rows = conn.execute(
                    "SELECT heading, content FROM chunks WHERE doc_id = ? AND parent_key = ? AND chunk_type = 'proviso'",
                    (did, pkey),
                ).fetchall()
                for pr in p_rows:
                    snippet = re.sub(r"\s+", " ", str(pr["content"] or "")).strip()[:120]
                    if snippet:
                        parent_provisos.setdefault((did, pkey), []).append(snippet)

    # Determine highest tier across co-retrieved chunks for hierarchy_override detection
    tier_info_by_cid: dict[int, tuple[str, int]] = {}
    max_tier_prio = 0
    for c in chunks:
        cid = int(c.get("id") or 0)
        did = str(c.get("doc_id") or "")
        dm = doc_meta_map.get(did, {})
        d_title = str(dm.get("title") or c.get("doc_title") or "")
        d_cat = str(dm.get("category") or c.get("doc_category") or "")
        d_prio = int(dm.get("priority") or c.get("doc_priority") or 50)
        tlbl, tprio = _resolve_tier(d_title, d_cat, d_prio, hierarchy)
        tier_info_by_cid[cid] = (tlbl, tprio)
        if tprio > max_tier_prio:
            max_tier_prio = tprio

    today_str = _today_iso()
    out: dict[int, dict[str, Any]] = {}
    for c in chunks:
        cid = int(c.get("id") or 0)
        did = str(c.get("doc_id") or "")
        dm = doc_meta_map.get(did, {})
        tlbl, tprio = tier_info_by_cid.get(cid, (str(c.get("doc_category") or "일반 자료"), int(c.get("doc_priority") or 50)))

        superseded_by = str(dm.get("superseded_by") or "").strip()
        eff_from = str(dm.get("effective_from") or "").strip()
        eff_to = str(dm.get("effective_to") or "").strip()
        next_review = str(dm.get("next_review_at") or "").strip()

        proviso_refs: list[str] = []
        addendum_notes: list[str] = []

        body_text = f"{c.get('content') or ''}\n{c.get('parent_content') or ''}"
        if c.get("chunk_type") == "proviso" or "다만," in body_text or "다만 " in body_text:
            m_prov = re.search(r"다만[, ]+([^\n]{6,120})", body_text)
            if m_prov:
                proviso_refs.append(f"단서: {m_prov.group(1).strip()}")
        for p_snip in parent_provisos.get((did, str(c.get("parent_key") or "")), []):
            if p_snip not in proviso_refs:
                proviso_refs.append(f"단서조항: {p_snip}")

        for ref in refs_by_chunk.get(cid, []):
            rtype = str(ref.get("ref_type") or "article")
            rtarget = str(ref.get("ref_target") or "")
            hint = str(ref.get("target_doc_hint") or "")
            label = f"{hint} {rtarget}".strip() if hint else rtarget
            if int(ref.get("is_proviso") or 0) == 1 or rtype == "proviso":
                if label and label not in proviso_refs:
                    proviso_refs.append(label)
            elif rtype in ("addendum", "appendix", "resolution") and label:
                addendum_notes.append(f"연계 {rtype}: {label}")

        if eff_from:
            addendum_notes.append(f"시행일: {eff_from}")
        if eff_to:
            addendum_notes.append(f"만료일: {eff_to}")

        is_expired = bool(eff_to and eff_to < today_str)
        is_superseded = bool(superseded_by) or is_expired
        is_review_overdue = bool(next_review and next_review < today_str)
        has_higher_peer = len(doc_ids) >= 2 and tprio < max_tier_prio

        if is_review_overdue:
            addendum_notes.append(f"정기 검토 기한 경과 ({next_review})")

        if is_superseded:
            status = "superseded"
            if superseded_by:
                addendum_notes.append(f"대체 문서: {superseded_by}")
        elif proviso_refs:
            status = "has_proviso"
            if has_higher_peer:
                addendum_notes.append("상위 위계 문서와 병행 검색됨 — 상위 법규 우선 확인")
        elif has_higher_peer:
            status = "hierarchy_override"
            addendum_notes.append("상위 위계 규정(헌법/정관)이 함께 검색되어 우선 적용 검토 필요")
        elif is_review_overdue:
            status = "review_overdue"
        else:
            status = "valid"

        out[cid] = {
            "status": status,
            "tier_label": tlbl,
            "tier_priority": tprio,
            "superseded_by_doc_id": superseded_by or None,
            "proviso_refs": proviso_refs[:6],
            "addendum_notes": addendum_notes[:6],
        }
    return out


def _extract_printed_page(text: str, physical_page: int, page_offset: int = 0) -> str:
    m = _PRINTED_PAGE_RE.search(text or "")
    if m:
        return str(m.group(1) or m.group(2))
    if page_offset:
        return str(max(1, physical_page - page_offset))
    return str(physical_page)


def _split_claims(answer_text: str) -> list[str]:
    if not answer_text:
        return []
    # Stop before reference listing section
    ref_m = re.search(r"(?:^|\n)###\s*참고\s*출처", answer_text)
    body = answer_text[: ref_m.start()] if ref_m else answer_text
    claims: list[str] = []
    for line in body.splitlines():
        ln = line.strip()
        if not ln or ln.startswith("#") or ln.startswith("---") or ln.startswith(">"):
            continue
        ln = re.sub(r"^(?:[-*•]\s+|\d+[.)]\s+)", "", ln).strip()
        if len(ln) < 8:
            continue
        for sent in re.split(r"(?<=[.!?다요])\s+", ln):
            s = sent.strip()
            if len(s) >= 8:
                claims.append(s)
    return claims[:24]


def _best_quote_span(claim: str, chunk_text: str) -> str:
    if not chunk_text:
        return ""
    claim_toks = {t for t in tokenize_korean_morphemes(claim) if len(t) >= 2}
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in chunk_text.splitlines() if ln.strip()]
    if not lines:
        return chunk_text[:160].strip()
    best_line = lines[0]
    best_score = -1.0
    for ln in lines:
        ln_ns = re.sub(r"\s+", "", ln).lower()
        hits = sum(1 for t in claim_toks if t in ln_ns)
        if hits > best_score:
            best_score = float(hits)
            best_line = ln
    return best_line[:180]


def _match_bbox_for_quote(
    quote_span: str,
    claim: str,
    bbox_items: list[dict[str, Any]],
) -> list[float] | None:
    if not bbox_items:
        return None
    target_toks = [t for t in tokenize_korean_morphemes(quote_span or claim) if len(t) >= 2]
    q_ns = re.sub(r"\s+", "", (quote_span or "").lower())
    best_bbox: list[float] | None = None
    best_score = 0.0
    for item in bbox_items:
        txt = str(item.get("text") or "")
        bb = item.get("bbox")
        if not txt or not isinstance(bb, (list, tuple)) or len(bb) < 4:
            continue
        t_ns = re.sub(r"\s+", "", txt).lower()
        score = 0.0
        if len(t_ns) >= 6 and (t_ns in q_ns or q_ns[:12] in t_ns):
            score += 5.0
        score += sum(1.0 for tok in target_toks if tok in t_ns)
        if score > best_score:
            best_score = score
            best_bbox = [float(bb[0]), float(bb[1]), float(bb[2]), float(bb[3])]
    return best_bbox if best_score >= 1.0 else None


def _polarity_consistent(claim: str, source_span: str) -> bool:
    if not claim or not source_span:
        return True
    c_neg = bool(_NEG_CUE_RE.search(claim))
    c_pos = bool(_POS_CUE_RE.search(claim))
    s_neg = bool(_NEG_CUE_RE.search(source_span))
    s_pos = bool(_POS_CUE_RE.search(source_span))
    # Flag clear polarity inversion on the matched clause
    if (c_neg and not c_pos) and (s_pos and not s_neg):
        return False
    if (c_pos and not c_neg) and (s_neg and not s_pos):
        return False
    return True


def build_claim_ledger(
    answer_text: str,
    retrieval: Any,
    page_bboxes: dict[tuple[str, int], list[dict[str, Any]]],
    page_offsets: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """Build a deterministic Claim-to-Span Ledger linking every answer claim to source chunk, page, quote span & bbox."""
    chunks = getattr(retrieval, "chunks", None) or []
    if not answer_text or not chunks:
        return []

    offsets = page_offsets or {}
    claims = _split_claims(answer_text)
    ledger: list[dict[str, Any]] = []

    for claim in claims:
        claim_toks = [t for t in tokenize_korean_morphemes(claim) if len(t) >= 2]
        claim_arts = {
            f"제{m.group(1)}조" + (f"의{m.group(2)}" if m.group(2) else "")
            for m in _CITE_REF_RE.finditer(claim)
        }
        claim_pages = {int(m.group(1)) for m in _CITE_PAGE_RE.finditer(claim)}

        best_chunk = chunks[0]
        best_score = -1.0
        for ch in chunks:
            blob = f"{ch.get('doc_title', '')} {ch.get('heading', '')} {ch.get('parent_content') or ''} {ch.get('content') or ''}"
            blob_ns = re.sub(r"\s+", "", blob).lower()
            sc = float(sum(1 for t in claim_toks if t in blob_ns))
            for art in claim_arts:
                if art in blob_ns:
                    sc += 4.0
            for pno in claim_pages:
                if int(ch["page_start"]) <= pno <= int(ch["page_end"]):
                    sc += 2.5
            if sc > best_score:
                best_score = sc
                best_chunk = ch

        doc_id = str(best_chunk.get("doc_id") or "")
        chunk_id = int(best_chunk.get("id") or 0)
        p_start = int(best_chunk.get("page_start") or 1)
        p_end = int(best_chunk.get("page_end") or p_start)
        chosen_page = next((p for p in claim_pages if p_start <= p <= p_end), p_start)

        src_text = str(best_chunk.get("parent_content") or best_chunk.get("content") or "")
        quote_span = _best_quote_span(claim, src_text)
        printed_page = _extract_printed_page(src_text, chosen_page, offsets.get(doc_id, 0))

        bbox = _match_bbox_for_quote(quote_span, claim, page_bboxes.get((doc_id, chosen_page), []))
        if bbox is None and chosen_page != p_start:
            bbox = _match_bbox_for_quote(quote_span, claim, page_bboxes.get((doc_id, p_start), []))

        # Entailment check: concrete numbers & articles in claim exist in matched source (or corpus)
        src_ns = re.sub(r"\s+", "", src_text).lower()
        entailed = best_score >= 1.0
        for qm in _FACT_QTY_RE.finditer(claim):
            qnorm = re.sub(r"\s+", "", qm.group(1)).lower()
            if re.match(r"^(19|20)\d{2}년$", qnorm):
                continue
            if qnorm not in src_ns:
                # Check across all chunks before declaring non-entailed
                all_ns = re.sub(
                    r"\s+",
                    "",
                    " ".join(f"{c.get('parent_content') or ''} {c.get('content') or ''}" for c in chunks),
                ).lower()
                if qnorm not in all_ns:
                    entailed = False
                    break

        polarity_ok = _polarity_consistent(claim, quote_span)
        ledger.append(
            {
                "claim": claim,
                "doc_id": doc_id,
                "chunk_id": chunk_id,
                "page": chosen_page,
                "printed_page": printed_page,
                "quote_span": quote_span,
                "bbox": bbox,
                "entailed": entailed,
                "polarity_ok": polarity_ok,
            }
        )

    return ledger
