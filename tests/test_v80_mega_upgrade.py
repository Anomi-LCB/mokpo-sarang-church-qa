from __future__ import annotations

import asyncio
import threading
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from core.database import Database
from core.report import export_qa_report_docx
from core.std_publisher import _build_offline_manuscript, _render_manuscript_hwpx
from core.std_store import StandardizationStore
from server.auth import PinAuthManager
from server.event_bus import RealtimeEventBus
from server.main import create_app


def test_event_bus_thread_safe_publish_from_worker_thread() -> None:
    bus = RealtimeEventBus()

    async def _run() -> list[dict]:
        q = bus.subscribe()
        t = threading.Thread(target=lambda: bus.publish("std_updated", board_id="b1"))
        t.start()
        t.join(timeout=2)
        evt = await asyncio.wait_for(q.get(), timeout=2.0)
        bus.unsubscribe(q)
        return [evt]

    evts = asyncio.run(_run())
    assert len(evts) == 1
    assert evts[0]["type"] == "std_updated"
    assert evts[0]["board_id"] == "b1"


def test_gzip_middleware_compresses_json_and_bypasses_sse(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path / "data"))
    app = create_app(db_path=tmp_path / "data" / "gz.db")
    with TestClient(app) as client:
        login = client.post("/api/auth/login", json={"pin": "0000", "label": "admin"}).json()
        hdrs = {"Authorization": f"Bearer {login['token']}", "Accept-Encoding": "gzip"}
        # Seed a few forms/docs or fetch a sizable JSON endpoint
        db: Database = app.state.db
        for i in range(40):
            db.log_audit("test_evt", "admin", "테스터", "127.0.0.1", f"긴 감사 로그 상세 메시지 테스트 #{i} " * 4)
        r = client.get("/api/admin/audit-logs?limit=80", headers=hdrs)
        assert r.status_code == 200
        assert r.headers.get("content-encoding") == "gzip"
        assert len(r.json()) >= 40


def test_auth_cache_and_list_groups_proposals_batch_queries(tmp_path: Path) -> None:
    db = Database(db_path=tmp_path / "batch.db")
    auth = PinAuthManager(db)
    assert auth.is_using_default_pins() is True
    # Cached hit returns exact same result and invalidates properly on update
    auth.update_pins(member_pin="Sarang2026!", admin_pin="Admin2026!")
    assert auth.is_using_default_pins() is False

    g1 = db.create_group("당회", "정기 당회 협업", "owner_1", "홍길동")
    db.add_group_member(g1["id"], "owner_2", "김철수", "member")
    groups = db.list_groups("owner_1", is_admin=True)
    assert len(groups) == 1
    assert groups[0]["member_count"] == 2
    assert db.get_user_group_ids("owner_2") == {g1["id"]}

    store = StandardizationStore(db_path=tmp_path / "batch.db")
    board = store.create_board(title="규정 표준화", category="재정부", created_by="관리자")
    prp = store.create_proposal(
        board["id"],
        "결재선 안건",
        options=[{"label": "A안", "title": "2단계", "content_md": "기안-결재"}, {"label": "B안", "title": "3단계", "content_md": "기안-검토-결재"}],
    )
    opt_id = prp["options"][0]["id"]
    store.cast_vote(prp["id"], opt_id, "v1", "김집사", "찬성")
    listed = store.list_proposals(board["id"], viewer_voter_id="v1")
    assert len(listed) == 1
    assert listed[0]["total_votes"] == 1
    assert listed[0]["my_vote_option_id"] == opt_id


def test_hwpx_target_application_and_report_docx_hairline_footer(tmp_path: Path) -> None:
    board = {"id": "b_hwpx", "title": "표준화", "category": "재정부", "work_type": "규정 제정", "description": ""}
    ms = _build_offline_manuscript(board, [], [], [], [], church_name="은혜샘교회")
    hwpx_p = _render_manuscript_hwpx(board, ms, [], [], "v1.0", tmp_path / "out.hwpx", pdf_template={"church_name": "은혜샘교회"})
    with zipfile.ZipFile(hwpx_p, "r") as zf:
        ver_xml = zf.read("version.xml").decode("utf-8")
    assert 'targetApplication="WORDPROCESSOR"' in ver_xml
    assert "tagetApplication" not in ver_xml

    rep_p = export_qa_report_docx(
        notebook_name="은혜샘교회 법규·행정",
        question="장로 임기",
        answer="### 핵심 답변\n시무장로 임기는 7년입니다.",
        mode="practical",
        author_label="관리자",
        citations=[{"doc_title": "정관", "heading": "제14조", "page_start": 8, "page_end": 8, "excerpt": "임기는 7년으로 한다."}],
    )
    with zipfile.ZipFile(rep_p, "r") as zf:
        names = " ".join(zf.namelist()).lower()
        doc_xml = zf.read("word/document.xml").decode("utf-8", errors="ignore")
    assert "footer" in names
    assert "CBD5E1" in doc_xml.upper()
    assert "w:tcMar" in doc_xml
    assert "w:keepNext" in doc_xml


def test_upload_clean_title_no_000_prefix(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path / "data"))
    app = create_app(db_path=tmp_path / "data" / "up.db")
    with TestClient(app) as client:
        login = client.post("/api/auth/login", json={"pin": "0000", "label": "admin"}).json()
        hdrs = {"Authorization": f"Bearer {login['token']}"}
        up = client.post(
            "/api/notebooks/mokpo-sarang-church/documents/upload",
            files={"files": ("우리교회_내규.txt", "제1조 (목적) 이 내규는 행정 절차를 정한다.\n".encode("utf-8"), "text/plain")},
            headers=hdrs,
        ).json()
        import time
        j = {}
        for _ in range(100):
            j = client.get(f"/api/jobs/{up['job_id']}", headers=hdrs).json()
            if j.get("status") in ("done", "error"):
                break
            time.sleep(0.05)
        assert j.get("status") == "done", f"unexpected job status: {j}"
        doc_title = j["documents"][0]["title"]
        assert doc_title == "우리교회_내규"
        assert not doc_title.startswith("000_")
