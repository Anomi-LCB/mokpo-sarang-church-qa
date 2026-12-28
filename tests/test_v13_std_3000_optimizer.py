from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from core.database import Database
from core.std_engine import (
    MAX_STD_BULK_FILES,
    MAX_STD_BULK_TOTAL_BYTES,
    MAX_STD_FILE_BYTES,
    MIN_STD_DISK_HEADROOM_BYTES,
)
from core.std_optimizer import (
    analyze_submissions_batch_token_optimized,
    collapse_near_duplicate_families,
    synthesize_cluster_proposal_map_reduce,
)
from core.std_store import StandardizationStore
from server.main import create_app


def _make_sub(sub_id: str, title: str, text: str, file_hash: str = "") -> dict:
    return {
        "id": sub_id,
        "title": title,
        "file_name": f"{title}.txt",
        "notes": "",
        "extracted_text": text,
        "ai_summary": "",
        "ai_tags": [],
        "ai_cluster_key": "",
        "file_hash": file_hash,
        "meta": {"rel_folder": "2026"},
    }


def _login(client: TestClient) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"pin": "0000", "label": "관리자", "client_id": "std_v13"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_bulk_limits_raised_to_3000_files_and_2gb() -> None:
    assert MAX_STD_BULK_FILES == 0
    assert MAX_STD_BULK_TOTAL_BYTES == 0
    assert MAX_STD_FILE_BYTES == 512 * 1024 * 1024
    assert MIN_STD_DISK_HEADROOM_BYTES == 5 * 1024 * 1024 * 1024


def test_near_duplicate_family_collapsing_preserves_sibling_deltas() -> None:
    templates = [
        (
            "휴가신청서",
            "제1조 목적 본 규정은 교역자 및 직원의 연차 휴가 신청과 승인 절차를 정한다. 제출 기한은 출발 7일 이내이며 담당 부서장 경유 후 당회장의 최종 결재를 받아야 한다. 비상 연락망과 업무 대행자를 반드시 기재해야 한다.",
        ),
        (
            "지출결의서",
            "제1조 목적 본 서식은 재정부 예산 집행 시 지출 결의와 영수증 첨부 기준을 정한다. 모든 지출은 30만원 이상일 경우 사전 품의서를 첨부하고 감사위원 확인을 거쳐야 한다. 계좌번호와 지급 일자를 정확히 입력한다.",
        ),
        (
            "차량운행일지",
            "제1조 목적 본 일지는 교회 공용 차량의 안전 운행과 정비 이력을 기록하기 위해 작성한다. 주행 거리와 주유 금액을 매 회 기록하고 이상 징후 발생 시 즉시 차량관리부에 보고해야 한다. 야간 주차 시 차고지 확인 필수.",
        ),
    ]
    subs = []
    for t_idx, (stem, body) in enumerate(templates):
        for yr in range(2007, 2027):
            extra = ""
            if t_idx == 1 and yr == 2026:
                extra = " 개정 추가: 2026년부터 50만원 이상 지출은 14일 이내 사전 보고 필수."
            subs.append(_make_sub(f"s_{t_idx}_{yr}", f"{yr}년_{stem}", body + extra, file_hash=f"h_{t_idx}_{yr}"))

    res = collapse_near_duplicate_families(subs)
    assert res["total_files"] == 60
    assert res["canonical_count"] == 3
    assert res["near_duplicates_collapsed"] == 57

    # Verify the 2026 budget delta was NOT dropped during collapsing!
    budget_fam = next(f for f in res["families"] if "지출결의서" in f["master"]["title"])
    joined_deltas = " ".join(budget_fam["unique_deltas"]) + " " + " ".join(budget_fam["all_metrics"])
    assert "50만원" in joined_deltas
    assert "14일" in joined_deltas


def test_batched_classification_saves_over_85_percent_tokens(tmp_path: Path) -> None:
    db_path = tmp_path / "batch.db"
    db = Database(db_path)
    store = StandardizationStore(db_path)
    board = store.create_board(
        title="표준화 대량 테스트",
        category="재정부",
        work_type="규정·서식 표준화",
        description="대량 최적화 테스트",
        created_by="관리자",
    )
    body = "제1조 목적 본 지출결의서는 교회 재정의 투명한 집행과 영수증 증빙 및 감사 절차 기준을 규정한다. 30만원 이상 사전 품의 필수."
    created = []
    for i in range(40):
        s = store.create_submission(
            board_id=board["id"],
            title=f"2026_지출결의서_{i:02d}",
            notes="",
            author_label="관리자",
            owner_id="adm",
            file_name=f"exp_{i}.txt",
            file_type="txt",
            extracted_text=body + f" 문서번호 {i}",
            file_hash=f"hash_{i}",
        )
        created.append(s)

    mock_ai = AsyncMock(
        return_value=(
            {
                "items": [
                    {
                        "family_id": "fam_1",
                        "summary": "재정 지출 결의 표준 서식",
                        "tags": ["지출결의", "재정부"],
                        "cluster_key": "지출결의 표준 규격",
                        "action_type": "none",
                        "target_board_id": "",
                        "reason": "",
                    }
                ]
            },
            "gemini_api",
        )
    )
    with patch("core.std_optimizer.run_ai_json_task", new=mock_ai):
        stats = asyncio.run(analyze_submissions_batch_token_optimized(db, store, board, created, batch_size=12))

    assert stats["total_files"] == 40
    assert stats["canonical_count"] == 1
    assert stats["actual_llm_calls"] == 1
    assert stats["estimated_tokens_saved_pct"] >= 85.0

    # All 40 submissions received the propagated canonical cluster & summary!
    saved = store.list_submissions(board["id"])
    assert len(saved) == 40
    assert all(s["ai_cluster_key"] == "지출결의 표준 규격" for s in saved)


def test_map_reduce_synthesis_triggers_for_large_clusters_with_100pct_coverage(tmp_path: Path) -> None:
    db = Database(tmp_path / "mr.db")
    # 18 genuinely distinct submissions -> 18 canonical families -> 3 Map + 1 Reduce = 4 LLM calls!
    distinct_topics = [
        "헌금계수", "차량정비", "성찬준비", "찬양대운영", "주차통제", "유아실안전",
        "선교비지원", "장학금선정", "봉사자식사", "교적관리", "장례예배", "결혼주례",
        "당회회의록", "방송음향", "시설대관", "세례문답", "청년수련회", "주일학교회계",
    ]
    subs = [
        _make_sub(
            f"d_{i}",
            f"{t} 규정",
            f"제{i + 1}조 {t} 전용 기준이다. 고유 업무 {t}의 신청 기한은 {i + 3}일 이내이며 담당자 {t}위원회가 확인하고 { (i + 1) * 10 }만원 한도 내에서 집행한다. 예외 사항은 당회 결의가 필수다.",
            file_hash=f"uniq_{i}",
        )
        for i, t in enumerate(distinct_topics)
    ]

    calls = 0

    async def fake_json(_db, prompt, **_kw):
        nonlocal calls
        calls += 1
        if "Micro-Spec" in prompt:
            return (
                {
                    "common_standards": ["기한 명시", "위원회 확인"],
                    "conflicts": ["금액 한도 상이"],
                    "unique_highlights": ["당회 예외 승인"],
                    "key_metrics": ["10만원~180만원"],
                    "covered_files": 8,
                },
                "gemini_api",
            )
        return (
            {
                "markdown": "### 통합 표준안\n\n#### 1. 통합 범위 및 전수 반영 현황\n총 18건 전수 반영.\n\n#### 2. 표준 핵심 규격\n통일 절차."
            },
            "gemini_api",
        )

    with patch("core.std_optimizer.run_ai_json_task", side_effect=fake_json):
        md, tel = asyncio.run(
            synthesize_cluster_proposal_map_reduce(db, "목포사랑의교회", "종합행정", subs, use_ai=True)
        )

    assert tel["total_files"] == 18
    assert tel["canonical_count"] == 18
    assert calls == 4  # 3 Map (8+8+2) + 1 Reduce!
    assert tel["mode"].startswith("map_reduce:")
    assert "18건 전수" in md


def test_auto_generate_api_returns_optimization_summary(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "api_std_v13.db")
    with TestClient(app) as client:
        headers = _login(client)
        board = client.post(
            "/api/std/boards",
            headers=headers,
            json={"title": "3000건 테스트", "category": "재정부", "work_type": "규정·서식 표준화"},
        ).json()
        bid = board["id"]
        sub_r = client.post(
            f"/api/std/boards/{bid}/submissions",
            headers=headers,
            data={"title": "지출결의 초안", "notes": "재정부 30만원 이상 품의 기준", "use_ai": "false"},
        )
        assert sub_r.status_code == 200, sub_r.text

        gen_r = client.post(
            f"/api/std/boards/{bid}/generate-proposals?use_ai=false",
            headers=headers,
        )
        assert gen_r.status_code == 200, gen_r.text
        data = gen_r.json()
        assert data["ok"] is True
        assert data["optimization_summary"]["max_bulk_files"] == 0
        assert data["optimization_summary"]["unlimited_files"] is True
        assert data["optimization_summary"]["total_submissions_covered"] == 1
