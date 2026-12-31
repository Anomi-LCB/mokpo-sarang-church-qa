from __future__ import annotations

import io
import json
import re
import subprocess
import tempfile
import time
import uuid
from collections import defaultdict
from html import escape as html_escape
from pathlib import Path
from typing import Any

from core.database import Database, now_iso
from core.lecture_export import (
    _resolve_block_image_path,
    build_lecture_flagship_deck_artifact,
)
from core.lecture_store import (
    BLOCK_TYPE_LABELS,
    LectureStore,
    convert_v1_segments_to_blocks,
    normalize_blocks,
)
from core.retriever import retrieve
from core.std_publisher import _find_headless_browser
from core.studio_generator import (
    _clean_snippet,
    _DEADLINE_RE,
    _make_citation,
    _target_count_by_length,
    ensure_studio_schema,
    list_studio_artifacts,
)

from core.lecture_studio_pack.catalog import *

def _render_html_to_pdf(html_doc: str, name: str = "doc") -> bytes:
    browser = _find_headless_browser()
    if not browser:
        raise RuntimeError("PDF 렌더링용 브라우저(Edge/Chrome)를 찾을 수 없습니다.")
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        html_path = tmp / f"{name}.html"
        pdf_path = tmp / f"{name}.pdf"
        profile_dir = tmp / "profile"
        profile_dir.mkdir(exist_ok=True)
        html_path.write_text(html_doc, encoding="utf-8")
        cmd = [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--no-first-run",
            "--no-default-browser-check",
            f"--user-data-dir={profile_dir}",
            "--no-pdf-header-footer",
            f"--print-to-pdf={pdf_path}",
            html_path.as_uri(),
        ]
        subprocess.run(cmd, check=True, timeout=45, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not pdf_path.exists() or pdf_path.stat().st_size == 0:
            raise RuntimeError("PDF 파일이 생성되지 않았습니다.")
        return pdf_path.read_bytes()


def export_lecture_workbook_pdf(artifact: dict[str, Any], show_answers: bool = False) -> bytes:
    p = artifact.get("payload") or {}
    title = html_escape(str(p.get("workbook_title") or artifact.get("title") or "수강생 워크북"))
    subtitle = html_escape(str(p.get("subtitle") or ""))
    banner = html_escape(str(p.get("scripture_banner") or ""))
    word_bank = p.get("word_bank") or []
    sections = p.get("sections") or []
    challenges = p.get("weekly_challenge") or []
    answer_key = p.get("answer_key") or []

    wb_html = (
        f'<div class="bank"><strong>단어 은행</strong>: '
        + " &nbsp;·&nbsp; ".join(f"<span>{html_escape(str(w))}</span>" for w in word_bank)
        + "</div>"
        if word_bank
        else ""
    )
    sec_html = ""
    for sec in sections:
        items_html = ""
        for ci in sec.get("cloze_items") or []:
            txt = html_escape(str(ci.get("prompt_with_blank") or ""))
            if show_answers:
                txt += f' <strong class="ans">→ {html_escape(str(ci.get("answer") or ""))}</strong>'
            items_html += f'<div class="cloze">{txt}</div>'
        sec_html += (
            f'<section class="sec">'
            f'<h3>{sec.get("no", "")}. {html_escape(str(sec.get("heading") or ""))} '
            f'<small>{html_escape(str(sec.get("doc_title") or ""))} p.{sec.get("page_start", 1)}</small></h3>'
            f'<p class="sum">{html_escape(str(sec.get("summary") or ""))}</p>'
            f"{items_html}"
            f'<div class="note-box"><span>메모: {html_escape(str(sec.get("note_prompt") or ""))}</span></div>'
            f"</section>"
        )
    ch_html = "".join(f"<li>&#9744; {html_escape(str(c))}</li>" for c in challenges)
    ak_html = (
        '<div class="ak"><strong>정답지</strong>: '
        + " / ".join(f"({a['no']}) {html_escape(str(a['answer']))}" for a in answer_key)
        + "</div>"
        if answer_key and show_answers
        else ""
    )

    doc_html = f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"/><title>{title}</title>
<style>
@page {{ size: A4 portrait; margin: 16mm 14mm; }}
body {{ font-family: 'Malgun Gothic', 'Pretendard', sans-serif; color: #19191b; font-size: 10pt; line-height: 1.6; margin: 0; }}
header {{ border-bottom: 2px solid #163b5c; padding-bottom: 10px; margin-bottom: 14px; }}
.kicker {{ font-size: 8.5pt; color: #163b5c; font-weight: 700; letter-spacing: .06em; }}
h1 {{ font-size: 18pt; margin: 4px 0; }}
.meta {{ font-size: 9pt; color: #525866; }}
.bank {{ background: #f3f6fa; border: 1px solid #cbd5e1; border-radius: 6px; padding: 8px 12px; margin-bottom: 14px; font-size: 9.5pt; }}
.sec {{ margin-bottom: 16px; page-break-inside: avoid; }}
.sec h3 {{ font-size: 11.5pt; color: #163b5c; border-bottom: 1px solid #e2e8f0; padding-bottom: 3px; margin: 0 0 6px; }}
.sec h3 small {{ font-size: 8pt; color: #64748b; font-weight: 400; float: right; }}
.sum {{ margin: 0 0 6px; color: #334155; font-size: 9.5pt; }}
.cloze {{ background: #fbfcfd; border-left: 3px solid #163b5c; padding: 6px 10px; margin: 5px 0; }}
.ans {{ color: #0f766e; }}
.note-box {{ border: 1px dashed #cbd5e1; height: 42px; margin-top: 6px; padding: 4px 8px; font-size: 8pt; color: #94a3b8; }}
ul {{ padding-left: 18px; margin: 6px 0; }}
.ak {{ margin-top: 16px; padding: 10px 12px; background: #f8fafc; border-top: 2px solid #94a3b8; font-size: 9pt; }}
</style></head><body>
<header>
  <div class="kicker">LEXIA · LECTURE WORKBOOK</div>
  <h1>{title}</h1>
  <div class="meta">{subtitle}{' · ' + banner if banner else ''} &nbsp;|&nbsp; 이름: ____________</div>
</header>
{wb_html}
{sec_html}
<section class="sec"><h3>한 주간 적용 과제</h3><ul>{ch_html}</ul></section>
{ak_html}
</body></html>"""
    return _render_html_to_pdf(doc_html, "workbook")


def export_lecture_workbook_docx(artifact: dict[str, Any]) -> bytes:
    import docx
    from docx.shared import Pt

    p = artifact.get("payload") or {}
    d = docx.Document()
    d.add_heading(str(p.get("workbook_title") or artifact.get("title") or "수강생 워크북"), level=0)
    if p.get("subtitle") or p.get("scripture_banner"):
        d.add_paragraph(f"{p.get('subtitle', '')} · {p.get('scripture_banner', '')}")
    if p.get("word_bank"):
        para = d.add_paragraph()
        r = para.add_run("단어 은행: " + " · ".join(str(x) for x in p["word_bank"]))
        r.bold = True
        r.font.size = Pt(10)
    for sec in p.get("sections") or []:
        d.add_heading(f"{sec.get('no', '')}. {sec.get('heading', '')}", level=1)
        d.add_paragraph(str(sec.get("summary") or ""))
        for ci in sec.get("cloze_items") or []:
            d.add_paragraph(f"• {ci.get('prompt_with_blank', '')}")
        d.add_paragraph(f"[메모] {sec.get('note_prompt', '')}\n")
    d.add_heading("한 주간 적용 과제", level=1)
    for c in p.get("weekly_challenge") or []:
        d.add_paragraph(f"☐ {c}")
    d.add_page_break()
    d.add_heading("강사용 정답지", level=1)
    for ak in p.get("answer_key") or []:
        d.add_paragraph(f"({ak['no']}) {ak['answer']} — {ak['section']}")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def export_lecture_smallgroup_pdf(artifact: dict[str, Any]) -> bytes:
    p = artifact.get("payload") or {}
    title = html_escape(str(p.get("guide_title") or artifact.get("title") or "소그룹 나눔지"))
    verse = html_escape(str(p.get("theme_verse") or ""))
    dur = p.get("duration_minutes", 60)
    stages = p.get("stages") or []
    stems = p.get("sentence_stems") or []

    stages_html = ""
    for st in stages:
        qs_html = "".join(
            f'<div class="q"><strong>Q.</strong> {html_escape(str(q.get("q") or ""))}'
            f'<div class="tip">리더 팁: {html_escape(str(q.get("leader_tip") or ""))}</div></div>'
            for q in st.get("questions") or []
        )
        stages_html += (
            f'<section class="stage"><h3>{st.get("no", "")}. {html_escape(str(st.get("title") or ""))} '
            f'<span class="min">{st.get("time_min", 10)}분</span></h3>'
            f'<p class="goal">{html_escape(str(st.get("goal") or ""))}</p>{qs_html}</section>'
        )
    stems_html = "".join(f"<li>“{html_escape(str(s))}”</li>" for s in stems)

    doc_html = f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"/><title>{title}</title>
<style>
@page {{ size: A4 portrait; margin: 16mm 14mm; }}
body {{ font-family: 'Malgun Gothic', 'Pretendard', sans-serif; color: #1a1b1f; font-size: 10pt; line-height: 1.6; margin: 0; }}
header {{ border-bottom: 2px solid #2f5e4e; padding-bottom: 10px; margin-bottom: 14px; }}
.kicker {{ font-size: 8.5pt; color: #2f5e4e; font-weight: 700; letter-spacing: .06em; }}
h1 {{ font-size: 18pt; margin: 4px 0; }}
.meta {{ font-size: 9pt; color: #525866; }}
.stage {{ margin-bottom: 14px; page-break-inside: avoid; border: 1px solid #e2e8f0; border-radius: 6px; padding: 10px 12px; }}
.stage h3 {{ font-size: 11.5pt; color: #2f5e4e; margin: 0 0 4px; }}
.min {{ float: right; font-size: 9pt; color: #475569; }}
.goal {{ margin: 0 0 8px; font-size: 9pt; color: #64748b; }}
.q {{ margin: 6px 0; }}
.tip {{ font-size: 8.5pt; color: #475569; background: #f4f7f5; padding: 4px 8px; border-radius: 4px; margin-top: 3px; }}
.stems {{ background: #f8faf9; border-left: 3px solid #2f5e4e; padding: 8px 12px; }}
</style></head><body>
<header>
  <div class="kicker">LEXIA · SMALL GROUP GUIDE</div>
  <h1>{title}</h1>
  <div class="meta">본문/근거: {verse} &nbsp;|&nbsp; 권장 진행 시간: {dur}분</div>
</header>
{stages_html}
<section class="stems"><strong>나눔 시작 문장 도우미</strong><ul>{stems_html}</ul></section>
</body></html>"""
    return _render_html_to_pdf(doc_html, "smallgroup")


def export_lecture_smallgroup_docx(artifact: dict[str, Any]) -> bytes:
    import docx

    p = artifact.get("payload") or {}
    d = docx.Document()
    d.add_heading(str(p.get("guide_title") or artifact.get("title") or "소그룹 나눔지"), level=0)
    d.add_paragraph(f"본문/근거: {p.get('theme_verse', '')} · 권장 시간: {p.get('duration_minutes', 60)}분")
    for st in p.get("stages") or []:
        d.add_heading(f"{st.get('no', '')}. {st.get('title', '')} ({st.get('time_min', 10)}분)", level=1)
        d.add_paragraph(str(st.get("goal") or ""))
        for q in st.get("questions") or []:
            d.add_paragraph(f"Q. {q.get('q', '')}")
            d.add_paragraph(f"   리더 팁: {q.get('leader_tip', '')}")
    d.add_heading("나눔 시작 문장 도우미", level=1)
    for s in p.get("sentence_stems") or []:
        d.add_paragraph(f"• {s}")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def export_lecture_cuecard_pdf(artifact: dict[str, Any]) -> bytes:
    p = artifact.get("payload") or {}
    cc = p.get("cue_card") or {}
    title = html_escape(str(artifact.get("title") or "강단 큐카드"))
    segs = cc.get("segments") or []
    rows_html = "".join(
        f'<tr><td class="t">{html_escape(str(s.get("time_range") or ""))}</td>'
        f'<td><strong>{html_escape(str(s.get("title") or ""))}</strong>'
        f'{" <span class=\"cut\">[축약 가능]</span>" if s.get("cut_if_short") else ""}'
        f'<div class="k">{html_escape(str(s.get("key_line") or ""))}</div>'
        f'<div class="tr">전환 → {html_escape(str(s.get("transition_line") or ""))}</div></td>'
        f'<td class="m">{s.get("minutes", 5)}분</td></tr>'
        for s in segs
    )
    hints = cc.get("owner_private_hints") or []
    hints_html = (
        '<div class="priv"><strong>강사 전용 메모 (비공개)</strong><ul>'
        + "".join(f"<li><strong>{html_escape(str(h.get('title') or ''))}</strong>: {html_escape(str(h.get('text') or ''))}</li>" for h in hints)
        + "</ul></div>"
        if hints
        else ""
    )
    doc_html = f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"/><title>{title}</title>
<style>
@page {{ size: A5 portrait; margin: 10mm; }}
body {{ font-family: 'Malgun Gothic', sans-serif; color: #16181d; font-size: 9pt; line-height: 1.45; margin: 0; }}
h1 {{ font-size: 13pt; margin: 0 0 6px; border-bottom: 2px solid #163b5c; padding-bottom: 4px; }}
.hook {{ background: #f3f6fa; padding: 6px 9px; border-left: 3px solid #163b5c; margin-bottom: 8px; font-size: 8.5pt; }}
table {{ width: 100%; border-collapse: collapse; }}
th, td {{ border-bottom: 1px solid #d1d5db; padding: 5px 4px; vertical-align: top; }}
td.t {{ width: 66px; font-family: monospace; font-size: 8pt; color: #163b5c; font-weight: 700; }}
td.m {{ width: 32px; text-align: right; color: #64748b; }}
.k {{ font-size: 8.5pt; color: #334155; margin-top: 2px; }}
.tr {{ font-size: 7.5pt; color: #64748b; margin-top: 2px; }}
.cut {{ font-size: 7.5pt; color: #b45309; }}
.priv {{ margin-top: 10px; border: 1px dashed #b45309; background: #fffbeb; padding: 6px 8px; font-size: 8pt; }}
</style></head><body>
<h1>{title} ({cc.get("total_minutes", 50)}분)</h1>
<div class="hook"><strong>도입:</strong> {html_escape(str(cc.get("opening_hook") or ""))}</div>
<table><tbody>{rows_html}</tbody></table>
<div class="hook" style="margin-top:8px;"><strong>마무리:</strong> {html_escape(str(cc.get("closing_call") or ""))}</div>
{hints_html}
</body></html>"""
    return _render_html_to_pdf(doc_html, "cuecard")


def export_lecture_cuecard_html(artifact: dict[str, Any]) -> bytes:
    """Standalone downloadable SermonShots-grade card news HTML deck."""
    p = artifact.get("payload") or {}
    cards = p.get("social_cards") or []
    title = html_escape(str(artifact.get("title") or "카드뉴스"))
    pal_map = {
        "ivory_ink": ("#f7f5f0", "#181a1f", "#163b5c"),
        "navy_gold": ("#0e223d", "#f8f6f0", "#d4a853"),
        "sage_linen": ("#eef1ec", "#1d2a24", "#355c4b"),
        "burgundy_cream": ("#2b191c", "#f6efe4", "#d9a97c"),
    }
    cards_html = ""
    for c in cards:
        bg, fg, ac = pal_map.get(str(c.get("palette_id") or "ivory_ink"), pal_map["ivory_ink"])
        cards_html += (
            f'<div class="card" style="background:{bg};color:{fg};">'
            f'<div class="kicker" style="color:{ac};">{html_escape(str(c.get("kicker") or ""))}</div>'
            f'<h2>{html_escape(str(c.get("headline") or ""))}</h2>'
            f'<p>{html_escape(str(c.get("body") or ""))}</p>'
            f'<div class="foot"><span>{html_escape(str(c.get("footer") or ""))}</span>'
            f'<span>{c.get("card_no", 1)} / {len(cards)}</span></div></div>'
        )
    doc = f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>{title}</title><style>
body{{margin:0;padding:32px;background:#eceae4;font-family:'Pretendard','Malgun Gothic',sans-serif;}}
h1{{text-align:center;font-size:18px;color:#181a1f;margin:0 0 24px;}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:20px;max-width:1100px;margin:0 auto;}}
.card{{aspect-ratio:4/5;border-radius:18px;padding:32px;display:flex;flex-direction:column;justify-content:space-between;box-shadow:0 12px 30px rgba(0,0,0,.1);box-sizing:border-box;}}
.kicker{{font-size:12px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;}}
.card h2{{font-size:26px;line-height:1.3;margin:16px 0 12px;font-weight:800;word-break:keep-all;}}
.card p{{font-size:15px;line-height:1.65;margin:0;opacity:.9;word-break:keep-all;flex:1;}}
.foot{{display:flex;justify-content:space-between;font-size:11.5px;opacity:.65;border-top:1px solid currentColor;padding-top:12px;margin-top:20px;}}
</style></head><body><h1>{title}</h1><div class="grid">{cards_html}</div></body></html>"""
    return doc.encode("utf-8")


# ── 7. Dedicated Exporters for New 5 Lecture Studio Tools (v19) ──────────────

def _export_simple_a4_pdf(title: str, kicker: str, meta: str, body_html: str, accent: str = "#163b5c", name: str = "doc") -> bytes:
    doc_html = f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"/><title>{html_escape(title)}</title>
<style>
@page {{ size: A4 portrait; margin: 15mm 14mm; }}
body {{ font-family: 'Malgun Gothic', 'Pretendard', sans-serif; color: #19191b; font-size: 9.8pt; line-height: 1.6; margin: 0; }}
header {{ border-bottom: 2px solid {accent}; padding-bottom: 9px; margin-bottom: 14px; }}
.kicker {{ font-size: 8.5pt; color: {accent}; font-weight: 700; letter-spacing: .06em; }}
h1 {{ font-size: 17pt; margin: 4px 0; }}
.meta {{ font-size: 9pt; color: #525866; }}
.card {{ border: 1px solid #d9e0e8; border-left: 3.5px solid {accent}; border-radius: 6px; padding: 10px 13px; margin-bottom: 11px; page-break-inside: avoid; background: #fbfcfd; }}
.card h3 {{ margin: 0 0 5px; font-size: 11pt; color: {accent}; }}
.sub {{ font-size: 8.5pt; color: #64748b; margin-bottom: 5px; }}
.q {{ background: #f1f5f9; padding: 5px 9px; border-radius: 4px; margin-top: 6px; font-size: 9.2pt; }}
table {{ width: 100%; border-collapse: collapse; margin-top: 6px; font-size: 9.2pt; }}
th, td {{ border: 1px solid #cbd5e1; padding: 6px 8px; vertical-align: top; text-align: left; }}
th {{ background: {accent}; color: #fff; }}
</style></head><body>
<header><div class="kicker">{html_escape(kicker)}</div><h1>{html_escape(title)}</h1><div class="meta">{html_escape(meta)}</div></header>
{body_html}
</body></html>"""
    return _render_html_to_pdf(doc_html, name)


def export_lecture_devotional_pdf(artifact: dict[str, Any]) -> bytes:
    p = artifact.get("payload") or {}
    body = ""
    for d in p.get("days") or []:
        body += (
            f'<div class="card"><h3>{d.get("day_no", "")}일차 ({html_escape(str(d.get("weekday", "")))}) · {html_escape(str(d.get("arc_label", "")))} — {html_escape(str(d.get("theme", "")))}</h3>'
            f'<div class="sub">{html_escape(str(d.get("scripture_ref", "")))}</div>'
            f'<p><em>“{html_escape(str(d.get("focus_quote", "")))}”</em></p>'
            f'<p>{html_escape(str(d.get("meditation", "")))}</p>'
            f'<div class="q"><strong>묵상 질문:</strong> {html_escape(str(d.get("reflection_q", "")))}<br/>'
            f'<strong>한 줄 기도:</strong> {html_escape(str(d.get("one_line_prayer", "")))}</div></div>'
        )
    return _export_simple_a4_pdf(str(p.get("guide_title") or artifact.get("title")), "LEXIA · 5-DAY DEVOTIONAL", str(p.get("theme_summary") or ""), body, "#2f5e4e", "devotional")


def export_lecture_devotional_docx(artifact: dict[str, Any]) -> bytes:
    import docx
    p = artifact.get("payload") or {}
    d = docx.Document()
    d.add_heading(str(p.get("guide_title") or artifact.get("title")), level=0)
    d.add_paragraph(str(p.get("theme_summary") or ""))
    for day in p.get("days") or []:
        d.add_heading(f"{day.get('day_no')}일차 ({day.get('weekday')}) · {day.get('theme')}", level=1)
        d.add_paragraph(f"“{day.get('focus_quote', '')}” ({day.get('scripture_ref', '')})")
        d.add_paragraph(str(day.get("meditation") or ""))
        d.add_paragraph(f"묵상 질문: {day.get('reflection_q', '')}")
        d.add_paragraph(f"한 줄 기도: {day.get('one_line_prayer', '')}")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def export_lecture_illustration_pdf(artifact: dict[str, Any]) -> bytes:
    p = artifact.get("payload") or {}
    body = ""
    for it in p.get("items") or []:
        body += (
            f'<div class="card"><h3>{it.get("no")}. [{html_escape(str(it.get("category", "")))}] {html_escape(str(it.get("target_block_title", "")))}</h3>'
            f'<p><strong>도입 훅:</strong> {html_escape(str(it.get("opening_hook", "")))}</p>'
            f'<p>{html_escape(str(it.get("story", "")))}</p>'
            f'<div class="q"><strong>메시지 연결:</strong> {html_escape(str(it.get("bridge_to_message", "")))}</div></div>'
        )
    return _export_simple_a4_pdf(str(p.get("guide_title") or artifact.get("title")), "LEXIA · ILLUSTRATION KIT", str(p.get("format_label") or ""), body, "#7c4a2d", "illustration")


def export_lecture_illustration_docx(artifact: dict[str, Any]) -> bytes:
    import docx
    p = artifact.get("payload") or {}
    d = docx.Document()
    d.add_heading(str(p.get("guide_title") or artifact.get("title")), level=0)
    for it in p.get("items") or []:
        d.add_heading(f"{it.get('no')}. [{it.get('category')}] {it.get('target_block_title')}", level=1)
        d.add_paragraph(f"도입 훅: {it.get('opening_hook', '')}")
        d.add_paragraph(str(it.get("story") or ""))
        d.add_paragraph(f"메시지 연결: {it.get('bridge_to_message', '')}")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def export_lecture_qa_prep_pdf(artifact: dict[str, Any]) -> bytes:
    p = artifact.get("payload") or {}
    body = ""
    for it in p.get("items") or []:
        body += (
            f'<div class="card"><h3>Q{it.get("no")}. [{html_escape(str(it.get("difficulty", "")))} · {html_escape(str(it.get("category", "")))}] {html_escape(str(it.get("question", "")))}</h3>'
            f'<p><strong>30초 핵심 답변:</strong> {html_escape(str(it.get("short_answer_30s", "")))}</p>'
            f'<div class="q"><strong>심화 답변:</strong> {html_escape(str(it.get("deep_answer", "")))}</div></div>'
        )
    return _export_simple_a4_pdf(str(p.get("guide_title") or artifact.get("title")), "LEXIA · Q&A PREP BRIEF", str(p.get("format_label") or ""), body, "#163b5c", "qa_prep")


def export_lecture_qa_prep_docx(artifact: dict[str, Any]) -> bytes:
    import docx
    p = artifact.get("payload") or {}
    d = docx.Document()
    d.add_heading(str(p.get("guide_title") or artifact.get("title")), level=0)
    for it in p.get("items") or []:
        d.add_heading(f"Q{it.get('no')}. [{it.get('difficulty')}] {it.get('question')}", level=1)
        d.add_paragraph(f"30초 답변: {it.get('short_answer_30s', '')}")
        d.add_paragraph(f"심화 답변: {it.get('deep_answer', '')}")
        d.add_paragraph(f"근거: {it.get('doc_title', '')} p.{it.get('page_start', 1)}")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def export_lecture_glossary_pdf(artifact: dict[str, Any]) -> bytes:
    p = artifact.get("payload") or {}
    hc = "".join(f"<li>{html_escape(str(x))}</li>" for x in p.get("historical_context") or [])
    body = f'<div class="card"><h3>시대 · 문맥 배경</h3><ul>{hc}</ul></div>' if hc else ""
    for t in p.get("terms") or []:
        body += (
            f'<div class="card"><h3>{t.get("no")}. {html_escape(str(t.get("term", "")))} ({html_escape(str(t.get("category", "")))})</h3>'
            f'<p>{html_escape(str(t.get("plain_meaning", "")))}</p>'
            f'<p>{html_escape(str(t.get("in_this_lecture", "")))}</p>'
            f'<div class="q"><strong>오해 주의:</strong> {html_escape(str(t.get("common_pitfall", "")))}</div></div>'
        )
    return _export_simple_a4_pdf(str(p.get("guide_title") or artifact.get("title")), "LEXIA · CONTEXT & GLOSSARY", str(p.get("format_label") or ""), body, "#4b3869", "glossary")


def export_lecture_glossary_docx(artifact: dict[str, Any]) -> bytes:
    import docx
    p = artifact.get("payload") or {}
    d = docx.Document()
    d.add_heading(str(p.get("guide_title") or artifact.get("title")), level=0)
    d.add_heading("시대 · 문맥 배경", level=1)
    for hc in p.get("historical_context") or []:
        d.add_paragraph(f"• {hc}")
    d.add_heading("핵심 용어 해설", level=1)
    for t in p.get("terms") or []:
        d.add_heading(f"{t.get('no')}. {t.get('term')} ({t.get('category')})", level=2)
        d.add_paragraph(str(t.get("plain_meaning") or ""))
        d.add_paragraph(f"강의 적용: {t.get('in_this_lecture', '')}")
        d.add_paragraph(f"오해 주의: {t.get('common_pitfall', '')}")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def export_lecture_liturgy_pdf(artifact: dict[str, Any]) -> bytes:
    p = artifact.get("payload") or {}
    rows = "".join(
        f'<tr><td>{o.get("order")}</td><td><strong>{html_escape(str(o.get("item", "")))}</strong></td><td>{o.get("minutes")}분</td><td>{html_escape(str(o.get("note", "")))}</td></tr>'
        for o in p.get("order_of_service") or []
    )
    hymns = "".join(
        f'<li><strong>{html_escape(str(h.get("slot", "")))}</strong>: {html_escape(str(h.get("title", "")))} ({html_escape(str(h.get("style", "")))}) — {html_escape(str(h.get("reason", "")))}</li>'
        for h in p.get("hymns") or []
    )
    body = (
        f'<table><thead><tr><th>순서</th><th>항목</th><th>시간</th><th>비고</th></tr></thead><tbody>{rows}</tbody></table>'
        f'<div class="card" style="margin-top:12px;"><h3>찬양 선곡</h3><ul>{hymns}</ul></div>'
        f'<div class="card"><h3>대표기도 초안</h3><p>{html_escape(str(p.get("opening_prayer", "")))}</p></div>'
        f'<div class="card"><h3>파송 축복 권면</h3><p>{html_escape(str(p.get("benediction_call", "")))}</p></div>'
    )
    return _export_simple_a4_pdf(str(p.get("guide_title") or artifact.get("title")), "LEXIA · WORSHIP ORDER", f"본문: {p.get('theme_verse', '')}", body, "#6b2737", "liturgy")


def export_lecture_liturgy_docx(artifact: dict[str, Any]) -> bytes:
    import docx
    p = artifact.get("payload") or {}
    d = docx.Document()
    d.add_heading(str(p.get("guide_title") or artifact.get("title")), level=0)
    d.add_paragraph(f"본문: {p.get('theme_verse', '')} · {p.get('worship_arc', '')}")
    d.add_heading("진행 순서", level=1)
    for o in p.get("order_of_service") or []:
        d.add_paragraph(f"{o.get('order')}. {o.get('item')} ({o.get('minutes')}분) — {o.get('note')}")
    d.add_heading("찬양 선곡", level=1)
    for h in p.get("hymns") or []:
        d.add_paragraph(f"• {h.get('slot')}: {h.get('title')} ({h.get('style')}) — {h.get('reason')}")
    d.add_heading("대표기도 초안", level=1)
    d.add_paragraph(str(p.get("opening_prayer") or ""))
    d.add_heading("파송 권면", level=1)
    d.add_paragraph(str(p.get("benediction_call") or ""))
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()
