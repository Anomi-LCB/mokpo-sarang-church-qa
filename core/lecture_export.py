from __future__ import annotations

import hashlib
import html
import re
import subprocess
import tempfile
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
import pymupdf
from pptx import Presentation
from pptx.dml.color import RGBColor as PptRGB
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt as PptPt

from core.forms import _hwpx_para, _hwpx_table
from core.lecture_store import (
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


def _safe_name(text: str, max_len: int = 38) -> str:
    return re.sub(r'[\\/:*?"<>|\s]+', "_", (text or "강의안").strip())[:max_len] or "강의안"


def _esc(val: Any) -> str:
    return html.escape(str(val or ""), quote=True)


def _all_blocks(plan: dict[str, Any]) -> list[dict[str, Any]]:
    raw = plan.get("blocks") or []
    if raw:
        return normalize_blocks(raw)
    return convert_v1_segments_to_blocks(plan)


def _public_blocks(plan: dict[str, Any]) -> list[dict[str, Any]]:
    """Guaranteed strip of private_note blocks for ALL audience-facing outputs."""
    return strip_private_blocks(_all_blocks(plan))


def _private_notes(plan: dict[str, Any]) -> list[dict[str, Any]]:
    return [b for b in _all_blocks(plan) if b.get("type") == "private_note" or b.get("private")]


def _resolved_worksheet(plan: dict[str, Any]) -> dict[str, Any]:
    ws = plan.get("worksheet")
    if isinstance(ws, dict) and (ws.get("items") or ws.get("reflection_questions")):
        # Still scrub any accidental private markers by rebuilding if needed
        return ws
    return derive_aux_from_blocks({**plan, "blocks": _public_blocks(plan)})["worksheet"]


def _resolved_homework(plan: dict[str, Any]) -> dict[str, Any]:
    hw = plan.get("homework")
    if isinstance(hw, dict) and (hw.get("daily_missions") or hw.get("memory_verse")):
        return hw
    return derive_aux_from_blocks({**plan, "blocks": _public_blocks(plan)})["homework"]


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
    uid = hashlib.sha1(f"{plan.get('id')}:{variant}:{theme}:{plan.get('updated_at')}".encode()).hexdigest()[:6]
    out_path = out_dir / f"{_safe_name(plan.get('title', ''))}_{VARIANT_LABELS[variant].replace(' ', '_')}_{uid}.docx"

    doc = docx.Document()
    for sec in doc.sections:
        sec.top_margin = Cm(1.6)
        sec.bottom_margin = Cm(1.6)
        sec.left_margin = Cm(1.8)
        sec.right_margin = Cm(1.8)

    # Header banner table (clean publication look)
    hdr_tbl = doc.add_table(rows=1, cols=2)
    hdr_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    c0, c1 = hdr_tbl.rows[0].cells
    c0.width = Cm(12.8)
    c1.width = Cm(4.6)
    _shade_cell(c0, "111111" if is_bw else "1E3A5F")
    _shade_cell(c1, "F3F3F3" if is_bw else "264B7A")

    p0 = c0.paragraphs[0]
    _set_kr_font(p0.add_run(f"LEXIA · {VARIANT_LABELS[variant]}\n"), size_pt=8.5, bold=True, rgb=(220, 220, 220))
    _set_kr_font(p0.add_run(str(plan.get("title") or "강의안")), size_pt=15, bold=True, rgb=(255, 255, 255))

    p1 = c1.paragraphs[0]
    p1.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    _set_kr_font(
        p1.add_run(
            f"{plan.get('doc_title', '')}\np.{plan.get('page_start', 1)}~{plan.get('page_end', 1)} · {plan.get('duration_minutes', 50)}분\n"
            + ("이름: ____________" if variant == "student_worksheet" else datetime.now().strftime("%Y-%m-%d"))
        ),
        size_pt=8.5,
        rgb=(24, 24, 27) if is_bw else (235, 241, 248),
    )

    doc.add_paragraph()

    if variant in ("student_worksheet", "teacher_answer_key"):
        is_key = variant == "teacher_answer_key"
        p_sec1 = doc.add_paragraph()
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
        _set_kr_font(p_sec2.add_run("02 · 소그룹 나눔 및 묵상 질문"), size_pt=11.5, bold=True, rgb=primary_rgb)
        for idx, q in enumerate(ws.get("reflection_questions") or [], start=1):
            tbl = doc.add_table(rows=1, cols=1)
            cell = tbl.rows[0].cells[0]
            _shade_cell(cell, soft_hex)
            cp = cell.paragraphs[0]
            _set_kr_font(cp.add_run(f"Q{idx}. {q}\n\n"), size_pt=9.8, bold=True)
            _set_kr_font(cp.add_run("____________________________________________________________________"), size_pt=9, rgb=(160, 160, 160))
            doc.add_paragraph().paragraph_format.space_after = Pt(2)

        p_sec3 = doc.add_paragraph()
        p_sec3.paragraph_format.space_before = Pt(8)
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
        for idx, b in enumerate(blocks, start=1):
            if variant == "group_guide" and b["type"] not in ("discussion", "scripture", "application", "quote"):
                continue
            if variant == "homework_card" and b["type"] not in ("application", "scripture"):
                continue
            pt_h = doc.add_paragraph()
            pt_h.paragraph_format.space_before = Pt(8)
            pt_h.paragraph_format.space_after = Pt(2)
            _set_kr_font(pt_h.add_run(f"{idx:02d}. {b.get('title') or b['type']}"), size_pt=11.5, bold=True, rgb=primary_rgb)
            if b.get("minutes"):
                _set_kr_font(pt_h.add_run(f"  ({b['minutes']}분)"), size_pt=9, rgb=(100, 116, 139))
            if b.get("quote"):
                qt = doc.add_table(rows=1, cols=1)
                qc = qt.rows[0].cells[0]
                _shade_cell(qc, soft_hex)
                _set_kr_font(qc.paragraphs[0].add_run(f"“{b['quote']}”"), size_pt=9.5, rgb=(51, 65, 85))
            if b.get("body"):
                pb = doc.add_paragraph()
                pb.paragraph_format.space_after = Pt(4)
                _set_kr_font(pb.add_run(str(b["body"])), size_pt=9.8)

    doc.save(str(out_path))
    return out_path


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
            f'<div class="q-item"><strong>({it.get("no", i)})</strong> {_blank_html(it)}'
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
        body_html = "".join(
            f'<div class="box" style="margin-bottom:10px;">'
            f'<h3>{i:02d}. {_esc(b.get("title") or b["type"])} <span class="pg">{b.get("minutes", 0)}분</span></h3>'
            + (f'<blockquote>“{_esc(b["quote"])}”</blockquote>' if b.get("quote") else "")
            + f'<p style="white-space:pre-wrap; margin:6px 0 0;">{_esc(b.get("body") or "")}</p></div>'
            for i, b in enumerate(blocks, start=1)
        )

    return f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8" />
<style>
  @page {{ size: A4; margin: 14mm; }}
  * {{ box-sizing: border-box; }}
  body {{ font-family: 'Pretendard', 'Malgun Gothic', sans-serif; color: #111827; margin: 0; padding: 18px; background: #fff; font-size: 13px; line-height: 1.65; }}
  .banner {{ background: {accent}; color: #fff; padding: 16px 20px; border-radius: {'0' if is_bw else '6px'}; display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px; }}
  .banner h1 {{ margin: 3px 0 0; font-size: 20px; }}
  .banner .meta {{ font-size: 11px; opacity: 0.9; text-align: right; }}
  .badge {{ display: inline-block; padding: 2px 8px; background: rgba(255,255,255,0.2); border-radius: 4px; font-weight: 700; font-size: 11px; }}
  .wb-grid {{ display: grid; grid-template-columns: 1.2fr 0.8fr; gap: 14px; }}
  .bw-stack {{ display: flex; flex-direction: column; gap: 12px; }}
  .side-col {{ display: flex; flex-direction: column; gap: 12px; }}
  .box {{ background: {card_bg}; border: {'1.5px' if is_bw else '1px'} solid {card_bd}; border-radius: {'0' if is_bw else '6px'}; padding: 12px 14px; }}
  .box h3 {{ margin: 0 0 8px; font-size: 12px; color: {accent}; letter-spacing: 0.02em; }}
  .q-item {{ margin-bottom: 10px; line-height: 1.85; }}
  .blank {{ display: inline-block; min-width: 78px; border-bottom: 1.5px solid #111; margin: 0 2px; }}
  .ans {{ display: inline-block; padding: 0 6px; background: {'#e5e5e5' if is_bw else '#EBF1F6'}; color: {accent}; font-weight: 700; border-radius: 3px; }}
  .pg {{ font-size: 10.5px; color: #6B7280; font-weight: 400; }}
  .verse {{ margin: 0; font-size: 12px; color: #334155; }}
  .chk {{ font-size: 12px; margin-bottom: 5px; }}
  .refl {{ margin-bottom: 12px; }}
  .line {{ height: 22px; border-bottom: 1px solid #CBD5E1; }}
  blockquote {{ margin: 6px 0; padding: 7px 10px; border-left: 3px solid {accent}; background: #fff; font-size: 12px; color: #374151; }}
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
    uid = hashlib.sha1(f"{plan.get('id')}:{variant}:{theme}:{plan.get('updated_at')}".encode()).hexdigest()[:6]
    out_path = out_dir / f"{_safe_name(plan.get('title', ''))}_{VARIANT_LABELS[variant].replace(' ', '_')}_{uid}.pdf"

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
        for i, b in enumerate(blocks, start=1):
            lines.append(f"{i:02d}. {b.get('title') or b['type']}")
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
    pdf.save(str(out_path))
    pdf.close()
    return out_path


# ── 4. HWPX Exporter (Clean Korean Hangul ZIP XML) ───────────────────────────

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
    uid = hashlib.sha1(f"{plan.get('id')}:{variant}:{theme}:{plan.get('updated_at')}".encode()).hexdigest()[:6]
    out_path = out_dir / f"{_safe_name(plan.get('title', ''))}_{VARIANT_LABELS[variant].replace(' ', '_')}_{uid}.hwpx"

    parts: list[str] = [
        _hwpx_para(f"LEXIA · {VARIANT_LABELS[variant]}"),
        _hwpx_para(str(plan.get("title") or "강의안")),
        _hwpx_para(f"{plan.get('doc_title', '')} (p.{plan.get('page_start', 1)}~{plan.get('page_end', 1)}) · {plan.get('duration_minutes', 50)}분"),
        _hwpx_para(""),
    ]
    if variant in ("student_worksheet", "teacher_answer_key"):
        is_key = variant == "teacher_answer_key"
        rows = [["번호", "핵심 빈칸 채우기" + (" (정답 포함)" if is_key else ""), "쪽수"]]
        for it in ws.get("items") or []:
            txt = _fill_blank_with_answer(str(it.get("prompt_with_blank") or ""), str(it.get("answer") or "")) if is_key else str(it.get("prompt_with_blank") or "")
            rows.append([str(it.get("no", "")), txt, f"p.{it.get('page_ref', '')}"])
        parts.append(_hwpx_table(rows))
        parts.append(_hwpx_para(""))
        parts.append(_hwpx_para("■ 소그룹 나눔 질문"))
        for i, q in enumerate(ws.get("reflection_questions") or [], start=1):
            parts.append(_hwpx_para(f"Q{i}. {q}"))
        parts.append(_hwpx_para(""))
        parts.append(_hwpx_para("■ 주중 실천 체크"))
        for m in hw.get("daily_missions") or []:
            parts.append(_hwpx_para(f"☐ {m}"))
    else:
        for i, b in enumerate(blocks, start=1):
            parts.append(_hwpx_para(f"{i:02d}. {b.get('title') or b['type']} ({b.get('minutes', 0)}분)"))
            if b.get("quote"):
                parts.append(_hwpx_para(f'“{b["quote"]}”'))
            if b.get("body"):
                parts.append(_hwpx_para(str(b["body"])))
            parts.append(_hwpx_para(""))

    section_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<hs:sec xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" '
        'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph">'
        + "".join(parts)
        + "</hs:sec>"
    )
    content_hpf = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<opf:package xmlns:opf="http://www.idpf.org/2007/opf/">'
        f'<opf:metadata><opf:title>{xml_escape(str(plan.get("title") or "강의안"))}</opf:title></opf:metadata>'
        '<opf:manifest><opf:item id="section0" href="Contents/section0.xml" media-type="application/xml"/></opf:manifest>'
        '<opf:spine><opf:itemref idref="section0"/></opf:spine></opf:package>'
    )
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mimetype", "application/hwp+zip", compress_type=zipfile.ZIP_STORED)
        zf.writestr("Contents/content.hpf", content_hpf.encode("utf-8"))
        zf.writestr("Contents/section0.xml", section_xml.encode("utf-8"))
    return out_path


# ── 5. 16:9 PPTX Exporter (Sanctuary Dark Default + Editorial + Academy) ─────

def export_lecture_pptx(plan: dict[str, Any], theme: str = "sanctuary_dark") -> Path:
    """Export publication-grade 16:9 PPTX. Private notes go ONLY into slide speaker notes."""
    t_key = theme if theme in PPTX_THEMES else "sanctuary_dark"
    th = PPTX_THEMES[t_key]
    public_blocks = _public_blocks(plan)
    private_notes = _private_notes(plan)

    out_dir = get_lecture_exports_dir() / "pptx"
    out_dir.mkdir(parents=True, exist_ok=True)
    uid = hashlib.sha1(f"{plan.get('id')}:{t_key}:{plan.get('updated_at')}".encode()).hexdigest()[:6]
    out_path = out_dir / f"{_safe_name(plan.get('title', ''))}_{t_key}_{uid}.pptx"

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

    def _add_text(slide: Any, x: float, y: float, w: float, h: float, text: str, size: int, bold: bool = False, color: tuple[int, int, int] | None = None, align: Any = PP_ALIGN.LEFT) -> None:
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

    # Slide 1: Cover (private_note summary attached ONLY to speaker notes!)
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
    _add_text(cover, 1.0, 6.55, 11.3, 0.45, f"{plan.get('duration_minutes', 50)}분 강의 · 01 / {len(public_blocks) + 1}", 13, False, th["muted"])

    if private_notes:
        notes_text = "\n\n".join(
            f"[강사 전용 메모] {n.get('title', '')}\n{n.get('body', '')}".strip()
            for n in private_notes
        )
        cover.notes_slide.notes_text_frame.text = notes_text

    # Content Slides: strictly ONLY public_blocks on slide shapes
    for idx, b in enumerate(public_blocks, start=1):
        sl = prs.slides.add_slide(blank)
        _paint_bg(sl)
        cite_str = " · ".join(f"{c.get('book_title', '')} p.{c.get('page', '')}" for c in (b.get("citations") or [])[:2])
        if t_key == "academy_grid":
            _add_accent_bar(sl, 0, 0, 13.333, 0.72)
            _add_text(sl, 0.7, 0.18, 9.5, 0.4, str(plan.get("title") or ""), 13, True, (255, 255, 255))
            _add_text(sl, 10.8, 0.18, 1.8, 0.4, f"{idx:02d} / {len(public_blocks):02d}", 12, True, (220, 230, 244), PP_ALIGN.RIGHT)
        else:
            _add_text(sl, 0.95, 0.58, 9.5, 0.4, f"{idx:02d} · {b.get('type', '').upper()}", 13, True, th["accent"])
            _add_text(sl, 10.6, 0.58, 1.8, 0.4, f"{b.get('minutes', 0)}분", 13, False, th["muted"], PP_ALIGN.RIGHT)
            _add_accent_bar(sl, 0.95, 1.08, 11.4, 0.025)

        _add_text(sl, 0.95, 1.32, 11.4, 0.95, str(b.get("title") or ""), 28, True, th["text"])

        y_body = 2.42
        if b.get("quote"):
            q_box = sl.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.95), Inches(y_body), Inches(11.4), Inches(1.55))
            q_box.fill.solid()
            q_box.fill.fore_color.rgb = PptRGB(*th["surface"])
            q_box.line.color.rgb = PptRGB(*th["border"])
            _add_text(sl, 1.25, y_body + 0.2, 10.8, 1.15, f"“{str(b['quote'])[:260]}”", 18, False, th["text"])
            y_body += 1.78

        if b.get("body"):
            _add_text(sl, 0.95, y_body, 11.4, 3.6 - (y_body - 2.42), str(b["body"])[:540], 18, False, th["text"])

        _add_text(sl, 0.95, 6.72, 11.4, 0.4, f"{cite_str or plan.get('doc_title', '')}    |    {idx + 1} / {len(public_blocks) + 1}", 12, False, th["muted"])

    prs.save(str(out_path))
    return out_path
