from __future__ import annotations

import hashlib
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import docx
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor

from core.config import get_exports_dir


def _set_kr_font(run: Any, size_pt: float = 10.5, bold: bool = False, rgb: tuple[int, int, int] = (29, 29, 31)) -> None:
    run.font.name = "맑은 고딕"
    run.font.size = Pt(size_pt)
    run.bold = bold
    run.font.color.rgb = RGBColor(*rgb)
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    rfonts.set(qn("w:ascii"), "맑은 고딕")
    rfonts.set(qn("w:hAnsi"), "맑은 고딕")
    rfonts.set(qn("w:eastAsia"), "맑은 고딕")


def _shade(cell: Any, fill_hex: str) -> None:
    tcpr = cell._tc.get_or_add_tcPr()
    tcpr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>'))


def export_qa_report_docx(
    notebook_name: str,
    question: str,
    answer: str,
    mode: str,
    citations: list[dict[str, Any]],
    verification: dict[str, Any] | None = None,
    author_label: str = "교역자/행정팀",
) -> Path:
    """Export a grounded Q&A and its verified source clauses into an executive Word (.docx) meeting report."""
    out_dir = get_exports_dir() / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_q = re.sub(r'[\\/:*?"<>|\s]+', "_", question.strip())[:30] or "법규검토"
    uid = hashlib.sha1(f"{question}:{answer[:120]}:{datetime.now().isoformat()}".encode("utf-8")).hexdigest()[:6]
    out_path = out_dir / f"법규검토보고서_{safe_q}_{uid}.docx"

    def _hairline_cell(cell: Any, fill_hex: str = "") -> None:
        from docx.oxml import parse_xml
        tcPr = cell._tc.get_or_add_tcPr()
        if fill_hex:
            tcPr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>'))
        tcPr.append(
            parse_xml(
                f'<w:tcBorders {nsdecls("w")}>'
                '<w:top w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
                '<w:left w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
                '<w:bottom w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
                '<w:right w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
                '</w:tcBorders>'
            )
        )
        tcPr.append(
            parse_xml(
                f'<w:tcMar {nsdecls("w")}>'
                '<w:top w:w="90" w:type="dxa"/><w:bottom w:w="90" w:type="dxa"/>'
                '<w:left w:w="130" w:type="dxa"/><w:right w:w="130" w:type="dxa"/>'
                '</w:tcMar>'
            )
        )

    doc = docx.Document()
    for sec in doc.sections:
        sec.top_margin = Cm(2.0)
        sec.bottom_margin = Cm(2.0)
        sec.left_margin = Cm(2.2)
        sec.right_margin = Cm(2.2)
        ftr_p = sec.footer.paragraphs[0]
        ftr_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _set_kr_font(
            ftr_p.add_run(f"{notebook_name} · LEXIA 근거 기반 검토 보고서 · {datetime.now().strftime('%Y-%m-%d')}"),
            size_pt=8.0,
            rgb=(100, 116, 139),
        )

    # Title Header
    p_title = doc.add_paragraph()
    p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_title.paragraph_format.keep_with_next = True
    _set_kr_font(p_title.add_run(f"{notebook_name} 검토 보고서"), size_pt=17, bold=True, rgb=(15, 23, 42))

    mode_label = {
        "auto": "자율 판단",
        "practical": "실무 정리",
        "strict": "원문 엄격",
        "advisory": "적용·제안",
        "instant": "즉시 원문 검색",
    }.get(mode, mode)
    verify_label = (verification or {}).get("summary") or "원문 근거 기반"

    # Metadata summary table
    meta_rows = [
        ("작성 일시", datetime.now().strftime("%Y년 %m월 %d일 %H:%M")),
        ("작성자", author_label),
        ("검토 모드 / 검증", f"{mode_label} · {verify_label}"),
        ("검토 질의", question.strip()),
    ]
    tbl = doc.add_table(rows=len(meta_rows), cols=2)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    for idx, (k, v) in enumerate(meta_rows):
        c0, c1 = tbl.rows[idx].cells[0], tbl.rows[idx].cells[1]
        c0.width = Cm(3.6)
        c1.width = Cm(12.9)
        _hairline_cell(c0, "F1F5F9")
        _hairline_cell(c1)
        _set_kr_font(c0.paragraphs[0].add_run(k), size_pt=9.5, bold=True, rgb=(30, 41, 59))
        _set_kr_font(c1.paragraphs[0].add_run(v), size_pt=9.5, bold=(idx == 3), rgb=(15, 23, 42))

    doc.add_paragraph()

    # Main Answer Body (supports Markdown tables, blockquotes, headings, bullets)
    p_sec1 = doc.add_paragraph()
    p_sec1.paragraph_format.keep_with_next = True
    _set_kr_font(p_sec1.add_run("1. 검토 내용 및 안내"), size_pt=12.5, bold=True, rgb=(15, 76, 129))

    v_status = str((verification or {}).get("status") or "")
    v_unverified = list((verification or {}).get("unverified_refs") or [])
    if v_status in ("partial", "unverified") or v_unverified:
        caveat = doc.add_table(rows=1, cols=1)
        caveat.alignment = WD_TABLE_ALIGNMENT.CENTER
        cc = caveat.rows[0].cells[0]
        cc.width = Cm(16.5)
        _hairline_cell(cc, "FFFBEB")
        extra = f" (미검증 인용 후보: {', '.join(str(x) for x in v_unverified[:5])})" if v_unverified else ""
        _set_kr_font(
            cc.paragraphs[0].add_run(f"※ 검증 유의: 일부 조항·수치의 원문 자동 대조가 완전하지 않습니다.{extra} 아래 원문 발췌와 함께 재확인해 주세요."),
            size_pt=9.0,
            bold=True,
            rgb=(146, 64, 14),
        )
        doc.add_paragraph()

    def _strip_md_inline(txt: str) -> str:
        t = re.sub(r"\*\*([^*]+)\*\*", r"\1", txt)
        t = re.sub(r"`([^`]+)`", r"\1", t)
        return re.sub(r"\*([^*]+)\*", r"\1", t)

    def _is_table_sep(line: str) -> bool:
        return bool(re.match(r"^\|?[\s:\-\|]+\|?$", line)) and "-" in line

    def _split_table_row(line: str) -> list[str]:
        inner = line.strip()
        if inner.startswith("|"):
            inner = inner[1:]
        if inner.endswith("|"):
            inner = inner[:-1]
        return [_strip_md_inline(c.strip()) for c in inner.split("|")]

    lines = answer.replace("\r\n", "\n").splitlines()
    li = 0
    while li < len(lines):
        ln = lines[li].strip()
        li += 1
        if not ln:
            continue
        # Parse Markdown table block
        if "|" in ln and li < len(lines) and _is_table_sep(lines[li].strip()):
            header_cells = _split_table_row(ln)
            li += 1  # skip separator row
            data_rows: list[list[str]] = []
            while li < len(lines) and "|" in lines[li].strip():
                cand = lines[li].strip()
                if not cand:
                    break
                data_rows.append(_split_table_row(cand))
                li += 1
            ncols = max(len(header_cells), max((len(r) for r in data_rows), default=0))
            if ncols > 0:
                mt = doc.add_table(rows=len(data_rows) + 1, cols=ncols)
                mt.alignment = WD_TABLE_ALIGNMENT.CENTER
                col_w = Cm(round(16.5 / ncols, 2))
                for ci in range(ncols):
                    cell = mt.rows[0].cells[ci]
                    cell.width = col_w
                    _hairline_cell(cell, "F1F5F9")
                    _set_kr_font(
                        cell.paragraphs[0].add_run(header_cells[ci] if ci < len(header_cells) else ""),
                        size_pt=9.2,
                        bold=True,
                        rgb=(15, 23, 42),
                    )
                for ri, rvals in enumerate(data_rows, start=1):
                    for ci in range(ncols):
                        cell = mt.rows[ri].cells[ci]
                        cell.width = col_w
                        _hairline_cell(cell)
                        _set_kr_font(
                            cell.paragraphs[0].add_run(rvals[ci] if ci < len(rvals) else ""),
                            size_pt=9.0,
                            rgb=(30, 41, 59),
                        )
                doc.add_paragraph()
            continue

        if ln.startswith("> "):
            bq = doc.add_table(rows=1, cols=1)
            bq.alignment = WD_TABLE_ALIGNMENT.CENTER
            bc = bq.rows[0].cells[0]
            bc.width = Cm(16.5)
            tcPr = bc._tc.get_or_add_tcPr()
            tcPr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="F8FAFC"/>'))
            tcPr.append(
                parse_xml(
                    f'<w:tcBorders {nsdecls("w")}>'
                    '<w:top w:val="none"/><w:right w:val="none"/><w:bottom w:val="none"/>'
                    '<w:left w:val="single" w:sz="18" w:space="0" w:color="0F4C81"/>'
                    '</w:tcBorders>'
                )
            )
            tcPr.append(
                parse_xml(
                    f'<w:tcMar {nsdecls("w")}>'
                    '<w:top w:w="70" w:type="dxa"/><w:bottom w:w="70" w:type="dxa"/>'
                    '<w:left w:w="160" w:type="dxa"/><w:right w:w="120" w:type="dxa"/>'
                    '</w:tcMar>'
                )
            )
            bq_lines = [_strip_md_inline(ln[2:].strip())]
            while li < len(lines) and lines[li].strip().startswith("> "):
                bq_lines.append(_strip_md_inline(lines[li].strip()[2:].strip()))
                li += 1
            _set_kr_font(bc.paragraphs[0].add_run("\n".join(bq_lines)), size_pt=9.5, rgb=(51, 65, 85))
            doc.add_paragraph()
        elif ln.startswith("### "):
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(8)
            p.paragraph_format.space_after = Pt(3)
            p.paragraph_format.keep_with_next = True
            _set_kr_font(p.add_run(_strip_md_inline(ln[4:])), size_pt=11, bold=True, rgb=(15, 23, 42))
        elif ln.startswith("## "):
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(10)
            p.paragraph_format.space_after = Pt(4)
            p.paragraph_format.keep_with_next = True
            _set_kr_font(p.add_run(_strip_md_inline(ln[3:])), size_pt=12, bold=True, rgb=(15, 23, 42))
        elif ln.startswith("# "):
            p = doc.add_paragraph()
            p.paragraph_format.keep_with_next = True
            _set_kr_font(p.add_run(_strip_md_inline(ln[2:])), size_pt=13, bold=True, rgb=(15, 23, 42))
        else:
            p = doc.add_paragraph()
            p.paragraph_format.space_after = Pt(3)
            clean = _strip_md_inline(re.sub(r"^[-*]\s+", "• ", ln))
            _set_kr_font(p.add_run(clean), size_pt=10, rgb=(30, 41, 59))

    # Grounded Original Clauses Appendix
    if citations:
        doc.add_paragraph()
        p_sec2 = doc.add_paragraph()
        p_sec2.paragraph_format.keep_with_next = True
        _set_kr_font(p_sec2.add_run("2. 근거 원문 조항 발췌"), size_pt=12.5, bold=True, rgb=(15, 76, 129))

        ctbl = doc.add_table(rows=len(citations) + 1, cols=3)
        ctbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        headers = ["문서 / 위치", "쪽수", "원문 발췌"]
        widths = [Cm(4.2), Cm(1.8), Cm(10.5)]
        for c_idx, h in enumerate(headers):
            cell = ctbl.rows[0].cells[c_idx]
            cell.width = widths[c_idx]
            _hairline_cell(cell, "1E3A5F")
            _set_kr_font(cell.paragraphs[0].add_run(h), size_pt=9.5, bold=True, rgb=(255, 255, 255))

        for r_idx, c in enumerate(citations, start=1):
            row = ctbl.rows[r_idx]
            loc = " · ".join(x for x in (c.get("section_path", ""), c.get("heading", "")) if x)
            p_str = f"p.{c['page_start']}" if c["page_start"] == c["page_end"] else f"p.{c['page_start']}~{c['page_end']}"
            vals = [f"{c['doc_title']}\n{loc}".strip(), p_str, c.get("excerpt", "")[:650]]
            for c_idx, val in enumerate(vals):
                cell = row.cells[c_idx]
                cell.width = widths[c_idx]
                _hairline_cell(cell)
                _set_kr_font(cell.paragraphs[0].add_run(val), size_pt=8.8, rgb=(30, 41, 59))

    doc.save(str(out_path))
    return out_path
