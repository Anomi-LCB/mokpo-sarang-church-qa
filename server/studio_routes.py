"""REST API routes for LEXIA One-Click Studio Artifact Generation & Export."""
from __future__ import annotations

import asyncio
import time
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from core.config import DEFAULT_NOTEBOOK_ID
from core.database import Database
from core.ppt_architect import (
    apply_deck_payload_edits,
    export_deck_html,
    export_deck_pdf,
)
from core.ppt_visual_tools import (
    generate_slide_artwork_file,
    get_studio_media_dir,
    is_safe_media_filename,
    summarize_visual_toolkit,
)
from core.studio_audio import synthesize_podcast_audio
from core.studio_ai import (
    enhance_studio_artifact_with_ai,
    export_artifact_quiz_html,
    get_studio_customize_meta,
    _persist_artifact_update,
)
from core.studio_generator import (
    STUDIO_ARTIFACT_TYPES,
    delete_studio_artifact,
    export_artifact_docx,
    export_artifact_ics,
    export_artifact_markdown,
    export_artifact_pptx,
    export_artifact_svg,
    export_artifact_xlsx,
    export_governance_brief_pdf,
    generate_studio_artifact,
    get_studio_artifact,
    list_studio_artifacts,
    update_studio_artifact,
)
from server.auth import AuthUser, get_client_ip, require_user

router = APIRouter(tags=["studio"])


class StudioGenerateReq(BaseModel):
    notebook_id: str = Field(default=DEFAULT_NOTEBOOK_ID, max_length=80)
    artifact_type: str = Field(..., max_length=40)
    doc_ids: list[str] | None = None
    topic: str = Field(default="", max_length=200)
    title: str = Field(default="", max_length=120)
    use_ai: bool = False
    options: dict[str, Any] = Field(default_factory=dict)


@router.get("/api/studio/customize-meta")
async def api_studio_customize_meta(
    request: Request,
    notebook_id: str = Query(default=DEFAULT_NOTEBOOK_ID, max_length=80),
    artifact_type: str = Query(default="briefing", max_length=40),
    doc_ids: str = Query(default="", max_length=1500),
    _: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    db: Database = request.app.state.db
    parsed_ids = [d.strip() for d in doc_ids.split(",") if d.strip()] if doc_ids else None
    meta = await asyncio.to_thread(get_studio_customize_meta, db, notebook_id, artifact_type, parsed_ids)
    return meta


class StudioBatchGenerateReq(BaseModel):
    notebook_id: str = Field(default=DEFAULT_NOTEBOOK_ID, max_length=80)
    artifact_types: list[str] = Field(
        default_factory=lambda: ["briefing", "faq", "audio_overview", "mindmap"],
        min_length=1,
        max_length=9,
    )
    doc_ids: list[str] | None = None
    topic: str = Field(default="", max_length=200)


class StudioUpdateReq(BaseModel):
    title: str | None = Field(default=None, max_length=120)
    pinned: bool | None = None


class StudioSlideImageReq(BaseModel):
    slide_no: int = Field(..., ge=1, le=20)
    prompt: str = Field(default="", max_length=600)
    use_ai: bool = True


class StudioAudioSynthReq(BaseModel):
    voice_a: str = Field(default="Kore", max_length=32)
    voice_b: str = Field(default="Puck", max_length=32)


class StudioPayloadPatchReq(BaseModel):
    theme_id: str | None = Field(default=None, max_length=40)
    title: str | None = Field(default=None, max_length=120)
    slides: list[dict[str, Any]] | None = None
    payload_patch: dict[str, Any] | None = None


@router.get("/api/studio/media/{filename}")
async def api_get_studio_media(
    filename: str,
    _: AuthUser = Depends(require_user),
) -> Response:
    if not is_safe_media_filename(filename):
        raise HTTPException(status_code=400, detail="유효하지 않은 미디어 파일명입니다.")
    media_dir = get_studio_media_dir().resolve()
    target = (media_dir / filename).resolve()
    if not str(target).startswith(str(media_dir)) or not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="미디어 파일을 찾을 수 없습니다.")
    lower = filename.lower()
    if lower.endswith(".wav"):
        media_type = "audio/wav"
    elif lower.endswith(".mp3"):
        media_type = "audio/mpeg"
    else:
        media_type = "image/png"
    return Response(
        content=target.read_bytes(),
        media_type=media_type,
        headers={
            "Cache-Control": "private, max-age=86400",
            "Accept-Ranges": "bytes",
        },
    )


@router.post("/api/studio/artifacts/{artifact_id}/audio")
async def api_synthesize_studio_audio(
    artifact_id: str,
    body: StudioAudioSynthReq,
    request: Request,
    _: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    db: Database = request.app.state.db
    art = await asyncio.to_thread(get_studio_artifact, db, artifact_id)
    if not art or art.get("artifact_type") not in {"audio_overview", "lecture_audio"}:
        raise HTTPException(status_code=404, detail="오디오 브리핑 자료를 찾을 수 없습니다.")
    payload = dict(art.get("payload") or {})
    dialogue = list(payload.get("dialogue") or [])
    if not dialogue:
        raise HTTPException(status_code=400, detail="합성할 대담 대본이 없습니다.")
    t0 = time.perf_counter()
    aud_res = await synthesize_podcast_audio(
        db=db,
        artifact_id=artifact_id,
        dialogue=dialogue,
        voice_a=body.voice_a,
        voice_b=body.voice_b,
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    if not aud_res.get("audio_ready"):
        return {
            "ok": False,
            "audio_ready": False,
            "error": aud_res.get("error") or "음성 합성에 실패했습니다.",
            "fallback": aud_res.get("fallback") or "browser_speech",
            "artifact": art,
        }
    payload.update(aud_res)
    updated = _persist_artifact_update(
        db,
        art,
        payload,
        str(art.get("markdown_text") or ""),
        str(art.get("mode") or "offline_instant"),
        elapsed_ms,
    )
    return {"ok": True, "audio_ready": True, "error": None, "artifact": updated}


@router.patch("/api/studio/artifacts/{artifact_id}/payload")
async def api_patch_studio_payload(
    artifact_id: str,
    body: StudioPayloadPatchReq,
    request: Request,
    _: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    db: Database = request.app.state.db
    art = await asyncio.to_thread(get_studio_artifact, db, artifact_id)
    if not art:
        raise HTTPException(status_code=404, detail="스튜디오 자료를 찾을 수 없습니다.")
    t0 = time.perf_counter()
    if art.get("artifact_type") in {"visual_deck", "lecture_slides"}:
        new_payload, new_md = apply_deck_payload_edits(
            art,
            {
                "theme_id": body.theme_id,
                "title": body.title,
                "slides": body.slides,
            },
        )
    else:
        new_payload = dict(art.get("payload") or {})
        allowed_keys = {"selected_format", "tone", "length", "risk_checklist", "executive_summary", "resolution_draft"}
        for k, v in (body.payload_patch or {}).items():
            if k in allowed_keys:
                new_payload[k] = v
        new_md = str(art.get("markdown_text") or "")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    if body.title and body.title.strip():
        updated_meta = await asyncio.to_thread(update_studio_artifact, db, artifact_id, body.title.strip(), None)
        if updated_meta:
            art = updated_meta
    updated = _persist_artifact_update(
        db,
        art,
        new_payload,
        new_md,
        str(art.get("mode") or "offline_instant"),
        elapsed_ms,
    )
    return {"ok": True, "artifact": updated}


@router.post("/api/studio/artifacts/{artifact_id}/slide-image")
async def api_regenerate_studio_slide_image(
    artifact_id: str,
    body: StudioSlideImageReq,
    request: Request,
    _: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    db: Database = request.app.state.db
    art = await asyncio.to_thread(get_studio_artifact, db, artifact_id)
    if not art or art.get("artifact_type") not in {"visual_deck", "lecture_slides"}:
        raise HTTPException(status_code=404, detail="슬라이드 덱을 찾을 수 없습니다.")
    payload = dict(art.get("payload") or {})
    slides = list(payload.get("slides") or [])
    target_sl = None
    for idx, sl in enumerate(slides, 1):
        if int(sl.get("slide_no") or idx) == body.slide_no:
            target_sl = sl
            break
    if target_sl is None:
        raise HTTPException(status_code=404, detail="해당 번호의 슬라이드를 찾을 수 없습니다.")
    theme_id = str(payload.get("theme_id") or payload.get("selected_format") or "keynote_ivory")
    arch_id = str(payload.get("archetype_id") or "governance_monograph")
    t_art0 = time.perf_counter()
    res = await generate_slide_artwork_file(
        db=db,
        artifact_id=artifact_id,
        slide_no=body.slide_no,
        theme_id=theme_id,
        archetype_id=arch_id,
        title=str(target_sl.get("title") or art.get("title") or "LEXIA"),
        context_text=str(target_sl.get("lead") or target_sl.get("image_caption") or ""),
        use_ai=body.use_ai,
        custom_prompt=body.prompt or str(target_sl.get("image_prompt") or ""),
    )
    elapsed_ms = (time.perf_counter() - t_art0) * 1000.0
    target_sl.update(res)
    payload["slides"] = slides
    payload["visual_toolkit"] = summarize_visual_toolkit(slides)
    updated = _persist_artifact_update(
        db,
        art,
        payload,
        str(art.get("markdown_text") or ""),
        str(art.get("mode") or "offline_instant"),
        elapsed_ms,
    )
    return {"ok": True, "artifact": updated}


@router.get("/api/studio/types")
def api_studio_types(_: AuthUser = Depends(require_user)) -> dict[str, Any]:
    return {"types": STUDIO_ARTIFACT_TYPES}


@router.get("/api/studio/artifacts")
async def api_list_studio_artifacts(
    request: Request,
    notebook_id: str = Query(default=DEFAULT_NOTEBOOK_ID, max_length=80),
    limit: int = Query(default=40, ge=1, le=100),
    _: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    db: Database = request.app.state.db
    items = await asyncio.to_thread(list_studio_artifacts, db, notebook_id, limit)
    return {"items": items, "total": len(items)}


@router.post("/api/studio/generate")
async def api_generate_studio_artifact(
    body: StudioGenerateReq,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    db: Database = request.app.state.db
    opts = dict(body.options or {})
    effective_topic = str(opts.get("focus_prompt") or body.topic or "").strip()
    want_ai = bool(body.use_ai or opts.get("use_ai"))
    try:
        art = await asyncio.to_thread(
            generate_studio_artifact,
            db,
            body.notebook_id,
            body.artifact_type,
            body.doc_ids,
            effective_topic,
            body.title,
            user.label,
            False,
            opts,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if want_ai:
        art = await enhance_studio_artifact_with_ai(db, art, {**opts, "focus_prompt": effective_topic})
    db.log_audit(
        "studio_generate",
        user.role,
        user.label,
        get_client_ip(request),
        f"유형={body.artifact_type} · 모드={art['mode']} · 제목={art['title'][:40]} · 근거={art['verified_citations']}건",
    )
    return {"ok": True, "artifact": art}


@router.post("/api/studio/generate-batch")
async def api_generate_studio_batch(
    body: StudioBatchGenerateReq,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    db: Database = request.app.state.db
    created: list[dict[str, Any]] = []
    errors: list[str] = []
    for atype in body.artifact_types:
        try:
            art = await asyncio.to_thread(
                generate_studio_artifact,
                db,
                body.notebook_id,
                atype,
                body.doc_ids,
                body.topic,
                "",
                user.label,
                False,
            )
            created.append(art)
        except Exception as exc:
            errors.append(f"{atype}: {exc}")
    if not created and errors:
        raise HTTPException(status_code=400, detail="; ".join(errors))
    return {"ok": True, "artifacts": created, "errors": errors}


@router.get("/api/studio/artifacts/{artifact_id}")
async def api_get_studio_artifact(
    artifact_id: str,
    request: Request,
    _: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    db: Database = request.app.state.db
    art = await asyncio.to_thread(get_studio_artifact, db, artifact_id)
    if not art:
        raise HTTPException(status_code=404, detail="스튜디오 자료를 찾을 수 없습니다.")
    return {"artifact": art}


@router.patch("/api/studio/artifacts/{artifact_id}")
async def api_update_studio_artifact(
    artifact_id: str,
    body: StudioUpdateReq,
    request: Request,
    _: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    db: Database = request.app.state.db
    art = await asyncio.to_thread(update_studio_artifact, db, artifact_id, body.title, body.pinned)
    if not art:
        raise HTTPException(status_code=404, detail="스튜디오 자료를 찾을 수 없습니다.")
    return {"ok": True, "artifact": art}


@router.delete("/api/studio/artifacts/{artifact_id}")
async def api_delete_studio_artifact(
    artifact_id: str,
    request: Request,
    _: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    db: Database = request.app.state.db
    ok = await asyncio.to_thread(delete_studio_artifact, db, artifact_id)
    if not ok:
        raise HTTPException(status_code=404, detail="스튜디오 자료를 찾을 수 없습니다.")
    return {"ok": True}


@router.get("/api/studio/artifacts/{artifact_id}/export/{fmt}")
async def api_export_studio_artifact(
    artifact_id: str,
    fmt: str,
    request: Request,
    _: AuthUser = Depends(require_user),
) -> Response:
    db: Database = request.app.state.db
    art = await asyncio.to_thread(get_studio_artifact, db, artifact_id)
    if not art:
        raise HTTPException(status_code=404, detail="스튜디오 자료를 찾을 수 없습니다.")

    fmt_l = fmt.lower().strip()
    safe_base = "".join(ch if ch.isalnum() or ch in " -_()" else "_" for ch in art["title"]).strip()[:60] or art["id"]

    if fmt_l == "md":
        data = export_artifact_markdown(art)
        media = "text/markdown; charset=utf-8"
        ext = "md"
    elif fmt_l == "docx":
        atype = art.get("artifact_type")
        if atype == "lecture_workbook":
            from core.lecture_studio_pack import export_lecture_workbook_docx
            data = await asyncio.to_thread(export_lecture_workbook_docx, art)
        elif atype == "lecture_smallgroup":
            from core.lecture_studio_pack import export_lecture_smallgroup_docx
            data = await asyncio.to_thread(export_lecture_smallgroup_docx, art)
        elif atype == "lecture_devotional":
            from core.lecture_studio_pack import export_lecture_devotional_docx
            data = await asyncio.to_thread(export_lecture_devotional_docx, art)
        elif atype == "lecture_illustration":
            from core.lecture_studio_pack import export_lecture_illustration_docx
            data = await asyncio.to_thread(export_lecture_illustration_docx, art)
        elif atype == "lecture_qa_prep":
            from core.lecture_studio_pack import export_lecture_qa_prep_docx
            data = await asyncio.to_thread(export_lecture_qa_prep_docx, art)
        elif atype == "lecture_glossary":
            from core.lecture_studio_pack import export_lecture_glossary_docx
            data = await asyncio.to_thread(export_lecture_glossary_docx, art)
        elif atype == "lecture_liturgy":
            from core.lecture_studio_pack import export_lecture_liturgy_docx
            data = await asyncio.to_thread(export_lecture_liturgy_docx, art)
        else:
            data = await asyncio.to_thread(export_artifact_docx, art)
        media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        ext = "docx"
    elif fmt_l == "xlsx":
        data = await asyncio.to_thread(export_artifact_xlsx, art)
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ext = "xlsx"
    elif fmt_l == "pptx":
        data = await asyncio.to_thread(export_artifact_pptx, art)
        media = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
        ext = "pptx"
    elif fmt_l == "svg":
        data = export_artifact_svg(art)
        media = "image/svg+xml; charset=utf-8"
        ext = "svg"
    elif fmt_l == "html":
        if art.get("artifact_type") in {"visual_deck", "lecture_slides"}:
            data = export_deck_html(art)
        elif art.get("artifact_type") == "lecture_cuecard":
            from core.lecture_studio_pack import export_lecture_cuecard_html
            data = export_lecture_cuecard_html(art)
        else:
            data = export_artifact_quiz_html(art)
        media = "text/html; charset=utf-8"
        ext = "html"
    elif fmt_l == "pdf":
        try:
            atype = art.get("artifact_type")
            if atype in {"visual_deck", "lecture_slides"}:
                data = await asyncio.to_thread(export_deck_pdf, art)
            elif atype == "governance_brief":
                data = await asyncio.to_thread(export_governance_brief_pdf, art)
            elif atype == "lecture_workbook":
                from core.lecture_studio_pack import export_lecture_workbook_pdf
                show_ans = request.query_params.get("answers", "0") in ("1", "true", "yes")
                data = await asyncio.to_thread(export_lecture_workbook_pdf, art, show_ans)
            elif atype == "lecture_smallgroup":
                from core.lecture_studio_pack import export_lecture_smallgroup_pdf
                data = await asyncio.to_thread(export_lecture_smallgroup_pdf, art)
            elif atype == "lecture_cuecard":
                from core.lecture_studio_pack import export_lecture_cuecard_pdf
                data = await asyncio.to_thread(export_lecture_cuecard_pdf, art)
            elif atype == "lecture_devotional":
                from core.lecture_studio_pack import export_lecture_devotional_pdf
                data = await asyncio.to_thread(export_lecture_devotional_pdf, art)
            elif atype == "lecture_illustration":
                from core.lecture_studio_pack import export_lecture_illustration_pdf
                data = await asyncio.to_thread(export_lecture_illustration_pdf, art)
            elif atype == "lecture_qa_prep":
                from core.lecture_studio_pack import export_lecture_qa_prep_pdf
                data = await asyncio.to_thread(export_lecture_qa_prep_pdf, art)
            elif atype == "lecture_glossary":
                from core.lecture_studio_pack import export_lecture_glossary_pdf
                data = await asyncio.to_thread(export_lecture_glossary_pdf, art)
            elif atype == "lecture_liturgy":
                from core.lecture_studio_pack import export_lecture_liturgy_pdf
                data = await asyncio.to_thread(export_lecture_liturgy_pdf, art)
            else:
                raise HTTPException(status_code=400, detail="이 자료 유형은 PDF 내보내기를 지원하지 않습니다.")
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        media = "application/pdf"
        ext = "pdf"
    elif fmt_l == "ics":
        data = export_artifact_ics(art)
        media = "text/calendar; charset=utf-8"
        ext = "ics"
    elif fmt_l == "wav":
        payload = art.get("payload") or {}
        fname = str(payload.get("audio_filename") or "").strip()
        if not fname or not is_safe_media_filename(fname) or not fname.lower().endswith(".wav"):
            raise HTTPException(status_code=404, detail="먼저 스튜디오 오디오 음성을 생성해 주세요.")
        media_dir = get_studio_media_dir().resolve()
        target = (media_dir / fname).resolve()
        if not str(target).startswith(str(media_dir)) or not target.exists():
            raise HTTPException(status_code=404, detail="먼저 스튜디오 오디오 음성을 생성해 주세요.")
        data = target.read_bytes()
        media = "audio/wav"
        ext = "wav"
    else:
        raise HTTPException(status_code=400, detail=f"지원하지 않는 내보내기 형식입니다: {fmt}")

    encoded_name = quote(f"{safe_base}.{ext}")
    return Response(
        content=data,
        media_type=media,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded_name}"},
    )
