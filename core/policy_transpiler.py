"""Domain 3 Tri-Pillar Evidence Graph & Flagship #3 Policy-to-Pulpit Transpiler."""
from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import Any

from core.bible import (
    extract_scriptures,
    parse_scripture_ref,
    search_scripture_in_db,
    sort_scriptures_canonically,
)
from core.config import DEFAULT_NOTEBOOK_ID
from core.database import Database
from core.hymn_catalog import recommend_verified_hymns
from core.infographic import export_infographic_png
from core.lecture_book import strip_indesign_slugs
from core.lecture_export import (
    export_lecture_docx,
    export_lecture_hwpx,
    export_lecture_pptx,
)
from core.lecture_media import export_card_news_svg
from core.lecture_store import LectureStore, normalize_blocks, strip_private_blocks
from core.lecture_studio import (
    build_kakao_notice_v2,
    cross_search_books,
    derive_aux_from_blocks,
    verify_block_citations,
)
from core.meeting_os import MeetingStore
from core.quality_rubric import evaluate_deliverable_quality, polish_korean_prose
from core.retriever import retrieve
from core.std_store import StandardizationStore

_AUDIENCE_MAP: dict[str, str] = {
    "congregation": "adult_senior",
    "all": "discipleship",
    "officer_training": "cell_leader",
    "officers": "cell_leader",
    "cell_leader": "cell_leader",
    "new_staff": "pastor_seminar",
    "onboarding": "pastor_seminar",
    "newcomer": "newcomer",
    "youth_newlywed": "youth_newlywed",
    "next_gen": "next_gen",
    "discipleship": "discipleship",
    "adult_senior": "adult_senior",
    "pastor_seminar": "pastor_seminar",
}

_AUDIENCE_LABEL: dict[str, str] = {
    "congregation": "전 교인 · 공동체",
    "officer_training": "제직 · 중직자 훈련",
    "new_staff": "신규 교역자 · 행정실 온보딩",
    "newcomer": "새가족 안내",
    "cell_leader": "셀 리더 · 구역장",
}

_NUMERIC_TOKEN_RE = re.compile(
    r"\d+(?:,\d{3})*(?:\.\d+)?\s*(?:일|주일|주|개월|년|명|인|원|%|분|시간|회|차|조|항|호)"
    r"|과반수|3분의\s*2|만장일치"
)
_BIBLE_CANON_IN_TEXT_RE = re.compile(r"[^\s,;()]+")


def _extract_numeric_tokens(text: str) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for m in _NUMERIC_TOKEN_RE.finditer(text or ""):
        tok = re.sub(r"\s+", " ", m.group(0)).strip()
        if tok not in seen:
            seen.add(tok)
            out.append(tok)
    return out


def _verify_numeric_precision(source_text: str, blocks: list[dict[str, Any]]) -> dict[str, Any]:
    src_tokens = _extract_numeric_tokens(source_text)
    if not src_tokens:
        return {"source_tokens": [], "preserved_tokens": [], "missing_tokens": [], "ratio": 1.0, "passed": True}
    target_text = "\n".join(
        f"{b.get('title', '')}\n{b.get('quote', '')}\n{b.get('body', '')}"
        for b in blocks
    )
    target_compact = re.sub(r"\s+", "", target_text)
    preserved: list[str] = []
    missing: list[str] = []
    for tok in src_tokens:
        if re.sub(r"\s+", "", tok) in target_compact:
            preserved.append(tok)
        else:
            missing.append(tok)
    ratio = round(len(preserved) / len(src_tokens), 3)
    return {
        "source_tokens": src_tokens,
        "preserved_tokens": preserved,
        "missing_tokens": missing,
        "ratio": ratio,
        "passed": len(missing) == 0 or ratio >= 0.8,
    }


def _safe_list_resolutions(meeting_store: MeetingStore, query_tokens: list[str]) -> list[dict[str, Any]]:
    """Fetch public meeting resolutions (plus resolution_ledger if M2 schema exists), strictly excluding admin_only."""
    results: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    # Check M2 resolution_ledger first if present
    try:
        with meeting_store.connect() as conn:
            has_ledger = bool(
                conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='resolution_ledger'").fetchone()
            )
            if has_ledger:
                rows = conn.execute(
                    "SELECT * FROM resolution_ledger WHERE visibility != 'admin_only' ORDER BY meeting_date DESC LIMIT 40"
                ).fetchall()
                for r in rows:
                    rd = dict(r)
                    blob = f"{rd.get('title', '')} {rd.get('summary', '')}".lower()
                    if not query_tokens or any(tk in blob for tk in query_tokens):
                        rid = str(rd.get("id") or "")
                        seen_ids.add(rid)
                        results.append(
                            {
                                "id": rid,
                                "meeting_id": str(rd.get("meeting_id") or ""),
                                "title": str(rd.get("title") or ""),
                                "summary": str(rd.get("summary") or ""),
                                "meeting_date": str(rd.get("meeting_date") or ""),
                                "status": str(rd.get("status") or "active"),
                                "visibility": str(rd.get("visibility") or "public"),
                                "source": "resolution_ledger",
                            }
                        )
    except Exception:
        pass

    try:
        meetings = meeting_store.list_meetings()
    except Exception:
        meetings = []

    for mtg in meetings[:30]:
        if str(mtg.get("resolution_visibility") or "public") == "admin_only":
            continue
        mid = str(mtg.get("id") or "")
        title = str(mtg.get("title") or "")
        notes = str(mtg.get("notes") or "")
        agenda = mtg.get("agenda") or []
        agenda_txt = " ".join(
            f"{a.get('title', '')} {a.get('summary', '')} {a.get('resolution', '')}"
            for a in agenda
            if isinstance(a, dict)
        )
        blob = f"{title} {notes} {agenda_txt}".lower()
        if query_tokens and not any(tk in blob for tk in query_tokens):
            continue
        if mid in seen_ids:
            continue
        seen_ids.add(mid)
        first_res = next(
            (str(a.get("resolution") or a.get("title") or "") for a in agenda if isinstance(a, dict) and (a.get("resolution") or a.get("title"))),
            notes[:160],
        )
        results.append(
            {
                "id": mid,
                "meeting_id": mid,
                "title": title,
                "summary": first_res[:240],
                "meeting_date": str(mtg.get("meeting_date") or ""),
                "meeting_type": str(mtg.get("meeting_type") or ""),
                "status": "active",
                "visibility": "public",
                "source": "meeting_records",
            }
        )
        if len(results) >= 8:
            break
    return results


def build_tri_pillar_graph(
    db: Database,
    lecture_store: LectureStore,
    meeting_store: MeetingStore,
    *,
    ref: str = "",
    doc_id: str = "",
) -> dict[str, Any]:
    """Domain 3: Unified Tri-Pillar Evidence Graph linking Book Blueprint <-> Bible 66 <-> Polity/Resolutions/Hymns."""
    ref_clean = (ref or "").strip()
    doc_clean = (doc_id or "").strip()
    parsed_ref = parse_scripture_ref(ref_clean) if ref_clean else None

    notebook_id = DEFAULT_NOTEBOOK_ID
    doc_meta = db.get_document(doc_clean) if doc_clean else None
    if doc_meta and doc_meta.get("notebook_id"):
        notebook_id = str(doc_meta["notebook_id"])

    # Pillar 1: Book Blueprint & Indexed Pages
    book_hits: list[dict[str, Any]] = []
    blueprint = lecture_store.get_blueprint_by_doc(doc_clean) if doc_clean else None
    scriptures_pool: list[str] = []
    if parsed_ref:
        scriptures_pool.append(parsed_ref["canonical"])
        db_hits = search_scripture_in_db(
            db,
            ref_clean,
            notebook_id=None if doc_clean else notebook_id,
            doc_id=doc_clean or None,
            limit=10,
        )
        for h in db_hits.get("hits") or []:
            book_hits.append(
                {
                    "doc_id": h["doc_id"],
                    "title": h["doc_title"],
                    "doc_title": h["doc_title"],
                    "page": int(h["page_start"] or 1),
                    "snippet": h["snippet"],
                    "matched_refs": h.get("matched_refs") or [],
                    "verified": True,
                }
            )
            for mr in h.get("matched_refs") or []:
                if mr not in scriptures_pool:
                    scriptures_pool.append(mr)

    if blueprint:
        for sc in blueprint.get("scripture_index") or []:
            p = parse_scripture_ref(str(sc))
            canon = p["canonical"] if p else str(sc)
            if canon and canon not in scriptures_pool:
                scriptures_pool.append(canon)
        for q in (blueprint.get("key_quotes") or [])[:4]:
            if isinstance(q, dict) and q.get("quote"):
                b_title = str(blueprint.get("book_title") or (doc_meta or {}).get("title", ""))
                book_hits.append(
                    {
                        "doc_id": doc_clean,
                        "title": b_title,
                        "doc_title": b_title,
                        "page": int(q.get("page") or 1),
                        "snippet": str(q["quote"])[:200],
                        "matched_refs": extract_scriptures(str(q["quote"]), limit=4, normalize=True),
                        "verified": True,
                    }
                )

    if ref_clean and not parsed_ref and doc_clean:
        for h in cross_search_books(db, [doc_clean], ref_clean, top_k=5):
            book_hits.append(
                {
                    "doc_id": h["doc_id"],
                    "title": h["book_title"],
                    "doc_title": h["book_title"],
                    "page": int(h["page"] or 1),
                    "snippet": h["snippet"],
                    "matched_refs": extract_scriptures(h["snippet"], limit=4, normalize=True),
                    "verified": True,
                }
            )

    # Deduplicate book hits by (doc_id, page)
    dedup_book_hits: list[dict[str, Any]] = []
    seen_bp: set[tuple[str, int]] = set()
    for bh in book_hits:
        key = (str(bh.get("doc_id") or ""), int(bh.get("page") or 1))
        if key in seen_bp:
            continue
        seen_bp.add(key)
        dedup_book_hits.append(bh)

    # Verify book hits against actual SQLite pages (zero-hallucination guard)
    if dedup_book_hits:
        synth_blocks = [
            {
                "id": f"tp_{idx}",
                "type": "quote",
                "title": bh["doc_title"],
                "body": "",
                "quote": bh["snippet"],
                "citations": [
                    {
                        "doc_id": bh["doc_id"],
                        "book_title": bh["doc_title"],
                        "page": bh["page"],
                        "excerpt": bh["snippet"][:180],
                    }
                ],
            }
            for idx, bh in enumerate(dedup_book_hits)
            if bh.get("doc_id")
        ]
        if synth_blocks:
            checked = verify_block_citations(
                db,
                synth_blocks,
                list({b["citations"][0]["doc_id"] for b in synth_blocks}),
                default_doc_id=doc_clean,
            )
            ver_map = {
                (b["citations"][0]["doc_id"], b["citations"][0]["page"]): bool(b["citations"][0].get("verified"))
                for b in checked
                if b.get("citations")
            }
            for bh in dedup_book_hits:
                if bh.get("doc_id"):
                    bh["verified"] = ver_map.get((bh["doc_id"], bh["page"]), bh["verified"])

    # Pillar 2: Canonical 66-book Scripture list
    canonical_scriptures = sort_scriptures_canonically(scriptures_pool)[:16]

    # Pillar 3a: Polity / Constitution / Bylaw hits
    query_for_polity = " ".join(
        p for p in (
            ref_clean,
            parsed_ref["book"] if parsed_ref else "",
            (blueprint or {}).get("core_thesis", "")[:80],
            (doc_meta or {}).get("title", ""),
        )
        if p
    ).strip() or "교회 헌법 정관 직분"

    polity_hits: list[dict[str, Any]] = []
    try:
        ret = retrieve(db, notebook_id, query_for_polity, None, top_k=5)
        for ch in ret.chunks[:5]:
            if doc_clean and ch.get("doc_id") == doc_clean and len(ret.chunks) > 1:
                continue
            p_title = str(ch.get("doc_title") or "")
            p_snip = re.sub(r"\s+", " ", str(ch.get("content") or "")).strip()[:220]
            polity_hits.append(
                {
                    "doc_id": str(ch.get("doc_id") or ""),
                    "title": p_title,
                    "doc_title": p_title,
                    "heading": str(ch.get("heading") or ch.get("section_path") or ""),
                    "page": int(ch.get("page_start") or 1),
                    "snippet": p_snip,
                    "excerpt": p_snip,
                    "verified": True,
                }
            )
    except Exception:
        polity_hits = []

    # Pillar 3b: Public Resolution Precedents
    q_tokens = [
        t.lower()
        for t in re.findall(r"[가-힣A-Za-z0-9]{2,}", query_for_polity)
        if len(t) >= 2
    ][:8]
    resolutions = _safe_list_resolutions(meeting_store, q_tokens)

    # Pillar 3c: Verified Hymns
    hymn_query = " ".join(
        p for p in (
            ref_clean,
            " ".join(bh.get("snippet", "")[:80] for bh in dedup_book_hits[:2]),
            " ".join(ph.get("excerpt", "")[:80] for ph in polity_hits[:2]),
            (blueprint or {}).get("core_thesis", ""),
        )
        if p
    )
    hymns = recommend_verified_hymns(
        hymn_query,
        audience="discipleship",
        custom_hymns=lecture_store.list_custom_hymns(),
        top_k=4,
    )

    # Assemble Unified Graph (nodes & edges)
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    seen_node_ids: set[str] = set()

    def _add_node(nid: str, pillar: str, label: str, meta: dict[str, Any] | None = None) -> None:
        if nid in seen_node_ids:
            return
        seen_node_ids.add(nid)
        nodes.append({"id": nid, "pillar": pillar, "label": label, **(meta or {})})

    primary_scripture_nid = ""
    for sc in canonical_scriptures[:6]:
        nid = f"sc:{sc}"
        if not primary_scripture_nid:
            primary_scripture_nid = nid
        _add_node(nid, "scripture", sc, {"canonical": sc})

    for bh in dedup_book_hits[:6]:
        nid = f"book:{bh['doc_id']}:p{bh['page']}"
        _add_node(nid, "book", f"{bh['doc_title']} p.{bh['page']}", bh)
        if primary_scripture_nid:
            edges.append({"source": nid, "target": primary_scripture_nid, "relation": "cites"})
        for mr in bh.get("matched_refs") or []:
            sc_nid = f"sc:{mr}"
            if sc_nid in seen_node_ids and sc_nid != primary_scripture_nid:
                edges.append({"source": nid, "target": sc_nid, "relation": "cites"})

    for ph in polity_hits[:5]:
        nid = f"polity:{ph['doc_id']}:p{ph['page']}"
        _add_node(nid, "polity", f"{ph['doc_title']} p.{ph['page']}", ph)
        if primary_scripture_nid:
            edges.append({"source": primary_scripture_nid, "target": nid, "relation": "supports"})
        for bh in dedup_book_hits[:2]:
            edges.append({"source": f"book:{bh['doc_id']}:p{bh['page']}", "target": nid, "relation": "aligns_with"})

    for res in resolutions[:4]:
        nid = f"res:{res['id']}"
        _add_node(nid, "resolution", f"{res['title']} ({res['meeting_date']})", res)
        for ph in polity_hits[:2]:
            edges.append({"source": nid, "target": f"polity:{ph['doc_id']}:p{ph['page']}", "relation": "applies_to"})

    for hm in hymns[:4]:
        lbl = f"새찬송가 {hm['number']}장 {hm['title']}" if hm.get("number") else hm["title"]
        nid = f"hymn:{hm.get('number') or hm['title']}"
        _add_node(nid, "hymn", lbl, {"kind": hm.get("kind"), "timing": hm.get("timing"), "verified": True})
        if primary_scripture_nid:
            edges.append({"source": primary_scripture_nid, "target": nid, "relation": "harmonizes_with"})

    scripture_items: list[dict[str, Any]] = []
    for sc in canonical_scriptures:
        sp = parse_scripture_ref(sc)
        scripture_items.append(
            {
                "ref": sc,
                "canonical": sc,
                "testament": sp["testament"] if sp else "",
                "text": "",
            }
        )

    return {
        "query": {"ref": ref_clean, "doc_id": doc_clean},
        "scripture": scripture_items,
        "scripture_ref": parsed_ref,
        "scriptures": canonical_scriptures,
        "book_hits": dedup_book_hits,
        "polity_hits": polity_hits,
        "resolutions": resolutions,
        "hymns": hymns,
        "nodes": nodes,
        "edges": edges,
    }


def transpile_policy_to_pulpit(
    db: Database,
    std_store: StandardizationStore,
    lecture_store: LectureStore,
    meeting_store: MeetingStore,
    *,
    pub_id: str = "",
    doc_id: str = "",
    meeting_id: str = "",
    target_audience: str = "officer_training",
    duration_minutes: int = 40,
    owner_id: str = "",
    owner_label: str = "교역자",
) -> dict[str, Any]:
    """Flagship #3: Transpile a governance publication, bylaw doc, or resolution into a complete teaching & onboarding kit."""
    pub = std_store.get_publication(pub_id) if pub_id else None
    if pub_id and not pub:
        raise ValueError("표준 편찬 규정집(pub_id)을 찾을 수 없습니다.")

    eff_doc_id = (doc_id or (pub.get("published_doc_id") if pub else "") or "").strip()
    doc = db.get_document(eff_doc_id) if eff_doc_id else None
    if doc_id and not doc:
        raise ValueError("대상 문서(doc_id)를 찾을 수 없습니다.")

    meeting = meeting_store.get_meeting(meeting_id) if meeting_id else None
    if meeting_id and not meeting:
        raise ValueError("결의록(meeting_id)을 찾을 수 없습니다.")
    if meeting and str(meeting.get("resolution_visibility") or "public") == "admin_only":
        raise ValueError("비공개(admin_only) 회의록·결의는 강단/교재로 자동 번역할 수 없습니다.")

    if not pub and not doc and not meeting:
        raise ValueError("변환할 기준 자료(pub_id, doc_id, meeting_id 중 하나 이상)를 지정하세요.")

    aud_preset = _AUDIENCE_MAP.get(target_audience, "discipleship")
    aud_ko = _AUDIENCE_LABEL.get(target_audience, "성도 및 제직")
    dur = max(15, min(180, int(duration_minutes or 40)))

    # Collect raw source material + clauses + checklists + forms
    source_parts: list[str] = []
    clause_entries: list[dict[str, Any]] = []
    checklist_items: list[str] = []
    form_titles: list[str] = []
    source_title = ""
    doc_pages: list[dict[str, Any]] = []

    if pub:
        source_title = str(pub.get("title") or "표준 규정집")
        ms = pub.get("manuscript") or {}
        if ms.get("executive_summary"):
            source_parts.append(str(ms["executive_summary"]))
        for ch in ms.get("chapters") or []:
            if not isinstance(ch, dict):
                continue
            for art in ch.get("articles") or []:
                if not isinstance(art, dict):
                    continue
                anum = str(art.get("number") or "").strip()
                atitle = str(art.get("title") or "").strip()
                abody = str(art.get("body") or "").strip()
                hdr = f"{anum} {atitle}".strip() or str(ch.get("title") or "조항")
                if abody:
                    clause_entries.append({"title": hdr, "body": abody, "page": 1, "doc_id": eff_doc_id})
                    source_parts.append(f"{hdr}: {abody}")
        for chk in ms.get("checklists") or []:
            if isinstance(chk, dict):
                for it in chk.get("items") or []:
                    if str(it).strip():
                        checklist_items.append(str(it).strip())
                        source_parts.append(str(it).strip())
        for fm in ms.get("standard_forms") or []:
            if isinstance(fm, dict) and fm.get("title"):
                form_titles.append(str(fm["title"]).strip())

    if doc:
        if not source_title:
            source_title = str(doc.get("title") or "교회 규정")
        with db.connect() as conn:
            rows = conn.execute(
                "SELECT page_no, text FROM pages WHERE doc_id = ? ORDER BY page_no ASC",
                (eff_doc_id,),
            ).fetchall()
        doc_pages = [{"page_no": int(r["page_no"]), "text": strip_indesign_slugs(str(r["text"] or ""))} for r in rows]
        for p in doc_pages[:12]:
            txt = p["text"].strip()
            if not txt:
                continue
            source_parts.append(txt)
            # Split into articles if present
            art_matches = list(re.finditer(r"(?m)^(제\s*\d{1,3}\s*조[^\n]{0,60})", txt))
            if art_matches and not clause_entries:
                for idx_m, m in enumerate(art_matches[:6]):
                    start = m.end()
                    end = art_matches[idx_m + 1].start() if idx_m + 1 < len(art_matches) else min(len(txt), start + 350)
                    body_seg = re.sub(r"\s+", " ", txt[start:end]).strip()
                    if body_seg:
                        clause_entries.append(
                            {"title": m.group(1).strip(), "body": body_seg[:320], "page": p["page_no"], "doc_id": eff_doc_id}
                        )
            elif not clause_entries and len(clause_entries) < 4:
                first_para = re.sub(r"\s+", " ", txt).strip()[:280]
                clause_entries.append(
                    {"title": f"{doc['title']} (p.{p['page_no']})", "body": first_para, "page": p["page_no"], "doc_id": eff_doc_id}
                )

    if meeting:
        if not source_title:
            source_title = str(meeting.get("title") or f"{meeting.get('meeting_type', '당회')} 결의")
        qa_status = str((meeting.get("quorum_audit") or {}).get("status") or "")
        mtg_hdr = (
            f"{meeting.get('meeting_date', '')} {meeting.get('meeting_type', '')} "
            f"(재적 {meeting.get('total_members', 0)}명 / 출석 {meeting.get('present_members', 0)}명, {qa_status})"
        ).strip()
        source_parts.append(mtg_hdr)
        for idx_ag, ag in enumerate(meeting.get("agenda") or [], start=1):
            if not isinstance(ag, dict):
                continue
            res_txt = str(ag.get("resolution") or ag.get("summary") or "").strip()
            ag_title = str(ag.get("title") or f"안건 {idx_ag}").strip()
            if res_txt:
                clause_entries.append(
                    {"title": f"결의 안건 {idx_ag}. {ag_title}", "body": res_txt, "page": 1, "doc_id": eff_doc_id}
                )
                source_parts.append(f"{ag_title}: {res_txt}")

    full_source_text = "\n".join(source_parts).strip()
    source_nums = _extract_numeric_tokens(full_source_text)
    num_summary = ", ".join(source_nums[:8]) if source_nums else "문서 원문 기준 준수"

    # Extract canonical scriptures from source or map stewardship/order principle
    found_scriptures = extract_scriptures(full_source_text, limit=4, normalize=True)
    if not found_scriptures:
        found_scriptures = ["고린도전서 14:40", "베드로전서 4:10"]

    blocks: list[dict[str, Any]] = []
    # 1. Core Thesis (conclusion-first + exact numeric limits preserved)
    thesis_body = polish_korean_prose(
        f"'{source_title}'의 핵심 기준을 {aud_ko} 현장에서 즉시 이해하고 실천하도록 정리한 강의·온보딩 안내입니다.\n"
        f"• 핵심 기준·수치: {num_summary}\n"
        + (f"• 연계 표준 서식: {', '.join(form_titles[:4])}\n" if form_titles else "")
        + "• 모든 절차와 기한·정족수 수치는 원문 기준을 그대로 유지합니다.",
        kind="lecture_body",
    )
    thesis_cites = (
        [{"doc_id": eff_doc_id, "book_title": doc["title"], "page": 1, "excerpt": clause_entries[0]["body"][:180] if clause_entries else "", "verified": False}]
        if eff_doc_id and doc
        else []
    )
    blocks.append(
        {
            "id": f"blk_{uuid.uuid4().hex[:10]}",
            "type": "thesis",
            "order": len(blocks),
            "title": f"핵심 취지 · {source_title}",
            "body": thesis_body,
            "quote": "",
            "minutes": max(5, dur // 5),
            "citations": thesis_cites,
            "origin": "book_quote",
            "locked_by_human": False,
            "private": False,
        }
    )

    # 2. Scripture Anchor (strictly canonical ref only, zero fabricated verse text)
    blocks.append(
        {
            "id": f"blk_{uuid.uuid4().hex[:10]}",
            "type": "scripture",
            "order": len(blocks),
            "title": f"말씀 기초 · {', '.join(found_scriptures[:2])}",
            "body": f"교회 질서와 청지기 사역의 성경적 근거 본문({', '.join(found_scriptures[:2])})을 함께 묵상하고 행정 규정과의 연결점을 나눕니다.",
            "quote": "",
            "minutes": 5,
            "citations": [],
            "origin": "book_quote",
            "locked_by_human": False,
            "private": False,
        }
    )

    # 3. Clause / Resolution Evidence Blocks
    for idx_c, cl in enumerate(clause_entries[:4], start=1):
        cites = []
        if cl.get("doc_id") and doc:
            cites.append(
                {
                    "doc_id": cl["doc_id"],
                    "book_title": doc["title"],
                    "page": int(cl.get("page") or 1),
                    "excerpt": cl["body"][:180],
                    "verified": False,
                }
            )
        blocks.append(
            {
                "id": f"blk_{uuid.uuid4().hex[:10]}",
                "type": "quote",
                "order": len(blocks),
                "title": f"규정·결의 핵심 {idx_c} · {cl['title'][:45]}",
                "body": polish_korean_prose(
                    f"[{cl['title']}] 현장에서 자주 놓치기 쉬운 기한·승인권자·적용 범위를 정확히 확인하고 동일하게 적용합니다.",
                    kind="lecture_body",
                ),
                "quote": cl["body"][:260],
                "minutes": max(6, dur // 5),
                "citations": cites,
                "origin": "book_quote",
                "locked_by_human": False,
                "private": False,
            }
        )

    # 4. Discussion / Q&A Block
    blocks.append(
        {
            "id": f"blk_{uuid.uuid4().hex[:10]}",
            "type": "discussion",
            "order": len(blocks),
            "title": "현장 적용 토의 · Q&A 점검",
            "body": (
                f"Q1. '{source_title}' 기준({num_summary})을 우리 부서 일정에 적용할 때 가장 먼저 정비해야 할 절차는 무엇입니까?\n"
                "Q2. 예외 단서나 상위 규정 확인이 필요할 때 누구에게 어떤 서식으로 보고해야 합니까?"
            ),
            "quote": "",
            "minutes": max(6, dur // 6),
            "citations": [],
            "origin": "ai_draft",
            "locked_by_human": False,
            "private": False,
        }
    )

    # 5. Onboarding Checklist / Application Block (explicitly preserving missing numeric tokens if any)
    preserved_check = _verify_numeric_precision(full_source_text, blocks)
    extra_num_line = (
        f"☐ 핵심 기준 재확인: {', '.join(preserved_check['missing_tokens'][:6])}\n"
        if preserved_check["missing_tokens"]
        else ""
    )
    chk_lines = [f"☐ {it}" for it in checklist_items[:4]]
    if not chk_lines:
        chk_lines = [
            f"☐ '{source_title}' 핵심 수치({num_summary})와 결재선을 부서 안내표에 반영하기",
            "☐ 관련 표준 서식 양식 및 제출 기한을 사전에 공지하기",
            "☐ 신규 사역자·직분자 오리엔테이션 체크리스트 서명 및 보관하기",
        ]
    blocks.append(
        {
            "id": f"blk_{uuid.uuid4().hex[:10]}",
            "type": "application",
            "order": len(blocks),
            "title": f"{aud_ko} 실천 · 온보딩 체크리스트",
            "body": extra_num_line + "\n".join(chk_lines),
            "quote": "",
            "minutes": max(5, dur // 6),
            "citations": [],
            "origin": "book_quote",
            "locked_by_human": False,
            "private": False,
        }
    )

    # Verify all citations against SQLite pages (zero hallucination)
    norm_blocks = normalize_blocks(blocks)
    if eff_doc_id and doc:
        norm_blocks = verify_block_citations(db, norm_blocks, [eff_doc_id], default_doc_id=eff_doc_id)

    # Guarantee zero private_note blocks
    norm_blocks = strip_private_blocks(norm_blocks)

    hymns = recommend_verified_hymns(
        f"{source_title} 교회 질서 직분 청지기 섬김",
        audience=aud_preset,
        custom_hymns=lecture_store.list_custom_hymns(),
        top_k=3,
    )

    plan_title = f"[행정→강단] {source_title}"
    subtitle = f"{aud_ko} 맞춤 교육·온보딩 키트 ({dur}분)"
    page_end = max(1, len(doc_pages)) if doc_pages else 1

    plan_draft: dict[str, Any] = {
        "doc_id": eff_doc_id,
        "doc_title": doc["title"] if doc else source_title,
        "bound_docs": [{"doc_id": eff_doc_id, "title": doc["title"]}] if doc else [],
        "title": plan_title,
        "subtitle": subtitle,
        "prep_mode": "fast_draft",
        "lecture_mode": "expository",
        "density": "pulpit_spoken",
        "audience_preset": aud_preset,
        "duration_minutes": dur,
        "page_start": 1,
        "page_end": page_end,
        "chapter_title": source_title,
        "author_intent_note": f"'{source_title}'의 핵심 조항({num_summary})을 정확히 전달하고 실무 온보딩 체크리스트로 연결합니다.",
        "blocks": norm_blocks,
        "hymns": hymns,
        "status": "draft",
        "owner_id": owner_id,
        "owner_label": owner_label,
        "ai_engine": "policy_transpiler",
        "drift_status": "verified",
        "source_pub_id": pub_id,
    }
    aux = derive_aux_from_blocks(plan_draft)
    plan_draft.update(aux)

    # Enforce compact 5-line KakaoTalk notice
    kakao_cards = build_kakao_notice_v2(plan_draft)
    pre_lines = [ln.strip() for ln in kakao_cards["pre_notice"].splitlines() if ln.strip()][:5]
    post_lines = [ln.strip() for ln in kakao_cards["post_review"].splitlines() if ln.strip()][:5]
    kakao_cards = {
        "pre_notice": "\n".join(pre_lines),
        "post_review": "\n".join(post_lines),
    }
    plan_draft["kakao_cards"] = kakao_cards

    numeric_report = _verify_numeric_precision(full_source_text, norm_blocks)
    quality_report = evaluate_deliverable_quality("lecture", {"plan": plan_draft})
    plan_draft["quality_report"] = quality_report

    saved_plan = lecture_store.create_plan(plan_draft)

    # Generate offline deliverable kit files cleanly (strictly private_note=False)
    pptx_path = export_lecture_pptx(saved_plan, theme="academy_grid", include_private_notes=False)
    ws_docx_path = export_lecture_docx(saved_plan, variant="student_worksheet", theme="academy_workbook")
    onb_hwpx_path = export_lecture_hwpx(saved_plan, variant="group_guide", theme="academy_workbook")
    onb_docx_path = export_lecture_docx(saved_plan, variant="group_guide", theme="academy_workbook")
    card_svg_path = export_card_news_svg(saved_plan, preset_id="promo_poster", style_id="swiss_line")
    card_png_path = export_infographic_png(saved_plan, template_id="academy_quadrant", palette_id="navy")

    return {
        "plan": saved_plan,
        "source": {
            "pub_id": pub_id,
            "doc_id": eff_doc_id,
            "meeting_id": meeting_id,
            "title": source_title,
        },
        "numeric_precision": numeric_report,
        "quality_report": quality_report,
        "kakao_notice": kakao_cards,
        "generated_outputs": {
            "pptx_path": str(pptx_path),
            "worksheet_docx_path": str(ws_docx_path),
            "onboarding_hwpx_path": str(onb_hwpx_path),
            "onboarding_docx_path": str(onb_docx_path),
            "card_news_svg_path": str(card_svg_path),
            "card_news_png_path": str(card_png_path),
            "download_urls": {
                "pptx": f"/api/lecture/plans/{saved_plan['id']}/export/pptx?theme=academy_grid",
                "worksheet_docx": f"/api/lecture/plans/{saved_plan['id']}/export/docx?variant=student_worksheet",
                "onboarding_hwpx": f"/api/lecture/plans/{saved_plan['id']}/export/hwpx?variant=group_guide",
                "onboarding_docx": f"/api/lecture/plans/{saved_plan['id']}/export/docx?variant=group_guide",
                "card_news_png": f"/api/lecture/plans/{saved_plan['id']}/export/png?theme=academy_quadrant",
                "kakao": f"/api/lecture/plans/{saved_plan['id']}/kakao",
            },
        },
    }
