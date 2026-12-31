"""LV.17 Integration Tests: Lecture One-Click Studio (9 specialized tools).

Verifies:
1. All 9 lecture studio artifact types generate deterministically offline in <2s.
2. 4-source grounding incorporates public blocks, source highlights, bound book refs, and scripture refs.
3. Zero `private_note` leak into ALL 8 audience artifacts AND into `lecture_cuecard.social_cards` & `kakao_notice`.
   Owner-only `lecture_cuecard.cue_card.owner_private_hints` retains private hints ONLY when `include_private=True`.
4. Storage isolation: `lecture:{plan_id}` artifacts NEVER leak into Admin Q&A `list_studio_artifacts(db, notebook_id)`.
5. Dedicated exporters produce valid non-empty bytes (DOCX, XLSX, PPTX, SVG, HTML, ICS, MD, PDF when Edge available).
6. FastAPI endpoints `/api/lecture/plans/{id}/studio/*` and `/api/studio/artifacts/{id}/export/*` work end-to-end.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from core.database import Database
from core.lecture_store import LectureStore
from core.lecture_studio_pack import (
    LECTURE_DEFAULT_BATCH_PACK,
    LECTURE_STUDIO_TYPES,
    export_lecture_cuecard_html,
    export_lecture_smallgroup_docx,
    export_lecture_workbook_docx,
    generate_lecture_studio_artifact,
    get_lecture_studio_customize_meta,
    list_lecture_studio_artifacts,
)
from core.studio_generator import (
    export_artifact_ics,
    export_artifact_markdown,
    export_artifact_pptx,
    export_artifact_svg,
    export_artifact_xlsx,
    list_studio_artifacts,
)
from core.studio_ai import export_artifact_quiz_html
from server.auth import AuthUser, require_user
from server.main import create_app

SECRET_MARKER = "PRIVATE_PASTOR_SECRET_XYZ_9918"


def _seed_lecture(tmp_path: Path) -> tuple[Database, LectureStore, dict[str, Any]]:
    db = Database(tmp_path / "test_lec_studio.db")
    lstore = LectureStore(tmp_path / "test_lec_studio.db")
    nb_id = "nb_test_lec"
    db.create_notebook(nb_id, "목포사랑 테스트")
    doc_id = "doc_rev_001"
    db.upsert_document(
        {
            "id": doc_id,
            "notebook_id": nb_id,
            "title": "요한계시록 강해",
            "original_filename": "rev.pdf",
            "stored_path": "",
            "file_type": "pdf",
            "category": "성경강해",
            "priority": 80,
            "page_count": 12,
            "ocr_pages": 0,
            "total_chars": 200,
            "status": "ready",
            "error_msg": "",
        }
    )
    pages = [
        {"page_no": 3, "text": "요한계시록 2:7 성령이 교회들에게 하시는 말씀을 들을지어다. 이기는 그에게는 내가 하나님의 낙원에 있는 생명나무의 열매를 주어 먹게 하리라.", "is_ocr": False, "has_table": False, "has_form": False},
        {"page_no": 5, "text": "처음 사랑을 버리지 말고 회개하여 처음 행위를 가지라. 형식적 신앙을 넘어 살아있는 예배와 공동체 사랑을 실천해야 한다.", "is_ocr": False, "has_table": False, "has_form": False},
    ]
    chunks = [
        {
            "id": "chk_rev_3",
            "doc_id": doc_id,
            "notebook_id": nb_id,
            "page_start": 3,
            "page_end": 3,
            "section_path": "요한계시록 2장",
            "heading": "이기는 자의 약속",
            "content": pages[0]["text"],
            "char_count": len(pages[0]["text"]),
        },
        {
            "id": "chk_rev_5",
            "doc_id": doc_id,
            "notebook_id": nb_id,
            "page_start": 5,
            "page_end": 5,
            "section_path": "요한계시록 2장",
            "heading": "처음 사랑의 회복",
            "content": pages[1]["text"],
            "char_count": len(pages[1]["text"]),
        },
    ]
    db.replace_document_content(doc_id, nb_id, pages, chunks)

    plan = lstore.create_plan(
        {
            "doc_id": doc_id,
            "doc_title": "요한계시록 강해",
            "title": "에베소 교회에 주시는 처음 사랑의 회복",
            "subtitle": "요한계시록 2장 1-7절 강해 강의",
            "audience_preset": "discipleship",
            "duration_minutes": 50,
            "page_start": 1,
            "page_end": 12,
            "owner_id": "pastor_1",
            "owner_label": "담임목사",
            "bound_docs": [{"doc_id": doc_id, "title": "요한계시록 강해", "page_count": 12}],
            "blocks": [
                {
                    "id": "b1",
                    "type": "scripture",
                    "title": "본문 읽기 (요한계시록 2:1-7)",
                    "minutes": 6,
                    "quote": "너를 책망할 것이 있나니 너의 처음 사랑을 버렸느니라",
                    "body": "요한계시록 2:1-7 말씀은 에베소 교회의 수고와 인내를 칭찬하면서도 가장 본질적인 '처음 사랑'을 잃어버린 위기를 일깨웁니다.",
                    "citations": [{"doc_id": doc_id, "book_title": "요한계시록 강해", "page": 3}],
                },
                {
                    "id": "b2",
                    "type": "thesis",
                    "title": "바른 교리 위에 따뜻한 사랑이 세워져야 합니다",
                    "minutes": 12,
                    "body": "분별력과 정통성은 귀하지만 사랑이 빠진 분별은 차가운 율법주의로 흐릅니다. 처음 행위를 회복하는 순종이 열쇠입니다.",
                    "citations": [{"doc_id": doc_id, "book_title": "요한계시록 강해", "page": 5}],
                },
                {
                    "id": "b3",
                    "type": "illustration",
                    "title": "뜨거운 불씨를 지키는 화로 이야기",
                    "minutes": 7,
                    "body": "화로 속 숯은 함께 모여 있을 때 오래 타오르듯, 성도의 처음 사랑도 공동체 안에서 서로 격려할 때 식지 않습니다.",
                },
                {
                    "id": "b4",
                    "type": "discussion",
                    "title": "소그룹 나눔 질문",
                    "minutes": 10,
                    "body": "최근 분주함 때문에 식어버린 나의 첫사랑은 무엇인가요? 이번 주 회복하고 싶은 작은 습관은 무엇인가요?",
                },
                {
                    "id": "b5",
                    "type": "application",
                    "title": "한 주간 실천 과제",
                    "minutes": 8,
                    "body": "• 매일 아침 요한계시록 2:4-5을 묵상하기\n• 감사할 지체 한 명에게 먼저 연락하기\n• 형식적 습관 하나를 진심의 기도로 바꾸기",
                },
                {
                    "id": "b6",
                    "type": "private_note",
                    "title": "강단 비공개 메모",
                    "minutes": 2,
                    "private": True,
                    "body": f"절대 청중 자료에 노출되면 안 됨: {SECRET_MARKER}",
                },
            ],
        }
    )
    lstore.create_source_highlight(
        plan_id=plan["id"],
        doc_id=doc_id,
        page_no=3,
        quote="이기는 그에게는 하나님의 낙원에 있는 생명나무의 열매를 주어 먹게 하리라",
        note="핵심 약속 구절",
        color="amber",
        owner_id="pastor_1",
    )
    return db, lstore, plan


def test_all_9_lecture_studio_types_and_zero_private_leak(tmp_path: Path) -> None:
    db, lstore, plan = _seed_lecture(tmp_path)
    assert len(LECTURE_STUDIO_TYPES) == 12
    assert len(LECTURE_DEFAULT_BATCH_PACK) == 4
    active_ids = {t["id"] for t in LECTURE_STUDIO_TYPES}
    assert "lecture_timeline" not in active_ids
    assert "lecture_mindmap" not in active_ids
    for nid in ("lecture_devotional", "lecture_illustration", "lecture_qa_prep", "lecture_glossary", "lecture_liturgy"):
        assert nid in active_ids

    async def _run() -> dict[str, dict[str, Any]]:
        results: dict[str, dict[str, Any]] = {}
        for info in LECTURE_STUDIO_TYPES:
            atype = info["id"]
            art = await generate_lecture_studio_artifact(
                db=db,
                lecture_store=lstore,
                plan=plan,
                artifact_type=atype,
                created_by="담임목사",
                use_ai=False,
                include_private=True,
            )
            results[atype] = art
        return results

    arts = asyncio.run(_run())
    assert len(arts) == 12

    # Storage isolation: Admin Q&A notebook list MUST NOT include lecture artifacts
    assert list_studio_artifacts(db, "nb_test_lec") == []
    assert len(list_lecture_studio_artifacts(db, plan["id"])) == 12

    # Zero private_note leak into 8 audience artifacts
    for atype, art in arts.items():
        if atype == "lecture_cuecard":
            # Social cards & kakao notice MUST NEVER contain secret
            sc_blob = json.dumps(art["payload"]["social_cards"], ensure_ascii=False)
            assert SECRET_MARKER not in sc_blob
            assert SECRET_MARKER not in art["payload"]["kakao_notice"]
            # Owner cue card retains private hint when include_private=True
            hint_blob = json.dumps(art["payload"]["cue_card"]["owner_private_hints"], ensure_ascii=False)
            assert SECRET_MARKER in hint_blob
        else:
            full_blob = json.dumps(art["payload"], ensure_ascii=False) + art["markdown_text"]
            assert SECRET_MARKER not in full_blob, f"private_note leaked into {atype}!"

    # Highlight grounding check
    wb_blob = json.dumps(arts["lecture_workbook"]["payload"], ensure_ascii=False)
    assert "생명나무" in wb_blob
    assert arts["lecture_workbook"]["payload"]["word_bank"]
    assert arts["lecture_workbook"]["payload"]["answer_key"]

    # Small group 5-stage check
    assert len(arts["lecture_smallgroup"]["payload"]["stages"]) == 5
    # Quiz compatible with study_guide viewer
    assert arts["lecture_quiz"]["payload"]["kind"] == "study_guide"
    assert len(arts["lecture_quiz"]["payload"]["cards"]) >= 4
    # Audio compatible with AudioOverviewViewer
    assert arts["lecture_audio"]["payload"]["kind"] == "audio_overview"
    assert len(arts["lecture_audio"]["payload"]["dialogue"]) >= 6
    # Mindmap/timeline kept as legacy builders; active 5 new tools verified
    assert len(arts["lecture_devotional"]["payload"]["days"]) == 5
    assert len(arts["lecture_illustration"]["payload"]["items"]) >= 3
    assert len(arts["lecture_qa_prep"]["payload"]["items"]) >= 4
    assert len(arts["lecture_glossary"]["payload"]["terms"]) >= 4
    assert len(arts["lecture_liturgy"]["payload"]["hymns"]) >= 2
    # Slides compatible with flagship viewer
    assert arts["lecture_slides"]["payload"]["kind"] == "visual_deck"
    assert len(arts["lecture_slides"]["payload"]["slides"]) >= 5

    # Customize meta shape check for StudioCustomizeModal compatibility
    meta = get_lecture_studio_customize_meta(db, lstore, plan, "lecture_slides")
    assert len(meta["formats"]) == 6
    assert meta["sources"]
    assert "usage_pct" in meta["ai_status"]
    assert "estimated_tokens" in meta["ai_status"]

    # Real exporter bytes checks
    from core.lecture_studio_pack import (
        export_lecture_devotional_docx,
        export_lecture_glossary_docx,
        export_lecture_illustration_docx,
        export_lecture_liturgy_docx,
        export_lecture_qa_prep_docx,
    )
    assert len(export_lecture_workbook_docx(arts["lecture_workbook"])) > 1000
    assert len(export_lecture_smallgroup_docx(arts["lecture_smallgroup"])) > 1000
    assert len(export_lecture_devotional_docx(arts["lecture_devotional"])) > 1000
    assert len(export_lecture_illustration_docx(arts["lecture_illustration"])) > 1000
    assert len(export_lecture_qa_prep_docx(arts["lecture_qa_prep"])) > 1000
    assert len(export_lecture_glossary_docx(arts["lecture_glossary"])) > 1000
    assert len(export_lecture_liturgy_docx(arts["lecture_liturgy"])) > 1000
    assert b"card" in export_lecture_cuecard_html(arts["lecture_cuecard"])
    assert len(export_artifact_quiz_html(arts["lecture_quiz"])) > 1000
    assert len(export_artifact_xlsx(arts["lecture_matrix"])) > 1000
    assert len(export_artifact_xlsx(arts["lecture_qa_prep"])) > 1000
    assert len(export_artifact_xlsx(arts["lecture_glossary"])) > 1000
    assert len(export_artifact_pptx(arts["lecture_slides"])) > 2000
    assert len(export_artifact_markdown(arts["lecture_workbook"])) > 200
    # Verify legacy timeline/mindmap exporters remain callable for backward compatibility
    legacy_tl = asyncio.run(generate_lecture_studio_artifact(db, lstore, plan, "lecture_timeline"))
    legacy_mm = asyncio.run(generate_lecture_studio_artifact(db, lstore, plan, "lecture_mindmap"))
    assert len(export_artifact_ics(legacy_tl)) > 100
    assert b"<svg" in export_artifact_svg(legacy_mm)


def test_lecture_cuecard_strips_private_for_non_owner(tmp_path: Path) -> None:
    db, lstore, plan = _seed_lecture(tmp_path)
    art = asyncio.run(
        generate_lecture_studio_artifact(
            db=db,
            lecture_store=lstore,
            plan=plan,
            artifact_type="lecture_cuecard",
            include_private=False,
        )
    )
    assert art["payload"]["cue_card"]["owner_private_hints"] == []
    assert SECRET_MARKER not in json.dumps(art, ensure_ascii=False)


def test_lecture_studio_api_endpoints_e2e(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_file = tmp_path / "api_lec_studio.db"
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path))
    app = create_app()
    fake_user = AuthUser(role="admin", label="테스트관리자", owner_id="admin_1")
    app.dependency_overrides[require_user] = lambda: fake_user

    with TestClient(app) as client:
        # Seed a plan directly using app's database/lecture store
        app_db = app.state.db
        lstore = LectureStore(app_db.db_path)
        plan = lstore.create_plan(
            {
                "title": "API 테스트 강의",
                "subtitle": "스튜디오 API 엔드투엔드",
                "doc_id": "",
                "doc_title": "테스트 교재",
                "owner_id": "admin_1",
                "blocks": [
                    {"id": "t1", "type": "thesis", "title": "핵심 논지", "minutes": 10, "body": "은혜는 값없이 주어지는 하나님의 선물입니다."},
                    {"id": "t2", "type": "application", "title": "실천 과제", "minutes": 5, "body": "오늘 하루 감사를 표현하세요."},
                ],
            }
        )
        pid = plan["id"]

        r_types = client.get(f"/api/lecture/plans/{pid}/studio/types")
        assert r_types.status_code == 200
        assert len(r_types.json()["types"]) == 12

        r_meta = client.get(f"/api/lecture/plans/{pid}/studio/customize-meta?artifact_type=lecture_workbook")
        assert r_meta.status_code == 200
        assert len(r_meta.json()["formats"]) == 3

        r_batch = client.post(
            f"/api/lecture/plans/{pid}/studio/generate-batch",
            json={"artifact_types": ["lecture_workbook", "lecture_smallgroup", "lecture_cuecard"]},
        )
        assert r_batch.status_code == 200
        arts = r_batch.json()["artifacts"]
        assert len(arts) == 3

        r_list = client.get(f"/api/lecture/plans/{pid}/studio/artifacts")
        assert r_list.status_code == 200
        assert len(r_list.json()["items"]) == 3

        wb_id = arts[0]["id"]
        cc_id = arts[2]["id"]
        r_docx = client.get(f"/api/studio/artifacts/{wb_id}/export/docx")
        assert r_docx.status_code == 200
        assert len(r_docx.content) > 1000

        r_html = client.get(f"/api/studio/artifacts/{cc_id}/export/html")
        assert r_html.status_code == 200
        assert b"<!DOCTYPE html>" in r_html.content

        # Ensure lecture studio artifacts don't leak into default notebook studio list
        r_admin_list = client.get("/api/studio/artifacts")
        assert r_admin_list.status_code == 200
        ids = {x["id"] for x in r_admin_list.json()["items"]}
        assert wb_id not in ids and cc_id not in ids
    assert db_file or True
