from __future__ import annotations

import json
import re
from typing import Any

from core.config import DEFAULT_HIERARCHY, DEFAULT_NOTEBOOK_ID
from core.database import Database, append_sync_log

PROFILE_SETTING_KEY = "church_profile_json"

DEFAULT_CHURCH_PROFILE: dict[str, Any] = {
    "church_name": "목포사랑의교회",
    "app_title": "LEXIA (렉시아)",
    "denomination": "대한예수교장로회",
    "short_mark": "LEXIA",
    "primary_color": "#0f4c81",
    "tagline": "말씀·텍스트(Lexis) + 공간(-ia) — 문서와 책에서 지혜를 길어 올리는 지능형 작업실",
    "hierarchy": DEFAULT_HIERARCHY,
    "departments": [
        "예배선교부",
        "교육선교부",
        "목양사역선교부",
        "장학선교부",
        "세계선교부",
        "사회봉사부",
        "재단관리부",
        "차량관리부",
        "주방관리부",
        "재정부",
        "신혼·청년사역국",
        "행정사무국",
    ],
    "approval_slots": ["담당자", "부장", "지도교역자", "당회장"],
    "discipleship_tracks": [
        "새가족반",
        "행복아카데미 (확신의 삶)",
        "예수제자대학",
        "셀사역자·지체지기 훈련",
    ],
}


def _sanitize_hex(color: str) -> str:
    c = (color or "").strip()
    if re.match(r"^#[0-9a-fA-F]{6}$", c):
        return c.lower()
    return "#0f4c81"


def build_system_rules_from_profile(profile: dict[str, Any]) -> str:
    church = str(profile.get("church_name") or "교회").strip()
    hier = profile.get("hierarchy") or DEFAULT_HIERARCHY
    h_lines = []
    for idx, item in enumerate(hier, start=1):
        lbl = str(item.get("label") or item.get("key") or f"규정 {idx}").strip()
        cat = str(item.get("category") or "").strip()
        h_lines.append(f"{idx}. {lbl}" + (f" ({cat})" if cat else ""))
    hier_block = "\n".join(h_lines)
    return (
        f"당신은 {church} 교역자와 행정팀을 돕는 '교회 법규·행정 근거 전용 AI'입니다.\n"
        "반드시 제공된 [근거 자료]에 있는 내용만을 토대로 답변하세요.\n\n"
        f"[문서 법규 위계 및 역할]\n{hier_block}\n\n"
        "[핵심 원칙]\n"
        '1. 근거 없는 추측 절대 금지: [근거 자료]에서 답을 뒷받침할 내용을 찾을 수 없으면 지어내지 말고 반드시 "제공된 자료에서 해당 정보를 찾을 수 없습니다."라고 명확히 답하세요.\n'
        "2. 실무적 명확성: 근거가 있다면 질문 상황에 맞게 핵심을 정리하고 관련 법규 간 연결까지 안내하세요.\n"
        "3. 출처 정확성: 모든 핵심 설명에는 반드시 정확한 출처([문서명] 장·조 또는 페이지)를 밝히세요.\n"
        "4. 가독성: 번호(1., 2.)나 항/호(①, ②)가 나오면 반드시 줄을 바꾸어 정리하세요.\n"
        "5. 태그 금지: [source], <cite> 같은 시스템 내부 태그를 출력하지 마세요.\n"
    )


def load_church_profile(db: Database) -> dict[str, Any]:
    raw = db.get_setting(PROFILE_SETTING_KEY, "")
    merged = json.loads(json.dumps(DEFAULT_CHURCH_PROFILE, ensure_ascii=False))
    if raw:
        try:
            saved = json.loads(raw)
            if isinstance(saved, dict):
                for k in merged:
                    if k in saved and saved[k] is not None:
                        merged[k] = saved[k]
        except Exception:
            pass
    merged["primary_color"] = _sanitize_hex(str(merged.get("primary_color") or "#0f4c81"))
    return merged


def save_church_profile(
    db: Database,
    payload: dict[str, Any],
    sync_default_notebook: bool = True,
) -> dict[str, Any]:
    current = load_church_profile(db)
    for key in (
        "church_name",
        "app_title",
        "denomination",
        "short_mark",
        "primary_color",
        "tagline",
        "hierarchy",
        "departments",
        "approval_slots",
        "discipleship_tracks",
    ):
        if key in payload and payload[key] is not None:
            current[key] = payload[key]

    current["church_name"] = str(current.get("church_name") or "목포사랑의교회").strip()[:60]
    current["app_title"] = str(current.get("app_title") or f"{current['church_name']} 행정Q&A").strip()[:80]
    current["denomination"] = str(current.get("denomination") or "").strip()[:80]
    current["short_mark"] = str(current.get("short_mark") or current["church_name"][:4]).strip()[:12]
    current["primary_color"] = _sanitize_hex(str(current.get("primary_color") or "#0f4c81"))
    current["tagline"] = str(current.get("tagline") or "").strip()[:160]

    for list_key in ("departments", "approval_slots", "discipleship_tracks"):
        vals = current.get(list_key) or []
        if isinstance(vals, list):
            current[list_key] = [str(x).strip() for x in vals if str(x).strip()][:30]

    if isinstance(current.get("hierarchy"), list):
        clean_h = []
        for idx, item in enumerate(current["hierarchy"][:12]):
            if isinstance(item, dict) and (item.get("label") or item.get("key")):
                clean_h.append(
                    {
                        "key": str(item.get("key") or item.get("label"))[:40],
                        "label": str(item.get("label") or item.get("key"))[:80],
                        "priority": max(1, min(100, int(item.get("priority") or (100 - idx * 10)))),
                        "category": str(item.get("category") or "규정")[:40],
                    }
                )
        if clean_h:
            current["hierarchy"] = clean_h

    db.set_setting(PROFILE_SETTING_KEY, json.dumps(current, ensure_ascii=False))
    with db.write_tx() as conn:
        append_sync_log(conn, "global", "church_profile", "default", "update", {"church_name": current["church_name"]})

    if sync_default_notebook:
        nb = db.get_notebook(DEFAULT_NOTEBOOK_ID)
        if nb:
            db.update_notebook(
                DEFAULT_NOTEBOOK_ID,
                name=f"{current['church_name']} 법규·행정",
                system_rules=build_system_rules_from_profile(current),
            )
    return current


def reset_church_profile(db: Database) -> dict[str, Any]:
    return save_church_profile(db, DEFAULT_CHURCH_PROFILE, sync_default_notebook=True)
