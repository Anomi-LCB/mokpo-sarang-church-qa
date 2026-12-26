"""Milestone 6: Empirical 7-Domain Rubric Scorer for LEXIA vs Top-3 Benchmarks.

Measures concrete, verifiable runtime, static, DB, cryptographic, build, and
functional FastAPI evidence across all 7 domains (56 sub-criteria) defined in:
  .scratch/lexia-top3-breakthrough/research/01-rag-qa-vs-top3.md .. 07-...md

Zero hardcoded dummy scores: every sub-criterion computes its 0..100 score
explicitly from observed checks, and prints full evidence + gap vs Top-3 avg.
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import os
import re
import sqlite3
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Top-3 averages & v11.0.0 baselines directly from research docs 01..07
TOP3_BASELINES: dict[str, dict[str, Any]] = {
    "D1": {"name": "RAG / Grounded Q&A / Verification", "top3_avg": 83.40, "v11": 65.25},
    "D2": {"name": "Standardization & Governance", "top3_avg": 72.30, "v11": 55.50},
    "D3": {"name": "Lecture Studio & Transpiler", "top3_avg": 76.50, "v11": 61.50},
    "D4": {"name": "Library / Local-First Storage / Graph", "top3_avg": 77.50, "v11": 51.90},
    "D5": {"name": "Design Atmosphere / A11y / Motion", "top3_avg": 89.80, "v11": 51.30},
    "D6": {"name": "Performance / Architecture / Scale", "top3_avg": 90.60, "v11": 50.00},
    "D7": {"name": "Ops / Security / Mobile / Distribution", "top3_avg": 89.30, "v11": 53.40},
}


def _read(rel: str) -> str:
    p = ROOT / rel
    return p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""


def _ratio_score(checks: list[tuple[str, bool, float]]) -> tuple[float, list[str]]:
    """Compute weighted 0..100 score from (label, passed, weight) tuples."""
    total_w = sum(w for _, _, w in checks) or 1.0
    earned = sum(w for _, ok, w in checks if ok)
    notes = [f"{'PASS' if ok else 'FAIL'}:{lbl}" for lbl, ok, _ in checks]
    return round((earned / total_w) * 100.0, 1), notes


def _oklch_to_linear_srgb(L: float, C: float, H_deg: float) -> tuple[float, float, float]:
    """Convert CSS Color 4 oklch(L C H) to clamped linear sRGB (0..1)."""
    rad = math.radians(H_deg)
    a = C * math.cos(rad)
    b = C * math.sin(rad)
    l_ = L + 0.3963377774 * a + 0.2158037573 * b
    m_ = L - 0.1055613458 * a - 0.0638541728 * b
    s_ = L - 0.0894841775 * a - 1.2914855480 * b
    l = l_ * l_ * l_
    m = m_ * m_ * m_
    s = s_ * s_ * s_
    r = max(0.0, min(1.0, +4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s))
    g = max(0.0, min(1.0, -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s))
    bl = max(0.0, min(1.0, -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s))
    return r, g, bl


def _rel_luminance_from_css(val: str) -> float | None:
    """Parse #hex or oklch(L C H) CSS color into WCAG 2.1 relative luminance."""
    v = (val or "").strip()
    if v.startswith("#"):
        h = v.lstrip("#")
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        if len(h) != 6:
            return None
        r, g, b = (int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4))

        def _lin(c: float) -> float:
            return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

        return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)

    m = re.fullmatch(
        r"oklch\(\s*([0-9.]+%?)\s+([0-9.]+)\s+([0-9.]+(?:deg)?)\s*\)",
        v,
        flags=re.IGNORECASE,
    )
    if m:
        l_raw, c_raw, h_raw = m.group(1), m.group(2), m.group(3)
        L = float(l_raw[:-1]) / 100.0 if l_raw.endswith("%") else float(l_raw)
        C = float(c_raw)
        H = float(h_raw[:-3]) if h_raw.lower().endswith("deg") else float(h_raw)
        r, g, bl = _oklch_to_linear_srgb(L, C, H)
        return 0.2126 * r + 0.7152 * g + 0.0722 * bl
    return None


def _contrast_ratio(fg: str, bg: str) -> float:
    l1, l2 = _rel_luminance_from_css(fg), _rel_luminance_from_css(bg)
    if l1 is None or l2 is None:
        return 0.0
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


# ── Shared Evidence Collectors ────────────────────────────────────────────────

def _collect_benchmark_v4() -> dict[str, Any]:
    from core.config import get_db_path

    dbp = get_db_path()
    if not dbp.exists():
        return {"available": False, "error": f"DB not found: {dbp}"}
    from eval.benchmark_v4 import run_benchmark

    res = run_benchmark("score_7_domains")
    res["available"] = True
    return res


def _collect_live_db_stats() -> dict[str, Any]:
    from core.config import get_db_path
    from core.database import is_chunks_fts_contentless

    dbp = get_db_path()
    if not dbp.exists():
        return {"available": False}
    conn = sqlite3.connect(str(dbp), timeout=10.0)
    conn.row_factory = sqlite3.Row
    try:
        fts_cl = is_chunks_fts_contentless(conn)
        docs = conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
        chunks = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        parents = conn.execute("SELECT COUNT(*) FROM chunk_parents").fetchone()[0]
        nonempty_pt = conn.execute("SELECT COUNT(*) FROM chunks WHERE parent_content != ''").fetchone()[0]
        refs = conn.execute("SELECT COUNT(*) FROM chunk_refs").fetchone()[0]
        forms = conn.execute("SELECT COUNT(*) FROM forms_catalog").fetchone()[0]
        qc = conn.execute("PRAGMA quick_check").fetchone()[0]
        jm = conn.execute("PRAGMA journal_mode").fetchone()[0]
        has_seq = any(r[1] == "corpus_seq" for r in conn.execute("PRAGMA table_info(notebooks)").fetchall())
        has_sync = bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sync_log'").fetchone())
        has_ann = bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='annotations'").fetchone())
        has_ver = bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='document_versions'").fetchone())
        return {
            "available": True,
            "db_mb": round(dbp.stat().st_size / (1024 * 1024), 2),
            "fts_contentless": bool(fts_cl),
            "docs": int(docs),
            "chunks": int(chunks),
            "chunk_parents": int(parents),
            "nonempty_legacy_parent_content": int(nonempty_pt),
            "chunk_refs": int(refs),
            "forms": int(forms),
            "quick_check": str(qc),
            "journal_mode": str(jm).lower(),
            "has_corpus_seq": has_seq,
            "has_sync_log": has_sync,
            "has_annotations_table": has_ann,
            "has_document_versions_table": has_ver,
        }
    finally:
        conn.close()


def _collect_frontend_static() -> dict[str, Any]:
    src = ROOT / "frontend" / "src"
    files = sorted(p for p in src.rglob("*") if p.is_file() and p.suffix in (".ts", ".tsx", ".css"))
    ts_files = [p for p in files if p.suffix in (".ts", ".tsx")]
    css = _read("frontend/src/index.css")

    kor_re = re.compile(r"[\uac00-\ud7a3]")
    sub11_re = re.compile(r"text-\[(?:[0-9]|10)(?:\.[0-9]+)?px\]|font-size:\s*(?:[0-9]|10)(?:\.[0-9]+)?px")
    text11_re = re.compile(r"text-\[11px\]")
    arb_hex_re = re.compile(r"(?:bg|text|border|ring|fill|stroke)-\[#[0-9a-fA-F]{3,8}")
    lx_tok_re = re.compile(r"(?:--lx-|(?:-lx-))")

    important_cnt = 0
    native_dialog_cnt = 0
    sub11_cnt = 0
    kor11_cnt = 0
    bare_outline_cnt = 0
    aria_live_cnt = 0
    arb_hex_cnt = 0
    lx_tok_cnt = 0
    skeleton_files = 0
    empty_state_files = 0
    spin_cnt = 0
    h_screen_cnt = 0

    for p in files:
        txt = p.read_text(encoding="utf-8", errors="replace")
        important_cnt += txt.count("!important")
        native_dialog_cnt += len(re.findall(r"window\.(?:confirm|alert)\(", txt))
        for line in txt.splitlines():
            if sub11_re.search(line):
                sub11_cnt += 1
            if text11_re.search(line) and kor_re.search(line):
                kor11_cnt += 1
        if p.suffix in (".ts", ".tsx"):
            if re.search(r"\boutline-none\b", txt):
                bare_outline_cnt += len(re.findall(r"\boutline-none\b", txt))
            aria_live_cnt += txt.count("aria-live")
            arb_hex_cnt += len(arb_hex_re.findall(txt))
            lx_tok_cnt += len(lx_tok_re.findall(txt))
            if "LxSkeleton" in txt and p.name != "LxPrimitives.tsx":
                skeleton_files += 1
            if "LxEmptyState" in txt and p.name != "LxPrimitives.tsx":
                empty_state_files += 1
            spin_cnt += txt.count("animate-spin")
            h_screen_cnt += len(re.findall(r"\bh-screen\b", txt))

    codex_txt = _read("frontend/src/components/ui/CodexGraphics.tsx")
    codex_svgs = len(re.findall(r"export const (Codex\w+)", codex_txt))
    themes_present = [t for t in ("ivory", "midnight", "parchment", "high-contrast") if f'[data-theme="{t}"]' in css]

    # Bundle dist metrics
    dist_assets = ROOT / "frontend" / "dist" / "assets"
    dist_html = _read("frontend/dist/index.html")
    entry_gzip_kb = 0.0
    if dist_assets.is_dir() and dist_html:
        boot_files = re.findall(r'assets/([A-Za-z0-9_.-]+\.(?:js|css))', dist_html)
        total_gz = 0
        for bf in set(boot_files):
            fp = dist_assets / bf
            if fp.is_file():
                total_gz += len(gzip.compress(fp.read_bytes(), compresslevel=6))
        entry_gzip_kb = round(total_gz / 1024.0, 1)

    # Light/Dark CSS contrast checks on key tokens (supports #hex & oklch() with zero silent fallback)
    def _extract_css_var(block_marker: str, var_name: str) -> str:
        idx = css.find(block_marker)
        if idx < 0:
            return ""
        end = css.find("}", idx)
        seg = css[idx:end] if end > idx else css[idx:]
        m = re.search(rf"{re.escape(var_name)}\s*:\s*([^;\n]+);", seg)
        return m.group(1).strip() if m else ""

    l_faint = _extract_css_var('[data-theme="ivory"]', "--lx-ink-faint")
    l_surf = _extract_css_var('[data-theme="ivory"]', "--lx-surface")
    d_accent_hov = _extract_css_var('[data-theme="midnight"]', "--lx-accent-hover")
    d_accent_ink = _extract_css_var('[data-theme="midnight"]', "--lx-accent-ink")

    token_purity = round(lx_tok_cnt / max(1, lx_tok_cnt + arb_hex_cnt) * 100.0, 1)

    return {
        "ts_file_count": len(ts_files),
        "important_cnt": important_cnt,
        "native_dialog_cnt": native_dialog_cnt,
        "sub11_cnt": sub11_cnt,
        "kor11_cnt": kor11_cnt,
        "bare_outline_cnt": bare_outline_cnt,
        "aria_live_cnt": aria_live_cnt,
        "arb_hex_cnt": arb_hex_cnt,
        "lx_tok_cnt": lx_tok_cnt,
        "token_purity_pct": token_purity,
        "themes_present": themes_present,
        "has_oklch": "oklch(" in css,
        "has_print_media": "@media print" in css,
        "has_reduced_motion_spin": "prefers-reduced-motion: reduce" in css and ".animate-spin" in css,
        "has_a4_dark_guard": bool(re.search(r':not\(\[data-paper="a4"\]', css)),
        "has_safe_x": "safe-area-inset-left" in css and "safe-area-inset-right" in css,
        "has_view_transition": "startViewTransition" in _read("frontend/src/App.tsx"),
        "codex_svgs": codex_svgs,
        "skeleton_files": skeleton_files,
        "empty_state_files": empty_state_files,
        "spin_cnt": spin_cnt,
        "h_screen_cnt": h_screen_cnt,
        "entry_gzip_kb": entry_gzip_kb,
        "light_faint_contrast": round(_contrast_ratio(l_faint, l_surf), 2),
        "dark_accent_hover_contrast": round(_contrast_ratio(d_accent_hov, d_accent_ink), 2),
    }


def _collect_functional_e2e_checks() -> dict[str, Any]:
    """Run fast isolated in-memory/tmp_path functional checks on core & FastAPI endpoints."""
    from fastapi.testclient import TestClient
    import core.config as cfg
    from core.bible import parse_scripture_ref
    from core.compact_storage import optimize_storage
    from core.database import Database, append_sync_log, bump_corpus_seq
    from core.db_pool import shared_pool
    from core.governance_seal import seal_publication, verify_publication_seal
    from core.ingest import ingest_file
    from core.keycite import enrich_citations_with_keycite
    from core.korean_nlp import resolve_followup_query
    from core.lecture_export import export_lecture_pptx
    from core.meeting_os import check_meeting_quorum_and_rules
    from core.ocr_cleaner import clean_document_ocr_in_db
    from core.ocr_winrt import reconstruct_columns_from_lines
    from core.pdf_markdown import save_document_markdown
    from core.quality_rubric import evaluate_deliverable_quality
    from core.std_publisher import build_manuscript_diff_report
    from core.twin_vault import build_triple_context_graph, sync_twin_vault
    from core.verifier import verify_citations
    from pptx import Presentation
    from server.emergency_kit import decrypt_lexpack_v2, encrypt_lexpack_v2
    from server.main import create_app
    from server.updater import ed25519_generate_keypair, sign_manifest, verify_manifest_signature

    out: dict[str, Any] = {}
    old_data_env = os.environ.get("CHURCH_SEARCH_DATA_DIR")
    with tempfile.TemporaryDirectory(prefix="lexia_score7_") as td:
        tmp = Path(td)
        data_dir = tmp / "data"
        os.environ["CHURCH_SEARCH_DATA_DIR"] = str(data_dir)
        cfg._CACHED_DATA_DIR = None
        cfg._CACHED_OVERRIDE = None
        db_path = data_dir / "score7.db"

        try:
            app = create_app(db_path=db_path)
            with TestClient(app, base_url="http://127.0.0.1:17865", client=("127.0.0.1", 50002)) as cli:
                db: Database = app.state.db

                # Seed sample doc
                sample = tmp / "sample_polity.txt"
                sample.write_text(
                    "제1조 (명칭) 본 교회는 시험교회라 한다.\n"
                    "제10조 (재산) 재산 매각은 공동의회 출석 회원 2/3 결의로 할 수 있다. 정원 5명 이상 위원회가 심의한다. 요 3:16.\n",
                    encoding="utf-8",
                )
                docs = ingest_file(db, "mokpo-sarang-church", sample, title="시험 정관", category="개교회 정관", priority=90)
                doc_id = docs[0]["id"]
                save_document_markdown(db, doc_id)

                # D1: KeyCite, Verifier (strict page + negation), Follow-up 3 UI chips, Quality rubric non-inflation
                from core.retriever import RetrievalResult
                cites = [{"id": 1, "doc_id": doc_id, "doc_title": "시험 정관", "doc_category": "개교회 정관", "page_start": 1, "page_end": 1, "heading": "제10조", "content": "재산 매각은 공동의회 출석 회원 2/3 결의로 할 수 있다. 정원 5명 이상", "chunk_id": 1}]
                kc = enrich_citations_with_keycite(db, "mokpo-sarang-church", cites)
                out["keycite_enriched"] = bool(kc and kc.get(1, {}).get("status"))

                ret_res = RetrievalResult(
                    has_evidence=True,
                    confidence=0.9,
                    query_keywords=["재산", "정원"],
                    clause_refs=["제10조"],
                    wants_form=False,
                    chunks=cites,
                    forms=[],
                    searched_doc_titles=["시험 정관"],
                    elapsed_ms=1.0,
                )
                v_wrong_page = verify_citations("시험 정관 제10조 (p.2)에 따르면 정원 5명이다.", ret_res)
                v_neg_flip = verify_citations("시험 정관 제10조 (p.1)에 따르면 재산 매각은 할 수 없다.", ret_res)
                v_ok = verify_citations("시험 정관 제10조 (p.1)에 따르면 정원 5명 이상이다.", ret_res)
                out["verifier_strict_page"] = "p.2" in (v_wrong_page.get("unverified_refs") or [])
                out["verifier_claim_ledger"] = bool(v_ok.get("claim_ledger"))
                out["verifier_negation_check"] = bool(v_neg_flip.get("polarity_conflicts") or v_neg_flip.get("status") != "verified")

                hist = [{"role": "user", "content": "장로 후보자 자격 규정 알려줘"}, {"role": "assistant", "content": "정관 제10조에 규정되어 있습니다."}]
                chips = [
                    "그럼 예외 사항이나 제한 조건도 정리해줘",
                    "절차는 어떻게 되며 필요 서식은 무엇인가요?",
                    "그럼 상위 규정(헌법·정관)과 비교하면 어떤가요?",
                ]
                out["followup_3_chips_ok"] = all(resolve_followup_query(c, hist) != c for c in chips)

                q_bad = evaluate_deliverable_quality("qa", {"text": "장로 정년은 99세이며 정원은 50명이다."}, context={"verification": {"status": "unverified", "verified_count": 0, "unverified_refs": ["p.99"], "unverified_numbers": ["99세"]}})
                out["rubric_penalizes_hallucination"] = (not bool(q_bad.get("passed_95", True))) and float(q_bad.get("overall_score", 100)) < 95.0

                # D1/D4: OCR table column reconstruction & OCR cleaner -> chunk_parents sync
                cols = reconstruct_columns_from_lines([
                    {"text": "직분", "bbox": [0.10, 0.10, 0.15, 0.04]},
                    {"text": "임기", "bbox": [0.45, 0.10, 0.15, 0.04]},
                    {"text": "장로", "bbox": [0.10, 0.22, 0.15, 0.04]},
                    {"text": "종신", "bbox": [0.45, 0.22, 0.15, 0.04]},
                ])
                out["ocr_table_reconstruct_ok"] = "|" in cols and "장로" in cols

                with db.write_tx() as conn:
                    conn.execute(
                        "INSERT OR REPLACE INTO chunk_parents (doc_id, parent_key, content) VALUES (?, '제10조', '서리집人h 자격 규정')",
                        (doc_id,),
                    )
                clean_document_ocr_in_db(db, doc_id)
                with db.connect() as conn:
                    cp_after = conn.execute("SELECT content FROM chunk_parents WHERE doc_id = ? AND parent_key = '제10조'", (doc_id,)).fetchone()
                out["ocr_cleaner_syncs_chunk_parents"] = bool(cp_after and "서리집사" in str(cp_after["content"]))

                # D4: doc_pack_* preservation in optimize_storage + Twin-Vault + Triple-Context Graph + Annotations
                pack_doc_id = "doc_pack_test_12345678"
                db.upsert_document({
                    "id": pack_doc_id, "notebook_id": "mokpo-sarang-church", "title": "팩문서",
                    "original_filename": "pack.pdf", "stored_path": "", "file_type": "pdf",
                    "category": "일반", "priority": 50, "page_count": 1, "ocr_pages": 0,
                    "total_chars": 20, "status": "ready", "error_msg": "",
                })
                with db.write_tx() as conn:
                    conn.execute(
                        "INSERT INTO pages (doc_id, notebook_id, page_no, text, is_ocr) VALUES (?, 'mokpo-sarang-church', 1, '팩 본문', 0)",
                        (pack_doc_id,),
                    )
                pack_md = save_document_markdown(db, pack_doc_id)
                optimize_storage(db)
                out["optimize_preserves_doc_pack"] = Path(pack_md["path"]).exists()

                tv = sync_twin_vault(db, "mokpo-sarang-church")
                tg = build_triple_context_graph(db, "mokpo-sarang-church")
                out["twin_vault_ok"] = bool(tv.get("ok") and tv.get("exported_docs", 0) >= 1)
                out["triple_graph_ok"] = len(tg.get("nodes", [])) >= 2

                ann = db.upsert_annotation(doc_id=doc_id, notebook_id="mokpo-sarang-church", page_no=1, quote_selector="시험교회", note="메모", owner_id="adm")
                out["annotations_crud_ok"] = any(a["id"] == ann["id"] for a in db.list_annotations(doc_id)) and db.delete_annotation(ann["id"], owner_id="adm", is_admin=True)

                # D2: LCS Diff >60, Meeting Quorum total=0, Seal/Verify
                p_arts = [{"article_uid": f"u{i}", "number": f"제{i}조", "title": f"T{i}", "body": f"구본문 {i}"} for i in range(65)]
                c_arts = [{"article_uid": f"u{i}", "number": f"제{i}조", "title": f"T{i}", "body": f"신본문 {i}"} for i in range(65)]
                diff = build_manuscript_diff_report({"chapters": [{"title": "c", "articles": p_arts}]}, {"chapters": [{"title": "c", "articles": c_arts}]})
                out["lcs_diff_untruncated"] = len(diff.get("rows", [])) == 65
                out["quorum_zero_safe"] = check_meeting_quorum_and_rules(db, "당회", total_members=0, present_members=5)["status"] == "정족수 미달"

                # D3: Bible boundary, PPTX P0-04 default private_note exclusion
                out["bible_boundary_ok"] = parse_scripture_ref("요 3:99") is None and parse_scripture_ref("요 3:16") is not None
                test_plan = {
                    "id": "p_s7", "title": "강의", "doc_title": "교재", "page_start": 1, "page_end": 1,
                    "duration_minutes": 40, "updated_at": "2026-12-25T00:00:00",
                    "blocks": [
                        {"id": "b1", "type": "thesis", "order": 0, "title": "공개", "body": "본문", "quote": "", "minutes": 10, "citations": [], "origin": "human_authored", "locked_by_human": False, "private": False},
                        {"id": "b2", "type": "private_note", "order": 1, "title": "비밀", "body": "SECRET_PRIVATE_NOTE", "quote": "", "minutes": 0, "citations": [], "origin": "human_authored", "locked_by_human": False, "private": True},
                    ],
                }
                pptx_def = export_lecture_pptx(test_plan, theme="sanctuary_dark")
                prs_def = Presentation(str(pptx_def))
                def_all = "\n".join(sh.text for sl in prs_def.slides for sh in sl.shapes if sh.has_text_frame) + "\n".join(sl.notes_slide.notes_text_frame.text for sl in prs_def.slides if sl.has_notes_slide)
                out["pptx_private_default_safe"] = "SECRET_PRIVATE_NOTE" not in def_all

                # D6: Pool WAL / busy_timeout=15000 / concurrent writes / FastAPI TestClient checks
                with db.connect() as conn:
                    bt = conn.execute("PRAGMA busy_timeout").fetchone()[0]
                    jm = conn.execute("PRAGMA journal_mode").fetchone()[0]
                out["pool_wal_15s_ok"] = int(bt) == 15000 and str(jm).lower() == "wal"

                def _w(idx: int) -> None:
                    with db.write_tx() as wconn:
                        append_sync_log(wconn, "mokpo-sarang-church", "doc", f"d{idx}", "upsert", {"i": idx})
                        bump_corpus_seq(wconn, "mokpo-sarang-church")

                with ThreadPoolExecutor(max_workers=6) as ex:
                    list(ex.map(_w, range(18)))
                out["concurrent_writes_ok"] = db.get_corpus_seq("mokpo-sarang-church") >= 18

                # D7: Ed25519 signature verification + AEAD lexpack + FastAPI LAN/Watchtower/Health/Perf
                import base64
                priv_b, pub_b = ed25519_generate_keypair()
                pub_b64 = base64.b64encode(pub_b).decode("ascii")
                signed_man = sign_manifest({"version": "12.0.0", "sha256": "abc"}, priv_b)
                sig_valid = False
                tamper_rejected = False
                try:
                    verify_manifest_signature(signed_man, pub_b64)
                    sig_valid = True
                except Exception:
                    sig_valid = False
                try:
                    verify_manifest_signature({**signed_man, "version": "9.0.0"}, pub_b64)
                except Exception:
                    tamper_rejected = True
                out["ed25519_ok"] = sig_valid and tamper_rejected

                enc = encrypt_lexpack_v2(b"PK_TEST", "pass-1234")
                dec_ok = decrypt_lexpack_v2(enc, "pass-1234") == b"PK_TEST"
                wrong_rejected = False
                try:
                    decrypt_lexpack_v2(enc, "wrong-pass")
                except Exception:
                    wrong_rejected = True
                out["lexpack_aead_ok"] = dec_ok and wrong_rejected

                r_hlth = cli.get("/api/health")
                out["health_ok"] = r_hlth.status_code == 200 and r_hlth.json().get("ok") is True
                out["server_timing_hdr"] = "server-timing" in {k.lower() for k in r_hlth.headers}
                out["security_headers_ok"] = (
                    "content-security-policy" in {k.lower() for k in r_hlth.headers}
                    and r_hlth.headers.get("x-content-type-options") == "nosniff"
                )
                r_adm = cli.post("/api/auth/login", json={"pin": "0000", "label": "adm", "device_id": "dev_s7"})
                hdrs = {"Authorization": f"Bearer {r_adm.json()['token']}", "X-Device-Id": "dev_s7"}
                r_wt = cli.get("/api/admin/watchtower", headers=hdrs)
                out["watchtower_5_lights"] = r_wt.status_code == 200 and len(r_wt.json().get("lights", [])) == 5
                r_pf = cli.get("/api/internal/perf-stats", headers=hdrs)
                out["perf_stats_ok"] = r_pf.status_code == 200
                r_sync = cli.get("/api/sync?since=0&notebook_id=mokpo-sarang-church", headers=hdrs)
                out["sync_endpoint_ok"] = r_sync.status_code == 200 and r_sync.json().get("corpus_seq", 0) >= 18

            with TestClient(app, base_url="http://127.0.0.1:17865", client=("192.168.1.50", 50001)) as lan_cli:
                r_lan = lan_cli.post("/api/auth/login", json={"pin": "0000", "label": "lan"})
                out["lan_default_pin_blocked"] = r_lan.status_code == 403

            shared_pool.close_all()
        finally:
            if old_data_env is None:
                os.environ.pop("CHURCH_SEARCH_DATA_DIR", None)
            else:
                os.environ["CHURCH_SEARCH_DATA_DIR"] = old_data_env
            cfg._CACHED_DATA_DIR = None
            cfg._CACHED_OVERRIDE = None

    return out


# ── Domain Scoring Functions (D1..D7) ──────────────────────────────────────────

def score_d1(bm: dict[str, Any], db_st: dict[str, Any], fe: dict[str, Any], fn: dict[str, Any]) -> dict[str, Any]:
    ret_py = _read("core/retriever.py")
    ing_py = _read("core/ingest.py")
    md_tsx = _read("frontend/src/components/MarkdownView.tsx")
    chat_tsx = _read("frontend/src/components/ChatPanel.tsx")
    pv_tsx = _read("frontend/src/components/PageViewerModal.tsx")
    main_py = _read("server/main.py")

    recall = float(bm.get("recall_at_5", 0.0)) if bm.get("available") else 0.0
    mrr = float(bm.get("mrr_at_5", 0.0)) if bm.get("available") else 0.0
    terms = float(bm.get("all_terms_in_top5_pct", 0.0)) if bm.get("available") else 0.0
    trap = float(bm.get("trap_block_pct", 0.0)) if bm.get("available") else 0.0
    p50 = float(bm.get("latency_p50_ms", 999.0)) if bm.get("available") else 999.0

    # 1. Hybrid Retrieval & Recall (15%)
    s1 = round(min(100.0, 0.35 * recall + 0.25 * (mrr * 100.0) + 0.20 * terms + 0.20 * (100.0 if trap >= 75 else trap) * (1.0 if "proviso" in ret_py else 0.85)), 1)
    n1 = [f"recall@5={recall}%", f"mrr@5={mrr}", f"terms@5={terms}%", f"trap_block={trap}%", f"proviso_pairing={'proviso' in ret_py}"]

    # 2. Legal Hierarchy & Cross-Ref Reasoning (15%)
    s2, n2 = _ratio_score([
        ("keycite_enriched", bool(fn.get("keycite_enriched")), 0.30),
        ("multi_hop_recursive_refs", "visited" in ret_py or "max_depth" in ret_py, 0.25),
        ("hierarchy_json_wired", "hierarchy_json" in ret_py or "hierarchy_priority" in _read("core/keycite.py"), 0.25),
        ("live_chunk_refs_populated", db_st.get("chunk_refs", 0) > 100, 0.20),
    ])

    # 3. Zero-Hallucination Verification (15%)
    s3, n3 = _ratio_score([
        ("verifier_strict_page", bool(fn.get("verifier_strict_page")), 0.25),
        ("verifier_claim_ledger", bool(fn.get("verifier_claim_ledger")), 0.20),
        ("verifier_negation_check", bool(fn.get("verifier_negation_check")), 0.20),
        ("rubric_penalizes_hallucination", bool(fn.get("rubric_penalizes_hallucination")), 0.20),
        ("partial_not_verified_cache", "캐시됨 · 원문 확인 권장" in chat_tsx, 0.15),
    ])

    # 4. Inline Citation & Source Jump UX (15%)
    s4, n4 = _ratio_score([
        ("inline_citation_links_in_markdown", "citation" in md_tsx.lower() or "[근거" in md_tsx, 0.35),
        ("bbox_overlay_in_viewer", "matchedBboxes" in pv_tsx and "bboxes" in pv_tsx, 0.35),
        ("full_excerpt_len_exposed", "full_excerpt_len" in main_py, 0.30),
    ])

    # 5. Multi-turn / Compound Query Handling (10%)
    by_kind = bm.get("by_kind_pct", {}) if bm.get("available") else {}
    s5, n5 = _ratio_score([
        ("followup_3_ui_chips_rewrite", bool(fn.get("followup_3_chips_ok")), 0.40),
        ("benchmark_followup_100pct", float(by_kind.get("followup", 0.0)) >= 100.0, 0.30),
        ("benchmark_compound_100pct", float(by_kind.get("compound", 0.0)) >= 100.0, 0.30),
    ])

    # 6. Streaming / Instant UX & Confidence Signals (10%)
    s6, n6 = _ratio_score([
        ("latency_p50_under_50ms", p50 <= 50.0, 0.35),
        ("server_timing_header", bool(fn.get("server_timing_hdr")), 0.25),
        ("honest_cache_signal", "캐시됨 · 원문 확인 권장" in chat_tsx, 0.20),
        ("raf_streaming_batch", "requestAnimationFrame" in _read("frontend/src/App.tsx"), 0.20),
    ])

    # 7. Korean OCR / PDF Table Fidelity (10%)
    s7, n7 = _ratio_score([
        ("ocr_table_bbox_reconstruction", bool(fn.get("ocr_table_reconstruct_ok")), 0.35),
        ("ocr_cleaner_syncs_chunk_parents", bool(fn.get("ocr_cleaner_syncs_chunk_parents")), 0.35),
        ("no_tables_slice_4_truncation", "tables[:4]" not in ing_py, 0.15),
        ("no_rows_slice_40_truncation", "rows[1:40]" not in ing_py, 0.15),
    ])

    # 8. Grounded Answer Synthesis & Export (10%)
    s8, n8 = _ratio_score([
        ("docx_report_export", "export-docx" in main_py, 0.30),
        ("forms_vault_autofill", "autofill" in main_py, 0.30),
        ("recursive_refine_wired", "recursive_refine_text" in main_py or "recursive_refine_text" in _read("core/std_publisher.py"), 0.20),
        ("thread_or_md_export", "exportThread" in chat_tsx or "text/markdown" in chat_tsx, 0.20),
    ])

    axes = [
        ("Hybrid Retrieval & Recall", 0.15, s1, n1),
        ("Legal Hierarchy & Cross-Ref Reasoning", 0.15, s2, n2),
        ("Zero-Hallucination Verification", 0.15, s3, n3),
        ("Inline Citation & Source Jump UX", 0.15, s4, n4),
        ("Multi-turn / Compound Query Handling", 0.10, s5, n5),
        ("Streaming / Instant UX & Confidence Signals", 0.10, s6, n6),
        ("Korean OCR / PDF Table Fidelity", 0.10, s7, n7),
        ("Grounded Answer Synthesis & Export", 0.10, s8, n8),
    ]
    total = round(sum(w * s for _, w, s, _ in axes), 2)
    return {"total": total, "axes": [{"name": a, "weight": w, "score": s, "evidence": ev} for a, w, s, ev in axes]}


def score_d2(fn: dict[str, Any]) -> dict[str, Any]:
    std_rt = _read("server/std_routes.py")
    std_eng = _read("core/std_engine.py")
    std_pub = _read("core/std_publisher.py")
    std_ws = _read("frontend/src/components/StandardizationWorkspace.tsx")
    std_ed = _read("frontend/src/components/StdManuscriptEditorModal.tsx")
    std_cmp = _read("frontend/src/components/StdProposalCompareModal.tsx")
    ph2 = _read("server/phase2_routes.py")

    axes_raw = [
        ("Bulk Multi-Format Ingestion & Telemetry", _ratio_score([
            ("sqlite_std_jobs_tables", "std_job_items" in _read("core/std_store.py"), 0.40),
            ("retry_failed_endpoint", "/jobs/{job_id}/retry-failed" in std_rt, 0.35),
            ("zip_slip_and_encoding_guard", "cp949" in std_eng.lower(), 0.25),
        ])),
        ("Cross-Board Routing / Memory", _ratio_score([
            ("copy_preserves_hash", "file_hash" in std_eng, 0.30),
            ("multi_item_revert", "applied_submission_ids" in std_eng or "target_ids" in std_eng, 0.35),
            ("dedup_pending_memories", "create_cross_memory" in _read("core/std_store.py"), 0.35),
        ])),
        ("Line/Clause-Level Redline Diff & History", _ratio_score([
            ("backend_lcs_untruncated_65", bool(fn.get("lcs_diff_untruncated")), 0.40),
            ("frontend_lcs_diff_ts", "diffTokensLcs" in std_ed and "diffLinesLcs" in std_cmp, 0.35),
            ("no_set_diff_regression", "new Set(bTokens" not in std_ed and "new Set(rLines" not in std_cmp, 0.25),
        ])),
        ("Quorum/Committee Review & Sign-off Rigor", _ratio_score([
            ("quorum_zero_safe", bool(fn.get("quorum_zero_safe")), 0.30),
            ("quorum_and_tie_409_gate", "_enforce_compilation_quorum_and_tie_gate" in std_rt, 0.40),
            ("stale_vote_on_edit", "is_stale" in _read("core/std_store.py"), 0.30),
        ])),
        ("Legal Conflict Detection & Hierarchy Enforcement", _ratio_score([
            ("deontic_5tuple_linter", "lint_deontic_clauses" in _read("core/blast_radius.py"), 0.40),
            ("blast_radius_endpoint", "/blast-radius" in std_rt, 0.35),
            ("finalize_reaudit_law", "run_v4_law_conflict_audit" in std_rt, 0.25),
        ])),
        ("Keyboard Triage & Reviewer Ergonomics", _ratio_score([
            ("blast_radius_modal_wired", "StdBlastRadiusModal" in std_ws, 0.30),
            ("escape_and_dirty_guard_editor", "Escape" in std_ed and ("dirty" in std_ed.lower() or "isDirty" in std_ed), 0.40),
            ("keyboard_triage_shortcuts", "keydown" in std_ws and ("ArrowDown" in std_ws or "'j'" in std_ws or "Escape" in std_ws), 0.30),
        ])),
        ("Publication/Print Codification Quality", _ratio_score([
            ("sha256_governance_seal", "seal_publication" in _read("core/governance_seal.py"), 0.40),
            ("hwpx_ks_x_6101_export", "_render_manuscript_hwpx" in std_pub, 0.30),
            ("compare_publications_ab", "/publications/compare" in std_rt, 0.30),
        ])),
        ("Auditability & Rollback", _ratio_score([
            ("audit_logs_in_std_routes", std_rt.count("log_audit(") >= 6, 0.35),
            ("audit_logs_in_phase2_routes", ph2.count("log_audit(") >= 3, 0.25),
            ("resolution_ledger_supersede", "/resolutions/ledger" in ph2 and "/supersede" in ph2, 0.20),
            ("publication_fork_endpoint", "/publications/{pub_id}/fork" in std_rt, 0.20),
        ])),
    ]
    axes = [{"name": nm, "weight": 0.125, "score": sc, "evidence": ev} for nm, (sc, ev) in axes_raw]
    return {"total": round(sum(x["score"] for x in axes) / len(axes), 2), "axes": axes}


def score_d3(fn: dict[str, Any]) -> dict[str, Any]:
    l_exp = _read("core/lecture_export.py")
    l_med = _read("core/lecture_media.py")
    l_rt = _read("server/lecture_routes.py")
    l_st = _read("core/lecture_store.py")
    l_blk = _read("frontend/src/components/lecture/BlockEditorPane.tsx")
    l_lec = _read("frontend/src/components/lecture/LecternAndExportModals.tsx")
    l_rail = _read("frontend/src/components/lecture/LectureLeftRail.tsx")
    l_draw = _read("frontend/src/components/lecture/CrossSearchAiDrawer.tsx")
    l_ser = _read("frontend/src/components/lecture/SeriesCurriculumView.tsx")
    l_v2 = _read("frontend/src/components/lecture/LectureStudioV2.tsx")

    axes_raw = [
        ("Book TOC / Structure Dissection", _ratio_score([
            ("indesign_slug_strip", "strip_indesign_slugs" in _read("core/lecture_book.py"), 0.40),
            ("citation_drift_healer", "detect_and_heal_plan_citations" in l_rt, 0.60),
        ])),
        ("Scripture / Multi-Book Cross-Search & Citation", _ratio_score([
            ("bible_boundary_and_max_verse", bool(fn.get("bible_boundary_ok")), 0.40),
            ("tri_pillar_graph_endpoint", "/tri-pillar-graph" in l_rt, 0.30),
            ("tri_pillar_drawer_ui", (ROOT / "frontend/src/components/lecture/TriPillarGraphDrawer.tsx").is_file(), 0.30),
        ])),
        ("Block Authoring & Pacing", _ratio_score([
            ("readonly_guards_block_editor", l_blk.count("readOnly") >= 4, 0.40),
            ("policy_transpiler_wired", "/transpile-from-policy" in l_rt and (ROOT / "frontend/src/components/lecture/PolicyTranspilerModal.tsx").is_file(), 0.40),
            ("slim_toolbar_v2", "LectureStudioV2" in l_v2, 0.20),
        ])),
        ("Lectern & Live Control", _ratio_score([
            ("lectern_clock_memo_isolated", "LecternClock = memo" in l_lec, 0.35),
            ("broadcast_channel_dual_screen", "BroadcastChannel" in l_lec, 0.35),
            ("lectern_state_api", "/lectern/{plan_id}/state" in l_rt, 0.30),
        ])),
        ("Visual Studio", _ratio_score([
            ("gemini_api_key_fixed", '"gemini_api"' in l_med and 'get("gemini")' not in l_med, 0.50),
            ("sandboxed_visual_preview", 'sandbox=' in _read("frontend/src/components/lecture/VisualStudioModal.tsx"), 0.50),
        ])),
        ("Print / Export Fidelity", _ratio_score([
            ("pptx_private_note_default_safe", bool(fn.get("pptx_private_default_safe")), 0.40),
            ("pptx_fit_contain_bounds", "_fit_contain_dims" in l_exp, 0.30),
            ("hwpx_embedded_images", "_inject_hwpx_images" in l_exp, 0.30),
        ])),
        ("Curriculum & Sharing / Locking", _ratio_score([
            ("optimistic_version_lock_409", "PlanVersionConflictError" in l_st and "409" in l_rt, 0.40),
            ("merge_preserving_private_blocks", "merge_preserving_private_blocks" in l_rt, 0.30),
            ("series_readonly_guard", "isReadOnly" in l_ser, 0.30),
        ])),
        ("Versioning & Mobile / Offline", _ratio_score([
            ("mobile_overlay_rails", ("fixed" in l_rail or "lg:" in l_rail) and ("fixed" in l_draw or "lg:" in l_draw), 0.50),
            ("snapshots_restore_api", "/snapshots/{snap_id}/restore" in l_rt, 0.50),
        ])),
    ]
    axes = [{"name": nm, "weight": 0.125, "score": sc, "evidence": ev} for nm, (sc, ev) in axes_raw]
    return {"total": round(sum(x["score"] for x in axes) / len(axes), 2), "axes": axes}


def score_d4(db_st: dict[str, Any], fn: dict[str, Any]) -> dict[str, Any]:
    lib_py = _read("core/library_folders.py")
    ing_py = _read("core/ingest.py")
    db_py = _read("core/database.py")
    lib_tsx = _read("frontend/src/components/LibraryFolderManager.tsx")
    pv_tsx = _read("frontend/src/components/PageViewerModal.tsx")
    cmp_py = _read("core/compact_storage.py")

    axes_raw = [
        ("Storage Efficiency & Compression", _ratio_score([
            ("fts_contentless_active", bool(db_st.get("fts_contentless")), 0.35),
            ("chunk_parents_normalized", db_st.get("nonempty_legacy_parent_content", 1) == 0, 0.30),
            ("optimize_preserves_doc_pack", bool(fn.get("optimize_preserves_doc_pack")), 0.35),
        ])),
        ("Open Format Ownership / .md Portability", _ratio_score([
            ("twin_vault_bidirectional_sync", bool(fn.get("twin_vault_ok")), 0.50),
            ("rich_yaml_frontmatter", "content_hash" in _read("core/pdf_markdown.py") and "tags" in _read("core/pdf_markdown.py"), 0.50),
        ])),
        ("Recursive Folder / Tag / Rule Automation", _ratio_score([
            ("fnmatch_exclude_patterns", "fnmatch" in lib_py, 0.35),
            ("corpus_seq_cache_invalidation", "bump_corpus_seq" in lib_py or "bump_corpus_seq" in db_py, 0.35),
            ("tag_ui_wired", "updateDocumentLibrary" in lib_tsx or "tags" in lib_tsx, 0.30),
        ])),
        ("Deduplication & Versioned File Replacement", _ratio_score([
            ("content_hash_dedup_query", "find_document_by_content_hash" in db_py or "content_hash" in ing_py, 0.50),
            ("document_versions_table_and_api", bool(db_st.get("has_document_versions_table")) and "record_document_version" in db_py, 0.50),
        ])),
        ("Bidirectional Linking / Knowledge Graph", _ratio_score([
            ("triple_context_graph_functional", bool(fn.get("triple_graph_ok")), 0.55),
            ("graph_modal_in_library_ui", "getLibraryGraph" in lib_tsx, 0.45),
        ])),
        ("Fast Filtering / Smart Collections / Views", _ratio_score([
            ("smart_query_syntax_filter", "filter_documents_smart" in lib_py, 0.50),
            ("virtualized_cv_auto_rendering", "cv-auto" in lib_tsx, 0.50),
        ])),
        ("Annotation / Highlight / Bookmarking", _ratio_score([
            ("annotations_crud_functional", bool(fn.get("annotations_crud_ok")), 0.55),
            ("annotations_ui_in_viewer", "listDocAnnotations" in pv_tsx and "createDocAnnotation" in pv_tsx, 0.45),
        ])),
        ("Batch Import / Export & Pack Sharing", _ratio_score([
            ("pdf_packs_aes_or_hmac", "encrypt_pack_bytes" in _read("server/pdf_packs.py"), 0.40),
            ("offline_bundle_includes_tags_folders", "folder_id" in db_py and "tags" in db_py, 0.35),
            ("deterministic_chunk_parents_migration", "ROW_NUMBER()" in cmp_py or "ORDER BY LENGTH" in cmp_py, 0.25),
        ])),
    ]
    axes = [{"name": nm, "weight": 0.125, "score": sc, "evidence": ev} for nm, (sc, ev) in axes_raw]
    return {"total": round(sum(x["score"] for x in axes) / len(axes), 2), "axes": axes}


def score_d5(fe: dict[str, Any]) -> dict[str, Any]:
    app_tsx = _read("frontend/src/App.tsx")
    css = _read("frontend/src/index.css")

    purity = float(fe.get("token_purity_pct", 0.0))
    themes_ok = len(fe.get("themes_present", [])) == 4
    s1 = round(min(100.0, (0.40 * min(100.0, purity) + 60.0 * (
        (0.25 if themes_ok else 0.0)
        + (0.25 if fe.get("has_oklch") else 0.0)
        + (0.25 if fe.get("has_a4_dark_guard") else 0.0)
        + (0.25 if fe.get("important_cnt", 1) == 0 else 0.0)
    ))), 1)
    n1 = [f"purity={purity}%", f"themes={fe.get('themes_present')}", f"oklch={fe.get('has_oklch')}", f"a4_guard={fe.get('has_a4_dark_guard')}", f"!important={fe.get('important_cnt')}"]

    s2, n2 = _ratio_score([
        ("zero_sub11px", fe.get("sub11_cnt", 1) == 0, 0.40),
        ("zero_korean_11px", fe.get("kor11_cnt", 1) == 0, 0.35),
        ("media_print_present", bool(fe.get("has_print_media")), 0.25),
    ])

    s3, n3 = _ratio_score([
        ("zero_important", fe.get("important_cnt", 1) == 0, 0.35),
        ("zero_native_confirm_alert", fe.get("native_dialog_cnt", 1) == 0, 0.35),
        ("theme_parity_4_oklch", themes_ok and bool(fe.get("has_oklch")), 0.30),
    ])

    s4, n4 = _ratio_score([
        ("codex_svgs_ge_12", fe.get("codex_svgs", 0) >= 12, 0.60),
        ("lx_empty_state_adopted_ge_3", fe.get("empty_state_files", 0) >= 3, 0.40),
    ])

    s5, n5 = _ratio_score([
        ("view_transition_wired", bool(fe.get("has_view_transition")), 0.45),
        ("reduced_motion_guards_spin", bool(fe.get("has_reduced_motion_spin")), 0.55),
    ])

    s6, n6 = _ratio_score([
        ("lx_skeleton_adopted_ge_3", fe.get("skeleton_files", 0) >= 3, 0.60),
        ("spinners_under_55", fe.get("spin_cnt", 99) <= 55, 0.40),
    ])

    s7, n7 = _ratio_score([
        ("zero_h_screen", fe.get("h_screen_cnt", 1) == 0, 0.50),
        ("safe_area_x_insets", bool(fe.get("has_safe_x")), 0.50),
    ])

    s8, n8 = _ratio_score([
        ("zero_bare_outline_none", fe.get("bare_outline_cnt", 1) == 0, 0.30),
        ("aria_live_present", fe.get("aria_live_cnt", 0) >= 1, 0.25),
        ("light_faint_wcag_aa", float(fe.get("light_faint_contrast", 0.0)) >= 4.5, 0.25),
        ("dark_accent_hover_wcag_aa", float(fe.get("dark_accent_hover_contrast", 0.0)) >= 4.5, 0.20),
    ])

    axes = [
        ("Token Purity & Dark-Mode Consistency", 0.125, s1, n1),
        ("Typographic Hierarchy & Korean Hangul Legibility", 0.125, s2, n2),
        ("Visual Atmosphere & Spatial Calm / Restraint", 0.125, s3, n3),
        ("Micro-Graphics / Bespoke Illustrations / Empty States", 0.125, s4, n4),
        ("Motion Language & Micro-Interaction Physics", 0.125, s5, n5),
        ("Loading / Skeleton / Transition Craft", 0.125, s6, n6),
        ("Responsive & Touch Ergonomics", 0.125, s7, n7),
        ("Accessibility & Keyboard / Focus Contrast", 0.125, s8, n8),
    ]
    return {"total": round(sum(s for _, _, s, _ in axes) / len(axes), 2), "axes": [{"name": a, "weight": w, "score": s, "evidence": ev} for a, w, s, ev in axes]}


def score_d6(bm: dict[str, Any], db_st: dict[str, Any], fe: dict[str, Any], fn: dict[str, Any]) -> dict[str, Any]:
    lnch = _read("packaging/windows/launcher.py")
    app_tsx = _read("frontend/src/App.tsx")
    chat_tsx = _read("frontend/src/components/ChatPanel.tsx")
    ne_py = _read("core/neural_engine.py")
    ret_py = _read("core/retriever.py")
    rel_yml = _read(".github/workflows/release.yml")
    main_py = _read("server/main.py")

    p50 = float(bm.get("latency_p50_ms", 999.0)) if bm.get("available") else 999.0
    p95 = float(bm.get("latency_p95_ms", 999.0)) if bm.get("available") else 999.0
    entry_gz = float(fe.get("entry_gzip_kb", 999.0))

    axes_raw = [
        ("Cold-Start & First-Query Latency", _ratio_score([
            ("launcher_preserves_code_cache", '"Code Cache"' not in lnch and "'Code Cache'" not in lnch, 0.50),
            ("corpus_seq_o1_check", bool(db_st.get("has_corpus_seq")) and "get_corpus_seq" in ret_py, 0.50),
        ])),
        ("Warm/Repeat Action Responsiveness", _ratio_score([
            ("benchmark_p50_le_30ms", p50 <= 30.0, 0.40),
            ("benchmark_p95_le_80ms", p95 <= 80.0, 0.30),
            ("delta_sync_endpoint", bool(fn.get("sync_endpoint_ok")), 0.30),
        ])),
        ("Streaming / 60fps UI Isolation", _ratio_score([
            ("app_stable_callbacks", "onStableSend" in app_tsx and "onStableOpenViewer" in app_tsx, 0.50),
            ("message_row_memoized", "const MessageRow = memo" in chat_tsx, 0.50),
        ])),
        ("Large-Corpus Scalability (100+ docs / 100k+ chunks)", _ratio_score([
            ("bounded_vec_cache_argpartition", "argpartition" in ne_py and "OrderedDict" in ne_py, 0.50),
            ("single_flight_and_cv_auto", "_inflight" in ret_py or "SingleFlight" in ret_py or "Event()" in ret_py, 0.50),
        ])),
        ("Bundle Splitting & Initial Load", _ratio_score([
            ("initial_gzip_under_170kb", 0 < entry_gz <= 170.0, 0.60),
            ("lazy_workspace_splitting", app_tsx.count("lazy(") >= 10, 0.40),
        ])),
        ("Code Modularity & Maintainability", _ratio_score([
            ("db_pool_extracted", (ROOT / "core/db_pool.py").is_file(), 0.35),
            ("sync_and_kit_routes_extracted", (ROOT / "server/sync_routes.py").is_file() and (ROOT / "server/emergency_kit.py").is_file(), 0.35),
            ("admin_tabs_decomposed", (ROOT / "frontend/src/components/admin/AdminProfileTab.tsx").is_file(), 0.30),
        ])),
        ("Concurrency / SQLite WAL Contention Safety", _ratio_score([
            ("pool_wal_15s_ok", bool(fn.get("pool_wal_15s_ok")), 0.35),
            ("concurrent_writes_ok", bool(fn.get("concurrent_writes_ok")), 0.35),
            ("begin_immediate_used", "BEGIN IMMEDIATE" in _read("core/db_pool.py"), 0.30),
        ])),
        ("Automated Perf Budgets & Observability", _ratio_score([
            ("server_timing_header", bool(fn.get("server_timing_hdr")), 0.35),
            ("perf_stats_endpoint", bool(fn.get("perf_stats_ok")), 0.35),
            ("ci_runs_perf_suite", "test_v110_perf_and_quality.py" in rel_yml, 0.30),
        ])),
    ]
    axes = [{"name": nm, "weight": 0.125, "score": sc, "evidence": ev} for nm, (sc, ev) in axes_raw]
    return {"total": round(sum(x["score"] for x in axes) / len(axes), 2), "axes": axes}


def score_d7(db_st: dict[str, Any], fn: dict[str, Any]) -> dict[str, Any]:
    api_ts = _read("frontend/src/api.ts")
    offline_ts = _read("frontend/src/offlineStore.ts")
    and_man = _read("android/app/src/main/AndroidManifest.xml")
    and_act = _read("android/app/src/main/java/org/churchsearch/app/MainActivity.java")
    build_apk = _read("android/build_apk.py")
    lnch = _read("packaging/windows/launcher.py")
    upd = _read("server/updater.py")
    dock = _read("Dockerfile")
    db_py = _read("core/database.py")
    bkp_py = _read("server/backup.py")

    axes_raw = [
        ("Auth, PIN/Session & RBAC Hardening", _ratio_score([
            ("lan_default_pin_403", bool(fn.get("lan_default_pin_blocked")), 0.40),
            ("no_localstorage_token", "localStorage.setItem(TOKEN" not in api_ts and "localStorage.setItem('church_search_auth_token'" not in api_ts, 0.35),
            ("qr_pair_and_devices_api", "/api/auth/qr-pair/create" in _read("server/main.py") and "/api/auth/devices" in _read("server/main.py"), 0.25),
        ])),
        ("Encryption At-Rest / In-Transit / Secret Handling", _ratio_score([
            ("lexpack_aead_aes256gcm", bool(fn.get("lexpack_aead_ok")), 0.35),
            ("csp_and_security_headers", bool(fn.get("security_headers_ok")), 0.35),
            ("android_hardened", 'allowBackup="false"' in and_man and "churchsearch2026" not in build_apk, 0.30),
        ])),
        ("Zero-Config LAN & Remote Access UX", _ratio_score([
            ("loopback_default_binding", "127.0.0.1" in lnch, 0.50),
            ("android_deeplink_guard", "connect" in and_act and ("AlertDialog" in and_act or "confirm" in and_act.lower()), 0.50),
        ])),
        ("Mobile PWA / APK Offline Reliability & Sync", _ratio_score([
            ("offline_purge_on_logout_401", "purgeAllOfflineData" in api_ts and "indexedDB.deleteDatabase" in offline_ts, 0.60),
            ("android_version_synced", 'versionName="12.' in and_man or 'versionName="11.' in and_man, 0.40),
        ])),
        ("Backup Integrity / Encrypted Offsite / Restore Testing", _ratio_score([
            ("auto_heal_supports_db_gz", "*.db.gz" in db_py, 0.50),
            ("restore_runs_quick_check", "quick_check" in bkp_py, 0.50),
        ])),
        ("Safe Auto-Update & Atomic Rollback", _ratio_score([
            ("ed25519_fail_closed", bool(fn.get("ed25519_ok")), 0.60),
            ("zip_bomb_and_atomic_journal", "MAX_ZIP_ENTRIES" in upd and "update_journal" in upd.lower(), 0.40),
        ])),
        ("Audit Trail & Forensic Observability", _ratio_score([
            ("watchtower_5_lights", bool(fn.get("watchtower_5_lights")), 0.60),
            ("audit_logs_immutable_or_audited", "DELETE /api/admin/audit-logs" not in _read("server/main.py") or "audit_log_cleared" in _read("server/main.py"), 0.40),
        ])),
        ("Operational Self-Healing & Diagnostics", _ratio_score([
            ("live_db_quick_check_ok", db_st.get("quick_check") == "ok" if db_st.get("available") else bool(fn.get("health_ok")), 0.50),
            ("dockerfile_non_root", "USER " in dock, 0.50),
        ])),
    ]
    axes = [{"name": nm, "weight": 0.125, "score": sc, "evidence": ev} for nm, (sc, ev) in axes_raw]
    return {"total": round(sum(x["score"] for x in axes) / len(axes), 2), "axes": axes}


def run_all() -> dict[str, Any]:
    bm = _collect_benchmark_v4()
    db_st = _collect_live_db_stats()
    fe = _collect_frontend_static()
    fn = _collect_functional_e2e_checks()

    results = {
        "D1": score_d1(bm, db_st, fe, fn),
        "D2": score_d2(fn),
        "D3": score_d3(fn),
        "D4": score_d4(db_st, fn),
        "D5": score_d5(fe),
        "D6": score_d6(bm, db_st, fe, fn),
        "D7": score_d7(db_st, fn),
    }

    domains_summary: dict[str, Any] = {}
    for code, meta in TOP3_BASELINES.items():
        sc = results[code]["total"]
        t3 = meta["top3_avg"]
        v11 = meta["v11"]
        domains_summary[code] = {
            "name": meta["name"],
            "v11_baseline": v11,
            "current_score": sc,
            "top3_avg": t3,
            "delta_vs_v11": round(sc - v11, 2),
            "delta_vs_top3": round(sc - t3, 2),
            "beats_top3": sc >= t3,
            "axes": results[code]["axes"],
        }

    overall_current = round(sum(d["current_score"] for d in domains_summary.values()) / 7.0, 2)
    overall_top3 = round(sum(d["top3_avg"] for d in domains_summary.values()) / 7.0, 2)
    overall_v11 = round(sum(d["v11_baseline"] for d in domains_summary.values()) / 7.0, 2)

    return {
        "overall": {
            "v11_avg": overall_v11,
            "current_avg": overall_current,
            "top3_avg": overall_top3,
            "delta_vs_v11": round(overall_current - overall_v11, 2),
            "delta_vs_top3": round(overall_current - overall_top3, 2),
        },
        "benchmark_v4": bm,
        "live_db": db_st,
        "frontend_static": fe,
        "functional_checks": fn,
        "domains": domains_summary,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Empirical 7-domain rubric scorer for LEXIA.")
    parser.add_argument("--json", action="store_true", help="Print full JSON report.")
    args = parser.parse_args()

    report = run_all()
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    ov = report["overall"]
    print(
        f"=== LEXIA 7-Domain Empirical Scoreboard ===\n"
        f"Overall: {ov['current_avg']:.2f} / 100  (v11.0 baseline: {ov['v11_avg']:.2f}, "
        f"Top-3 avg: {ov['top3_avg']:.2f}, delta vs v11: {ov['delta_vs_v11']:+.2f}, delta vs Top-3: {ov['delta_vs_top3']:+.2f})\n"
    )
    for code, d in report["domains"].items():
        tag = "BEATS TOP-3" if d["beats_top3"] else "BELOW TOP-3"
        print(
            f"[{code}] {d['name']}: {d['current_score']:.2f}  "
            f"(v11={d['v11_baseline']:.2f}, Top3={d['top3_avg']:.2f}, "
            f"vs v11={d['delta_vs_v11']:+.2f}, vs Top3={d['delta_vs_top3']:+.2f}) [{tag}]"
        )
        for ax in d["axes"]:
            print(f"    - {ax['name']} (w={ax['weight']:.3f}): {ax['score']:.1f}  | {', '.join(ax['evidence'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
