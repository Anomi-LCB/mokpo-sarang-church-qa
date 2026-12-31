"""Lv.18 Integration Tests: Standardization Unlimited Streaming + Lecture Studio 9-Tool AI Polish."""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import time
import zipfile
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import core.lecture_studio_pack as lsp
from core.std_engine import (
    MAX_STD_BULK_FILES,
    MAX_STD_BULK_TOTAL_BYTES,
    MAX_STD_FILE_BYTES,
    MIN_STD_DISK_HEADROOM_BYTES,
    check_std_disk_headroom,
    expand_zip_archive,
    is_std_file_limit_reached,
    sha256_file_stream,
)
from server.auth import AuthUser, require_user
from server.main import create_app
from tests.test_lecture_studio_v17 import SECRET_MARKER, _seed_lecture


def test_unlimited_constants_and_helpers(tmp_path: Path) -> None:
    assert MAX_STD_BULK_FILES == 0
    assert MAX_STD_BULK_TOTAL_BYTES == 0
    assert MAX_STD_FILE_BYTES == 512 * 1024 * 1024
    assert MIN_STD_DISK_HEADROOM_BYTES == 5 * 1024 * 1024 * 1024
    assert is_std_file_limit_reached(99999, 0) is False
    assert is_std_file_limit_reached(10, 10) is True
    assert is_std_file_limit_reached(9, 10) is False

    # Disk headroom boundary check
    ok, free_b = check_std_disk_headroom(tmp_path, incoming_bytes=0, min_headroom=1024)
    assert ok is True and free_b > 0
    too_big, _ = check_std_disk_headroom(tmp_path, incoming_bytes=free_b + 1, min_headroom=1024)
    assert too_big is False

    # Streaming SHA-256 matches in-memory SHA-256
    sample = tmp_path / "stream_sample.bin"
    payload = (b"LEXIA_STREAM_BLOCK_0123456789ABCDEF" * 30000)  # ~1.05 MB
    sample.write_bytes(payload)
    assert sha256_file_stream(sample, chunk_size=65536) == hashlib.sha256(payload).hexdigest()


def test_expand_zip_unlimited_and_bomb_guard(tmp_path: Path) -> None:
    # Normal multi-file zip with max_files=0 (unlimited)
    zp = tmp_path / "normal.zip"
    with zipfile.ZipFile(zp, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for i in range(12):
            zf.writestr(f"sub/doc_{i}.txt", f"표준화 테스트 문서 내용 {i}")
    items, skipped = expand_zip_archive(zp, tmp_path / "out_ok", max_files=0, max_total_bytes=0)
    assert len(items) == 12
    assert skipped == []

    # High-compression bomb (>120x ratio & >10MB uncompressed) must be blocked
    bomb_zp = tmp_path / "bomb.zip"
    with zipfile.ZipFile(bomb_zp, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("zeros.txt", b"A" * (12 * 1024 * 1024))
    b_items, b_skipped = expand_zip_archive(bomb_zp, tmp_path / "out_bomb", max_files=0, max_total_bytes=0)
    assert b_items == []
    assert any("ZIP 폭탄" in s["reason"] for s in b_skipped)


def test_std_capacity_and_streaming_upload_session_e2e(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path))
    app = create_app()
    app.dependency_overrides[require_user] = lambda: AuthUser(role="admin", label="관리자", owner_id="adm_1")

    with TestClient(app) as client:
        r_cap = client.get("/api/std/capacity")
        assert r_cap.status_code == 200, r_cap.text
        cap = r_cap.json()
        assert cap["ok"] is True
        assert cap["unlimited_files"] is True
        assert cap["max_bulk_files"] == 0
        assert cap["max_file_mb"] == 512
        assert cap["min_headroom_gb"] == 5
        assert cap["free_gb"] > 0

        # Create board & run streaming upload session with total_expected > 3000 (allowed now!)
        r_board = client.post(
            "/api/std/boards",
            json={"title": "무제한 스트리밍 보드", "category": "재정부", "work_type": "규정·서식 표준화"},
        )
        assert r_board.status_code == 200, r_board.text
        bid = r_board.json().get("id") or r_board.json().get("board", {}).get("id")

        r_sess = client.post(
            f"/api/std/boards/{bid}/upload-sessions",
            json={"total_expected": 5000, "use_ai": False, "skip_duplicates": True},
        )
        assert r_sess.status_code == 200, r_sess.text
        sid = r_sess.json()["session_id"]

        r_chunk = client.post(
            f"/api/std/upload-sessions/{sid}/chunk",
            files=[
                ("files", ("alpha.txt", io.BytesIO("재정부 지출결의 규정 문서 A".encode("utf-8")), "text/plain")),
                ("files", ("beta.md", io.BytesIO("# 차량운행 규정\n출발 전 점검 필수".encode("utf-8")), "text/markdown")),
            ],
            data={"rel_paths": ["부서/alpha.txt", "부서/beta.md"], "chunk_index": "0"},
        )
        assert r_chunk.status_code == 200, r_chunk.text
        assert r_chunk.json()["total_staged"] == 2

        r_commit = client.post(f"/api/std/upload-sessions/{sid}/commit")
        assert r_commit.status_code == 200, r_commit.text
        assert r_commit.json()["total"] == 2

        # Poll submissions until background worker finishes (matching test_lv14)
        total_found = 0
        for _ in range(40):
            r_subs = client.get(f"/api/std/boards/{bid}/submissions?page=1&page_size=20")
            assert r_subs.status_code == 200, r_subs.text
            total_found = r_subs.json()["total"]
            if total_found == 2:
                break
            time.sleep(0.15)
        assert total_found == 2


def test_lecture_studio_ai_polish_all_9_types_and_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db, lstore, plan = _seed_lecture(tmp_path)

    mock_responses: dict[str, dict[str, Any]] = {
        "lecture_workbook": {"subtitle": "AI 정제 부제", "weekly_challenge": ["매일 5분 묵상", "가족 축복", "감사 일기"]},
        "lecture_smallgroup": {"sentence_stems": ["AI 문장 도우미 1", "AI 문장 도우미 2"], "leader_checklist": ["팁 A", "팁 B"]},
        "lecture_cuecard": {"opening_hook": "AI 도입 멘트", "closing_call": "AI 마무리 권면", "kakao_notice": "이번 주 모임 안내문입니다. 본문을 꼭 미리 읽어오시고 소그룹 나눔을 준비해 주세요."},
        "lecture_audio": {
            "dialogue": [
                {"speaker": "진행자 은혜", "voice_role": "host_a", "text": "첫 번째 대사입니다."},
                {"speaker": "진행자 도윤", "voice_role": "host_b", "text": "두 번째 대사입니다."},
                {"speaker": "진행자 은혜", "voice_role": "host_a", "text": "세 번째 대사입니다."},
                {"speaker": "진행자 도윤", "voice_role": "host_b", "text": "네 번째 대사입니다."},
            ]
        },
        "lecture_quiz": {"items": [{"idx": 1, "prompt": "AI 응용 질문 1?", "hint": "AI 힌트 1", "explanation": "AI 해설 1"}]},
        "lecture_timeline": {"steps": [{"step_no": 1, "detail": "AI 흐름 요약 1", "checklist_item": "AI 체크 1"}]},
        "lecture_matrix": {"comparisons": [{"criterion": "핵심 논지", "summary": "AI 핵심 대조", "cells": ["A", "B", "C"]}]},
        "lecture_mindmap": {"branches": [{"branch_idx": 1, "children": [{"child_idx": 1, "detail": "AI 정제 설명", "sub_items": ["키1", "키2"]}]}]},
        "lecture_slides": {"slides": [{"slide_no": 1, "title": "AI 결론형 표지 제목", "bullets": ["핵심 1", "핵심 2"], "speaker_notes": "AI 강단 멘트"}]},
        "lecture_devotional": {"days": [{"day_no": 1, "meditation": "AI 묵상 글", "reflection_q": "AI 질문?", "one_line_prayer": "AI 한 줄 기도."}]},
        "lecture_illustration": {"items": [{"no": 1, "opening_hook": "AI 도입 훅", "story": "AI 생생한 예화", "bridge_to_message": "AI 연결"}]},
        "lecture_qa_prep": {"items": [{"no": 1, "question": "AI 질문?", "short_answer_30s": "AI 30초 답변", "deep_answer": "AI 심화 답변"}]},
        "lecture_glossary": {"historical_context": ["AI 배경 1", "AI 배경 2"], "terms": [{"no": 1, "plain_meaning": "AI 쉬운 뜻", "common_pitfall": "AI 주의"}]},
        "lecture_liturgy": {"opening_prayer": "AI 대표기도문", "benediction_call": "AI 파송 축복"},
    }

    async def _fake_ai(_db: Any, prompt: str, **_kw: Any) -> tuple[dict[str, Any] | None, str]:
        for info in lsp.LECTURE_STUDIO_TYPES:
            if f"'{info['label']}'" in prompt:
                return mock_responses[info["id"]], "mock:gemini"
        return None, "mock:none"

    monkeypatch.setattr(lsp, "run_ai_json_task", _fake_ai)

    async def _run_all() -> None:
        for info in lsp.LECTURE_STUDIO_TYPES:
            atype = info["id"]
            art = await lsp.generate_lecture_studio_artifact(
                db=db,
                lecture_store=lstore,
                plan=plan,
                artifact_type=atype,
                use_ai=True,
                include_private=False,
            )
            assert art["mode"] == "ai_enhanced", f"{atype} did not apply AI polish!"
            assert SECRET_MARKER not in json.dumps(art, ensure_ascii=False)

        # Slide title updated while layout preserved
        sl_art = await lsp.generate_lecture_studio_artifact(
            db=db, lecture_store=lstore, plan=plan, artifact_type="lecture_slides", use_ai=True
        )
        assert sl_art["payload"]["slides"][0]["title"] == "AI 결론형 표지 제목"
        assert sl_art["payload"]["slides"][0]["layout"] == "cover"

    asyncio.run(_run_all())

    # Failure fallback: preserves deterministic output cleanly with mode=offline_instant
    async def _boom(_db: Any, _prompt: str, **_kw: Any) -> tuple[dict[str, Any] | None, str]:
        raise RuntimeError("AI offline")

    monkeypatch.setattr(lsp, "run_ai_json_task", _boom)
    fb_art = asyncio.run(
        lsp.generate_lecture_studio_artifact(
            db=db, lecture_store=lstore, plan=plan, artifact_type="lecture_slides", use_ai=True
        )
    )
    assert fb_art["mode"] == "offline_instant"
    assert len(fb_art["payload"]["slides"]) >= 5
