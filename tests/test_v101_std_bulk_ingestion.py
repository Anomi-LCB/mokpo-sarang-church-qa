from __future__ import annotations

import asyncio
import io
import json
import time
import zipfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from core.std_engine import (
    expand_zip_archive,
    generate_voting_proposals_for_board,
    is_ignored_bulk_filename,
)
from core.std_publisher import _build_offline_manuscript, generate_committee_draft_stream
from core.std_store import StandardizationStore
from server.main import create_app


def _login(client: TestClient, pin: str, label: str, cid: str) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"pin": pin, "label": label, "client_id": cid})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _wait_job(client: TestClient, headers: dict[str, str], job_id: str, timeout_s: float = 15.0) -> dict:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        r = client.get(f"/api/jobs/{job_id}", headers=headers)
        assert r.status_code == 200, r.text
        data = r.json()
        if data.get("status") in {"done", "error"}:
            return data
        time.sleep(0.1)
    raise AssertionError(f"Job {job_id} did not finish within {timeout_s}s")


def test_ignored_bulk_filenames_and_zip_slip_blocked(tmp_path: Path) -> None:
    assert is_ignored_bulk_filename("__MACOSX/foo/._bar.pdf") is True
    assert is_ignored_bulk_filename("sub/~$temp.docx") is True
    assert is_ignored_bulk_filename("sub/.DS_Store") is True
    assert is_ignored_bulk_filename("재정부/2025_결의서.txt") is False

    evil_zip = tmp_path / "slip.zip"
    with zipfile.ZipFile(evil_zip, "w") as zf:
        zf.writestr("../../evil.txt", "pwned")
        zf.writestr("정상폴더/정상문서.txt", "정상 행정 지침 본문입니다.".encode("utf-8"))
        zf.writestr("__MACOSX/._ghost.txt", "ignore")

    out_dir = tmp_path / "extracted"
    items, skipped = expand_zip_archive(evil_zip, out_dir)
    assert len(items) == 1
    assert items[0][1] == "정상문서.txt"
    assert items[0][2] == "정상폴더"
    assert not (tmp_path.parent / "evil.txt").exists()
    assert not (tmp_path / "evil.txt").exists()
    assert any("evil" in s.get("path", "") or "경로" in s.get("reason", "") for s in skipped)


def test_bulk_upload_zip_korean_folder_dedup_lean_fetch_and_bulk_ops(tmp_path: Path) -> None:
    db_file = tmp_path / "std_bulk.db"
    app = create_app(db_path=db_file)
    with TestClient(app) as client:
        admin_h = _login(client, "0000", "관리자", "adm_bulk")
        b = client.post(
            "/api/std/boards",
            headers=admin_h,
            json={
                "title": "전 부서 대량 수합 게시판",
                "category": "재정부",
                "work_type": "규정·서식 표준화",
                "description": "대량 업로드·중복제거·검색 검증",
            },
        )
        assert b.status_code == 200, b.text
        bid = b.json()["id"]

        # Create a ZIP containing Korean subfolders, ignored temp files, and valid files
        zip_buf = io.BytesIO()
        with zipfile.ZipFile(zip_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("재정부/예산안/예산지침_1.txt", "재정부 지출 결의서 예산 청구 기준 문서입니다. 영수증 첨부 필수.".encode("utf-8"))
            zf.writestr("교육선교부/수련회_안내.md", "여름 수련회 교사 교육 및 부서보고 표준 양식입니다.".encode("utf-8"))
            zf.writestr("__MACOSX/._junk.txt", "mac junk")
            zf.writestr("재정부/~$임시파일.txt", "temp junk")
            # Duplicate of 예산지침_1.txt
            zf.writestr("복사본폴더/예산지침_복사.txt", "재정부 지출 결의서 예산 청구 기준 문서입니다. 영수증 첨부 필수.".encode("utf-8"))

        # Single endpoint must reject .zip with clear guidance
        r_single_zip = client.post(
            f"/api/std/boards/{bid}/submissions",
            headers=admin_h,
            files={"file": ("pack.zip", zip_buf.getvalue(), "application/zip")},
        )
        assert r_single_zip.status_code == 400
        assert "bulk" in r_single_zip.json()["detail"].lower() or "대량" in r_single_zip.json()["detail"]

        # Build 18 direct files (17 unique + 1 duplicate) + 1 zip
        long_text = ("장기 규정 본문 테스트 조항. " * 120).strip()
        files_payload: list[tuple[str, tuple[str, bytes, str]]] = [
            ("files", ("긴문서_전체조회검증.txt", long_text.encode("utf-8"), "text/plain")),
            ("files", ("bundle.zip", zip_buf.getvalue(), "application/zip")),
        ]
        rel_paths = ["법규폴더/긴문서_전체조회검증.txt", "bundle.zip"]
        for i in range(16):
            body = f"행정 표준 자료 #{i:02d} — 부서별 업무 매뉴얼 및 결재 절차 기준 번호 {i:02d}.".encode("utf-8")
            files_payload.append(("files", (f"자료_{i:02d}.txt", body, "text/plain")))
            rel_paths.append(f"부서폴더_{i % 4}/자료_{i:02d}.txt")
        # Duplicate of 자료_00.txt
        dup_body = "행정 표준 자료 #00 — 부서별 업무 매뉴얼 및 결재 절차 기준 번호 00.".encode("utf-8")
        files_payload.append(("files", ("자료_00_중복.txt", dup_body, "text/plain")))
        rel_paths.append("중복확인/자료_00_중복.txt")

        r_bulk = client.post(
            f"/api/std/boards/{bid}/submissions/bulk",
            headers=admin_h,
            data={
                "relative_paths_json": json.dumps(rel_paths, ensure_ascii=False),
                "notes": "일괄 수합 테스트",
                "ai_mode": "fast",
                "skip_duplicates": "true",
            },
            files=files_payload,
        )
        assert r_bulk.status_code == 200, r_bulk.text
        job_id = r_bulk.json()["job_id"]
        job = _wait_job(client, admin_h, job_id)
        assert job["status"] == "done", job
        assert job["succeeded"] == 19, job  # 1 long + 16 direct + 2 unique from zip
        assert job["skipped_duplicates"] == 2, job  # 1 in zip + 1 direct dup
        assert job["skipped_count"] >= 2, job  # __MACOSX + ~$ temp

        # Lean board detail truncates long extracted_text while exposing extracted_text_len
        r_detail = client.get(f"/api/std/boards/{bid}", headers=admin_h)
        assert r_detail.status_code == 200, r_detail.text
        detail = r_detail.json()
        assert len(detail["submissions"]) == 19
        long_item = next(s for s in detail["submissions"] if s["file_name"] == "긴문서_전체조회검증.txt")
        assert len(long_item["extracted_text"]) <= 600
        assert long_item["extracted_text_len"] >= len(long_text)
        assert long_item["meta"]["rel_folder"] == "법규폴더"

        # Full submission endpoint returns untruncated text matching extracted_text_len
        r_full = client.get(f"/api/std/submissions/{long_item['id']}", headers=admin_h)
        assert r_full.status_code == 200, r_full.text
        full_text = r_full.json()["extracted_text"]
        assert long_text in full_text
        assert len(full_text) == long_item["extracted_text_len"]

        # Verify disk paths before bulk-delete
        target_ids = [s["id"] for s in detail["submissions"][:3]]
        disk_paths = [Path(s["stored_path"]) for s in detail["submissions"][:3] if s.get("stored_path")]
        assert all(p.exists() for p in disk_paths)

        # Bulk analyze selected 2 items (heuristic fast path)
        r_an = client.post(
            f"/api/std/boards/{bid}/submissions/bulk-analyze",
            headers=admin_h,
            json={"submission_ids": [s["id"] for s in detail["submissions"][3:5]], "use_ai": False},
        )
        assert r_an.status_code == 200, r_an.text
        an_job = _wait_job(client, admin_h, r_an.json()["job_id"])
        assert an_job["status"] == "done", an_job

        # Bulk delete removes DB rows and unlinks files
        r_del = client.post(
            f"/api/std/boards/{bid}/submissions/bulk-delete",
            headers=admin_h,
            json={"submission_ids": target_ids},
        )
        assert r_del.status_code == 200, r_del.text
        assert r_del.json()["deleted"] == 3
        for p in disk_paths:
            assert not p.exists()

        r_after = client.get(f"/api/std/boards/{bid}", headers=admin_h)
        assert len(r_after.json()["submissions"]) == 16


def test_map_reduce_compilation_and_voting_cover_all_clusters(tmp_path: Path) -> None:
    db_file = tmp_path / "std_mr.db"
    app = create_app(db_path=db_file)
    with TestClient(app):
        db = app.state.db
        store = StandardizationStore(db_file)
        board = store.create_board(
            title="전수 편찬 검증 게시판",
            category="행정",
            work_type="규정·서식 표준화",
            description="18건 4개 클러스터 전수 종합",
        )
        clusters = ["재정 지출·결의 규격", "차량·시설 이용 규격", "학습·세례 신청 규격", "교육부서 운영·보고 규격"]
        for i in range(18):
            ck = clusters[i % 4]
            sub = store.create_submission(
                board_id=board["id"],
                title=f"전수자료_{i:02d}",
                notes=f"{ck} 관련 규정 제{i + 1}항입니다.",
                author_label="관리자",
                owner_id="adm",
                is_anonymous=False,
                file_name=f"file_{i:02d}.txt",
                file_type="txt",
                stored_path="",
                extracted_text=f"[{ck}] 세부 조항 {i + 1} 내용: 현장 결재와 기록 보관 기준을 통일합니다.",
                file_hash=f"hash_{i:04d}",
                file_size=100,
                meta={"rel_folder": ck},
            )
            store.update_submission_ai(sub["id"], f"{ck} 요약 {i + 1}", [ck], ck)

        subs = store.list_submissions(board["id"])
        assert len(subs) == 18

        # Offline manuscript must cover ALL 4 clusters (not truncated at [:12])
        ms = _build_offline_manuscript(board, subs, [], [], [], church_name="목포사랑의교회")
        ms_blob = json.dumps(ms, ensure_ascii=False)
        for ck in clusters:
            assert ck in ms_blob, f"Missing cluster {ck} in offline manuscript"
        # Ensure later submissions (index 16, 17) are referenced
        assert "file_16.txt" in ms_blob and "file_17.txt" in ms_blob

        # Voting proposals must include ALL source_submission_ids across all 4 clusters
        props = asyncio.run(generate_voting_proposals_for_board(db, store, board, use_ai=False))
        assert len(props) == 4
        covered_ids: set[str] = set()
        for p in props:
            for opt in p.get("options") or []:
                covered_ids.update(opt.get("source_submission_ids") or [])
        assert len(covered_ids) == 18

        # Draft stream (>10 submissions triggers Map-Reduce Stage 1.5 without crashing)
        async def _offline_cli(*_args, **_kwargs):
            if False:
                yield ("", "")
            raise RuntimeError("offline")

        async def _collect_stream() -> list[dict]:
            events = []
            with patch("core.std_publisher.stream_cli_with_failover", side_effect=_offline_cli):
                async for ev in generate_committee_draft_stream(db, store, board):
                    events.append(ev)
            return events

        events = asyncio.run(_collect_stream())
        assert events, "No draft events emitted"
        assert any(
            ev.get("event") == "stage" and "맵-리듀스" in str(ev.get("role", ""))
            for ev in events
        ), events
        last = events[-1]
        assert last.get("event") == "draft", events
        assert last.get("manuscript", {}).get("chapters"), last
