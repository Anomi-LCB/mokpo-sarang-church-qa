from __future__ import annotations

import base64
import io
import json
import os
import sqlite3
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import AsyncMock, patch

import docx
from fastapi.testclient import TestClient
from PIL import Image
from pptx import Presentation
from pptx.util import Inches

from core.bible import (
    BIBLE_CHAPTER_VERSES,
    extract_scriptures,
    get_chapter_max_verse,
    parse_scripture_ref,
    search_scripture_in_db,
)
from core.database import Database
from core.ingest import ingest_file
from core.lecture_export import (
    _resolved_homework,
    _resolved_worksheet,
    cleanup_stale_exports,
    export_lecture_docx,
    export_lecture_hwpx,
    export_lecture_pptx,
)
from core.lecture_media import _build_visual_html, generate_visual_asset
from core.lecture_store import LectureStore, PlanVersionConflictError
from core.meeting_os import MeetingStore
from core.std_store import StandardizationStore
from server.cli_providers import save_ai_api_key
from server.main import create_app


def _login(client: TestClient, pin: str, label: str, cid: str) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"pin": pin, "label": label, "client_id": cid})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _make_poster_png(path: Path, width: int = 1080, height: int = 1440) -> Path:
    im = Image.new("RGB", (width, height), (30, 58, 95))
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(str(path), format="PNG")
    return path


def test_shared_pool_migrations_and_concurrent_writes(tmp_path: Path) -> None:
    db_path = tmp_path / "m3_pool.db"
    # Simulate a legacy DB missing drift_status and source_pub_id
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """
        CREATE TABLE lecture_plans (
            id TEXT PRIMARY KEY,
            course_id TEXT NOT NULL DEFAULT '',
            week_no INTEGER NOT NULL DEFAULT 1,
            doc_id TEXT NOT NULL DEFAULT '',
            doc_title TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL,
            subtitle TEXT NOT NULL DEFAULT '',
            prep_mode TEXT NOT NULL DEFAULT 'standard',
            audience_preset TEXT NOT NULL DEFAULT 'discipleship',
            duration_minutes INTEGER NOT NULL DEFAULT 50,
            page_start INTEGER NOT NULL DEFAULT 1,
            page_end INTEGER NOT NULL DEFAULT 1,
            chapter_title TEXT NOT NULL DEFAULT '',
            author_intent_note TEXT NOT NULL DEFAULT '',
            core_summary_3lines_json TEXT NOT NULL DEFAULT '[]',
            segments_json TEXT NOT NULL DEFAULT '[]',
            anticipated_qa_json TEXT NOT NULL DEFAULT '[]',
            homework_json TEXT NOT NULL DEFAULT '{}',
            hymns_json TEXT NOT NULL DEFAULT '[]',
            worksheet_json TEXT NOT NULL DEFAULT '{}',
            infographic_json TEXT NOT NULL DEFAULT '{}',
            kakao_cards_json TEXT NOT NULL DEFAULT '{}',
            group_id TEXT NOT NULL DEFAULT '',
            is_shared INTEGER NOT NULL DEFAULT 0,
            owner_id TEXT NOT NULL DEFAULT '',
            owner_label TEXT NOT NULL DEFAULT '교역자',
            version INTEGER NOT NULL DEFAULT 1,
            ai_engine TEXT NOT NULL DEFAULT 'offline',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.commit()
    conn.close()

    store = LectureStore(db_path=db_path)
    with store.connect() as c:
        cols = {str(r["name"]) for r in c.execute("PRAGMA table_info(lecture_plans)").fetchall()}
        assert "drift_status" in cols
        assert "source_pub_id" in cols

    def _worker(idx: int) -> str:
        try:
            p = store.create_plan({"title": f"동시 작성 {idx}", "owner_id": f"u_{idx}"})
            return p["id"]
        finally:
            store.release_thread_conn()

    with ThreadPoolExecutor(max_workers=6) as ex:
        ids = list(ex.map(_worker, range(12)))
    assert len(set(ids)) == 12
    store.close_pooled_connections()


def test_p0_04_private_note_opt_in_scrubbing_and_admin_preservation(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path / "data"))
    db_path = tmp_path / "data" / "p0_04.db"
    app = create_app(db_path=db_path)

    with TestClient(app) as client:
        owner_h = _login(client, "1234", "홍목사", "pastor_hong")
        admin_h = _login(client, "0000", "관리자", "admin_user")

        store: LectureStore = app.state.lecture_store
        secret_body = "비밀 목양 메모 SECRET_TOKEN_4401"
        plan = store.create_plan(
            {
                "title": "P0-04 테스트 강의",
                "owner_id": "pastor_hong",
                "owner_label": "홍목사",
                "is_shared": True,
                "blocks": [
                    {"id": "b_pub1", "type": "thesis", "title": "첫째 논지", "body": "공개 본문 1", "minutes": 10},
                    {"id": "b_priv_mid", "type": "private_note", "title": "중간 비공개 메모", "body": secret_body, "private": True},
                    {"id": "b_pub2", "type": "application", "title": "둘째 적용", "body": "공개 적용 2", "minutes": 10},
                ],
                # Simulate cached worksheet/homework containing leaked private markers
                "worksheet": {
                    "items": [
                        {"no": 1, "prompt_with_blank": "정상 질문 (  )", "answer": "정답"},
                        {"no": 2, "prompt_with_blank": f"[비공개] {secret_body}", "answer": "비밀"},
                    ],
                    "reflection_questions": ["정상 나눔", f"[비공개] 숨길 질문 {secret_body}"],
                },
                "homework": {
                    "memory_verse": "요한복음 3:16",
                    "daily_missions": ["매일 묵상하기", f"[비공개] {secret_body}"],
                },
            }
        )
        pid = plan["id"]

        # 1. Worksheet/homework resolution ALWAYS scrubs private markers & private_note text
        ws = _resolved_worksheet(plan)
        hw = _resolved_homework(plan)
        ws_dump = json.dumps(ws, ensure_ascii=False)
        hw_dump = json.dumps(hw, ensure_ascii=False)
        assert secret_body not in ws_dump and "[비공개]" not in ws_dump
        assert secret_body not in hw_dump and "[비공개]" not in hw_dump
        assert len(ws["items"]) == 1 and len(hw["daily_missions"]) == 1

        # 2. Default export_lecture_pptx MUST NOT inject private_note into speaker notes unless include_private_notes=True
        pptx_default = export_lecture_pptx(plan, theme="sanctuary_dark")
        prs_def = Presentation(str(pptx_default))
        def_notes = "\n".join(sl.notes_slide.notes_text_frame.text for sl in prs_def.slides if sl.has_notes_slide)
        assert secret_body not in def_notes

        pptx_optin = export_lecture_pptx(plan, theme="sanctuary_dark", include_private_notes=True)
        prs_in = Presentation(str(pptx_optin))
        in_notes = "\n".join(sl.notes_slide.notes_text_frame.text for sl in prs_in.slides if sl.has_notes_slide)
        assert secret_body in in_notes

        # 3. API export defaults to include_private_notes=false; owner ?include_private_notes=true works; admin stays stripped
        r_exp_def = client.get(f"/api/lecture/plans/{pid}/export?format=pptx", headers=owner_h)
        assert r_exp_def.status_code == 200
        prs_api_def = Presentation(io.BytesIO(r_exp_def.content))
        assert secret_body not in "\n".join(sl.notes_slide.notes_text_frame.text for sl in prs_api_def.slides if sl.has_notes_slide)

        r_exp_owner = client.get(f"/api/lecture/plans/{pid}/export/pptx?include_private_notes=true", headers=owner_h)
        assert r_exp_owner.status_code == 200
        prs_api_in = Presentation(io.BytesIO(r_exp_owner.content))
        assert secret_body in "\n".join(sl.notes_slide.notes_text_frame.text for sl in prs_api_in.slides if sl.has_notes_slide)

        r_exp_admin = client.get(f"/api/lecture/plans/{pid}/export/pptx?include_private_notes=true", headers=admin_h)
        assert r_exp_admin.status_code == 200
        prs_api_adm = Presentation(io.BytesIO(r_exp_admin.content))
        assert secret_body not in "\n".join(sl.notes_slide.notes_text_frame.text for sl in prs_api_adm.slides if sl.has_notes_slide)

        # 4. Admin editing blocks MUST preserve owner's private_note in original relative position [b_pub1, b_priv_mid, b_pub2]
        r_admin_patch = client.patch(
            f"/api/lecture/plans/{pid}/blocks",
            headers=admin_h,
            json={
                "blocks": [
                    {"id": "b_pub1", "type": "thesis", "title": "수정된 첫째 논지", "body": "관리자가 다듬은 본문", "minutes": 10},
                    {"id": "b_pub2", "type": "application", "title": "둘째 적용", "body": "공개 적용 2", "minutes": 10},
                ]
            },
        )
        assert r_admin_patch.status_code == 200
        # Response to admin still hides private_note
        assert all(b["type"] != "private_note" for b in r_admin_patch.json()["plan"]["blocks"])

        # 5. Lectern pushed_citation blocks private_note by block_id or content even without type='private_note'
        r_lec_block = client.post(
            f"/api/lecture/lectern/{pid}/state",
            headers=owner_h,
            json={"pushed_citation": {"block_id": "b_priv_mid", "quote": secret_body}},
        )
        assert r_lec_block.status_code == 200
        assert r_lec_block.json()["state"]["pushed_citation"] is None

        r_lec_text = client.post(
            f"/api/lecture/lectern/{pid}/state",
            headers=owner_h,
            json={"pushed_citation": {"excerpt": secret_body}},
        )
        assert r_lec_text.status_code == 200
        assert r_lec_text.json()["state"]["pushed_citation"] is None

        # Stored DB plan still retains b_priv_mid right between b_pub1 and b_pub2
        stored = store.get_plan(pid)
        assert stored is not None
        ids_in_order = [b["id"] for b in stored["blocks"]]
        assert ids_in_order == ["b_pub1", "b_priv_mid", "b_pub2"]
        assert stored["blocks"][1]["body"] == secret_body


def test_p0_14_gemini_api_key_and_error_surfacing(tmp_path: Path, monkeypatch) -> None:
    import asyncio
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    db = Database(db_path=tmp_path / "data" / "p0_14.db")
    db.ensure_default_notebook()
    store = LectureStore(db_path=db.db_path)
    save_ai_api_key(db, "gemini_api", "AIza_TEST_KEY_987654")
    plan = store.create_plan({"title": "미디어 테스트 강의"})

    fake_png = base64.b64encode(
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
    ).decode("ascii")

    captured: dict[str, object] = {}

    class _FakeResp:
        def __init__(self, status_code: int, payload: dict, text: str = "") -> None:
            self.status_code = status_code
            self._payload = payload
            self.text = text

        def json(self):
            return self._payload

    class _FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url: str, headers=None, json=None):
            captured["url"] = url
            captured["headers"] = headers
            return _FakeResp(200, {"predictions": [{"bytesBase64Encoded": fake_png}]})

    with patch("core.lecture_media.httpx.AsyncClient", _FakeClient), \
         patch("core.lecture_media._render_html_to_png", return_value=False):
        asset = asyncio.run(generate_visual_asset(db, store, plan, preset_id="scripture_card", use_ai=True))

    assert "generativelanguage.googleapis.com" in str(captured["url"])
    assert captured["headers"]["x-goog-api-key"] == "AIza_TEST_KEY_987654"
    assert asset["engine"].startswith("gemini:imagen-3")

    # Failure case surfaces real HTTP error reason cleanly
    class _ErrClient(_FakeClient):
        async def post(self, url: str, headers=None, json=None):
            return _FakeResp(403, {}, text="PERMISSION_DENIED: quota exceeded")

    with patch("core.lecture_media.httpx.AsyncClient", _ErrClient), \
         patch("core.lecture_media._render_html_to_png", return_value=False):
        asset_err = asyncio.run(generate_visual_asset(db, store, plan, preset_id="scripture_card", use_ai=True))

    assert "403" in asset_err.get("ai_error", "")
    assert "PERMISSION_DENIED" in asset_err.get("ai_error", "")


def test_p0_15_poster_fit_contain_hwpx_image_embed_autofit_and_cleanup(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path / "data"))
    db_path = tmp_path / "data" / "p0_15.db"
    store = LectureStore(db_path=db_path)
    plan = store.create_plan({"title": "3:4 포스터 레이아웃 검증"})

    aid = "img_poster34"
    poster_path = Path(tmp_path / "data" / "exports" / "lectures" / "assets" / plan["id"] / f"{aid}.png")
    _make_poster_png(poster_path, 1080, 1440)  # 3:4 tall poster

    plan = store.update_plan(
        plan["id"],
        {
            "visual_assets": [{"id": aid, "file_name": f"{aid}.png", "mime_type": "image/png"}],
            "blocks": [
                {
                    "id": "b_img",
                    "type": "illustration",
                    "title": "세로 포스터 블록",
                    "body": "본문 설명",
                    "image_asset_id": aid,
                    "image_caption": "세로 3:4 포스터 캡션",
                    "minutes": 10,
                }
            ],
        },
    )
    assert plan is not None

    # PPTX: fit-contain strictly inside (5.2 x 3.45 in) above caption y=6.05 and slide height 7.5 in
    pptx_path = export_lecture_pptx(plan, theme="sanctuary_dark")
    prs = Presentation(str(pptx_path))
    pics = [sh for sl in prs.slides for sh in sl.shapes if sh.shape_type == 13]
    assert len(pics) == 1
    pic = pics[0]
    assert pic.width <= Inches(5.2) + 100
    assert pic.height <= Inches(3.45) + 100
    assert (pic.top + pic.height) < Inches(6.05)
    assert abs((pic.width / pic.height) - (1080 / 1440)) < 0.02

    # DOCX: fit-contain strictly within max_h=10.0 cm
    docx_path = export_lecture_docx(plan, variant="teacher", theme="academy_workbook")
    d_obj = docx.Document(str(docx_path))
    assert len(d_obj.inline_shapes) == 1
    ish = d_obj.inline_shapes[0]
    assert ish.height <= 10.0 * 360000 + 2000  # Cm(10.0) in EMU
    assert abs((ish.width / ish.height) - (1080 / 1440)) < 0.02

    # HWPX: embeds BinData image & <hp:pic> XML cleanly
    hwpx_path = export_lecture_hwpx(plan, variant="teacher", theme="academy_workbook")
    with zipfile.ZipFile(hwpx_path, "r") as zf:
        names = set(zf.namelist())
        assert any(n.startswith("BinData/") for n in names)
        assert "hp:pic" in zf.read("Contents/section0.xml").decode("utf-8")
        assert "BinData/" in zf.read("Contents/content.hpf").decode("utf-8")

    # Card-news HTML auto-fit script & overflow-wrap present
    html_card = _build_visual_html(
        {"id": "promo_poster", "width": 1080, "height": 1440},
        {"id": "swiss_line", "label": "스위스", "bg": "#FAF9F5", "surface": "#FFF", "ink": "#111", "muted": "#555", "accent": "#1E3A5F", "accent_soft": "#DCE5F0"},
        {"title": "매우 긴 한글 제목 " * 8, "subtitle": "부제", "doc_title": "교재", "pages": "p.1", "duration": "40분", "quote": "", "scripture_title": "", "scripture_body": "", "steps": [], "missions": []},
    )
    assert "data-autofit" in html_card
    assert "scrollHeight>stage.clientHeight" in html_card

    # Cleanup removes stale exports and stale .tmp files but preserves assets/
    stale_tmp = pptx_path.parent / ".stale_test.pptx.tmp"
    stale_tmp.write_bytes(b"temp")
    old_t = time.time() - 9 * 86400
    os.utime(pptx_path, (old_t, old_t))
    os.utime(stale_tmp, (old_t, old_t))
    removed = cleanup_stale_exports(max_age_days=7)
    assert removed >= 2
    assert poster_path.exists()


def test_p0_16_bible_boundary_66_book_verse_bounds_and_syntax(tmp_path: Path) -> None:
    assert len(BIBLE_CHAPTER_VERSES) == 66
    assert get_chapter_max_verse("요한복음", 3) == 36
    assert get_chapter_max_verse("시", 119) == 176

    # Verse upper-bound validation
    assert parse_scripture_ref("요 3:36") is not None
    assert parse_scripture_ref("요 3:37") is None
    assert parse_scripture_ref("시 119:176") is not None
    assert parse_scripture_ref("시 119:177") is None
    assert parse_scripture_ref("요 3:16-99") is None

    # Comma lists & cross-chapter ranges & 1-chapter books
    p_comma = parse_scripture_ref("요 3:16, 18")
    assert p_comma is not None and p_comma["verses"] == [16, 18]
    assert extract_scriptures("핵심 구절은 요 3:16, 18 입니다.", normalize=True) == ["요한복음 3:16", "요한복음 3:18"]

    p_cross = parse_scripture_ref("창 1:26-2:3")
    assert p_cross is not None
    assert p_cross["chapter"] == 1 and p_cross["chapter_end"] == 2
    assert p_cross["verse_start"] == 26 and p_cross["verse_end"] == 3
    assert p_cross["canonical"] == "창세기 1:26-2:3"

    p_jude = parse_scripture_ref("유 20절")
    assert p_jude is not None and p_jude["book"] == "유다서" and p_jude["chapter"] == 1 and p_jude["verse_start"] == 20
    p_phm = parse_scripture_ref("몬 10절")
    assert p_phm is not None and p_phm["book"] == "빌레몬서" and p_phm["chapter"] == 1 and p_phm["verse_start"] == 10
    assert parse_scripture_ref("유 26절") is None  # Jude has 25 verses

    # DB boundary: '요 3:1' MUST NOT match '요 3:16' or '요 3:10'
    db = Database(db_path=tmp_path / "p0_16.db")
    db.ensure_default_notebook()
    f_only16 = tmp_path / "only16.txt"
    f_only16.write_text("하나님이 세상을 이처럼 사랑하사 요 3:16 과 요 3:10 을 주셨습니다. 또 유 20절을 기억하십시오.", encoding="utf-8")
    ingest_file(db, "mokpo-sarang-church", f_only16, title="요한복음 강해")

    res_3_1 = search_scripture_in_db(db, "요 3:1", notebook_id="mokpo-sarang-church")
    assert res_3_1["total"] == 0, f"False match for 요 3:1: {res_3_1}"

    res_3_16 = search_scripture_in_db(db, "요 3:16", notebook_id="mokpo-sarang-church")
    assert res_3_16["total"] == 1

    res_jude = search_scripture_in_db(db, "유 20절", notebook_id="mokpo-sarang-church")
    assert res_jude["total"] == 1


def test_domain3_tri_pillar_lectern_optimistic_lock_drift_and_flagship3(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(tmp_path / "data"))
    db_path = tmp_path / "data" / "domain3_flagship3.db"
    app = create_app(db_path=db_path)

    with TestClient(app) as client:
        db: Database = app.state.db
        std_store: StandardizationStore = app.state.std_store
        mtg_store: MeetingStore = app.state.meeting_store
        lec_store: LectureStore = app.state.lecture_store

        admin_h = _login(client, "0000", "관리자", "adm_d3")

        # Seed a book + a church bylaw doc + a public meeting + a secret admin_only meeting
        book_f = tmp_path / "bylaw_book.txt"
        book_f.write_text(
            "--- p.1 ---\n"
            "교회 행정 제1조 (재정 지출 원칙) 모든 부서 예산 청구는 14일 이내에 제출하여야 하며 500,000원 이상은 당회 재적 과반수 승인을 받는다.\n"
            "성경 근거는 요한복음 3:16 과 고린도전서 14:40 입니다.\n",
            encoding="utf-8",
        )
        doc_id = ingest_file(db, "mokpo-sarang-church", book_f, title="목포사랑의교회 행정 세칙", category="행정 세칙", priority=80)[0]["id"]

        mtg_store.create_meeting(
            db,
            {
                "meeting_type": "당회",
                "title": "2026년 1차 정기 당회 재정 결의",
                "meeting_date": "2026-03-01",
                "total_members": 10,
                "present_members": 8,
                "agenda": [{"title": "재정 지출 14일 기한 확인", "resolution": "500,000원 이상 당회 과반수 승인 시행", "result": "가결"}],
            },
        )
        # Seed an admin_only meeting and verify Tri-Pillar Graph excludes it
        secret_mtg = mtg_store.create_meeting(
            db,
            {
                "meeting_type": "당회",
                "title": "비공개 징계 인사 회의 SECRET_MTG_99",
                "meeting_date": "2026-03-02",
                "total_members": 10,
                "present_members": 8,
                "notes": "요한복음 3:16 관련 비공개 징계",
            },
        )
        with mtg_store.connect() as mc:
            try:
                mc.execute("ALTER TABLE meeting_records ADD COLUMN resolution_visibility TEXT NOT NULL DEFAULT 'public'")
            except sqlite3.OperationalError:
                pass
            mc.execute("UPDATE meeting_records SET resolution_visibility = 'admin_only' WHERE id = ?", (secret_mtg["id"],))

        # 1. Tri-Pillar Evidence Graph (matching TriPillarGraphDrawer.tsx contract)
        r_graph = client.get(f"/api/lecture/tri-pillar-graph?ref=요 3:16&doc_id={doc_id}", headers=admin_h)
        assert r_graph.status_code == 200
        g = r_graph.json()
        assert isinstance(g["scripture"], list) and len(g["scripture"]) >= 1
        assert g["scripture"][0]["ref"] == "요한복음 3:16"
        assert g["scripture_ref"]["canonical"] == "요한복음 3:16"
        assert len(g["book_hits"]) >= 1
        assert all("title" in bh and "snippet" in bh for bh in g["book_hits"])
        assert all("title" in ph and "snippet" in ph for ph in g["polity_hits"])
        assert len(g["hymns"]) >= 1
        assert len(g["nodes"]) >= 3 and len(g["edges"]) >= 1
        assert all("SECRET_MTG_99" not in r["title"] for r in g["resolutions"])

        # Empty ref should still return scripture as a list (no .length TypeError in UI)
        r_graph_empty = client.get("/api/lecture/tri-pillar-graph?ref=&doc_id=", headers=admin_h)
        assert r_graph_empty.status_code == 200
        assert r_graph_empty.json()["scripture"] == []

        # 2. Flagship #3: Policy-to-Pulpit Transpiler from std_publications
        board = std_store.create_board(title="재정 지출 표준화", category="재정부")
        pub = std_store.create_publication(
            board_id=board["id"],
            version_label="v1.0",
            title="재정 지출 및 청원 표준 규정집",
            pdf_path="",
            docx_path="",
            html_snapshot="<html></html>",
            committee_report={"ok": True},
            law_audit=[{"source": "정관 제1조", "status": "정합", "note": "이상 없음"}],
            manuscript={
                "executive_summary": "모든 지출 결의는 14일 이내 제출하고 500,000원 이상은 당회 과반수 결의를 거친다.",
                "chapters": [
                    {
                        "title": "제1장 재정 원칙",
                        "articles": [
                            {
                                "number": "제1조",
                                "title": "지출 승인 기준",
                                "body": "부서 예산 청구는 14일 이내 제출하며 500,000원 이상은 재적 과반수 승인을 받는다.",
                            }
                        ],
                    }
                ],
                "checklists": [{"title": "신규 사역자 온보딩", "items": ["14일 전 청구서 작성", "담당 교역자 사전 결재"]}],
                "standard_forms": [{"title": "예산 지출 청구서"}],
            },
        )
        std_store.mark_publication_linked_doc(pub["id"], doc_id)

        r_transpile = client.post(
            "/api/lecture/transpile-from-policy",
            headers=admin_h,
            json={"pub_id": pub["id"], "target_audience": "officer_training", "duration_minutes": 40},
        )
        assert r_transpile.status_code == 200, r_transpile.text
        tr = r_transpile.json()
        assert tr["ok"] is True
        t_plan = tr["plan"]
        assert t_plan["source_pub_id"] == pub["id"]
        assert t_plan["drift_status"] == "verified"
        assert all(b["type"] != "private_note" for b in t_plan["blocks"])
        assert tr["numeric_precision"]["passed"] is True
        assert "14일" in "".join(tr["numeric_precision"]["preserved_tokens"])
        assert len(tr["kakao_notice"]["pre_notice"].splitlines()) <= 5
        outs = tr["generated_outputs"]
        assert Path(outs["pptx_path"]).exists()
        assert Path(outs["worksheet_docx_path"]).exists()
        assert Path(outs["onboarding_hwpx_path"]).exists()
        assert Path(outs["onboarding_docx_path"]).exists()
        assert Path(outs["card_news_svg_path"]).exists()
        assert Path(outs["card_news_png_path"]).exists()

        # 3. Dual-Screen Lectern Broadcast State + RealtimeEventBus emission
        with patch.object(app.state.events, "publish", wraps=app.state.events.publish) as spy_pub:
            r_lpost = client.post(
                f"/api/lecture/lectern/{t_plan['id']}/state",
                headers=admin_h,
                json={"active_block_idx": 2, "black_screen": True, "pushed_citation": {"doc_id": doc_id, "page": 1}},
            )
            assert r_lpost.status_code == 200
            assert r_lpost.json()["state"]["active_block_idx"] == 2
            assert r_lpost.json()["state"]["black_screen"] is True

            r_lget = client.get(f"/api/lecture/lectern/{t_plan['id']}/state", headers=admin_h)
            assert r_lget.status_code == 200
            assert r_lget.json()["state"]["pushed_citation"]["page"] == 1

            assert any(
                call.args and call.args[0] == "lectern_state" and call.kwargs.get("plan_id") == t_plan["id"]
                for call in spy_pub.call_args_list
            )

        # 4. Optimistic locking HTTP 409
        cur_ver = t_plan["version"]
        r_ok = client.patch(
            f"/api/lecture/plans/{t_plan['id']}",
            headers=admin_h,
            json={"title": "업데이트된 강의 제목", "expected_version": cur_ver},
        )
        assert r_ok.status_code == 200
        assert r_ok.json()["plan"]["version"] == cur_ver + 1

        r_conflict = client.patch(
            f"/api/lecture/plans/{t_plan['id']}/blocks",
            headers=admin_h,
            json={"blocks": t_plan["blocks"], "expected_version": cur_ver},
        )
        assert r_conflict.status_code == 409

        # 5. Citation Drift Detection & Healing
        # Simulate source document replacement shifting quote from page 1 -> page 2
        quote_target = "부서 예산 청구는 14일 이내 제출하며 500,000원 이상은 재적 과반수 승인을 받는다."
        with db.write_tx() as conn:
            conn.execute("DELETE FROM pages WHERE doc_id = ?", (doc_id,))
            conn.execute(
                "INSERT INTO pages(doc_id, notebook_id, page_no, text, is_ocr, has_table, has_form) VALUES (?, 'mokpo-sarang-church', 1, '표지 및 개정 목차 안내 페이지입니다.', 0, 0, 0)",
                (doc_id,),
            )
            conn.execute(
                "INSERT INTO pages(doc_id, notebook_id, page_no, text, is_ocr, has_table, has_form) VALUES (?, 'mokpo-sarang-church', 2, ?, 0, 0, 0)",
                (doc_id, quote_target),
            )

        r_drift = client.get(f"/api/lecture/plans/{t_plan['id']}/drift", headers=admin_h)
        assert r_drift.status_code == 200
        assert r_drift.json()["drift_status"] == "shifted"
        assert len(r_drift.json()["shifted_citations"]) >= 1

        r_heal = client.post(f"/api/lecture/plans/{t_plan['id']}/heal-drift", headers=admin_h)
        assert r_heal.status_code == 200
        assert r_heal.json()["drift_status"] == "verified"
        assert r_heal.json()["healed_count"] >= 1
        healed_plan = lec_store.get_plan(t_plan["id"])
        assert healed_plan is not None and healed_plan["drift_status"] == "verified"
