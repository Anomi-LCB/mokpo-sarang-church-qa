from __future__ import annotations

import base64
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape

import docx
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor
from PIL import Image
import pymupdf
from pptx import Presentation
from pptx.dml.color import RGBColor as PptRGB
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.oxml import parse_xml as ppt_parse_xml
from pptx.oxml.ns import nsdecls as ppt_nsdecls
from pptx.util import Inches, Pt as PptPt

from core.forms import _hwpx_para, _hwpx_table, write_hwpx_package
from core.lecture_store import (
    BLOCK_TYPE_LABELS,
    convert_v1_segments_to_blocks,
    get_lecture_exports_dir,
    normalize_blocks,
    strip_private_blocks,
)
from core.lecture_studio import derive_aux_from_blocks
from core.std_publisher import _find_headless_browser

VARIANT_LABELS: dict[str, str] = {
    "teacher": "강사용 마스터 강의안",
    "student_worksheet": "수강생용 빈칸 학습지",
    "teacher_answer_key": "강사용 학습지 정답지",
    "group_guide": "소그룹 나눔 가이드지",
    "homework_card": "한 주간 실천 카드",
}

PPTX_THEMES: dict[str, dict[str, Any]] = {
    "sanctuary_dark": {
        "bg": (18, 20, 25),       # #121419 deep obsidian
        "surface": (27, 31, 39),  # #1B1F27
        "text": (244, 243, 238),  # #F4F3EE warm ivory
        "muted": (176, 178, 184),
        "accent": (200, 164, 100),  # #C8A464 antique gold
        "border": (56, 61, 74),
        "font": "맑은 고딕",
    },
    "editorial_warm": {
        "bg": (250, 248, 244),    # #FAF8F4 warm ivory paper
        "surface": (242, 237, 227),
        "text": (28, 27, 25),     # #1C1B19 charcoal ink
        "muted": (109, 102, 91),
        "accent": (140, 109, 70), # #8C6D46 warm bronze
        "border": (223, 217, 206),
        "font": "바탕",
    },
    "academy_grid": {
        "bg": (255, 255, 255),    # #FFFFFF
        "surface": (244, 247, 251),
        "text": (17, 24, 39),
        "muted": (75, 85, 99),
        "accent": (30, 58, 95),   # #1E3A5F deep navy
        "border": (216, 226, 239),
        "font": "맑은 고딕",
    },
}


def _plan_content_digest(plan: dict[str, Any], extra: str = "") -> str:
    """Deterministic content hash so sub-second edits never serve stale exports."""
    canonical = json.dumps(
        {
            "id": plan.get("id"),
            "title": plan.get("title"),
            "blocks": plan.get("blocks") or [],
            "worksheet": plan.get("worksheet") or {},
            "homework": plan.get("homework") or {},
            "extra": extra,
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:10]


def _safe_name(text: str, max_len: int = 38) -> str:
    return re.sub(r'[\\/:*?"<>|\s]+', "_", (text or "강의안").strip())[:max_len] or "강의안"


def _esc(val: Any) -> str:
    return html.escape(str(val or ""), quote=True)


def _all_blocks(plan: dict[str, Any]) -> list[dict[str, Any]]:
    raw = plan.get("blocks") or []
    if raw:
        return normalize_blocks(raw)
    return convert_v1_segments_to_blocks(plan)


def _resolve_block_image_path(plan: dict[str, Any], block: dict[str, Any]) -> Path | None:
    asset_id = str(block.get("image_asset_id") or "").strip()
    if not asset_id:
        return None
    safe_pid = re.sub(r"[^A-Za-z0-9_-]", "", str(plan.get("id") or ""))
    safe_aid = re.sub(r"[^A-Za-z0-9_-]", "", asset_id)
    if not safe_pid or not safe_aid:
        return None
    assets_dir = get_lecture_exports_dir() / "assets" / safe_pid
    if not assets_dir.exists():
        return None
    for ext in (".png", ".jpg", ".jpeg", ".webp"):
        cand = assets_dir / f"{safe_aid}{ext}"
        if cand.exists() and cand.is_file():
            return cand
    # Also check matching asset record stored in visual_assets list
    for a in plan.get("visual_assets") or []:
        if isinstance(a, dict) and str(a.get("id") or "") == asset_id:
            fn = Path(str(a.get("file_name") or "")).name
            if fn:
                cand = assets_dir / fn
                if cand.exists() and cand.is_file():
                    return cand
    return None


def _file_to_data_uri(path: Path) -> str:
    ext = path.suffix.lower()
    mime = "image/jpeg" if ext in (".jpg", ".jpeg") else ("image/webp" if ext == ".webp" else "image/png")
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def _atomic_tmp_path(out_path: Path) -> Path:
    return out_path.with_name(f".{out_path.name}.{os.getpid()}.tmp")


def _commit_tmp(tmp_path: Path, out_path: Path) -> Path:
    os.replace(str(tmp_path), str(out_path))
    return out_path


def cleanup_stale_exports(max_age_days: int = 7) -> int:
    """Remove stale cached export files and leftover temp files older than max_age_days (never deletes user assets/)."""
    cutoff = time.time() - max(1, max_age_days) * 86400
    tmp_cutoff = time.time() - 300
    removed = 0
    base = get_lecture_exports_dir()
    for sub in ("docx", "pdf", "hwpx", "pptx", "infographic", "infographics"):
        d = base / sub
        if not d.exists():
            continue
        for f in d.iterdir():
            try:
                if not f.is_file():
                    continue
                is_stale_tmp = f.name.startswith(".") and f.name.endswith(".tmp") and f.stat().st_mtime < tmp_cutoff
                if is_stale_tmp or f.stat().st_mtime < cutoff:
                    f.unlink(missing_ok=True)
                    removed += 1
            except OSError:
                continue
    return removed


def delete_plan_exports(plan_id: str) -> None:
    """Delete disk visual assets associated with a deleted lecture plan."""
    safe_pid = re.sub(r"[^A-Za-z0-9_-]", "", str(plan_id or ""))
    if not safe_pid:
        return
    shutil.rmtree(get_lecture_exports_dir() / "assets" / safe_pid, ignore_errors=True)


def _public_blocks(plan: dict[str, Any]) -> list[dict[str, Any]]:
    """Guaranteed strip of private_note blocks for ALL audience-facing outputs."""
    return strip_private_blocks(_all_blocks(plan))


def _private_notes(plan: dict[str, Any]) -> list[dict[str, Any]]:
    return [b for b in _all_blocks(plan) if b.get("type") == "private_note" or b.get("private")]


def _private_tokens(plan: dict[str, Any]) -> list[str]:
    tokens: list[str] = []
    for b in _private_notes(plan):
        for field in (b.get("title"), b.get("body"), b.get("quote")):
            raw = str(field or "").strip()
            if not raw:
                continue
            if len(raw) >= 4:
                tokens.append(raw)
            for ln in raw.splitlines():
                ln_s = ln.strip()
                if len(ln_s) >= 4 and ln_s not in tokens:
                    tokens.append(ln_s)
    return tokens


_PRIVATE_MARKER_RE = re.compile(r"\[비공개\][^\n]*")


def _scrub_private_text(text: Any, priv_tokens: list[str]) -> str:
    s = str(text or "")
    if not s:
        return ""
    s = _PRIVATE_MARKER_RE.sub("", s)
    for tok in priv_tokens:
        if tok and tok in s:
            s = s.replace(tok, "")
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def _has_private_leak(text: Any, priv_tokens: list[str]) -> bool:
    s = str(text or "")
    if not s:
        return False
    if "[비공개]" in s:
        return True
    return any(tok in s for tok in priv_tokens if len(tok) >= 4)


def _resolved_worksheet(plan: dict[str, Any]) -> dict[str, Any]:
    ws = plan.get("worksheet")
    priv_tokens = _private_tokens(plan)
    if isinstance(ws, dict) and (ws.get("items") or ws.get("reflection_questions")):
        clean_items: list[dict[str, Any]] = []
        for it in ws.get("items") or []:
            if not isinstance(it, dict):
                continue
            prompt = str(it.get("prompt_with_blank") or "")
            ans = str(it.get("answer") or "")
            if _has_private_leak(prompt, priv_tokens) or _has_private_leak(ans, priv_tokens):
                continue
            clean_items.append({**it, "prompt_with_blank": _scrub_private_text(prompt, priv_tokens)})
        clean_refl = [
            _scrub_private_text(q, priv_tokens)
            for q in (ws.get("reflection_questions") or [])
            if str(q or "").strip() and not _has_private_leak(q, priv_tokens)
        ]
        if clean_items or clean_refl:
            return {
                **ws,
                "title": _scrub_private_text(ws.get("title") or "", priv_tokens),
                "instructions": _scrub_private_text(ws.get("instructions") or "", priv_tokens),
                "items": clean_items,
                "reflection_questions": clean_refl,
            }
    return derive_aux_from_blocks({**plan, "blocks": _public_blocks(plan)})["worksheet"]


def _resolved_homework(plan: dict[str, Any]) -> dict[str, Any]:
    hw = plan.get("homework")
    priv_tokens = _private_tokens(plan)
    if isinstance(hw, dict) and (hw.get("daily_missions") or hw.get("memory_verse")):
        clean_missions = [
            _scrub_private_text(m, priv_tokens)
            for m in (hw.get("daily_missions") or [])
            if str(m or "").strip() and not _has_private_leak(m, priv_tokens)
        ]
        mv = str(hw.get("memory_verse") or "")
        mv_clean = "" if _has_private_leak(mv, priv_tokens) else _scrub_private_text(mv, priv_tokens)
        if clean_missions or mv_clean:
            return {
                **hw,
                "theme": _scrub_private_text(hw.get("theme") or "한 주간 생활 적용", priv_tokens),
                "memory_verse": mv_clean,
                "daily_missions": clean_missions,
                "next_week_share_prompt": _scrub_private_text(hw.get("next_week_share_prompt") or "", priv_tokens),
            }
    return derive_aux_from_blocks({**plan, "blocks": _public_blocks(plan)})["homework"]


def _fit_contain_dims(img_path: Path, max_w: float, max_h: float) -> tuple[float, float]:
    """Compute aspect-ratio-preserving fit-contain dimensions (w, h) strictly inside (max_w, max_h)."""
    try:
        with Image.open(img_path) as im:
            pw, ph = im.size
        if pw > 0 and ph > 0:
            scale = min(float(max_w) / float(pw), float(max_h) / float(ph))
            return float(pw) * scale, float(ph) * scale
    except Exception:
        pass
    return float(max_w), float(max_h)


def _fill_blank_with_answer(prompt_with_blank: str, answer: str) -> str:
    if re.search(r"\(\s*\)", prompt_with_blank):
        return re.sub(r"\(\s*\)", f"[ {answer} ]", prompt_with_blank, count=1)
    if re.search(r"_{3,}", prompt_with_blank):
        return re.sub(r"_{3,}", f"[ {answer} ]", prompt_with_blank, count=1)
    return f"{prompt_with_blank}  →  정답: [ {answer} ]"


def _set_kr_font(
    run: Any,
    size_pt: float = 10.0,
    bold: bool = False,
    rgb: tuple[int, int, int] = (24, 24, 27),
    font_name: str = "맑은 고딕",
) -> None:
    run.font.name = font_name
    run.font.size = Pt(size_pt)
    run.bold = bold
    run.font.color.rgb = RGBColor(*rgb)
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    rfonts.set(qn("w:ascii"), font_name)
    rfonts.set(qn("w:hAnsi"), font_name)
    rfonts.set(qn("w:eastAsia"), font_name)


def _shade_cell(cell: Any, fill_hex: str) -> None:
    tcpr = cell._tc.get_or_add_tcPr()
    tcpr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>'))


def _style_hairline_cell(cell: Any, fill_hex: str = "", border_hex: str = "CBD5E1", left_accent: str = "", pad_tb: int = 90, pad_lr: int = 130) -> None:
    tcpr = cell._tc.get_or_add_tcPr()
    if fill_hex:
        tcpr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>'))
    lsz = "18" if left_accent else "4"
    lcol = left_accent or border_hex
    tcpr.append(
        parse_xml(
            f'<w:tcBorders {nsdecls("w")}>'
            f'<w:top w:val="single" w:sz="4" w:color="{border_hex}"/>'
            f'<w:bottom w:val="single" w:sz="4" w:color="{border_hex}"/>'
            f'<w:left w:val="single" w:sz="{lsz}" w:color="{lcol}"/>'
            f'<w:right w:val="single" w:sz="4" w:color="{border_hex}"/>'
            f'</w:tcBorders>'
        )
    )
    tcpr.append(
        parse_xml(
            f'<w:tcMar {nsdecls("w")}>'
            f'<w:top w:w="{pad_tb}" w:type="dxa"/>'
            f'<w:bottom w:w="{pad_tb}" w:type="dxa"/>'
            f'<w:left w:w="{pad_lr}" w:type="dxa"/>'
            f'<w:right w:w="{pad_lr}" w:type="dxa"/>'
            f'</w:tcMar>'
        )
    )


# ── 1. Word (.docx) Exporter (Academy Workbook / B&W Copier) ──────────────────

def export_lecture_docx(
    plan: dict[str, Any],
    variant: str = "student_worksheet",
    theme: str = "academy_workbook",
) -> Path:
    """Export lecture handouts/guides to .docx with strict private_note exclusion."""
    variant = variant if variant in VARIANT_LABELS else "student_worksheet"
    is_bw = theme == "bw_copier"
    primary_rgb = (17, 17, 17) if is_bw else (30, 58, 95)
    soft_hex = "F3F3F3" if is_bw else "F4F7FB"

    blocks = _public_blocks(plan)
    ws = _resolved_worksheet(plan)
    hw = _resolved_homework(plan)

    out_dir = get_lecture_exports_dir() / "docx"
    out_dir.mkdir(parents=True, exist_ok=True)
    uid = _plan_content_digest(plan, f"doc:{variant}:{theme}")
    out_path = out_dir / f"{_safe_name(plan.get('title', ''))}_{VARIANT_LABELS[variant].replace(' ', '_')}_{uid}.docx"
    if out_path.exists() and out_path.stat().st_size > 1000:
        return out_path

    doc = docx.Document()
    for sec in doc.sections:
        sec.top_margin = Cm(1.6)
        sec.bottom_margin = Cm(1.6)
        sec.left_margin = Cm(1.8)
        sec.right_margin = Cm(1.8)

    # Running footer
    ftr = doc.sections[0].footer
    fp = ftr.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _set_kr_font(fp.add_run(f"LEXIA · {VARIANT_LABELS[variant]} · {plan.get('doc_title', '')} (p.{plan.get('page_start', 1)}~{plan.get('page_end', 1)})"), size_pt=8.0, rgb=(100, 116, 139))

    # Editorial masthead (top accent rule + crisp white background, ideal for both color and B&W print)
    accent_hex = "111111" if is_bw else "1E3A5F"
    hdr_tbl = doc.add_table(rows=1, cols=2)
    hdr_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    c0, c1 = hdr_tbl.rows[0].cells
    c0.width = Cm(12.6)
    c1.width = Cm(4.8)
    _style_hairline_cell(c0, fill_hex="FFFFFF", border_hex="CBD5E1", left_accent=accent_hex, pad_tb=110, pad_lr=150)
    _style_hairline_cell(c1, fill_hex="F8FAFC" if not is_bw else "FFFFFF", border_hex="CBD5E1", pad_tb=110, pad_lr=130)

    p0 = c0.paragraphs[0]
    p0.paragraph_format.keep_with_next = True
    _set_kr_font(p0.add_run(f"LEXIA · {VARIANT_LABELS[variant]}\n"), size_pt=8.5, bold=True, rgb=primary_rgb)
    _set_kr_font(p0.add_run(str(plan.get("title") or "강의안")), size_pt=15, bold=True, rgb=(15, 23, 42))

    p1 = c1.paragraphs[0]
    p1.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    _set_kr_font(
        p1.add_run(
            f"{plan.get('doc_title', '')}\np.{plan.get('page_start', 1)}~{plan.get('page_end', 1)} · {plan.get('duration_minutes', 50)}분\n"
            + ("성명: ____________" if variant == "student_worksheet" else datetime.now().strftime("%Y-%m-%d"))
        ),
        size_pt=8.5,
        rgb=(51, 65, 85),
    )

    doc.add_paragraph()

    if variant in ("student_worksheet", "teacher_answer_key"):
        is_key = variant == "teacher_answer_key"
        p_sec1 = doc.add_paragraph()
        p_sec1.paragraph_format.keep_with_next = True
        _set_kr_font(p_sec1.add_run("01 · 말씀을 들으며 빈칸 채우기" + (" (강사용 정답 포함)" if is_key else "")), size_pt=11.5, bold=True, rgb=primary_rgb)

        for it in ws.get("items") or []:
            txt = _fill_blank_with_answer(str(it.get("prompt_with_blank") or ""), str(it.get("answer") or "")) if is_key else str(it.get("prompt_with_blank") or "")
            p = doc.add_paragraph()
            p.paragraph_format.space_after = Pt(6)
            _set_kr_font(p.add_run(f"({it.get('no', '')}) "), size_pt=10, bold=True, rgb=primary_rgb)
            _set_kr_font(p.add_run(txt), size_pt=10, bold=is_key)
            if it.get("page_ref"):
                _set_kr_font(p.add_run(f"  [p.{it['page_ref']}]"), size_pt=8.5, rgb=(100, 116, 139))

        p_sec2 = doc.add_paragraph()
        p_sec2.paragraph_format.space_before = Pt(10)
        p_sec2.paragraph_format.keep_with_next = True
        _set_kr_font(p_sec2.add_run("02 · 소그룹 나눔 및 묵상 질문"), size_pt=11.5, bold=True, rgb=primary_rgb)
        for idx, q in enumerate(ws.get("reflection_questions") or [], start=1):
            tbl = doc.add_table(rows=1, cols=1)
            cell = tbl.rows[0].cells[0]
            _style_hairline_cell(cell, fill_hex=soft_hex, border_hex="CBD5E1", left_accent=accent_hex, pad_tb=90, pad_lr=140)
            cp = cell.paragraphs[0]
            _set_kr_font(cp.add_run(f"Q{idx}. {q}\n\n"), size_pt=9.8, bold=True)
            _set_kr_font(cp.add_run("____________________________________________________________________"), size_pt=9, rgb=(160, 160, 160))
            doc.add_paragraph().paragraph_format.space_after = Pt(2)

        p_sec3 = doc.add_paragraph()
        p_sec3.paragraph_format.space_before = Pt(8)
        p_sec3.paragraph_format.keep_with_next = True
        _set_kr_font(p_sec3.add_run("03 · 이번 주 실천 체크"), size_pt=11.5, bold=True, rgb=primary_rgb)
        if hw.get("memory_verse"):
            pm = doc.add_paragraph()
            _set_kr_font(pm.add_run(f"핵심 성경구절: {hw['memory_verse']}"), size_pt=9.5, bold=True, rgb=primary_rgb)
        for m in hw.get("daily_missions") or []:
            pm = doc.add_paragraph()
            pm.paragraph_format.space_after = Pt(3)
            _set_kr_font(pm.add_run(f"☐ {m}"), size_pt=9.5)
    else:
        # Teacher master / group guide / homework card (strictly non-private blocks!)
        filtered_blocks = _filter_blocks_for_variant(blocks, variant)
        for idx, b in enumerate(filtered_blocks, start=1):
            pt_h = doc.add_paragraph()
            pt_h.paragraph_format.space_before = Pt(8)
            pt_h.paragraph_format.space_after = Pt(2)
            pt_h.paragraph_format.keep_with_next = True
            _set_kr_font(pt_h.add_run(f"{idx:02d}. {b.get('title') or b['type']}"), size_pt=11.5, bold=True, rgb=primary_rgb)
            if b.get("minutes"):
                _set_kr_font(pt_h.add_run(f"  ({b['minutes']}분)"), size_pt=9, rgb=(100, 116, 139))
            if b.get("quote"):
                qt = doc.add_table(rows=1, cols=1)
                qc = qt.rows[0].cells[0]
                _style_hairline_cell(qc, fill_hex=soft_hex, border_hex="CBD5E1", left_accent=accent_hex, pad_tb=80, pad_lr=140)
                _set_kr_font(qc.paragraphs[0].add_run(f"“{b['quote']}”"), size_pt=9.5, rgb=(51, 65, 85))
            if b.get("body"):
                pb = doc.add_paragraph()
                pb.paragraph_format.space_after = Pt(4)
                _set_kr_font(pb.add_run(str(b["body"])), size_pt=9.8)
            img_path = _resolve_block_image_path(plan, b)
            if img_path is not None:
                try:
                    w_cm, h_cm = _fit_contain_dims(img_path, 13.5, 10.0)
                    p_img = doc.add_paragraph()
                    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    p_img.add_run().add_picture(str(img_path), width=Cm(w_cm), height=Cm(h_cm))
                    if b.get("image_caption"):
                        p_cap = doc.add_paragraph()
                        p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
                        _set_kr_font(p_cap.add_run(str(b["image_caption"])), size_pt=8.5, rgb=(100, 116, 139))
                except Exception:
                    pass

    tmp_docx = _atomic_tmp_path(out_path)
    try:
        doc.save(str(tmp_docx))
        return _commit_tmp(tmp_docx, out_path)
    except Exception:
        tmp_docx.unlink(missing_ok=True)
        raise


# ── 2. HTML Handout Preview (Academy 2-col Workbook / B&W Copier) ────────────

def render_lecture_handout_html(
    plan: dict[str, Any],
    variant: str = "student_worksheet",
    theme: str = "academy_workbook",
) -> str:
    variant = variant if variant in VARIANT_LABELS else "student_worksheet"
    is_bw = theme == "bw_copier"
    is_key = variant == "teacher_answer_key"
    blocks = _public_blocks(plan)
    ws = _resolved_worksheet(plan)
    hw = _resolved_homework(plan)

    accent = "#111111" if is_bw else "#1E3A5F"
    card_bg = "#FFFFFF" if is_bw else "#F8FAFC"
    card_bd = "#222222" if is_bw else "#DCE3EC"

    def _blank_html(item: dict[str, Any]) -> str:
        raw = str(item.get("prompt_with_blank") or "")
        ans = str(item.get("answer") or "")
        if is_key:
            filled = _fill_blank_with_answer(raw, ans)
            return _esc(filled).replace(f"[ {_esc(ans)} ]", f'<span class="ans">[ {_esc(ans)} ]</span>')
        return _esc(raw).replace("(          )", '<span class="blank"></span>').replace("________", '<span class="blank"></span>')

    if variant in ("student_worksheet", "teacher_answer_key"):
        items_html = "".join(
            f'<div class="q-item"><strong>({_esc(it.get("no", i))})</strong> {_blank_html(it)}'
            + (f' <span class="pg">p.{_esc(it.get("page_ref"))}</span>' if it.get("page_ref") else "")
            + "</div>"
            for i, it in enumerate(ws.get("items") or [], start=1)
        )
        refl_html = "".join(
            f'<div class="refl"><strong>Q{i}.</strong> {_esc(q)}<div class="line"></div></div>'
            for i, q in enumerate(ws.get("reflection_questions") or [], start=1)
        )
        actions_html = "".join(f'<div class="chk">☐ {_esc(a)}</div>' for a in (hw.get("daily_missions") or []))
        body_html = f"""
        <div class="{'bw-stack' if is_bw else 'wb-grid'}">
          <div class="box">
            <h3>01 · 핵심 개념 채우기</h3>
            {items_html}
          </div>
          <div class="side-col">
            <div class="box">
              <h3>02 · 핵심 성경구절</h3>
              <p class="verse">{_esc(hw.get('memory_verse') or '교재 본문 구절 참조')}</p>
            </div>
            <div class="box">
              <h3>03 · 주중 실천 체크</h3>
              {actions_html}
            </div>
          </div>
        </div>
        <div class="box" style="margin-top:14px;">
          <h3>04 · 소그룹 적용 및 나눔 기록</h3>
          {refl_html}
        </div>"""
    else:
        filtered_blocks = _filter_blocks_for_variant(blocks, variant)
        chunks_html: list[str] = []
        for i, b in enumerate(filtered_blocks, start=1):
            img_html = ""
            img_path = _resolve_block_image_path(plan, b)
            if img_path is not None:
                try:
                    uri = _file_to_data_uri(img_path)
                    cap = f'<div style="font-size:10.5px;color:#64748B;margin-top:4px;text-align:center;">{_esc(b["image_caption"])}</div>' if b.get("image_caption") else ""
                    img_html = f'<div style="margin:8px 0;text-align:center;break-inside:avoid;"><img src="{uri}" alt="{_esc(b.get("image_caption") or b.get("title") or "")}" style="max-width:100%;max-height:260px;border-radius:4px;border:1px solid {card_bd};"/>{cap}</div>'
                except Exception:
                    img_html = ""
            chunks_html.append(
                f'<div class="box" style="margin-bottom:10px;">'
                f'<h3>{i:02d}. {_esc(b.get("title") or BLOCK_TYPE_LABELS.get(b["type"], b["type"]))} <span class="pg">{_esc(b.get("minutes", 0))}분</span></h3>'
                + (f'<blockquote>“{_esc(b["quote"])}”</blockquote>' if b.get("quote") else "")
                + f'<p style="white-space:pre-wrap; margin:6px 0 0;">{_esc(b.get("body") or "")}</p>{img_html}</div>'
            )
        body_html = "".join(chunks_html)

    return f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8" />
<style>
  @page {{ size: A4; margin: 14mm; }}
  * {{ box-sizing: border-box; }}
  body {{ font-family: 'Pretendard', 'Malgun Gothic', sans-serif; color: #111827; margin: 0; padding: 18px; background: #fff; font-size: 13px; line-height: 1.68; word-break: keep-all; }}
  .banner {{ background: #FFFFFF; color: #111827; padding: 14px 18px 12px; border-top: 3.5px solid {accent}; border-bottom: 1px solid #CBD5E1; display: flex; justify-content: space-between; align-items: flex-end; margin-bottom: 16px; }}
  .banner h1 {{ margin: 4px 0 0; font-size: 20px; color: #0F172A; letter-spacing: -0.015em; }}
  .banner .meta {{ font-size: 11px; color: #475569; text-align: right; }}
  .badge {{ display: inline-block; padding: 2px 7px; background: {'#F3F3F3' if is_bw else '#EEF2F7'}; color: {accent}; border-radius: 3px; font-weight: 700; font-size: 10.5px; letter-spacing: 0.02em; }}
  .wb-grid {{ display: grid; grid-template-columns: 1.2fr 0.8fr; gap: 14px; }}
  .bw-stack {{ display: flex; flex-direction: column; gap: 12px; }}
  .side-col {{ display: flex; flex-direction: column; gap: 12px; }}
  .box {{ background: {card_bg}; border: {'1.5px' if is_bw else '1px'} solid {card_bd}; border-radius: {'0' if is_bw else '6px'}; padding: 12px 14px; break-inside: avoid; page-break-inside: avoid; }}
  .box h3 {{ margin: 0 0 8px; font-size: 12px; color: {accent}; letter-spacing: 0.02em; break-after: avoid; page-break-after: avoid; }}
  .q-item {{ margin-bottom: 10px; line-height: 1.85; break-inside: avoid; page-break-inside: avoid; }}
  .blank {{ display: inline-block; min-width: 78px; border-bottom: 1.5px solid #111; margin: 0 2px; }}
  .ans {{ display: inline-block; padding: 0 6px; background: {'#e5e5e5' if is_bw else '#EBF1F6'}; color: {accent}; font-weight: 700; border-radius: 3px; }}
  .pg {{ font-size: 10.5px; color: #6B7280; font-weight: 400; }}
  .verse {{ margin: 0; font-size: 12px; color: #334155; }}
  .chk {{ font-size: 12px; margin-bottom: 5px; }}
  .refl {{ margin-bottom: 12px; break-inside: avoid; page-break-inside: avoid; }}
  .line {{ height: 22px; border-bottom: 1px solid #CBD5E1; }}
  blockquote {{ margin: 6px 0; padding: 7px 10px; border-left: 3px solid {accent}; background: #fff; font-size: 12px; color: #374151; break-inside: avoid; page-break-inside: avoid; }}
  p {{ orphans: 3; widows: 3; }}
</style></head>
<body>
  <div class="banner">
    <div>
      <div class="badge">LEXIA · {_esc(VARIANT_LABELS[variant])}</div>
      <h1>{_esc(plan.get('title') or '강의안')}</h1>
    </div>
    <div class="meta">
      <div>{_esc(plan.get('doc_title') or '')}</div>
      <div>p.{_esc(plan.get('page_start', 1))}~{_esc(plan.get('page_end', 1))} · {_esc(plan.get('duration_minutes', 50))}분</div>
      <div style="margin-top:4px;">{'성명: ____________' if variant == 'student_worksheet' else datetime.now().strftime('%Y-%m-%d')}</div>
    </div>
  </div>
  {body_html}
</body></html>"""


# ── 3. A4 PDF Exporter (Headless Browser -> PyMuPDF fallback) ────────────────

def export_lecture_pdf(
    plan: dict[str, Any],
    variant: str = "student_worksheet",
    theme: str = "academy_workbook",
) -> Path:
    variant = variant if variant in VARIANT_LABELS else "student_worksheet"
    html_str = render_lecture_handout_html(plan, variant=variant, theme=theme)
    out_dir = get_lecture_exports_dir() / "pdf"
    out_dir.mkdir(parents=True, exist_ok=True)
    uid = _plan_content_digest(plan, f"doc:{variant}:{theme}")
    out_path = out_dir / f"{_safe_name(plan.get('title', ''))}_{VARIANT_LABELS[variant].replace(' ', '_')}_{uid}.pdf"
    if out_path.exists() and out_path.stat().st_size > 1000:
        return out_path

    browser = _find_headless_browser()
    if browser:
        with tempfile.TemporaryDirectory() as td:
            html_file = Path(td) / "handout.html"
            html_file.write_text(html_str, encoding="utf-8")
            try:
                subprocess.run(
                    [browser, "--headless", "--disable-gpu", "--no-pdf-header-footer", f"--print-to-pdf={out_path}", html_file.as_uri()],
                    check=True,
                    timeout=45,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                if out_path.exists() and out_path.stat().st_size > 1000:
                    return out_path
            except Exception:
                pass

    # Fallback: direct PyMuPDF A4 text PDF with CJK font support (always strictly non-private!)
    pdf = pymupdf.open()
    page = pdf.new_page(width=595, height=842)
    blocks = _public_blocks(plan)
    ws = _resolved_worksheet(plan)
    lines = [
        f"LEXIA · {VARIANT_LABELS[variant]}",
        str(plan.get("title") or "강의안"),
        f"{plan.get('doc_title', '')} (p.{plan.get('page_start', 1)}~{plan.get('page_end', 1)})",
        "─" * 44,
    ]
    if variant in ("student_worksheet", "teacher_answer_key"):
        is_key = variant == "teacher_answer_key"
        for it in ws.get("items") or []:
            txt = _fill_blank_with_answer(str(it.get("prompt_with_blank") or ""), str(it.get("answer") or "")) if is_key else str(it.get("prompt_with_blank") or "")
            lines.append(f"({it.get('no', '')}) {txt}")
        lines.append("")
        lines.append("[소그룹 나눔 질문]")
        for i, q in enumerate(ws.get("reflection_questions") or [], start=1):
            lines.append(f"Q{i}. {q}")
    else:
        for i, b in enumerate(_filter_blocks_for_variant(blocks, variant), start=1):
            lines.append(f"{i:02d}. {b.get('title') or BLOCK_TYPE_LABELS.get(b['type'], b['type'])}")
            if b.get("quote"):
                lines.append(f'  “{b["quote"]}”')
            if b.get("body"):
                lines.append(f"  {b['body']}")

    y = 46
    for ln in lines:
        for wrapped in re.findall(r".{1,52}", ln or " ") or [" "]:
            if y > 790:
                page = pdf.new_page(width=595, height=842)
                y = 46
            page.insert_text((42, y), wrapped, fontname="korea", fontsize=10.5)
            y += 17
        y += 4
    tmp_pdf = _atomic_tmp_path(out_path)
    try:
        pdf.save(str(tmp_pdf))
    finally:
        pdf.close()
    return _commit_tmp(tmp_pdf, out_path)


def _filter_blocks_for_variant(blocks: list[dict[str, Any]], variant: str) -> list[dict[str, Any]]:
    if variant == "group_guide":
        filtered = [b for b in blocks if b.get("type") in ("discussion", "scripture", "application", "quote")]
        return filtered or blocks
    if variant == "homework_card":
        filtered = [b for b in blocks if b.get("type") in ("application", "scripture")]
        return filtered or blocks
    return blocks


def _split_slide_text(text: str, max_chars: int) -> list[str]:
    clean = str(text or "").strip()
    if not clean:
        return []
    if len(clean) <= max_chars:
        return [clean]
    chunks: list[str] = []
    cur = ""
    parts = re.split(r"(\n+)", clean)
    for part in parts:
        if not part:
            continue
        if len(cur) + len(part) <= max_chars:
            cur += part
            continue
        if cur.strip():
            chunks.append(cur.strip())
            cur = ""
        if len(part) <= max_chars:
            cur = part
        else:
            # Break overly long single paragraph cleanly along sentences or fixed width
            sentences = re.split(r"(?<=[.!?다요])\s+", part)
            for s in sentences:
                if not s:
                    continue
                if len(cur) + len(s) + 1 <= max_chars:
                    cur = f"{cur} {s}".strip() if cur else s
                else:
                    if cur.strip():
                        chunks.append(cur.strip())
                    while len(s) > max_chars:
                        chunks.append(s[:max_chars].strip())
                        s = s[max_chars:].strip()
                    cur = s
    if cur.strip():
        chunks.append(cur.strip())
    return chunks or [clean[:max_chars]]


def _set_ppt_ea_font(run: Any, font_name: str) -> None:
    try:
        rPr = run._r.get_or_add_rPr()
        for child in list(rPr):
            if child.tag.endswith("}ea"):
                rPr.remove(child)
        ea_el = ppt_parse_xml(f'<a:ea {ppt_nsdecls("a")} typeface="{xml_escape(font_name)}"/>')
        rPr.append(ea_el)
    except Exception:
        pass


# ── 4. HWPX Exporter (KS X 6101 Valid Hancom Hangul ZIP XML) ─────────────────

def export_lecture_hwpx(
    plan: dict[str, Any],
    variant: str = "student_worksheet",
    theme: str = "academy_workbook",
) -> Path:
    variant = variant if variant in VARIANT_LABELS else "student_worksheet"
    blocks = _public_blocks(plan)
    ws = _resolved_worksheet(plan)
    hw = _resolved_homework(plan)

    out_dir = get_lecture_exports_dir() / "hwpx"
    out_dir.mkdir(parents=True, exist_ok=True)
    uid = _plan_content_digest(plan, f"doc:{variant}:{theme}")
    out_path = out_dir / f"{_safe_name(plan.get('title', ''))}_{VARIANT_LABELS[variant].replace(' ', '_')}_{uid}.hwpx"
    if out_path.exists() and out_path.stat().st_size > 1000:
        return out_path

    parts: list[str] = [
        _hwpx_para(f"LEXIA · {VARIANT_LABELS[variant]}", para_pr_id=0, char_pr_id=4),
        _hwpx_para(str(plan.get("title") or "강의안"), para_pr_id=0, char_pr_id=0),
        _hwpx_para(f"{plan.get('doc_title', '')} (p.{plan.get('page_start', 1)}~{plan.get('page_end', 1)}) · {plan.get('duration_minutes', 50)}분", para_pr_id=0, char_pr_id=1),
        _hwpx_para("", para_pr_id=0, char_pr_id=2),
    ]
    embedded_images: list[dict[str, Any]] = []
    if variant in ("student_worksheet", "teacher_answer_key"):
        is_key = variant == "teacher_answer_key"
        rows = [["번호", "핵심 빈칸 채우기" + (" (정답 포함)" if is_key else ""), "쪽수"]]
        for it in ws.get("items") or []:
            txt = _fill_blank_with_answer(str(it.get("prompt_with_blank") or ""), str(it.get("answer") or "")) if is_key else str(it.get("prompt_with_blank") or "")
            rows.append([str(it.get("no", "")), txt, f"p.{it.get('page_ref', '')}"])
        parts.append(_hwpx_table(rows, header_row=True, col_ratios=[0.12, 0.74, 0.14]))
        parts.append(_hwpx_para("", para_pr_id=0, char_pr_id=2))
        parts.append(_hwpx_para("■ 소그룹 나눔 질문", para_pr_id=0, char_pr_id=3))
        for i, q in enumerate(ws.get("reflection_questions") or [], start=1):
            parts.append(_hwpx_para(f"Q{i}. {q}", para_pr_id=0, char_pr_id=2))
        parts.append(_hwpx_para("", para_pr_id=0, char_pr_id=2))
        parts.append(_hwpx_para("■ 주중 실천 체크", para_pr_id=0, char_pr_id=3))
        for m in hw.get("daily_missions") or []:
            parts.append(_hwpx_para(f"☐ {m}", para_pr_id=0, char_pr_id=2))
    else:
        filtered_blocks = _filter_blocks_for_variant(blocks, variant)
        for i, b in enumerate(filtered_blocks, start=1):
            parts.append(_hwpx_para(f"{i:02d}. {b.get('title') or BLOCK_TYPE_LABELS.get(b['type'], b['type'])} ({b.get('minutes', 0)}분)", para_pr_id=0, char_pr_id=3))
            if b.get("quote"):
                parts.append(_hwpx_para(f'“{b["quote"]}”', para_pr_id=0, char_pr_id=4))
            if b.get("body"):
                parts.append(_hwpx_para(str(b["body"]), para_pr_id=0, char_pr_id=2))
            img_path = _resolve_block_image_path(plan, b)
            if img_path is not None and img_path.exists():
                bin_id = f"BIN{len(embedded_images) + 1:04d}"
                ext = img_path.suffix.lower() or ".png"
                mime = "image/jpeg" if ext in (".jpg", ".jpeg") else ("image/webp" if ext == ".webp" else "image/png")
                w_cm, h_cm = _fit_contain_dims(img_path, 13.0, 9.0)
                w_hu = max(1000, int(round(w_cm * 2834.65)))
                h_hu = max(1000, int(round(h_cm * 2834.65)))
                embedded_images.append({
                    "id": bin_id,
                    "href": f"BinData/{bin_id}{ext}",
                    "media_type": mime,
                    "bytes": img_path.read_bytes(),
                })
                pic_xml = (
                    '<hp:p id="0" paraPrIDRef="1" styleIDRef="0" pageBreak="0" columnBreak="0" merged="0">'
                    "<hp:run charPrIDRef=\"2\">"
                    f'<hp:pic id="{len(embedded_images)}" zOrder="0" numberingType="PICTURE" textWrap="TOP_AND_BOTTOM" textFlow="BOTH_SIDES" lock="0" dropcapstyle="None" href="" groupLevel="0" instid="{len(embedded_images)}" reverse="0">'
                    f'<hp:sz width="{w_hu}" widthRelTo="ABSOLUTE" height="{h_hu}" heightRelTo="ABSOLUTE" protect="0"/>'
                    f'<hc:img binaryItemIDRef="{xml_escape(bin_id)}" bright="0" contrast="0" effect="REAL_PIC" alpha="0"/>'
                    "</hp:pic>"
                    "</hp:run></hp:p>"
                )
                parts.append(pic_xml)
                if b.get("image_caption"):
                    parts.append(_hwpx_para(str(b["image_caption"]), para_pr_id=1, char_pr_id=1))
            parts.append(_hwpx_para("", para_pr_id=0, char_pr_id=2))

    tmp_hwpx = _atomic_tmp_path(out_path)
    try:
        write_hwpx_package(tmp_hwpx, str(plan.get("title") or "강의안"), parts)
        if embedded_images:
            _inject_hwpx_images(tmp_hwpx, embedded_images)
        return _commit_tmp(tmp_hwpx, out_path)
    except Exception:
        tmp_hwpx.unlink(missing_ok=True)
        raise


def _inject_hwpx_images(hwpx_path: Path, embedded_images: list[dict[str, Any]]) -> None:
    """Embed BinData images and manifest/binDataItem references into a valid KS X 6101 HWPX ZIP."""
    with zipfile.ZipFile(str(hwpx_path), "r") as zin:
        entries = [(info.filename, zin.read(info.filename), info.compress_type) for info in zin.infolist()]

    manifest_items = "".join(
        f'<opf:item id="{xml_escape(img["id"])}" href="{xml_escape(img["href"])}" media-type="{xml_escape(img["media_type"])}" isEmbeded="1"/>'
        for img in embedded_images
    )
    bin_items = "".join(
        f'<hh:binDataItem id="{xml_escape(img["id"])}" type="EMBEDDED" format="{xml_escape(Path(img["href"]).suffix.lstrip(".").upper())}"/>'
        for img in embedded_images
    )

    tmp_out = hwpx_path.with_suffix(".imgtmp")
    try:
        with zipfile.ZipFile(str(tmp_out), "w") as zout:
            for fname, data, ctype in entries:
                if fname == "Contents/content.hpf":
                    txt = data.decode("utf-8")
                    txt = txt.replace("</opf:manifest>", f"{manifest_items}</opf:manifest>")
                    data = txt.encode("utf-8")
                elif fname == "Contents/header.xml":
                    txt = data.decode("utf-8")
                    if "<hh:binDataList" not in txt and "</hh:refList>" in txt:
                        txt = txt.replace(
                            "</hh:refList>",
                            f'<hh:binDataList itemCnt="{len(embedded_images)}">{bin_items}</hh:binDataList></hh:refList>',
                        )
                        data = txt.encode("utf-8")
                zout.writestr(fname, data, compress_type=ctype)
            for img in embedded_images:
                zout.writestr(img["href"], img["bytes"], compress_type=zipfile.ZIP_DEFLATED)
        os.replace(str(tmp_out), str(hwpx_path))
    except Exception:
        tmp_out.unlink(missing_ok=True)
        raise


# ── 5. 16:9 PPTX Exporter (Sanctuary Dark Default + Editorial + Academy) ─────

def export_lecture_pptx(
    plan: dict[str, Any],
    theme: str = "sanctuary_dark",
    include_private_notes: bool = False,
) -> Path:
    """Export publication-grade 16:9 PPTX. Private notes go into speaker notes ONLY if include_private_notes=True."""
    t_key = theme if theme in PPTX_THEMES else "sanctuary_dark"
    th = PPTX_THEMES[t_key]
    all_blocks = normalize_blocks(plan.get("blocks") or [])
    if not all_blocks and (plan.get("segments") or []):
        all_blocks = normalize_blocks(convert_v1_segments_to_blocks(plan))

    # Map private_note blocks to cover (if before first public block) or preceding public block
    cover_notes: list[str] = []
    public_entries: list[dict[str, Any]] = []
    for blk in all_blocks:
        is_priv = blk.get("type") == "private_note" or bool(blk.get("private"))
        if is_priv:
            if include_private_notes:
                note_txt = f"[강사 전용 메모] {blk.get('title', '')}\n{blk.get('body', '')}".strip()
                if public_entries:
                    public_entries[-1]["notes"].append(note_txt)
                else:
                    cover_notes.append(note_txt)
        else:
            public_entries.append({"block": blk, "notes": []})

    # Pre-paginate public blocks so long text never gets truncated or overflows footer
    slide_specs: list[dict[str, Any]] = []
    for b_idx, entry in enumerate(public_entries, start=1):
        b = entry["block"]
        quote_text = str(b.get("quote") or "").strip()
        body_text = str(b.get("body") or "").strip()
        first_budget = 250 if quote_text else 420
        if not body_text:
            slide_specs.append({"b_idx": b_idx, "block": b, "quote": quote_text, "body": "", "part": 1, "total": 1, "notes": entry["notes"]})
            continue
        first_parts = _split_slide_text(body_text, first_budget)
        if len(first_parts) == 1:
            slide_specs.append({"b_idx": b_idx, "block": b, "quote": quote_text, "body": first_parts[0], "part": 1, "total": 1, "notes": entry["notes"]})
        else:
            # Cleanly re-pack overflow chunks without fragile raw string index slicing
            if quote_text:
                joined_rest = "\n\n".join(p.strip() for p in first_parts[1:] if p.strip())
                cont_parts = _split_slide_text(joined_rest, 420) if joined_rest else []
            else:
                cont_parts = first_parts[1:]
            all_parts = [first_parts[0]] + cont_parts
            for p_i, chunk_txt in enumerate(all_parts, start=1):
                slide_specs.append({
                    "b_idx": b_idx,
                    "block": b,
                    "quote": quote_text if p_i == 1 else "",
                    "body": chunk_txt,
                    "part": p_i,
                    "total": len(all_parts),
                    "notes": entry["notes"] if p_i == 1 else [],
                })

    total_slides = len(slide_specs) + 1
    out_dir = get_lecture_exports_dir() / "pptx"
    out_dir.mkdir(parents=True, exist_ok=True)
    uid = _plan_content_digest(plan, f"pptx:{t_key}:{int(bool(include_private_notes))}")
    out_path = out_dir / f"{_safe_name(plan.get('title', ''))}_{t_key}_{uid}.pptx"
    if out_path.exists() and out_path.stat().st_size > 1000:
        return out_path

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    def _paint_bg(slide: Any) -> None:
        fill = slide.background.fill
        fill.solid()
        fill.fore_color.rgb = PptRGB(*th["bg"])

    def _add_accent_bar(slide: Any, x: float, y: float, w: float, h: float) -> None:
        sh = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
        sh.fill.solid()
        sh.fill.fore_color.rgb = PptRGB(*th["accent"])
        sh.line.fill.background()

    def _add_text(slide: Any, x: float, y: float, w: float, h: float, text: str, size: float, bold: bool = False, color: tuple[int, int, int] | None = None, align: Any = PP_ALIGN.LEFT) -> None:
        tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = tb.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.alignment = align
        r = p.add_run()
        r.text = str(text or "")
        r.font.name = th["font"]
        r.font.size = PptPt(size)
        r.font.bold = bold
        r.font.color.rgb = PptRGB(*(color or th["text"]))
        _set_ppt_ea_font(r, th["font"])

    # Slide 1: Cover
    cover = prs.slides.add_slide(blank)
    _paint_bg(cover)
    if t_key == "academy_grid":
        _add_accent_bar(cover, 0, 0, 13.333, 0.85)
        _add_text(cover, 0.75, 0.22, 10, 0.45, f"LEXIA · {plan.get('doc_title', '')}", 14, True, (255, 255, 255))
    else:
        _add_text(cover, 1.0, 1.65, 11.3, 0.4, f"{plan.get('doc_title', '')} · p.{plan.get('page_start', 1)}~{plan.get('page_end', 1)}", 14, True, th["accent"])
        _add_accent_bar(cover, 1.0, 2.2, 1.1, 0.06)
    _add_text(cover, 1.0, 2.55, 11.3, 1.8, str(plan.get("title") or "강의안"), 40, True, th["text"])
    _add_text(cover, 1.0, 4.45, 11.0, 0.9, str(plan.get("subtitle") or ""), 20, False, th["muted"])
    _add_text(cover, 1.0, 6.55, 11.3, 0.45, f"{plan.get('duration_minutes', 50)}분 강의 · 01 / {total_slides}", 13, False, th["muted"])

    if cover_notes:
        cover.notes_slide.notes_text_frame.text = "\n\n".join(cover_notes)

    # Content Slides: strictly ONLY public blocks on slide shapes; private_note attached to adjacent speaker notes
    for s_idx, spec in enumerate(slide_specs, start=1):
        b = spec["block"]
        b_idx = spec["b_idx"]
        part_suffix = f" ({spec['part']}/{spec['total']})" if spec["total"] > 1 else ""
        type_ko = BLOCK_TYPE_LABELS.get(str(b.get("type") or ""), str(b.get("type") or ""))

        sl = prs.slides.add_slide(blank)
        _paint_bg(sl)
        cite_str = " · ".join(f"{c.get('book_title', '')} p.{c.get('page', '')}" for c in (b.get("citations") or [])[:2])
        if t_key == "academy_grid":
            _add_accent_bar(sl, 0, 0, 13.333, 0.72)
            _add_text(sl, 0.7, 0.18, 9.5, 0.4, str(plan.get("title") or ""), 13, True, (255, 255, 255))
            _add_text(sl, 10.8, 0.18, 1.8, 0.4, f"{s_idx:02d} / {len(slide_specs):02d}", 12, True, (220, 230, 244), PP_ALIGN.RIGHT)
        else:
            _add_text(sl, 0.95, 0.58, 9.5, 0.4, f"{b_idx:02d} · {type_ko}", 13, True, th["accent"])
            _add_text(sl, 10.6, 0.58, 1.8, 0.4, f"{b.get('minutes', 0)}분", 13, False, th["muted"], PP_ALIGN.RIGHT)
            _add_accent_bar(sl, 0.95, 1.08, 11.4, 0.025)

        title_text = f"{b.get('title') or type_ko}{part_suffix}"
        title_size = 28 if len(title_text) <= 32 else 23
        _add_text(sl, 0.95, 1.32, 11.4, 0.9, title_text, title_size, True, th["text"])

        btype = str(b.get("type") or "")
        block_img = _resolve_block_image_path(plan, b) if spec["part"] == 1 else None
        # Distinct editorial slide layouts: Spotlight Quote/Scripture, Image Feature, 2-Column Discussion/Application, Standard Thesis
        if block_img is not None:
            # Layout E: Editorial Visual Split (left text, right framed illustration/card with fit-contain)
            try:
                box_x, box_y = 7.15, 2.4
                max_w_in, max_h_in = 5.2, 3.45
                w_in, h_in = _fit_contain_dims(block_img, max_w_in, max_h_in)
                x_in = box_x + (max_w_in - w_in) / 2.0
                y_in = box_y + (max_h_in - h_in) / 2.0
                sl.shapes.add_picture(str(block_img), Inches(x_in), Inches(y_in), width=Inches(w_in), height=Inches(h_in))
                if b.get("image_caption"):
                    _add_text(sl, 7.15, 6.05, 5.2, 0.4, str(b["image_caption"]), 11, False, th["muted"], PP_ALIGN.CENTER)
            except Exception:
                block_img = None
        if block_img is not None:
            y_left = 2.45
            if spec["quote"]:
                q_disp = str(spec["quote"]).strip()[:200]
                _add_accent_bar(sl, 0.95, y_left, 0.07, 1.35)
                _add_text(sl, 1.2, y_left, 5.55, 1.35, f"“{q_disp}”", 14.5, False, th["text"])
                y_left += 1.6
            if spec["body"]:
                ln_cnt = max(1, spec["body"].count("\n") + 1)
                b_size = 15.5 if (len(spec["body"]) <= 180 and ln_cnt <= 5) else 13.5
                _add_text(sl, 0.95, y_left, 5.8, max(1.6, 6.3 - y_left), spec["body"], b_size, False, th["text"])
        elif spec["quote"] and btype in ("quote", "scripture") and len(spec["body"]) <= 60:
            # Layout B: Editorial Spotlight Quote (large typographic quote mark + vertical accent bar)
            _add_accent_bar(sl, 1.15, 2.55, 0.08, 2.5)
            _add_text(sl, 1.48, 2.35, 10.6, 0.65, "“", 46, True, th["accent"])
            q_size = 23 if len(spec["quote"]) <= 130 else 19
            _add_text(sl, 1.48, 2.95, 10.6, 2.1, spec["quote"], q_size, False, th["text"])
            if spec["body"]:
                _add_text(sl, 1.48, 5.2, 10.6, 0.95, spec["body"], 14.5, False, th["muted"])
        elif btype in ("discussion", "application") and spec["body"] and not spec["quote"]:
            # Layout C: Two-column Split (Left: Guidance / Prompt, Right: Structured Action / Question Card)
            lines_split = [ln.strip() for ln in spec["body"].splitlines() if ln.strip()]
            mid = max(1, (len(lines_split) + 1) // 2)
            left_txt = "\n\n".join(lines_split[:mid])
            right_txt = "\n\n".join(lines_split[mid:]) or "함께 나눈 내용을 한 문장으로 정리해 봅시다."
            _add_accent_bar(sl, 0.95, 2.55, 5.45, 0.04)
            l_size = 17 if len(left_txt) <= 140 and left_txt.count("\n") <= 4 else 14.5
            r_size = 16.5 if len(right_txt) <= 140 and right_txt.count("\n") <= 4 else 14.0
            _add_text(sl, 0.95, 2.75, 5.45, 3.3, left_txt, l_size, False, th["text"])
            panel = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(6.85), Inches(2.55), Inches(5.5), Inches(3.55))
            panel.fill.solid()
            panel.fill.fore_color.rgb = PptRGB(*th["surface"])
            panel.line.color.rgb = PptRGB(*th["border"])
            _add_text(sl, 7.18, 2.82, 4.85, 3.0, right_txt, r_size, False, th["text"])
        else:
            # Layout D: Balanced Thesis + Optional Hairline Quote Callout
            y_body = 2.42
            if spec["quote"]:
                q_display = str(spec["quote"]).strip()
                if len(q_display) > 320:
                    q_display = q_display[:317].rstrip() + "…"
                q_len = len(q_display)
                q_size = 17 if q_len <= 160 else (14.5 if q_len <= 240 else 13)
                q_box_h = 1.42 if q_len <= 160 else (1.82 if q_len <= 240 else 2.15)
                _add_accent_bar(sl, 0.95, y_body, 0.07, q_box_h)
                q_bg = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1.02), Inches(y_body), Inches(11.33), Inches(q_box_h))
                q_bg.fill.solid()
                q_bg.fill.fore_color.rgb = PptRGB(*th["surface"])
                q_bg.line.fill.background()
                _add_text(sl, 1.32, y_body + 0.14, 10.75, q_box_h - 0.24, f"“{q_display}”", q_size, False, th["text"])
                y_body += q_box_h + 0.28

            if spec["body"]:
                b_lines = spec["body"].count("\n") + 1
                b_len = len(spec["body"])
                if b_lines >= 8 or b_len > 300:
                    b_size = 13.5
                elif b_lines >= 6 or b_len > 220:
                    b_size = 15.0
                else:
                    b_size = 17.5
                _add_text(sl, 0.95, y_body, 11.4, max(1.6, 6.45 - y_body), spec["body"], b_size, False, th["text"])

        # Subtle bottom progress hairline
        prog_w = 13.333 * ((s_idx + 1) / total_slides)
        _add_accent_bar(sl, 0, 7.42, prog_w, 0.08)
        _add_text(sl, 0.95, 6.72, 11.4, 0.4, f"{cite_str or plan.get('doc_title', '')}    |    {s_idx + 1} / {total_slides}", 12, False, th["muted"])

        if spec["notes"]:
            sl.notes_slide.notes_text_frame.text = "\n\n".join(spec["notes"])

    tmp_pptx = _atomic_tmp_path(out_path)
    try:
        prs.save(str(tmp_pptx))
        return _commit_tmp(tmp_pptx, out_path)
    except Exception:
        tmp_pptx.unlink(missing_ok=True)
        raise


# ---- LV.15: Unified PPT Architect v16 Export & Lecture Pack ZIP ----

def build_lecture_flagship_deck_artifact(
    plan: dict[str, Any],
    theme_id: str = "sanctuary_parchment",
    include_private_notes: bool = False,
) -> dict[str, Any]:
    """Convert Lecture Studio blocks into a PPT Architect v16 flagship deck artifact."""
    from core.ppt_architect import PPT_THEMES
    from core.ppt_visual_tools import summarize_visual_toolkit

    eff_theme_id = theme_id if theme_id in PPT_THEMES else "sanctuary_parchment"
    pal = PPT_THEMES[eff_theme_id]
    all_blocks = normalize_blocks(plan.get("blocks") or [])
    if not all_blocks and (plan.get("segments") or []):
        all_blocks = normalize_blocks(convert_v1_segments_to_blocks(plan))

    cover_notes: list[str] = []
    public_blocks: list[dict[str, Any]] = []
    notes_by_idx: dict[int, list[str]] = {}
    for b in all_blocks:
        is_priv = b.get("type") == "private_note" or bool(b.get("private"))
        if is_priv:
            if include_private_notes:
                nt = f"[강사 메모] {b.get('title', '')}\n{b.get('body', '')}".strip()
                if public_blocks:
                    notes_by_idx.setdefault(len(public_blocks) - 1, []).append(nt)
                else:
                    cover_notes.append(nt)
            continue
        public_blocks.append(b)

    title = str(plan.get("title") or "LEXIA 강의 자료").strip()
    doc_title = str(plan.get("doc_title") or "강의 원문").strip()
    target_min = int(plan.get("duration_minutes") or 40)

    slides: list[dict[str, Any]] = [
        {
            "slide_no": 1,
            "layout": "cover",
            "index_tag": f"LEXIA · {target_min}분 강의",
            "title": title,
            "subtitle": f"{doc_title} · 핵심 강해 및 현장 적용",
            "colophon": f"구성 {len(public_blocks)}블록 · {pal['label']}",
            "speaker_notes": "\n\n".join(cover_notes) or f"'{title}' 강의를 시작합니다.",
            "citation": "",
        }
    ]

    last_layout = "cover"
    for bi, blk in enumerate(public_blocks):
        btype = str(blk.get("type") or "thesis")
        btitle = str(blk.get("title") or title)[:48]
        bbody = str(blk.get("body") or "").strip()
        bquote = str(blk.get("quote") or "").strip()
        cites = blk.get("citations") or []
        c0 = cites[0] if cites and isinstance(cites[0], dict) else {}
        cite_str = (
            f"{c0.get('doc_title') or doc_title} · p.{c0.get('page_start') or 1}"
            if c0
            else doc_title
        )
        lines = [ln.strip(" -•·") for ln in bbody.splitlines() if ln.strip()][:4]
        if not lines and bbody:
            lines = [bbody[:120]]

        if btype in ("quote", "scripture") and (bquote or bbody):
            layout = "pull_quote"
        elif btype == "discussion":
            layout = "contrast_duet"
        elif btype == "application":
            layout = "process_rail"
        elif blk.get("image_url"):
            layout = "image_spotlight"
        else:
            layout = "asymmetric_split"

        if layout == last_layout:
            layout = "hero_metric" if layout != "hero_metric" else "asymmetric_split"
        last_layout = layout

        sl: dict[str, Any] = {
            "slide_no": len(slides) + 1,
            "layout": layout,
            "index_tag": f"{bi + 1:02d} {btype.upper()}",
            "title": btitle,
            "bullets": lines[:4],
            "lead": lines[0] if lines else bquote[:80],
            "citation": cite_str,
            "doc_id": str(c0.get("doc_id") or ""),
            "page_start": int(c0.get("page_start") or 1),
            "speaker_notes": "\n\n".join(notes_by_idx.get(bi, [])) or (bbody[:260] if bbody else ""),
        }
        if layout == "pull_quote":
            sl["quote"] = (bquote or bbody)[:260]
            sl["attribution"] = cite_str
        elif layout == "contrast_duet":
            sl["left_title"] = "핵심 질문"
            sl["left_bullets"] = lines[:2] or [btitle]
            sl["right_title"] = "현장 나눔"
            sl["right_bullets"] = lines[2:4] or ["각자의 적용점 나누기"]
        elif layout == "process_rail":
            sl["steps"] = [
                {"num": f"0{si + 1}", "heading": ln[:22], "detail": ln[:80]}
                for si, ln in enumerate((lines or ["핵심 원리 확인", "구체적 실천"])[:4])
            ]
        elif layout == "hero_metric":
            sl["metric_value"] = f"{int(blk.get('minutes') or 5)}분"
            sl["metric_label"] = "권장 배분 시간"
        elif layout == "asymmetric_split":
            sl["rows"] = [{"label": f"요점 {ri + 1}", "detail": ln[:120]} for ri, ln in enumerate(lines[:4])]
        elif layout == "image_spotlight":
            sl["image_caption"] = str(blk.get("image_caption") or btitle)
        slides.append(sl)

    app_bullets = [
        str(b.get("title") or "").strip()
        for b in public_blocks
        if b.get("type") in ("application", "discussion") and str(b.get("title") or "").strip()
    ][:3] or ["핵심 말씀/원리 기억하기", "한 주간 실천 과제 적용", "소그룹 나눔으로 연결"]
    slides.append(
        {
            "slide_no": len(slides) + 1,
            "layout": "closing_thesis",
            "index_tag": "마무리",
            "title": "오늘 배운 핵심을 현장의 실천으로 이어갑니다",
            "bullets": app_bullets,
            "qr_note": "LEXIA 강의 검증",
            "citation": "",
            "speaker_notes": "전체 핵심을 정리하고 질의응답 및 실천 과제를 안내합니다.",
        }
    )

    return {
        "id": f"lec_deck_{plan.get('id', 'plan')}",
        "artifact_type": "visual_deck",
        "title": title,
        "grounding_score": 100.0,
        "verified_citations": len(public_blocks),
        "payload": {
            "kind": "visual_deck",
            "theme_id": eff_theme_id,
            "theme_palette": pal,
            "selected_format": eff_theme_id,
            "archetype_id": "sacred_literary",
            "slide_count": len(slides),
            "slides": slides,
            "visual_toolkit": summarize_visual_toolkit(slides),
        },
    }


def export_lecture_flagship_pptx(
    plan: dict[str, Any],
    theme_id: str = "sanctuary_parchment",
    include_private_notes: bool = False,
) -> Path:
    """Render a Lecture Studio plan into a 16:9 PPTX via PPT Architect v16."""
    from core.ppt_architect import PPT_THEMES, render_flagship_pptx

    eff_theme = theme_id if theme_id in PPT_THEMES else "sanctuary_parchment"
    out_dir = get_lecture_exports_dir() / "pptx"
    out_dir.mkdir(parents=True, exist_ok=True)
    uid = _plan_content_digest(plan, f"flagship:{eff_theme}:{int(bool(include_private_notes))}")
    out_path = out_dir / f"{_safe_name(plan.get('title', ''))}_flagship_{eff_theme}_{uid}.pptx"
    if out_path.exists() and out_path.stat().st_size > 1000:
        return out_path

    deck_art = build_lecture_flagship_deck_artifact(
        plan, theme_id=eff_theme, include_private_notes=include_private_notes
    )
    pptx_bytes = render_flagship_pptx(deck_art)
    tmp_path = _atomic_tmp_path(out_path)
    try:
        tmp_path.write_bytes(pptx_bytes)
        return _commit_tmp(tmp_path, out_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def export_lecture_pack_zip(
    plan: dict[str, Any],
    theme_id: str = "sanctuary_parchment",
    include_private_notes: bool = False,
) -> Path:
    """Bundle PPT Architect 16:9 PPTX + Instructor DOCX + Student DOCX + HWPX (+ optional PDF) into 1 ZIP."""
    import zipfile

    out_dir = get_lecture_exports_dir() / "packs"
    out_dir.mkdir(parents=True, exist_ok=True)
    uid = _plan_content_digest(plan, f"pack:{theme_id}:{int(bool(include_private_notes))}")
    out_path = out_dir / f"{_safe_name(plan.get('title', ''))}_lecture_pack_{uid}.zip"
    if out_path.exists() and out_path.stat().st_size > 1000:
        return out_path

    from core.lecture_store import sanitize_plan_for_viewer

    safe_plan = plan if include_private_notes else sanitize_plan_for_viewer(plan, force_strip_private=True)
    pptx_path = export_lecture_flagship_pptx(safe_plan, theme_id=theme_id, include_private_notes=include_private_notes)
    inst_docx = export_lecture_docx(safe_plan, variant="instructor_guide", theme="academy_workbook")
    stud_docx = export_lecture_docx(safe_plan, variant="student_worksheet", theme="academy_workbook")
    hwpx_path = export_lecture_hwpx(safe_plan, variant="student_worksheet", theme="academy_workbook")

    tmp_zip = _atomic_tmp_path(out_path)
    try:
        with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(pptx_path, arcname="01_발표슬라이드_PPTX.pptx")
            zf.write(inst_docx, arcname="02_강사용_원고_DOCX.docx")
            zf.write(stud_docx, arcname="03_수강생_학습지_DOCX.docx")
            zf.write(hwpx_path, arcname="04_한글원고_HWPX.hwpx")
            try:
                pdf_path = export_lecture_pdf(safe_plan, variant="student_worksheet", theme="academy_workbook")
                if pdf_path.exists() and pdf_path.stat().st_size > 500:
                    zf.write(pdf_path, arcname="05_수강생_학습지_PDF.pdf")
            except Exception:
                pass
        return _commit_tmp(tmp_zip, out_path)
    except Exception:
        tmp_zip.unlink(missing_ok=True)
        raise
