from __future__ import annotations

import json
import time
from pathlib import Path

from fastapi.testclient import TestClient

from core.config import DEFAULT_NOTEBOOK_ID
from server.auth import DEFAULT_ADMIN_PIN
from core.database import Database
from core.ingest import ingest_file
from core.library_folders import (
    apply_folder_rules_recursively,
    create_folder,
    delete_folder,
    get_folder_documents,
    list_folders,
    move_documents_to_folder,
    reorder_documents,
    reorder_folders,
    should_exclude_relpath,
    update_folder,
)
from server.main import create_app


def _make_sample_txt(tmp_path: Path, name: str, content: str) -> Path:
    p = tmp_path / name
    p.write_text(content, encoding="utf-8")
    return p


def test_library_folders_core_ordering_and_recursion(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path / "data"))
    db = Database(tmp_path / "data" / "church_search.db")
    db.ensure_default_notebook()

    # Seed 3 documents
    d1 = ingest_file(db, DEFAULT_NOTEBOOK_ID, _make_sample_txt(tmp_path, "doc_a.txt", "문서 A 내용입니다. 제1조 총칙."), priority=30)[0]
    d2 = ingest_file(db, DEFAULT_NOTEBOOK_ID, _make_sample_txt(tmp_path, "doc_b.txt", "문서 B 내용입니다. 제2조 당회."), priority=50)[0]
    d3 = ingest_file(db, DEFAULT_NOTEBOOK_ID, _make_sample_txt(tmp_path, "doc_c.txt", "문서 C 내용입니다. 제3조 재정."), priority=70)[0]

    # 1. Create 3-level nested folder tree
    f_root = create_folder(
        db,
        DEFAULT_NOTEBOOK_ID,
        "규정집",
        recursive_include=True,
        default_category="핵심 규정",
        default_priority=85,
        auto_pin=True,
        exclude_patterns="백업, 임시",
    )
    f_sub = create_folder(db, DEFAULT_NOTEBOOK_ID, "2026년", parent_id=f_root["id"])
    f_leaf = create_folder(db, DEFAULT_NOTEBOOK_ID, "당회 결의", parent_id=f_sub["id"])
    f_other = create_folder(db, DEFAULT_NOTEBOOK_ID, "양육 교재")

    # Cycle prevention: moving root into its own descendant must raise ValueError
    try:
        update_folder(db, f_root["id"], parent_id=f_leaf["id"])
        assert False, "Cycle should have been rejected"
    except ValueError:
        pass

    # Reorder root folders so "양육 교재" comes before "규정집"
    reordered_folders = reorder_folders(db, DEFAULT_NOTEBOOK_ID, "", [f_other["id"], f_root["id"]])
    root_names = [f["name"] for f in reordered_folders if not f["parent_id"]]
    assert root_names == ["양육 교재", "규정집"]

    # 2. Move documents into nested folders
    move_documents_to_folder(db, DEFAULT_NOTEBOOK_ID, [d1["id"]], f_root["id"], apply_folder_rules=False)
    move_documents_to_folder(db, DEFAULT_NOTEBOOK_ID, [d2["id"]], f_sub["id"], apply_folder_rules=False)
    move_documents_to_folder(db, DEFAULT_NOTEBOOK_ID, [d3["id"]], f_leaf["id"], apply_folder_rules=False)

    # Check direct vs recursive vs max_depth=1 retrieval
    direct_only = get_folder_documents(db, DEFAULT_NOTEBOOK_ID, f_root["id"], recursive=False)
    assert [d["id"] for d in direct_only] == [d1["id"]]

    depth1 = get_folder_documents(db, DEFAULT_NOTEBOOK_ID, f_root["id"], recursive=True, max_depth=1)
    assert {d["id"] for d in depth1} == {d1["id"], d2["id"]}

    full_rec = get_folder_documents(db, DEFAULT_NOTEBOOK_ID, f_root["id"], recursive=True, max_depth=0)
    assert {d["id"] for d in full_rec} == {d1["id"], d2["id"], d3["id"]}

    # Check enriched counts from list_folders
    folder_map = {f["id"]: f for f in list_folders(db, DEFAULT_NOTEBOOK_ID)}
    assert folder_map[f_root["id"]]["direct_doc_count"] == 1
    assert folder_map[f_root["id"]]["recursive_doc_count"] == 3
    assert folder_map[f_leaf["id"]]["path"] == "규정집 / 2026년 / 당회 결의"
    assert folder_map[f_leaf["id"]]["depth"] == 2

    # 3. Document custom ordering persists in SQLite
    reorder_documents(db, DEFAULT_NOTEBOOK_ID, [d3["id"], d1["id"], d2["id"]])
    listed_ids = [d["id"] for d in db.list_documents(DEFAULT_NOTEBOOK_ID)]
    assert listed_ids == [d3["id"], d1["id"], d2["id"]]

    # 4. Recursive rule propagation updates descendant folders and all 3 docs
    res = apply_folder_rules_recursively(db, f_root["id"], include_subfolders=True)
    assert res["folders_updated"] == 2
    assert res["docs_updated"] == 3
    for d in db.list_documents(DEFAULT_NOTEBOOK_ID):
        assert d["category"] == "핵심 규정"
        assert d["priority"] == 85
        assert d["is_pinned_default"] == 1

    # 5. Safe delete moves child folder & docs up to parent
    del_res = delete_folder(db, f_sub["id"], mode="move_to_parent")
    assert del_res["ok"] is True
    assert del_res["moved_docs"] == 1
    assert db.get_document(d2["id"])["folder_id"] == f_root["id"]  # type: ignore[index]
    folder_map2 = {f["id"]: f for f in list_folders(db, DEFAULT_NOTEBOOK_ID)}
    assert folder_map2[f_leaf["id"]]["parent_id"] == f_root["id"]

    # 6. Exclude helper check
    assert should_exclude_relpath("규정/백업/old.pdf", "백업, 임시", 0)[0] is True
    assert should_exclude_relpath("a/b/c/deep.pdf", "", max_depth=2)[0] is True
    assert should_exclude_relpath("a/b/ok.pdf", "백업", max_depth=2)[0] is False


def test_library_folders_api_and_recursive_pc_upload(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path / "data"))
    app = create_app()
    with TestClient(app) as client:
        login = client.post("/api/auth/login", json={"pin": DEFAULT_ADMIN_PIN, "label": "테스트관리자"})
        assert login.status_code == 200, login.text
        # Create a root folder via API
        r = client.post(
            f"/api/notebooks/{DEFAULT_NOTEBOOK_ID}/folders",
            json={"name": "PC 가져오기 대상", "recursive_include": True},
        )
        assert r.status_code == 200, r.text
        base_folder = r.json()

        # Upload a nested PC folder structure with 1 excluded file and 1 too-deep file
        files = [
            ("files", ("guide.txt", "교회 행정 안내서 본문입니다.".encode("utf-8"), "text/plain")),
            ("files", ("sub_doc.txt", "2026년 당회 결의록 요약입니다.".encode("utf-8"), "text/plain")),
            ("files", ("old_backup.txt", "백업 폴더 내 제외 대상입니다.".encode("utf-8"), "text/plain")),
            ("files", ("too_deep.txt", "깊이 초과 제외 대상입니다.".encode("utf-8"), "text/plain")),
        ]
        rel_paths = [
            "행정자료/guide.txt",
            "행정자료/2026당회/sub_doc.txt",
            "행정자료/백업/old_backup.txt",
            "행정자료/2026당회/세부/too_deep.txt",
        ]
        up = client.post(
            f"/api/notebooks/{DEFAULT_NOTEBOOK_ID}/documents/upload-folder",
            files=files,
            data={
                "relative_paths_json": json.dumps(rel_paths, ensure_ascii=False),
                "base_folder_id": base_folder["id"],
                "create_subfolders": "true",
                "max_depth": "2",
                "exclude_patterns": "백업, 임시",
                "category": "행정 규정",
                "priority": "65",
            },
        )
        assert up.status_code == 200, up.text
        payload = up.json()
        assert payload["queued"] == 2
        assert payload["skipped_count"] == 2

        # Poll background ingestion job to completion
        job_id = payload["job_id"]
        for _ in range(40):
            st = client.get(f"/api/jobs/{job_id}").json()
            if st["status"] in {"done", "error"}:
                assert st["status"] == "done", st
                break
            time.sleep(0.1)

        # Confirm nested folders were automatically created under base_folder
        folders = client.get(f"/api/notebooks/{DEFAULT_NOTEBOOK_ID}/folders").json()
        paths = {f["path"] for f in folders}
        assert "PC 가져오기 대상 / 행정자료" in paths
        assert "PC 가져오기 대상 / 행정자료 / 2026당회" in paths
        assert not any("백업" in p for p in paths)

        # Confirm recursive folder documents endpoint returns both indexed docs
        docs_rec = client.get(
            f"/api/folders/{base_folder['id']}/documents?recursive=true"
        ).json()
        assert len(docs_rec) == 2

        # Reorder those 2 docs via API and confirm order flips
        first_id, second_id = docs_rec[0]["id"], docs_rec[1]["id"]
        re_res = client.put(
            f"/api/notebooks/{DEFAULT_NOTEBOOK_ID}/documents/reorder",
            json={"ordered_doc_ids": [second_id, first_id]},
        )
        assert re_res.status_code == 200
        re_docs = client.get(f"/api/notebooks/{DEFAULT_NOTEBOOK_ID}/documents").json()
        assert [d["id"] for d in re_docs[:2]] == [second_id, first_id]
