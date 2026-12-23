from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from core.answer_cache import TwoLayerAnswerCache
from core.database import Database
from core.infographic import generate_optional_illustration
from core.ingest import ingest_file
from core.korean_nlp import decompose_compound_query, tokenize_korean_morphemes
from core.lecture_studio import cross_search_books, verify_block_citations
from core.llm import extract_json_object
from core.retriever import RetrievalResult
from core.verifier import verify_citations


def test_korean_nlp_preserves_domain_nouns_and_safe_compound_split():
    toks = tokenize_korean_morphemes("시무장로 원로장로 청원서 해설서 보고서")
    joined = set(toks)
    for term in ("시무장로", "원로장로", "청원서", "해설서", "보고서"):
        assert term in joined, f"Expected '{term}' preserved in {toks}"
    assert "시무장" not in joined
    assert "원로장" not in joined

    parts = decompose_compound_query("결과 보고와 효과 분석을 함께 비교 정리해줘")
    assert all(p not in ("결", "효") for p in parts), f"Mid-word split detected: {parts}"
    assert any("결과" in p for p in parts)
    assert any("효과" in p for p in parts)


def test_verifier_magnitude_boundaries_and_cross_doc_attribution():
    retrieval = RetrievalResult(
        has_evidence=True,
        confidence=0.9,
        query_keywords=["총회헌법", "정관"],
        clause_refs=["제5조"],
        wants_form=False,
        chunks=[
            {
                "id": 1,
                "doc_id": "d_const",
                "doc_title": "대한예수교장로회 총회헌법 (2000)",
                "section_path": "정치",
                "heading": "제5조 교회직원",
                "page_start": 12,
                "page_end": 12,
                "content": "제5조 교회의 직원은 목사와 장로와 집사로 하며 임기는 13년이며 비용은 100원이다.",
                "parent_content": "",
            },
            {
                "id": 2,
                "doc_id": "d_bylaw",
                "doc_title": "목포사랑의교회 정관",
                "section_path": "총칙",
                "heading": "제2조 목적",
                "page_start": 3,
                "page_end": 3,
                "content": "제2조 본 교회는 예배와 선교를 목적으로 하며 특별 지원금은 1,000,000원이다.",
                "parent_content": "",
            },
        ],
        forms=[],
        searched_doc_titles=["대한예수교장로회 총회헌법 (2000)", "목포사랑의교회 정관"],
    )

    # 100만원 must NOT match bare 100원; 3년 must NOT match inside 13년
    single_const = RetrievalResult(
        has_evidence=True,
        confidence=0.9,
        query_keywords=["총회헌법"],
        clause_refs=["제5조"],
        wants_form=False,
        chunks=[retrieval.chunks[0]],
        forms=[],
        searched_doc_titles=["대한예수교장로회 총회헌법 (2000)"],
    )
    v_bad = verify_citations("비용은 100만원이며 임기는 3년입니다. [총회헌법 제5조]", single_const)
    assert "100만원" in v_bad["unverified_numbers"]
    assert "3년" in v_bad["unverified_numbers"]

    # 100만원 MUST match expanded 1,000,000원 in 정관
    v_ok_mag = verify_citations("지원금은 100만원이며 임기는 13년입니다. [총회헌법 제5조]", retrieval)
    assert "100만원" not in v_ok_mag["unverified_numbers"]
    assert "13년" not in v_ok_mag["unverified_numbers"]

    # Cross-doc misattribution: [정관 제5조] must be flagged even though 제5조 exists in 총회헌법
    v_cross = verify_citations("규정 근거는 [정관 제5조]입니다.", retrieval)
    assert any("정관" in ref and "제5조" in ref for ref in v_cross["unverified_refs"])


def test_answer_cache_provider_scope_unit_norm_and_semantic_dedup():
    cache = TwoLayerAnswerCache()
    raw_vec = np.array([3.0, 4.0, 0.0], dtype=np.float32)  # norm=5, NOT unit length
    cache.put(
        "nb1", "fp1", None, "auto", False, "장로 임기",
        payload={"text": "Claude 답변", "verification": {"status": "verified"}},
        query_vec=raw_vec,
        provider="claude",
        model="sonnet",
    )
    # Repeated put for same query must NOT duplicate semantic list entries
    cache.put(
        "nb1", "fp1", None, "auto", False, "장로 임기",
        payload={"text": "Claude 답변 갱신", "verification": {"status": "verified"}},
        query_vec=raw_vec,
        provider="claude",
        model="sonnet",
    )
    scope = cache._scope_key("nb1", "fp1", None, "auto", False, provider="claude", model="sonnet")
    assert len(cache._semantic[scope]) == 1

    # Different provider must MISS
    assert cache.get("nb1", "fp1", None, "auto", False, "장로 임기", provider="openai", model="gpt-4o") is None

    # Same provider with slightly scaled near-identical query vector hits semantic cache cleanly
    near_vec = np.array([6.0, 8.0, 0.1], dtype=np.float32)
    hit = cache.get("nb1", "fp1", None, "auto", False, "장로님 임기는", query_vec=near_vec, provider="claude", model="sonnet")
    assert hit is not None
    assert hit["text"] == "Claude 답변 갱신"
    assert hit["semantic_hit"] >= 0.955


def test_llm_extract_json_object_handles_fences_braces_and_trailing_commas():
    noisy = (
        "설명입니다 {무시할 중괄호}\n"
        "```json\n"
        '{"title": "은혜의 여정", "items": [1, 2,], "nested": {"ok": true,},}\n'
        "```\n"
        "추가 {메모}"
    )
    obj = extract_json_object(noisy)
    assert obj is not None
    assert obj["title"] == "은혜의 여정"
    assert obj["items"] == [1, 2]
    assert obj["nested"]["ok"] is True

    prose_only = 'Here is the answer: {"summary": "핵심 {인용} 포함", "count": 3} Hope that helps {friend}!'
    obj2 = extract_json_object(prose_only)
    assert obj2 is not None
    assert obj2["summary"] == "핵심 {인용} 포함"
    assert obj2["count"] == 3


def test_lecture_cross_search_fts_and_strict_citation_verification(tmp_path: Path):
    db_path = tmp_path / "lec_fts.db"
    db = Database(db_path=db_path)
    db.ensure_default_notebook()

    book = tmp_path / "book_v65.txt"
    book.write_text(
        "--- p.1 ---\n"
        "요한계시록은 정혼자에게 주시는 신랑의 편지입니다. 인내하는 교회에 주시는 약속과 영광의 면류관을 기록합니다.\n"
        "또한 사랑과 순종의 발걸음을 따라가는 성도들에게 새 하늘과 새 땅의 소망을 선명히 보여주십니다.\n",
        encoding="utf-8",
    )
    docs = ingest_file(db=db, notebook_id="mokpo-sarang-church", source_path=book, title="계시록 강해", category="강의자료", priority=60)
    doc_id = str(docs[0].get("doc_id") or docs[0].get("id"))

    hits = cross_search_books(db, [doc_id], "신랑의 편지", top_k=5)
    assert len(hits) >= 1
    assert hits[0]["doc_id"] == doc_id

    verified = verify_block_citations(
        db,
        [
            {
                "id": "ok1",
                "type": "quote",
                "title": "진짜",
                "body": "",
                "quote": "정혼자에게 주시는 신랑의 편지",
                "citations": [{"doc_id": doc_id, "page": 1, "excerpt": "정혼자에게 주시는 신랑의 편지"}],
            },
            {
                "id": "empty1",
                "type": "quote",
                "title": "빈 발췌문",
                "body": "",
                "quote": "",
                "citations": [{"doc_id": doc_id, "page": 1, "excerpt": ""}],
            },
            {
                "id": "half_hallucinated",
                "type": "quote",
                "title": "앞부분만 복사",
                "body": "",
                "quote": "",
                "citations": [{
                    "doc_id": doc_id,
                    "page": 1,
                    "excerpt": "요한계시록은 정혼자에게 주시는 신랑의 완전히지어낸환각문장입니다절대원문에없음XYZ999999",
                }],
            },
        ],
        [doc_id],
        default_doc_id=doc_id,
    )
    assert verified[0]["citations"][0]["verified"] is True
    assert verified[1]["citations"][0]["verified"] is False
    assert verified[2]["citations"][0]["verified"] is False


def test_illustration_uses_gemini_header_and_reports_real_error(monkeypatch):
    import core.infographic as ig_mod

    seen: dict = {}

    class _FakeResp:
        status_code = 403

        def json(self):
            return {"error": "forbidden"}

    class _FakeClient:
        def __init__(self, *a, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, headers=None, json=None):
            seen["url"] = url
            seen["headers"] = headers or {}
            return _FakeResp()

    fake_cfg = SimpleNamespace(
        get_api_key=lambda pid: "AIza_FAKE_SECRET" if pid == "gemini_api" else ""
    )
    monkeypatch.setattr(ig_mod, "load_ai_config", lambda db: fake_cfg)
    monkeypatch.setattr(ig_mod.httpx, "AsyncClient", _FakeClient)

    data_uri, msg = asyncio.run(generate_optional_illustration(None, "은혜"))
    assert data_uri == ""
    assert "?key=" not in seen["url"]
    assert seen["headers"].get("x-goog-api-key") == "AIza_FAKE_SECRET"
    assert "403" in msg
    assert "연결되어 있지 않아" not in msg
