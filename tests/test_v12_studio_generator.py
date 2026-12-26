from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

import core.config as cfg
from core.config import APP_VERSION, DEFAULT_NOTEBOOK_ID
from server.main import create_app


def _reset_data_dir(monkeypatch, data_dir: Path) -> None:
    monkeypatch.setenv("CHURCH_SEARCH_DATA_DIR", str(data_dir))
    cfg._CACHED_DATA_DIR = None
    cfg._CACHED_OVERRIDE = None


def _login(client: TestClient, pin: str, label: str, cid: str) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"pin": pin, "label": label, "client_id": cid})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _seed_studio_corpus(db) -> list[str]:
    docs = [
        (
            "doc_std_const",
            "총회헌법 테스트",
            "교단 헌법",
            100,
            12,
            "제12조(장로의 자격)",
            "장로 후보자는 만 40세 이상이며 무흠 세례교인 7년 이상 경과한 자로서 공동의회 3분의 2 이상의 득표로 선출한다. 공고는 7일 전에 시행하며 당회가 추천한다.",
        ),
        (
            "doc_std_bylaw",
            "시행세칙 테스트",
            "행정·실무 규정",
            80,
            37,
            "제47조(후보자 추천 나이)",
            "제47조(장로, 안수집사, 권사 후보자의 추천 나이) 2023년부터 공동의회 날짜를 기준으로 만 65세 이하로 한다. 유급직원은 만 60세 미만이며 당회 결의로 만 65세까지 연장할 수 있다.",
        ),
    ]
    ids = []
    for doc_id, title, cat, prio, pno, heading, body in docs:
        ids.append(doc_id)
        db.upsert_document(
            {
                "id": doc_id,
                "notebook_id": DEFAULT_NOTEBOOK_ID,
                "title": title,
                "original_filename": f"{doc_id}.txt",
                "stored_path": "",
                "file_type": "txt",
                "category": cat,
                "priority": prio,
                "page_count": pno,
                "ocr_pages": 0,
                "total_chars": len(body),
                "status": "ready",
                "error_msg": "",
            }
        )
        db.replace_document_content(
            doc_id,
            DEFAULT_NOTEBOOK_ID,
            [{"page_no": pno, "text": body, "is_ocr": False, "has_table": False, "has_form": False}],
            [
                {
                    "page_start": pno,
                    "page_end": pno,
                    "heading": heading,
                    "section_path": "제5장 직분",
                    "content": body,
                    "parent_key": "",
                    "context_header": f"[{title} | {heading}]",
                    "parent_content": "",
                    "chunk_type": "clause",
                }
            ],
        )
    return ids


def test_studio_all_9_types_exports_and_crud(tmp_path: Path, monkeypatch) -> None:
    assert tuple(int(x) for x in APP_VERSION.split(".")[:2]) >= (12, 0)
    data_dir = tmp_path / "data"
    _reset_data_dir(monkeypatch, data_dir)
    app = create_app(db_path=data_dir / "church_search.db")

    with TestClient(app) as client:
        headers = _login(client, "0000", "관리자", "adm_studio")
        doc_ids = _seed_studio_corpus(app.state.db)

        r_types = client.get("/api/studio/types", headers=headers)
        assert r_types.status_code == 200
        types_list = r_types.json()["types"]
        assert len(types_list) == 9
        type_ids = [t["id"] for t in types_list]

        created_by_type: dict[str, str] = {}
        for tid in type_ids:
            r_gen = client.post(
                "/api/studio/generate",
                headers=headers,
                json={
                    "notebook_id": DEFAULT_NOTEBOOK_ID,
                    "artifact_type": tid,
                    "doc_ids": doc_ids,
                    "topic": "장로 후보자 추천 나이",
                },
            )
            assert r_gen.status_code == 200, f"{tid} failed: {r_gen.text}"
            art = r_gen.json()["artifact"]
            assert art["artifact_type"] == tid
            assert art["grounding_score"] == 100.0
            assert art["verified_citations"] >= 1
            assert art["markdown_text"].strip()
            assert art["payload"].get("kind") == tid
            created_by_type[tid] = art["id"]

        # Verify all 5 real export formats
        exp_checks = [
            (created_by_type["briefing"], "md", b"---"),
            (created_by_type["governance_brief"], "docx", b"PK"),
            (created_by_type["matrix"], "xlsx", b"PK"),
            (created_by_type["visual_deck"], "pptx", b"PK"),
            (created_by_type["mindmap"], "svg", b"<svg"),
        ]
        for aid, fmt, magic in exp_checks:
            r_exp = client.get(f"/api/studio/artifacts/{aid}/export/{fmt}", headers=headers)
            assert r_exp.status_code == 200, f"export {fmt} failed: {r_exp.status_code}"
            assert r_exp.content.lstrip().startswith(magic), f"{fmt} invalid header"

        # Batch 4-pack generation
        r_batch = client.post(
            "/api/studio/generate-batch",
            headers=headers,
            json={
                "notebook_id": DEFAULT_NOTEBOOK_ID,
                "artifact_types": ["briefing", "faq", "audio_overview", "mindmap"],
                "doc_ids": doc_ids,
                "topic": "유급직원",
            },
        )
        assert r_batch.status_code == 200, r_batch.text
        assert len(r_batch.json()["artifacts"]) == 4

        # List, patch (rename + pin), get, delete
        r_list = client.get(f"/api/studio/artifacts?notebook_id={DEFAULT_NOTEBOOK_ID}", headers=headers)
        assert r_list.status_code == 200
        assert r_list.json()["total"] == 13

        target_id = created_by_type["audio_overview"]
        r_patch = client.patch(
            f"/api/studio/artifacts/{target_id}",
            headers=headers,
            json={"title": "장로 추천 오디오 요약", "pinned": True},
        )
        assert r_patch.status_code == 200
        assert r_patch.json()["artifact"]["pinned"] is True
        assert r_patch.json()["artifact"]["title"] == "장로 추천 오디오 요약"

        r_del = client.delete(f"/api/studio/artifacts/{target_id}", headers=headers)
        assert r_del.status_code == 200
        assert client.get(f"/api/studio/artifacts/{target_id}", headers=headers).status_code == 404

        # Error handling
        assert (
            client.post(
                "/api/studio/generate",
                headers=headers,
                json={"notebook_id": DEFAULT_NOTEBOOK_ID, "artifact_type": "unknown_type"},
            ).status_code
            == 400
        )
        assert (
            client.get(
                f"/api/studio/artifacts/{created_by_type['briefing']}/export/exe",
                headers=headers,
            ).status_code
            == 400
        )
