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
from core.lecture_store import get_lecture_exports_dir
from core.std_publisher import _find_headless_browser

VARIANT_LABELS: dict[str, str] = {
    "teacher": "강사용 마스터 강의안",
    "student_worksheet": "수강생용 빈칸 학습지",
    "teacher_answer_key": "강사용 학습지 정답지",
    "group_guide": "소그룹 활동·토론 가이드지",
    "homework_card": "한 주간 생활 숙제 카드",
}


def _safe_name(text: str, max_len: int = 38) -> str:
    return re.sub(r'[\\/:*?"<>|\s]+', "_", (text or "강의안").strip())[:max_len] or "강의안"


def _esc(val: Any) -> str:
    return html.escape(str(val or ""), quote=True)


def _set_kr_font(run: Any, size_pt: float = 10.0, bold: bool = False, rgb: tuple[int, int, int] = (24, 24, 27)) -> None:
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


def _shade_cell(cell: Any, fill_hex: str) -> None:
    tcpr = cell._tc.get_or_add_tcPr()
    tcpr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>'))


def _format_hymn_label(h: dict[str, Any]) -> str:
    if h.get("kind") == "hymnal" and h.get("number"):
        return f"새찬송가 {h['number']}장 「{h.get('title', '')}」"
    artist = f" ({h['artist']})" if h.get("artist") else ""
    return f"CCM/복음송가 「{h.get('title', '')}」{artist}"


def _fill_blank_with_answer(prompt_with_blank: str, answer: str) -> str:
    if re.search(r"\(\s*\)", prompt_with_blank):
        return re.sub(r"\(\s*\)", f"[ {answer} ]", prompt_with_blank, count=1)
    if re.search(r"_{3,}", prompt_with_blank):
        return re.sub(r"_{3,}", f"[ {answer} ]", prompt_with_blank, count=1)
    return f"{prompt_with_blank}  →  정답: [ {answer} ]"


# ── 1. Word (.docx) Exporter ─────────────────────────────────────────────────

def export_lecture_docx(plan: dict[str, Any], variant: str = "teacher") -> Path:
    """Export any of the 5 lecture handouts/guides into a clean Korean Word (.docx) document."""
    variant = variant if variant in VARIANT_LABELS else "teacher"
    out_dir = get_lecture_exports_dir() / "docx"
    out_dir.mkdir(parents=True, exist_ok=True)
    uid = hashlib.sha1(f"{plan.get('id')}:{variant}:{plan.get('updated_at')}".encode()).hexdigest()[:6]
    out_path = out_dir / f"{_safe_name(plan.get('title', ''))}_{VARIANT_LABELS[variant].replace(' ', '_')}_{uid}.docx"

    doc = docx.Document()
    for sec in doc.sections:
        sec.top_margin = Cm(1.8)
        sec.bottom_margin = Cm(1.8)
        sec.left_margin = Cm(2.0)
        sec.right_margin = Cm(2.0)

    # Header title
    p_kicker = doc.add_paragraph()
    p_kicker.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _set_kr_font(p_kicker.add_run(f"목포사랑의교회 강의 준비실 · {VARIANT_LABELS[variant]}"), size_pt=9.5, bold=True, rgb=(15, 76, 129))

    p_title = doc.add_paragraph()
    p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_title.paragraph_format.space_after = Pt(4)
    _set_kr_font(p_title.add_run(str(plan.get("title") or "강의안")), size_pt=17, bold=True, rgb=(15, 23, 42))

    p_sub = doc.add_paragraph()
    p_sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_sub.paragraph_format.space_after = Pt(10)
    _set_kr_font(
        p_sub.add_run(
            f"{plan.get('doc_title', '')} (p.{plan.get('page_start', 1)}~{plan.get('page_end', 1)}) · "
            f"{plan.get('duration_minutes', 50)}분 · 작성일 {datetime.now().strftime('%Y-%m-%d')}"
        ),
        size_pt=9.5,
        rgb=(100, 116, 139),
    )

    def add_h2(text: str) -> None:
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(10)
        p.paragraph_format.space_after = Pt(4)
        _set_kr_font(p.add_run(text), size_pt=12, bold=True, rgb=(15, 76, 129))

    def add_body(text: str, bold: bool = False, rgb: tuple[int, int, int] = (30, 41, 59)) -> None:
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(3)
        _set_kr_font(p.add_run(text), size_pt=10, bold=bold, rgb=rgb)

    segments = plan.get("segments") or []
    homework = plan.get("homework") or {}
    hymns = plan.get("hymns") or []
    worksheet = plan.get("worksheet") or {}
    qa_list = plan.get("anticipated_qa") or []

    if variant in ("student_worksheet", "teacher_answer_key"):
        is_key = variant == "teacher_answer_key"
        # Student header box
        tbl = doc.add_table(rows=1, cols=4)
        tbl.style = "Table Grid"
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        hdrs = ["소속 / 교구", "", "성명", "" if not is_key else "강사용 정답지"]
        for i, val in enumerate(hdrs):
            cell = tbl.rows[0].cells[i]
            if i in (0, 2):
                _shade_cell(cell, "EEF5FC")
            _set_kr_font(cell.paragraphs[0].add_run(val), size_pt=9.5, bold=(i in (0, 2) or is_key))
        doc.add_paragraph()

        add_h2("1. 핵심 빈칸 채우기" + (" (강사용 정답 포함)" if is_key else ""))
        add_body(str(worksheet.get("instructions") or "강의를 들으며 빈칸을 채워 보세요."), rgb=(71, 85, 105))
        for item in worksheet.get("items") or []:
            no = item.get("no", "")
            raw_p = str(item.get("prompt_with_blank") or "")
            ans = str(item.get("answer") or "")
            p_ref = item.get("page_ref", "")
            line = _fill_blank_with_answer(raw_p, ans) if is_key else raw_p
            add_body(f"{no}. {line}  (책 p.{p_ref})", bold=is_key, rgb=(15, 76, 129) if is_key else (15, 23, 42))

        add_h2("2. 마음 열기 · 삶 적용 나눔 질문")
        for idx, q in enumerate(worksheet.get("reflection_questions") or [], start=1):
            add_body(f"Q{idx}. {q}", bold=True)
            if not is_key:
                add_body("나의 생각: ____________________________________________________________________")
                add_body("______________________________________________________________________________")

        add_h2("3. 이번 주 암송 말씀 & 생활 숙제")
        add_body(f"암송/묵상 말씀: {homework.get('memory_verse', '')}", bold=True, rgb=(15, 76, 129))
        for m in homework.get("daily_missions") or []:
            add_body(f"☐  {m}")

    elif variant == "group_guide":
        add_h2("1. 오늘 모임 3줄 핵심 요약")
        for idx, line in enumerate(plan.get("core_summary_3lines") or [], start=1):
            add_body(f"{idx}) {line}")

        add_h2("2. 단락별 소그룹 활동 · 토론 가이드")
        for seg in segments:
            act = seg.get("activity") or {}
            add_body(
                f"[{seg.get('stage', '')}] {act.get('title', seg.get('title', ''))} ({act.get('type', '활동')} · {act.get('minutes', 5)}분)",
                bold=True,
                rgb=(15, 76, 129),
            )
            for s_idx, step in enumerate(act.get("steps") or [], start=1):
                add_body(f"  {s_idx}. {step}")
            if act.get("facilitator_tip"):
                add_body(f"  ※ 인도자 팁: {act['facilitator_tip']}", rgb=(100, 116, 139))

        if qa_list:
            add_h2("3. 조원들이 자주 묻는 질문 & 안내 가이드")
            for q in qa_list:
                add_body(f"Q. {q.get('question', '')}", bold=True)
                add_body(f"A. {q.get('answer', '')} (참고 p.{q.get('page_ref', '')})")

        if hymns:
            add_h2("4. 추천 찬송가 · CCM")
            for h in hymns:
                add_body(f"• [{h.get('timing', '찬양')}] {_format_hymn_label(h)} — {h.get('reason', '')}")

    elif variant == "homework_card":
        add_h2(f"이번 주 실천 주제: {homework.get('theme', plan.get('title', ''))}")
        add_body(f"암송 · 묵상 말씀: {homework.get('memory_verse', '')}", bold=True, rgb=(15, 76, 129))
        doc.add_paragraph()
        days = ["월", "화", "수", "목", "금", "토", "주일"]
        tbl = doc.add_table(rows=2, cols=7)
        tbl.style = "Table Grid"
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        for i, d in enumerate(days):
            _shade_cell(tbl.rows[0].cells[i], "EEF5FC")
            p0 = tbl.rows[0].cells[i].paragraphs[0]
            p0.alignment = WD_ALIGN_PARAGRAPH.CENTER
            _set_kr_font(p0.add_run(d), size_pt=10, bold=True)
            p1 = tbl.rows[1].cells[i].paragraphs[0]
            p1.alignment = WD_ALIGN_PARAGRAPH.CENTER
            _set_kr_font(p1.add_run("☐"), size_pt=14)
        add_h2("한 주간 실천 체크리스트")
        for m in homework.get("daily_missions") or []:
            add_body(f"☐  {m}")
        add_h2("다음 모임 나눔 질문")
        add_body(str(homework.get("next_week_share_prompt") or ""), bold=True)
        add_body("나의 은혜 기록: ________________________________________________________________")
        add_body("______________________________________________________________________________")

    else:  # teacher master guide
        add_h2("1. 5분 치트시트 — 오늘 꼭 전달할 3가지 핵심")
        for idx, line in enumerate(plan.get("core_summary_3lines") or [], start=1):
            add_body(f"{idx}. {line}", bold=(idx == 1))

        add_h2("2. 저자의 진짜 의도와 책 전체 연결고리 [원문 기반]")
        add_body(str(plan.get("author_intent_note") or ""))

        add_h2(f"3. 분 단위 진행 큐시트 & 단락별 강의안 (총 {plan.get('duration_minutes', 50)}분)")
        if segments:
            t_rows = len(segments) + 1
            tbl = doc.add_table(rows=t_rows, cols=4)
            tbl.style = "Table Grid"
            tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
            for ci, h_txt in enumerate(["순서", "단계 · 시간", "핵심 주제", "단락별 활동"]):
                _shade_cell(tbl.rows[0].cells[ci], "0F4C81")
                _set_kr_font(tbl.rows[0].cells[ci].paragraphs[0].add_run(h_txt), size_pt=9.5, bold=True, rgb=(255, 255, 255))
            for ri, seg in enumerate(segments, start=1):
                vals = [
                    str(seg.get("order", ri)),
                    f"{seg.get('stage', '')} ({seg.get('minutes', 10)}분)",
                    str(seg.get("title", "")),
                    str((seg.get("activity") or {}).get("title", "")),
                ]
                for ci, v in enumerate(vals):
                    _set_kr_font(tbl.rows[ri].cells[ci].paragraphs[0].add_run(v), size_pt=9)
            doc.add_paragraph()

        for seg in segments:
            add_h2(f"[{seg.get('order', '')}단락 · {seg.get('minutes', 10)}분] {seg.get('stage', '')} — {seg.get('title', '')}")
            for ev in seg.get("book_evidence") or []:
                add_body(f"• [책 원문 p.{ev.get('page', '')}] “{ev.get('quote', '')}”", bold=True, rgb=(15, 76, 129))
                if ev.get("summary"):
                    add_body(f"  → {ev['summary']}", rgb=(51, 65, 85))
            if seg.get("teaching_script"):
                add_body(f"• [강사 멘트 제안] {seg['teaching_script']}")
            if seg.get("insight_aha"):
                add_body(f"• [아하! 깨달음 인사이트] {seg['insight_aha']}", rgb=(146, 64, 14))
            act = seg.get("activity") or {}
            if act.get("title"):
                add_body(f"• [특별 활동: {act['title']} ({act.get('minutes', 5)}분)]", bold=True)
                for st in act.get("steps") or []:
                    add_body(f"   - {st}")
                if act.get("facilitator_tip"):
                    add_body(f"   ※ 팁: {act['facilitator_tip']}", rgb=(100, 116, 139))

        if qa_list:
            add_h2("4. 예상 반론 · 질문 방패 (Q&A 대비)")
            for q in qa_list:
                add_body(f"Q. {q.get('question', '')}", bold=True)
                add_body(f"A. {q.get('answer', '')} (근거 참고: p.{q.get('page_ref', '')})")

        add_h2("5. 한 주간 생활 숙제 & 검증 추천 찬양")
        add_body(f"• 암송 말씀: {homework.get('memory_verse', '')}", bold=True)
        for m in homework.get("daily_missions") or []:
            add_body(f"  ☑ {m}")
        for h in hymns:
            add_body(f"• [{h.get('timing', '찬양')}] {_format_hymn_label(h)} — {h.get('reason', '')}")

    doc.save(str(out_path))
    return out_path


# ── 2. Publication HTML -> PDF Exporter ──────────────────────────────────────

def render_lecture_handout_html(plan: dict[str, Any], variant: str = "teacher") -> str:
    variant = variant if variant in VARIANT_LABELS else "teacher"
    segments = plan.get("segments") or []
    homework = plan.get("homework") or {}
    hymns = plan.get("hymns") or []
    worksheet = plan.get("worksheet") or {}
    qa_list = plan.get("anticipated_qa") or []

    blocks: list[str] = []
    if variant in ("student_worksheet", "teacher_answer_key"):
        is_key = variant == "teacher_answer_key"
        blocks.append(
            f'<div class="meta-grid"><div><strong>소속 / 교구</strong>: </div><div><strong>성명</strong>: {"강사용 정답지" if is_key else ""}</div></div>'
        )
        items_html = []
        for it in worksheet.get("items") or []:
            txt = _fill_blank_with_answer(str(it.get("prompt_with_blank") or ""), str(it.get("answer") or "")) if is_key else str(it.get("prompt_with_blank") or "")
            items_html.append(
                f'<div class="ws-item"><span class="ws-no">{it.get("no", "")}.</span>'
                f'<div class="ws-text">{"<strong>" + _esc(txt) + "</strong>" if is_key else _esc(txt)} '
                f'<span class="page-pill">책 p.{it.get("page_ref", "")}</span></div></div>'
            )
        blocks.append(f'<h2>1. 핵심 빈칸 채우기 {"(정답 포함)" if is_key else ""}</h2><p class="hint">{_esc(worksheet.get("instructions"))}</p>{"".join(items_html)}')
        refl_html = "".join(
            f'<div class="refl-box"><div class="refl-q">Q{i}. {_esc(q)}</div>'
            + ("" if is_key else '<div class="write-lines"><div></div><div></div></div>')
            + "</div>"
            for i, q in enumerate(worksheet.get("reflection_questions") or [], start=1)
        )
        blocks.append(f'<h2>2. 마음 열기 · 적용 나눔 질문</h2>{refl_html}')
        m_html = "".join(f'<li>☐ {_esc(m)}</li>' for m in homework.get("daily_missions") or [])
        blocks.append(
            f'<h2>3. 이번 주 암송 말씀 &amp; 생활 숙제</h2>'
            f'<div class="verse-callout"><strong>암송·묵상 말씀:</strong> {_esc(homework.get("memory_verse"))}</div>'
            f'<ul class="clean-list">{m_html}</ul>'
        )
    elif variant == "homework_card":
        days = "".join(f'<div class="d-cell"><div>{d}</div><div class="d-sq"></div></div>' for d in ["월", "화", "수", "목", "금", "토", "주일"])
        m_html = "".join(f'<li>☐ {_esc(m)}</li>' for m in homework.get("daily_missions") or [])
        blocks.append(
            f'<div class="verse-callout"><strong>이번 주 암송 말씀:</strong> {_esc(homework.get("memory_verse"))}</div>'
            f'<h2>7일 실천 체크 트래커</h2><div class="day-grid">{days}</div>'
            f'<h2>한 주간 생활 숙제</h2><ul class="clean-list">{m_html}</ul>'
            f'<h2>다음 모임 나눔 질문</h2><div class="refl-box"><div class="refl-q">{_esc(homework.get("next_week_share_prompt"))}</div><div class="write-lines"><div></div><div></div><div></div></div></div>'
        )
    elif variant == "group_guide":
        s_html = "".join(f'<li>{_esc(x)}</li>' for x in plan.get("core_summary_3lines") or [])
        blocks.append(f'<h2>1. 오늘 모임 3줄 핵심</h2><ol class="num-list">{s_html}</ol>')
        a_blocks = []
        for seg in segments:
            act = seg.get("activity") or {}
            st = "".join(f'<li>{_esc(x)}</li>' for x in act.get("steps") or [])
            a_blocks.append(
                f'<div class="card"><h3>[{_esc(seg.get("stage"))}] {_esc(act.get("title") or seg.get("title"))} '
                f'<span class="pill-ai">{_esc(act.get("type", "활동"))} · {act.get("minutes", 5)}분</span></h3>'
                f'<ol class="num-list">{st}</ol>'
                f'<div class="tip">인도자 팁: {_esc(act.get("facilitator_tip"))}</div></div>'
            )
        blocks.append(f'<h2>2. 단락별 소그룹 활동 · 토론 가이드</h2>{"".join(a_blocks)}')
        if hymns:
            h_html = "".join(f'<li><strong>[{_esc(h.get("timing"))}]</strong> {_esc(_format_hymn_label(h))} — {_esc(h.get("reason"))}</li>' for h in hymns)
            blocks.append(f'<h2>3. 추천 찬송가 · CCM</h2><ul class="clean-list">{h_html}</ul>')
    else:  # teacher
        s_html = "".join(f'<li>{_esc(x)}</li>' for x in plan.get("core_summary_3lines") or [])
        blocks.append(f'<h2>1. 5분 치트시트 — 3줄 핵심 요약</h2><ol class="num-list">{s_html}</ol>')
        blocks.append(f'<h2>2. 저자의 의도와 책 전체 연결고리</h2><div class="quote-box">{_esc(plan.get("author_intent_note"))}</div>')
        seg_html = []
        for seg in segments:
            evs = "".join(
                f'<div class="ev-line"><span class="pill-src">책 원문 p.{ev.get("page")}</span> “{_esc(ev.get("quote"))}” '
                f'<span class="muted">({_esc(ev.get("summary"))})</span></div>'
                for ev in seg.get("book_evidence") or []
            )
            act = seg.get("activity") or {}
            steps = "".join(f'<li>{_esc(st)}</li>' for st in act.get("steps") or [])
            seg_html.append(
                f'<div class="card">'
                f'<h3>{seg.get("order")}. {_esc(seg.get("stage"))} — {_esc(seg.get("title"))} <span class="pill-time">{seg.get("minutes")}분</span></h3>'
                f'{evs}'
                f'<div class="script-line"><span class="pill-ai">강사 멘트</span> {_esc(seg.get("teaching_script"))}</div>'
                f'<div class="aha-line"><strong>아하! 인사이트:</strong> {_esc(seg.get("insight_aha"))}</div>'
                f'<div class="act-box"><strong>특별 활동 · {_esc(act.get("title"))} ({act.get("minutes", 5)}분)</strong>'
                f'<ol class="num-list">{steps}</ol><div class="tip">팁: {_esc(act.get("facilitator_tip"))}</div></div>'
                f'</div>'
            )
        blocks.append(f'<h2>3. 분 단위 강의 진행안</h2>{"".join(seg_html)}')
        if qa_list:
            q_html = "".join(
                f'<div class="qa-item"><div><strong>Q. {_esc(q.get("question"))}</strong></div>'
                f'<div>A. {_esc(q.get("answer"))} <span class="page-pill">p.{q.get("page_ref")}</span></div></div>'
                for q in qa_list
            )
            blocks.append(f'<h2>4. 예상 반론 · 질문 방패</h2>{q_html}')
        h_html = "".join(f'<li><strong>[{_esc(h.get("timing"))}]</strong> {_esc(_format_hymn_label(h))} — {_esc(h.get("reason"))}</li>' for h in hymns)
        m_html = "".join(f'<li>☐ {_esc(m)}</li>' for m in homework.get("daily_missions") or [])
        blocks.append(f'<h2>5. 생활 숙제 &amp; 검증 추천 찬양</h2><div class="verse-callout"><strong>암송 말씀:</strong> {_esc(homework.get("memory_verse"))}</div><ul class="clean-list">{m_html}</ul><ul class="clean-list">{h_html}</ul>')

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8" />
<title>{_esc(plan.get('title'))} — {VARIANT_LABELS[variant]}</title>
<style>
  @page {{ size: A4 portrait; margin: 14mm; }}
  body {{ font-family: "Malgun Gothic", "Noto Sans KR", sans-serif; color: #0F172A; font-size: 10.5pt; line-height: 1.6; }}
  .hdr {{ border-bottom: 2.5px solid #0F4C81; padding-bottom: 10px; margin-bottom: 16px; }}
  .kicker {{ font-size: 9pt; font-weight: 700; color: #0F4C81; }}
  h1 {{ font-size: 18pt; margin: 4px 0; color: #0F172A; }}
  .sub {{ font-size: 9.5pt; color: #64748B; }}
  h2 {{ font-size: 12pt; color: #0F4C81; border-left: 4px solid #0F4C81; padding-left: 8px; margin: 16px 0 8px; page-break-after: avoid; }}
  h3 {{ font-size: 11pt; margin: 0 0 8px; color: #0F172A; }}
  .card {{ border: 1px solid #CBD5E1; border-radius: 10px; padding: 12px 14px; margin-bottom: 12px; page-break-inside: avoid; }}
  .pill-src {{ background: #DBEAFE; color: #1E40AF; font-size: 8.5pt; font-weight: 700; padding: 1px 6px; border-radius: 4px; }}
  .pill-ai {{ background: #FEF3C7; color: #92400E; font-size: 8.5pt; font-weight: 700; padding: 1px 6px; border-radius: 4px; }}
  .pill-time {{ background: #0F4C81; color: #FFF; font-size: 8.5pt; font-weight: 700; padding: 1px 7px; border-radius: 999px; float: right; }}
  .page-pill {{ background: #F1F5F9; color: #475569; font-size: 8.5pt; padding: 1px 5px; border-radius: 4px; }}
  .ev-line, .script-line, .aha-line {{ margin: 6px 0; }}
  .aha-line {{ background: #FFFBEB; border-left: 3px solid #D97706; padding: 6px 10px; border-radius: 4px; }}
  .act-box {{ background: #F8FAFC; border: 1px dashed #94A3B8; border-radius: 8px; padding: 8px 10px; margin-top: 8px; }}
  .tip {{ font-size: 9pt; color: #475569; margin-top: 4px; }}
  .quote-box, .verse-callout {{ background: #EEF5FC; border-left: 4px solid #0F4C81; padding: 10px 12px; border-radius: 6px; margin: 8px 0; }}
  .meta-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 10px; border: 1px solid #CBD5E1; border-radius: 8px; padding: 10px 14px; margin-bottom: 12px; }}
  .ws-item {{ display: flex; gap: 8px; margin: 10px 0; font-size: 11pt; }}
  .ws-no {{ font-weight: 800; color: #0F4C81; }}
  .refl-box {{ border: 1px solid #CBD5E1; border-radius: 8px; padding: 10px 12px; margin-bottom: 10px; page-break-inside: avoid; }}
  .refl-q {{ font-weight: 700; margin-bottom: 8px; }}
  .write-lines div {{ border-bottom: 1px solid #CBD5E1; height: 24px; }}
  .day-grid {{ display: grid; grid-template-columns: repeat(7, 1fr); gap: 8px; margin-bottom: 12px; }}
  .d-cell {{ border: 1px solid #CBD5E1; border-radius: 8px; text-align: center; padding: 8px 4px; font-weight: 700; }}
  .d-sq {{ width: 20px; height: 20px; border: 2px solid #0F4C81; border-radius: 4px; margin: 6px auto 0; }}
  .clean-list {{ list-style: none; padding-left: 4px; }}
  .clean-list li {{ margin: 5px 0; }}
  .num-list {{ padding-left: 20px; }}
  .num-list li {{ margin: 4px 0; }}
  .qa-item {{ border-bottom: 1px solid #E2E8F0; padding: 8px 0; }}
  .muted {{ color: #64748B; font-size: 9pt; }}
  .hint {{ font-size: 9.5pt; color: #475569; margin-bottom: 8px; }}
</style>
</head>
<body>
  <div class="hdr">
    <div class="kicker">목포사랑의교회 강의 준비실 · {VARIANT_LABELS[variant]}</div>
    <h1>{_esc(plan.get('title'))}</h1>
    <div class="sub">{_esc(plan.get('doc_title'))} (p.{plan.get('page_start', 1)}~{plan.get('page_end', 1)}) · {plan.get('duration_minutes', 50)}분</div>
  </div>
  {"".join(blocks)}
</body>
</html>
"""


def export_lecture_pdf(plan: dict[str, Any], variant: str = "teacher") -> Path:
    variant = variant if variant in VARIANT_LABELS else "teacher"
    out_dir = get_lecture_exports_dir() / "pdf"
    out_dir.mkdir(parents=True, exist_ok=True)
    html_str = render_lecture_handout_html(plan, variant)
    uid = hashlib.sha1(html_str.encode("utf-8")).hexdigest()[:6]
    out_path = out_dir / f"{_safe_name(plan.get('title', ''))}_{VARIANT_LABELS[variant].replace(' ', '_')}_{uid}.pdf"

    browser = _find_headless_browser()
    if browser:
        with tempfile.TemporaryDirectory() as td:
            f_html = Path(td) / "handout.html"
            f_html.write_text(html_str, encoding="utf-8")
            cmd = [
                browser,
                "--headless=new",
                "--disable-gpu",
                "--no-pdf-header-footer",
                f"--print-to-pdf={out_path}",
                f_html.as_uri(),
            ]
            try:
                subprocess.run(cmd, check=True, timeout=35, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                if out_path.exists() and out_path.stat().st_size > 1500:
                    return out_path
            except Exception:
                pass

    # Fallback: PyMuPDF HTML story rendering
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    plain = re.sub(r"<[^>]+>", "\n", html_str)
    plain = re.sub(r"\n{3,}", "\n\n", plain).strip()
    page.insert_textbox(pymupdf.Rect(36, 36, 559, 806), plain[:3000], fontsize=9.5, fontname="korea")
    doc.save(str(out_path))
    doc.close()
    return out_path


# ── 3. Hancom Hangul (.hwpx / KS X 6101) Exporter ────────────────────────────

def export_lecture_hwpx(plan: dict[str, Any], variant: str = "teacher") -> Path:
    """Create a standards-compliant KS X 6101 Hancom Hangul (.hwpx) file ready for Hangul editing."""
    variant = variant if variant in VARIANT_LABELS else "teacher"
    out_dir = get_lecture_exports_dir() / "hwpx"
    out_dir.mkdir(parents=True, exist_ok=True)
    uid = hashlib.sha1(f"{plan.get('id')}:{variant}:{plan.get('updated_at')}".encode()).hexdigest()[:6]
    out_path = out_dir / f"{_safe_name(plan.get('title', ''))}_{VARIANT_LABELS[variant].replace(' ', '_')}_{uid}.hwpx"

    doc_title = f"{plan.get('title', '강의안')} ({VARIANT_LABELS[variant]})"
    sec_pr_xml = (
        '<hp:secPr id="" textDirection="HORIZONTAL" spaceColumns="1134" tabStop="8000" '
        'outlineShapeIDRef="1" memoShapeIDRef="0" textVerticalWidthHead="0" masterPageCnt="0">'
        '<hp:grid lineGrid="0" charGrid="0" wonggojiFormat="0"/>'
        '<hp:startNum pageStartsOn="BOTH" page="0" pic="0" tbl="0" equation="0"/>'
        '<hp:visibility hideFirstHeader="0" hideFirstFooter="0" hideFirstMasterPage="0" border="SHOW_ALL" fill="SHOW_ALL" hideFirstPageNum="0" hideFirstEmptyLine="0" showLineNumber="0"/>'
        '<hp:pagePr landscape="WIDELY" width="59528" height="84188" gutterType="LEFT_ONLY">'
        '<hp:margin header="4252" footer="4252" gutter="0" left="8504" right="8504" top="5668" bottom="4252"/>'
        "</hp:pagePr>"
        "</hp:secPr>"
    )
    body_blocks: list[str] = [
        '<hp:p id="0" paraPrIDRef="1" styleIDRef="0" pageBreak="0" columnBreak="0" merged="0">'
        f'<hp:run charPrIDRef="0">{sec_pr_xml}<hp:t>{xml_escape(doc_title)}</hp:t></hp:run></hp:p>',
        _hwpx_para(
            f"교재: {plan.get('doc_title', '')} (p.{plan.get('page_start', 1)}~{plan.get('page_end', 1)}) · {plan.get('duration_minutes', 50)}분",
            para_pr_id=2,
            char_pr_id=1,
        ),
        _hwpx_para("", para_pr_id=0, char_pr_id=2),
    ]

    segments = plan.get("segments") or []
    homework = plan.get("homework") or {}
    hymns = plan.get("hymns") or []
    worksheet = plan.get("worksheet") or {}

    if variant in ("student_worksheet", "teacher_answer_key"):
        is_key = variant == "teacher_answer_key"
        body_blocks.append(_hwpx_table([["소속 / 교구", "", "성명", "강사용 정답지" if is_key else ""]], header_row=False))
        body_blocks.append(_hwpx_para("1. 핵심 빈칸 채우기", para_pr_id=0, char_pr_id=3))
        for it in worksheet.get("items") or []:
            txt = _fill_blank_with_answer(str(it.get("prompt_with_blank") or ""), str(it.get("answer") or "")) if is_key else str(it.get("prompt_with_blank") or "")
            body_blocks.append(_hwpx_para(f"{it.get('no', '')}. {txt} (책 p.{it.get('page_ref', '')})", para_pr_id=0, char_pr_id=2))
        body_blocks.append(_hwpx_para("", para_pr_id=0, char_pr_id=2))
        body_blocks.append(_hwpx_para("2. 마음 열기 · 적용 나눔 질문", para_pr_id=0, char_pr_id=3))
        for i, q in enumerate(worksheet.get("reflection_questions") or [], start=1):
            body_blocks.append(_hwpx_para(f"Q{i}. {q}", para_pr_id=0, char_pr_id=2))
            if not is_key:
                body_blocks.append(_hwpx_para("나의 나눔: ________________________________________________", para_pr_id=0, char_pr_id=2))
        body_blocks.append(_hwpx_para("3. 이번 주 암송 말씀 및 생활 숙제", para_pr_id=0, char_pr_id=3))
        body_blocks.append(_hwpx_para(f"암송 말씀: {homework.get('memory_verse', '')}", para_pr_id=0, char_pr_id=2))
        for m in homework.get("daily_missions") or []:
            body_blocks.append(_hwpx_para(f"☐ {m}", para_pr_id=0, char_pr_id=2))
    else:
        body_blocks.append(_hwpx_para("1. 핵심 3줄 요약", para_pr_id=0, char_pr_id=3))
        for i, line in enumerate(plan.get("core_summary_3lines") or [], start=1):
            body_blocks.append(_hwpx_para(f"{i}) {line}", para_pr_id=0, char_pr_id=2))
        body_blocks.append(_hwpx_para("", para_pr_id=0, char_pr_id=2))
        body_blocks.append(_hwpx_para("2. 저자의 의도 및 단락별 진행안", para_pr_id=0, char_pr_id=3))
        body_blocks.append(_hwpx_para(str(plan.get("author_intent_note") or ""), para_pr_id=0, char_pr_id=2))
        if segments:
            rows = [["순서", "단계(분)", "핵심 주제", "단락별 활동"]] + [
                [
                    str(s.get("order", "")),
                    f"{s.get('stage', '')}({s.get('minutes', 10)}분)",
                    str(s.get("title", "")),
                    str((s.get("activity") or {}).get("title", "")),
                ]
                for s in segments
            ]
            body_blocks.append(_hwpx_table(rows, header_row=True))
        for seg in segments:
            body_blocks.append(_hwpx_para(f"[{seg.get('order')}. {seg.get('stage')} · {seg.get('minutes')}분] {seg.get('title')}", para_pr_id=0, char_pr_id=3))
            for ev in seg.get("book_evidence") or []:
                body_blocks.append(_hwpx_para(f"• [원문 p.{ev.get('page')}] “{ev.get('quote')}”", para_pr_id=0, char_pr_id=2))
            if seg.get("teaching_script"):
                body_blocks.append(_hwpx_para(f"• [강사 멘트] {seg['teaching_script']}", para_pr_id=0, char_pr_id=2))
            if seg.get("insight_aha"):
                body_blocks.append(_hwpx_para(f"• [아하! 인사이트] {seg['insight_aha']}", para_pr_id=0, char_pr_id=2))
        body_blocks.append(_hwpx_para("3. 한 주간 생활 숙제 & 추천 찬양", para_pr_id=0, char_pr_id=3))
        body_blocks.append(_hwpx_para(f"암송 말씀: {homework.get('memory_verse', '')}", para_pr_id=0, char_pr_id=2))
        for m in homework.get("daily_missions") or []:
            body_blocks.append(_hwpx_para(f"☐ {m}", para_pr_id=0, char_pr_id=2))
        for h in hymns:
            body_blocks.append(_hwpx_para(f"♪ [{h.get('timing')}] {_format_hymn_label(h)} — {h.get('reason', '')}", para_pr_id=0, char_pr_id=2))

    # Standard KS X 6101 OWPML package files (matching core/forms.py)
    version_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<hv:HCFVersion xmlns:hv="http://www.hancom.co.kr/hwpml/2011/version" '
        'tagetApplication="WORDPROCESSOR" major="5" minor="1" micro="1" buildNumber="0" os="1" xmlVersion="1.4" application="Hancom Office Hangul"/>'
    )
    container_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<ocf:container xmlns:ocf="urn:oasis:names:tc:opendocument:xmlns:container" '
        'xmlns:hpf="http://www.hancom.co.kr/schema/2011/hpf">'
        "<ocf:rootfiles>"
        '<ocf:rootfile full-path="Contents/content.hpf" media-type="application/hwpml-package+xml"/>'
        "</ocf:rootfiles></ocf:container>"
    )
    manifest_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<odf:manifest xmlns:odf="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0"/>'
    )
    content_hpf = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<opf:package xmlns:opf="http://www.idpf.org/2007/opf/" version="" unique-identifier="" id="">'
        f"<opf:metadata><opf:title>{xml_escape(doc_title)}</opf:title><opf:language>ko</opf:language></opf:metadata>"
        "<opf:manifest>"
        '<opf:item id="header" href="Contents/header.xml" media-type="application/xml"/>'
        '<opf:item id="section0" href="Contents/section0.xml" media-type="application/xml"/>'
        "</opf:manifest>"
        '<opf:spine><opf:itemref idref="header" linear="yes"/><opf:itemref idref="section0" linear="yes"/></opf:spine>'
        "</opf:package>"
    )
    header_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<hh:head xmlns:hh="http://www.hancom.co.kr/hwpml/2011/head" '
        'xmlns:hc="http://www.hancom.co.kr/hwpml/2011/core" version="1.4" secCnt="1">'
        '<hh:beginNum page="1" footnote="1" endnote="1" pic="1" tbl="1" equation="1"/>'
        "<hh:refList>"
        '<hh:fontfaces itemCnt="1"><hh:fontface lang="HANGUL" fontCnt="1">'
        '<hh:font id="0" face="맑은 고딕" type="TTF" isEmbedded="0"/>'
        "</hh:fontface></hh:fontfaces>"
        '<hh:borderFills itemCnt="4">'
        '<hh:borderFill id="1" threeD="0" shadow="0" centerLine="NONE" breakCellSeparateLine="0"><hh:leftBorder type="NONE" width="0.1 mm" color="#000000"/><hh:rightBorder type="NONE" width="0.1 mm" color="#000000"/><hh:topBorder type="NONE" width="0.1 mm" color="#000000"/><hh:bottomBorder type="NONE" width="0.1 mm" color="#000000"/></hh:borderFill>'
        '<hh:borderFill id="2" threeD="0" shadow="0" centerLine="NONE" breakCellSeparateLine="0"><hh:leftBorder type="NONE" width="0.1 mm" color="#000000"/><hh:rightBorder type="NONE" width="0.1 mm" color="#000000"/><hh:topBorder type="NONE" width="0.1 mm" color="#000000"/><hh:bottomBorder type="NONE" width="0.1 mm" color="#000000"/></hh:borderFill>'
        '<hh:borderFill id="3" threeD="0" shadow="0" centerLine="NONE" breakCellSeparateLine="0"><hh:leftBorder type="SOLID" width="0.12 mm" color="#94A3B8"/><hh:rightBorder type="SOLID" width="0.12 mm" color="#94A3B8"/><hh:topBorder type="SOLID" width="0.12 mm" color="#94A3B8"/><hh:bottomBorder type="SOLID" width="0.12 mm" color="#94A3B8"/><hc:fillBrush><hc:winBrush faceColor="#FFFFFF" hatchColor="#999999" alpha="0"/></hc:fillBrush></hh:borderFill>'
        '<hh:borderFill id="4" threeD="0" shadow="0" centerLine="NONE" breakCellSeparateLine="0"><hh:leftBorder type="SOLID" width="0.12 mm" color="#94A3B8"/><hh:rightBorder type="SOLID" width="0.12 mm" color="#94A3B8"/><hh:topBorder type="SOLID" width="0.12 mm" color="#94A3B8"/><hh:bottomBorder type="SOLID" width="0.12 mm" color="#94A3B8"/><hc:fillBrush><hc:winBrush faceColor="#EEF2F7" hatchColor="#999999" alpha="0"/></hc:fillBrush></hh:borderFill>'
        "</hh:borderFills>"
        '<hh:charProperties itemCnt="5">'
        '<hh:charPr id="0" height="1600" textColor="#0F172A" shadeColor="none" useFontSpace="0" useKerning="0" symMark="NONE" borderFillIDRef="2"><hh:fontRef hangul="0" latin="0" hanja="0" japanese="0" other="0" symbol="0" user="0"/><hh:bold/></hh:charPr>'
        '<hh:charPr id="1" height="850" textColor="#64748B" shadeColor="none" useFontSpace="0" useKerning="0" symMark="NONE" borderFillIDRef="2"><hh:fontRef hangul="0" latin="0" hanja="0" japanese="0" other="0" symbol="0" user="0"/></hh:charPr>'
        '<hh:charPr id="2" height="1000" textColor="#1E293B" shadeColor="none" useFontSpace="0" useKerning="0" symMark="NONE" borderFillIDRef="2"><hh:fontRef hangul="0" latin="0" hanja="0" japanese="0" other="0" symbol="0" user="0"/></hh:charPr>'
        '<hh:charPr id="3" height="1100" textColor="#0F4C81" shadeColor="none" useFontSpace="0" useKerning="0" symMark="NONE" borderFillIDRef="2"><hh:fontRef hangul="0" latin="0" hanja="0" japanese="0" other="0" symbol="0" user="0"/><hh:bold/></hh:charPr>'
        '<hh:charPr id="4" height="950" textColor="#475569" shadeColor="none" useFontSpace="0" useKerning="0" symMark="NONE" borderFillIDRef="2"><hh:fontRef hangul="0" latin="0" hanja="0" japanese="0" other="0" symbol="0" user="0"/><hh:bold/></hh:charPr>'
        "</hh:charProperties>"
        '<hh:paraProperties itemCnt="3">'
        '<hh:paraPr id="0" tabPrIDRef="0" condense="0" fontLineHeight="0" snapToGrid="1" suppressLineNumbers="0" checked="0"><hh:align horizontal="LEFT" vertical="BASELINE"/><hh:lineSpacing type="PERCENT" value="150" unit="HWPUNIT"/></hh:paraPr>'
        '<hh:paraPr id="1" tabPrIDRef="0" condense="0" fontLineHeight="0" snapToGrid="1" suppressLineNumbers="0" checked="0"><hh:align horizontal="CENTER" vertical="BASELINE"/><hh:lineSpacing type="PERCENT" value="160" unit="HWPUNIT"/></hh:paraPr>'
        '<hh:paraPr id="2" tabPrIDRef="0" condense="0" fontLineHeight="0" snapToGrid="1" suppressLineNumbers="0" checked="0"><hh:align horizontal="RIGHT" vertical="BASELINE"/><hh:lineSpacing type="PERCENT" value="150" unit="HWPUNIT"/></hh:paraPr>'
        "</hh:paraProperties>"
        "</hh:refList></hh:head>"
    )
    section0_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<hs:sec xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" '
        'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph" '
        'xmlns:hc="http://www.hancom.co.kr/hwpml/2011/core">'
        + "".join(body_blocks)
        + "</hs:sec>"
    )

    with zipfile.ZipFile(str(out_path), "w") as zf:
        zf.writestr("mimetype", "application/hwp+zip", compress_type=zipfile.ZIP_STORED)
        zf.writestr("version.xml", version_xml.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("META-INF/container.xml", container_xml.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("META-INF/manifest.xml", manifest_xml.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("Contents/content.hpf", content_hpf.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("Contents/header.xml", header_xml.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("Contents/section0.xml", section0_xml.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)

    return out_path


# ── 4. PowerPoint (.pptx) 16:9 Slide Deck Exporter ───────────────────────────

def export_lecture_pptx(plan: dict[str, Any]) -> Path:
    """Generate a ready-to-present 16:9 widescreen PowerPoint (.pptx) lecture deck."""
    out_dir = get_lecture_exports_dir() / "pptx"
    out_dir.mkdir(parents=True, exist_ok=True)
    uid = hashlib.sha1(f"{plan.get('id')}:{plan.get('updated_at')}".encode()).hexdigest()[:6]
    out_path = out_dir / f"{_safe_name(plan.get('title', ''))}_강의슬라이드_{uid}.pptx"

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank_layout = prs.slide_layouts[6]

    NAVY = PptRGB(15, 76, 129)
    DARK = PptRGB(11, 41, 72)
    GOLD = PptRGB(217, 119, 6)
    SLATE = PptRGB(51, 65, 85)
    INK = PptRGB(15, 23, 42)
    SOFT = PptRGB(238, 245, 252)
    WHITE = PptRGB(255, 255, 255)

    def add_text_box(slide: Any, left: float, top: float, w: float, h: float, text: str, size: float = 20, bold: bool = False, color: PptRGB = INK, align: Any = PP_ALIGN.LEFT) -> None:
        tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(w), Inches(h))
        tf = tb.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.alignment = align
        run = p.add_run()
        run.text = text
        run.font.name = "맑은 고딕"
        run.font.size = PptPt(size)
        run.font.bold = bold
        run.font.color.rgb = color

    def add_header_bar(slide: Any, kicker: str, title: str) -> None:
        bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(1.15))
        bar.fill.solid()
        bar.fill.fore_color.rgb = NAVY
        bar.line.fill.background()
        add_text_box(slide, 0.7, 0.16, 11.8, 0.3, kicker, size=12, bold=True, color=PptRGB(191, 219, 254))
        add_text_box(slide, 0.7, 0.44, 11.8, 0.6, title, size=24, bold=True, color=WHITE)

    # Slide 1: Cover
    s1 = prs.slides.add_slide(blank_layout)
    bg = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(7.5))
    bg.fill.solid()
    bg.fill.fore_color.rgb = DARK
    bg.line.fill.background()
    accent = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.8), Inches(1.8), Inches(1.2), Inches(0.08))
    accent.fill.solid()
    accent.fill.fore_color.rgb = GOLD
    accent.line.fill.background()
    add_text_box(s1, 0.8, 1.3, 11.5, 0.4, f"{plan.get('doc_title', '')} · p.{plan.get('page_start', 1)}~{plan.get('page_end', 1)}", size=16, bold=True, color=PptRGB(191, 219, 254))
    add_text_box(s1, 0.8, 2.1, 11.5, 2.0, str(plan.get("title") or "강의안"), size=40, bold=True, color=WHITE)
    add_text_box(s1, 0.8, 4.3, 11.5, 1.0, str(plan.get("subtitle") or ""), size=20, color=PptRGB(226, 232, 240))
    add_text_box(s1, 0.8, 6.4, 11.5, 0.5, f"목포사랑의교회 강의 준비실 · {plan.get('duration_minutes', 50)}분", size=14, color=PptRGB(148, 163, 184))

    # Slide 2: Author Intent & 3 Core Takeaways
    s2 = prs.slides.add_slide(blank_layout)
    add_header_bar(s2, "BOOK INTENT · CORE SUMMARY", "저자의 핵심 의도와 오늘 꼭 기억할 3가지")
    box = s2.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.7), Inches(1.5), Inches(11.9), Inches(1.55))
    box.fill.solid()
    box.fill.fore_color.rgb = SOFT
    box.line.color.rgb = NAVY
    add_text_box(s2, 0.95, 1.65, 11.4, 1.25, f"저자의 의도: {str(plan.get('author_intent_note') or '')[:260]}", size=17, bold=True, color=DARK)

    for idx, line in enumerate((plan.get("core_summary_3lines") or [])[:3]):
        y = 3.35 + idx * 1.2
        pill = s2.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.7), Inches(y), Inches(0.8), Inches(0.75))
        pill.fill.solid()
        pill.fill.fore_color.rgb = NAVY
        pill.line.fill.background()
        add_text_box(s2, 0.7, y + 0.14, 0.8, 0.5, f"0{idx+1}", size=20, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
        add_text_box(s2, 1.7, y + 0.08, 10.9, 0.95, str(line), size=18, color=INK)

    # Slides 3..N: Each Segment (Quote + Insight + Activity)
    for seg in (plan.get("segments") or [])[:6]:
        sl = prs.slides.add_slide(blank_layout)
        add_header_bar(sl, f"{seg.get('stage', '')} · {seg.get('minutes', 10)}분", str(seg.get("title") or "강의 단락"))
        evs = seg.get("book_evidence") or []
        if evs:
            ev0 = evs[0]
            qbox = sl.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.7), Inches(1.45), Inches(11.9), Inches(1.6))
            qbox.fill.solid()
            qbox.fill.fore_color.rgb = SOFT
            qbox.line.color.rgb = NAVY
            add_text_box(sl, 0.95, 1.6, 11.4, 1.35, f"[책 원문 p.{ev0.get('page', '')}] “{str(ev0.get('quote', ''))[:200]}”", size=18, bold=True, color=DARK)
        if seg.get("insight_aha"):
            abox = sl.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.7), Inches(3.25), Inches(11.9), Inches(1.5))
            abox.fill.solid()
            abox.fill.fore_color.rgb = PptRGB(255, 251, 235)
            abox.line.color.rgb = GOLD
            add_text_box(sl, 0.95, 3.4, 11.4, 1.25, f"아하! 깨달음 인사이트\n{str(seg['insight_aha'])[:210]}", size=17, color=INK)
        act = seg.get("activity") or {}
        if act.get("title"):
            steps_txt = "  /  ".join(str(x) for x in (act.get("steps") or [])[:2])
            add_text_box(sl, 0.75, 5.05, 11.8, 0.5, f"함께하는 활동 · {act['title']} ({act.get('minutes', 5)}분)", size=19, bold=True, color=NAVY)
            add_text_box(sl, 0.75, 5.6, 11.8, 1.3, steps_txt[:260], size=16, color=SLATE)

    # Slide: Homework & Recommended Hymns
    s_end = prs.slides.add_slide(blank_layout)
    add_header_bar(s_end, "WEEKLY ACTION & WORSHIP", "한 주간 생활 숙제 & 추천 찬송가 · CCM")
    hw = plan.get("homework") or {}
    add_text_box(s_end, 0.7, 1.45, 6.2, 0.5, f"암송 말씀: {hw.get('memory_verse', '')}", size=18, bold=True, color=NAVY)
    missions_str = "\n\n".join(f"☑  {m}" for m in (hw.get("daily_missions") or [])[:4])
    add_text_box(s_end, 0.7, 2.1, 6.3, 4.7, missions_str, size=16, color=INK)

    add_text_box(s_end, 7.3, 1.45, 5.3, 0.5, "추천 찬송가 · CCM (검증 인덱스)", size=18, bold=True, color=GOLD)
    hymns_str = "\n\n".join(
        f"♪ [{h.get('timing', '찬양')}] {_format_hymn_label(h)}\n   {h.get('reason', '')}"
        for h in (plan.get("hymns") or [])[:4]
    )
    add_text_box(s_end, 7.3, 2.1, 5.3, 4.7, hymns_str, size=15, color=SLATE)

    prs.save(str(out_path))
    return out_path
