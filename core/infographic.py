from __future__ import annotations

import base64
import hashlib
import html
import io
import json
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

_SAFE_DATA_URI_RE = re.compile(r"^data:image/(?:png|jpeg|jpg|webp);base64,[A-Za-z0-9+/=]+$")


def _safe_data_uri(uri: str) -> str:
    clean = (uri or "").strip()
    return clean if _SAFE_DATA_URI_RE.match(clean) else ""

import httpx
import pymupdf
from PIL import Image, ImageDraw, ImageFont

from core.lecture_store import get_lecture_exports_dir, strip_private_blocks
from core.std_publisher import _find_headless_browser
from server.cli_providers import load_ai_config

INFOGRAPHIC_TEMPLATES: list[dict[str, str]] = [
    {"id": "flow", "label": "개념 흐름도", "desc": "저자의 논지가 1→2→3→4단계로 이어지는 시각적 흐름"},
    {"id": "cards", "label": "핵심 4단 카드", "desc": "핵심 원리·원문·깨달음·실천을 4개의 깔끔한 카드로 압축"},
    {"id": "matrix", "label": "비교·전환 매트릭스", "desc": "흔한 오해 vs 저자의 진리, 지식 vs 실천을 대비하는 구조"},
    {"id": "mindmap", "label": "중심 방사형 맵", "desc": "중앙 핵심 명제에서 4가지 기둥이 뻗어나가는 마인드맵"},
    {"id": "poster", "label": "1장 요약 포스터", "desc": "카톡방 공유·교육관 게시용 출판급 A4 요약 포스터"},
    {"id": "tracker", "label": "7일 생활숙제 카드", "desc": "수강생이 냉장고/성경책에 끼워 실천을 체크하는 미션 카드"},
]

PALETTES: dict[str, dict[str, str]] = {
    "navy": {"primary": "#0F4C81", "dark": "#0B2948", "soft": "#EEF5FC", "accent": "#D97706", "border": "#CBD5E1"},
    "forest": {"primary": "#166534", "dark": "#0F3D21", "soft": "#ECFDF5", "accent": "#B45309", "border": "#BBF7D0"},
    "burgundy": {"primary": "#881337", "dark": "#4C0519", "soft": "#FFF1F2", "accent": "#B45309", "border": "#FECDD3"},
    "amber": {"primary": "#92400E", "dark": "#451A03", "soft": "#FFFBEB", "accent": "#0F4C81", "border": "#FDE68A"},
}


def _esc(val: Any) -> str:
    return html.escape(str(val or ""), quote=True)


def _normalize_infographic_data(plan: dict[str, Any], template_override: str | None = None) -> dict[str, Any]:
    ig = dict(plan.get("infographic") or {})
    tmpl = (template_override or ig.get("template") or "academy_quadrant").strip().lower()
    if tmpl not in ("academy_quadrant", "sanctuary_card", "flow", "cards", "matrix", "mindmap", "poster", "tracker"):
        tmpl = "academy_quadrant"
    ig["template"] = tmpl
    ig["headline"] = str(ig.get("headline") or plan.get("title") or "강의 핵심 정리")
    ig["subhead"] = str(ig.get("subhead") or plan.get("subtitle") or "")
    ig["key_verse"] = str(ig.get("key_verse") or (plan.get("homework") or {}).get("memory_verse") or "")
    ig["author_core"] = str(
        ig.get("author_core")
        or ((plan.get("core_summary_3lines") or [""])[0])
        or plan.get("author_intent_note", "")[:140]
    )
    nodes = [n for n in (ig.get("nodes") or []) if isinstance(n, dict) and (n.get("title") or n.get("body"))]
    if not nodes:
        safe_blocks = strip_private_blocks(plan.get("blocks") or [])
        if safe_blocks:
            for idx, b in enumerate(safe_blocks[:4], start=1):
                cites = b.get("citations") or []
                badge = f"p.{cites[0]['page']}" if cites else f"{b.get('minutes', 0)}분"
                nodes.append(
                    {
                        "step": f"0{idx}",
                        "title": b.get("title") or f"핵심 {idx}",
                        "body": (b.get("body") or b.get("quote") or "")[:120],
                        "badge": badge,
                    }
                )
        else:
            for idx, seg in enumerate((plan.get("segments") or [])[:4], start=1):
                evs = seg.get("book_evidence") or []
                badge = f"p.{evs[0]['page']}" if evs else f"{seg.get('minutes', 10)}분"
                nodes.append(
                    {
                        "step": f"0{idx}",
                        "title": seg.get("title") or f"핵심 {idx}",
                        "body": seg.get("insight_aha") or seg.get("teaching_script", "")[:110],
                        "badge": badge,
                    }
                )
    ig["nodes"] = nodes[:6]
    ig["takeaways"] = [str(x) for x in (ig.get("takeaways") or plan.get("core_summary_3lines") or []) if str(x).strip()][:4]
    ig["weekly_action"] = [
        str(x) for x in (ig.get("weekly_action") or (plan.get("homework") or {}).get("daily_missions") or []) if str(x).strip()
    ][:5]
    return ig


def render_infographic_html(
    plan: dict[str, Any],
    template_id: str | None = None,
    palette_id: str = "navy",
    illustration_data_uri: str = "",
) -> str:
    """Render publication-grade Korean visual infographic HTML/SVG (0 won, 100% crisp typography)."""
    ig = _normalize_infographic_data(plan, template_id)
    pal = PALETTES.get(palette_id, PALETTES["navy"])
    tmpl = ig["template"]
    nodes = ig["nodes"]
    safe_illust = _safe_data_uri(illustration_data_uri)
    if safe_illust:
        hero_bg = f"linear-gradient(135deg, {pal['dark']}e6 0%, {pal['primary']}d9 100%), url('{safe_illust}') center/cover no-repeat"
        hero_css = (
            f"background: {hero_bg};\n"
            "    color: #FFFFFF;\n"
            "    padding: 32px 36px 26px;"
        )
        hero_chip_css = (
            "background: rgba(255,255,255,0.18);\n"
            "    border: 1px solid rgba(255,255,255,0.28);\n"
            "    color: #FFFFFF;"
        )
        hero_top_color = "rgba(255,255,255,0.92)"
        hero_sub_color = "rgba(255,255,255,0.9)"
    else:
        hero_css = (
            "background: #FFFFFF;\n"
            "    color: #0F172A;\n"
            f"    border-top: 4px solid {pal['primary']};\n"
            "    border-bottom: 1px solid #CBD5E1;\n"
            "    padding: 30px 36px 24px;"
        )
        hero_chip_css = (
            f"background: {pal['soft']};\n"
            f"    border: 1px solid {pal['border']};\n"
            f"    color: {pal['primary']};"
        )
        hero_top_color = "#64748B"
        hero_sub_color = "#475569"

    if tmpl == "sanctuary_card":
        tiles = "".join(
            f'<div class="tile" style="background:#1B1F27;border:1px solid #2E3440;border-top:2px solid #C8A464;padding:18px;border-radius:6px;">'
            f'<div style="font-size:11px;color:#C8A464;font-weight:700;letter-spacing:0.06em;">{_esc(n.get("step",""))} · {_esc(n.get("badge",""))}</div>'
            f'<div style="font-weight:700;font-size:16px;color:#F4F3EE;margin:6px 0;">{_esc(n.get("title",""))}</div>'
            f'<div style="font-size:13px;color:#CFCBC0;line-height:1.6;">{_esc(n.get("body",""))}</div></div>'
            for n in nodes[:4]
        )
        sanc_head_style = (
            f"background:linear-gradient(135deg,rgba(18,20,25,0.88),rgba(27,31,39,0.78)),url('{safe_illust}') center/cover no-repeat;padding:24px;border-radius:10px;border:1px solid #2E3440;margin-bottom:20px;"
            if safe_illust
            else "margin-bottom:18px;"
        )
        return f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8" /><style>
  @page {{ size: A4; margin: 12mm; }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; padding:32px; background:#121419; color:#F4F3EE; font-family:'Pretendard','Malgun Gothic',sans-serif; line-height:1.65; word-break:keep-all; }}
  .tile {{ break-inside: avoid; page-break-inside: avoid; }}
  h1 {{ break-after: avoid; }} p, div {{ orphans: 3; widows: 3; }}
</style></head>
<body>
  <div style="max-width:860px;margin:0 auto;">
    <div style="{sanc_head_style}">
      <div style="color:#C8A464;font-size:12px;font-weight:700;letter-spacing:0.12em;">LEXIA SUMMARY CARD · {_esc(plan.get('doc_title',''))}</div>
      <h1 style="font-size:26px;margin:8px 0 6px;">{_esc(ig['headline'])}</h1>
      <div style="width:54px;height:2px;background:#C8A464;margin:12px 0 0;"></div>
    </div>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-bottom:20px;">{tiles}</div>
    {f'<div class="tile" style="padding:14px 18px;background:#1B1F27;border:1px solid #2E3440;border-radius:6px;font-size:13.5px;color:#EAE8E0;">{_esc(ig["key_verse"])}</div>' if ig.get('key_verse') else ''}
  </div></body></html>"""

    if tmpl == "academy_quadrant":
        tiles = "".join(
            f'<div class="tile" style="background:#F8FAFC;border:1px solid #CBD5E1;border-radius:6px;padding:18px;">'
            f'<span style="display:inline-block;background:#1E3A5F;color:#fff;font-size:11px;padding:2px 8px;border-radius:4px;font-weight:700;">{_esc(n.get("step",""))}</span>'
            f' <span style="font-size:11px;color:#64748B;">{_esc(n.get("badge",""))}</span>'
            f'<div style="font-weight:700;font-size:15.5px;color:#1E3A5F;margin:8px 0 5px;">{_esc(n.get("title",""))}</div>'
            f'<div style="font-size:13px;color:#334155;line-height:1.6;">{_esc(n.get("body",""))}</div></div>'
            for n in nodes[:4]
        )
        acad_banner_style = (
            f"background:linear-gradient(135deg,rgba(30,58,95,0.90),rgba(15,23,42,0.78)),url('{safe_illust}') center/cover no-repeat;color:#fff;padding:22px 24px;border-radius:8px;margin-bottom:20px;"
            if safe_illust
            else "background:#1E3A5F;color:#fff;padding:18px 22px;border-radius:8px;margin-bottom:20px;"
        )
        return f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8" /><style>
  @page {{ size: A4; margin: 12mm; }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; padding:32px; background:#FFFFFF; color:#111827; font-family:'Pretendard','Malgun Gothic',sans-serif; line-height:1.65; word-break:keep-all; }}
  .tile {{ break-inside: avoid; page-break-inside: avoid; }}
  h1 {{ break-after: avoid; }} p, div {{ orphans: 3; widows: 3; }}
</style></head>
<body>
  <div style="max-width:860px;margin:0 auto;">
    <div style="{acad_banner_style}">
      <div style="font-size:11.5px;opacity:0.88;">LEXIA · 1장 핵심 요약 · {_esc(plan.get('doc_title',''))}</div>
      <h1 style="margin:4px 0 0;font-size:24px;">{_esc(ig['headline'])}</h1>
    </div>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-bottom:18px;">{tiles}</div>
    {f'<div class="tile" style="background:#F8FAFC;border:1px solid #CBD5E1;border-left:3px solid #1E3A5F;border-radius:4px;padding:14px 18px;font-size:13px;color:#1E293B;"><strong>핵심 구절</strong> — {_esc(ig["key_verse"])}</div>' if ig.get('key_verse') else ''}
  </div></body></html>"""

    # Body layout varies genuinely by selected template
    if tmpl == "flow":
        node_html = []
        for idx, n in enumerate(nodes):
            arrow = (
                f'<div class="flow-arrow"><svg width="28" height="24" viewBox="0 0 28 24">'
                f'<path d="M14 2 V18 M7 12 L14 20 L21 12" stroke="{pal["primary"]}" stroke-width="2.6" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg></div>'
                if idx < len(nodes) - 1
                else ""
            )
            node_html.append(
                f"""
                <div class="flow-card">
                  <div class="step-pill">{_esc(n.get('step') or f'0{idx+1}')}</div>
                  <div class="flow-body">
                    <div class="node-head">
                      <h3>{_esc(n.get('title'))}</h3>
                      <span class="badge">{_esc(n.get('badge') or '핵심')}</span>
                    </div>
                    <p>{_esc(n.get('body'))}</p>
                  </div>
                </div>
                {arrow}
                """
            )
        main_section = f'<div class="flow-stack">{"".join(node_html)}</div>'

    elif tmpl == "mindmap":
        # Crisp inline SVG hub-and-spoke mindmap + 4 clear surrounding cards
        c_cards = []
        for idx, n in enumerate(nodes[:4]):
            c_cards.append(
                f"""
                <div class="mm-node">
                  <div class="node-head">
                    <span class="step-mini">{_esc(n.get('step') or f'0{idx+1}')}</span>
                    <span class="badge">{_esc(n.get('badge') or '기둥')}</span>
                  </div>
                  <h3>{_esc(n.get('title'))}</h3>
                  <p>{_esc(n.get('body'))}</p>
                </div>
                """
            )
        main_section = f"""
        <div class="mm-wrap">
          <div class="mm-hub">
            <div class="mm-hub-label">저자 핵심 명제</div>
            <div class="mm-hub-text">{_esc(ig['author_core'])}</div>
          </div>
          <svg class="mm-lines" viewBox="0 0 800 54" preserveAspectRatio="none">
            <path d="M400 0 V24 M120 24 H680 M120 24 V54 M306 24 V54 M494 24 V54 M680 24 V54"
                  stroke="{pal['primary']}" stroke-width="2.4" fill="none" stroke-linecap="round"/>
          </svg>
          <div class="mm-grid">{"".join(c_cards)}</div>
        </div>
        """

    elif tmpl == "matrix":
        rows_html = []
        qa_list = (plan.get("anticipated_qa") or [])[:3]
        for idx, n in enumerate(nodes[:4]):
            left_txt = qa_list[idx]["question"] if idx < len(qa_list) else f"기존 관점 · 놓치기 쉬운 지점 #{idx+1}"
            rows_html.append(
                f"""
                <tr>
                  <td class="m-step">{_esc(n.get('step') or f'0{idx+1}')}</td>
                  <td class="m-old">{_esc(left_txt)}</td>
                  <td class="m-new"><strong>{_esc(n.get('title'))}</strong><br/>{_esc(n.get('body'))}</td>
                </tr>
                """
            )
        main_section = f"""
        <table class="matrix-tbl">
          <thead>
            <tr>
              <th style="width:68px;">구분</th>
              <th style="width:38%;">우리가 흔히 놓치는 질문·오해</th>
              <th>책이 제시하는 복음적 해답 · 전환점</th>
            </tr>
          </thead>
          <tbody>{"".join(rows_html)}</tbody>
        </table>
        """

    elif tmpl == "tracker":
        missions = ig["weekly_action"] or ["매일 핵심 원문 1회 묵상하기", "한 사람에게 격려 나누기"]
        days = ["월", "화", "수", "목", "금", "토", "주일"]
        day_cells = "".join(f'<div class="day-box"><div class="day-lbl">{d}</div><div class="day-chk"></div></div>' for d in days)
        m_items = "".join(
            f'<div class="mission-row"><span class="chk-sq"></span><span class="mission-txt">{_esc(m)}</span></div>'
            for m in missions
        )
        main_section = f"""
        <div class="tracker-box">
          <div class="tracker-title">이번 주 생활 숙제 · 7일 실천 체크표</div>
          <div class="day-strip">{day_cells}</div>
          <div class="mission-list">{m_items}</div>
          <div class="share-prompt">
            <strong>다음 모임 나눔 질문:</strong> {_esc((plan.get('homework') or {}).get('next_week_share_prompt') or '한 주간 실천하며 경험한 은혜를 나눠주세요.')}
          </div>
        </div>
        """

    elif tmpl == "poster":
        bullets = "".join(f'<li>{_esc(t)}</li>' for t in ig["takeaways"])
        cards_2 = "".join(
            f"""
            <div class="grid-card">
              <div class="node-head"><h3>{_esc(n.get('title'))}</h3><span class="badge">{_esc(n.get('badge') or '')}</span></div>
              <p>{_esc(n.get('body'))}</p>
            </div>
            """
            for n in nodes[:4]
        )
        main_section = f"""
        <div class="poster-summary">
          <div class="sec-kicker">오늘 꼭 기억할 3가지</div>
          <ul>{bullets}</ul>
        </div>
        <div class="cards-grid">{cards_2}</div>
        """

    else:  # cards
        cards_html = "".join(
            f"""
            <div class="grid-card">
              <div class="node-head">
                <span class="step-mini">{_esc(n.get('step') or f'0{idx+1}')}</span>
                <span class="badge">{_esc(n.get('badge') or '핵심')}</span>
              </div>
              <h3>{_esc(n.get('title'))}</h3>
              <p>{_esc(n.get('body'))}</p>
            </div>
            """
            for idx, n in enumerate(nodes[:6])
        )
        main_section = f'<div class="cards-grid">{cards_html}</div>'

    action_pills = "".join(f'<div class="act-item">☑ {_esc(a)}</div>' for a in ig["weekly_action"][:3])
    hl_len = len(ig["headline"])
    h1_fs = 28 if hl_len <= 24 else (23 if hl_len <= 42 else 19)

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8" />
<title>{_esc(ig['headline'])} — 인포그래픽</title>
<style>
  @page {{ size: A4 portrait; margin: 10mm; }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    font-family: "Pretendard", "Malgun Gothic", "Apple SD Gothic Neo", "Noto Sans KR", sans-serif;
    background: #FFFFFF;
    color: #0F172A;
    padding: 20px;
    line-height: 1.65;
    word-break: keep-all;
    overflow-wrap: anywhere;
    -webkit-print-color-adjust: exact;
    print-color-adjust: exact;
  }}
  p, li {{ orphans: 3; widows: 3; }}
  .flow-card, .grid-card, .mm-node, .tracker-box, .poster-summary {{
    break-inside: avoid;
    page-break-inside: avoid;
  }}
  .canvas {{
    max-width: 960px;
    margin: 0 auto;
    background: #FFFFFF;
    border-radius: 6px;
    overflow: hidden;
    border: 1px solid #CBD5E1;
  }}
  .hero {{
    {hero_css}
    position: relative;
  }}
  .hero-top {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    font-size: 12px;
    color: {hero_top_color};
    margin-bottom: 12px;
    letter-spacing: 0.03em;
  }}
  .hero-chip {{
    {hero_chip_css}
    padding: 3px 9px;
    border-radius: 4px;
    font-weight: 700;
  }}
  .hero h1 {{
    font-size: {h1_fs}px;
    line-height: 1.3;
    font-weight: 800;
    margin-bottom: 8px;
    word-break: keep-all;
    overflow-wrap: anywhere;
  }}
  .hero-sub {{
    font-size: 14px;
    color: {hero_sub_color};
    line-height: 1.5;
  }}
  .verse-bar {{
    background: {pal['soft']};
    border-bottom: 1px solid {pal['border']};
    padding: 14px 38px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    font-size: 13.5px;
    color: {pal['dark']};
  }}
  .verse-bar strong {{ color: {pal['primary']}; }}
  .body {{
    padding: 28px 38px 30px;
  }}
  .core-callout {{
    background: #F8FAFC;
    border: 1px solid #CBD5E1;
    border-left: 3px solid {pal['primary']};
    border-radius: 6px;
    padding: 14px 18px;
    margin-bottom: 22px;
    font-size: 14px;
    line-height: 1.65;
    color: #1E293B;
    word-break: keep-all;
  }}
  .core-callout .lbl {{
    font-size: 11px;
    font-weight: 800;
    color: {pal['primary']};
    text-transform: uppercase;
    margin-bottom: 4px;
  }}
  .flow-stack {{ display: flex; flex-direction: column; align-items: stretch; }}
  .flow-card {{
    display: flex;
    gap: 16px;
    align-items: flex-start;
    background: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 16px 20px;
  }}
  .flow-arrow {{ display: flex; justify-content: center; padding: 4px 0; }}
  .step-pill {{
    width: 38px;
    height: 38px;
    border-radius: 6px;
    background: {pal['primary']};
    color: #FFFFFF;
    display: flex;
    align-items: center;
    justify-content: center;
    font-weight: 800;
    font-size: 14px;
    flex-shrink: 0;
  }}
  .step-mini {{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    padding: 2px 8px;
    border-radius: 6px;
    background: {pal['primary']};
    color: #FFFFFF;
    font-size: 11px;
    font-weight: 800;
  }}
  .flow-body {{ flex: 1; }}
  .node-head {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    margin-bottom: 6px;
  }}
  .node-head h3, .grid-card h3, .mm-node h3 {{
    font-size: 15.5px;
    font-weight: 800;
    color: #0F172A;
    word-break: keep-all;
  }}
  .badge {{
    background: {pal['soft']};
    color: {pal['primary']};
    border: 1px solid {pal['border']};
    font-size: 11px;
    font-weight: 700;
    padding: 2px 8px;
    border-radius: 999px;
    white-space: nowrap;
  }}
  .flow-body p, .grid-card p, .mm-node p {{
    font-size: 13.5px;
    line-height: 1.6;
    color: #334155;
    word-break: keep-all;
  }}
  .cards-grid {{
    display: grid;
    grid-template-columns: repeat(2, 1fr);
    gap: 16px;
  }}
  .grid-card {{
    background: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-top: 3px solid {pal['primary']};
    border-radius: 6px;
    padding: 16px 18px;
  }}
  .grid-card h3 {{ margin: 8px 0 6px; }}
  .mm-wrap {{ text-align: center; }}
  .mm-hub {{
    display: inline-block;
    max-width: 680px;
    background: {pal['soft']};
    border: 1px solid {pal['primary']};
    border-radius: 6px;
    padding: 16px 24px;
  }}
  .mm-hub-label {{ font-size: 11px; font-weight: 800; color: {pal['primary']}; margin-bottom: 4px; }}
  .mm-hub-text {{ font-size: 15px; font-weight: 800; color: {pal['dark']}; line-height: 1.5; }}
  .mm-lines {{ width: 100%; height: 42px; display: block; }}
  .mm-grid {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 14px; text-align: left; }}
  .mm-node {{
    background: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 14px 16px;
  }}
  .mm-node h3 {{ margin: 6px 0; }}
  .matrix-tbl {{ width: 100%; border-collapse: collapse; font-size: 13.5px; }}
  .matrix-tbl th {{
    background: {pal['primary']};
    color: #FFFFFF;
    padding: 11px 14px;
    text-align: left;
    font-weight: 700;
  }}
  .matrix-tbl td {{
    border: 1px solid #CBD5E1;
    padding: 13px 14px;
    vertical-align: top;
    line-height: 1.55;
  }}
  .m-step {{ font-weight: 800; color: {pal['primary']}; text-align: center; background: {pal['soft']}; }}
  .m-old {{ color: #64748B; background: #F8FAFC; }}
  .m-new {{ color: #0F172A; }}
  .poster-summary {{
    background: {pal['soft']};
    border: 1px solid {pal['border']};
    border-radius: 6px;
    padding: 18px 22px;
    margin-bottom: 18px;
  }}
  .sec-kicker {{ font-size: 12px; font-weight: 800; color: {pal['primary']}; margin-bottom: 8px; }}
  .poster-summary ul {{ padding-left: 18px; line-height: 1.75; font-size: 14px; color: #1E293B; }}
  .tracker-box {{
    border: 1px solid #CBD5E1;
    border-top: 3px solid {pal['primary']};
    border-radius: 6px;
    padding: 20px 24px;
    background: #FFFFFF;
  }}
  .tracker-title {{ font-size: 16px; font-weight: 800; color: {pal['primary']}; margin-bottom: 14px; }}
  .day-strip {{ display: grid; grid-template-columns: repeat(7, 1fr); gap: 8px; margin-bottom: 18px; }}
  .day-box {{
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 8px;
    text-align: center;
    background: {pal['soft']};
  }}
  .day-lbl {{ font-size: 12px; font-weight: 800; color: {pal['dark']}; margin-bottom: 8px; }}
  .day-chk {{ width: 22px; height: 22px; border: 1px solid {pal['primary']}; border-radius: 4px; margin: 0 auto; background: #FFF; }}
  .mission-list {{ display: flex; flex-direction: column; gap: 10px; margin-bottom: 16px; }}
  .mission-row {{ display: flex; align-items: flex-start; gap: 10px; font-size: 14px; line-height: 1.55; }}
  .chk-sq {{ width: 16px; height: 16px; border: 1px solid {pal['primary']}; border-radius: 3px; margin-top: 3px; flex-shrink: 0; }}
  .share-prompt {{
    background: #F8FAFC;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 12px 14px;
    font-size: 13px;
    color: #334155;
  }}
  .footer-bar {{
    background: #F8FAFC;
    border-top: 1px solid #E2E8F0;
    padding: 18px 38px 22px;
  }}
  .footer-title {{ font-size: 12px; font-weight: 800; color: {pal['primary']}; margin-bottom: 8px; }}
  .act-grid {{ display: flex; flex-direction: column; gap: 6px; font-size: 13px; color: #1E293B; margin-bottom: 12px; }}
  .meta-line {{
    display: flex;
    justify-content: space-between;
    font-size: 11.5px;
    color: #64748B;
    border-top: 1px dashed #CBD5E1;
    padding-top: 10px;
    gap: 12px;
  }}
</style>
</head>
<body>
  <div class="canvas">
    <div class="hero">
      <div class="hero-top">
        <span class="hero-chip">강의 한눈에 정리 · 인포그래픽</span>
        <span>{_esc(plan.get('doc_title', ''))} (p.{plan.get('page_start', 1)}~{plan.get('page_end', 1)})</span>
      </div>
      <h1>{_esc(ig['headline'])}</h1>
      <div class="hero-sub">{_esc(ig['subhead'])}</div>
    </div>
    <div class="verse-bar">
      <div><strong>핵심 말씀:</strong> {_esc(ig['key_verse'] or '말씀과 기도로 한 주를 살아갑니다')}</div>
      <div><strong>원문 범위:</strong> {_esc(plan.get('doc_title', ''))} (p.{plan.get('page_start', 1)}~{plan.get('page_end', 1)})</div>
    </div>
    <div class="body">
      <div class="core-callout">
        <div class="lbl">저자의 핵심 의도</div>
        {_esc(ig['author_core'])}
      </div>
      {main_section}
    </div>
    <div class="footer-bar">
      <div class="footer-title">이번 주 삶으로 실천할 한 걸음</div>
      <div class="act-grid">{action_pills}</div>
      <div class="meta-line">
        <span>LEXIA · 강의 준비실</span>
        <span>원문 근거(p.{plan.get('page_start', 1)}~{plan.get('page_end', 1)}) 기반 제작</span>
      </div>
    </div>
  </div>
</body>
</html>
"""


def _fallback_pillow_png(plan: dict[str, Any], out_path: Path, template_id: str | None = None) -> Path:
    """Guaranteed local PNG fallback if neither Edge nor Chrome headless is installed."""
    ig = _normalize_infographic_data(plan, template_id)
    w, h = 1200, 1550
    img = Image.new("RGB", (w, h), (248, 250, 252))
    draw = ImageDraw.Draw(img)

    font_path = r"C:\Windows\Fonts\malgun.ttf"
    bold_path = r"C:\Windows\Fonts\malgunbd.ttf"
    try:
        f_title = ImageFont.truetype(bold_path, 38)
        f_sub = ImageFont.truetype(font_path, 22)
        f_h3 = ImageFont.truetype(bold_path, 25)
        f_body = ImageFont.truetype(font_path, 21)
    except Exception:
        f_title = f_sub = f_h3 = f_body = ImageFont.load_default()

    draw.rectangle([0, 0, w, 240], fill=(15, 76, 129))
    draw.text((60, 56), ig["headline"][:42], fill=(255, 255, 255), font=f_title)
    draw.text((60, 130), ig["subhead"][:62], fill=(219, 234, 254), font=f_sub)
    draw.text((60, 180), f"핵심 말씀: {ig['key_verse']}"[:64], fill=(254, 243, 199), font=f_sub)

    y = 280
    for idx, n in enumerate(ig["nodes"][:4], start=1):
        draw.rounded_rectangle([60, y, w - 60, y + 230], radius=18, fill=(255, 255, 255), outline=(203, 213, 225), width=2)
        draw.rounded_rectangle([84, y + 24, 150, y + 74], radius=10, fill=(15, 76, 129))
        draw.text((98, y + 34), f"0{idx}", fill=(255, 255, 255), font=f_h3)
        draw.text((170, y + 30), str(n.get("title", ""))[:36], fill=(15, 23, 42), font=f_h3)
        body = str(n.get("body", ""))
        draw.text((84, y + 98), body[:52], fill=(51, 65, 85), font=f_body)
        if len(body) > 52:
            draw.text((84, y + 136), body[52:104], fill=(51, 65, 85), font=f_body)
        y += 260

    draw.rectangle([60, h - 180, w - 60, h - 50], fill=(238, 245, 252), outline=(147, 197, 253), width=2)
    draw.text((84, h - 160), "한 주간 실천 미션:", fill=(15, 76, 129), font=f_h3)
    act = (ig["weekly_action"] or ["오늘 받은 은혜를 삶에서 실천하기"])[0]
    draw.text((84, h - 112), f"☑ {act[:54]}", fill=(15, 23, 42), font=f_body)

    img.save(str(out_path), format="PNG")
    return out_path


def export_infographic_png(
    plan: dict[str, Any],
    template_id: str | None = None,
    palette_id: str = "navy",
    illustration_data_uri: str = "",
) -> Path:
    """Render crisp high-DPI PNG infographic via Edge/Chrome headless (with Pillow fallback)."""
    out_dir = get_lecture_exports_dir() / "infographics"
    out_dir.mkdir(parents=True, exist_ok=True)
    html_str = render_infographic_html(plan, template_id, palette_id, illustration_data_uri)
    sig = hashlib.sha1(html_str.encode("utf-8")).hexdigest()[:8]
    out_path = out_dir / f"인포그래픽_{plan.get('id', 'plan')}_{template_id or 'auto'}_{sig}.png"
    if out_path.exists() and out_path.stat().st_size > 2000:
        return out_path

    browser = _find_headless_browser()
    if browser:
        with tempfile.TemporaryDirectory() as td:
            html_file = Path(td) / "infographic.html"
            html_file.write_text(html_str, encoding="utf-8")
            cmd = [
                browser,
                "--headless=new",
                "--disable-gpu",
                "--hide-scrollbars",
                "--force-device-scale-factor=2",
                "--window-size=1040,1480",
                f"--screenshot={out_path}",
                html_file.as_uri(),
            ]
            try:
                subprocess.run(cmd, check=True, timeout=35, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                if out_path.exists() and out_path.stat().st_size > 2000:
                    return out_path
            except Exception:
                pass

    return _fallback_pillow_png(plan, out_path, template_id)


def export_infographic_pdf(
    plan: dict[str, Any],
    template_id: str | None = None,
    palette_id: str = "navy",
    illustration_data_uri: str = "",
) -> Path:
    """Render publication-grade A4 PDF infographic poster via Edge/Chrome headless (with PyMuPDF fallback)."""
    out_dir = get_lecture_exports_dir() / "infographics"
    out_dir.mkdir(parents=True, exist_ok=True)
    html_str = render_infographic_html(plan, template_id, palette_id, illustration_data_uri)
    sig = hashlib.sha1(html_str.encode("utf-8")).hexdigest()[:8]
    out_path = out_dir / f"인포그래픽_{plan.get('id', 'plan')}_{template_id or 'auto'}_{sig}.pdf"
    if out_path.exists() and out_path.stat().st_size > 2000:
        return out_path

    browser = _find_headless_browser()
    if browser:
        with tempfile.TemporaryDirectory() as td:
            html_file = Path(td) / "infographic.html"
            html_file.write_text(html_str, encoding="utf-8")
            cmd = [
                browser,
                "--headless=new",
                "--disable-gpu",
                "--no-pdf-header-footer",
                f"--print-to-pdf={out_path}",
                html_file.as_uri(),
            ]
            try:
                subprocess.run(cmd, check=True, timeout=35, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                if out_path.exists() and out_path.stat().st_size > 2000:
                    return out_path
            except Exception:
                pass

    # Fallback: wrap PNG cleanly inside A4 PDF
    png_path = export_infographic_png(plan, template_id, palette_id, illustration_data_uri)
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_image(pymupdf.Rect(18, 18, 577, 824), filename=str(png_path), keep_proportion=True)
    doc.save(str(out_path))
    doc.close()
    return out_path


async def generate_optional_illustration(db: Any, topic: str) -> tuple[str, str]:
    """Optional hybrid AI illustration enhancer (only runs when user requests AND OpenAI/Gemini API key is set).
    Generates text-free warm editorial artwork to sit behind crisp local Korean typography.
    Returns (data_uri, status_message).
    """
    cfg = load_ai_config(db)
    prompt = (
        f"Minimalist warm editorial watercolor and soft geometric abstract background illustration for a Korean church lecture about: {topic}. "
        "Soft sunlight, calm navy and gold tones, peaceful atmosphere, NO text, NO letters, NO words, NO numbers."
    )

    errors: list[str] = []
    openai_key = cfg.get_api_key("openai")
    if openai_key:
        try:
            async with httpx.AsyncClient(timeout=45.0) as client:
                resp = await client.post(
                    "https://api.openai.com/v1/images/generations",
                    headers={"Authorization": f"Bearer {openai_key}", "Content-Type": "application/json"},
                    json={"model": "gpt-image-1", "prompt": prompt, "size": "1536x1024", "quality": "low"},
                )
                if resp.status_code == 200:
                    data = resp.json().get("data") or []
                    b64 = data[0].get("b64_json") if data else ""
                    if b64:
                        return f"data:image/png;base64,{b64}", "OpenAI 일러스트 배경을 합성했습니다."
                    errors.append("OpenAI 응답에 이미지 데이터가 비어 있습니다.")
                else:
                    errors.append(f"OpenAI 이미지 생성 오류 (HTTP {resp.status_code})")
        except Exception as exc:
            errors.append(f"OpenAI 요청 실패: {exc}")

    gemini_key = cfg.get_api_key("gemini_api")
    if gemini_key:
        try:
            url = "https://generativelanguage.googleapis.com/v1beta/models/imagen-3.0-generate-002:predict"
            async with httpx.AsyncClient(timeout=45.0) as client:
                resp = await client.post(
                    url,
                    headers={"x-goog-api-key": gemini_key, "Content-Type": "application/json"},
                    json={"instances": [{"prompt": prompt}], "parameters": {"sampleCount": 1, "aspectRatio": "16:9"}},
                )
                if resp.status_code == 200:
                    preds = resp.json().get("predictions") or []
                    b64 = preds[0].get("bytesBase64Encoded") if preds else ""
                    if b64:
                        return f"data:image/png;base64,{b64}", "Gemini Imagen 일러스트 배경을 합성했습니다."
                    errors.append("Gemini 응답에 이미지 데이터가 비어 있습니다.")
                else:
                    errors.append(f"Gemini Imagen 오류 (HTTP {resp.status_code})")
        except Exception as exc:
            errors.append(f"Gemini 요청 실패: {exc}")

    if errors:
        return "", f"이미지 API 호출에 실패해 기본 디자인으로 유지했습니다 ({'; '.join(errors)})."
    return "", "외부 이미지 API 키가 연결되어 있지 않아 기본 출판급 로컬 디자인으로 렌더링했습니다."
