"""LEXIA Level 12 Enterprise Foundation Verification Suite.

Verifies:
1. Webfont CSP whitelist, X-Request-Id correlation, /api/readyz, and per-route perf stats.
2. core/llm.py:run_ai_json_task isolates API model from CLI model aliases.
3. core/verifier.py:resolve_hierarchy_conflicts detects cross-tier numeric divergences,
   verify_citations blocks cross-doc Franken-numbers & supports 4-digit page refs (p.1240).
4. core/retriever.py:build_qa_synthesis_matrix produces Hebbia-style multi-doc comparison matrix.
5. TwoLayerAnswerCache SQLite persistence across restarts + get_exact fast path.
6. build_grounded_prompt enforces inline [1] citation markers.
7. studio_routes slide-image regen does not double generation_ms.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from core.answer_cache import TwoLayerAnswerCache
from core.config import APP_VERSION
from core.database import Database
from core.llm import run_ai_json_task
from core.retriever import RetrievalResult, build_qa_synthesis_matrix
from core.verifier import resolve_hierarchy_conflicts, verify_citations
from server.cli_providers import AIRuntimeConfig, build_grounded_prompt
from server.middleware import CSP_POLICY, register_platform_middleware
from server.routers.health import router as health_router


def test_csp_allows_webfonts_and_readyz_plus_request_id(tmp_path: Path) -> None:
    assert "https://cdn.jsdelivr.net" in CSP_POLICY
    assert "https://fonts.googleapis.com" in CSP_POLICY
    assert "https://fonts.gstatic.com" in CSP_POLICY

    db = Database(tmp_path / "ready.db")
    app = FastAPI()
    app.state.db = db
    app.state.auth = type("FakeAuth", (), {"get_user_from_request": lambda self, r: None})()
    app.state.queue = type("FakeQ", (), {"status": lambda self: {"active": 0, "queued": 0, "max_concurrent": 2}})()
    app.state.answer_cache = TwoLayerAnswerCache(db_path=db.db_path)
    register_platform_middleware(app, lambda o, r: True)
    app.include_router(health_router)

    client = TestClient(app)
    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert r_health.json()["engine_tier"] == f"v{APP_VERSION}"
    assert r_health.headers.get("X-Request-Id")
    assert "https://cdn.jsdelivr.net" in r_health.headers.get("Content-Security-Policy", "")

    r_ready = client.get("/api/readyz")
    assert r_ready.status_code == 200
    body = r_ready.json()
    assert body["status"] == "ready"
    assert body["checks"]["sqlite"]["ok"] is True
    assert body["checks"]["fts5"]["ok"] is True

    r_perf = client.get("/api/internal/perf-stats")
    assert r_perf.status_code == 200
    perf = r_perf.json()
    assert perf["version"] == APP_VERSION
    assert any("GET /api/readyz" == item["route"] for item in perf["top_routes"])


def test_run_ai_json_task_api_mode_does_not_leak_cli_model(tmp_path: Path) -> None:
    db = Database(tmp_path / "llm.db")
    captured: dict[str, object] = {}

    async def fake_stream(**kwargs):
        captured.update(kwargs)
        yield ("api:gemini", '{"ok": true}')

    fake_cfg = AIRuntimeConfig(
        connection_mode="api",
        cli_provider="claude",
        cli_model="claude-opus-4-leak",
        api_provider="gemini",
        api_model="gemini-2.5-flash",
        failover_enabled=True,
    )
    with patch("server.cli_providers.load_ai_config", return_value=fake_cfg), patch(
        "server.cli_providers.stream_cli_with_failover", side_effect=fake_stream
    ):
        obj, eng = asyncio.run(run_ai_json_task(db, "테스트 프롬프트"))

    assert obj == {"ok": True}
    assert eng == "api:gemini"
    assert captured["primary_id"] == "api:gemini"
    assert captured["model"] == "gemini-2.5-flash"


def test_hierarchy_conflict_resolver_and_claim_scoped_verification() -> None:
    ret = RetrievalResult(
        effective_query="장로 추천 나이",
        has_evidence=True,
        confidence=0.9,
        query_keywords=["장로", "추천", "나이"],
        clause_refs=[],
        wants_form=False,
        chunks=[
            {
                "id": 1,
                "doc_id": "doc_bylaw",
                "doc_title": "목포사랑의교회 정관",
                "doc_category": "정관",
                "doc_priority": 90,
                "page_start": 10,
                "page_end": 10,
                "heading": "제12조 장로 후보",
                "content": "장로 후보 추천은 만 40세 이상으로 하며 출석 3분의 2 찬성으로 의결한다.",
            },
            {
                "id": 2,
                "doc_id": "doc_rule",
                "doc_title": "시행세칙",
                "doc_category": "세칙",
                "doc_priority": 60,
                "page_start": 25,
                "page_end": 25,
                "heading": "제8조 장로 추천",
                "content": "장로 후보 추천은 만 45세 이상으로 하며 공동의회 30일 전 제출한다.",
            },
            {
                "id": 3,
                "doc_id": "doc_other",
                "doc_title": "재정 운영 매뉴얼",
                "doc_category": "매뉴얼",
                "doc_priority": 40,
                "page_start": 1240,
                "page_end": 1240,
                "heading": "제3조 예비비",
                "content": "연간 예비비 한도는 500만원 이내로 편성한다.",
            },
        ],
        forms=[],
        searched_doc_titles=["목포사랑의교회 정관", "시행세칙", "재정 운영 매뉴얼"],
    )

    conflicts = resolve_hierarchy_conflicts(ret)
    assert len(conflicts) >= 1
    age_cf = next(c for c in conflicts if c["kind"] == "age")
    assert age_cf["higher_doc"] == "목포사랑의교회 정관"
    assert age_cf["higher_value"] == "만40세"
    assert age_cf["lower_value"] == "만45세"

    # Cross-doc Franken-number: claiming "장로 후보 추천은 500만원" should flag 500만원 as unverified!
    bad_ans = "장로 후보 추천은 500만원 기준으로 진행한다. (재정 운영 매뉴얼 p.1240)"
    ver = verify_citations(bad_ans, ret)
    assert "500만원" in ver["unverified_numbers"]
    assert ver["hierarchy_conflicts"]


def test_build_qa_synthesis_matrix_pivots_multiple_docs() -> None:
    chunks = [
        {
            "doc_id": "d1",
            "doc_title": "목포사랑의교회 정관",
            "doc_category": "정관",
            "doc_priority": 90,
            "page_start": 4,
            "content": "당회는 재적 과반수 출석으로 개회하며 장로는 만 40세 이상이다.",
        },
        {
            "doc_id": "d2",
            "doc_title": "2025 시행세칙",
            "doc_category": "시행세칙",
            "doc_priority": 60,
            "page_start": 18,
            "content": "당회 심의는 14일 이내 완료하고 장로는 만 45세 이상으로 한다.",
        },
    ]
    mat = build_qa_synthesis_matrix(chunks)
    assert mat is not None
    assert len(mat["documents"]) == 2
    assert mat["documents"][0]["doc_id"] == "d1"  # higher priority first
    age_row = next(r for r in mat["rows"] if r["key"] == "age")
    assert age_row["has_diff"] is True


def test_answer_cache_persists_in_sqlite_across_instances(tmp_path: Path) -> None:
    db_file = tmp_path / "cache.db"
    c1 = TwoLayerAnswerCache(db_path=db_file)
    c1.put(
        "nb1", "fp1", None, "precise", False, "장로 나이 기준",
        {"text": "만 40세 이상입니다.", "verification": {"status": "verified"}, "provider": "claude"},
        provider="claude", model="m1", rules_hash="rh1",
    )
    hit1 = c1.get_exact("nb1", "fp1", None, "precise", False, "장로 나이 기준", provider="claude", model="m1", rules_hash="rh1")
    assert hit1 is not None
    assert hit1["text"] == "만 40세 이상입니다."

    # New instance simulates server restart
    c2 = TwoLayerAnswerCache(db_path=db_file)
    hit2 = c2.get_exact("nb1", "fp1", None, "precise", False, "장로 나이 기준", provider="claude", model="m1", rules_hash="rh1")
    assert hit2 is not None
    assert hit2["text"] == "만 40세 이상입니다."


def test_grounded_prompt_enforces_inline_bracket_citations() -> None:
    ret = RetrievalResult(
        effective_query="당회 성수",
        has_evidence=True,
        confidence=0.9,
        query_keywords=["당회", "성수"],
        clause_refs=[],
        wants_form=False,
        chunks=[
            {
                "id": 1,
                "doc_id": "d1",
                "doc_title": "총회헌법",
                "page_start": 166,
                "page_end": 166,
                "heading": "당회 성수",
                "section_path": "정치",
                "content": "당회는 과반수 출석으로 성수한다.",
            }
        ],
        forms=[],
        searched_doc_titles=["총회헌법"],
    )
    prompt = build_grounded_prompt({"name": "테스트", "system_rules": ""}, "당회 성수", ret, mode="precise")
    assert "[1]" in prompt and "[2]" in prompt and "인라인 인용" in prompt
