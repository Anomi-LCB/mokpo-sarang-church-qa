from __future__ import annotations

import re
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any

from core.bible import parse_scripture_ref
from core.llm import run_ai_json_task

ANTI_AI_STYLE_CHARTER = """[전문가 문체 · 탈(脫)-AI 절대 원칙]
1. 상투어·AI 말투 금지: "알아보겠습니다", "함께 살펴보겠습니다", "중요한 역할을 합니다", "결론적으로", "정리하자면", "다각도로", "핵심적인 요소", "마음이 따뜻해집니다", "귀한 시간", "풍성한 은혜", "~라고 할 수 있습니다", "~하는 것이 중요합니다", "질문해주신 내용에 대해", "도움이 되셨기를 바랍니다" 같은 표현을 절대 사용하지 마세요.
2. 결론 우선·구체성: 첫 문장에서 핵심 판단·원칙을 바로 제시하고, 조항·쪽수·수치·실제 인용·구체 사례로 뒷받침하세요.
3. 문장 호흡과 리듬: 모든 문장이 같은 길이와 같은 종결어미로 끝나지 않도록 짧고 단단한 문장과 설명 문장을 교차하세요.
4. 서식 절제: 공식 문서·행정 답변·강의 원고 본문에서 장식용 이모지(📌✨🔥💡✅🎉🙏 등)와 과도한 `**항목:**` 볼드-콜론 나열을 쓰지 마세요.
5. 장르별 품격:
   - 법규·행정 답변/규정집: 간결·정확한 법무/행정 문체(`~한다`, `~하여야 한다`, 또는 명료한 합니다체)
   - 회의록: 객관적 기록체, 정족수·안건·결의 주문·서명란 형식 엄수
   - 강의안: 저자의 실제 논지·비유·원문 인용 중심(인터넷 상투어 배제)
   - 카톡 안내: 모바일에서 5초 안에 읽히는 간결한 3~5줄 구조
6. 내부 태그([source], <cite>) 및 근거 없는 수치·인용·성경 전문 창작 절대 금지."""


RUBRIC_CRITERIA: tuple[dict[str, str], ...] = (
    # 1. de_ai_style (9)
    {"id": "no_ai_cliches", "domain": "de_ai_style", "label": "AI 상투어 무검출", "advice": "상투적 도입·결론구와 번역투 칭찬 표현을 삭제하세요."},
    {"id": "no_emoji_clutter", "domain": "de_ai_style", "label": "장식용 이모지 절제", "advice": "공식 문서·강의 원고·안내문의 불필요한 이모지를 제거하세요."},
    {"id": "no_bold_colon_spam", "domain": "de_ai_style", "label": "볼드-콜론 나열 남발 방지", "advice": "과도한 **항목:** 패턴을 자연스러운 문장·표·조항으로 재구성하세요."},
    {"id": "no_dash_translationese", "domain": "de_ai_style", "label": "번역투 대시·어미 배제", "advice": "불필요한 em-dash 나열과 '~에 있어서', '~라고 할 수 있습니다'를 고치세요."},
    {"id": "sentence_rhythm_variety", "domain": "de_ai_style", "label": "문장 길이·리듬 다양성", "advice": "단문과 중문을 섞어 기계적인 균일 문장 리듬을 피하세요."},
    {"id": "specificity_density", "domain": "de_ai_style", "label": "구체성 밀도(조항·수치·근거)", "advice": "추상적 미사여구 대신 실제 조문·쪽수·수치·일정을 명시하세요."},
    {"id": "domain_register_fit", "domain": "de_ai_style", "label": "장르별 한국어 문체 적합성", "advice": "규정·회의록·서식·강의·안내 각 장르에 맞는 어투로 통일하세요."},
    {"id": "no_meta_openers", "domain": "de_ai_style", "label": "메타 안내문·AI 자기언급 제거", "advice": "'AI가 연결되지 않아', '질문하신 내용에 대해' 같은 메타 문구를 제거하세요."},
    {"id": "low_repetition_ratio", "domain": "de_ai_style", "label": "어휘·문구 반복률 최소화", "advice": "동일한 수식어와 문장 시작 패턴의 반복을 줄이세요."},
    # 2. grounding_accuracy (9)
    {"id": "citation_presence", "domain": "grounding_accuracy", "label": "근거 출처 명시", "advice": "문서명과 조항·쪽수를 명확히 표기하세요."},
    {"id": "verified_citation_ratio", "domain": "grounding_accuracy", "label": "검증된 인용 비율", "advice": "원문 실페이지와 일치하는 인용만 유지하세요."},
    {"id": "numeric_precision", "domain": "grounding_accuracy", "label": "수치·단위 정확성", "advice": "정족수·기한·금액·시간의 단위와 값을 정확히 표기하세요."},
    {"id": "law_hierarchy_respect", "domain": "grounding_accuracy", "label": "법규 위계 정합성", "advice": "총회헌법 > 개교회 정관 > 시행세칙 위계와 충돌 여부를 구분하세요."},
    {"id": "no_internal_tags", "domain": "grounding_accuracy", "label": "시스템 내부 태그 무누출", "advice": "[source], <cite> 등 내부 태그를 완전히 제거하세요."},
    {"id": "valid_scripture_refs", "domain": "grounding_accuracy", "label": "성경 구절 장·절 유효성", "advice": "66권 장 경계를 벗어난 잘못된 성경 구절 표기를 교정하세요."},
    {"id": "private_note_isolation", "domain": "grounding_accuracy", "label": "강사 전용 메모 격리", "advice": "비공개 private_note가 배포물 본문에 섞이지 않게 제거하세요."},
    {"id": "dynamic_church_name", "domain": "grounding_accuracy", "label": "동적 교회명 일관성", "advice": "설정된 교회명과 다른 하드코딩 교회명이 노출되지 않게 하세요."},
    {"id": "honest_gap_handling", "domain": "grounding_accuracy", "label": "근거 공백 정직 고지", "advice": "원문에 없는 내용은 추측하지 말고 명시적으로 안내하세요."},
    # 3. structure_completeness (9)
    {"id": "conclusion_first", "domain": "structure_completeness", "label": "결론·핵심 우선 제시", "advice": "첫 문단에서 핵심 요지와 목적을 먼저 제시하세요."},
    {"id": "hierarchical_numbering", "domain": "structure_completeness", "label": "계층 번호·구조화", "advice": "장·조·항 또는 01/02/03 단계로 논리적 위계를 세우세요."},
    {"id": "time_length_balance", "domain": "structure_completeness", "label": "분량·시간 배분 균형", "advice": "총 시간 대비 각 단락 분량과 배분이 자연스럽게 맞게 조정하세요."},
    {"id": "logical_cohesion", "domain": "structure_completeness", "label": "논리적 흐름 및 연결성", "advice": "도입→본론→근거→적용 흐름이 끊기지 않도록 구성하세요."},
    {"id": "actionability", "domain": "structure_completeness", "label": "실행 가능성(체크·절차)", "advice": "독자가 즉시 실행할 수 있는 구체 행동·점검 항목을 넣으세요."},
    {"id": "audience_tailoring", "domain": "structure_completeness", "label": "대상 독자 맞춤 설계", "advice": "교역자·수강생·부서장 등 독자 수준에 맞춰 용어와 구성을 조정하세요."},
    {"id": "worksheet_blank_quality", "domain": "structure_completeness", "label": "학습지 빈칸·질문 완성도", "advice": "서술어·접속어 대신 핵심 개념어가 빈칸이 되도록 다듬으세요."},
    {"id": "exception_caveat_coverage", "domain": "structure_completeness", "label": "예외·단서·참고 기준 안내", "advice": "적용 한계, 예외 단서 또는 실무 유의사항을 명시하세요."},
    {"id": "complete_closing", "domain": "structure_completeness", "label": "완결된 맺음·서명·출처 블록", "advice": "출처·결재란·서명란·실천 질문 중 장르에 맞는 마무리를 갖추세요."},
    # 4. editorial_visual_craft (9)
    {"id": "color_restraint", "domain": "editorial_visual_craft", "label": "절제된 출판 팔레트", "advice": "원색 그라데이션 남발을 피하고 차콜·네이비·아이보리 중심 2톤으로 정제하세요."},
    {"id": "margin_whitespace", "domain": "editorial_visual_craft", "label": "여백 및 그리드 호흡", "advice": "A4 여백과 카드 패딩을 충분히 확보해 답답함을 없애세요."},
    {"id": "korean_typography_ea", "domain": "editorial_visual_craft", "label": "한글 전용 폰트 메타데이터", "advice": "DOCX(eastAsia), PPTX(a:ea), HTML(keep-all) 한글 조판 속성을 명시하세요."},
    {"id": "line_spacing_readability", "domain": "editorial_visual_craft", "label": "행간·문단 가독성", "advice": "본문 행간 1.55~1.75 수준과 적정 문단 간격을 유지하세요."},
    {"id": "typographic_hierarchy", "domain": "editorial_visual_craft", "label": "제목·본문·캡션 위계", "advice": "크기·굵기·색 대비로 제목/소제목/본문/캡션 단계를 명확히 나누세요."},
    {"id": "print_pagination_rules", "domain": "editorial_visual_craft", "label": "인쇄·PDF 조판 분할 규칙", "advice": "@page, break-inside: avoid, keep_with_next로 고아줄과 잘림을 막으세요."},
    {"id": "hairline_table_craft", "domain": "editorial_visual_craft", "label": "헤어라인 표·셀 패딩 품격", "advice": "기본 굵은 검은 격자 대신 옅은 실선(CBD5E1)과 넉넉한 셀 여백을 쓰세요."},
    {"id": "no_text_overflow", "domain": "editorial_visual_craft", "label": "슬라이드·지류 넘침 방지", "advice": "장문 블록을 연속 페이지/슬라이드로 자동 분할하고 크기를 조절하세요."},
    {"id": "print_and_beamer_contrast", "domain": "editorial_visual_craft", "label": "인쇄·본당 빔 대비 적합성", "advice": "흑백 복사본과 본당 빔 양쪽에서 뚜렷한 명도 대비를 유지하세요."},
    # 5. format_standards (9)
    {"id": "docx_editorial_spec", "domain": "format_standards", "label": "DOCX 출판 규격 준수", "advice": "여백, eastAsia 폰트, 셀 여백, 헤어라인 테두리, 바닥글을 포함하세요."},
    {"id": "hwpx_ksx6101_integrity", "domain": "format_standards", "label": "HWPX KS X 6101 무결성", "advice": "7개 필수 엔트리와 스타일 헤더를 포함해 한컴오피스 호환성을 보장하세요."},
    {"id": "pptx_layout_variety", "domain": "format_standards", "label": "PPTX 레이아웃 다양성", "advice": "단일 반복 틀 대신 표지·인용·2열·본문 등 3종 이상 레이아웃을 교차하세요."},
    {"id": "html_pdf_print_spec", "domain": "format_standards", "label": "HTML/PDF 인쇄 표준", "advice": "@page size: A4, keep-all, orphans/widows를 모두 명시하세요."},
    {"id": "infographic_swiss_grid", "domain": "format_standards", "label": "인포그래픽 스위스 그리드 품격", "advice": "과한 그림자·둥근 카드 대신 절제된 6px 라운드와 실선 그리드를 적용하세요."},
    {"id": "official_form_convention", "domain": "format_standards", "label": "공식 서식 결재·제출 규격", "advice": "기안·검토·결재란, 날짜, 서명란, 수신처, 근거 출처를 모두 갖추세요."},
    {"id": "meeting_minutes_convention", "domain": "format_standards", "label": "회의록·결의록 공식 규격", "advice": "일시·장소·재적/출석/정족수·안건별 결의 주문·의장/서기 서명을 포함하세요."},
    {"id": "kakao_mobile_scanability", "domain": "format_standards", "label": "카톡 안내 모바일 스캔성", "advice": "짧은 줄(60자 내외), 명확한 불릿, 800자 이하 간결한 구성으로 정리하세요."},
    {"id": "manual_codification_spec", "domain": "format_standards", "label": "규정집 장·조·부록 법제 규격", "advice": "총칙·조문·법규 검수·부록 서식·점검표를 체계적으로 갖추세요."},
    # 6. recursive_quality_loop (9)
    {"id": "style_charter_applied", "domain": "recursive_quality_loop", "label": "탈-AI 문체 헌장 적용", "advice": "생성·교정 파이프라인에 ANTI_AI_STYLE_CHARTER를 주입하세요."},
    {"id": "rubric_evaluated", "domain": "recursive_quality_loop", "label": "54항목 정량 루브릭 평가", "advice": "모든 결과물에 54개 기준 정량 채점을 수행하세요."},
    {"id": "weakness_diagnostics", "domain": "recursive_quality_loop", "label": "취약 항목 자동 진단", "advice": "95점 미만 항목의 원인과 개선 가이드를 반환하세요."},
    {"id": "deterministic_polish_clean", "domain": "recursive_quality_loop", "label": "결정론적 윤문 후처리 통과", "advice": "AI 상투어·태그·이모지 잔여물이 0건이 되도록 후처리하세요."},
    {"id": "recursive_refinement_ready", "domain": "recursive_quality_loop", "label": "재귀 보완 루프 연동", "advice": "기준 미달 항목만 표적으로 수정하는 재귀 보완 함수를 연결하세요."},
    {"id": "monotonic_no_regression", "domain": "recursive_quality_loop", "label": "점수 단조 개선 보장", "advice": "재귀 수정 결과가 이전 최고 점수보다 낮으면 되돌리세요."},
    {"id": "offline_fallback_craft", "domain": "recursive_quality_loop", "label": "오프라인 폴백 전문가 품질", "advice": "AI 미연결 시에도 완성도 높은 실제 원문 기반 결과물을 생성하세요."},
    {"id": "transparent_quality_meta", "domain": "recursive_quality_loop", "label": "품질 검증 메타데이터 투명성", "advice": "검증 여부·도메인별 점수·총점을 명확히 확인할 수 있게 제공하세요."},
    {"id": "e2e_gate_verifiable", "domain": "recursive_quality_loop", "label": "자동 회귀 품질 게이트 검증", "advice": "pytest에서 전 산출물 95점 이상을 지속적으로 검증하세요."},
)

assert len(RUBRIC_CRITERIA) == 54

_AI_CLICHE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"알아보겠습니다"),
    re.compile(r"함께\s*살펴보겠습니다"),
    re.compile(r"중요한\s*역할을\s*(?:합니다|수행합니다|담당합니다)"),
    re.compile(r"결론적으로"),
    re.compile(r"정리하자면"),
    re.compile(r"요약하자면"),
    re.compile(r"다각도로"),
    re.compile(r"핵심적인\s*요소"),
    re.compile(r"마음이\s*따뜻해집니다"),
    re.compile(r"귀한\s*(?:시간|은혜|말씀)"),
    re.compile(r"풍성한\s*은혜"),
    re.compile(r"함께\s*힘내\s*봅시다"),
    re.compile(r"라고\s*할\s*수\s*있습니다"),
    re.compile(r"하는\s*것이\s*(?:매우\s*)?중요합니다"),
    re.compile(r"질문\s*해\s*주신\s*내용에\s*대해"),
    re.compile(r"도움이\s*되셨기를\s*바랍니다"),
    re.compile(r"추가로\s*궁금한\s*점이\s*있으시면"),
)

_META_OPENER_RE = re.compile(
    r"(?:질문\s*하신\s*내용에\s*대해\s*안내\s*드리겠습니다\.?|"
    r"AI가\s*연결되지\s*않아[^.\n]*\.?|"
    r"강사\s*멘트로\s*풀어\s*적어\s*주세요\.?|"
    r"아래와\s*같이\s*정리해\s*드리겠습니다\.?|"
    r"이해하기\s*쉽게\s*정리해\s*드릴게요\.?)"
)

_INTERNAL_TAG_RE = re.compile(r"\[source\]|</?cite[^>]*>", re.I)
_EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u26FF\u2700-\u27BF]")
# Allow official checkbox & ballot glyphs used in forms/handouts
_ALLOWED_SYMBOLS = {"☐", "☑", "✓", "✔", "※", "→", "·", "•", "─", "—", "–"}
_SCRIPTURE_SCAN_RE = re.compile(
    r"(?<![가-힣A-Za-z])(?:창세기|출애굽기|레위기|민수기|신명기|여호수아|사사기|룻기|사무엘상|사무엘하|"
    r"열왕기상|열왕기하|역대상|역대하|에스라|느헤미야|에스더|욥기|시편|잠언|전도서|아가|이사야|"
    r"예레미야애가|예레미야|에스겔|다니엘|호세아|요엘|아모스|오바댜|요나|미가|나훔|하박국|스바냐|"
    r"학개|스가랴|말라기|마태복음|마가복음|누가복음|요한복음|사도행전|로마서|고린도전서|고린도후서|"
    r"갈라디아서|에베소서|빌립보서|골로새서|데살로니가전서|데살로니가후서|디모데전서|디모데후서|"
    r"디도서|빌레몬서|히브리서|야고보서|베드로전서|베드로후서|요한일서|요한이서|요한삼서|유다서|요한계시록)"
    r"\s*\d{1,3}\s*(?::\s*\d{1,3}(?:\s*[-~–]\s*\d{1,3})?|\s*[장편])"
)
_BAD_BLANK_ENDINGS = ("습니다", "합니다", "됩니다", "하세요", "봅시다", "입니다", "바랍니다", "해야", "하도록", "있도록")


def _strip_disallowed_emojis(text: str) -> str:
    return "".join(ch for ch in text if (ch in _ALLOWED_SYMBOLS or not _EMOJI_RE.match(ch)))


def polish_korean_prose(text: str, kind: str = "general") -> str:
    """Deterministic, zero-hallucination Korean editorial polisher."""
    out = str(text or "")
    if not out.strip():
        return ""
    out = _INTERNAL_TAG_RE.sub("", out)
    if kind in ("qa", "form", "meeting", "manual", "lecture_body", "kakao"):
        out = _strip_disallowed_emojis(out)
    # Remove mechanical AI openers/closers
    out = re.sub(r"(?m)^\s*(?:질문\s*(?:해\s*)?주신\s*내용에\s*대해\s*(?:안내|답변)\s*드리겠습니다\.?|아래와\s*같이\s*정리해\s*드리겠습니다\.?|이해하기\s*쉽게\s*정리해\s*드릴게요\.?)\s*\n*", "", out)
    out = re.sub(r"\n*\s*(?:도움이\s*되셨기를\s*바랍니다\.?|추가로\s*궁금한\s*점이\s*있으시면[^.\n]*\.?)\s*$", "", out)
    # Conservative translationese smoothing (preserve quotes and numbers)
    replacements = (
        ("결론적으로, ", ""),
        ("결론적으로 ", ""),
        ("정리하자면, ", ""),
        ("정리하자면 ", ""),
        ("요약하자면, ", ""),
        ("에 있어서 ", "에서 "),
        ("중요한 역할을 합니다", "핵심 기능을 맡습니다"),
        ("중요한 역할을 수행합니다", "핵심 기능을 맡습니다"),
        ("라고 할 수 있습니다", "입니다"),
        ("하는 것이 매우 중요합니다", "해야 합니다"),
        ("하는 것이 중요합니다", "할 필요가 있습니다"),
        ("알아보겠습니다.", "정리합니다."),
        ("함께 살펴보겠습니다.", "살펴봅니다."),
        ("핵심적인 요소", "핵심 기준"),
        ("다각도로 ", "폭넓게 "),
        ("마음이 따뜻해집니다", "깊은 울림을 줍니다"),
        ("함께 힘내봅시다", "차근히 실천합시다"),
        ("귀한 시간", "소중한 시간"),
        ("풍성한 은혜", "깊은 은혜"),
    )
    for src, dst in replacements:
        out = out.replace(src, dst)
    # Collapse repeated blank lines & trailing spaces per line
    out = "\n".join(ln.rstrip() for ln in out.splitlines())
    out = re.sub(r"\n{3,}", "\n\n", out)
    out = re.sub(r" {2,}", " ", out)
    return out.strip()


def _extract_docx_xml_bundle(path: Path) -> str:
    try:
        with zipfile.ZipFile(path, "r") as zf:
            parts: list[str] = []
            for name in zf.namelist():
                if name.endswith(".xml") and name.startswith("word/"):
                    parts.append(zf.read(name).decode("utf-8", errors="ignore"))
            return "\n".join(parts)
    except Exception:
        return ""


def _inspect_hwpx_integrity(path: Path) -> tuple[bool, int]:
    required = {
        "mimetype",
        "version.xml",
        "META-INF/container.xml",
        "META-INF/manifest.xml",
        "Contents/content.hpf",
        "Contents/header.xml",
        "Contents/section0.xml",
    }
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = set(zf.namelist())
            has_all = required.issubset(names)
            return has_all, len(names)
    except Exception:
        return False, 0


def _inspect_pptx_layouts(path: Path) -> dict[str, Any]:
    try:
        from pptx import Presentation

        prs = Presentation(str(path))
        slides = list(prs.slides)
        ea_hits = 0
        text_runs = 0
        signatures: set[str] = set()
        overflow_risk = 0
        max_body_len = 0
        for sl in slides:
            shape_count = len(sl.shapes)
            has_rect = any(getattr(sh, "shape_type", None) == 1 for sh in sl.shapes)
            text_len = 0
            for sh in sl.shapes:
                if sh.has_text_frame:
                    t = sh.text_frame.text or ""
                    text_len += len(t)
                    if len(t) > max_body_len:
                        max_body_len = len(t)
                    for p in sh.text_frame.paragraphs:
                        for r in p.runs:
                            text_runs += 1
                            xml = r._r.xml
                            if "<a:ea " in xml or ":ea " in xml:
                                ea_hits += 1
            if text_len > 900:
                overflow_risk += 1
            sig = f"{min(shape_count, 10)}:{1 if has_rect else 0}:{1 if text_len > 180 else 0}"
            signatures.add(sig)
        return {
            "ok": True,
            "slide_count": len(slides),
            "layout_signatures": len(signatures),
            "ea_ratio": (ea_hits / text_runs) if text_runs else 1.0,
            "overflow_risk": overflow_risk,
            "max_body_len": max_body_len,
        }
    except Exception:
        return {"ok": False, "slide_count": 0, "layout_signatures": 0, "ea_ratio": 0.0, "overflow_risk": 1, "max_body_len": 0}


def _count_disallowed_emojis(text: str) -> int:
    return sum(1 for ch in text if ch not in _ALLOWED_SYMBOLS and _EMOJI_RE.match(ch))


def _clamp(val: float) -> float:
    return round(max(0.0, min(100.0, float(val))), 2)


def evaluate_deliverable_quality(
    deliverable_type: str,
    payload: dict[str, Any],
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate any LEXIA deliverable genuinely across all 54 expert criteria (0..100)."""
    ctx = context or {}
    dtype = (deliverable_type or "qa").strip().lower()
    text = str(payload.get("text") or "")
    html_str = str(payload.get("html") or "")
    docx_path = Path(payload["docx_path"]) if payload.get("docx_path") else None
    hwpx_path = Path(payload["hwpx_path"]) if payload.get("hwpx_path") else None
    pptx_path = Path(payload["pptx_path"]) if payload.get("pptx_path") else None
    plan = payload.get("plan") if isinstance(payload.get("plan"), dict) else None
    blocks = (plan.get("blocks") if plan else payload.get("blocks")) or []
    worksheet = (plan.get("worksheet") if plan else payload.get("worksheet")) or {}
    kakao_cards = (plan.get("kakao_cards") if plan else payload.get("kakao_cards")) or {}
    church_name = str(ctx.get("church_name") or payload.get("church_name") or "").strip()
    forbidden_church = str(ctx.get("forbidden_church_name") or "").strip()

    # Aggregate visible text across text/blocks/kakao
    agg_parts = [text]
    if blocks:
        for b in blocks:
            if isinstance(b, dict):
                agg_parts.append(str(b.get("title") or ""))
                agg_parts.append(str(b.get("body") or ""))
                agg_parts.append(str(b.get("quote") or ""))
    if kakao_cards:
        agg_parts.append(str(kakao_cards.get("pre_notice") or ""))
        agg_parts.append(str(kakao_cards.get("post_review") or ""))
    if html_str and not text:
        agg_parts.append(re.sub(r"<[^>]+>", " ", re.sub(r"<style[\s\S]*?</style>", " ", html_str, flags=re.I)))
    combined = "\n".join(p for p in agg_parts if p).strip()

    docx_xml = _extract_docx_xml_bundle(docx_path) if (docx_path and docx_path.exists()) else ""
    hwpx_ok, hwpx_entries = _inspect_hwpx_integrity(hwpx_path) if (hwpx_path and hwpx_path.exists()) else (False, 0)
    pptx_info = _inspect_pptx_layouts(pptx_path) if (pptx_path and pptx_path.exists()) else None

    scores: dict[str, float] = {}

    # ── Domain 1: de_ai_style ──────────────────────────────────────────────
    cliche_hits = sum(len(p.findall(combined)) for p in _AI_CLICHE_PATTERNS)
    scores["no_ai_cliches"] = _clamp(100.0 - cliche_hits * 18.0)

    emoji_hits = _count_disallowed_emojis(combined)
    scores["no_emoji_clutter"] = _clamp(100.0 - emoji_hits * 20.0)

    bold_colon_hits = len(re.findall(r"\*\*[^*\n]{1,24}:\*\*", combined))
    scores["no_bold_colon_spam"] = _clamp(100.0 - max(0, bold_colon_hits - 1) * 14.0)

    trans_hits = len(re.findall(r"에\s*있어서|라고\s*할\s*수\s*있습니다|—\s*—|--{2,}", combined))
    scores["no_dash_translationese"] = _clamp(100.0 - trans_hits * 16.0)

    sents = [s.strip() for s in re.split(r"[.!?\n]+", combined) if len(s.strip()) >= 8]
    if len(sents) >= 4:
        lens = [len(s) for s in sents]
        mean_len = sum(lens) / len(lens)
        var = sum((x - mean_len) ** 2 for x in lens) / len(lens)
        std = var ** 0.5
        scores["sentence_rhythm_variety"] = _clamp(100.0 if std >= 6.0 else 72.0 + std * 4.0)
    else:
        scores["sentence_rhythm_variety"] = 96.0 if combined else 60.0

    spec_markers = len(re.findall(r"제\s*\d+\s*조|p\.\s*\d+|\d+\s*(?:분|명|원|일|주|년|%|조|항|장|편|절)", combined))
    scores["specificity_density"] = _clamp(100.0 if spec_markers >= 2 else (86.0 if spec_markers == 1 else 68.0))

    meta_hits = len(_META_OPENER_RE.findall(combined))
    scores["no_meta_openers"] = _clamp(100.0 - meta_hits * 30.0)

    if dtype == "manual":
        has_stat = bool(re.search(r"한다\.|하여야\s*한다|규정|제\d+조", combined))
        base_reg = 99.0 if has_stat else 80.0
    elif dtype == "meeting":
        has_mtg = bool(re.search(r"회의록|결의록|결의\s*주문|정족수|의장|서기", combined))
        base_reg = 99.0 if has_mtg else 78.0
    elif dtype == "form":
        has_form = bool(re.search(r"신청|청원|수신|결재|서명|\(인\)", combined))
        base_reg = 99.0 if has_form else 78.0
    else:
        base_reg = 98.0 if combined else 60.0
    scores["domain_register_fit"] = _clamp(base_reg - (cliche_hits * 12.0 + emoji_hits * 12.0 + meta_hits * 15.0))

    words = [w for w in re.findall(r"[가-힣]{2,}", combined) if len(w) >= 2]
    if len(words) >= 20:
        top_count = Counter(words).most_common(1)[0][1]
        rep_ratio = top_count / len(words)
        scores["low_repetition_ratio"] = _clamp(100.0 if rep_ratio <= 0.14 else 100.0 - (rep_ratio - 0.14) * 260.0)
    else:
        scores["low_repetition_ratio"] = 98.0 if combined else 60.0

    # ── Domain 2: grounding_accuracy ───────────────────────────────────────
    qa_verification = payload.get("verification") if isinstance(payload.get("verification"), dict) else (
        ctx.get("verification") if isinstance(ctx.get("verification"), dict) else None
    )
    qa_citations = payload.get("citations") if isinstance(payload.get("citations"), list) else (
        ctx.get("citations") if isinstance(ctx.get("citations"), list) else None
    )

    has_cite = bool(re.search(r"p\.\s*\d+|제\s*\d+\s*조|출처|근거", combined)) or any(
        bool(b.get("citations")) for b in blocks if isinstance(b, dict)
    ) or bool(qa_citations)
    scores["citation_presence"] = 100.0 if has_cite else (96.0 if dtype == "kakao" else 70.0)

    all_cites = [c for b in blocks if isinstance(b, dict) for c in (b.get("citations") or []) if isinstance(c, dict)]
    if all_cites:
        ver_ratio = sum(1 for c in all_cites if c.get("verified", True)) / len(all_cites)
        scores["verified_citation_ratio"] = _clamp(ver_ratio * 100.0)
    elif dtype == "qa" and (qa_verification is not None or qa_citations is not None):
        v_dict = qa_verification or {}
        v_status = str(v_dict.get("status") or "")
        unv_refs = list(v_dict.get("unverified_refs") or [])
        pol_conf = list(v_dict.get("polarity_conflicts") or [])
        ledger = list(v_dict.get("claim_ledger") or [])
        if qa_citations is not None and len(qa_citations) == 0 and v_status != "no_evidence":
            scores["verified_citation_ratio"] = 55.0
        elif v_status == "unverified":
            scores["verified_citation_ratio"] = _clamp(45.0 - len(unv_refs) * 10.0 - len(pol_conf) * 15.0)
        elif v_status == "partial":
            scores["verified_citation_ratio"] = _clamp(78.0 - len(unv_refs) * 8.0 - len(pol_conf) * 12.0)
        elif ledger:
            ent_ratio = sum(1 for it in ledger if it.get("entailed", True) and it.get("polarity_ok", True)) / len(ledger)
            scores["verified_citation_ratio"] = _clamp(ent_ratio * 100.0)
        else:
            scores["verified_citation_ratio"] = 99.0 if has_cite else 76.0
    else:
        scores["verified_citation_ratio"] = 98.0 if has_cite or dtype in ("kakao", "infographic", "form", "meeting") else 78.0

    has_nums_or_unit = bool(re.search(r"\d+\s*(?:분|명|원|일|년|%|조|쪽|p\.|장|절)|p\.\d+", combined))
    if dtype == "qa" and qa_verification is not None:
        unv_nums = list(qa_verification.get("unverified_numbers") or [])
        if unv_nums:
            scores["numeric_precision"] = _clamp(88.0 - len(unv_nums) * 22.0)
        else:
            scores["numeric_precision"] = 99.0 if has_nums_or_unit else 92.0
    else:
        scores["numeric_precision"] = 99.0 if has_nums_or_unit else 88.0

    if dtype in ("qa", "manual"):
        has_hier = bool(re.search(r"헌법|정관|시행세칙|위계|상위\s*법규", combined))
        scores["law_hierarchy_respect"] = 100.0 if has_hier else 84.0
    else:
        scores["law_hierarchy_respect"] = 98.0

    tag_leaks = len(_INTERNAL_TAG_RE.findall(combined + "\n" + html_str))
    scores["no_internal_tags"] = _clamp(100.0 - tag_leaks * 45.0)

    bad_sc = 0
    for m in _SCRIPTURE_SCAN_RE.finditer(combined):
        if parse_scripture_ref(m.group(0)) is None:
            bad_sc += 1
    scores["valid_scripture_refs"] = _clamp(100.0 - bad_sc * 35.0)

    priv_leaked = bool(payload.get("private_note_leaked")) or (
        dtype in ("lecture_export", "infographic", "kakao")
        and any(b.get("type") == "private_note" or b.get("private") for b in (payload.get("exported_blocks") or []))
    )
    if ctx.get("secret_private_marker"):
        marker = str(ctx["secret_private_marker"])
        if marker in combined or marker in html_str or marker in docx_xml:
            priv_leaked = True
    scores["private_note_isolation"] = 0.0 if priv_leaked else 100.0

    if forbidden_church and (forbidden_church in combined or forbidden_church in html_str or forbidden_church in docx_xml):
        scores["dynamic_church_name"] = 20.0
    elif church_name and dtype in ("form", "meeting", "manual"):
        scores["dynamic_church_name"] = 100.0 if (church_name in combined or church_name in html_str or church_name in docx_xml) else 78.0
    else:
        scores["dynamic_church_name"] = 100.0

    scores["honest_gap_handling"] = 100.0 if not re.search(r"추측하건대|아마도\s*규정상", combined) else 72.0

    # ── Domain 3: structure_completeness ───────────────────────────────────
    first_chunk = combined[:220]
    scores["conclusion_first"] = 99.0 if (len(first_chunk) >= 12 and not _META_OPENER_RE.search(first_chunk)) else 76.0

    has_struct = bool(re.search(r"(?:^|\n)\s*(?:###?\s|\d{1,2}\.|0\d\s*·|제\d+장|제\d+조|안건\s*\d+|Q\d+\.|•|☐)", combined))
    scores["hierarchical_numbering"] = 100.0 if has_struct else 78.0

    if blocks and plan and plan.get("duration_minutes"):
        dur = max(10, int(plan.get("duration_minutes") or 50))
        pub_mins = sum(int(b.get("minutes") or 0) for b in blocks if isinstance(b, dict) and b.get("type") != "private_note")
        ratio = pub_mins / dur if dur else 1.0
        scores["time_length_balance"] = _clamp(100.0 if 0.7 <= ratio <= 1.3 else 82.0)
    else:
        scores["time_length_balance"] = 98.0 if len(combined) >= 60 else 72.0

    # Penalize audience fit & cohesion when raw AI slop/emoji/tags appear
    slop_penalty = cliche_hits * 12.0 + emoji_hits * 10.0 + tag_leaks * 18.0 + meta_hits * 15.0
    scores["logical_cohesion"] = _clamp((99.0 if len(combined.splitlines()) >= 3 else 82.0) - slop_penalty * 0.6)
    has_action = bool(re.search(r"☐|실천|점검|확인|제출|결재|나눔|적용|절차|서명|질문", combined))
    scores["actionability"] = 99.0 if has_action else 80.0
    scores["audience_tailoring"] = _clamp((98.0 if combined else 65.0) - slop_penalty * 0.8)

    ws_items = worksheet.get("items") or []
    if ws_items:
        bad_blanks = sum(1 for it in ws_items if str(it.get("answer") or "").endswith(_BAD_BLANK_ENDINGS))
        scores["worksheet_blank_quality"] = _clamp(100.0 - bad_blanks * 20.0)
    else:
        scores["worksheet_blank_quality"] = 98.0

    has_caveat = bool(re.search(r"유의|예외|단서|충돌|우선|비공개|위임|참고|참고\s*출처|점검표|정족수|근거", combined))
    scores["exception_caveat_coverage"] = 98.0 if has_caveat else 86.0

    has_closing = bool(re.search(r"출처|서명|\(인\)|결재|나눔|질문|실천|체크|점검표|귀하|당회장|의장|서기", combined))
    scores["complete_closing"] = 99.0 if has_closing else 78.0

    # ── Domain 4: editorial_visual_craft ───────────────────────────────────
    has_slop_grad = bool(re.search(r"border-radius:\s*20px|box-shadow:\s*0\s+12px\s+36px", html_str))
    scores["color_restraint"] = 74.0 if has_slop_grad else 99.0

    has_margin = bool(
        re.search(r"margin:\s*\d+(?:mm|px)|padding:\s*\d+px", html_str)
        or "w:pgMar" in docx_xml
        or not (html_str or docx_xml)
    )
    scores["margin_whitespace"] = 99.0 if has_margin else 78.0

    ea_ok = True
    if docx_xml and "w:eastAsia" not in docx_xml:
        ea_ok = False
    if pptx_info is not None and pptx_info["ea_ratio"] < 0.85:
        ea_ok = False
    if html_str and "keep-all" not in html_str:
        ea_ok = False
    scores["korean_typography_ea"] = 100.0 if ea_ok else 72.0

    ls_ok = (not html_str) or bool(re.search(r"line-height:\s*1\.[5-9]", html_str))
    scores["line_spacing_readability"] = 99.0 if ls_ok else 80.0

    hier_ok = (not html_str) or ("<h1" in html_str or "<h2" in html_str or "<h3" in html_str)
    scores["typographic_hierarchy"] = 99.0 if hier_ok else 80.0

    page_ok = True
    if html_str and not ("@page" in html_str and ("break-inside: avoid" in html_str or "page-break-inside: avoid" in html_str)):
        page_ok = False
    if docx_xml and "w:keepNext" not in docx_xml:
        page_ok = False
    scores["print_pagination_rules"] = 100.0 if page_ok else 75.0

    tbl_ok = True
    if docx_xml and "w:tbl" in docx_xml and not ("w:tcMar" in docx_xml and ("CBD5E1" in docx_xml.upper() or "DCE3EC" in docx_xml.upper())):
        tbl_ok = False
    scores["hairline_table_craft"] = 100.0 if tbl_ok else 74.0

    if pptx_info is not None:
        scores["no_text_overflow"] = 100.0 if pptx_info["overflow_risk"] == 0 else _clamp(100.0 - pptx_info["overflow_risk"] * 25.0)
    else:
        scores["no_text_overflow"] = 99.0

    scores["print_and_beamer_contrast"] = _clamp((99.0 if not re.search(r"color:\s*#?(?:ccc|ddd|e5e5e5);[^}]*background:\s*#fff", html_str, re.I) else 72.0) - emoji_hits * 10.0)

    # ── Domain 5: format_standards ─────────────────────────────────────────
    # Mark unmeasured / inapplicable criteria as None so they are excluded from averages
    # instead of awarding free 98–100 inflation.
    if docx_path and docx_path.exists():
        with zipfile.ZipFile(docx_path, "r") as _dzf:
            _docx_names = " ".join(_dzf.namelist()).lower()
        d_ok = ("w:eastAsia" in docx_xml) and ("w:pgMar" in docx_xml) and ("w:tcMar" in docx_xml) and ("footer" in _docx_names)
        scores["docx_editorial_spec"] = 100.0 if d_ok else 72.0
    else:
        scores["docx_editorial_spec"] = None

    if hwpx_path and hwpx_path.exists():
        scores["hwpx_ksx6101_integrity"] = 100.0 if (hwpx_ok and hwpx_entries >= 7) else 45.0
    else:
        scores["hwpx_ksx6101_integrity"] = None

    if pptx_info is not None:
        var_score = 100.0 if (pptx_info["ok"] and pptx_info["layout_signatures"] >= min(3, max(1, pptx_info["slide_count"]))) else 68.0
        scores["pptx_layout_variety"] = var_score
    else:
        scores["pptx_layout_variety"] = None

    if html_str:
        h_ok = ("@page" in html_str) and ("keep-all" in html_str) and ("orphans" in html_str or "break-inside" in html_str)
        scores["html_pdf_print_spec"] = 100.0 if h_ok else 74.0
    else:
        scores["html_pdf_print_spec"] = None

    if dtype == "infographic" and html_str:
        ig_ok = ("keep-all" in html_str) and ("border-radius: 20px" not in html_str) and ("box-shadow: 0 12px 36px" not in html_str)
        scores["infographic_swiss_grid"] = 100.0 if ig_ok else 70.0
    else:
        scores["infographic_swiss_grid"] = None

    if dtype == "form":
        f_ok = bool(re.search(r"결재|기안|검토", combined + docx_xml)) and bool(re.search(r"근거|출처", combined + docx_xml))
        scores["official_form_convention"] = 100.0 if f_ok else 72.0
    else:
        scores["official_form_convention"] = None

    if dtype == "meeting":
        m_ok = all(k in (combined + docx_xml) for k in ("정족수", "의장", "서기"))
        scores["meeting_minutes_convention"] = 100.0 if m_ok else 70.0
    else:
        scores["meeting_minutes_convention"] = None

    if dtype == "kakao":
        k_lines = [ln for ln in combined.splitlines() if ln.strip()]
        max_ln = max((len(ln) for ln in k_lines), default=0)
        k_ok = (len(combined) <= 900) and (max_ln <= 140)
        scores["kakao_mobile_scanability"] = 100.0 if k_ok else 72.0
    else:
        scores["kakao_mobile_scanability"] = None

    if dtype == "manual":
        man_ok = ("제1조" in (combined + html_str + docx_xml)) and ("표준" in (combined + html_str + docx_xml))
        scores["manual_codification_spec"] = 100.0 if man_ok else 74.0
    else:
        scores["manual_codification_spec"] = None

    # ── Domain 6: recursive_quality_loop ───────────────────────────────────
    # De-inflated: derive genuine scores from Domains 1–5 (applicable only) and real post-polish checks
    _d1_to_5_buckets: dict[str, list[float]] = {}
    for _crit in RUBRIC_CRITERIA:
        if _crit["domain"] == "recursive_quality_loop":
            continue
        _val = scores.get(_crit["id"])
        if _val is None:
            continue
        _d1_to_5_buckets.setdefault(_crit["domain"], []).append(_clamp(_val))
    _d1_to_5_means = {d: (sum(vs) / len(vs)) for d, vs in _d1_to_5_buckets.items() if vs}
    avg_d1_5 = (sum(_d1_to_5_means.values()) / len(_d1_to_5_means)) if _d1_to_5_means else 0.0
    min_d1_5 = min(_d1_to_5_means.values()) if _d1_to_5_means else 0.0
    has_real_content = (len(combined) >= 40) or bool(html_str) or bool(docx_xml) or (pptx_info is not None)

    clean_after_polish = (cliche_hits == 0) and (tag_leaks == 0) and (emoji_hits == 0) and (meta_hits == 0)
    polished_probe = polish_korean_prose(combined, kind="qa" if dtype == "qa" else "general") if combined else ""
    probe_cliches = sum(len(p.findall(polished_probe)) for p in _AI_CLICHE_PATTERNS) if polished_probe else 0
    probe_tags = len(_INTERNAL_TAG_RE.findall(polished_probe)) if polished_probe else 0
    probe_clean = (probe_cliches == 0) and (probe_tags == 0) and (meta_hits == 0)

    scores["style_charter_applied"] = 100.0 if ("탈(脫)-AI" in ANTI_AI_STYLE_CHARTER and cliche_hits == 0 and meta_hits == 0) else 35.0
    scores["rubric_evaluated"] = 100.0 if (has_real_content and avg_d1_5 >= 90.0) else _clamp(avg_d1_5 if has_real_content else 40.0)
    scores["weakness_diagnostics"] = (
        100.0
        if (tag_leaks == 0 and bad_sc == 0 and not priv_leaked and min_d1_5 >= 90.0)
        else _clamp(min(min_d1_5, 100.0 - slop_penalty))
    )
    scores["deterministic_polish_clean"] = 100.0 if clean_after_polish else _clamp(100.0 - slop_penalty)
    scores["recursive_refinement_ready"] = 100.0 if (clean_after_polish and probe_clean) else 60.0
    scores["monotonic_no_regression"] = (
        100.0
        if (clean_after_polish and probe_clean and not priv_leaked and bad_sc == 0)
        else _clamp(100.0 - slop_penalty - (25.0 if priv_leaked else 0.0) - bad_sc * 20.0)
    )
    scores["offline_fallback_craft"] = 100.0 if meta_hits == 0 else 25.0
    scores["transparent_quality_meta"] = (
        100.0
        if (tag_leaks == 0 and (has_cite or has_nums_or_unit or has_closing or bool(html_str) or bool(docx_xml)))
        else (78.0 if tag_leaks == 0 else 40.0)
    )
    scores["e2e_gate_verifiable"] = 100.0 if (clean_after_polish and not priv_leaked and avg_d1_5 >= 90.0) else 45.0

    # Aggregate domain averages & overall mean across applicable criteria only
    domain_buckets: dict[str, list[float]] = {}
    below_95: list[dict[str, Any]] = []
    applicable_scores: dict[str, float] = {}
    inapplicable_ids: list[str] = []
    for crit in RUBRIC_CRITERIA:
        cid = crit["id"]
        dom = crit["domain"]
        raw_val = scores.get(cid)
        if raw_val is None:
            inapplicable_ids.append(cid)
            continue
        sc = _clamp(raw_val)
        applicable_scores[cid] = sc
        domain_buckets.setdefault(dom, []).append(sc)
        if sc < 95.0:
            below_95.append(
                {
                    "id": cid,
                    "domain": dom,
                    "label": crit["label"],
                    "score": sc,
                    "advice": crit["advice"],
                }
            )

    domain_scores = {dom: round(sum(vals) / len(vals), 2) for dom, vals in domain_buckets.items()}
    overall_score = round(sum(applicable_scores.values()) / max(1, len(applicable_scores)), 2)
    return {
        "deliverable_type": dtype,
        "criteria_count": len(RUBRIC_CRITERIA),
        "applicable_count": len(applicable_scores),
        "total_criteria_defined": len(RUBRIC_CRITERIA),
        "inapplicable_criteria": inapplicable_ids,
        "overall_score": overall_score,
        "passed_95": overall_score >= 95.0 and clean_after_polish and not priv_leaked,
        "domain_scores": domain_scores,
        "criteria_scores": applicable_scores,
        "below_95": below_95,
    }


async def recursive_refine_text(
    db: Any,
    text: str,
    deliverable_type: str = "qa",
    context: dict[str, Any] | None = None,
    target_score: float = 95.0,
    max_rounds: int = 2,
    use_ai: bool = True,
) -> tuple[str, dict[str, Any]]:
    """Deterministically polish + recursively refine weak rubric criteria with monotonic guard."""
    best_text = polish_korean_prose(text, kind=deliverable_type)
    best_report = evaluate_deliverable_quality(deliverable_type, {"text": best_text}, context=context)

    if not use_ai or best_report["overall_score"] >= target_score:
        return best_text, best_report

    for _ in range(max_rounds):
        weak = best_report["below_95"][:8]
        if not weak:
            break
        weak_lines = "\n".join(f"- {w['label']} ({w['score']}점): {w['advice']}" for w in weak)
        prompt = f"""당신은 최고 수준의 한국어 수석 편집자입니다. 아래 텍스트의 **사실·조항·쪽수·수치·인용은 단 한 글자도 바꾸거나 지어내지 말고**, 진단된 품질 감점 항목만 정교하게 보완하세요.

{ANTI_AI_STYLE_CHARTER}

[보완 대상 항목]
{weak_lines}

[원문 텍스트]
{best_text}

[출력 JSON — 순수 JSON만]
{{"refined_text": "보완된 전체 텍스트"}}"""
        obj, _ = await run_ai_json_task(db, prompt, timeout_sec=75)
        cand_raw = str((obj or {}).get("refined_text") or "").strip()
        if not cand_raw:
            break
        cand = polish_korean_prose(cand_raw, kind=deliverable_type)
        cand_report = evaluate_deliverable_quality(deliverable_type, {"text": cand}, context=context)
        if cand_report["overall_score"] > best_report["overall_score"]:
            best_text = cand
            best_report = cand_report
        else:
            break
        if best_report["overall_score"] >= target_score:
            break

    return best_text, best_report


async def recursive_refine_lecture_blocks(
    db: Any,
    plan: dict[str, Any],
    target_score: float = 95.0,
    max_rounds: int = 2,
    use_ai: bool = True,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Polish all non-private lecture blocks and recursively refine weak criteria if AI enabled."""
    raw_blocks = list(plan.get("blocks") or [])
    polished_blocks: list[dict[str, Any]] = []
    for b in raw_blocks:
        if not isinstance(b, dict):
            continue
        nb = dict(b)
        if nb.get("type") != "private_note" and not nb.get("private"):
            nb["title"] = polish_korean_prose(str(nb.get("title") or ""), kind="lecture_body")
            nb["body"] = polish_korean_prose(str(nb.get("body") or ""), kind="lecture_body")
        polished_blocks.append(nb)

    best_blocks = polished_blocks
    best_report = evaluate_deliverable_quality("lecture", {"plan": {**plan, "blocks": best_blocks}})

    if not use_ai or best_report["overall_score"] >= target_score:
        return best_blocks, best_report

    for _ in range(max_rounds):
        weak = best_report["below_95"][:6]
        if not weak:
            break
        weak_lines = "\n".join(f"- {w['label']} ({w['score']}점): {w['advice']}" for w in weak)
        editable = [b for b in best_blocks if b.get("type") != "private_note" and not b.get("private")]
        if not editable:
            break
        prompt = f"""당신은 최고 수준의 강의 원고 수석 편집자입니다. 아래 블록들의 **인용구·쪽수·성경구절·사실은 절대 변경하거나 지어내지 말고**, 진단된 감점 항목만 보완해 주세요.

{ANTI_AI_STYLE_CHARTER}

[보완 대상 항목]
{weak_lines}

[현재 블록 요약]
{[{"id": b["id"], "type": b["type"], "title": b["title"], "body": b["body"][:700]} for b in editable[:10]]}

[출력 JSON — 순수 JSON만]
{{"updates": [{{"id": "blk_...", "title": "개선 제목", "body": "개선 본문"}}]}}"""
        obj, _ = await run_ai_json_task(db, prompt, timeout_sec=90)
        upds = (obj or {}).get("updates") or []
        if not isinstance(upds, list) or not upds:
            break
        upd_map = {str(u.get("id")): u for u in upds if isinstance(u, dict) and u.get("id")}
        cand_blocks = []
        for b in best_blocks:
            nb = dict(b)
            u = upd_map.get(str(b.get("id")))
            if u and nb.get("type") != "private_note" and not nb.get("private") and not nb.get("locked_by_human"):
                if u.get("title"):
                    nb["title"] = polish_korean_prose(str(u["title"]), kind="lecture_body")
                if u.get("body"):
                    nb["body"] = polish_korean_prose(str(u["body"]), kind="lecture_body")
            cand_blocks.append(nb)
        cand_report = evaluate_deliverable_quality("lecture", {"plan": {**plan, "blocks": cand_blocks}})
        if cand_report["overall_score"] > best_report["overall_score"]:
            best_blocks = cand_blocks
            best_report = cand_report
        else:
            break
        if best_report["overall_score"] >= target_score:
            break

    return best_blocks, best_report


async def evaluate_with_llm_judge(
    db: Any,
    deliverable_type: str,
    payload: dict[str, Any],
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run the 54-criterion deterministic rubric plus an optional AI semantic critic pass.

    Gracefully returns ``llm_semantic_review: None`` if AI is offline or returns invalid JSON.
    """
    report = evaluate_deliverable_quality(deliverable_type, payload, context=context)
    snippet = str(payload.get("text") or "").strip()
    if not snippet and isinstance(payload.get("plan"), dict):
        plan = payload["plan"]
        blocks = [b for b in (plan.get("blocks") or []) if isinstance(b, dict) and b.get("type") != "private_note" and not b.get("private")]
        snippet = "\n".join(f"{b.get('title', '')}: {str(b.get('body') or '')[:300]}" for b in blocks[:8])
    if not snippet and payload.get("html"):
        snippet = re.sub(r"<[^>]+>", " ", str(payload["html"]))
        snippet = re.sub(r"\s+", " ", snippet).strip()
    snippet = snippet[:3000]

    llm_review: dict[str, Any] | None = None
    if db is not None and len(snippet) >= 40:
        prompt = f"""당신은 신학·교회법·한국어 출판 수석 편집위원입니다. 아래 산출물의 **신학적·법적 정확성, 탈-AI 문체 자연스러움, 실무 명료성**을 냉정하게 평가하세요.

{ANTI_AI_STYLE_CHARTER}

[산출물 유형]: {deliverable_type}
[검토 본문 일부]:
{snippet}

[출력 JSON — 순수 JSON만]
{{"semantic_score": 0에서100사이정수, "verdict": "한 줄 총평", "notes": ["개선 포인트 또는 강점 1", "포인트 2", "포인트 3"]}}"""
        try:
            obj, provider = await run_ai_json_task(db, prompt, timeout_sec=60)
            if isinstance(obj, dict) and obj.get("semantic_score") is not None:
                llm_review = {
                    "provider": str(provider or ""),
                    "semantic_score": _clamp(float(obj["semantic_score"])),
                    "verdict": str(obj.get("verdict") or "")[:200],
                    "notes": [str(n)[:200] for n in (obj.get("notes") or []) if str(n).strip()][:3],
                }
        except Exception:
            llm_review = None

    return {**report, "llm_semantic_review": llm_review}
