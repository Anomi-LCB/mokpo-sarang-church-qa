"""LEVEL 13: One-Click Studio v16 & Multi-Modal Presentation Suite tests."""
from __future__ import annotations

import asyncio
import base64
import io
import json
import math
import struct
import wave
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import openpyxl
from fastapi.testclient import TestClient

from core.database import Database
from core.ppt_architect import apply_deck_payload_edits, export_deck_html
from core.ppt_visual_tools import get_studio_media_dir, is_safe_media_filename
from core.studio_ai import enhance_studio_artifact_with_ai
from core.studio_audio import (
    compute_waveform_peaks,
    estimate_turn_timings,
    pcm16_to_wav_bytes,
    synthesize_podcast_audio,
)
from core.studio_generator import (
    export_artifact_ics,
    export_artifact_xlsx,
    generate_studio_artifact,
)
from server.main import create_app


def _make_sine_pcm16(duration_sec: float = 0.4, sample_rate: int = 24000, freq: float = 440.0) -> bytes:
    n = int(sample_rate * duration_sec)
    samples = [int(14000 * math.sin(2.0 * math.pi * freq * i / sample_rate)) for i in range(n)]
    return struct.pack(f"<{n}h", *samples)


def _seed_studio_db(tmp_path: Path) -> tuple[Database, str]:
    db_path = tmp_path / "lv13_studio.db"
    db = Database(db_path)
    nb_id = "nb_lv13"
    if not db.get_notebook(nb_id):
        db.create_notebook(nb_id, "목포사랑 행정서고")
    for did, title, fname, cat, prio, pages in (
        ("doc_const", "교단 헌법(2025)", "const.pdf", "헌법", 90, 50),
        ("doc_bylaw", "교회 시행세칙", "bylaw.pdf", "시행세칙", 70, 40),
    ):
        db.upsert_document(
            {
                "id": did,
                "notebook_id": nb_id,
                "title": title,
                "original_filename": fname,
                "stored_path": "",
                "file_type": "pdf",
                "category": cat,
                "priority": prio,
                "page_count": pages,
                "ocr_pages": 0,
                "total_chars": 200,
                "status": "ready",
                "error_msg": "",
            }
        )
    doc_samples = {
        "doc_const": (
            "교단 헌법(2025)",
            [
                (10, "제32조 장로의 자격", "장로는 만 40세 이상 무흠 입교인으로 공동의회 출석 3분의 2 이상 득표로 선출하며 당회의 사전 심사와 노회 고시를 거쳐 임직한다. 2020년 개정."),
                (15, "제40조 공동의회 소집", "공동의회는 당회 결의로 7일 전 공고하여 소집하며 재적 과반수 출석으로 개회하고 안건은 회의 목적에 명시된 사항에 한하여 심의·의결한다."),
                (22, "제51조 당회 직무", "당회는 안건을 심의·의결하고 회의록과 결의록을 정확히 작성하여 노회에 정기 보고한다. 다만 예외적 사유 발생 시 재검토 절차를 거친다."),
            ],
        ),
        "doc_bylaw": (
            "교회 시행세칙",
            [
                (8, "시행세칙 장로 추천 절차", "당회 추천 위원회는 30일 이내 후보자를 심사하고 추천 신청서를 접수하여 당회 서기에게 제출하며 자격 증빙 서류를 함께 첨부한다. 2025년 개정."),
                (14, "시행세칙 예산 감사", "재정부는 연 2회 정기 감사를 받고 결과 보고서를 제직회 및 공동의회에 제출하며 모든 영수증과 결의 근거를 서면으로 보관한다."),
                (19, "시행세칙 징계 예외", "다만 특별한 사유가 있는 경우 당회 출석 과반수 결의로 기한을 14일 연장할 수 있으며 변경 사유는 반드시 결의록에 명시하고 통지한다."),
            ],
        ),
    }
    for did, (dtitle, rows) in doc_samples.items():
        pages = [{"page_no": pg, "text": txt, "is_ocr": False, "has_table": False, "has_form": False} for pg, _, txt in rows]
        chunks = [
            {
                "page_start": pg,
                "page_end": pg,
                "heading": hd,
                "section_path": hd,
                "content": txt,
                "parent_key": "",
                "context_header": f"[{dtitle} | {hd}]",
                "chunk_type": "clause",
                "is_form": False,
                "char_count": len(txt),
            }
            for pg, hd, txt in rows
        ]
        db.replace_document_content(did, nb_id, pages, chunks)
    return db, nb_id


def test_audio_helpers_and_safety():
    pcm = _make_sine_pcm16(0.5)
    wav_bytes = pcm16_to_wav_bytes(pcm, sample_rate=24000, channels=1)
    assert wav_bytes[:4] == b"RIFF"
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getsampwidth() == 2
        assert wf.getframerate() == 24000
        assert wf.getnframes() == 12000

    peaks = compute_waveform_peaks(pcm, bins=120)
    assert len(peaks) == 120
    assert all(6 <= v <= 100 for v in peaks)

    dialogue = [
        {"turn": 1, "text": "안녕하세요 첫 번째 대사입니다."},
        {"turn": 2, "text": "두 번째 대사는 조금 더 길고 상세하게 설명합니다."},
        {"turn": 3, "text": "마무리 인사입니다."},
    ]
    timings = estimate_turn_timings(dialogue, total_duration_ms=9000)
    assert len(timings) == 3
    assert timings[0]["start_ms"] == 0
    assert timings[-1]["end_ms"] == 9000
    assert timings[0]["end_ms"] <= timings[1]["start_ms"]

    assert is_safe_media_filename("art_123_podcast_abcdef1234.wav")
    assert is_safe_media_filename("art_123_s1.png")
    assert is_safe_media_filename("sample.mp3")
    assert not is_safe_media_filename("../evil.wav")
    assert not is_safe_media_filename("sub/audio.wav")
    assert not is_safe_media_filename("payload.exe")


def test_synthesize_podcast_audio_multispeaker_and_fallback():
    pcm = _make_sine_pcm16(0.25)
    b64_pcm = base64.b64encode(pcm).decode("ascii")
    dialogue = [
        {"turn": 1, "voice_role": "host_a", "speaker": "진행자", "text": "장로 선출 기준이 무엇인가요?"},
        {"turn": 2, "voice_role": "host_b", "speaker": "해설위원", "text": "만 40세 이상이며 3분의 2 이상 득표입니다."},
    ]

    created_files: list[Path] = []
    try:
        # 1. Multi-speaker success path
        def ok_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {"inlineData": {"mimeType": "audio/L16;rate=24000", "data": b64_pcm}}
                                ]
                            }
                        }
                    ]
                },
            )

        res = asyncio.run(
            synthesize_podcast_audio(
                db=None,
                artifact_id="test_lv13_ms",
                dialogue=dialogue,
                api_key_override="fake-key",
                transport=httpx.MockTransport(ok_handler),
            )
        )
        assert res["audio_ready"] is True
        assert res["audio_synth_mode"] == "multispeaker"
        assert len(res["waveform_peaks"]) == 120
        assert len(res["turn_timings"]) == 2
        fp = get_studio_media_dir() / res["audio_filename"]
        created_files.append(fp)
        assert fp.exists() and fp.stat().st_size > 44

        # 2. Multi-speaker 400 -> per-turn fallback concatenation
        calls = {"n": 0}

        def fb_handler(request: httpx.Request) -> httpx.Response:
            calls["n"] += 1
            body = json.loads(request.content.decode("utf-8"))
            if "multiSpeakerVoiceConfig" in json.dumps(body):
                return httpx.Response(400, json={"error": "unsupported"})
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {"inlineData": {"mimeType": "audio/L16;rate=24000", "data": b64_pcm}}
                                ]
                            }
                        }
                    ]
                },
            )

        res_fb = asyncio.run(
            synthesize_podcast_audio(
                db=None,
                artifact_id="test_lv13_fb",
                dialogue=dialogue,
                api_key_override="fake-key",
                transport=httpx.MockTransport(fb_handler),
            )
        )
        assert res_fb["audio_ready"] is True
        assert res_fb["audio_synth_mode"] == "per_turn_concat"
        assert len(res_fb["turn_timings"]) == 2
        created_files.append(get_studio_media_dir() / res_fb["audio_filename"])
    finally:
        for f in created_files:
            if f.exists():
                f.unlink(missing_ok=True)


def test_part2_builders_format_and_length_differentiation(tmp_path: Path):
    db, nb_id = _seed_studio_db(tmp_path)

    # Timeline: procedure vs history
    tl_proc = generate_studio_artifact(db, nb_id, "timeline", options={"format_id": "procedure", "length": "간결"})
    tl_hist = generate_studio_artifact(db, nb_id, "timeline", options={"format_id": "history", "length": "상세"})
    assert tl_proc["payload"]["selected_format"] == "procedure"
    assert tl_hist["payload"]["selected_format"] == "history"
    assert len(tl_proc["payload"]["steps"]) <= 5
    assert any("2020년" in s["timing"] or "2025년" in s["timing"] for s in tl_hist["payload"]["steps"])
    ics = export_artifact_ics(tl_proc)
    assert b"BEGIN:VCALENDAR" in ics and b"BEGIN:VEVENT" in ics

    # Matrix: pivot schema + 2-sheet XLSX
    mx = generate_studio_artifact(db, nb_id, "matrix", options={"format_id": "cross_doc", "length": "상세"})
    assert "pivot_columns" in mx["payload"] and len(mx["payload"]["pivot_columns"]) >= 2
    assert "pivot_rows" in mx["payload"] and len(mx["payload"]["pivot_rows"]) >= 5
    assert "columns" in mx["payload"] and "rows" in mx["payload"]
    xlsx_bytes = export_artifact_xlsx(mx)
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
    assert "비교 매트릭스" in wb.sheetnames and "근거 원문 목록" in wb.sheetnames

    # Audio Overview: summary vs immersive
    aud_sum = generate_studio_artifact(db, nb_id, "audio_overview", options={"format_id": "summary", "length": "간결"})
    aud_imm = generate_studio_artifact(db, nb_id, "audio_overview", options={"format_id": "immersive", "length": "상세"})
    assert aud_sum["payload"]["hosts"][0] != aud_imm["payload"]["hosts"][0]
    assert len(aud_sum["payload"]["dialogue"]) < len(aud_imm["payload"]["dialogue"])

    # MindMap: concept vs action_tree
    mm_c = generate_studio_artifact(db, nb_id, "mindmap", options={"format_id": "concept", "length": "기본값"})
    mm_a = generate_studio_artifact(db, nb_id, "mindmap", options={"format_id": "action_tree", "length": "기본값"})
    labels_c = [b["label"] for b in mm_c["payload"]["root"]["branches"]]
    labels_a = [b["label"] for b in mm_a["payload"]["root"]["branches"]]
    assert labels_c != labels_a

    # Governance Brief: presidential vs compliance
    gb_p = generate_studio_artifact(db, nb_id, "governance_brief", options={"format_id": "presidential"})
    gb_c = generate_studio_artifact(db, nb_id, "governance_brief", options={"format_id": "compliance"})
    assert len(gb_p["payload"]["approval_slots"]) == 4
    assert gb_p["payload"]["approval_slots"] != gb_c["payload"]["approval_slots"]
    assert len(gb_p["payload"]["options_comparison"]) >= 2
    assert "[의결 주문(안)]" in gb_p["payload"]["resolution_draft"]


def test_part2_stage2_ai_enhancement_all_five(tmp_path: Path):
    db, nb_id = _seed_studio_db(tmp_path)

    async def fake_ai(db_, prompt, timeout_sec=90):
        if "타임라인" in prompt:
            return ({"steps": [{"phase": "1. 발의·접수", "timing": "30일 전", "actor": "당회", "heading": "안건 접수", "detail": "서면 접수", "cite_index": 99}]}, "mock")
        if "피벗 비교표" in prompt:
            return ({"pivot_columns": ["기준", "헌법", "세칙"], "pivot_rows": [{"criterion": "연령", "cells": ["40세", "30세"], "has_diff": True, "summary": "차이", "cite_index": 1}]}, "mock")
        if "팟캐스트 대본" in prompt:
            return ({"dialogue": [
                {"voice_role": "host_a", "speaker": "진행자", "text": "첫 질문", "cite_index": 1},
                {"voice_role": "host_b", "speaker": "해설위원", "text": "첫 답변", "cite_index": 1},
                {"voice_role": "host_a", "speaker": "진행자", "text": "마무리", "cite_index": 1},
            ]}, "mock")
        if "마인드맵" in prompt:
            return ({"root_label": "테스트 맵", "branches": [{"label": "대주제", "category": "원리", "children": [{"label": "하위1", "relation_tag": "근거", "detail": "설명", "sub_items": ["세부1"], "cite_index": 1}]}]}, "mock")
        return ({
            "executive_summary": "핵심 보고 요약입니다.",
            "executive_box": {"purpose": "목적", "key_decision": "의결", "expected_impact": "효과"},
            "options_comparison": [{"option": "A안", "summary": "원안", "pros": "신속", "cons": "주의", "recommended": True}],
            "resolution_draft": "[의결 주문(안)] 원안 가결",
            "risk_checklist": ["점검 1"],
        }, "mock")

    with patch("core.studio_ai.run_ai_json_task", new=AsyncMock(side_effect=fake_ai)):
        for atype in ("timeline", "matrix", "audio_overview", "mindmap", "governance_brief"):
            base = generate_studio_artifact(db, nb_id, atype)
            enhanced = asyncio.run(enhance_studio_artifact_with_ai(db, base, {"format_id": base["payload"]["selected_format"]}))
            assert enhanced["mode"] == "ai:mock"
            if atype == "timeline":
                assert 1 <= enhanced["payload"]["steps"][0]["cite_idx"] <= len(enhanced["citations"])


def test_ppt_v16_edit_html_export_and_routes(tmp_path: Path):
    db, nb_id = _seed_studio_db(tmp_path)
    deck = generate_studio_artifact(db, nb_id, "visual_deck")
    slides = list(deck["payload"]["slides"])
    slides[0]["title"] = "수정된 표지 제목"

    new_payload, new_md = apply_deck_payload_edits(deck, {"theme_id": "swiss_vermilion", "slides": slides})
    assert new_payload["theme_id"] == "swiss_vermilion"
    assert new_payload["slides"][0]["title"] == "수정된 표지 제목"
    assert "수정된 표지 제목" in new_md

    html_bytes = export_deck_html({**deck, "payload": new_payload})
    html_txt = html_bytes.decode("utf-8")
    assert "1280px" in html_txt and "ArrowRight" in html_txt and "수정된 표지 제목" in html_txt

    # Test API routes via TestClient with auth override so assertions always execute
    from server.auth import AuthUser, require_user

    app = create_app(db_path=tmp_path / "lv13_studio.db")
    app.dependency_overrides[require_user] = lambda: AuthUser(role="admin", label="테스트")
    try:
        with TestClient(app) as client:
            patch_res = client.patch(
                f"/api/studio/artifacts/{deck['id']}/payload",
                json={"theme_id": "dark_keynote", "slides": slides},
            )
            assert patch_res.status_code == 200
            assert patch_res.json()["artifact"]["payload"]["theme_id"] == "dark_keynote"

            exp_html = client.get(f"/api/studio/artifacts/{deck['id']}/export/html")
            assert exp_html.status_code == 200
            assert "text/html" in exp_html.headers["content-type"]

            tl = generate_studio_artifact(db, nb_id, "timeline")
            exp_ics = client.get(f"/api/studio/artifacts/{tl['id']}/export/ics")
            assert exp_ics.status_code == 200
            assert "text/calendar" in exp_ics.headers["content-type"]
            assert b"BEGIN:VCALENDAR" in exp_ics.content

            # Serve a temporary .wav through /api/studio/media/
            tmp_wav = get_studio_media_dir() / "lv13_route_test.wav"
            tmp_wav.write_bytes(pcm16_to_wav_bytes(_make_sine_pcm16(0.1)))
            try:
                m_res = client.get("/api/studio/media/lv13_route_test.wav")
                assert m_res.status_code == 200
                assert "audio/wav" in m_res.headers["content-type"]
                assert m_res.headers.get("accept-ranges") == "bytes"
            finally:
                tmp_wav.unlink(missing_ok=True)
    finally:
        app.dependency_overrides.clear()
