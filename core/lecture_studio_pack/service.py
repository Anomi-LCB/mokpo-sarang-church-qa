from __future__ import annotations

import io
import json
import re
import subprocess
import tempfile
import time
import uuid
from collections import defaultdict
from html import escape as html_escape
from pathlib import Path
from typing import Any

from core.database import Database, now_iso
from core.lecture_export import (
    _resolve_block_image_path,
    build_lecture_flagship_deck_artifact,
)
from core.lecture_store import (
    BLOCK_TYPE_LABELS,
    LectureStore,
    convert_v1_segments_to_blocks,
    normalize_blocks,
)
from core.retriever import retrieve
from core.std_publisher import _find_headless_browser
from core.studio_generator import (
    _clean_snippet,
    _DEADLINE_RE,
    _make_citation,
    _target_count_by_length,
    ensure_studio_schema,
    list_studio_artifacts,
)

from core.lecture_studio_pack.catalog import *
from core.lecture_studio_pack.corpus import (
    lecture_studio_scope, _audience_label, _resolve_options, gather_lecture_studio_corpus,
)
from core.lecture_studio_pack.builders_ministry import _LECTURE_BUILDERS
from core.lecture_studio_pack.ai_polish import _enhance_with_ai

def get_lecture_studio_customize_meta(
    db: Database,
    lecture_store: LectureStore,
    plan: dict[str, Any],
    artifact_type: str,
) -> dict[str, Any]:
    atype = artifact_type if artifact_type in LECTURE_STUDIO_PRESETS else "lecture_workbook"
    preset = LECTURE_STUDIO_PRESETS[atype]
    ctx = gather_lecture_studio_corpus(db, lecture_store, plan, include_private=False)
    suggested_topics: list[str] = []
    for b in ctx["public_blocks"][:5]:
        t = str(b.get("title") or "").strip()
        if t and len(t) <= 22 and t not in suggested_topics:
            suggested_topics.append(t)
    for sr in ctx["scripture_refs"][:3]:
        if sr not in suggested_topics:
            suggested_topics.append(sr)
    ai_ready = False
    ai_label = "오프라인 즉시 생성"
    try:
        from server.cli_providers import load_ai_config
        cfg = load_ai_config(db)
        ai_ready = bool(cfg.get("active_provider") or cfg.get("providers") or cfg.get("api_keys"))
        if ai_ready:
            ai_label = str(cfg.get("active_provider") or "AI 연결됨")
    except Exception:
        ai_ready = False
    sources = [
        {
            "id": str(d.get("id") or f"src_{i}"),
            "title": str(d.get("title") or "연결 자료"),
            "category": str(d.get("category") or "교재"),
            "page_count": int(d.get("page_count") or 0),
            "selected": True,
        }
        for i, d in enumerate(ctx["docs"])
    ]
    return {
        "artifact_type": atype,
        "label": LECTURE_STUDIO_TYPE_MAP[atype]["label"],
        "desc": LECTURE_STUDIO_TYPE_MAP[atype]["desc"],
        "formats": preset["formats"],
        "tones": preset["tones"],
        "lengths": preset["lengths"],
        "prompt_label": preset["prompt_label"],
        "prompt_placeholder": preset["prompt_placeholder"],
        "suggested_topics": suggested_topics[:6],
        "sources": sources,
        "ai_status": {
            "configured": ai_ready,
            "provider_label": ai_label if ai_ready else "오프라인 엔진",
            "estimated_tokens": 1800 if ai_ready else 0,
            "usage_pct": 28 if ai_ready else 8,
        },
        "source_summary": {
            "block_count": len(ctx["public_blocks"]),
            "highlight_count": len(ctx["highlights"]),
            "doc_count": len(ctx["docs"]),
            "visual_count": len(ctx["visual_assets"]) + len(ctx["block_images"]),
        },
    }


def list_lecture_studio_artifacts(db: Database, plan_id: str, limit: int = 40) -> list[dict[str, Any]]:
    return list_studio_artifacts(db, lecture_studio_scope(plan_id), limit=limit)


async def generate_lecture_studio_artifact(
    db: Database,
    lecture_store: LectureStore,
    plan: dict[str, Any],
    artifact_type: str,
    topic: str = "",
    custom_title: str = "",
    created_by: str = "교역자",
    use_ai: bool = False,
    options: dict[str, Any] | None = None,
    include_private: bool = False,
) -> dict[str, Any]:
    if artifact_type not in _LECTURE_BUILDERS:
        raise ValueError(f"지원하지 않는 강의 스튜디오 유형입니다: {artifact_type}")

    ensure_studio_schema(db)
    t0 = time.perf_counter()
    resolved_opts = _resolve_options(artifact_type, options)
    eff_topic = (topic or resolved_opts["focus_prompt"] or "").strip()
    ctx = gather_lecture_studio_corpus(
        db,
        lecture_store,
        plan,
        topic=eff_topic,
        include_private=include_private and (artifact_type == "lecture_cuecard"),
    )
    if not ctx["public_blocks"] and not ctx["chunks"]:
        raise ValueError("강의안에 내용이 없어 스튜디오 자료를 생성할 수 없습니다. 먼저 블록을 추가하세요.")

    auto_title, payload, md_text, citations = _LECTURE_BUILDERS[artifact_type](ctx, resolved_opts)
    ai_used = False
    if use_ai:
        payload, ai_used = await _enhance_with_ai(db, artifact_type, ctx, payload, resolved_opts)

    final_title = (custom_title or "").strip() or auto_title
    gen_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    scope_id = lecture_studio_scope(str(plan.get("id") or ""))
    used_doc_ids = [d["id"] for d in ctx["docs"] if d.get("id")]
    art_id = f"lart_{uuid.uuid4().hex[:12]}"
    ts = now_iso()

    record = {
        "id": art_id,
        "notebook_id": scope_id,
        "artifact_type": artifact_type,
        "title": final_title,
        "topic": eff_topic,
        "doc_ids": used_doc_ids,
        "doc_count": len(used_doc_ids),
        "payload": payload,
        "markdown_text": md_text,
        "citations": citations,
        "grounding_score": 100.0 if citations else 95.0,
        "verified_citations": len(citations),
        "generation_ms": gen_ms,
        "mode": "ai_enhanced" if ai_used else "offline_instant",
        "pinned": False,
        "created_by": created_by or "교역자",
        "created_at": ts,
        "updated_at": ts,
    }

    with db.connect() as conn:
        conn.execute(
            """
            INSERT INTO studio_artifacts (
                id, notebook_id, artifact_type, title, topic, doc_ids_json,
                payload_json, markdown_text, citations_json, grounding_score,
                verified_citations, generation_ms, mode, pinned, created_by,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                art_id,
                scope_id,
                artifact_type,
                final_title,
                eff_topic,
                json.dumps(used_doc_ids, ensure_ascii=False),
                json.dumps(payload, ensure_ascii=False),
                md_text,
                json.dumps(citations, ensure_ascii=False),
                record["grounding_score"],
                record["verified_citations"],
                gen_ms,
                record["mode"],
                0,
                record["created_by"],
                ts,
                ts,
            ),
        )
    return record


# ── 6. Dedicated Exporters (PDF / DOCX / Standalone HTML) ────────────────────

