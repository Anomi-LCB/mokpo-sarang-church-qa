from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from core.config import DEFAULT_NOTEBOOK_ID
from core.database import Database
from core.studio_ai import (
    STUDIO_CUSTOMIZE_PRESETS,
    enhance_studio_artifact_with_ai,
    export_artifact_quiz_html,
    get_studio_customize_meta,
)
from core.studio_generator import STUDIO_ARTIFACT_TYPES, generate_studio_artifact
from server.main import create_app


def _seed_db(db_path: Path) -> Database:
    db = Database(db_path)
    if not db.get_notebook(DEFAULT_NOTEBOOK_ID):
        db.create_notebook(DEFAULT_NOTEBOOK_ID, "목포사랑의교회")
    items = [
        (12, "제10조 장로의 자격", "제1편 > 제10조", "장로는 만 40세 이상 65세 이하로 무흠 세례교인 5년 이상 경과자여야 하며 공동의회에서 투표수 3분의 2 이상 득표로 선출한다."),
        (25, "제22조 당회 의결", "제2편 > 제22조", "당회는 재적 과반수 출석과 출석 과반수 찬성으로 주요 행정 안건을 의결하며, 회의록은 7일 이내 서기가 정리하여 영구 보존하여야 한다."),
        (38, "제31조 재정 감사", "제3편 > 제31조", "감사는 매년 1회 이상 정기 감사를 실시하고 감사 결과를 정리하여 제직회 및 공동의회에 30일 이내 공식 보고하여야 한다."),
        (50, "제40조 징계 절차", "제4편 > 제40조", "치리회는 모든 심리 과정에서 당사자에게 소명 기회를 반드시 부여해야 하며, 당사자는 통보 후 14일 이내 이의를 제기할 수 있다."),
    ]
    db.upsert_document(
        {
            "id": "doc_const",
            "notebook_id": DEFAULT_NOTEBOOK_ID,
            "title": "총회헌법",
            "original_filename": "const.txt",
            "stored_path": "",
            "file_type": "txt",
            "category": "교단 헌법",
            "priority": 100,
            "page_count": 50,
            "ocr_pages": 0,
            "total_chars": sum(len(x[3]) for x in items),
            "status": "ready",
            "error_msg": "",
        }
    )
    db.replace_document_content(
        "doc_const",
        DEFAULT_NOTEBOOK_ID,
        [{"page_no": p, "text": txt, "is_ocr": False, "has_table": False, "has_form": False} for p, _, _, txt in items],
        [
            {
                "page_start": p,
                "page_end": p,
                "heading": hd,
                "section_path": sp,
                "content": txt,
                "parent_key": "",
                "context_header": f"[총회헌법 | {hd}]",
                "parent_content": "",
                "chunk_type": "clause",
            }
            for p, hd, sp, txt in items
        ],
    )
    return db


def _login(client: TestClient) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"pin": "0000", "label": "관리자", "client_id": "t_v13"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_customize_meta_covers_all_9_studio_types(tmp_path: Path) -> None:
    db = _seed_db(tmp_path / "meta.db")
    for info in STUDIO_ARTIFACT_TYPES:
        aid = info["id"]
        assert aid in STUDIO_CUSTOMIZE_PRESETS
        meta = get_studio_customize_meta(db, DEFAULT_NOTEBOOK_ID, aid, ["doc_const"])
        assert len(meta["formats"]) == 3
        assert len(meta["tones"]) >= 2
        assert len(meta["lengths"]) == 3
        assert len(meta["suggested_topics"]) >= 3
        assert len(meta["sources"]) == 1 and meta["sources"][0]["selected"] is True
        assert meta["ai_status"]["offline_fallback_ready"] is True


def test_phase1_offline_briefing_abc_progressive_faq_and_flip_quiz_html(tmp_path: Path) -> None:
    db = _seed_db(tmp_path / "offline.db")

    br = generate_studio_artifact(db, DEFAULT_NOTEBOOK_ID, "briefing", ["doc_const"], "장로", "", "테스터", False)
    variants = br["payload"]["variants"]
    assert [v["key"] for v in variants] == ["A", "B", "C"]
    assert all(v["headline"] and v["sections"] for v in variants)

    fq = generate_studio_artifact(db, DEFAULT_NOTEBOOK_ID, "faq", ["doc_const"], "", "", "테스터", False)
    stages = fq["payload"]["stages"]
    assert len(stages) >= 2
    assert len(fq["payload"]["faqs"]) >= 3

    sg = generate_studio_artifact(db, DEFAULT_NOTEBOOK_ID, "study_guide", ["doc_const"], "", "", "테스터", False)
    cards = sg["payload"]["cards"]
    assert len(cards) >= 3
    html_bytes = export_artifact_quiz_html(sg)
    html_str = html_bytes.decode("utf-8")
    assert "rotateY(180deg)" in html_str
    assert "perspective: 1400px" in html_str
    assert "클릭하여 정답 확인" in html_str
    assert "Sparkles" not in html_str


def test_ai_enhancement_clamps_invalid_citations(tmp_path: Path) -> None:
    db = _seed_db(tmp_path / "ai.db")
    br = generate_studio_artifact(db, DEFAULT_NOTEBOOK_ID, "briefing", ["doc_const"], "장로", "", "테스터", False)

    fake_ai = {
        "variants": [
            {
                "key": "A",
                "label": "임원 보고안",
                "setting_tag": "5분",
                "audience": "당회",
                "headline": "장로 선출 및 의결 핵심 기준 확정",
                "opening": "상위 헌법 기준을 확인했습니다.",
                "sections": [
                    {"heading": "선출 기준", "bullets": ["투표수 3분의 2 이상"], "cite_indices": [999, 1]}
                ],
                "closing_action": "적용 여부를 의결해 주세요.",
                "one_liner": "핵심 1줄",
            },
            {
                "key": "B",
                "label": "공유안",
                "setting_tag": "10분",
                "audience": "제직회",
                "headline": "함께 보는 장로 선출 원리",
                "opening": "배경을 쉽게 설명합니다.",
                "sections": [{"heading": "배경", "bullets": ["헌법 제10조"], "cite_indices": [1]}],
                "closing_action": "질문은 담당자에게",
                "one_liner": "공유 1줄",
            },
        ]
    }
    with patch("core.studio_ai.run_ai_json_task", new=AsyncMock(return_value=(fake_ai, "gemini_api"))):
        enriched = asyncio.run(
            enhance_studio_artifact_with_ai(db, br, {"format_id": "abc_all", "tone": "정중한 공식체"})
        )
    assert enriched["mode"] == "ai:gemini_api"
    cites = enriched["payload"]["variants"][0]["sections"][0]["citations"]
    assert all(c["doc_id"] == "doc_const" for c in cites)


def test_studio_phase1_api_endpoints(tmp_path: Path) -> None:
    db_path = tmp_path / "api_v13.db"
    _seed_db(db_path)
    app = create_app(db_path=db_path)
    with TestClient(app) as client:
        headers = _login(client)
        meta_r = client.get(
            "/api/studio/customize-meta",
            params={"notebook_id": DEFAULT_NOTEBOOK_ID, "artifact_type": "study_guide", "doc_ids": "doc_const"},
            headers=headers,
        )
        assert meta_r.status_code == 200, meta_r.text
        assert len(meta_r.json()["formats"]) == 3

        gen_r = client.post(
            "/api/studio/generate",
            headers=headers,
            json={
                "notebook_id": DEFAULT_NOTEBOOK_ID,
                "artifact_type": "study_guide",
                "doc_ids": ["doc_const"],
                "use_ai": False,
                "options": {"format_id": "flip_cards", "tone": "친근한 설명체", "length": "기본값"},
            },
        )
        assert gen_r.status_code == 200, gen_r.text
        art_id = gen_r.json()["artifact"]["id"]

        exp_r = client.get(f"/api/studio/artifacts/{art_id}/export/html", headers=headers)
        assert exp_r.status_code == 200, exp_r.text
        assert "text/html" in exp_r.headers["content-type"]
        assert "rotateY(180deg)" in exp_r.text
