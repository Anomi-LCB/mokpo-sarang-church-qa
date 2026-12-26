"""Constitutional Blast-Radius Graph, Ripple Alert & 5-Tuple Deontic Linter (Flagship #1)."""
from __future__ import annotations

import json
import re
from typing import Any

from core.config import DEFAULT_NOTEBOOK_ID
from core.database import Database
from core.lecture_store import LectureStore
from core.meeting_os import MeetingStore
from core.retriever import retrieve
from core.std_store import StandardizationStore

_AUTHORITY_RANKS: list[tuple[str, int]] = [
    ("총회", 100),
    ("노회", 90),
    ("공동의회", 80),
    ("당회", 70),
    ("당회장", 65),
    ("담임목사", 65),
    ("제직회", 60),
    ("재정부장", 45),
    ("재정부", 42),
    ("지도교역자", 40),
    ("위원장", 38),
    ("부장", 35),
    ("부서장", 35),
    ("총무", 25),
    ("간사", 20),
    ("담당자", 15),
    ("소위원회", 15),
]

_ACTION_TARGETS: tuple[str, ...] = (
    "정관", "시행세칙", "위임전결", "결재", "승인", "허락", "의결", "지출", "예산", "결산",
    "처분", "매각", "취득", "청빙", "임직", "위임", "징계", "권징", "치리", "휴직", "복직",
    "배차", "차량", "대관", "장학", "후원", "감사", "보고", "신청", "청원", "공고",
)

_NUM_UNIT_RE = re.compile(
    r"(\d+(?:,\d{3})*(?:\.\d+)?)\s*(억\s*원|만\s*원|원|개월|일|년|주|%|명|호|회)"
)
_QUORUM_RE = re.compile(r"(만장일치|3분의\s*2|2/3|재적\s*과반수|출석\s*과반수|과반수)")
_PROVISO_RE = re.compile(r"(?:다만|단)\s*[,:]?\s*([^.\n]{4,160})")
_REF_RE = re.compile(r"(제\s*\d{1,3}\s*조(?:\s*의\s*\d+)?|별표\s*\d*|부칙)")


def extract_deontic_5tuple(text: str) -> dict[str, Any]:
    """Extract (authority, action_target, numeric_limit, quorum_rule, exception_proviso) 5-tuple from Korean legal text."""
    t = text or ""
    auths: list[tuple[str, int]] = []
    for name, rank in _AUTHORITY_RANKS:
        if name in t:
            # Avoid matching "당회" solely from "당회장"
            if name == "당회" and "당회장" in t and not re.search(r"당회(?!장)", t):
                continue
            auths.append((name, rank))
    auths.sort(key=lambda x: x[1], reverse=True)

    actions = [act for act in _ACTION_TARGETS if act in t]

    nums_by_unit: dict[str, set[str]] = {}
    numeric_limits: list[str] = []
    for m in _NUM_UNIT_RE.finditer(t):
        num_val = m.group(1).replace(",", "").strip()
        unit = re.sub(r"\s+", "", m.group(2))
        token = f"{num_val}{unit}"
        nums_by_unit.setdefault(unit, set()).add(num_val)
        if token not in numeric_limits:
            numeric_limits.append(token)

    quorums = [re.sub(r"\s+", "", m.group(1)).replace("3분의2", "2/3") for m in _QUORUM_RE.finditer(t)]
    quorums = list(dict.fromkeys(quorums))

    prov_m = _PROVISO_RE.search(t)
    proviso = prov_m.group(1).strip() if prov_m else ""

    return {
        "authority": [a[0] for a in auths],
        "authority_max_rank": auths[0][1] if auths else 0,
        "action_target": actions,
        "numeric_limit": numeric_limits,
        "nums_by_unit": {k: sorted(v) for k, v in nums_by_unit.items()},
        "quorum_rule": quorums,
        "exception_proviso": proviso,
    }


def lint_deontic_clauses(
    clauses: list[dict[str, Any]],
    hierarchy_corpus: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """5-Tuple Deontic Linter detecting downward delegation, deadline/amount conflicts, quorum mismatches, and missing provisos."""
    warnings: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str, str]] = set()

    sup_entries: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for h in hierarchy_corpus:
        htext = str(h.get("parent_content") or h.get("content") or "").strip()
        if not htext:
            continue
        sup_entries.append((h, extract_deontic_5tuple(htext)))

    for idx, cl in enumerate(clauses, start=1):
        label = str(
            cl.get("label")
            or f"{cl.get('number', '')} {cl.get('title', '')}".strip()
            or f"조항 {idx}"
        ).strip()
        body = "\n".join(
            str(x)
            for x in (
                cl.get("title") or "",
                cl.get("body") or "",
                cl.get("text") or "",
                cl.get("content") or "",
                " ".join(str(p) for p in (cl.get("points") or [])),
            )
            if x
        ).strip()
        if not body:
            continue

        c_tup = extract_deontic_5tuple(body)
        c_actions = set(c_tup["action_target"])
        c_refs = {re.sub(r"\s+", "", m.group(1)) for m in _REF_RE.finditer(f"{label} {body}")}

        for sup_raw, s_tup in sup_entries:
            s_actions = set(s_tup["action_target"])
            shared_actions = c_actions & s_actions
            sup_heading = str(sup_raw.get("heading") or sup_raw.get("section_path") or "")
            sup_refs = {re.sub(r"\s+", "", m.group(1)) for m in _REF_RE.finditer(f"{sup_heading} {sup_raw.get('content', '')}")}
            if not shared_actions and not (c_refs & sup_refs):
                continue

            sup_src = f"{sup_raw.get('doc_title', '상위 법규')} (p.{sup_raw.get('page_start', 1)})"

            # 1. Downward delegation check (requires high governance body >= 60, draft uses lower <= 45 without higher)
            s_rank = s_tup["authority_max_rank"]
            c_rank = c_tup["authority_max_rank"]
            if s_rank >= 60 and 0 < c_rank < s_rank:
                sup_top = s_tup["authority"][0]
                cur_top = c_tup["authority"][0]
                if sup_top not in body:
                    k = (label, "downward_delegation", sup_top)
                    if k not in seen_keys:
                        seen_keys.add(k)
                        warnings.append(
                            {
                                "severity": "high",
                                "kind": "downward_delegation",
                                "clause_label": label,
                                "superior_source": sup_src,
                                "tuple_5": {
                                    "authority": c_tup["authority"],
                                    "action_target": c_tup["action_target"],
                                    "numeric_limit": c_tup["numeric_limit"],
                                    "quorum_rule": c_tup["quorum_rule"],
                                    "exception_proviso": c_tup["exception_proviso"],
                                },
                                "message": (
                                    f"하향 위임 충돌: 상위 규정({sup_src})은 '{sup_top}' 권한을 요구하나, "
                                    f"초안은 하위 주체('{cur_top}')만으로 규정하고 있습니다."
                                ),
                            }
                        )

            # 2. Numeric/deadline limit conflicts on shared units
            for unit, c_vals in c_tup["nums_by_unit"].items():
                s_vals = s_tup["nums_by_unit"].get(unit)
                if s_vals and set(c_vals) != set(s_vals) and not (set(c_vals) & set(s_vals)):
                    k = (label, "numeric_conflict", f"{unit}:{','.join(s_vals)}")
                    if k not in seen_keys:
                        seen_keys.add(k)
                        warnings.append(
                            {
                                "severity": "high",
                                "kind": "numeric_conflict",
                                "clause_label": label,
                                "superior_source": sup_src,
                                "tuple_5": {
                                    "authority": c_tup["authority"],
                                    "action_target": c_tup["action_target"],
                                    "numeric_limit": c_tup["numeric_limit"],
                                    "quorum_rule": c_tup["quorum_rule"],
                                    "exception_proviso": c_tup["exception_proviso"],
                                },
                                "message": (
                                    f"기한·수치 불일치({unit}): 상위 규정({', '.join(v + unit for v in s_vals)}) vs "
                                    f"초안({', '.join(v + unit for v in c_vals)})."
                                ),
                            }
                        )

            # 3. Quorum rule mismatch
            if s_tup["quorum_rule"] and c_tup["quorum_rule"]:
                if not (set(s_tup["quorum_rule"]) & set(c_tup["quorum_rule"])):
                    k = (label, "quorum_conflict", ",".join(s_tup["quorum_rule"]))
                    if k not in seen_keys:
                        seen_keys.add(k)
                        warnings.append(
                            {
                                "severity": "high",
                                "kind": "quorum_conflict",
                                "clause_label": label,
                                "superior_source": sup_src,
                                "tuple_5": {
                                    "authority": c_tup["authority"],
                                    "action_target": c_tup["action_target"],
                                    "numeric_limit": c_tup["numeric_limit"],
                                    "quorum_rule": c_tup["quorum_rule"],
                                    "exception_proviso": c_tup["exception_proviso"],
                                },
                                "message": (
                                    f"정족수 기준 충돌: 상위 규정({', '.join(s_tup['quorum_rule'])}) vs "
                                    f"초안({', '.join(c_tup['quorum_rule'])})."
                                ),
                            }
                        )

            # 4. Missing exception proviso
            if s_tup["exception_proviso"] and not c_tup["exception_proviso"] and len(shared_actions) >= 1:
                k = (label, "missing_proviso", sup_src)
                if k not in seen_keys:
                    seen_keys.add(k)
                    warnings.append(
                        {
                            "severity": "medium",
                            "kind": "missing_proviso",
                            "clause_label": label,
                            "superior_source": sup_src,
                            "tuple_5": {
                                "authority": c_tup["authority"],
                                "action_target": c_tup["action_target"],
                                "numeric_limit": c_tup["numeric_limit"],
                                "quorum_rule": c_tup["quorum_rule"],
                                "exception_proviso": c_tup["exception_proviso"],
                            },
                            "message": (
                                f"예외 단서 누락 권고: 상위 규정({sup_src})에 '다만, {s_tup['exception_proviso'][:60]}' "
                                f"단서가 존재합니다."
                            ),
                        }
                    )

    return warnings


def _normalize_clauses_input(
    db: Database,
    std_store: StandardizationStore,
    *,
    doc_id: str = "",
    board_id: str = "",
    edited_clauses: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None, dict[str, Any] | None]:
    doc = db.get_document(doc_id) if doc_id else None
    board = std_store.get_board(board_id) if board_id else None
    clauses: list[dict[str, Any]] = []

    if edited_clauses:
        for idx, c in enumerate(edited_clauses, start=1):
            if isinstance(c, dict):
                clauses.append(c)
            elif isinstance(c, str) and c.strip():
                clauses.append({"number": f"조항 {idx}", "title": "", "body": c.strip()})
        return clauses, doc, board

    if board:
        pub = std_store.get_latest_publication(board_id)
        if pub and isinstance(pub.get("manuscript"), dict):
            for ch in pub["manuscript"].get("chapters") or []:
                for art in ch.get("articles") or []:
                    if isinstance(art, dict):
                        clauses.append(art)
        if not clauses:
            for prop in std_store.list_proposals(board_id):
                for opt in prop.get("options") or []:
                    clauses.append({"title": f"{prop['cluster_title']} ({opt.get('label', '')})", "body": opt.get("content_md", "")})
        if not clauses:
            for sub in std_store.list_submissions(board_id, include_archived=False)[:20]:
                clauses.append({"title": sub.get("title", ""), "body": (sub.get("extracted_text") or sub.get("notes") or "")[:1500]})

    if doc and not clauses:
        with db.connect() as conn:
            rows = conn.execute(
                "SELECT id, heading, section_path, content, page_start FROM chunks WHERE doc_id = ? ORDER BY page_start ASC, id ASC LIMIT 60",
                (doc_id,),
            ).fetchall()
        for r in rows:
            clauses.append({"title": str(r["heading"] or r["section_path"] or ""), "body": str(r["content"] or "")})

    return clauses, doc, board


def analyze_blast_radius(
    db: Database,
    std_store: StandardizationStore,
    lecture_store: LectureStore,
    meeting_store: MeetingStore,
    *,
    doc_id: str = "",
    board_id: str = "",
    edited_clauses: list[dict[str, Any]] | None = None,
    viewer_owner_id: str = "",
    viewer_is_admin: bool = False,
    viewer_group_ids: set[str] | None = None,
    notebook_id: str = DEFAULT_NOTEBOOK_ID,
) -> dict[str, Any]:
    """Traverse reverse chunk_refs, FTS5 suspects, forms, boards, meetings, and lectures with group privacy masking."""
    clauses, doc, board = _normalize_clauses_input(
        db,
        std_store,
        doc_id=doc_id,
        board_id=board_id,
        edited_clauses=edited_clauses,
    )
    eff_nb_id = (doc.get("notebook_id") if doc else None) or notebook_id or DEFAULT_NOTEBOOK_ID
    viewer_groups = set(viewer_group_ids or set())

    blob_parts: list[str] = []
    if doc:
        blob_parts.append(str(doc.get("title") or ""))
        blob_parts.append(str(doc.get("category") or ""))
    if board:
        blob_parts.append(str(board.get("title") or ""))
        blob_parts.append(str(board.get("category") or ""))
    for cl in clauses:
        blob_parts.append(f"{cl.get('number', '')} {cl.get('title', '')} {cl.get('body', '')} {cl.get('text', '')} {cl.get('content', '')}")
    combined_blob = "\n".join(blob_parts)

    extracted_refs = list(
        dict.fromkeys(re.sub(r"\s+", "", m.group(1)) for m in _REF_RE.finditer(combined_blob))
    )
    keywords = [
        t
        for t in dict.fromkeys(re.findall(r"[가-힣A-Za-z0-9]{2,}", combined_blob))
        if t not in {"규정", "한다", "하여야", "한다.", "경우", "사항", "조항", "기준", "대한", "관련"}
    ][:24]

    # 1. Tier 1: Confirmed Reverse References via chunk_refs
    confirmed_refs: list[dict[str, Any]] = []
    confirmed_chunk_ids: set[int] = set()
    with db.connect() as conn:
        if extracted_refs:
            ph = ",".join("?" for _ in extracted_refs)
            rows = conn.execute(
                f"""
                SELECT cr.source_chunk_id, cr.doc_id, cr.ref_type, cr.ref_target, cr.target_doc_hint, cr.is_proviso,
                       c.page_start, c.heading, c.section_path, c.content, d.title AS doc_title
                FROM chunk_refs cr
                JOIN chunks c ON c.id = cr.source_chunk_id
                JOIN documents d ON d.id = cr.doc_id
                WHERE cr.notebook_id = ?
                  AND (REPLACE(cr.ref_target, ' ', '') IN ({ph}) OR cr.ref_target IN ({ph}))
                LIMIT 40
                """,
                [eff_nb_id, *extracted_refs, *extracted_refs],
            ).fetchall()
            for r in rows:
                if doc_id and str(r["doc_id"]) == doc_id:
                    continue
                cid = int(r["source_chunk_id"])
                if cid in confirmed_chunk_ids:
                    continue
                confirmed_chunk_ids.add(cid)
                confirmed_refs.append(
                    {
                        "tier": "confirmed_ref",
                        "chunk_id": cid,
                        "doc_id": str(r["doc_id"]),
                        "doc_title": str(r["doc_title"]),
                        "page": int(r["page_start"] or 1),
                        "heading": str(r["heading"] or r["section_path"] or ""),
                        "ref_type": str(r["ref_type"] or "article"),
                        "ref_target": str(r["ref_target"] or ""),
                        "is_proviso": bool(r["is_proviso"]),
                        "excerpt": str(r["content"] or "")[:220],
                    }
                )

        # Also match target_doc_hint against target doc title
        if doc and doc.get("title"):
            title_stem = re.sub(r"\s*\([^)]*\)\s*", "", str(doc["title"])).strip()
            if len(title_stem) >= 2:
                hint_rows = conn.execute(
                    """
                    SELECT cr.source_chunk_id, cr.doc_id, cr.ref_type, cr.ref_target, cr.target_doc_hint, cr.is_proviso,
                           c.page_start, c.heading, c.section_path, c.content, d.title AS doc_title
                    FROM chunk_refs cr
                    JOIN chunks c ON c.id = cr.source_chunk_id
                    JOIN documents d ON d.id = cr.doc_id
                    WHERE cr.notebook_id = ? AND cr.doc_id != ? AND cr.target_doc_hint LIKE ?
                    LIMIT 30
                    """,
                    (eff_nb_id, doc_id, f"%{title_stem[:16]}%"),
                ).fetchall()
                for r in hint_rows:
                    cid = int(r["source_chunk_id"])
                    if cid in confirmed_chunk_ids:
                        continue
                    confirmed_chunk_ids.add(cid)
                    confirmed_refs.append(
                        {
                            "tier": "confirmed_ref",
                            "chunk_id": cid,
                            "doc_id": str(r["doc_id"]),
                            "doc_title": str(r["doc_title"]),
                            "page": int(r["page_start"] or 1),
                            "heading": str(r["heading"] or r["section_path"] or ""),
                            "ref_type": str(r["ref_type"] or "article"),
                            "ref_target": str(r["ref_target"] or ""),
                            "is_proviso": bool(r["is_proviso"]),
                            "excerpt": str(r["content"] or "")[:220],
                        }
                    )

    # 2. Tier 2: Semantic / FTS5 Suspects
    semantic_suspects: list[dict[str, Any]] = []
    query_seed = " ".join([*(extracted_refs[:4]), *(keywords[:8])]).strip()
    hierarchy_corpus: list[dict[str, Any]] = []
    if query_seed:
        try:
            ret = retrieve(db, eff_nb_id, query_seed, None, top_k=10)
            hierarchy_corpus = list(ret.chunks)
            for ch in ret.chunks:
                cid = int(ch["id"])
                if doc_id and str(ch.get("doc_id")) == doc_id:
                    continue
                if cid in confirmed_chunk_ids:
                    continue
                semantic_suspects.append(
                    {
                        "tier": "semantic_suspect",
                        "chunk_id": cid,
                        "doc_id": str(ch.get("doc_id") or ""),
                        "doc_title": str(ch.get("doc_title") or ""),
                        "page": int(ch.get("page_start") or 1),
                        "heading": str(ch.get("heading") or ch.get("section_path") or ""),
                        "excerpt": str(ch.get("content") or "")[:220],
                    }
                )
        except Exception:
            pass

    # 3. Forms Catalog traversal
    impacted_forms: list[dict[str, Any]] = []
    try:
        all_forms = db.list_forms(eff_nb_id, include_paths=False)
        for fm in all_forms:
            f_blob = f"{fm.get('title', '')} {fm.get('category', '')} {fm.get('sample_text', '')}"
            matched_kws = [k for k in keywords[:14] if k in f_blob]
            matched_refs = [rf for rf in extracted_refs if rf in re.sub(r"\s+", "", f_blob)]
            if (doc_id and fm.get("doc_id") == doc_id) or matched_refs or len(matched_kws) >= 1:
                impacted_forms.append(
                    {
                        "id": fm["id"],
                        "doc_id": fm["doc_id"],
                        "title": fm["title"],
                        "category": fm.get("category", ""),
                        "page_start": int(fm.get("page_start") or 1),
                        "matched_reasons": matched_refs or matched_kws[:4] or ["연관 문서"],
                    }
                )
    except Exception:
        pass

    # 4. Standardization Boards traversal (with collab_groups privacy masking!)
    impacted_boards: list[dict[str, Any]] = []
    try:
        all_boards = std_store.list_boards(is_admin=True)
        for b in all_boards:
            if board_id and b["id"] == board_id:
                continue
            b_blob = f"{b.get('title', '')} {b.get('category', '')} {b.get('description', '')}"
            matched_kws = [k for k in keywords[:14] if k in b_blob]
            if not matched_kws:
                continue
            gid = str(b.get("group_id") or "").strip()
            is_masked = bool(gid and not viewer_is_admin and gid not in viewer_groups)
            if is_masked:
                impacted_boards.append(
                    {
                        "id": b["id"],
                        "title": "비공개 그룹 표준화 과제",
                        "category": "비공개 그룹",
                        "status": b.get("status", "collecting"),
                        "group_id": gid,
                        "masked": True,
                        "matched_reasons": ["비공개 그룹 과제와 키워드 연관 감지"],
                    }
                )
            else:
                impacted_boards.append(
                    {
                        "id": b["id"],
                        "title": b["title"],
                        "category": b.get("category", ""),
                        "status": b.get("status", "collecting"),
                        "group_id": gid,
                        "masked": False,
                        "matched_reasons": matched_kws[:4],
                    }
                )
    except Exception:
        pass

    # 5. Meeting Records & Resolution Ledger traversal
    impacted_meetings: list[dict[str, Any]] = []
    try:
        ledger_items = meeting_store.list_resolution_ledger(include_admin_only=viewer_is_admin)
        for res in ledger_items:
            r_blob = f"{res.get('title', '')} {res.get('summary', '')} {' '.join(res.get('article_refs') or [])}"
            matched_refs = [rf for rf in extracted_refs if rf in (res.get("article_refs") or []) or rf in re.sub(r"\s+", "", r_blob)]
            matched_kws = [k for k in keywords[:14] if k in r_blob]
            if matched_refs or len(matched_kws) >= 1:
                impacted_meetings.append(
                    {
                        "kind": "resolution",
                        "id": res["id"],
                        "meeting_id": res["meeting_id"],
                        "title": res["title"],
                        "meeting_date": res.get("meeting_date", ""),
                        "status": res.get("status", "active"),
                        "matched_reasons": matched_refs or matched_kws[:4],
                    }
                )
        for mtg in meeting_store.list_meetings():
            if not viewer_is_admin and mtg.get("resolution_visibility") == "admin_only":
                continue
            m_blob = f"{mtg.get('title', '')} {mtg.get('notes', '')} {json.dumps(mtg.get('agenda') or [], ensure_ascii=False)}"
            matched_kws = [k for k in keywords[:14] if k in m_blob]
            if matched_kws and not any(im.get("meeting_id") == mtg["id"] for im in impacted_meetings):
                impacted_meetings.append(
                    {
                        "kind": "meeting",
                        "id": mtg["id"],
                        "meeting_id": mtg["id"],
                        "title": mtg["title"],
                        "meeting_date": mtg.get("meeting_date", ""),
                        "status": (mtg.get("quorum_audit") or {}).get("status", ""),
                        "matched_reasons": matched_kws[:4],
                    }
                )
    except Exception:
        pass

    # 6. Lecture Plans traversal (with collab_groups & owner privacy masking!)
    impacted_lectures: list[dict[str, Any]] = []
    try:
        all_plans = lecture_store.list_plans(is_admin=True)
        for p in all_plans:
            gid = str(p.get("group_id") or "").strip()
            p_owner = str(p.get("owner_id") or "").strip()
            is_shared = bool(p.get("is_shared"))

            # Skip strictly private personal drafts belonging to other users
            if not viewer_is_admin and not gid and not is_shared and p_owner and p_owner != viewer_owner_id:
                continue

            bound_ids = {str(bd.get("doc_id") or "") for bd in (p.get("bound_docs") or []) if isinstance(bd, dict)}
            cite_hit = False
            for blk in p.get("blocks") or []:
                if not isinstance(blk, dict):
                    continue
                for ct in blk.get("citations") or []:
                    if doc_id and isinstance(ct, dict) and ct.get("doc_id") == doc_id:
                        cite_hit = True
                        break
            p_blob = f"{p.get('title', '')} {p.get('subtitle', '')} {p.get('chapter_title', '')} {json.dumps(p.get('blocks') or [], ensure_ascii=False)[:2000]}"
            matched_kws = [k for k in keywords[:12] if k in p_blob]
            direct_doc_hit = bool(doc_id and (p.get("doc_id") == doc_id or doc_id in bound_ids or cite_hit))
            if not direct_doc_hit and len(matched_kws) < 2:
                continue

            is_masked = bool(gid and not viewer_is_admin and gid not in viewer_groups and p_owner != viewer_owner_id)
            if is_masked:
                impacted_lectures.append(
                    {
                        "id": p["id"],
                        "title": "비공개 그룹 강의안",
                        "group_id": gid,
                        "drift_status": p.get("drift_status", "verified"),
                        "masked": True,
                        "matched_reasons": ["비공개 그룹 강의안과 법규 연관 감지"],
                    }
                )
            else:
                impacted_lectures.append(
                    {
                        "id": p["id"],
                        "title": p["title"],
                        "doc_id": p.get("doc_id", ""),
                        "group_id": gid,
                        "drift_status": p.get("drift_status", "verified"),
                        "masked": False,
                        "matched_reasons": (["직접 인용/연결 문서"] if direct_doc_hit else []) + matched_kws[:4],
                    }
                )
    except Exception:
        pass

    # 7. 5-Tuple Deontic Linter
    if not hierarchy_corpus:
        try:
            with db.connect() as conn:
                h_rows = conn.execute(
                    """
                    SELECT c.id, c.doc_id, c.page_start, c.heading, c.section_path, c.content,
                           COALESCE(NULLIF(cp.content, ''), c.parent_content) AS parent_content,
                           d.title AS doc_title
                    FROM chunks c
                    JOIN documents d ON d.id = c.doc_id
                    LEFT JOIN chunk_parents cp ON cp.doc_id = c.doc_id AND cp.parent_key = c.parent_key
                    WHERE c.notebook_id = ? AND d.priority >= 60
                    ORDER BY d.priority DESC, c.id ASC
                    LIMIT 40
                    """,
                    (eff_nb_id,),
                ).fetchall()
                hierarchy_corpus = [dict(r) for r in h_rows]
        except Exception:
            hierarchy_corpus = []

    deontic_warnings = lint_deontic_clauses(clauses, hierarchy_corpus)

    return {
        "target": {
            "doc_id": doc_id,
            "board_id": board_id,
            "clause_count": len(clauses),
            "extracted_refs": extracted_refs,
        },
        "confirmed_refs": confirmed_refs,
        "semantic_suspects": semantic_suspects,
        "impacted_forms": impacted_forms,
        "impacted_boards": impacted_boards,
        "impacted_meetings": impacted_meetings,
        "impacted_lectures": impacted_lectures,
        "deontic_warnings": deontic_warnings,
        "summary": {
            "confirmed_count": len(confirmed_refs),
            "suspect_count": len(semantic_suspects),
            "forms_count": len(impacted_forms),
            "boards_count": len(impacted_boards),
            "meetings_count": len(impacted_meetings),
            "lectures_count": len(impacted_lectures),
            "warning_count": len(deontic_warnings),
        },
    }
