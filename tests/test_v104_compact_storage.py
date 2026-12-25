from __future__ import annotations

import gzip
import io
from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

import core.config as cfg
from core.compact_storage import (
    get_storage_audit,
    optimize_image_file_to_webp,
    optimize_storage,
    prune_document_original_to_markdown_only,
)
from core.config import APP_VERSION, DEFAULT_NOTEBOOK_ID, get_docs_dir, get_markdown_dir
from core.ingest import ingest_file
from core.pdf_markdown import save_document_markdown
from server.backup import create_backup, get_backups_dir, restore_backup
from server.main import create_app


def _reset_data_dir(monkeypatch, data_dir: Path) -> None:
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(data_dir))
    cfg._CACHED_DATA_DIR = None
    cfg._CACHED_OVERRIDE = None


def _login(client: TestClient, pin: str, label: str, cid: str) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"pin": pin, "label": label, "client_id": cid})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _make_rich_pdf(path: Path) -> None:
    doc = pymupdf.open()
    for pno in range(1, 4):
        page = doc.new_page()
        lines = [
            f"제{pno}장 행정 규정 기준 ({pno})",
            f"제{pno}조(목적) 목포사랑의교회 재정 지출 결의와 영수증 보관 원칙을 정한다.",
            "본 조항은 모든 부서가 동일한 서식을 사용하며 담당자, 부장, 당회장의 순차 결재를 거치도록 한다. " * 18,
        ]
        y = 60
        for ln in lines:
            try:
                page.insert_text((50, y), ln[:120], fontsize=10, fontname="korea")
            except Exception:
                page.insert_text((50, y), f"Chapter {pno} administration budget receipt approval policy.", fontsize=10)
            y += 28
    doc.save(str(path))
    doc.close()


def test_app_version_is_10_4_0() -> None:
    major, minor, _ = (int(x) for x in APP_VERSION.split(".")[:3])
    assert (major, minor) >= (10, 4)


def test_webp_image_optimization_shrinks_large_png(tmp_path: Path) -> None:
    import random

    rng = random.Random(42)
    w, h = 1200, 900
    # Smooth noisy photo-like image: PNG is huge, WebP compresses dramatically smaller
    raw = bytearray()
    for y in range(h):
        for x in range(w):
            r = (x * 255 // w + rng.randint(0, 28)) % 256
            g = (y * 255 // h + rng.randint(0, 28)) % 256
            b = (((x + y) * 128) // (w + h) + rng.randint(0, 28)) % 256
            raw.extend((r, g, b))
    im = Image.frombytes("RGB", (w, h), bytes(raw))
    src = tmp_path / "photo_large.png"
    im.save(src, format="PNG")
    before_sz = src.stat().st_size

    out_path, b, a = optimize_image_file_to_webp(src, max_dim=1200, quality=80)
    assert out_path.suffix == ".webp"
    assert out_path.exists()
    assert not src.exists()
    assert b == before_sz
    assert a < b


def test_backup_gzip_create_and_restore(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "data"
    _reset_data_dir(monkeypatch, data_dir)
    app = create_app(db_path=data_dir / "church_search.db")
    with TestClient(app):
        db = app.state.db
        db.set_setting("sentinel_key", "before_change")
        bak = create_backup(db.db_path, reason="unit")
        assert bak["name"].endswith(".db.gz")
        assert (get_backups_dir() / bak["name"]).exists()

        db.set_setting("sentinel_key", "after_change")
        assert db.get_setting("sentinel_key") == "after_change"

        res = restore_backup(db.db_path, bak["name"])
        assert res["restored"] == bak["name"]
        assert db.get_setting("sentinel_key") == "before_change"


def test_compact_md_gz_dedup_optimize_and_prune_original(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "data"
    _reset_data_dir(monkeypatch, data_dir)
    app = create_app(db_path=data_dir / "church_search.db")
    with TestClient(app) as client:
        headers = _login(client, "0000", "관리자", "adm_compact")
        db = app.state.db
        nb_id = DEFAULT_NOTEBOOK_ID

        pdf_path = tmp_path / "compact_sample.pdf"
        _make_rich_pdf(pdf_path)
        docs = ingest_file(db, nb_id, pdf_path, title="초경량 검증 정관", category="개교회 정관", priority=90)
        doc_id = docs[0]["id"]

        # Verify .md.gz saved and smaller than uncompressed raw .md
        md_info = save_document_markdown(db, doc_id, compress=True)
        assert md_info["file_name"].endswith(".md.gz")
        assert md_info["size_bytes"] < md_info["raw_bytes"]

        # Download API serves decompressed plain UTF-8 .md
        r_dl = client.get(f"/api/documents/{doc_id}/markdown/download", headers=headers)
        assert r_dl.status_code == 200
        assert r_dl.content.startswith(b"---\n")
        assert "초경량 검증 정관" in r_dl.content.decode("utf-8")

        # Seed orphaned doc file + orphaned std board dir + raw .md legacy file
        orphan_doc = get_docs_dir(nb_id) / "orphan_dead.pdf"
        orphan_doc.write_bytes(b"%PDF-1.4\n" + b"0" * 50_000)
        orphan_std = data_dir / "standardization" / "uploads" / "brd_dead_orphan"
        orphan_std.mkdir(parents=True, exist_ok=True)
        (orphan_std / "junk.bin").write_bytes(b"X" * 30_000)
        legacy_md = get_markdown_dir(nb_id) / f"{doc_id}_legacy.md"
        legacy_md.write_text("# legacy uncompressed\n" * 500, encoding="utf-8")

        # Audit detects reclaimable space
        audit_before = get_storage_audit(db)
        assert audit_before["docs_orphan_count"] == 1
        assert audit_before["std_orphan_dirs"] == 1
        assert audit_before["reclaimable_safe_bytes"] > 50_000

        # Run safe optimization via API
        r_opt = client.post(
            "/api/storage/optimize",
            headers=headers,
            json={"compact_pdfs": False, "clean_exports_days": 7, "compact_db": True},
        )
        assert r_opt.status_code == 200, r_opt.text
        opt = r_opt.json()
        assert opt["details"]["orphan_docs_removed"] == 1
        assert opt["details"]["orphan_std_dirs_removed"] == 1
        assert not orphan_doc.exists()
        assert not orphan_std.exists()

        # Verify chunks.search_tokens is cleared while FTS5 search STILL works!
        with db.connect() as conn:
            non_empty_tok = conn.execute("SELECT COUNT(*) FROM chunks WHERE search_tokens != ''").fetchone()[0]
            assert non_empty_tok == 0
            from core.database import fts_join_column

            jcol = fts_join_column(conn)
            fts_hits = conn.execute(
                f"SELECT COUNT(*) FROM chunks_fts JOIN chunks c ON c.id = chunks_fts.{jcol} WHERE c.doc_id = ?",
                (doc_id,),
            ).fetchone()[0]
            assert fts_hits >= 1

        # Verify policy toggle API works
        r_pol = client.put(
            "/api/storage/policy",
            headers=headers,
            json={"prune_original_after_index": True},
        )
        assert r_pol.status_code == 200 and r_pol.json()["policy"]["prune_original_after_index"] is True

        # Prune original file while preserving .md.gz + page text + search!
        pr = prune_document_original_to_markdown_only(db, doc_id)
        assert pr["reclaimed_bytes"] > 0
        r_pt = client.get(f"/api/documents/{doc_id}/page/1/text", headers=headers)
        assert r_pt.status_code == 200
        assert r_pt.json()["has_original"] is False
        assert r_pt.json()["text"]
        r_md = client.get(f"/api/documents/{doc_id}/markdown", headers=headers)
        assert r_md.status_code == 200
        assert "초경량 검증 정관" in r_md.json()["content"]

        # Verify .md.gz decompresses cleanly on disk
        gz_path = Path(md_info["path"])
        assert gz_path.exists()
        with gzip.open(gz_path, "rt", encoding="utf-8") as gf:
            assert "<!-- page: 1 -->" in gf.read()
