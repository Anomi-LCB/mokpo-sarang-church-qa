from __future__ import annotations

import copy
import hashlib
import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any

from core.database import Database, fts_join_column
from core.keycite import enrich_citations_with_keycite
from core.korean_nlp import (
    STOPWORDS,
    _KOR_PARTICLES,
    _WORD_RE,
    decompose_compound_query,
    expand_colloquial_and_synonyms,
    resolve_followup_query,
    tokenize_korean_morphemes,
)
from core.local_semantic import clear_local_semantic_cache, local_semantic_index
from core.neural_engine import neural_engine

_FORM_INTENT_WORDS = {
    "서식", "양식", "서식지", "신청서", "청원서", "보고서", "지원서",
    "평가서", "언약서", "소원장", "상소장", "표", "전결표", "파일", "다운", "작성", "채워",
}
_CLAUSE_RE = re.compile(r"(제\s*\d+\s*[편장절조](?:\s*의\s*\d+)?|별표\s*\d*|부칙|문\s*\d+)")
_WS_RE = re.compile(r"\s+")
_TOC_LEADER_RE = re.compile(r"[·\.…]{3,}")
_RRF_K = 60.0

_RETRIEVAL_CACHE_LOCK = threading.Lock()
_RETRIEVAL_CACHE: OrderedDict[tuple[Any, ...], RetrievalResult] = OrderedDict()
_RETRIEVAL_CACHE_MAX = 128

_INFLIGHT_LOCK = threading.Lock()
_INFLIGHT_EVENTS: dict[tuple[Any, ...], threading.Event] = {}


def clear_retrieval_cache() -> None:
    """Clear the in-memory LRU retrieval cache and local semantic matrix cache."""
    with _RETRIEVAL_CACHE_LOCK:
        _RETRIEVAL_CACHE.clear()
    clear_local_semantic_cache()
_MUST_MATCH_SPECIFIC_TERMS: dict[str, tuple[str, ...]] = {
    "요금": ("요금", "주차료", "사용료", "이용료", "부담금"),
    "주차료": ("주차료", "요금", "사용료"),
    "가격": ("가격", "단가", "시세", "매매가"),
    "출시일": ("출시일", "발매일"),
    "출시": ("출시일", "발매일"),
    "우승팀": ("우승팀", "우승"),
    "날씨": ("날씨", "기온", "강수"),
    "주가": ("주가", "시세"),
    "비트코인": ("비트코인", "암호화폐"),
    "대통령": ("대통령",),
}


@dataclass
class RetrievalResult:
    has_evidence: bool
    confidence: float
    query_keywords: list[str]
    clause_refs: list[str]
    wants_form: bool
    chunks: list[dict[str, Any]]
    forms: list[dict[str, Any]]
    searched_doc_titles: list[str]
    effective_query: str = ""
    followup_rewritten: bool = False
    sub_queries: list[str] = field(default_factory=list)
    used_neural_dense: bool = False
    used_reranker: bool = False
    xref_hops: int = 0
    elapsed_ms: float = 0.0


def _extract_query_features(query: str) -> tuple[list[str], list[str], list[str], list[str], bool]:
    """Return (substantive_keywords, expanded_synonyms, all_stems, clause_refs, wants_form)."""
    clause_refs = [re.sub(r"\s+", "", m.group(1)) for m in _CLAUSE_RE.finditer(query)]
    wants_form = any(w in query for w in _FORM_INTENT_WORDS)

    morphs = tokenize_korean_morphemes(query)
    all_stems: list[str] = []
    substantive: list[str] = []
    for tok in morphs:
        if len(tok) >= 2 and tok not in all_stems:
            all_stems.append(tok)
        if len(tok) >= 2 and tok not in STOPWORDS and tok not in substantive:
            substantive.append(tok)

    # Also detect adjacent two-word compound forms (e.g. "위임 목사" -> "위임목사")
    words_seq = [w.lower() for w in _WORD_RE.findall(query)]
    for i in range(len(words_seq) - 1):
        comp = words_seq[i] + words_seq[i + 1]
        if len(comp) >= 4 and comp not in substantive:
            stem_c = _KOR_PARTICLES.sub("", comp)
            if stem_c and stem_c not in STOPWORDS and len(stem_c) >= 3:
                for cand_c in (comp, stem_c):
                    if cand_c in (
                        "위임목사", "담임목사", "시무장로", "무임장로", "안수집사",
                        "서리집사", "시무권사", "위임전결", "전결권자", "지출결의",
                        "유급직원", "이명증서", "학습세례", "유아세례", "재정부장",
                    ) and cand_c not in substantive:
                        substantive.append(cand_c)

    if not substantive:
        substantive = list(all_stems)

    extra_primary, synonyms = expand_colloquial_and_synonyms(substantive, query)
    # Keep user query stems clean in `substantive` (for accurate coverage gating),
    # and prepend high-precision colloquial intent terms to `synonyms` for strong recall boost.
    merged_syns: list[str] = []
    for t in [*extra_primary, *synonyms]:
        if t not in substantive and t not in merged_syns:
            merged_syns.append(t)

    return substantive, merged_syns[:18], all_stems, clause_refs, wants_form


def _char_bigrams(words: list[str]) -> set[str]:
    out: set[str] = set()
    for w in words:
        kor = "".join(ch for ch in w if "\uac00" <= ch <= "\ud7a3")
        for i in range(len(kor) - 1):
            out.add(kor[i : i + 2])
    return out


def _fts_escape(tok: str) -> str:
    clean = re.sub(r'["\'\*\-\+\^\(\)\:\[\]\{\}]', "", tok).strip()
    return f'"{clean}"' if clean else ""


def _word_bigram_coverage(kw_list: list[str], text_nospace: str) -> float:
    """Per-keyword capped bigram coverage deduplicating overlapping substrings (e.g. 출시/출시일)."""
    raw_kor = ["".join(ch for ch in w if "\uac00" <= ch <= "\ud7a3") for w in kw_list]
    raw_kor = [w for w in raw_kor if len(w) >= 2]
    # Keep longest distinct roots so derivative compound (출시 + 출시일) isn't double-counted
    kor_kws: list[str] = []
    for w in sorted(dict.fromkeys(raw_kor), key=len, reverse=True):
        if not any(w in existing for existing in kor_kws):
            kor_kws.append(w)
    if not kor_kws:
        return 0.0
    total = 0.0
    for kw in kor_kws:
        bgs = [kw[i : i + 2] for i in range(len(kw) - 1)]
        if not bgs:
            continue
        hit_cnt = sum(1 for bg in bgs if bg in text_nospace)
        total += hit_cnt / len(bgs)
    return total / len(kor_kws)


def _lexical_candidates_for_subquery(
    db: Database,
    notebook_id: str,
    sub_query: str,
    allowed_doc_ids: list[str],
    doc_map: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[str], list[str], list[str], bool]:
    """Run Kiwi-tokenized FTS5 BM25 + exact clause & space-bridged lookup for a single subquery."""
    substantive, synonyms, all_stems, clause_refs, wants_form = _extract_query_features(sub_query)
    q_bigrams = _char_bigrams(substantive or all_stems)
    syn_bigrams = _char_bigrams(synonyms)
    extra_primary, _ = expand_colloquial_and_synonyms(substantive or all_stems, sub_query)
    extra_primary_set = set(extra_primary)

    primary_terms: list[str] = []
    for c in clause_refs:
        e = _fts_escape(c)
        if e:
            primary_terms.append(e)
    for k in (substantive or all_stems)[:12]:
        e = _fts_escape(k)
        if e:
            primary_terms.append(e)
    for s in synonyms[:8]:
        e = _fts_escape(s)
        if e:
            primary_terms.append(e)
    bigram_terms: list[str] = [_fts_escape("bg_" + bg) for bg in list(q_bigrams | syn_bigrams)[:20]]

    candidates: dict[int, dict[str, Any]] = {}
    placeholders = ",".join("?" for _ in allowed_doc_ids)

    with db.connect() as conn:
        join_col = fts_join_column(conn)
        # Stage 1: High-precision weighted BM25 over clause refs, morphemes, and synonyms
        if primary_terms:
            match_expr = " OR ".join(dict.fromkeys(primary_terms))
            sql = f"""
                SELECT c.id, c.doc_id, c.page_start, c.page_end, c.heading, c.section_path, c.content,
                       c.parent_key, c.context_header,
                       COALESCE(NULLIF(cp.content, ''), c.parent_content) AS parent_content,
                       c.chunk_type,
                       bm25(chunks_fts, 1.0, 2.5, 1.5) AS raw_bm25
                FROM chunks_fts
                JOIN chunks c ON c.id = chunks_fts.{join_col}
                LEFT JOIN chunk_parents cp ON cp.doc_id = c.doc_id AND cp.parent_key = c.parent_key
                WHERE chunks_fts MATCH ?
                  AND c.notebook_id = ?
                  AND c.doc_id IN ({placeholders})
                ORDER BY raw_bm25 ASC
                LIMIT 140
            """
            for r in conn.execute(sql, [match_expr, notebook_id, *allowed_doc_ids]).fetchall():
                d = dict(r)
                candidates[d["id"]] = d

        # Stage 2: Character bigram fallback ONLY when primary recall is low (< 35 candidates)
        if bigram_terms and len(candidates) < 35:
            bg_expr = " OR ".join(dict.fromkeys(bigram_terms))
            bg_sql = f"""
                SELECT c.id, c.doc_id, c.page_start, c.page_end, c.heading, c.section_path, c.content,
                       c.parent_key, c.context_header,
                       COALESCE(NULLIF(cp.content, ''), c.parent_content) AS parent_content,
                       c.chunk_type,
                       bm25(chunks_fts, 1.0, 2.5, 1.5) AS raw_bm25
                FROM chunks_fts
                JOIN chunks c ON c.id = chunks_fts.{join_col}
                LEFT JOIN chunk_parents cp ON cp.doc_id = c.doc_id AND cp.parent_key = c.parent_key
                WHERE chunks_fts MATCH ?
                  AND c.notebook_id = ?
                  AND c.doc_id IN ({placeholders})
                ORDER BY raw_bm25 ASC
                LIMIT 100
            """
            for r in conn.execute(bg_sql, [bg_expr, notebook_id, *allowed_doc_ids]).fetchall():
                d = dict(r)
                candidates.setdefault(d["id"], d)

        # Direct LIKE lookup for exact clause refs (제124조, 별표1, 부칙)
        for ref in clause_refs[:4]:
            rows = conn.execute(
                f"""
                SELECT c.id, c.doc_id, c.page_start, c.page_end, c.heading, c.section_path, c.content,
                       c.parent_key, c.context_header,
                       COALESCE(NULLIF(cp.content, ''), c.parent_content) AS parent_content,
                       c.chunk_type, -11.0 AS raw_bm25
                FROM chunks c
                LEFT JOIN chunk_parents cp ON cp.doc_id = c.doc_id AND cp.parent_key = c.parent_key
                WHERE c.notebook_id = ? AND c.doc_id IN ({placeholders})
                  AND (c.heading LIKE ? OR c.context_header LIKE ? OR c.content LIKE ?)
                LIMIT 25
                """,
                [notebook_id, *allowed_doc_ids, f"%{ref}%", f"%{ref}%", f"%{ref}%"],
            ).fetchall()
            for r in rows:
                d = dict(r)
                candidates.setdefault(d["id"], d)

        # Space-bridging fallback for 4-char Korean compounds (e.g., 위임목사 -> 위임%목사)
        for kw in substantive[:4]:
            if len(kw) == 4 and all("\uac00" <= ch <= "\ud7a3" for ch in kw):
                spaced_pat = f"%{kw[:2]} {kw[2:]}%"
                rows = conn.execute(
                    f"""
                    SELECT c.id, c.doc_id, c.page_start, c.page_end, c.heading, c.section_path, c.content,
                           c.parent_key, c.context_header,
                           COALESCE(NULLIF(cp.content, ''), c.parent_content) AS parent_content,
                           c.chunk_type, -8.0 AS raw_bm25
                    FROM chunks c
                    LEFT JOIN chunk_parents cp ON cp.doc_id = c.doc_id AND cp.parent_key = c.parent_key
                    WHERE c.notebook_id = ? AND c.doc_id IN ({placeholders})
                      AND (c.heading LIKE ? OR c.content LIKE ?)
                    LIMIT 16
                    """,
                    [notebook_id, *allowed_doc_ids, spaced_pat, spaced_pat],
                ).fetchall()
                for r in rows:
                    d = dict(r)
                    candidates.setdefault(d["id"], d)

    kw_list = substantive or all_stems
    scored: list[dict[str, Any]] = []
    for cid, cand in candidates.items():
        ctx_hdr = cand.get("context_header") or ""
        text_full = f"{ctx_hdr} {cand['heading']} {cand['section_path']} {cand['content']}"
        text_lower = text_full.lower()
        text_nospace = _WS_RE.sub("", text_lower)
        heading_nospace = _WS_RE.sub("", f"{ctx_hdr} {cand['heading']}".lower())
        doc_info = doc_map[cand["doc_id"]]

        bm25_pos = max(0.0, -float(cand.get("raw_bm25") or 0.0))
        bm25_norm = min(bm25_pos / 12.0, 2.2)

        matched_kws = [k for k in kw_list if (k in text_lower or k in text_nospace)]
        matched_syns = [s for s in synonyms if (s in text_lower or s in text_nospace)]
        matched_intent = [s for s in matched_syns if s in extra_primary_set]

        kw_cov = len(matched_kws) / max(1, len(kw_list))
        syn_bonus = min(len(matched_syns), 4) * 1.15 + min(len(matched_intent), 2) * 0.9

        heading_hits = sum(1 for k in kw_list if k in heading_nospace) + sum(
            0.7 for s in synonyms[:6] if s in heading_nospace
        )
        clause_hit = any(ref in text_nospace for ref in clause_refs)

        bg_cov = _word_bigram_coverage(kw_list, text_nospace)

        # Structured Markdown table boost when query asks about tables/criteria/approval matrices
        table_bonus = 0.65 if (cand.get("chunk_type") == "table" and any(w in sub_query for w in ("표", "기준", "전결", "결재", "편성", "과정"))) else 0.0
        hier_prio = float(doc_info.get("hierarchy_priority") or doc_info["priority"] or 50)

        score = (
            bm25_norm * 1.35
            + kw_cov * 4.4
            + len(matched_kws) * 0.65
            + syn_bonus
            + heading_hits * 1.05
            + (3.6 if clause_hit else 0.0)
            + bg_cov * 1.65
            + table_bonus
            + (hier_prio / 100.0) * 1.15
        )
        # Penalize noisy Table of Contents dot-leaders
        if len(_TOC_LEADER_RE.findall(text_full)) >= 2 or text_full.count("···") >= 2 or text_full.count("...") >= 3:
            score *= 0.14

        cand["lex_score"] = round(score, 4)
        cand["score"] = round(score, 4)
        cand["matched_keywords"] = matched_kws
        cand["matched_synonyms"] = matched_syns
        cand["kw_coverage"] = round(kw_cov, 4)
        cand["bg_coverage"] = round(bg_cov, 4)
        cand["clause_hit"] = clause_hit
        cand["doc_title"] = doc_info["title"]
        cand["doc_category"] = doc_info["category"]
        cand["doc_priority"] = doc_info["priority"]
        scored.append(cand)

    scored.sort(key=lambda x: x["lex_score"], reverse=True)
    return scored, kw_list, synonyms, clause_refs, wants_form


def _expand_cross_references(
    db: Database,
    notebook_id: str,
    selected: list[dict[str, Any]],
    allowed_doc_ids: list[str],
    doc_map: dict[str, dict[str, Any]],
    max_hops: int = 2,
    max_depth: int = 2,
) -> tuple[list[dict[str, Any]], int]:
    """
    Recursively follow outgoing legal cross-references (up to max_depth=2 with cycle guard,
    fetching multiple target clauses/provisos rather than LIMIT 1) from retrieved clauses.
    """
    if not selected or max_hops <= 0:
        return selected, 0

    seen_ids = {int(c["id"]) for c in selected}
    selected_by_id = {int(c["id"]): c for c in selected}
    seen_parent_keys = {(c["doc_id"], c.get("parent_key") or "") for c in selected if c.get("parent_key")}
    visited_refs: set[tuple[str, str]] = set()
    added: list[dict[str, Any]] = []
    linked_count = 0
    frontier_ids = [int(c["id"]) for c in selected[:3]]

    with db.connect() as conn:
        for depth in range(max(1, max_depth)):
            if len(added) >= max_hops or not frontier_ids:
                break
            refs = db.get_chunk_refs_for_sources(frontier_ids)
            next_frontier: list[int] = []
            for ref in refs:
                if len(added) >= max_hops:
                    break
                target = ref["ref_target"]
                hint = ref.get("target_doc_hint") or ""
                src_doc_id = ref["doc_id"]
                ref_key = (hint or src_doc_id, target)
                if ref_key in visited_refs:
                    continue
                visited_refs.add(ref_key)

                target_doc_ids = list(allowed_doc_ids)
                if hint:
                    hinted = [did for did in allowed_doc_ids if hint in doc_map[did]["title"]]
                    if hinted:
                        target_doc_ids = hinted
                else:
                    target_doc_ids = [src_doc_id] if src_doc_id in doc_map else allowed_doc_ids

                t_ph = ",".join("?" for _ in target_doc_ids)
                rows = conn.execute(
                    f"""
                    SELECT c.id, c.doc_id, c.page_start, c.page_end, c.heading, c.section_path, c.content,
                           c.parent_key, c.context_header,
                           COALESCE(NULLIF(cp.content, ''), c.parent_content) AS parent_content,
                           c.chunk_type
                    FROM chunks c
                    LEFT JOIN chunk_parents cp ON cp.doc_id = c.doc_id AND cp.parent_key = c.parent_key
                    WHERE c.notebook_id = ? AND c.doc_id IN ({t_ph})
                      AND (c.parent_key = ? OR c.heading LIKE ? OR c.context_header LIKE ?)
                    ORDER BY CASE WHEN c.parent_key = ? THEN 0 ELSE 1 END,
                             CASE WHEN c.chunk_type = 'proviso' THEN 0 ELSE 1 END,
                             c.id ASC
                    LIMIT 2
                    """,
                    [notebook_id, *target_doc_ids, target, f"%{target}%", f"%{target}%", target],
                ).fetchall()
                for row in rows:
                    if len(added) >= max_hops:
                        break
                    d = dict(row)
                    if d["id"] in seen_ids:
                        existing = selected_by_id.get(int(d["id"]))
                        if (
                            existing is not None
                            and int(d["id"]) != int(ref["source_chunk_id"])
                            and not existing.get("via_xref")
                        ):
                            existing["via_xref"] = f"교차참조({target})"
                            linked_count += 1
                        continue
                    pk = (d["doc_id"], d.get("parent_key") or "")
                    if pk[1] and pk in seen_parent_keys and d.get("chunk_type") != "proviso":
                        continue
                    doc_info = doc_map[d["doc_id"]]
                    d["doc_title"] = doc_info["title"]
                    d["doc_category"] = doc_info["category"]
                    d["doc_priority"] = doc_info["priority"]
                    d["score"] = round(max(1.5, selected[-1]["score"] * (0.92 - depth * 0.05)), 4)
                    d["matched_keywords"] = []
                    d["matched_synonyms"] = []
                    d["kw_coverage"] = 0.0
                    d["bg_coverage"] = 0.0
                    d["clause_hit"] = True
                    d["via_xref"] = f"교차참조({target})"
                    seen_ids.add(d["id"])
                    if pk[1]:
                        seen_parent_keys.add(pk)
                    added.append(d)
                    next_frontier.append(int(d["id"]))
            frontier_ids = next_frontier

    return [*selected, *added], len(added) + linked_count


def _expand_parent_and_adjacent_context(db: Database, selected: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Parent-Child (Small-to-Big) expansion + Exception Proviso Pairing:
    - Promotes complete parent article when parent_content genuinely contains the child chunk
      (guarding against legacy parent_key collisions).
    - Automatically pairs linked `chunk_type='proviso'` (`다만,`) sibling chunks so exceptions are never dropped.
    """
    if not selected:
        return selected
    expanded: list[dict[str, Any]] = []
    seen_ids = {int(c["id"]) for c in selected}

    with db.connect() as conn:
        need_next: dict[int, str] = {}
        for idx, ch in enumerate(selected):
            p_content = (ch.get("parent_content") or "").strip()
            p_valid = False
            if idx < 6 and p_content and len(p_content) > len(ch["content"]) + 60 and len(p_content) <= 4000:
                c_ns = _WS_RE.sub("", ch["content"][:48]).lower()
                p_ns = _WS_RE.sub("", p_content).lower()
                kws_ok = bool(ch.get("matched_keywords")) and all(
                    k in p_ns for k in (ch.get("matched_keywords") or [])[:3]
                )
                p_valid = (len(c_ns) >= 12 and c_ns[:18] in p_ns) or kws_ok
            if not p_valid:
                if idx < 4 and len(ch["content"]) < 720:
                    need_next[int(ch["id"]) + 1] = str(ch["doc_id"])
        next_map: dict[int, Any] = {}
        if need_next:
            ids_list = list(need_next.keys())
            ph = ",".join("?" for _ in ids_list)
            for row in conn.execute(
                f"SELECT id, doc_id, page_start, page_end, heading, content FROM chunks WHERE id IN ({ph})",
                ids_list,
            ).fetchall():
                if need_next.get(int(row["id"])) == str(row["doc_id"]):
                    next_map[int(row["id"])] = row

        # Pre-fetch sibling proviso chunks sharing (doc_id, parent_key)
        proviso_map: dict[tuple[str, str], list[str]] = {}
        pk_pairs = {(str(c["doc_id"]), str(c.get("parent_key") or "")) for c in selected[:5] if c.get("parent_key")}
        for did, pkey in pk_pairs:
            p_rows = conn.execute(
                "SELECT id, content FROM chunks WHERE doc_id = ? AND parent_key = ? AND chunk_type = 'proviso' ORDER BY id ASC LIMIT 2",
                (did, pkey),
            ).fetchall()
            for pr in p_rows:
                if int(pr["id"]) not in seen_ids:
                    txt_p = str(pr["content"] or "").strip()
                    if txt_p:
                        proviso_map.setdefault((did, pkey), []).append(txt_p)

        for idx, ch in enumerate(selected):
            item = dict(ch)
            p_content = (item.get("parent_content") or "").strip()
            p_valid = False
            if idx < 6 and p_content and len(p_content) > len(item["content"]) + 60 and len(p_content) <= 4000:
                c_ns = _WS_RE.sub("", item["content"][:48]).lower()
                p_ns = _WS_RE.sub("", p_content).lower()
                kws_ok = bool(item.get("matched_keywords")) and all(
                    k in p_ns for k in (item.get("matched_keywords") or [])[:3]
                )
                p_valid = (len(c_ns) >= 12 and c_ns[:18] in p_ns) or kws_ok

            if p_valid:
                item["content"] = p_content
            elif idx < 4 and len(item["content"]) < 720:
                nxt = next_map.get(int(item["id"]) + 1)
                if nxt and nxt["id"] not in seen_ids:
                    same_section = (not nxt["heading"]) or (nxt["heading"] == item["heading"]) or (
                        nxt["page_start"] <= item["page_end"] + 1
                    )
                    if same_section and len(item["content"]) + len(nxt["content"]) <= 1650:
                        item["content"] = item["content"].rstrip() + "\n" + nxt["content"].lstrip()
                        item["page_end"] = max(item["page_end"], nxt["page_end"])
                        seen_ids.add(nxt["id"])

            # Exception Proviso Pairing: attach sibling proviso clause if not already present
            if idx < 5 and item.get("chunk_type") != "proviso":
                prov_list = proviso_map.get((str(item["doc_id"]), str(item.get("parent_key") or "")), [])
                for pt in prov_list:
                    pt_ns = _WS_RE.sub("", pt[:30]).lower()
                    cur_ns = _WS_RE.sub("", item["content"]).lower()
                    if pt_ns and pt_ns not in cur_ns and len(item["content"]) + len(pt) <= 2800:
                        item["content"] = item["content"].rstrip() + "\n[단서·예외] " + pt
                        item["has_paired_proviso"] = True

            expanded.append(item)
    return expanded


def build_qa_synthesis_matrix(
    chunks: list[dict[str, Any]],
    hierarchy: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Build a compact Hebbia-style multi-document comparison matrix when evidence spans >= 2 documents."""
    if not chunks:
        return None
    by_doc: dict[str, list[dict[str, Any]]] = {}
    for ch in chunks:
        did = str(ch.get("doc_id") or "")
        if not did:
            continue
        by_doc.setdefault(did, []).append(ch)
    if len(by_doc) < 2:
        return None

    def _doc_rank(doc_id: str, doc_chunks: list[dict[str, Any]]) -> tuple[int, str]:
        title = str(doc_chunks[0].get("doc_title") or doc_id)
        prio = int(doc_chunks[0].get("doc_priority") or doc_chunks[0].get("priority") or 50)
        if hierarchy:
            tn = _WS_RE.sub("", title.lower())
            for h in hierarchy:
                hk = _WS_RE.sub("", str(h.get("key") or h.get("title") or "").lower())
                if hk and hk in tn:
                    prio = max(prio, int(h.get("priority") or 0))
        return (-prio, title)

    ordered = sorted(by_doc.items(), key=lambda kv: _doc_rank(kv[0], kv[1]))[:4]
    re_age = re.compile(r"(만\s*\d+\s*세(?:\s*(?:이상|이하|미만))?|\d+\s*세\s*(?:이상|이하|미만))")
    re_term = re.compile(r"(\d+\s*(?:년|개월|주일|주|일)\s*(?:이내|전|이상|이하|간|마다)?)")
    re_quorum = re.compile(r"(\d+\s*분의\s*\d+|재적\s*과반수|출석\s*과반수|과반수|\d+\s*%)")
    re_org = re.compile(r"(공동의회|당회|제직회|노회|총회|인사위원회|재정부|교육위원회|위원회)")

    axes = [
        ("age", "핵심 기준·연령", re_age),
        ("term", "기한·임기", re_term),
        ("quorum", "정족수·의결", re_quorum),
        ("org", "소관 기관", re_org),
    ]
    rows: list[dict[str, Any]] = []
    for axis_key, axis_label, pat in axes:
        cells: list[dict[str, Any]] = []
        distinct_vals: set[str] = set()
        for did, d_chunks in ordered:
            joined = " ".join(str(c.get("parent_content") or c.get("content") or "") for c in d_chunks)
            hits = list(dict.fromkeys(_WS_RE.sub(" ", m.strip()) for m in pat.findall(joined)))[:3]
            val_text = ", ".join(hits) if hits else "—"
            if hits:
                distinct_vals.add(re.sub(r"\s+", "", hits[0]))
            cells.append(
                {
                    "doc_id": did,
                    "value": val_text,
                    "page_start": int(d_chunks[0].get("page_start") or 1),
                }
            )
        rows.append(
            {
                "axis": axis_label,
                "key": axis_key,
                "has_diff": len(distinct_vals) >= 2 and axis_key in ("age", "term", "quorum"),
                "cells": cells,
            }
        )

    rows.append(
        {
            "axis": "근거 쪽수",
            "key": "pages",
            "has_diff": False,
            "cells": [
                {
                    "doc_id": did,
                    "value": ", ".join(
                        f"p.{p}" for p in sorted({int(c.get("page_start") or 1) for c in d_chunks})[:4]
                    ),
                    "page_start": int(d_chunks[0].get("page_start") or 1),
                }
                for did, d_chunks in ordered
            ],
        }
    )

    return {
        "documents": [
            {
                "doc_id": did,
                "doc_title": str(d_chunks[0].get("doc_title") or did),
                "category": str(d_chunks[0].get("doc_category") or ""),
                "priority": int(d_chunks[0].get("doc_priority") or 50),
            }
            for did, d_chunks in ordered
        ],
        "rows": rows,
    }


def format_instant_search_answer(query: str, retrieval: RetrievalResult) -> str:
    """Format an immediate (<50ms, 100% offline) grounded clause digest without invoking any LLM CLI."""
    if not retrieval.has_evidence or not retrieval.chunks:
        return (
            "제공된 자료에서 해당 정보를 찾을 수 없습니다.\n\n"
            "선택된 문서 범위를 확인하시거나 다른 핵심 단어로 다시 검색해 주세요."
        )

    engine_tags = ["Kiwi 형태소"]
    if retrieval.used_neural_dense:
        engine_tags.append("로컬 신경망 벡터")
    if retrieval.used_reranker:
        engine_tags.append("Cross-Encoder 리랭킹")
    if retrieval.xref_hops > 0:
        engine_tags.append(f"교차참조 {retrieval.xref_hops}건")

    lines: list[str] = [
        f"## 즉시 원문 검색 결과 ({len(retrieval.chunks)}건)",
        f"> 질의: **{query}** · 검색 엔진: {' + '.join(engine_tags)} ({retrieval.elapsed_ms:.0f}ms)",
        "",
    ]
    if retrieval.followup_rewritten and retrieval.effective_query:
        lines.append(f"> 문맥 보강 검색어: `{retrieval.effective_query}`")
        lines.append("")

    for idx, c in enumerate(retrieval.chunks[:6], start=1):
        loc = f"p.{c['page_start']}" if c["page_start"] == c["page_end"] else f"p.{c['page_start']}~{c['page_end']}"
        sec = " · ".join(x for x in (c.get("section_path", ""), c.get("heading", "")) if x)
        xref_badge = f" · `{c['via_xref']}`" if c.get("via_xref") else ""
        lines.append(f"### {idx}. [{c['doc_title']}] {sec or '본문'} ({loc}){xref_badge}")
        excerpt = c["content"].strip()
        if len(excerpt) > 680:
            excerpt = excerpt[:680].rstrip() + "..."
        for kw in sorted(retrieval.query_keywords, key=len, reverse=True)[:5]:
            if len(kw) >= 2:
                excerpt = re.sub(re.escape(kw), f"**{kw}**", excerpt, count=3, flags=re.I)
        lines.append(excerpt)
        lines.append("")

    if retrieval.forms:
        lines.append("### 관련 서식 · 표")
        for f in retrieval.forms:
            lines.append(f"- **{f['title']}** ({f['doc_title']}, p.{f['page_start']})")

    return "\n".join(lines).strip()


def retrieve(
    db: Database,
    notebook_id: str,
    query: str,
    doc_ids: list[str] | None = None,
    top_k: int = 8,
    history: list[dict[str, Any]] | None = None,
) -> RetrievalResult:
    """
    Engine v4.0 SOTA Hybrid Korean Legal-Administrative Retrieval Pipeline:
    1. Multi-turn follow-up query resolution (`resolve_followup_query`)
    2. Compound multi-subject query decomposition (`decompose_compound_query`)
    3. Per-subquery Kiwi BM25 + Phrase/Synonym Expansion + Clause Lookup
    4. Optional local ONNX Dense Vector Search (`multilingual-e5-small`)
    5. Reciprocal Rank Fusion (RRF, k=60) + Parent-Article Deduplication
    6. Optional local ONNX Cross-Encoder Reranking (`jina-reranker-v2-multilingual`)
    7. Legal Cross-Reference Graph Hop (`제N조`, `별표`, `정관 준용`)
    8. Parent-Child (Small-to-Big) Full Clause Expansion + Grounding Gate
    """
    t0 = time.perf_counter()
    docs = db.list_ready_documents_meta(notebook_id)
    ready_docs = docs
    if doc_ids:
        selected_set = set(doc_ids)
        ready_docs = [d for d in ready_docs if d["id"] in selected_set]

    searched_titles = [d["title"] for d in ready_docs]
    if not ready_docs or not query.strip():
        return RetrievalResult(
            has_evidence=False,
            confidence=0.0,
            query_keywords=[],
            clause_refs=[],
            wants_form=False,
            chunks=[],
            forms=[],
            searched_doc_titles=searched_titles,
            elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 1),
        )

    doc_map = {d["id"]: dict(d) for d in ready_docs}
    # Apply notebook hierarchy_json priorities for legal-tier prioritization
    try:
        nb = db.get_notebook(notebook_id)
        hierarchy = (nb.get("hierarchy") if nb else None) or []
        if hierarchy:
            for d in doc_map.values():
                t_norm = _WS_RE.sub("", str(d.get("title") or "").lower())
                best_hp = int(d.get("priority") or 50)
                for h_item in hierarchy:
                    h_key = _WS_RE.sub("", str(h_item.get("key") or "").lower())
                    if not h_key:
                        continue
                    if "해설" in t_norm and h_key == "헌법":
                        continue
                    if h_key in t_norm:
                        best_hp = max(best_hp, int(h_item.get("priority") or 0))
                d["hierarchy_priority"] = best_hp
    except Exception:
        pass
    allowed_doc_ids = list(doc_map.keys())

    # Fast in-memory LRU cache with O(1) corpus_seq key + Single-Flight coalescing
    cache_key: tuple[Any, ...] | None = None
    inflight_event: threading.Event | None = None
    is_inflight_leader = False
    if not history:
        try:
            corpus_seq = db.get_corpus_seq(notebook_id)
            scope_sha1 = hashlib.sha1(",".join(sorted(allowed_doc_ids)).encode("utf-8")).hexdigest()[:16]
            cache_key = (
                str(db.db_path),
                notebook_id,
                corpus_seq,
                len(allowed_doc_ids),
                scope_sha1,
                query.strip(),
                top_k,
            )
            with _RETRIEVAL_CACHE_LOCK:
                hit = _RETRIEVAL_CACHE.get(cache_key)
                if hit is not None:
                    _RETRIEVAL_CACHE.move_to_end(cache_key)
                    return RetrievalResult(
                        has_evidence=hit.has_evidence,
                        confidence=hit.confidence,
                        query_keywords=list(hit.query_keywords),
                        clause_refs=list(hit.clause_refs),
                        wants_form=hit.wants_form,
                        chunks=copy.deepcopy(hit.chunks),
                        forms=copy.deepcopy(hit.forms),
                        searched_doc_titles=list(hit.searched_doc_titles),
                        effective_query=hit.effective_query,
                        followup_rewritten=hit.followup_rewritten,
                        sub_queries=list(hit.sub_queries),
                        used_neural_dense=hit.used_neural_dense,
                        used_reranker=hit.used_reranker,
                        xref_hops=hit.xref_hops,
                        elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 1),
                    )
            # Single-Flight check
            wait_ev: threading.Event | None = None
            with _INFLIGHT_LOCK:
                wait_ev = _INFLIGHT_EVENTS.get(cache_key)
                if wait_ev is None:
                    inflight_event = threading.Event()
                    _INFLIGHT_EVENTS[cache_key] = inflight_event
                    is_inflight_leader = True
            if wait_ev is not None:
                wait_ev.wait(timeout=10.0)
                with _RETRIEVAL_CACHE_LOCK:
                    hit = _RETRIEVAL_CACHE.get(cache_key)
                    if hit is not None:
                        _RETRIEVAL_CACHE.move_to_end(cache_key)
                        return RetrievalResult(
                            has_evidence=hit.has_evidence,
                            confidence=hit.confidence,
                            query_keywords=list(hit.query_keywords),
                            clause_refs=list(hit.clause_refs),
                            wants_form=hit.wants_form,
                            chunks=copy.deepcopy(hit.chunks),
                            forms=copy.deepcopy(hit.forms),
                            searched_doc_titles=list(hit.searched_doc_titles),
                            effective_query=hit.effective_query,
                            followup_rewritten=hit.followup_rewritten,
                            sub_queries=list(hit.sub_queries),
                            used_neural_dense=hit.used_neural_dense,
                            used_reranker=hit.used_reranker,
                            xref_hops=hit.xref_hops,
                            elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 1),
                        )
        except Exception:
            cache_key = None
            is_inflight_leader = False

    try:
        # Step 1: Multi-turn follow-up resolution
        effective_query, followup_rewritten = resolve_followup_query(query, history)

        # Step 2: Multi-part query decomposition
        sub_queries = decompose_compound_query(effective_query)

        # Step 3 & 4: Run Lexical + Optional Dense retrieval across full query + sub-queries, fuse with RRF
        fused_candidates: dict[int, dict[str, Any]] = {}
        rrf_scores: dict[int, float] = {}
        all_kw_list: list[str] = []
        all_synonyms: list[str] = []
        all_clause_refs: list[str] = []
        wants_form = False
        used_dense = False
        used_onnx_dense = False
        dense_backend = "none"

        query_runs = [effective_query] + (
            [sq for sq in sub_queries if sq != effective_query] if len(sub_queries) > 1 else []
        )

        for run_idx, q_text in enumerate(query_runs):
            weight = 1.0 if run_idx == 0 else 0.92
            lex_list, kws, syns, crefs, wf = _lexical_candidates_for_subquery(
                db, notebook_id, q_text, allowed_doc_ids, doc_map
            )
            if wf:
                wants_form = True
            for k in kws:
                if k not in all_kw_list:
                    all_kw_list.append(k)
            for s in syns:
                if s not in all_synonyms:
                    all_synonyms.append(s)
            for cr in crefs:
                if cr not in all_clause_refs:
                    all_clause_refs.append(cr)

            for rank, item in enumerate([x for x in lex_list[:45] if x["lex_score"] >= 0.85], start=1):
                cid = int(item["id"])
                rrf_scores[cid] = rrf_scores.get(cid, 0.0) + weight * (1.0 / (_RRF_K + rank))
                if cid not in fused_candidates or item["lex_score"] > fused_candidates[cid].get("lex_score", 0.0):
                    fused_candidates[cid] = item

            # Optional local ONNX Dense Vector channel, with always-on zero-dependency local semantic fallback
            if neural_engine.is_embed_installed():
                dense_hits = neural_engine.search_dense(db, notebook_id, q_text, allowed_doc_ids, top_n=35)
                if dense_hits:
                    used_dense = True
                    used_onnx_dense = True
                    dense_backend = "onnx"
                    missing_ids = [cid for cid, _ in dense_hits if cid not in fused_candidates]
                    if missing_ids:
                        q_syns = all_synonyms
                        for row in db.get_chunks_by_ids(missing_ids):
                            did = row["doc_id"]
                            if did not in doc_map:
                                continue
                            doc_info = doc_map[did]
                            txt_l = f"{row.get('context_header') or ''} {row.get('heading') or ''} {row.get('section_path') or ''} {row.get('content') or ''}".lower()
                            txt_ns = re.sub(r"\s+", "", txt_l)
                            m_kws = [k for k in all_kw_list if (k in txt_l or k in txt_ns)]
                            m_syns = [s for s in q_syns if (s in txt_l or s in txt_ns)]
                            row["doc_title"] = doc_info["title"]
                            row["doc_category"] = doc_info["category"]
                            row["doc_priority"] = doc_info["priority"]
                            row["lex_score"] = 0.0
                            row["score"] = 0.0
                            row["matched_keywords"] = m_kws
                            row["matched_synonyms"] = m_syns
                            row["kw_coverage"] = round(len(m_kws) / max(1, len(all_kw_list)), 3) if all_kw_list else 0.0
                            row["bg_coverage"] = 0.0
                            row["clause_hit"] = False
                            fused_candidates[int(row["id"])] = row

                    for rank, (cid, cos_sim) in enumerate(dense_hits, start=1):
                        if cid in fused_candidates and cos_sim >= 0.72:
                            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + weight * 0.95 * (1.0 / (_RRF_K + rank))
                            fused_candidates[cid]["dense_sim"] = max(
                                float(fused_candidates[cid].get("dense_sim") or 0.0), round(cos_sim, 4)
                            )
            else:
                local_hits = local_semantic_index.search(
                    db, q_text, notebook_id, doc_ids=allowed_doc_ids, top_k=32, min_score=0.22
                )
                if local_hits:
                    used_dense = True
                    dense_backend = "local_numpy_256d"
                    missing_ids = [cid for cid, sim in local_hits if sim >= 0.30 and cid not in fused_candidates]
                    if missing_ids:
                        q_syns = all_synonyms
                        for row in db.get_chunks_by_ids(missing_ids[:16]):
                            did = row["doc_id"]
                            if did not in doc_map:
                                continue
                            doc_info = doc_map[did]
                            txt_l = f"{row.get('context_header') or ''} {row.get('heading') or ''} {row.get('section_path') or ''} {row.get('content') or ''}".lower()
                            txt_ns = re.sub(r"\s+", "", txt_l)
                            m_kws = [k for k in all_kw_list if (k in txt_l or k in txt_ns)]
                            m_syns = [s for s in q_syns if (s in txt_l or s in txt_ns)]
                            row["doc_title"] = doc_info["title"]
                            row["doc_category"] = doc_info["category"]
                            row["doc_priority"] = doc_info["priority"]
                            row["lex_score"] = 0.0
                            row["score"] = 0.0
                            row["matched_keywords"] = m_kws
                            row["matched_synonyms"] = m_syns
                            row["kw_coverage"] = round(len(m_kws) / max(1, len(all_kw_list)), 3) if all_kw_list else 0.0
                            row["bg_coverage"] = 0.0
                            row["clause_hit"] = False
                            fused_candidates[int(row["id"])] = row
                    for rank, (cid, cos_sim) in enumerate(local_hits, start=1):
                        if cid in fused_candidates and cos_sim >= 0.28:
                            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + weight * 0.65 * (1.0 / (_RRF_K + rank))
                            fused_candidates[cid]["local_dense_sim"] = max(
                                float(fused_candidates[cid].get("local_dense_sim") or 0.0), round(cos_sim, 4)
                            )

        # Combine lexical relevance + magnitude-calibrated RRF fusion score
        ranked_pool: list[dict[str, Any]] = []
        max_rrf = max(rrf_scores.values()) if rrf_scores else 1.0
        rrf_ceiling = 4.5 if max_rrf >= 0.012 else 2.8
        for cid, cand in fused_candidates.items():
            rrf_norm = (rrf_scores.get(cid, 0.0) / max(1e-9, max_rrf)) * rrf_ceiling
            dense_boost = max(0.0, (float(cand.get("dense_sim") or 0.0) - 0.74) * 14.0)
            local_boost = max(0.0, (float(cand.get("local_dense_sim") or 0.0) - 0.34) * 3.2) if not used_onnx_dense else 0.0
            combined = float(cand.get("lex_score") or 0.0) * 0.72 + rrf_norm + dense_boost + local_boost
            cand["score"] = round(combined, 4)
            cand["dense_backend"] = dense_backend
            ranked_pool.append(cand)

        ranked_pool.sort(key=lambda x: x["score"], reverse=True)

        # Step 6: Optional local ONNX Cross-Encoder Reranking over top-16 candidates (calibrated [0..1] fusion)
        used_reranker = False
        if neural_engine.is_rerank_installed() and len(ranked_pool) >= 2:
            top_n = ranked_pool[:16]
            passages = [
                f"{c.get('context_header') or ''} {c.get('heading') or ''}\n{str(c.get('parent_content') or c['content'])[:1800]}"
                for c in top_n
            ]
            rerank_probs = neural_engine.rerank(effective_query, passages)
            if rerank_probs and len(rerank_probs) == len(top_n):
                used_reranker = True
                h_vals = [float(x["score"]) for x in top_n]
                h_min, h_max = min(h_vals), max(h_vals)
                h_span = max(1e-6, h_max - h_min)
                scale_ref = max(h_max, 1.0)
                for item, prob in zip(top_n, rerank_probs):
                    h_norm = (float(item["score"]) - h_min) / h_span if h_max > h_min else 1.0
                    fused = 0.40 * h_norm + 0.60 * float(prob)
                    item["rerank_prob"] = round(float(prob), 4)
                    item["score"] = round(fused * scale_ref, 4)
                ranked_pool[:16] = sorted(top_n, key=lambda x: x["score"], reverse=True)
        elif len(ranked_pool) >= 4:
            top_n = ranked_pool[:16]
            sem_pairs = dict(local_semantic_index.rescore_candidates(effective_query, top_n))
            h_vals = [float(x["score"]) for x in top_n]
            h_min, h_max = min(h_vals), max(h_vals)
            h_span = max(1e-6, h_max - h_min)
            scale_ref = max(h_max, 1.0)
            for item in top_n:
                cid = int(item["id"])
                sem_norm = float(sem_pairs.get(cid, 0.5))
                h_norm = (float(item["score"]) - h_min) / h_span if h_max > h_min else 1.0
                if item.get("clause_hit"):
                    # Preserve exact article-number matches while recording semantic score
                    item["local_rescore"] = round(sem_norm, 4)
                    continue
                fused = 0.80 * h_norm + 0.20 * sem_norm
                item["local_rescore"] = round(sem_norm, 4)
                item["score"] = round(fused * scale_ref, 4)
            ranked_pool[:16] = sorted(top_n, key=lambda x: x["score"], reverse=True)

        # Select diverse top-K (deduplicating multiple child chunks of the same parent article!)
        selected: list[dict[str, Any]] = []
        per_doc_count: dict[str, int] = {}
        seen_parents: set[tuple[str, str]] = set()
        max_per_doc = 4 if len(allowed_doc_ids) > 1 else top_k
        if len(allowed_doc_ids) > 1 and len(ranked_pool) >= 3:
            top_doc = ranked_pool[0]["doc_id"]
            if all(x["doc_id"] == top_doc for x in ranked_pool[:3]):
                other_scores = [x["score"] for x in ranked_pool if x["doc_id"] != top_doc]
                if not other_scores or ranked_pool[0]["score"] >= 1.35 * max(0.01, other_scores[0]):
                    max_per_doc = min(top_k, 6)
        base_k = max(1, top_k - 1) if len(ranked_pool) >= 3 else top_k

        for item in ranked_pool:
            if len(selected) >= base_k:
                break
            if item["score"] < 1.20:
                continue
            did = item["doc_id"]
            pk = (did, item.get("parent_key") or "")
            if pk[1] and pk in seen_parents:
                continue
            if per_doc_count.get(did, 0) >= max_per_doc:
                continue
            selected.append(item)
            per_doc_count[did] = per_doc_count.get(did, 0) + 1
            if pk[1]:
                seen_parents.add(pk)

        # Step 7: Legal Cross-Reference Graph Hop (brings in referenced 별표 / 제N조 / 정관)
        selected, xref_hops = _expand_cross_references(
            db, notebook_id, selected, allowed_doc_ids, doc_map,
            max_hops=min(2, max(0, top_k - len(selected) + 1)),
            max_depth=2,
        )

        # Step 8: Parent-Child (Small-to-Big) Full Clause Expansion + Proviso Pairing
        selected = _expand_parent_and_adjacent_context(db, selected)

        # Match relevant forms/tables (skip filesystem stat() calls via include_paths=False)
        all_forms = db.list_forms(notebook_id, doc_ids=allowed_doc_ids, include_paths=False)
        cited_pages = {(c["doc_id"], p) for c in selected for p in range(c["page_start"], c["page_end"] + 1)}
        scored_forms: list[tuple[float, dict[str, Any]]] = []
        for f in all_forms:
            ftext = _WS_RE.sub("", f"{f['title']} {f['category']} {f['sample_text'][:400]}".lower())
            ftitle = _WS_RE.sub("", f["title"].lower())
            f_score = 0.0
            for k in all_kw_list:
                if k in ftitle:
                    f_score += 3.5
                elif k in ftext:
                    f_score += 1.0
            for pno in range(f["page_start"], f["page_end"] + 1):
                if (f["doc_id"], pno) in cited_pages:
                    f_score += 2.2
            if f_score >= (1.5 if wants_form else 2.5):
                scored_forms.append((f_score, f))
        scored_forms.sort(key=lambda x: x[0], reverse=True)
        matched_forms = [f for _, f in scored_forms[:4]]

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)

        if not selected and not matched_forms:
            return RetrievalResult(
                has_evidence=False,
                confidence=0.0,
                query_keywords=all_kw_list,
                clause_refs=all_clause_refs,
                wants_form=wants_form,
                chunks=[],
                forms=[],
                searched_doc_titles=searched_titles,
                effective_query=effective_query,
                followup_rewritten=followup_rewritten,
                sub_queries=sub_queries,
                used_neural_dense=used_dense,
                used_reranker=used_reranker,
                xref_hops=xref_hops,
                elapsed_ms=elapsed_ms,
            )

        best = selected[0] if selected else None
        best_kw_cnt = len(best.get("matched_keywords", [])) if best else 0
        best_syn_cnt = len(best.get("matched_synonyms", [])) if best else 0
        best_kw_cov = float(best.get("kw_coverage") or 0.0) if best else 0.0
        best_bg_cov = float(best.get("bg_coverage") or 0.0) if best else 0.0
        best_lex = float(best.get("lex_score") or 0.0) if best else 0.0
        best_dense = float(best.get("dense_sim") or 0.0) if best else 0.0
        best_rerank = float(best.get("rerank_prob") or 0.0) if best else 0.0
        best_score = float(best.get("score") or 0.0) if best else 0.0

        # Strict Grounding Gate: blocks out-of-corpus hallucinations cleanly even with dense embeddings
        has_evidence = True
        if not selected and matched_forms:
            has_evidence = True
            confidence = 0.65
        elif best is not None:
            neural_strong = used_onnx_dense and (
                (best_rerank >= 0.62 and best_dense >= 0.80)
                or (best_dense >= 0.85 and best_kw_cnt >= 1)
                or (best_dense >= 0.88 and not used_reranker)
            )
            if best.get("clause_hit") or neural_strong:
                has_evidence = True
            elif best_kw_cnt == 0 and best_syn_cnt == 0 and best_bg_cov < 0.45:
                has_evidence = False
            elif len(all_kw_list) >= 2 and best_kw_cov < 0.38 and best_syn_cnt == 0 and best_bg_cov < 0.50:
                has_evidence = False
            elif best_lex < 1.85 and not neural_strong and not matched_forms:
                has_evidence = False

            # Per-chunk transactional/external entity co-occurrence check:
            # Prevents cross-book Franken-matching (e.g., "주차장" in Doc A + "전기요금" in Doc B).
            if has_evidence and selected:
                chunk_blobs = [
                    _WS_RE.sub(
                        "",
                        f"{c.get('heading', '')} {c.get('content', '')} {c.get('parent_content') or ''}".lower(),
                    )
                    for c in selected[:3]
                ]
                for req_term, aliases in _MUST_MATCH_SPECIFIC_TERMS.items():
                    if req_term in all_kw_list or req_term in effective_query:
                        anchor_kws = [
                            k
                            for k in all_kw_list
                            if k != req_term and k not in aliases and k not in ("시간", "오늘", "얼마", "알려")
                        ]
                        # Require at least one single chunk in top-3 to contain a valid alias AND co-occur with an anchor kw (if any)
                        matched_single = False
                        for c_blob in chunk_blobs:
                            has_alias = any(a in c_blob for a in aliases)
                            if not has_alias:
                                continue
                            # For 요금/가격, guard against incidental compounds like 전기요금/전화요금 when query specifies a facility (e.g., 주차장)
                            if req_term == "요금" and any(x in effective_query for x in ("주차", "주차장")):
                                if not any(p in c_blob for p in ("주차료", "주차요금", "주차장요금", "주차사용료")) and "주차" not in c_blob:
                                    continue
                            if not anchor_kws or any(ak in c_blob for ak in anchor_kws):
                                matched_single = True
                                break
                        if not matched_single:
                            has_evidence = False
                            break

            confidence = min(1.0, round(best_score / 7.5, 2))
        else:
            has_evidence = False
            confidence = 0.0

        final_chunks = selected[:top_k] if has_evidence else []
        if has_evidence and final_chunks:
            try:
                kc_map = enrich_citations_with_keycite(db, notebook_id, final_chunks)
                for ch in final_chunks:
                    cid = int(ch.get("id") or 0)
                    if cid in kc_map:
                        ch["keycite"] = kc_map[cid]
            except Exception:
                pass

        result = RetrievalResult(
            has_evidence=has_evidence,
            confidence=confidence if has_evidence else 0.0,
            query_keywords=all_kw_list,
            clause_refs=all_clause_refs,
            wants_form=wants_form,
            chunks=final_chunks,
            forms=matched_forms if has_evidence else [],
            searched_doc_titles=searched_titles,
            effective_query=effective_query,
            followup_rewritten=followup_rewritten,
            sub_queries=sub_queries,
            used_neural_dense=used_dense,
            used_reranker=used_reranker,
            xref_hops=xref_hops,
            elapsed_ms=elapsed_ms,
        )
        if cache_key is not None:
            cached_copy = RetrievalResult(
                has_evidence=result.has_evidence,
                confidence=result.confidence,
                query_keywords=list(result.query_keywords),
                clause_refs=list(result.clause_refs),
                wants_form=result.wants_form,
                chunks=copy.deepcopy(result.chunks),
                forms=copy.deepcopy(result.forms),
                searched_doc_titles=list(result.searched_doc_titles),
                effective_query=result.effective_query,
                followup_rewritten=result.followup_rewritten,
                sub_queries=list(result.sub_queries),
                used_neural_dense=result.used_neural_dense,
                used_reranker=result.used_reranker,
                xref_hops=result.xref_hops,
                elapsed_ms=result.elapsed_ms,
            )
            with _RETRIEVAL_CACHE_LOCK:
                _RETRIEVAL_CACHE[cache_key] = cached_copy
                _RETRIEVAL_CACHE.move_to_end(cache_key)
                while len(_RETRIEVAL_CACHE) > _RETRIEVAL_CACHE_MAX:
                    _RETRIEVAL_CACHE.popitem(last=False)
        return result
    finally:
        if is_inflight_leader and cache_key is not None:
            with _INFLIGHT_LOCK:
                ev = _INFLIGHT_EVENTS.pop(cache_key, None)
            if ev is not None:
                ev.set()
