from __future__ import annotations

import gzip
import io
import zipfile
from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient

from core.config import APP_VERSION, DEFAULT_NOTEBOOK_ID, get_markdown_dir
from core.ingest import ingest_file, replace_document_file
from core.pdf_markdown import build_document_markdown, format_page_to_markdown
from server.main import create_app


def _login(client: TestClient, pin: str, label: str, cid: str) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"pin": pin, "label": label, "client_id": cid})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _make_sample_pdf(path: Path, heading: str, body: str) -> None:
    doc = pymupdf.open()
    page = doc.new_page()
    try:
        page.insert_text((60, 72), heading, fontsize=14, fontname="korea")
        page.insert_text((60, 108), body, fontsize=11, fontname="korea")
    except Exception:
        page.insert_text((60, 72), "Chapter 1 Rules", fontsize=14)
        page.insert_text((60, 108), "Article 1 Purpose and scope.", fontsize=11)
    # Draw a simple 2x2 grid table to exercise table extraction safely
    x0, y0, w, h = 60, 160, 260, 60
    for r in range(3):
        page.draw_line((x0, y0 + r * 30), (x0 + w, y0 + r * 30))
    for c in range(3):
        page.draw_line((x0 + c * 130, y0), (x0 + c * 130, y0 + h))
    page.insert_text((70, 180), "Item", fontsize=10)
    page.insert_text((200, 180), "Rule", fontsize=10)
    page.insert_text((70, 210), "Budget", fontsize=10)
    page.insert_text((200, 210), "Receipt", fontsize=10)
    doc.save(str(path))
    doc.close()


def test_app_version_is_10_3_0() -> None:
    major, minor, _ = (int(x) for x in APP_VERSION.split(".")[:3])
    assert (major, minor) >= (10, 3)


def test_format_page_to_markdown_structure_and_tables() -> None:
    raw = """제1편 총칙
제1장 목적 및 적용
제1조(목적) 이 규정은 행정 기준을 정한다.
본 문장은 줄바꿈이
자연스럽게 이어지는 문단입니다.
• 항목 하나
• 항목 둘
[구조화 표]
| 구분 | 기준 |
| --- | --- |
| 결재 | 당회장 |"""
    md, headings = format_page_to_markdown(raw, page_no=3)
    assert "## 제1편 총칙" in md
    assert "### 제1장 목적 및 적용" in md
    assert "#### 제1조(목적)" in md
    assert "줄바꿈이 자연스럽게 이어지는 문단입니다." in md
    assert "- 항목 하나" in md
    assert "#### 표" in md
    assert "| 구분 | 기준 |" in md
    assert len(headings) == 3

    doc_md = build_document_markdown(
        {
            "id": "doc_test",
            "notebook_id": DEFAULT_NOTEBOOK_ID,
            "title": "테스트 정관",
            "original_filename": "test.pdf",
            "category": "개교회 정관",
            "priority": 90,
            "file_type": "pdf",
        },
        [{"page_no": 1, "text": raw, "is_ocr": True}],
    )
    assert doc_md.startswith("---\n")
    assert 'generator: "LEXIA Markdown Engine"' in doc_md
    assert "## 목차" in doc_md
    assert "<!-- page: 1 -->" in doc_md
    assert "*(OCR)*" in doc_md


def test_auto_markdown_lifecycle_apis_zip_and_standalone(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "data"
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(data_dir))

    # Reset cached data dir if any
    import core.config as cfg

    cfg._CACHED_DATA_DIR = None
    cfg._CACHED_OVERRIDE = None

    app = create_app(db_path=data_dir / "church_search.db")
    with TestClient(app) as client:
        headers = _login(client, "0000", "관리자", "adm_md")
        db = app.state.db
        nb_id = DEFAULT_NOTEBOOK_ID

        # 1. Auto .md creation on ingest_file
        pdf1 = tmp_path / "sample_v1.pdf"
        _make_sample_pdf(pdf1, "제1장 총칙", "제1조(목적) 본 규정은 교회 행정 표준을 정한다.")
        docs = ingest_file(db, nb_id, pdf1, title="샘플 규정 v1", category="행정·실무 규정", priority=80)
        assert len(docs) == 1
        doc_id = docs[0]["id"]
        md_path = Path(docs[0]["markdown_path"])
        assert md_path.exists()
        assert md_path.parent == get_markdown_dir(nb_id)
        md_text = gzip.open(md_path, "rt", encoding="utf-8").read() if md_path.name.endswith(".gz") else md_path.read_text(encoding="utf-8")
        assert "샘플 규정 v1" in md_text
        assert "<!-- page: 1 -->" in md_text

        # 2. Auto .md.gz update on replace_document_file
        pdf2 = tmp_path / "sample_v2.pdf"
        _make_sample_pdf(pdf2, "제1장 개정 총칙", "제1조(목적) 개정된 행정 표준 규정 본문입니다.")
        replaced = replace_document_file(db, doc_id, pdf2, title="샘플 규정 v2")
        new_md_path = Path(replaced["markdown_path"])
        assert new_md_path.exists()
        new_md_text = gzip.open(new_md_path, "rt", encoding="utf-8").read() if new_md_path.name.endswith(".gz") else new_md_path.read_text(encoding="utf-8")
        assert "샘플 규정 v2" in new_md_text

        # 3. Document Markdown view, download, notebook status, convert-all & export-zip APIs
        r_md = client.get(f"/api/documents/{doc_id}/markdown", headers=headers)
        assert r_md.status_code == 200, r_md.text
        assert "<!-- page: 1 -->" in r_md.json()["content"]

        r_dl = client.get(f"/api/documents/{doc_id}/markdown/download", headers=headers)
        assert r_dl.status_code == 200
        assert "text/markdown" in r_dl.headers.get("content-type", "")
        assert "attachment" in r_dl.headers.get("content-disposition", "")

        r_st = client.get(f"/api/notebooks/{nb_id}/markdown/status", headers=headers)
        assert r_st.status_code == 200
        assert r_st.json()["converted_count"] == 1

        # Remove .md manually and verify convert-all rebuilds it
        new_md_path.unlink()
        r_all = client.post(
            f"/api/notebooks/{nb_id}/markdown/convert-all",
            headers=headers,
            json={"force": False},
        )
        assert r_all.status_code == 200
        assert r_all.json()["converted"] == 1
        assert new_md_path.exists()

        r_zip = client.get(f"/api/notebooks/{nb_id}/markdown/export-zip", headers=headers)
        assert r_zip.status_code == 200
        assert r_zip.headers.get("content-type") == "application/zip"
        with zipfile.ZipFile(io.BytesIO(r_zip.content), "r") as zf:
            names = zf.namelist()
            assert "INDEX.md" in names
            assert any(n.endswith(".md") and n != "INDEX.md" for n in names)

        # 4. Standalone PDF -> .md converter API
        r_conv = client.post(
            "/api/tools/pdf-to-markdown",
            headers=headers,
            data={"save_to_exports": "true"},
            files={"file": ("외부자료.pdf", pdf2.read_bytes(), "application/pdf")},
        )
        assert r_conv.status_code == 200, r_conv.text
        cj = r_conv.json()
        assert cj["ok"] is True
        assert cj["page_count"] == 1
        assert Path(cj["saved_path"]).exists()
        assert "<!-- page: 1 -->" in cj["markdown"]

        # Reject non-PDF with 400
        r_bad = client.post(
            "/api/tools/pdf-to-markdown",
            headers=headers,
            files={"file": ("not_pdf.txt", b"hello", "text/plain")},
        )
        assert r_bad.status_code == 400

        # 5. Standardization submission Markdown export
        b = client.post(
            "/api/std/boards",
            headers=headers,
            json={"title": "MD 테스트 게시판", "category": "재정부", "work_type": "규정·서식 표준화"},
        )
        assert b.status_code == 200
        sub = client.post(
            f"/api/std/boards/{b.json()['id']}/submissions",
            headers=headers,
            data={"title": "지출결의 기준", "notes": "영수증 필수", "use_ai": "false"},
            files={"file": ("기준.txt", "제1조(목적) 지출 기준이다.".encode("utf-8"), "text/plain")},
        )
        assert sub.status_code == 200
        sub_id = sub.json()["submission"]["id"]
        r_sub_md = client.get(f"/api/std/submissions/{sub_id}/markdown?download=1", headers=headers)
        assert r_sub_md.status_code == 200
        assert "text/markdown" in r_sub_md.headers.get("content-type", "")
        assert "제1조(목적)" in r_sub_md.text

        # 6. Auto .md cleanup on document deletion
        r_del = client.delete(
            f"/api/documents/{doc_id}",
            headers={**headers, "X-Admin-Pin": "0000"},
        )
        assert r_del.status_code == 200
        assert not new_md_path.exists()
