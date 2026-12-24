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


# ---------------------------------------------------------------------------
# Real Multi-Format Binary Fixture Builders (PDF/DOCX/HWPX/XLSX/PPTX/PNG)
# ---------------------------------------------------------------------------
def _make_pdf_bytes(title: str, body: str) -> bytes:
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page()
    try:
        page.insert_text((72, 72), title, fontsize=14, fontname="korea")
        page.insert_text((72, 110), body, fontsize=11, fontname="korea")
    except Exception:
        page.insert_text((72, 72), title.encode("ascii", "ignore").decode() or "PDF Document", fontsize=14)
        page.insert_text((72, 110), body.encode("ascii", "ignore").decode() or "Standardization body", fontsize=11)
    data = doc.tobytes()
    doc.close()
    return data


def _make_docx_bytes(title: str, body: str) -> bytes:
    from docx import Document

    doc = Document()
    doc.add_heading(title, level=1)
    doc.add_paragraph(body)
    tbl = doc.add_table(rows=2, cols=2)
    tbl.cell(0, 0).text = "구분"
    tbl.cell(0, 1).text = "기준"
    tbl.cell(1, 0).text = "결재"
    tbl.cell(1, 1).text = "담당 → 부장 → 당회장"
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _make_hwpx_bytes(title: str, body: str) -> bytes:
    from xml.sax.saxutils import escape

    section_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<hs:sec xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" '
        'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph">'
        f'<hp:p><hp:run><hp:t>{escape(title)}</hp:t></hp:run></hp:p>'
        f'<hp:p><hp:run><hp:t>{escape(body)}</hp:t></hp:run></hp:p>'
        '</hs:sec>'
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mimetype", "application/hwp+zip")
        zf.writestr("Contents/section0.xml", section_xml.encode("utf-8"))
    return buf.getvalue()


def _make_xlsx_bytes(title: str, row_note: str) -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws1 = wb.active
    ws1.title = "지출기준"
    ws1.append(["항목", "설명", "비고"])
    ws1.append([title, row_note, "결재 필수"])
    ws2 = wb.create_sheet("결재선")
    ws2.append(["단계", "담당"])
    ws2.append(["1단계", "부서 총무"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _make_pptx_bytes(title: str, body: str) -> bytes:
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[1])
    s1.shapes.title.text = title
    s1.placeholders[1].text = body
    s2 = prs.slides.add_slide(prs.slide_layouts[5])
    s2.shapes.title.text = f"{title} 요약표"
    tshape = s2.shapes.add_table(2, 2, Inches(1), Inches(1.5), Inches(6), Inches(1.5))
    tshape.table.cell(0, 0).text = "항목"
    tshape.table.cell(0, 1).text = "기준"
    tshape.table.cell(1, 0).text = "보관"
    tshape.table.cell(1, 1).text = "영수증 5년"
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _make_png_bytes(idx: int) -> bytes:
    from PIL import Image, ImageDraw

    color = ((idx * 47) % 255, (idx * 83 + 40) % 255, (idx * 131 + 80) % 255)
    im = Image.new("RGB", (320, 200), color)
    draw = ImageDraw.Draw(im)
    draw.rectangle([20 + (idx * 9) % 100, 30, 240, 150], outline=(255, 255, 255), width=4)
    draw.text((30, 80), f"STD FORM #{idx}", fill=(255, 255, 255))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def test_real_multiformat_bulk_stress_and_compile(tmp_path: Path) -> None:
    db_file = tmp_path / "std_multiformat.db"
    app = create_app(db_path=db_file)
    with TestClient(app) as client:
        admin_h = _login(client, "0000", "관리자", "adm_mf")
        b = client.post(
            "/api/std/boards",
            headers=admin_h,
            json={
                "title": "전 형식 실전 대량 수합 검증",
                "category": "재정부",
                "work_type": "규정·서식 표준화",
                "description": "PDF·DOCX·HWPX·XLSX·PPTX·PNG·TXT·MD + 중첩 ZIP",
            },
        )
        assert b.status_code == 200, b.text
        bid = b.json()["id"]

        files_payload: list[tuple[str, tuple[str, bytes, str]]] = []
        rel_paths: list[str] = []

        # 5 PDF
        saved_pdf_dup: bytes = b""
        for i in range(5):
            data = _make_pdf_bytes(f"PDF 규정 {i + 1}", f"재정부 지출 결의서 PDF 기준 제{i + 1}항 영수증 첨부")
            if i == 0:
                saved_pdf_dup = data
            files_payload.append(("files", (f"지출규정_{i + 1}.pdf", data, "application/pdf")))
            rel_paths.append(f"재정부/PDF자료/지출규정_{i + 1}.pdf")

        # 5 DOCX
        saved_docx_dup: bytes = b""
        for i in range(5):
            data = _make_docx_bytes(f"DOCX 매뉴얼 {i + 1}", f"부서 업무 매뉴얼 및 결재 절차 표준 {i + 1}안입니다.")
            if i == 0:
                saved_docx_dup = data
            files_payload.append(
                ("files", (f"매뉴얼_{i + 1}.docx", data, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"))
            )
            rel_paths.append(f"교육선교부/DOCX자료/매뉴얼_{i + 1}.docx")

        # 5 HWPX
        for i in range(5):
            data = _make_hwpx_bytes(f"한글양식 {i + 1}", f"차량 운행 및 대관 시설 신청서 제{i + 1}호 기준입니다.")
            files_payload.append(("files", (f"차량신청_{i + 1}.hwpx", data, "application/zip")))
            rel_paths.append(f"차량관리부/HWPX양식/차량신청_{i + 1}.hwpx")

        # 5 XLSX
        for i in range(5):
            data = _make_xlsx_bytes(f"예산집행 {i + 1}", f"선교 후원 및 구제 장학 예산 표 {i + 1}")
            files_payload.append(
                ("files", (f"예산표_{i + 1}.xlsx", data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))
            )
            rel_paths.append(f"재정부/엑셀표/예산표_{i + 1}.xlsx")

        # 5 PPTX
        for i in range(5):
            data = _make_pptx_bytes(f"교육안내 {i + 1}", f"수련회 교사 교육 및 부서보고 발표자료 {i + 1}")
            files_payload.append(
                ("files", (f"교육발표_{i + 1}.pptx", data, "application/vnd.openxmlformats-officedocument.presentationml.presentation"))
            )
            rel_paths.append(f"교육선교부/PPT자료/교육발표_{i + 1}.pptx")

        # 4 PNG
        for i in range(4):
            data = _make_png_bytes(i + 1)
            files_payload.append(("files", (f"양식사진_{i + 1}.png", data, "image/png")))
            rel_paths.append(f"현장사진/양식사진_{i + 1}.png")

        # 5 TXT/MD
        for i in range(5):
            ext = "md" if i % 2 == 0 else "txt"
            data = f"학습 세례 입교 절차 메모 #{i + 1}\n제출 기한 및 당회 면접 기준 정리.".encode("utf-8")
            files_payload.append(("files", (f"세례메모_{i + 1}.{ext}", data, "text/plain")))
            rel_paths.append(f"교구/메모/세례메모_{i + 1}.{ext}")

        # 2 nested Korean ZIP archives (6 unique files + 2 duplicates + 2 system junk)
        zip1_buf = io.BytesIO()
        with zipfile.ZipFile(zip1_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("압축폴더1/추가PDF.pdf", _make_pdf_bytes("ZIP PDF", "추가 지출 규정 PDF"))
            zf.writestr("압축폴더1/추가DOCX.docx", _make_docx_bytes("ZIP DOCX", "추가 부서 보고서 DOCX"))
            zf.writestr("압축폴더1/추가HWPX.hwpx", _make_hwpx_bytes("ZIP HWPX", "추가 장례 예배 의전 한글 문서"))
            zf.writestr("압축폴더1/중복PDF.pdf", saved_pdf_dup)
            zf.writestr("__MACOSX/._junk.pdf", b"mac junk")
        files_payload.append(("files", ("모음팩1.zip", zip1_buf.getvalue(), "application/zip")))
        rel_paths.append("ZIP모음/모음팩1.zip")

        zip2_buf = io.BytesIO()
        with zipfile.ZipFile(zip2_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("압축폴더2/추가XLSX.xlsx", _make_xlsx_bytes("ZIP XLSX", "압축 내 예산 표"))
            zf.writestr("압축폴더2/추가PPTX.pptx", _make_pptx_bytes("ZIP PPTX", "압축 내 발표 슬라이드"))
            zf.writestr("압축폴더2/추가PNG.png", _make_png_bytes(99))
            zf.writestr("압축폴더2/중복DOCX.docx", saved_docx_dup)
            zf.writestr("압축폴더2/~$temp.docx", b"temp junk")
        files_payload.append(("files", ("모음팩2.zip", zip2_buf.getvalue(), "application/zip")))
        rel_paths.append("ZIP모음/모음팩2.zip")

        # Expected unique = 5+5+5+5+5+4+5 + 6 = 40
        r_bulk = client.post(
            f"/api/std/boards/{bid}/submissions/bulk",
            headers=admin_h,
            data={
                "relative_paths_json": json.dumps(rel_paths, ensure_ascii=False),
                "notes": "40건 전 형식 스트레스 테스트",
                "ai_mode": "fast",
                "skip_duplicates": "true",
            },
            files=files_payload,
        )
        assert r_bulk.status_code == 200, r_bulk.text
        job = _wait_job(client, admin_h, r_bulk.json()["job_id"], timeout_s=60.0)
        assert job["status"] == "done", job
        assert job["failed"] == 0, job
        assert job["succeeded"] == 40, job
        assert job["skipped_duplicates"] == 2, job
        assert job["skipped_count"] >= 2, job

        r_detail = client.get(f"/api/std/boards/{bid}", headers=admin_h)
        assert r_detail.status_code == 200, r_detail.text
        subs = r_detail.json()["submissions"]
        assert len(subs) == 40

        # Check format-specific metadata
        by_ext: dict[str, list[dict]] = {}
        for s in subs:
            by_ext.setdefault((s.get("file_type") or "").lower(), []).append(s)

        assert len(by_ext["pdf"]) == 6
        assert all((s.get("meta") or {}).get("page_count", 0) >= 1 for s in by_ext["pdf"])
        assert len(by_ext["xlsx"]) == 6
        assert all((s.get("meta") or {}).get("sheet_count") == 2 for s in by_ext["xlsx"])
        assert len(by_ext["pptx"]) == 6
        assert all(
            (s.get("meta") or {}).get("slide_count") == 2 and (s.get("meta") or {}).get("table_count", 0) >= 1
            for s in by_ext["pptx"]
        )
        assert len(by_ext["png"]) == 5
        assert all((s.get("meta") or {}).get("is_image") is True for s in by_ext["png"])
        assert len(by_ext["hwpx"]) == 6
        assert all("기준" in (s.get("extracted_text") or "") or "의전" in (s.get("extracted_text") or "") for s in by_ext["hwpx"])
        assert len(by_ext["docx"]) == 6
        assert all("매뉴얼" in (s.get("extracted_text") or "") or "보고서" in (s.get("extracted_text") or "") for s in by_ext["docx"])
        zip_member = next(s for s in subs if s["file_name"] == "추가PDF.pdf")
        assert "압축폴더1" in (zip_member.get("meta") or {}).get("rel_folder", "")

        # Verify voting synthesis + Map-Reduce draft stream over all 40 real files
        db = app.state.db
        store = StandardizationStore(db_file)
        board = store.get_board(bid)
        assert board is not None
        props = asyncio.run(generate_voting_proposals_for_board(db, store, board, use_ai=False))
        assert len(props) >= 1

        async def _offline_cli(*_args, **_kwargs):
            if False:
                yield ("", "")
            raise RuntimeError("offline")

        async def _collect_stream() -> list[dict]:
            evs = []
            with patch("core.std_publisher.stream_cli_with_failover", side_effect=_offline_cli):
                async for ev in generate_committee_draft_stream(db, store, board):
                    evs.append(ev)
            return evs

        evs = asyncio.run(_collect_stream())
        assert any(ev.get("event") == "stage" and "맵-리듀스" in str(ev.get("role", "")) for ev in evs)
        assert evs[-1].get("event") == "draft"
        assert evs[-1].get("manuscript", {}).get("chapters")

        # Verify bulk-delete cleans DB + disk files
        del_targets = subs[:5]
        del_paths = [Path(s["stored_path"]) for s in del_targets if s.get("stored_path")]
        r_del = client.post(
            f"/api/std/boards/{bid}/submissions/bulk-delete",
            headers=admin_h,
            json={"submission_ids": [s["id"] for s in del_targets]},
        )
        assert r_del.status_code == 200 and r_del.json()["deleted"] == 5
        for p in del_paths:
            assert not p.exists()
        assert len(client.get(f"/api/std/boards/{bid}", headers=admin_h).json()["submissions"]) == 35
