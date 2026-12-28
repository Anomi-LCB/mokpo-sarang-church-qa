"""LEXIA AI One-Click Studio v13.0 — Phase 1.

Provides:
- Unified NotebookLM-style customization presets for all 9 studio artifacts
- Document-grounded suggested focus topic extraction & live AI engine status
- 2-Stage Grounded AI enhancement (`run_ai_json_task`) with strict citation clamping:
  * Briefing A / B / C (Executive Decision / Community Story / Action Checklist)
  * Progressive 4-Stage FAQ (도입 → 실무 → 예외 → 후속)
  * News-Card 3D Flip Quiz Cards + standalone interactive 3D-flip HTML export
"""
from __future__ import annotations

import html
import json
import re
import time
from typing import Any

from core.database import Database, now_iso
from core.llm import run_ai_json_task

STUDIO_CUSTOMIZE_PRESETS: dict[str, dict[str, Any]] = {
    "briefing": {
        "formats": [
            {
                "id": "abc_all",
                "label": "A · B · C 3안 모두 생성",
                "desc": "임원 의사결정(A)·전체 구성원 공유(B)·실무 실행 체크(C) 3가지 맞춤 브리핑을 동시에 준비합니다.",
                "badge": "추천",
            },
            {
                "id": "executive",
                "label": "임원 · 의사결정 집중",
                "desc": "핵심 결론·정족수·기한·리스크만 압축해 어떤 회의에서도 즉시 보고할 수 있게 구성합니다.",
            },
            {
                "id": "persuasive",
                "label": "모임 공유 · 스토리형",
                "desc": "배경과 취지부터 기대효과·행동 요청까지 처음 듣는 사람도 자연스럽게 이해하도록 풀어냅니다.",
            },
        ],
        "prompt_label": "이번 브리핑은 어떤 모임과 목적에 집중해야 하나요?",
        "prompt_placeholder": "예: 당회 정기회의 5분 보고용으로 핵심 변경 사항과 의결 요점을 중심으로 정리해줘.",
        "tones": ["정중한 공식체", "간결한 핵심체", "친근한 설명체"],
        "lengths": ["간결", "기본값", "상세"],
    },
    "faq": {
        "formats": [
            {
                "id": "progressive",
                "label": "4단계 추이 FAQ",
                "desc": "기본 개념 → 실무 절차 → 예외·쟁점 → 의결·후속 순으로 꼬리를 무는 단계별 질문과 답변.",
                "badge": "추천",
            },
            {
                "id": "practical",
                "label": "현장 실무 · 예외 집중",
                "desc": "담당자가 자주 헷갈리는 기한·자격·예외 규정과 실수 방지 포인트를 중심으로 문답을 구성합니다.",
            },
            {
                "id": "onboarding",
                "label": "입문자 · 구성원 안내",
                "desc": "어려운 법규·전문 용어를 일상 언어로 쉽게 풀어내어 처음 접하는 분도 바로 이해할 수 있습니다.",
            },
        ],
        "prompt_label": "어떤 대상의 궁금증과 상황을 중심으로 질문을 구성할까요?",
        "prompt_placeholder": "예: 신임 위원·직분자가 처음 업무를 맡았을 때 단계별로 궁금해할 질문과 정확한 답변.",
        "tones": ["정중한 공식체", "친근한 설명체", "간결한 핵심체"],
        "lengths": ["간결", "기본값", "상세"],
    },
    "study_guide": {
        "formats": [
            {
                "id": "flip_cards",
                "label": "3D 뉴스카드 퀴즈",
                "desc": "정면 질문 카드를 클릭하면 뒷면으로 부드럽게 회전하며 정답·해설·원문 쪽수가 나타납니다.",
                "badge": "HTML",
            },
            {
                "id": "flash_drill",
                "label": "수치 · 기한 암기 드릴",
                "desc": "연령·일수·정족수·주체 기관 등 정확히 기억해야 할 핵심 기준만 빠르게 점검합니다.",
            },
            {
                "id": "case_eval",
                "label": "실전 사례 적용 평가",
                "desc": "실제 현장 상황에 비추어 올바른 판단을 고를 수 있도록 응용 중심 문항을 만듭니다.",
            },
        ],
        "prompt_label": "어떤 주제나 난이도의 퀴즈 카드를 만들고 싶나요?",
        "prompt_placeholder": "예: 필수 자격 요건과 의결 절차를 헷갈리기 쉬운 함정 포인트 중심으로 6장 만들어줘.",
        "tones": ["친근한 설명체", "간결한 핵심체", "정중한 공식체"],
        "lengths": ["간결", "기본값", "상세"],
    },
    "timeline": {
        "formats": [
            {
                "id": "chronological",
                "label": "시간 · 기한 순 정리",
                "desc": "사건·절차·기한·연도를 시간 흐름에 따라 군더더기 없이 텍스트로 명쾌하게 정리합니다.",
                "badge": "추천",
            },
            {
                "id": "procedure",
                "label": "실무 결재 단계형",
                "desc": "발의→검토→심의→의결→시행 순의 업무 체크 흐름으로 정리합니다.",
            },
            {
                "id": "history",
                "label": "주요 연혁 · 변화형",
                "desc": "시점별 핵심 변화와 맥락을 중심으로 흐름을 한눈에 파악할 수 있게 정리합니다.",
            },
        ],
        "prompt_label": "어느 구간이나 절차의 시간 흐름에 집중할까요?",
        "prompt_placeholder": "예: 신청 마감부터 최종 의결·시행까지의 전체 기한과 담당 부서를 순서대로 정리해줘.",
        "tones": ["간결한 핵심체", "정중한 공식체", "친근한 설명체"],
        "lengths": ["간결", "기본값", "상세"],
    },
    "matrix": {
        "formats": [
            {
                "id": "auto_compare",
                "label": "핵심 비교축 자동 발굴",
                "desc": "문서 안에서 비교할 가치가 큰 기준·제도·대상을 자동으로 찾아 깔끔한 표로 정리합니다.",
                "badge": "추천",
            },
            {
                "id": "cross_doc",
                "label": "문서 간 규정 대조",
                "desc": "상위·하위 문서 또는 서로 다른 자료의 공통점과 차이점을 나란히 대조합니다.",
            },
            {
                "id": "checklist",
                "label": "요건 · 자격 비교표",
                "desc": "대상별 자격, 기한, 제출 서류, 예외 조건을 한눈에 비교하는 실무 표를 만듭니다.",
            },
        ],
        "prompt_label": "어떤 항목들을 나란히 비교하고 싶나요?",
        "prompt_placeholder": "예: 직분별 선출 자격, 임기, 의결 정족수를 한 표로 비교해줘.",
        "tones": ["간결한 핵심체", "정중한 공식체", "친근한 설명체"],
        "lengths": ["간결", "기본값", "상세"],
    },
    "audio_overview": {
        "formats": [
            {
                "id": "deep_dive",
                "label": "심층 분석",
                "desc": "두 호스트가 생동감 있게 주고받는 대화 형식으로 주제를 깊이 분석하고 여러 근거를 연결합니다.",
                "badge": "추천",
            },
            {
                "id": "summary",
                "label": "핵심 요약",
                "desc": "소스의 핵심 아이디어가 무엇인지 빠르게 파악할 수 있도록 간결하게 요약 대담합니다.",
            },
            {
                "id": "immersive",
                "label": "토론 · 쟁점 풀이",
                "desc": "자주 오해하는 지점과 핵심 예외를 질의응답처럼 흥미롭게 파고드는 대담 형식입니다.",
            },
        ],
        "prompt_label": "호스트가 이 에피소드의 어떤 부분에 집중해야 하나요?",
        "prompt_placeholder": "예: 운영 원리와 의결 구조를 처음 듣는 사람도 이해하기 쉽게 비유를 들어 대화해줘.",
        "tones": ["친근한 설명체", "정중한 공식체", "간결한 핵심체"],
        "lengths": ["간결", "기본값", "상세"],
    },
    "mindmap": {
        "formats": [
            {
                "id": "drilldown",
                "label": "계층 분개 탐색형",
                "desc": "클릭할 때마다 대주제→중주제→세부 조항이 단계적으로 펼쳐져 전체 구조를 이해합니다.",
                "badge": "추천",
            },
            {
                "id": "concept",
                "label": "핵심 개념 연결형",
                "desc": "원리·기준·절차·예외의 관계 중심으로 개념도를 압축 구성합니다.",
            },
            {
                "id": "action_tree",
                "label": "실무 실행 트리",
                "desc": "누가·언제·무엇을 확인해야 하는지 실행 관점으로 분개합니다.",
            },
        ],
        "prompt_label": "어떤 관점으로 문서 전체 구조를 펼쳐볼까요?",
        "prompt_placeholder": "예: 큰 주제별로 핵심 기준과 관련 서식까지 클릭해서 따라가며 이해하고 싶어.",
        "tones": ["간결한 핵심체", "친근한 설명체", "정중한 공식체"],
        "lengths": ["간결", "기본값", "상세"],
    },
    "visual_deck": {
        "formats": [
            {
                "id": "keynote_ivory",
                "label": "에디토리얼 아이보리",
                "desc": "Monocle · Apple 감성의 따뜻한 종이 여백과 정갈한 남색 포인트.",
                "badge": "추천",
            },
            {
                "id": "executive_navy",
                "label": "컨설팅 네이비",
                "desc": "McKinsey · Economist 스타일의 명쾌한 권위와 결재 보고 톤.",
                "badge": "PPTX",
            },
            {
                "id": "dark_keynote",
                "label": "프리젠테이션 다크",
                "desc": "Apple · Samsung 대형 강단용 옵시디언 고대비 발표 톤.",
            },
            {
                "id": "kinfolk_sage",
                "label": "킨포크 세이지",
                "desc": "리넨 톤과 깊은 포레스트·테라코타의 고요한 매거진 절제미.",
            },
            {
                "id": "swiss_vermilion",
                "label": "스위스 모던",
                "desc": "Pentagram · NYT 스타일의 갤러리 화이트와 버밀리온 포인트.",
            },
            {
                "id": "sanctuary_parchment",
                "label": "클래식 양피지",
                "desc": "신학 모노그래프·강해 설교에 어울리는 버건디와 앤티크 골드.",
            },
        ],
        "prompt_label": "발표 목적과 청중에 맞춰 강조할 핵심 메시지를 적어주세요.",
        "prompt_placeholder": "예: 10분 임원 발표용으로 결론형 제목과 근거 비중·비교표 중심으로 구성해줘.",
        "tones": ["정중한 공식체", "간결한 핵심체", "친근한 설명체"],
        "lengths": ["간결", "기본값", "상세"],
    },
    "governance_brief": {
        "formats": [
            {
                "id": "presidential",
                "label": "국무회의형 핵심 보고",
                "desc": "1페이지 결재 요약(배경·핵심 의결안·기대효과·리스크 대안)과 쉬운 실무 언어로 정리합니다.",
                "badge": "최고 격식",
            },
            {
                "id": "decision_memo",
                "label": "찬반 · 대안 검토 보고",
                "desc": "복수 대안의 장단점·법규 정합성·권고안을 나란히 비교하는 의사결정 메모.",
            },
            {
                "id": "compliance",
                "label": "절차 · 규정 준수 점검",
                "desc": "정족수·기한·사전 공고·필요 서식 누락 여부를 철저히 점검하는 실무 보고서.",
            },
        ],
        "prompt_label": "이번 당회·제직회 보고에서 결재·합의할 핵심 안건은 무엇인가요?",
        "prompt_placeholder": "예: 어려운 법률 용어는 쉽게 풀고, 의결 필요 사항과 대안별 장단점을 명쾌하게 정리해줘.",
        "tones": ["정중한 공식체", "간결한 핵심체", "친근한 설명체"],
        "lengths": ["간결", "기본값", "상세"],
    },
}

DEFAULT_CUSTOMIZE_PRESET = STUDIO_CUSTOMIZE_PRESETS["briefing"]

_PHASE_TITLES = [
    "1단계 · 핵심 개념 · 도입",
    "2단계 · 실무 적용 · 절차",
    "3단계 · 예외 · 쟁점 · 주의",
    "4단계 · 의결 · 후속 조치",
]


def _extract_suggested_topics(db: Database, notebook_id: str, doc_ids: list[str] | None = None) -> list[str]:
    """Mine 4 concise, human-friendly focus topic suggestions directly from selected source chunks."""
    candidates: list[str] = []
    seen: set[str] = set()
    try:
        with db.connect() as conn:
            if doc_ids:
                ph = ",".join("?" for _ in doc_ids[:24])
                rows = conn.execute(
                    f"""
                    SELECT heading, section_path FROM chunks
                    WHERE notebook_id = ? AND doc_id IN ({ph}) AND LENGTH(TRIM(heading)) >= 3
                    ORDER BY page_start ASC LIMIT 40
                    """,
                    [notebook_id, *doc_ids[:24]],
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT heading, section_path FROM chunks
                    WHERE notebook_id = ? AND LENGTH(TRIM(heading)) >= 3
                    ORDER BY page_start ASC LIMIT 40
                    """,
                    (notebook_id,),
                ).fetchall()
        for r in rows:
            raw = str(r["heading"] or "").strip()
            raw = re.sub(r"^제\s*\d+\s*[편장절조](?:\s*의\s*\d+)?\s*", "", raw).strip()
            raw = re.sub(r"[()\[\]{}]", " ", raw)
            raw = re.sub(r"\s+", " ", raw).strip(" ·:-.,")
            if 3 <= len(raw) <= 18 and raw not in seen:
                # Skip noisy headings containing only numbers/punctuation
                if re.search(r"[가-힣]{2,}", raw):
                    seen.add(raw)
                    candidates.append(raw)
            if len(candidates) >= 4:
                break
    except Exception:
        pass
    if len(candidates) < 3:
        for fallback in ("핵심 운영 원리", "실무 절차와 기한", "자격 · 의결 기준", "주의사항 · 예외"):
            if fallback not in seen:
                candidates.append(fallback)
                seen.add(fallback)
            if len(candidates) >= 4:
                break
    return candidates[:4]


def get_studio_customize_meta(
    db: Database,
    notebook_id: str,
    artifact_type: str,
    doc_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Return NotebookLM-style customization metadata, source list, suggested chips, and live AI status."""
    from server.cli_providers import API_PROVIDER_BY_ID, detect_cli_providers, load_ai_config

    preset = STUDIO_CUSTOMIZE_PRESETS.get(artifact_type, DEFAULT_CUSTOMIZE_PRESET)
    docs = db.list_documents(notebook_id)
    allowed_set = set(doc_ids) if doc_ids else {d["id"] for d in docs}
    sources = [
        {
            "id": d["id"],
            "title": str(d.get("title") or d["id"]),
            "category": str(d.get("category") or "일반 자료"),
            "page_count": int(d.get("page_count") or 0),
            "selected": d["id"] in allowed_set,
        }
        for d in docs
    ]
    selected_ids = [s["id"] for s in sources if s["selected"]]
    suggested = _extract_suggested_topics(db, notebook_id, selected_ids or None)

    cfg = load_ai_config(db)
    configured = False
    provider_id = "offline"
    provider_label = "오프라인 정밀 엔진"
    model_label = "무료 로컬 추출"
    try:
        if cfg.connection_mode in ("api", "auto") and cfg.is_api_configured():
            meta = API_PROVIDER_BY_ID.get(cfg.api_provider, {})
            configured = True
            provider_id = cfg.api_provider
            provider_label = str(meta.get("name") or cfg.api_provider).split("(")[0].strip()
            model_label = cfg.effective_api_model()
        elif cfg.connection_mode in ("cli", "auto"):
            cli_list = detect_cli_providers()
            preferred = next((c for c in cli_list if c.id == cfg.cli_provider and c.available), None)
            any_avail = preferred or next((c for c in cli_list if c.available), None)
            if any_avail:
                configured = True
                provider_id = any_avail.id
                provider_label = any_avail.name
                model_label = cfg.cli_model or "기본 모델"
    except Exception:
        configured = False

    est_tokens = max(900, min(14000, len(selected_ids) * 1600 + 1200))
    usage_pct = min(88, max(8, int(est_tokens / 160)))

    return {
        "artifact_type": artifact_type,
        "formats": preset["formats"],
        "tones": preset["tones"],
        "lengths": preset["lengths"],
        "prompt_label": preset["prompt_label"],
        "prompt_placeholder": preset["prompt_placeholder"],
        "suggested_topics": suggested,
        "sources": sources,
        "ai_status": {
            "configured": configured,
            "provider_id": provider_id,
            "provider_label": provider_label,
            "model_label": model_label,
            "estimated_tokens": est_tokens,
            "usage_pct": usage_pct,
            "offline_fallback_ready": True,
        },
    }


def _safe_cite(citations: list[dict[str, Any]], idx_val: Any, fallback_idx: int = 0) -> dict[str, Any]:
    if not citations:
        return {"index": 1, "doc_id": "", "doc_title": "", "page_start": 1, "excerpt": ""}
    try:
        n = int(idx_val)
    except Exception:
        n = fallback_idx + 1
    if 1 <= n <= len(citations):
        return citations[n - 1]
    return citations[fallback_idx % len(citations)]


def _build_grounded_dossier(artifact: dict[str, Any], max_items: int = 12) -> str:
    lines: list[str] = []
    for c in (artifact.get("citations") or [])[:max_items]:
        idx = c.get("index", len(lines) + 1)
        head = c.get("heading") or c.get("section_path") or f"p.{c.get('page_start', 1)}"
        lines.append(
            f"[{idx}] {c.get('doc_title', '')} ({c.get('category', '')}, p.{c.get('page_start', 1)}, {head}): "
            f"{str(c.get('excerpt', '')).strip()}"
        )
    return "\n".join(lines)


def _persist_artifact_update(
    db: Database,
    artifact: dict[str, Any],
    payload: dict[str, Any],
    md_text: str,
    mode: str,
    extra_ms: float = 0.0,
) -> dict[str, Any]:
    gen_ms = round(float(artifact.get("generation_ms") or 0.0) + extra_ms, 1)
    ts = now_iso()
    with db.connect() as conn:
        conn.execute(
            """
            UPDATE studio_artifacts
            SET payload_json = ?, markdown_text = ?, mode = ?, generation_ms = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                json.dumps(payload, ensure_ascii=False),
                md_text,
                mode,
                gen_ms,
                ts,
                artifact["id"],
            ),
        )
    updated = dict(artifact)
    updated["payload"] = payload
    updated["markdown_text"] = md_text
    updated["mode"] = mode
    updated["generation_ms"] = gen_ms
    updated["updated_at"] = ts
    return updated


def _render_briefing_markdown(title: str, variants: list[dict[str, Any]]) -> str:
    lines = [f"# {title}", ""]
    for v in variants:
        lines.append(f"## {v['key']}안 — {v['label']} ({v.get('audience', '')})")
        lines.append(f"**{v.get('headline', '')}**")
        if v.get("opening"):
            lines.extend(["", str(v["opening"])])
        for sec in v.get("sections") or []:
            lines.append("")
            lines.append(f"### {sec.get('heading', '')}")
            for b in sec.get("bullets") or []:
                lines.append(f"- {b}")
        if v.get("closing_action"):
            lines.extend(["", f"> **마무리 · 실행 요청**: {v['closing_action']}"])
        lines.append("")
    return "\n".join(lines)


def _render_faq_markdown(title: str, stages: list[dict[str, Any]]) -> str:
    lines = [f"# {title}", ""]
    q_no = 1
    for st in stages:
        lines.append(f"## {st.get('title', '')}")
        if st.get("summary"):
            lines.append(f"*{st['summary']}*")
        lines.append("")
        for item in st.get("items") or []:
            lines.append(f"### Q{q_no}. {item.get('question', '')}")
            lines.append(str(item.get("answer", "")))
            if item.get("follow_up_hint"):
                lines.append(f"- 이어지는 질문: {item['follow_up_hint']}")
            lines.append(f"- 근거: **{item.get('doc_title', '')}** (p.{item.get('page_start', 1)})")
            lines.append("")
            q_no += 1
    return "\n".join(lines)


def _render_quiz_markdown(title: str, cards: list[dict[str, Any]]) -> str:
    lines = [f"# {title}", ""]
    for i, c in enumerate(cards, 1):
        lines.append(f"### 카드 {i:02d} [{c.get('category_tag', '핵심')}] {c.get('headline', '')}")
        lines.append(f"- **질문**: {c.get('question', '')}")
        if c.get("hint"):
            lines.append(f"- **힌트**: {c['hint']}")
        lines.append(f"- **정답**: {c.get('answer', '')}")
        lines.append(f"- **해설**: {c.get('explanation', '')} ({c.get('doc_title', '')} p.{c.get('page_start', 1)})")
        lines.append("")
    return "\n".join(lines)


async def enhance_studio_artifact_with_ai(
    db: Database,
    artifact: dict[str, Any],
    options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Stage-2 Grounded AI Synthesis: transforms Stage-1 verified evidence into publication-grade output.

    Never throws if AI is unavailable; gracefully retains Stage-1 deterministic grounded output.
    """
    opts = options or {}
    atype = str(artifact.get("artifact_type") or "")
    citations = artifact.get("citations") or []
    if not citations:
        return artifact

    t0 = time.perf_counter()
    format_id = str(opts.get("format_id") or "")
    tone = str(opts.get("tone") or "정중한 공식체")
    length = str(opts.get("length") or "기본값")
    focus_prompt = str(opts.get("focus_prompt") or artifact.get("topic") or "").strip()
    dossier = _build_grounded_dossier(artifact, max_items=12)

    if atype == "briefing":
        prompt = f"""당신은 대한민국 최고 수준의 기관·교회 브리핑 문서 편집장입니다.
아래 검증된 원문 발췌([1]~[{len(citations[:12])}])만을 근거로, 어떤 모임에서도 즉시 활용할 수 있는 서로 다른 셋팅의 **A안 · B안 · C안 브리핑**을 순수 JSON으로 작성하세요.
- 어조: {tone} / 분량: {length} / 요청 형식: {format_id or 'abc_all'}
- 집중 주제: {focus_prompt or artifact.get('title', '')}
- 절대 금지: 원문에 없는 숫자·날짜·조항·주장 창작 금지. 모든 cite_indices는 제공된 번호만 사용.

[검증 원문]
{dossier}

[출력 JSON 스키마]
{{
  "variants": [
    {{
      "key": "A",
      "label": "임원 · 의사결정 요약형",
      "setting_tag": "5분 보고 · 결론 우선",
      "audience": "당회 · 임원회의",
      "headline": "결론이 드러나는 한 문장 제목",
      "opening": "모임 도입 2문장",
      "sections": [{{"heading": "소제목", "bullets": ["핵심 요점1", "핵심 요점2"], "cite_indices": [1, 2]}}],
      "closing_action": "회의에서 확정할 요청 1문장",
      "one_liner": "한 줄 요약"
    }},
    {{ "key": "B", "label": "전체 구성원 · 공유 스토리형", "setting_tag": "10분 설명 · 쉬운 언어", "audience": "제직회 · 전체 모임", "headline": "...", "opening": "...", "sections": [...], "closing_action": "...", "one_liner": "..." }},
    {{ "key": "C", "label": "실무 · 체크리스트 실행형", "setting_tag": "즉시 실행 · 기한·책임", "audience": "실무 담당 · 위원회", "headline": "...", "opening": "...", "sections": [...], "closing_action": "...", "one_liner": "..." }}
  ]
}}"""
        obj, eng = await run_ai_json_task(db, prompt, timeout_sec=95)
        raw_vars = obj.get("variants") if isinstance(obj, dict) else None
        if isinstance(raw_vars, list) and len(raw_vars) >= 2:
            cleaned_vars: list[dict[str, Any]] = []
            for vi, rv in enumerate(raw_vars[:3]):
                if not isinstance(rv, dict):
                    continue
                key = str(rv.get("key") or ["A", "B", "C"][vi])[:2]
                secs = []
                for sec in (rv.get("sections") or [])[:4]:
                    if not isinstance(sec, dict):
                        continue
                    c_idxs = [
                        _safe_cite(citations, ci, vi)["index"]
                        for ci in (sec.get("cite_indices") or [1])[:4]
                    ]
                    cite_objs = [_safe_cite(citations, ci, vi) for ci in c_idxs]
                    secs.append(
                        {
                            "heading": str(sec.get("heading") or "핵심 내용")[:60],
                            "bullets": [str(b).strip()[:220] for b in (sec.get("bullets") or [])[:5] if str(b).strip()],
                            "citations": [
                                {"doc_id": c["doc_id"], "doc_title": c["doc_title"], "page_start": c["page_start"]}
                                for c in cite_objs
                            ],
                        }
                    )
                cleaned_vars.append(
                    {
                        "key": key,
                        "label": str(rv.get("label") or f"{key}안")[:40],
                        "setting_tag": str(rv.get("setting_tag") or "")[:40],
                        "audience": str(rv.get("audience") or "")[:40],
                        "headline": str(rv.get("headline") or artifact["title"])[:100],
                        "opening": str(rv.get("opening") or "")[:400],
                        "sections": secs,
                        "closing_action": str(rv.get("closing_action") or "")[:240],
                        "one_liner": str(rv.get("one_liner") or "")[:160],
                    }
                )
            if cleaned_vars:
                payload = dict(artifact.get("payload") or {})
                payload["variants"] = cleaned_vars
                payload["selected_format"] = format_id or "abc_all"
                payload["default_variant"] = "B" if format_id == "persuasive" else "A"
                payload["tone"] = tone
                payload["length"] = length
                md = _render_briefing_markdown(artifact["title"], cleaned_vars)
                ms = (time.perf_counter() - t0) * 1000
                return _persist_artifact_update(db, artifact, payload, md, f"ai:{eng}", ms)

    elif atype == "faq":
        faq_target = 6 if length == "간결" else (12 if length == "상세" else 8)
        faq_style_guide = (
            "현장 담당자가 놓치기 쉬운 기한·정족수·예외·제한 사항 중심으로 구성하고, 각 항목에 pitfall_note(주의 한 줄)를 포함하세요."
            if format_id == "practical"
            else (
                "입문자도 쉽게 이해하도록 전문 용어를 풀어 쓰고, 각 항목에 easy_summary(쉬운 한 줄 요약)를 포함하세요."
                if format_id == "onboarding"
                else "질문이 4단계 추이 흐름(도입 → 실무 적용 → 예외·쟁점 → 의결·후속 조치)으로 자연스럽게 이어지게 구성하고, follow_up_hint를 포함하세요."
            )
        )
        prompt = f"""당신은 문서 기반 실무 FAQ 설계 전문가입니다.
아래 검증된 원문 발췌만을 근거로 FAQ 총 {faq_target}문항 내외를 순수 JSON으로 작성하세요.
- 스타일: {faq_style_guide}
- 어조: {tone} / 분량: {length} / 요청 형식: {format_id or 'progressive'}
- 집중 주제: {focus_prompt or artifact.get('title', '')}
- 각 답변은 명확하고 간결하게, 절대 원문에 없는 내용을 지어내지 마세요.

[검증 원문]
{dossier}

[출력 JSON 스키마]
{{
  "stages": [
    {{
      "stage_no": 1,
      "title": "단계 제목",
      "summary": "이 단계가 다루는 흐름 한 줄 요약",
      "items": [
        {{"question": "자연스러운 질문?", "answer": "원문 근거에 충실한 명확한 답변", "follow_up_hint": "이어서 궁금할 다음 질문", "pitfall_note": "실무 주의사항(practical형)", "easy_summary": "쉬운 한 줄 요약(onboarding형)", "cite_index": 1}}
      ]
    }}
  ]
}}"""
        obj, eng = await run_ai_json_task(db, prompt, timeout_sec=95)
        raw_stages = obj.get("stages") if isinstance(obj, dict) else None
        if isinstance(raw_stages, list) and raw_stages:
            stages: list[dict[str, Any]] = []
            flat_faqs: list[dict[str, Any]] = []
            q_seq = 1
            for si, rs in enumerate(raw_stages[:4]):
                if not isinstance(rs, dict):
                    continue
                items = []
                for it in (rs.get("items") or [])[:5]:
                    if not isinstance(it, dict) or not str(it.get("question") or "").strip():
                        continue
                    cite = _safe_cite(citations, it.get("cite_index"), q_seq - 1)
                    entry: dict[str, Any] = {
                        "id": f"faq_{q_seq}",
                        "stage_no": si + 1,
                        "persona": _PHASE_TITLES[si] if si < 4 else f"{si + 1}단계",
                        "question": str(it.get("question")).strip()[:180],
                        "answer": str(it.get("answer") or "").strip()[:500],
                        "follow_up_hint": str(it.get("follow_up_hint") or "").strip()[:120],
                        "doc_id": cite["doc_id"],
                        "doc_title": cite["doc_title"],
                        "page_start": cite["page_start"],
                        "cite_idx": cite["index"],
                    }
                    if it.get("pitfall_note"):
                        entry["pitfall_note"] = str(it["pitfall_note"]).strip()[:180]
                    if it.get("easy_summary"):
                        entry["easy_summary"] = str(it["easy_summary"]).strip()[:140]
                    items.append(entry)
                    flat_faqs.append(entry)
                    q_seq += 1
                if items:
                    stages.append(
                        {
                            "stage_no": si + 1,
                            "title": str(rs.get("title") or (_PHASE_TITLES[si] if si < 4 else f"{si + 1}단계"))[:50],
                            "summary": str(rs.get("summary") or "")[:120],
                            "items": items,
                        }
                    )
            if stages:
                payload = dict(artifact.get("payload") or {})
                payload["stages"] = stages
                payload["faqs"] = flat_faqs
                payload["selected_format"] = format_id or "progressive"
                payload["tone"] = tone
                payload["length"] = length
                md = _render_faq_markdown(artifact["title"], stages)
                ms = (time.perf_counter() - t0) * 1000
                return _persist_artifact_update(db, artifact, payload, md, f"ai:{eng}", ms)

    elif atype == "study_guide":
        card_target = 5 if length == "간결" else (12 if length == "상세" else 8)
        quiz_style_guide = (
            "연령·일수·정족수·주체 기관 등 정확한 수치와 기한 암기에 집중한 질문으로 작성하세요."
            if format_id == "flash_drill"
            else (
                "실제 현장 상황을 가정해 어떤 기준·절차를 적용해야 할지 판단하는 응용 사례 질문으로 작성하세요."
                if format_id == "case_eval"
                else "핵심을 찌르는 뉴스카드 제목과 흥미로운 질문-정답 구조로 작성하세요."
            )
        )
        prompt = f"""당신은 에디토리얼 퀴즈 뉴스카드 기획자입니다.
아래 검증된 원문 발췌만을 근거로, **앞면(질문 뉴스카드)을 클릭하면 뒷면(정답·해설·근거)으로 뒤집히는 퀴즈 카드 {card_target}장**을 순수 JSON으로 작성하세요.
- 스타일: {quiz_style_guide}
- 어조: {tone} / 분량: {length} / 요청 형식: {format_id or 'flip_cards'}
- 집중 주제: {focus_prompt or artifact.get('title', '')}
- 질문은 흥미롭고 핵심을 찌르게, 정답은 짧고 명쾌하게(1~2줄), 해설은 근거 중심으로 작성하세요.

[검증 원문]
{dossier}

[출력 JSON 스키마]
{{
  "cards": [
    {{
      "card_no": 1,
      "category_tag": "핵심 기준",
      "headline": "뉴스카드 짧은 제목 (20자 내외)",
      "question": "앞면에 표시할 질문 문장?",
      "hint": "한 줄 힌트",
      "answer": "뒷면 상단에 크게 보일 정답",
      "explanation": "왜 정답인지 원문 기반 2문장 해설",
      "key_quote": "짧은 원문 근거 구절",
      "cite_index": 1
    }}
  ]
}}"""
        obj, eng = await run_ai_json_task(db, prompt, timeout_sec=95)
        raw_cards = obj.get("cards") if isinstance(obj, dict) else None
        if isinstance(raw_cards, list) and raw_cards:
            cards: list[dict[str, Any]] = []
            for ci, rc in enumerate(raw_cards[:12]):
                if not isinstance(rc, dict) or not str(rc.get("question") or "").strip():
                    continue
                cite = _safe_cite(citations, rc.get("cite_index"), ci)
                cards.append(
                    {
                        "id": f"card_{ci + 1}",
                        "card_no": ci + 1,
                        "category_tag": str(rc.get("category_tag") or ("수치 · 기한 암기" if format_id == "flash_drill" else ("실전 사례 적용" if format_id == "case_eval" else "핵심 포인트")))[:18],
                        "headline": str(rc.get("headline") or f"핵심 점검 {ci + 1}")[:44],
                        "question": str(rc.get("question")).strip()[:220],
                        "hint": str(rc.get("hint") or "").strip()[:100],
                        "answer": str(rc.get("answer") or "").strip()[:160],
                        "explanation": str(rc.get("explanation") or "").strip()[:360],
                        "key_quote": str(rc.get("key_quote") or cite.get("excerpt", ""))[:200],
                        "doc_id": cite["doc_id"],
                        "doc_title": cite["doc_title"],
                        "page_start": cite["page_start"],
                        "cite_idx": cite["index"],
                    }
                )
            if cards:
                payload = dict(artifact.get("payload") or {})
                payload["cards"] = cards
                payload["selected_format"] = format_id or "flip_cards"
                payload["tone"] = tone
                payload["length"] = length
                md = _render_quiz_markdown(artifact["title"], cards)
                ms = (time.perf_counter() - t0) * 1000
                return _persist_artifact_update(db, artifact, payload, md, f"ai:{eng}", ms)

    elif atype == "timeline":
        target_steps = 5 if length == "간결" else (12 if length == "상세" else 8)
        tl_guide = (
            "1. 발의·접수 → 2. 검토·심사 → 3. 공고·소집 → 4. 심의·의결 → 5. 시행·보고 5단계로 묶어 작성하세요."
            if format_id == "procedure"
            else (
                "연도·개정 시점순으로 주요 연혁을 정리하세요."
                if format_id == "history"
                else "기한·일수·시점 흐름에 따라 실행 순서로 정리하세요."
            )
        )
        prompt = f"""당신은 법규·행정 절차 타임라인 설계자입니다.
아래 검증된 원문만을 근거로 타임라인 {target_steps}단계를 순수 JSON으로 작성하세요.
- 형식 지침: {tl_guide}
- 어조: {tone} / 분량: {length} / 주제: {focus_prompt or artifact.get('title', '')}

[검증 원문]
{dossier}

[출력 JSON]
{{
  "steps": [
    {{
      "phase": "1. 발의·접수",
      "timing": "30일 전",
      "actor": "당회",
      "heading": "단계 핵심 제목",
      "detail": "구체적 실행 설명 (2문장 이내)",
      "checklist_item": "실행 확인 체크 항목",
      "cite_index": 1
    }}
  ]
}}"""
        obj, eng = await run_ai_json_task(db, prompt, timeout_sec=90)
        raw_steps = obj.get("steps") if isinstance(obj, dict) else None
        if isinstance(raw_steps, list) and raw_steps:
            steps: list[dict[str, Any]] = []
            phase_buckets: dict[str, list[int]] = {}
            for si, rs in enumerate(raw_steps[:14], 1):
                if not isinstance(rs, dict) or not str(rs.get("heading") or "").strip():
                    continue
                cite = _safe_cite(citations, rs.get("cite_index"), si - 1)
                phase_name = str(rs.get("phase") or f"STEP {si:02d}")[:24]
                timing = str(rs.get("timing") or "기한 확인")[:24]
                actor = str(rs.get("actor") or cite.get("category") or "담당 기관")[:28]
                heading = str(rs.get("heading")).strip()[:60]
                steps.append({
                    "step": si,
                    "step_no": si,
                    "phase": phase_name,
                    "phase_idx": si,
                    "timing": timing,
                    "actor": actor,
                    "action": heading,
                    "heading": heading,
                    "timing_badges": [timing],
                    "authority": [actor],
                    "detail": str(rs.get("detail") or "").strip()[:240],
                    "checklist_item": str(rs.get("checklist_item") or f"[{timing}] {heading}")[:120],
                    "doc_id": cite["doc_id"],
                    "doc_title": cite["doc_title"],
                    "page_start": cite["page_start"],
                    "cite_idx": cite["index"],
                })
                phase_buckets.setdefault(phase_name, []).append(si)
            if steps:
                payload = dict(artifact.get("payload") or {})
                payload["steps"] = steps
                payload["phases"] = [{"label": k, "step_nos": v} for k, v in phase_buckets.items()]
                payload["selected_format"] = format_id or "chronological"
                payload["tone"] = tone
                payload["length"] = length
                md_lines = [f"# {artifact['title']}", ""]
                for st in steps:
                    md_lines.append(f"### {st['phase']} · {st['heading']} (`{st['timing']}`)")
                    md_lines.append(f"- 소관: {st['actor']} · 근거: **{st['doc_title']} p.{st['page_start']}**")
                    md_lines.append(f"- {st['detail']}")
                    md_lines.append("")
                ms = (time.perf_counter() - t0) * 1000
                return _persist_artifact_update(db, artifact, payload, "\n".join(md_lines), f"ai:{eng}", ms)

    elif atype == "matrix":
        row_target = 5 if length == "간결" else (10 if length == "상세" else 7)
        mx_guide = (
            "문서 간 동일 기준의 차이와 일치점을 피벗 표로 명확히 비교하세요."
            if format_id == "cross_doc"
            else (
                "실무자가 빠뜨리기 쉬운 필수 준수 요건·서식 대조표로 구성하세요."
                if format_id == "checklist"
                else "핵심 쟁점별로 비교 열을 발굴해 깔끔한 비교표로 구성하세요."
            )
        )
        prompt = f"""당신은 법규 비교표 분석가입니다.
아래 검증된 원문만을 근거로 피벗 비교표 {row_target}행을 순수 JSON으로 작성하세요.
- 형식 지침: {mx_guide}
- 어조: {tone} / 분량: {length} / 주제: {focus_prompt or artifact.get('title', '')}

[검증 원문]
{dossier}

[출력 JSON]
{{
  "pivot_columns": ["비교 기준", "문서/구분 A", "문서/구분 B"],
  "pivot_rows": [
    {{
      "criterion": "자격 · 연령",
      "cells": ["A측 기준 요약", "B측 기준 요약"],
      "has_diff": true,
      "summary": "핵심 차이 1줄",
      "cite_index": 1
    }}
  ]
}}"""
        obj, eng = await run_ai_json_task(db, prompt, timeout_sec=90)
        raw_cols = obj.get("pivot_columns") if isinstance(obj, dict) else None
        raw_rows = obj.get("pivot_rows") if isinstance(obj, dict) else None
        if isinstance(raw_cols, list) and len(raw_cols) >= 2 and isinstance(raw_rows, list) and raw_rows:
            p_cols = [str(c).strip()[:28] for c in raw_cols[:5]]
            p_rows: list[dict[str, Any]] = []
            for ri, rr in enumerate(raw_rows[:12]):
                if not isinstance(rr, dict) or not str(rr.get("criterion") or "").strip():
                    continue
                cite = _safe_cite(citations, rr.get("cite_index"), ri)
                raw_cells = rr.get("cells") or []
                cells = [str(x).strip()[:160] for x in raw_cells[: len(p_cols) - 1]]
                while len(cells) < len(p_cols) - 1:
                    cells.append("원문 확인")
                p_rows.append({
                    "criterion": str(rr.get("criterion")).strip()[:36],
                    "cells": cells,
                    "has_diff": bool(rr.get("has_diff")),
                    "summary": str(rr.get("summary") or "").strip()[:120],
                    "doc_id": cite["doc_id"],
                    "doc_title": cite["doc_title"],
                    "page_start": cite["page_start"],
                    "cite_idx": cite["index"],
                })
            if p_rows:
                payload = dict(artifact.get("payload") or {})
                payload["pivot_columns"] = p_cols
                payload["pivot_rows"] = p_rows
                payload["selected_format"] = format_id or "auto_compare"
                payload["tone"] = tone
                payload["length"] = length
                md_lines = [
                    f"# {artifact['title']}",
                    "",
                    "| " + " | ".join(p_cols) + " | 비고 |",
                    "| " + " | ".join(["---"] * (len(p_cols) + 1)) + " |",
                ]
                for pr in p_rows:
                    md_lines.append("| " + " | ".join([pr["criterion"], *[c.replace("|", "/") for c in pr["cells"]], "차이" if pr["has_diff"] else "일치"]) + " |")
                ms = (time.perf_counter() - t0) * 1000
                return _persist_artifact_update(db, artifact, payload, "\n".join(md_lines), f"ai:{eng}", ms)

    elif atype == "audio_overview":
        turn_target = 6 if length == "간결" else (14 if length == "상세" else 10)
        aud_guide = (
            "핵심 결론을 빠르게 짚는 3분 요약 브리핑 대담으로 작성하세요."
            if format_id == "summary"
            else (
                "실무자가 자주 오해하는 쟁점과 예외를 날카롭게 질문하고 명쾌히 풀어주는 토론형으로 작성하세요."
                if format_id == "immersive"
                else "구글 NotebookLM처럼 자연스럽고 생동감 넘치는 2인 심층 팟캐스트 대담으로 작성하세요."
            )
        )
        prompt = f"""당신은 한국어 오디오 팟캐스트 대본 작가입니다.
아래 검증된 원문만을 근거로 두 호스트('진행자'와 '해설위원')가 주고받는 자연스러운 구어체 대담 {turn_target}턴을 순수 JSON으로 작성하세요.
- 형식 지침: {aud_guide}
- 어조: {tone} / 분량: {length} / 주제: {focus_prompt or artifact.get('title', '')}
- 한 턴은 듣기 편한 2~3문장으로 구성하고, 어려운 법률 용어는 쉬운 일상 말로 풀어 주세요.

[검증 원문]
{dossier}

[출력 JSON]
{{
  "dialogue": [
    {{"voice_role": "host_a", "speaker": "진행자", "text": "자연스러운 구어체 대사", "cite_index": 1}},
    {{"voice_role": "host_b", "speaker": "해설위원", "text": "자연스러운 구어체 답변", "cite_index": 1}}
  ]
}}"""
        obj, eng = await run_ai_json_task(db, prompt, timeout_sec=100)
        raw_dlg = obj.get("dialogue") if isinstance(obj, dict) else None
        if isinstance(raw_dlg, list) and len(raw_dlg) >= 3:
            dialogue: list[dict[str, Any]] = []
            for di, rd in enumerate(raw_dlg[:16], 1):
                if not isinstance(rd, dict) or not str(rd.get("text") or "").strip():
                    continue
                cite = _safe_cite(citations, rd.get("cite_index"), di - 1)
                vrole = "host_a" if str(rd.get("voice_role") or "") == "host_a" or (not rd.get("voice_role") and di % 2 == 1) else "host_b"
                dialogue.append({
                    "turn": di,
                    "speaker": str(rd.get("speaker") or ("진행자" if vrole == "host_a" else "해설위원"))[:20],
                    "voice_role": vrole,
                    "text": str(rd.get("text")).strip()[:420],
                    "doc_id": cite["doc_id"],
                    "doc_title": cite["doc_title"],
                    "page_start": cite["page_start"],
                    "cite_idx": cite["index"],
                })
            if len(dialogue) >= 3:
                payload = dict(artifact.get("payload") or {})
                payload["dialogue"] = dialogue
                payload["estimated_minutes"] = max(1, round(sum(len(t["text"]) for t in dialogue) / 360))
                payload["selected_format"] = format_id or "deep_dive"
                payload["tone"] = tone
                payload["length"] = length
                if opts.get("synthesize_audio"):
                    try:
                        from core.studio_audio import synthesize_podcast_audio

                        aud_res = await synthesize_podcast_audio(db, artifact["id"], dialogue)
                        payload.update(aud_res)
                    except Exception:
                        pass
                md_lines = [f"# {artifact['title']}", "", f"> 2인 AI 팟캐스트 대본 · 약 {payload['estimated_minutes']}분", ""]
                for t in dialogue:
                    md_lines.append(f"**{t['speaker']}** (`{t['doc_title']} p.{t['page_start']}`): {t['text']}")
                    md_lines.append("")
                ms = (time.perf_counter() - t0) * 1000
                return _persist_artifact_update(db, artifact, payload, "\n".join(md_lines), f"ai:{eng}", ms)

    elif atype == "mindmap":
        branch_target = 4 if length == "간결" else (6 if length == "상세" else 5)
        mm_guide = (
            "원리·기준·절차·권한·예외의 개념 축으로 연결 구조를 작성하세요."
            if format_id == "concept"
            else (
                "당회·공동의회·제직회·위원회 등 실행 주체별 트리 구조로 분개하세요."
                if format_id == "action_tree"
                else "대주제→중주제→세부 조항 3~4단계 계층으로 분개해 전체 문서 구조를 쉽게 이해하게 하세요."
            )
        )
        prompt = f"""당신은 지식 구조화(마인드맵) 설계자입니다.
아래 검증된 원문만을 근거로 가지 {branch_target}개 내외의 다단계 마인드맵을 순수 JSON으로 작성하세요.
- 형식 지침: {mm_guide}
- 어조: {tone} / 분량: {length} / 주제: {focus_prompt or artifact.get('title', '')}

[검증 원문]
{dossier}

[출력 JSON]
{{
  "root_label": "중심 주제",
  "branches": [
    {{
      "label": "대주제",
      "category": "분류 태그",
      "children": [
        {{
          "label": "중주제 (완전한 제목)",
          "relation_tag": "근거",
          "detail": "핵심 설명 1~2문장",
          "sub_items": ["세부 항목 1", "세부 항목 2"],
          "cite_index": 1
        }}
      ]
    }}
  ]
}}"""
        obj, eng = await run_ai_json_task(db, prompt, timeout_sec=95)
        raw_brs = obj.get("branches") if isinstance(obj, dict) else None
        if isinstance(raw_brs, list) and raw_brs:
            branches: list[dict[str, Any]] = []
            for bi, rb in enumerate(raw_brs[:7], 1):
                if not isinstance(rb, dict) or not str(rb.get("label") or "").strip():
                    continue
                kids: list[dict[str, Any]] = []
                for ki, rc in enumerate((rb.get("children") or [])[:6], 1):
                    if not isinstance(rc, dict) or not str(rc.get("label") or "").strip():
                        continue
                    cite = _safe_cite(citations, rc.get("cite_index"), bi + ki - 2)
                    kids.append({
                        "id": f"ai_node_{bi}_{ki}",
                        "label": str(rc.get("label")).strip()[:44],
                        "relation_tag": str(rc.get("relation_tag") or "근거")[:10],
                        "detail": str(rc.get("detail") or "").strip()[:200],
                        "sub_items": [str(x).strip()[:90] for x in (rc.get("sub_items") or [])[:4] if str(x).strip()],
                        "doc_id": cite["doc_id"],
                        "doc_title": cite["doc_title"],
                        "page_start": cite["page_start"],
                        "cite_idx": cite["index"],
                    })
                if kids:
                    branches.append({
                        "id": f"ai_branch_{bi}",
                        "label": str(rb.get("label")).strip()[:40],
                        "category": str(rb.get("category") or "주제")[:16],
                        "doc_id": kids[0]["doc_id"],
                        "page_count": len(kids),
                        "children": kids,
                    })
            if branches:
                payload = dict(artifact.get("payload") or {})
                root_lbl = str(obj.get("root_label") or focus_prompt or artifact["title"])[:38]
                payload["root"] = {"id": "root", "label": root_lbl, "doc_count": len(branches), "branches": branches}
                payload["selected_format"] = format_id or "drilldown"
                payload["tone"] = tone
                payload["length"] = length
                md_lines = [f"# {artifact['title']}", "", f"- **{root_lbl}**"]
                for br in branches:
                    md_lines.append(f"  - **{br['label']}** ({br['category']})")
                    for kd in br["children"]:
                        md_lines.append(f"    - [{kd['relation_tag']}] {kd['label']} (p.{kd['page_start']}): {kd['detail']}")
                ms = (time.perf_counter() - t0) * 1000
                return _persist_artifact_update(db, artifact, payload, "\n".join(md_lines), f"ai:{eng}", ms)

    elif atype == "governance_brief":
        gb_guide = (
            "복수 대안(A/B/C안)의 장단점·법규 정합성·권고안을 선명하게 비교하는 의사결정 메모로 작성하세요."
            if format_id == "decision_memo"
            else (
                "정족수·기한·사전 공고·서식 누락 점검에 집중한 규정 준수 보고서로 작성하세요."
                if format_id == "compliance"
                else "대통령실 국무회의 보고서처럼 어렵지 않고 간결하며 품격 있는 1페이지 결재 요약 문서로 작성하세요."
            )
        )
        prompt = f"""당신은 최고 수준의 기관 행정 수석 비서관입니다.
아래 검증된 원문만을 근거로 당회·제직회 공식 보고서를 순수 JSON으로 작성하세요.
- 형식 지침: {gb_guide}
- 어조: {tone} / 분량: {length} / 안건: {focus_prompt or artifact.get('title', '')}
- 법률 용어는 누구나 10초 만에 이해할 수 있게 평이하고 정확한 한국어로 정리하세요.

[검증 원문]
{dossier}

[출력 JSON]
{{
  "executive_summary": "전체 보고 3문장 요약",
  "executive_box": {{
    "purpose": "보고 목적 1문장",
    "key_decision": "핵심 의결 사항 1문장",
    "expected_impact": "기대 효과 1문장"
  }},
  "options_comparison": [
    {{"option": "A안 · 원안 의결", "summary": "요지", "pros": "장점", "cons": "유의사항", "recommended": true}},
    {{"option": "B안 · 조건부 보완", "summary": "요지", "pros": "장점", "cons": "유의사항", "recommended": false}}
  ],
  "resolution_draft": "[의결 주문(안)] ...",
  "risk_checklist": ["점검 1", "점검 2", "점검 3", "점검 4"]
}}"""
        obj, eng = await run_ai_json_task(db, prompt, timeout_sec=100)
        if isinstance(obj, dict) and str(obj.get("executive_summary") or "").strip():
            payload = dict(artifact.get("payload") or {})
            payload["executive_summary"] = str(obj.get("executive_summary")).strip()[:500]
            if isinstance(obj.get("executive_box"), dict):
                eb = obj["executive_box"]
                payload["executive_box"] = {
                    "purpose": str(eb.get("purpose") or "").strip()[:220],
                    "key_decision": str(eb.get("key_decision") or "").strip()[:220],
                    "expected_impact": str(eb.get("expected_impact") or "").strip()[:220],
                }
            if isinstance(obj.get("options_comparison"), list) and obj["options_comparison"]:
                payload["options_comparison"] = [
                    {
                        "option": str(o.get("option") or f"대안 {i + 1}")[:40],
                        "summary": str(o.get("summary") or "")[:160],
                        "pros": str(o.get("pros") or "")[:120],
                        "cons": str(o.get("cons") or "")[:120],
                        "recommended": bool(o.get("recommended")),
                    }
                    for i, o in enumerate(obj["options_comparison"][:4])
                    if isinstance(o, dict)
                ]
            if str(obj.get("resolution_draft") or "").strip():
                payload["resolution_draft"] = str(obj.get("resolution_draft")).strip()[:400]
            if isinstance(obj.get("risk_checklist"), list) and obj["risk_checklist"]:
                payload["risk_checklist"] = [str(x).strip()[:160] for x in obj["risk_checklist"][:6] if str(x).strip()]
            payload["selected_format"] = format_id or "presidential"
            payload["tone"] = tone
            payload["length"] = length
            md_lines = [
                f"# {artifact['title']}",
                "",
                "## 1. 핵심 요약",
                payload["executive_summary"],
                "",
                "## 2. 대안 비교 검토",
            ]
            for opt in payload.get("options_comparison") or []:
                md_lines.append(f"- **{opt['option']}**: {opt['summary']} (장점: {opt['pros']} / 유의: {opt['cons']})")
            md_lines.extend(["", "## 3. 의결 주문(안)", f"> {payload.get('resolution_draft', '')}", "", "## 4. 사전 점검 체크리스트"])
            for ck in payload.get("risk_checklist") or []:
                md_lines.append(f"- [ ] {ck}")
            ms = (time.perf_counter() - t0) * 1000
            return _persist_artifact_update(db, artifact, payload, "\n".join(md_lines), f"ai:{eng}", ms)

    elif atype == "visual_deck":
        from core.ppt_architect import enhance_flagship_deck_with_ai

        return await enhance_flagship_deck_with_ai(db, artifact, {**opts, "format_id": format_id, "tone": tone, "length": length})

    return artifact


def export_artifact_quiz_html(artifact: dict[str, Any]) -> bytes:
    """Export a zero-dependency standalone interactive 3D-flip news-card quiz HTML file."""
    payload = artifact.get("payload") or {}
    cards = payload.get("cards")
    if not isinstance(cards, list) or not cards:
        quiz = payload.get("quiz") or []
        cards = [
            {
                "id": q.get("id") or f"card_{i + 1}",
                "card_no": i + 1,
                "category_tag": "핵심 점검",
                "headline": f"핵심 퀴즈 {i + 1}",
                "question": q.get("prompt", ""),
                "hint": q.get("context", "")[:70],
                "answer": q.get("answer", ""),
                "explanation": q.get("explanation", ""),
                "key_quote": q.get("context", ""),
                "doc_title": q.get("doc_title", ""),
                "page_start": q.get("page_start", 1),
            }
            for i, q in enumerate(quiz)
        ]

    title_esc = html.escape(str(artifact.get("title") or "LEXIA 퀴즈 뉴스카드"))
    fmt_label_esc = html.escape(str(payload.get("format_label") or "3D 뉴스카드 퀴즈"))
    cards_json = json.dumps(cards, ensure_ascii=False).replace("</", "<\\/")

    doc = f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{title_esc}</title>
<style>
  :root {{
    --bg: #f6f4ef;
    --surface: #ffffff;
    --surface-2: #efece4;
    --ink: #16181d;
    --muted: #5d6470;
    --accent: #134b7a;
    --accent-soft: #e3edf6;
    --brass: #8c6823;
    --border: rgba(22, 24, 29, 0.12);
    --ok: #1b6b45;
    --ok-bg: #e6f4ec;
    --retry: #9a4526;
    --retry-bg: #f9ebe6;
  }}
  [data-theme="dark"] {{
    --bg: #111419;
    --surface: #191e26;
    --surface-2: #222933;
    --ink: #f3f0e9;
    --muted: #a6adb9;
    --accent: #6aa6db;
    --accent-soft: rgba(106, 166, 219, 0.16);
    --brass: #d4b06a;
    --border: rgba(255, 255, 255, 0.12);
    --ok: #6bd49c;
    --ok-bg: rgba(107, 212, 156, 0.14);
    --retry: #f09778;
    --retry-bg: rgba(240, 151, 120, 0.14);
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    min-height: 100vh;
    background: var(--bg);
    color: var(--ink);
    font-family: 'Pretendard Variable', 'Pretendard', 'Malgun Gothic', -apple-system, sans-serif;
    word-break: keep-all;
    transition: background 0.25s ease, color 0.25s ease;
  }}
  .wrap {{ max-width: 980px; margin: 0 auto; padding: 28px 20px 56px; }}
  .topbar {{
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
    gap: 12px; margin-bottom: 22px; padding-bottom: 16px; border-bottom: 1px solid var(--border);
  }}
  .brand {{ font-size: 12px; font-weight: 800; letter-spacing: 0.14em; color: var(--accent); }}
  h1 {{ margin: 4px 0 0; font-family: 'Gowun Batang', 'Batang', Georgia, serif; font-size: 24px; }}
  .controls {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }}
  .btn {{
    appearance: none; border: 1px solid var(--border); background: var(--surface); color: var(--ink);
    border-radius: 999px; padding: 7px 14px; font-size: 12.5px; font-weight: 600; cursor: pointer;
    transition: all 0.18s ease;
  }}
  .btn:hover {{ border-color: var(--accent); color: var(--accent); }}
  .btn.active {{ background: var(--accent); color: #fff; border-color: var(--accent); }}
  .progress {{
    height: 6px; width: 100%; background: var(--surface-2); border-radius: 999px;
    overflow: hidden; margin-bottom: 18px;
  }}
  .progress > div {{ height: 100%; background: var(--accent); transition: width 0.3s ease; }}
  .meta {{
    display: flex; justify-content: space-between; font-size: 12.5px; color: var(--muted);
    margin-bottom: 14px; font-weight: 600;
  }}
  .deck-stage {{ display: flex; flex-direction: column; align-items: center; gap: 18px; }}
  .card-slot {{
    width: 100%; max-width: 560px; height: 390px; perspective: 1400px; cursor: pointer;
  }}
  .grid-view {{
    display: grid; grid-template-columns: repeat(auto-fill, minmax(290px, 1fr)); gap: 18px;
  }}
  .grid-view .card-slot {{ max-width: none; height: 340px; }}
  .card-inner {{
    position: relative; width: 100%; height: 100%;
    transform-style: preserve-3d;
    transition: transform 0.62s cubic-bezier(0.22, 1, 0.36, 1);
  }}
  .card-slot.flipped .card-inner {{ transform: rotateY(180deg); }}
  .face {{
    position: absolute; inset: 0; backface-visibility: hidden; -webkit-backface-visibility: hidden;
    border-radius: 22px; border: 1px solid var(--border); background: var(--surface);
    padding: 26px 28px; display: flex; flex-direction: column; justify-content: space-between;
    box-shadow: 0 18px 40px -22px rgba(17, 24, 39, 0.28);
  }}
  .face.front {{ border-top: 5px solid var(--accent); }}
  .face.back {{
    transform: rotateY(180deg);
    background: linear-gradient(160deg, var(--surface) 0%, var(--surface-2) 100%);
    border-top: 5px solid var(--brass);
  }}
  .card-head {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; }}
  .pill {{
    display: inline-flex; padding: 4px 10px; border-radius: 999px;
    font-size: 11.5px; font-weight: 700; background: var(--accent-soft); color: var(--accent);
  }}
  .num {{ font-family: ui-monospace, monospace; font-size: 12px; color: var(--muted); font-weight: 700; }}
  .q-headline {{ font-size: 13px; color: var(--brass); font-weight: 700; margin: 10px 0 8px; }}
  .q-text {{
    font-family: 'Gowun Batang', 'Batang', Georgia, serif;
    font-size: 21px; line-height: 1.5; font-weight: 700; margin: 0;
  }}
  .grid-view .q-text {{ font-size: 17px; }}
  .hint {{
    margin-top: 14px; font-size: 12.5px; color: var(--muted);
    background: var(--surface-2); padding: 10px 13px; border-radius: 12px;
  }}
  .flip-cue {{
    display: flex; justify-content: space-between; align-items: center;
    padding-top: 14px; border-top: 1px solid var(--border); font-size: 12px;
    color: var(--muted); font-weight: 600;
  }}
  .ans-box {{
    background: var(--accent-soft); color: var(--accent);
    padding: 13px 16px; border-radius: 14px; font-size: 18px; font-weight: 800; line-height: 1.38;
  }}
  .exp-text {{ font-size: 13.5px; line-height: 1.62; color: var(--ink); margin: 12px 0 0; }}
  .cite {{ font-size: 12px; color: var(--muted); margin-top: 10px; font-weight: 600; }}
  .self-row {{ display: flex; gap: 8px; }}
  .self-btn {{
    flex: 1; border: none; border-radius: 10px; padding: 8px 10px; font-size: 12px; font-weight: 700;
    cursor: pointer; transition: opacity 0.15s ease;
  }}
  .self-btn.ok {{ background: var(--ok-bg); color: var(--ok); }}
  .self-btn.retry {{ background: var(--retry-bg); color: var(--retry); }}
  .nav-row {{ display: flex; align-items: center; gap: 10px; }}
</style>
</head>
<body>
<div class="wrap">
  <div class="topbar">
    <div>
      <div class="brand">LEXIA · {fmt_label_esc}</div>
      <h1>{title_esc}</h1>
    </div>
    <div class="controls">
      <button class="btn active" id="btnFocus">1장 집중</button>
      <button class="btn" id="btnGrid">전체 보기</button>
      <button class="btn" id="btnReset">처음부터</button>
      <button class="btn" id="btnTheme">다크 전환</button>
    </div>
  </div>
  <div class="progress"><div id="progBar" style="width:0%"></div></div>
  <div class="meta">
    <span id="statusText">0 / 0 확인</span>
    <span>카드를 클릭하거나 Space 키로 뒤집기 · ← / → 이동</span>
  </div>
  <div id="mount"></div>
</div>
<script>
const CARDS = {cards_json};
let mode = 'focus';
let cur = 0;
const flipped = new Set();
const scores = {{}};

const mount = document.getElementById('mount');
const progBar = document.getElementById('progBar');
const statusText = document.getElementById('statusText');

function esc(s) {{
  return String(s || '').replace(/[&<>"']/g, m => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[m]));
}}

function cardHTML(c, idx) {{
  const isFlip = flipped.has(c.id);
  return `
    <div class="card-slot ${{isFlip ? 'flipped' : ''}}" data-id="${{esc(c.id)}}" tabindex="0" role="button" aria-label="퀴즈 카드 ${{idx+1}} 뒤집기">
      <div class="card-inner">
        <div class="face front">
          <div>
            <div class="card-head">
              <span class="pill">${{esc(c.category_tag || '핵심')}}</span>
              <span class="num">CARD ${{String(idx+1).padStart(2,'0')}} / ${{String(CARDS.length).padStart(2,'0')}}</span>
            </div>
            <div class="q-headline">${{esc(c.headline)}}</div>
            <p class="q-text">${{esc(c.question)}}</p>
            ${{c.hint ? `<div class="hint">힌트: ${{esc(c.hint)}}</div>` : ''}}
          </div>
          <div class="flip-cue">
            <span>${{esc(c.doc_title || '')}}</span>
            <span>클릭하여 정답 확인 ↻</span>
          </div>
        </div>
        <div class="face back">
          <div>
            <div class="card-head">
              <span class="pill">정답 · 해설</span>
              <span class="num">p.${{esc(c.page_start || 1)}}</span>
            </div>
            <div class="ans-box" style="margin-top:12px;">${{esc(c.answer)}}</div>
            <p class="exp-text">${{esc(c.explanation)}}</p>
            <div class="cite">근거: ${{esc(c.doc_title)}} · p.${{esc(c.page_start || 1)}}</div>
          </div>
          <div class="self-row">
            <button class="self-btn ok" data-mark="ok" data-cid="${{esc(c.id)}}">알고 있었어요</button>
            <button class="self-btn retry" data-mark="retry" data-cid="${{esc(c.id)}}">다시 복습</button>
          </div>
        </div>
      </div>
    </div>`;
}}

function render() {{
  const okCnt = Object.values(scores).filter(v => v === 'ok').length;
  const doneCnt = Object.keys(scores).length;
  const pct = CARDS.length ? Math.round((doneCnt / CARDS.length) * 100) : 0;
  progBar.style.width = pct + '%';
  statusText.textContent = `완료 ${{doneCnt}} / ${{CARDS.length}} · 숙지 ${{okCnt}}장`;

  if (mode === 'focus') {{
    const c = CARDS[cur];
    mount.innerHTML = `<div class="deck-stage">${{cardHTML(c, cur)}}
      <div class="nav-row">
        <button class="btn" id="prevBtn" ${{cur === 0 ? 'disabled' : ''}}>← 이전</button>
        <button class="btn" id="flipBtn">카드 뒤집기</button>
        <button class="btn" id="nextBtn" ${{cur >= CARDS.length - 1 ? 'disabled' : ''}}>다음 →</button>
      </div></div>`;
    document.getElementById('prevBtn').onclick = () => {{ if (cur > 0) {{ cur--; render(); }} }};
    document.getElementById('nextBtn').onclick = () => {{ if (cur < CARDS.length - 1) {{ cur++; render(); }} }};
    document.getElementById('flipBtn').onclick = () => {{
      if (flipped.has(c.id)) flipped.delete(c.id); else flipped.add(c.id);
      render();
    }};
  }} else {{
    mount.innerHTML = `<div class="grid-view">${{CARDS.map((c,i) => cardHTML(c,i)).join('')}}</div>`;
  }}

  mount.querySelectorAll('.card-slot').forEach(el => {{
    el.addEventListener('click', (e) => {{
      if (e.target.closest('.self-btn')) return;
      const id = el.dataset.id;
      if (flipped.has(id)) flipped.delete(id); else flipped.add(id);
      el.classList.toggle('flipped');
    }});
  }});
  mount.querySelectorAll('.self-btn').forEach(btn => {{
    btn.addEventListener('click', (e) => {{
      e.stopPropagation();
      scores[btn.dataset.cid] = btn.dataset.mark;
      if (mode === 'focus' && cur < CARDS.length - 1) cur++;
      render();
    }});
  }});
}}

document.getElementById('btnFocus').onclick = (e) => {{
  mode = 'focus'; e.target.classList.add('active'); document.getElementById('btnGrid').classList.remove('active'); render();
}};
document.getElementById('btnGrid').onclick = (e) => {{
  mode = 'grid'; e.target.classList.add('active'); document.getElementById('btnFocus').classList.remove('active'); render();
}};
document.getElementById('btnReset').onclick = () => {{
  flipped.clear(); Object.keys(scores).forEach(k => delete scores[k]); cur = 0; render();
}};
document.getElementById('btnTheme').onclick = (e) => {{
  const dark = document.documentElement.getAttribute('data-theme') === 'dark';
  document.documentElement.setAttribute('data-theme', dark ? '' : 'dark');
  e.target.textContent = dark ? '다크 전환' : '라이트 전환';
}};
window.addEventListener('keydown', (e) => {{
  if (mode !== 'focus') return;
  if (e.key === 'ArrowRight' && cur < CARDS.length - 1) {{ cur++; render(); }}
  else if (e.key === 'ArrowLeft' && cur > 0) {{ cur--; render(); }}
  else if (e.key === ' ') {{
    e.preventDefault();
    const id = CARDS[cur].id;
    if (flipped.has(id)) flipped.delete(id); else flipped.add(id);
    render();
  }}
}});
render();
</script>
</body>
</html>"""
    return doc.encode("utf-8")
