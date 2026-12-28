from __future__ import annotations

import asyncio
import base64
import hashlib
import uuid
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field

from core.bible import search_scripture_in_db
from core.config import DEFAULT_NOTEBOOK_ID
from core.database import Database
from core.infographic import (
    INFOGRAPHIC_TEMPLATES,
    PALETTES,
    export_infographic_pdf,
    export_infographic_png,
    generate_optional_illustration,
    render_infographic_html,
)
from core.lecture_book import (
    analyze_book_blueprint,
    extract_book_structure_offline,
    get_book_page_cache_path,
    get_book_page_content,
    needs_v2_reparse,
    render_book_page_image,
)
from core.lecture_export import (
    PPTX_THEMES,
    VARIANT_LABELS,
    delete_plan_exports,
    export_lecture_docx,
    export_lecture_flagship_pptx,
    export_lecture_hwpx,
    export_lecture_pack_zip,
    export_lecture_pdf,
    export_lecture_pptx,
    render_lecture_handout_html,
)
from core.lecture_media import (
    CREATIVE_ADDONS,
    VISUAL_PRESETS,
    VISUAL_STYLES,
    batch_generate_block_visuals,
    delete_visual_asset,
    generate_creative_addon,
    generate_visual_asset,
    get_plan_assets_dir,
    resolve_asset_file,
    save_uploaded_visual_asset,
)
from core.lecture_store import (
    BLOCK_TYPES,
    BLOCK_TYPE_LABELS,
    LectureStore,
    PlanVersionConflictError,
    merge_preserving_private_blocks,
    sanitize_plan_for_viewer,
)
from core.lecture_studio import (
    AUDIENCE_PRESETS,
    DENSITY_MODES,
    EXPORT_THEMES,
    GENERATION_MODES,
    LECTURE_MODES,
    build_kakao_notice_v2,
    cross_search_books,
    derive_aux_from_blocks,
    detect_and_heal_plan_citations,
    generate_lecture_plan,
    generate_series_curriculum,
    refine_lecture_block,
    transform_plan_density,
)
from core.meeting_os import MeetingStore
from core.policy_transpiler import build_tri_pillar_graph, transpile_policy_to_pulpit
from core.std_store import StandardizationStore
from server.auth import AuthUser, require_admin, require_user

router = APIRouter(prefix="/api/lecture", tags=["lecture-studio"])


class BookAnalyzeReq(BaseModel):
    mode: str = Field(default="hybrid")  # quick | chapter | hybrid | full
    chapter_indices: list[int] | None = None
    page_start: int | None = None
    page_end: int | None = None
    use_ai: bool = True


class TocUpdateReq(BaseModel):
    chapters: list[dict[str, Any]] = Field(default_factory=list)
    page_offset: int = 0
    lock: bool = True
    reset_auto: bool = False


class CrossSearchReq(BaseModel):
    doc_ids: list[str] = Field(default_factory=list)
    query: str = Field(..., min_length=1, max_length=300)
    top_k: int = Field(default=8, ge=1, le=30)


class LectureGenerateReq(BaseModel):
    doc_id: str = Field(..., min_length=1)
    bound_doc_ids: list[str] = Field(default_factory=list)
    chapter_index: int | None = None
    page_start: int | None = None
    page_end: int | None = None
    prep_mode: str = Field(default="fast_draft")
    generation_mode: str | None = None  # fast_draft | deep_write
    lecture_mode: str = Field(default="expository")  # discipleship | expository | sermon_special | freeform
    density: str = Field(default="pulpit_spoken")  # outline | pulpit_spoken | group_leader
    audience_preset: str = Field(default="discipleship")
    duration_minutes: int = Field(default=50, ge=10, le=240)
    custom_focus: str = Field(default="", max_length=1500)
    course_id: str = Field(default="", max_length=60)
    week_no: int = Field(default=1, ge=1, le=52)
    group_id: str = Field(default="", max_length=60)
    is_shared: bool = False
    use_ai: bool = True


class LectureUpdateReq(BaseModel):
    title: str | None = None
    subtitle: str | None = None
    lecture_mode: str | None = None
    density: str | None = None
    audience_preset: str | None = None
    duration_minutes: int | None = None
    author_intent_note: str | None = None
    bound_docs: list[dict[str, Any]] | None = None
    blocks: list[dict[str, Any]] | None = None
    status: str | None = None
    scheduled_date: str | None = None
    group_id: str | None = None
    is_shared: bool | None = None
    bump_version: bool = False
    expected_version: int | None = None


class BlocksAutosaveReq(BaseModel):
    blocks: list[dict[str, Any]]
    title: str | None = None
    subtitle: str | None = None
    bound_docs: list[dict[str, Any]] | None = None
    duration_minutes: int | None = None
    status: str | None = None
    expected_version: int | None = None


class LecternStateReq(BaseModel):
    active_block_idx: int | None = Field(default=None, ge=0, le=500)
    active_block_id: str | None = Field(default=None, max_length=64)
    black_screen: bool | None = None
    pushed_citation: dict[str, Any] | None = None
    clear_citation: bool = False


class SourceHighlightReq(BaseModel):
    doc_id: str = Field(..., min_length=1, max_length=80)
    page_no: int = Field(default=1, ge=1, le=5000)
    quote: str = Field(..., min_length=1, max_length=1200)
    note: str = Field(default="", max_length=600)
    color: str = Field(default="amber", max_length=16)


class PolicyTranspileReq(BaseModel):
    pub_id: str = Field(default="", max_length=60)
    doc_id: str = Field(default="", max_length=60)
    meeting_id: str = Field(default="", max_length=60)
    target_audience: str = Field(default="officer_training", max_length=40)
    duration_minutes: int = Field(default=40, ge=15, le=180)


class BlockAiRefineReq(BaseModel):
    action: str = Field(default="custom")  # deepen_source | pulpit_tone | add_questions | condense | custom
    instruction: str = Field(default="", max_length=600)
    page_start: int | None = None
    page_end: int | None = None
    use_ai: bool = True


class DensityTransformReq(BaseModel):
    density: str = Field(...)
    include_locked: bool = False
    use_ai: bool = True


class SnapshotCreateReq(BaseModel):
    label: str = Field(default="", max_length=120)


class CourseGenerateReq(BaseModel):
    doc_id: str = Field(default="")
    doc_ids: list[str] = Field(default_factory=list)
    title: str = Field(default="", max_length=120)
    total_weeks: int = Field(default=8, ge=1, le=52)
    lecture_mode: str = Field(default="discipleship")
    audience_preset: str = Field(default="discipleship")
    duration_minutes: int = Field(default=60, ge=15, le=240)
    start_date: str = Field(default="", max_length=16)
    group_id: str = Field(default="", max_length=60)
    is_shared: bool = False
    use_ai: bool = True


class CourseUpdateReq(BaseModel):
    title: str | None = None
    description: str | None = None
    lecture_mode: str | None = None
    duration_minutes: int | None = None
    start_date: str | None = None
    curriculum: list[dict[str, Any]] | None = None
    bound_docs: list[dict[str, Any]] | None = None
    group_id: str | None = None
    is_shared: bool | None = None


class ForkReq(BaseModel):
    group_id: str = Field(default="", max_length=60)


def _get_stores(request: Request) -> tuple[Database, LectureStore]:
    return request.app.state.db, request.app.state.lecture_store


def _user_group_ids(db: Database, user: AuthUser) -> list[str]:
    if not user.owner_id:
        return []
    return list(db.get_user_group_ids(user.owner_id))


def _broadcast(request: Request, action: str, item_id: str = "") -> None:
    bus = getattr(request.app.state, "events", None)
    if bus is not None:
        bus.publish("lecture_updated", action=action, item_id=item_id)


def _ensure_course_visible(course: dict[str, Any], db: Database, user: AuthUser) -> bool:
    if user.role == "admin":
        return True
    if not course.get("owner_id") and not course.get("group_id"):
        return True
    if course.get("owner_id") and course["owner_id"] == user.owner_id:
        return True
    if course.get("is_shared"):
        return True
    if course.get("group_id") and course["group_id"] in set(_user_group_ids(db, user)):
        return True
    return False


def _ensure_plan_visible(plan: dict[str, Any], db: Database, user: AuthUser) -> bool:
    if user.role == "admin":
        return True
    if not plan.get("owner_id") and not plan.get("group_id"):
        return True
    if plan.get("owner_id") and plan["owner_id"] == user.owner_id:
        return True
    if plan.get("is_shared"):
        return True
    if plan.get("group_id") and plan["group_id"] in set(_user_group_ids(db, user)):
        return True
    return False


def _require_plan_read(plan_id: str, db: Database, store: LectureStore, user: AuthUser) -> dict[str, Any]:
    plan = store.get_plan(plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="강의안을 찾을 수 없습니다.")
    if not _ensure_plan_visible(plan, db, user):
        raise HTTPException(status_code=403, detail="이 강의안에 접근할 권한이 없습니다.")
    return plan


class VisualAssetGenReq(BaseModel):
    preset_id: str = Field(default="cover_banner")
    style_id: str = Field(default="swiss_line")
    custom_title: str = Field(default="", max_length=120)
    custom_subtitle: str = Field(default="", max_length=180)
    custom_body: str = Field(default="", max_length=1500)
    custom_prompt: str = Field(default="", max_length=500)
    use_ai: bool = True


class BatchVisualAssetGenReq(BaseModel):
    style_id: str = Field(default="swiss_line")
    use_ai: bool = True
    max_blocks: int = Field(default=5, ge=1, le=8)
    overwrite: bool = False


class CreativeAddonReq(BaseModel):
    addon_id: str = Field(..., min_length=1, max_length=40)
    use_ai: bool = True


def _require_plan_write(plan_id: str, store: LectureStore, user: AuthUser) -> dict[str, Any]:
    existing = store.get_plan(plan_id)
    if not existing:
        raise HTTPException(status_code=404, detail="강의안을 찾을 수 없습니다.")
    if user.role != "admin" and existing.get("owner_id") and existing.get("owner_id") != user.owner_id:
        raise HTTPException(status_code=403, detail="본인이 작성한 강의안만 수정할 수 있습니다.")
    return existing


def _require_course_write(course_id: str, store: LectureStore, user: AuthUser) -> dict[str, Any]:
    course = store.get_course(course_id)
    if not course:
        raise HTTPException(status_code=404, detail="강의 과정을 찾을 수 없습니다.")
    if user.role != "admin" and course.get("owner_id") and course.get("owner_id") != user.owner_id:
        raise HTTPException(status_code=403, detail="본인이 소유한 강의 과정만 수정할 수 있습니다.")
    return course


def _sanitize_write_response(plan: dict[str, Any] | None, user: AuthUser) -> dict[str, Any] | None:
    if not plan:
        return plan
    is_owner = (not plan.get("owner_id")) or (plan.get("owner_id") == user.owner_id)
    return sanitize_plan_for_viewer(plan, viewer_owner_id=user.owner_id, is_admin=False, force_strip_private=(not is_owner))


# ── Meta & Books (4-Tier Hybrid TOC + Reader) ────────────────────────────────

@router.get("/meta")
async def get_lecture_meta(user: AuthUser = Depends(require_user)):
    return {
        "lecture_modes": LECTURE_MODES,
        "density_modes": DENSITY_MODES,
        "generation_modes": GENERATION_MODES,
        "block_types": [{"id": bt, "label": BLOCK_TYPE_LABELS[bt]} for bt in BLOCK_TYPES],
        "export_themes": EXPORT_THEMES,
        "export_variants": [{"id": k, "label": v} for k, v in VARIANT_LABELS.items()],
        "audience_presets": AUDIENCE_PRESETS,
    }


@router.get("/books")
async def list_lecture_books(
    request: Request,
    notebook_id: str = Query(default=DEFAULT_NOTEBOOK_ID),
    folder_id: str = Query(default=""),
    user: AuthUser = Depends(require_user),
):
    db, store = _get_stores(request)
    docs = db.list_documents(notebook_id)
    bp_map = {bp["doc_id"]: bp for bp in store.list_blueprints()}
    items: list[dict[str, Any]] = []
    for d in docs:
        doc_folder = str(d.get("folder_id") or "")
        if folder_id and doc_folder != folder_id:
            continue
        bp = bp_map.get(d["id"])
        chapters = (bp or {}).get("chapters") or []
        analyzed_ch = sum(1 for c in chapters if c.get("analyzed"))
        items.append(
            {
                "doc_id": d["id"],
                "title": d["title"],
                "category": d.get("category", "일반 자료"),
                "folder_id": doc_folder,
                "page_count": int(d.get("page_count") or 0),
                "file_type": d.get("file_type", ""),
                "has_blueprint": bp is not None,
                "blueprint_status": (bp or {}).get("status", "not_started"),
                "chapter_count": len(chapters),
                "analyzed_chapters": analyzed_ch,
                "toc_source": (bp or {}).get("toc_source", "legacy"),
                "toc_locked": bool((bp or {}).get("toc_locked", False)),
                "ai_engine": (bp or {}).get("ai_engine", ""),
                "updated_at": (bp or {}).get("updated_at", d.get("created_at", "")),
            }
        )
    return {"books": items}


@router.get("/books/{doc_id}/blueprint")
async def get_or_init_book_blueprint(
    doc_id: str,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    db, store = _get_stores(request)
    bp = store.get_blueprint_by_doc(doc_id)
    if needs_v2_reparse(bp):
        try:
            struct = await asyncio.to_thread(extract_book_structure_offline, db, doc_id)
            bp = store.upsert_blueprint(struct)
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e))
    return {"blueprint": bp}


@router.put("/books/{doc_id}/toc")
async def update_book_toc(
    doc_id: str,
    req: TocUpdateReq,
    request: Request,
    user: AuthUser = Depends(require_admin),
):
    db, store = _get_stores(request)
    if req.reset_auto:
        try:
            struct = await asyncio.to_thread(extract_book_structure_offline, db, doc_id)
            struct["toc_locked"] = False
            struct["force_overwrite_toc"] = True
            bp = store.upsert_blueprint(struct)
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e))
    else:
        bp = store.get_blueprint_by_doc(doc_id)
        if not bp:
            try:
                struct = await asyncio.to_thread(extract_book_structure_offline, db, doc_id)
                bp = store.upsert_blueprint(struct)
            except ValueError as e:
                raise HTTPException(status_code=404, detail=str(e))
        bp = store.update_blueprint_toc(doc_id, req.chapters, page_offset=req.page_offset, lock=req.lock)
    _broadcast(request, "blueprint_toc_updated", doc_id)
    return {"blueprint": bp}


@router.post("/books/{doc_id}/analyze")
async def analyze_book(
    doc_id: str,
    req: BookAnalyzeReq,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    db, store = _get_stores(request)
    try:
        bp = await analyze_book_blueprint(
            db=db,
            store=store,
            doc_id=doc_id,
            mode=req.mode,
            chapter_indices=req.chapter_indices,
            page_start=req.page_start,
            page_end=req.page_end,
            use_ai=req.use_ai,
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    _broadcast(request, "blueprint_analyzed", doc_id)
    return {"blueprint": bp}


@router.get("/books/{doc_id}/pages/{page_no}")
def get_book_page(
    doc_id: str,
    page_no: int,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    db, _ = _get_stores(request)
    try:
        return get_book_page_content(db, doc_id, page_no)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/books/{doc_id}/pages/{page_no}/image")
def get_book_page_image(
    doc_id: str,
    page_no: int,
    request: Request,
    zoom: float = Query(default=1.4, ge=0.8, le=2.2),
    user: AuthUser = Depends(require_user),
):
    db, _ = _get_stores(request)
    # Fast stat-based ETag check BEFORE reading PNG bytes from disk
    cache_path = get_book_page_cache_path(db, doc_id, page_no, zoom=zoom)
    if cache_path is not None and cache_path.exists():
        st = cache_path.stat()
        fast_etag = f'W/"pg-{st.st_size}-{st.st_mtime_ns}"'
        if request.headers.get("if-none-match") == fast_etag:
            return Response(status_code=304, headers={"ETag": fast_etag, "Cache-Control": "private, max-age=3600"})
    try:
        png = render_book_page_image(db, doc_id, page_no, zoom=zoom)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    if cache_path is not None and cache_path.exists():
        st = cache_path.stat()
        etag = f'W/"pg-{st.st_size}-{st.st_mtime_ns}"'
    else:
        etag = f'W/"{hashlib.sha1(png).hexdigest()[:16]}"'
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag, "Cache-Control": "private, max-age=3600"})
    return Response(
        content=png,
        media_type="image/png",
        headers={"ETag": etag, "Cache-Control": "private, max-age=3600"},
    )


@router.post("/search/cross")
def search_across_books(
    req: CrossSearchReq,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    db, _ = _get_stores(request)
    hits = cross_search_books(db, req.doc_ids, req.query, top_k=req.top_k)
    return {"hits": hits}


# ── Series Courses ───────────────────────────────────────────────────────────

@router.get("/courses")
async def list_courses(
    request: Request,
    group_id: str | None = None,
    user: AuthUser = Depends(require_user),
):
    db, store = _get_stores(request)
    gids = _user_group_ids(db, user)
    courses = store.list_courses(
        owner_id=user.owner_id,
        member_group_ids=gids,
        is_admin=(user.role == "admin"),
        group_id=group_id,
    )
    return {"courses": courses}


@router.post("/courses/generate")
async def create_series_course(
    req: CourseGenerateReq,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    db, store = _get_stores(request)
    try:
        course = await generate_series_curriculum(
            db=db,
            store=store,
            doc_id=req.doc_id,
            doc_ids=req.doc_ids,
            title=req.title,
            total_weeks=req.total_weeks,
            lecture_mode=req.lecture_mode,
            audience_preset=req.audience_preset,
            duration_minutes=req.duration_minutes,
            start_date=req.start_date,
            group_id=req.group_id,
            is_shared=req.is_shared,
            owner_id=user.owner_id,
            owner_label=user.label or "교역자",
            use_ai=req.use_ai,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    _broadcast(request, "course_created", course["id"])
    return {"course": course}


@router.patch("/courses/{course_id}")
async def update_course_detail(
    course_id: str,
    req: CourseUpdateReq,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    _, store = _get_stores(request)
    existing = store.get_course(course_id)
    if not existing:
        raise HTTPException(status_code=404, detail="과정을 찾을 수 없습니다.")
    if user.role != "admin" and existing["owner_id"] and existing["owner_id"] != user.owner_id:
        raise HTTPException(status_code=403, detail="본인이 만든 과정 또는 관리자만 수정할 수 있습니다.")
    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    updated = store.update_course(course_id, updates)
    _broadcast(request, "course_updated", course_id)
    return {"course": updated}


@router.post("/courses/{course_id}/fork")
async def fork_course_from_bank(
    course_id: str,
    req: ForkReq,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    db, store = _get_stores(request)
    course = store.get_course(course_id)
    if not course:
        raise HTTPException(status_code=404, detail="복제할 과정을 찾을 수 없습니다.")
    if not _ensure_course_visible(course, db, user):
        raise HTTPException(status_code=403, detail="이 과정에 접근할 권한이 없습니다.")
    forked = store.fork_course(course_id, owner_id=user.owner_id, owner_label=user.label or "교역자", group_id=req.group_id)
    if not forked:
        raise HTTPException(status_code=404, detail="복제할 과정을 찾을 수 없습니다.")
    _broadcast(request, "course_forked", forked["id"])
    return {"course": forked}


@router.delete("/courses/{course_id}")
async def delete_course(course_id: str, request: Request, user: AuthUser = Depends(require_user)):
    _, store = _get_stores(request)
    c = store.get_course(course_id)
    if not c:
        raise HTTPException(status_code=404, detail="과정을 찾을 수 없습니다.")
    if user.role != "admin" and c["owner_id"] and c["owner_id"] != user.owner_id:
        raise HTTPException(status_code=403, detail="본인이 만든 과정 또는 관리자만 삭제할 수 있습니다.")
    store.delete_course(course_id)
    _broadcast(request, "course_deleted", course_id)
    return {"ok": True}


# ── Lecture Plans, Blocks, Snapshots & Lecture Bank ──────────────────────────

@router.get("/plans")
async def list_plans(
    request: Request,
    scope: str = Query(default="all"),
    course_id: str | None = None,
    doc_id: str | None = None,
    group_id: str = "",
    user: AuthUser = Depends(require_user),
):
    db, store = _get_stores(request)
    gids = _user_group_ids(db, user)
    plans = store.list_plans(
        owner_id=user.owner_id,
        member_group_ids=gids,
        is_admin=(user.role == "admin"),
        course_id=course_id,
        doc_id=doc_id,
        scope=scope,
        group_id=group_id,
    )
    sanitized = [
        sanitize_plan_for_viewer(p, viewer_owner_id=user.owner_id, is_admin=(user.role == "admin" and p.get("owner_id") == user.owner_id))
        for p in plans
    ]
    return {"plans": sanitized}


@router.post("/plans/generate")
async def create_lecture_plan(
    req: LectureGenerateReq,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    db, store = _get_stores(request)
    course = None
    if req.course_id:
        course = _require_course_write(req.course_id, store, user)
    try:
        plan = await generate_lecture_plan(
            db=db,
            store=store,
            doc_id=req.doc_id,
            bound_doc_ids=req.bound_doc_ids,
            chapter_index=req.chapter_index,
            page_start=req.page_start,
            page_end=req.page_end,
            prep_mode=req.prep_mode,
            generation_mode=req.generation_mode,
            lecture_mode=req.lecture_mode,
            density=req.density,
            audience_preset=req.audience_preset,
            duration_minutes=req.duration_minutes,
            custom_focus=req.custom_focus,
            course_id=req.course_id,
            week_no=req.week_no,
            group_id=req.group_id,
            is_shared=req.is_shared,
            owner_id=user.owner_id,
            owner_label=user.label or "교역자",
            use_ai=req.use_ai,
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))

    if course is not None:
        curr = list(course.get("curriculum") or [])
        changed = False
        for wk in curr:
            if int(wk.get("week_no") or 0) == int(req.week_no):
                wk["plan_id"] = plan["id"]
                wk["status"] = "draft"
                changed = True
        if changed:
            store.update_course(req.course_id, {"curriculum": curr})

    _broadcast(request, "plan_created", plan["id"])
    return {"plan": plan}


@router.get("/plans/{plan_id}")
async def get_plan_detail(plan_id: str, request: Request, user: AuthUser = Depends(require_user)):
    db, store = _get_stores(request)
    plan = store.get_plan(plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="강의안을 찾을 수 없습니다.")
    if not _ensure_plan_visible(plan, db, user):
        raise HTTPException(status_code=403, detail="이 강의안에 접근할 권한이 없습니다.")
    is_owner = (not plan.get("owner_id")) or (plan.get("owner_id") == user.owner_id)
    if is_owner:
        store.touch_plan_opened(plan_id)
    # ALWAYS strip private_note blocks for non-owners (even admins viewing another pastor's lecture bank item)
    safe_plan = sanitize_plan_for_viewer(plan, viewer_owner_id=user.owner_id, is_admin=False, force_strip_private=(not is_owner))
    return {"plan": safe_plan}


@router.patch("/plans/{plan_id}")
async def update_plan_detail(
    plan_id: str,
    req: LectureUpdateReq,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    _, store = _get_stores(request)
    existing = store.get_plan(plan_id)
    if not existing:
        raise HTTPException(status_code=404, detail="강의안을 찾을 수 없습니다.")
    if user.role != "admin" and existing["owner_id"] and existing["owner_id"] != user.owner_id:
        raise HTTPException(status_code=403, detail="본인이 작성한 강의안만 수정할 수 있습니다.")
    updates = {k: v for k, v in req.model_dump().items() if v is not None and k != "expected_version"}
    is_owner = (not existing.get("owner_id")) or (existing.get("owner_id") == user.owner_id)
    if "blocks" in updates:
        if not is_owner:
            # P0-04: Preserve owner's private_note blocks in their relative positions when non-owner/admin saves
            updates["blocks"] = merge_preserving_private_blocks(existing.get("blocks") or [], updates["blocks"])
        updates.update(derive_aux_from_blocks({**existing, **updates}))
    updates["bump_version"] = True
    try:
        updated = store.update_plan(plan_id, updates, expected_version=req.expected_version)
    except PlanVersionConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    _broadcast(request, "plan_updated", plan_id)
    return {"plan": _sanitize_write_response(updated, user)}


@router.patch("/plans/{plan_id}/blocks")
async def autosave_plan_blocks(
    plan_id: str,
    req: BlocksAutosaveReq,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    _, store = _get_stores(request)
    existing = store.get_plan(plan_id)
    if not existing:
        raise HTTPException(status_code=404, detail="강의안을 찾을 수 없습니다.")
    if user.role != "admin" and existing["owner_id"] and existing["owner_id"] != user.owner_id:
        raise HTTPException(status_code=403, detail="본인이 작성한 강의안만 편집할 수 있습니다.")
    is_owner = (not existing.get("owner_id")) or (existing.get("owner_id") == user.owner_id)
    blocks_to_save = (
        req.blocks
        if is_owner
        else merge_preserving_private_blocks(existing.get("blocks") or [], req.blocks)
    )
    updates: dict[str, Any] = {"blocks": blocks_to_save, "bump_version": True}
    if req.title is not None:
        updates["title"] = req.title
    if req.subtitle is not None:
        updates["subtitle"] = req.subtitle
    if req.bound_docs is not None:
        updates["bound_docs"] = req.bound_docs
    if req.duration_minutes is not None:
        updates["duration_minutes"] = req.duration_minutes
    if req.status is not None:
        updates["status"] = req.status
    updates.update(derive_aux_from_blocks({**existing, **updates}))
    try:
        updated = store.update_plan(plan_id, updates, expected_version=req.expected_version)
    except PlanVersionConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    _broadcast(request, "plan_updated", plan_id)
    return {"plan": _sanitize_write_response(updated, user)}


@router.post("/plans/{plan_id}/blocks/{block_id}/ai-refine")
async def ai_refine_block(
    plan_id: str,
    block_id: str,
    req: BlockAiRefineReq,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    db, store = _get_stores(request)
    plan = _require_plan_write(plan_id, store, user)
    try:
        diff = await refine_lecture_block(
            db=db,
            plan=plan,
            block_id=block_id,
            action=req.action,
            instruction=req.instruction,
            page_start=req.page_start,
            page_end=req.page_end,
            use_ai=req.use_ai,
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {"diff": diff}


@router.post("/plans/{plan_id}/transform-density")
async def transform_density_endpoint(
    plan_id: str,
    req: DensityTransformReq,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    db, store = _get_stores(request)
    _require_plan_write(plan_id, store, user)
    try:
        res = await transform_plan_density(
            db=db,
            store=store,
            plan_id=plan_id,
            target_density=req.density,
            include_locked=req.include_locked,
            use_ai=req.use_ai,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    _broadcast(request, "plan_updated", plan_id)
    if isinstance(res, dict) and res.get("plan"):
        res = {**res, "plan": _sanitize_write_response(res["plan"], user)}
    return res


@router.get("/plans/{plan_id}/snapshots")
async def list_plan_snapshots(plan_id: str, request: Request, user: AuthUser = Depends(require_user)):
    db, store = _get_stores(request)
    plan = _require_plan_read(plan_id, db, store, user)
    snaps = store.list_snapshots(plan_id)
    is_owner = (not plan.get("owner_id")) or (plan.get("owner_id") == user.owner_id)
    if not is_owner:
        cleaned: list[dict[str, Any]] = []
        for s in snaps:
            s_copy = dict(s)
            if isinstance(s_copy.get("blocks"), list):
                s_copy["blocks"] = [
                    b for b in s_copy["blocks"]
                    if b.get("type") != "private_note" and not b.get("private")
                ]
            cleaned.append(s_copy)
        snaps = cleaned
    return {"snapshots": snaps}


@router.post("/plans/{plan_id}/snapshots")
async def create_plan_snapshot(
    plan_id: str,
    req: SnapshotCreateReq,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    _, store = _get_stores(request)
    _require_plan_write(plan_id, store, user)
    snap = store.create_snapshot(plan_id, label=req.label, trigger_kind="manual")
    if not snap:
        raise HTTPException(status_code=404, detail="강의안을 찾을 수 없습니다.")
    return {"snapshot": snap}


@router.post("/plans/{plan_id}/snapshots/{snap_id}/restore")
async def restore_plan_snapshot(
    plan_id: str,
    snap_id: str,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    _, store = _get_stores(request)
    _require_plan_write(plan_id, store, user)
    restored = store.restore_snapshot(plan_id, snap_id)
    if not restored:
        raise HTTPException(status_code=404, detail="복원할 스냅샷을 찾을 수 없습니다.")
    _broadcast(request, "plan_updated", plan_id)
    return {"plan": _sanitize_write_response(restored, user)}


@router.post("/plans/{plan_id}/fork")
async def fork_plan_from_bank(
    plan_id: str,
    request: Request,
    req: ForkReq | None = None,
    user: AuthUser = Depends(require_user),
):
    db, store = _get_stores(request)
    _require_plan_read(plan_id, db, store, user)
    gid = req.group_id if req else ""
    forked = store.fork_plan(plan_id, owner_id=user.owner_id, owner_label=user.label or "교역자", group_id=gid)
    if not forked:
        raise HTTPException(status_code=404, detail="복제할 강의안을 찾을 수 없습니다.")
    _broadcast(request, "plan_forked", forked["id"])
    return {"plan": forked}


@router.post("/plans/{plan_id}/clone")
async def clone_plan_alias(plan_id: str, request: Request, user: AuthUser = Depends(require_user)):
    db, store = _get_stores(request)
    _require_plan_read(plan_id, db, store, user)
    forked = store.fork_plan(plan_id, owner_id=user.owner_id, owner_label=user.label or "교역자")
    if not forked:
        raise HTTPException(status_code=404, detail="복제할 강의안을 찾을 수 없습니다.")
    _broadcast(request, "plan_forked", forked["id"])
    return {"plan": forked}


@router.delete("/plans/{plan_id}")
async def delete_plan(plan_id: str, request: Request, user: AuthUser = Depends(require_user)):
    _, store = _get_stores(request)
    existing = store.get_plan(plan_id)
    if not existing:
        raise HTTPException(status_code=404, detail="강의안을 찾을 수 없습니다.")
    if user.role != "admin" and existing["owner_id"] and existing["owner_id"] != user.owner_id:
        raise HTTPException(status_code=403, detail="본인이 작성한 강의안 또는 관리자만 삭제할 수 있습니다.")
    store.delete_plan(plan_id)
    delete_plan_exports(plan_id)
    _broadcast(request, "plan_deleted", plan_id)
    return {"ok": True}


# ── Deliverables & Exports (strictly non-private on audience surfaces) ───────

@router.get("/plans/{plan_id}/kakao")
async def get_kakao_copy(plan_id: str, request: Request, user: AuthUser = Depends(require_user)):
    db, store = _get_stores(request)
    plan = _require_plan_read(plan_id, db, store, user)
    safe = sanitize_plan_for_viewer(plan, viewer_owner_id=user.owner_id, force_strip_private=True)
    return {"kakao_cards": build_kakao_notice_v2(safe)}


def _resolve_plan_illustration_uri(plan: dict[str, Any]) -> str:
    ig = plan.get("infographic") or {}
    if not isinstance(ig, dict):
        return ""
    direct = str(ig.get("illustration_data_uri") or "").strip()
    if direct:
        return direct
    aid = str(ig.get("illustration_asset_id") or "").strip()
    if not aid:
        return ""
    assets = plan.get("visual_assets") or []
    asset = next((a for a in assets if isinstance(a, dict) and str(a.get("id") or "") == aid), None)
    fp = resolve_asset_file(plan["id"], asset) if asset else (get_plan_assets_dir(plan["id"]) / f"{aid}.png")
    if fp and fp.exists() and fp.is_file():
        mime = str((asset or {}).get("mime_type") or "image/png")
        b64 = base64.b64encode(fp.read_bytes()).decode("ascii")
        return f"data:{mime};base64,{b64}"
    return ""


@router.get("/plans/{plan_id}/infographic/html")
async def get_infographic_html(
    plan_id: str,
    request: Request,
    template: str | None = None,
    theme: str | None = None,
    palette: str = "navy",
    user: AuthUser = Depends(require_user),
):
    db, store = _get_stores(request)
    plan = _require_plan_read(plan_id, db, store, user)
    safe = sanitize_plan_for_viewer(plan, viewer_owner_id=user.owner_id, force_strip_private=True)
    tmpl = theme or template or "academy_quadrant"
    illust = _resolve_plan_illustration_uri(safe)
    html_str = render_infographic_html(safe, template_id=tmpl, palette_id=palette, illustration_data_uri=illust)
    return JSONResponse({"html": html_str})


@router.post("/plans/{plan_id}/infographic/illustrate")
async def generate_plan_illustration(plan_id: str, request: Request, user: AuthUser = Depends(require_user)):
    db, store = _get_stores(request)
    plan = _require_plan_write(plan_id, store, user)
    data_uri, message = await generate_optional_illustration(
        db, f"{plan.get('title', '')} {plan.get('subtitle', '')}"
    )
    asset_url = ""
    if data_uri:
        # Store generated illustration on disk instead of bloating SQLite with MB-sized base64
        ig = dict(plan.get("infographic") or {})
        ig.pop("illustration_data_uri", None)
        if data_uri.startswith("data:") and "," in data_uri:
            try:
                _, b64_part = data_uri.split(",", 1)
                raw = base64.b64decode(b64_part)
                aid = f"ill_{uuid.uuid4().hex[:10]}"
                fn = f"{aid}.png"
                out = get_plan_assets_dir(plan_id) / fn
                out.write_bytes(raw)
                asset_url = f"/api/lecture/plans/{plan_id}/assets/{aid}/file"
                ig["illustration_asset_id"] = aid
                ig["illustration_url"] = asset_url
                assets = list(plan.get("visual_assets") or [])
                assets.insert(
                    0,
                    {
                        "id": aid,
                        "kind": "illustration",
                        "preset_id": "cover_banner",
                        "preset_label": "인포그래픽 삽화",
                        "style_id": "fine_art",
                        "style_label": "AI 삽화",
                        "ratio": "16:9",
                        "width": 1024,
                        "height": 1024,
                        "title": f"{plan.get('title', '강의')} 삽화",
                        "file_name": fn,
                        "mime_type": "image/png",
                        "size_bytes": len(raw),
                        "engine": "ai_illustration",
                        "url": asset_url,
                        "created_at": "",
                    },
                )
                store.update_plan(plan_id, {"infographic": ig, "visual_assets": assets[:40]})
            except Exception:
                ig["illustration_data_uri"] = data_uri
                store.update_plan(plan_id, {"infographic": ig})
    return {"ok": bool(data_uri), "has_illustration": bool(data_uri), "url": asset_url, "message": message}


# ── Visual Studio (Images, Cardnews, Posters, Infographics) & Creative Add-ons ──

@router.get("/media/presets")
async def get_media_presets(user: AuthUser = Depends(require_user)):
    palette_labels = {
        "navy": "딥 네이비",
        "forest": "포레스트 그린",
        "burgundy": "버건디",
        "amber": "앰버 오커",
    }
    return {
        "presets": VISUAL_PRESETS,
        "styles": VISUAL_STYLES,
        "infographic_templates": [
            {"id": "academy_quadrant", "label": "아카데미 4분면 요약", "desc": "핵심 논지·원문·질문·실천 4분면 카드"},
            {"id": "editorial_timeline", "label": "에디토리얼 타임라인", "desc": "흐름 중심 1장 요약"},
            *INFOGRAPHIC_TEMPLATES,
        ],
        "infographic_palettes": [
            {"id": k, "label": palette_labels.get(k, k), **v}
            for k, v in PALETTES.items()
        ],
        "creative_addons": CREATIVE_ADDONS,
    }


@router.get("/plans/{plan_id}/assets")
async def list_plan_assets(plan_id: str, request: Request, user: AuthUser = Depends(require_user)):
    db, store = _get_stores(request)
    plan = _require_plan_read(plan_id, db, store, user)
    return {"assets": list(plan.get("visual_assets") or [])}


@router.post("/plans/{plan_id}/assets/generate")
async def generate_plan_asset_route(
    plan_id: str,
    req: VisualAssetGenReq,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    db, store = _get_stores(request)
    plan = _require_plan_write(plan_id, store, user)
    asset = await generate_visual_asset(
        db=db,
        store=store,
        plan=plan,
        preset_id=req.preset_id,
        style_id=req.style_id,
        custom_title=req.custom_title,
        custom_subtitle=req.custom_subtitle,
        custom_body=req.custom_body,
        custom_prompt=req.custom_prompt,
        use_ai=req.use_ai,
    )
    _broadcast(request, "plan_updated", plan_id)
    return {"ok": True, "asset": asset}


@router.post("/plans/{plan_id}/assets/batch-generate")
async def batch_generate_plan_assets_route(
    plan_id: str,
    req: BatchVisualAssetGenReq,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    db, store = _get_stores(request)
    plan = _require_plan_write(plan_id, store, user)
    res = await batch_generate_block_visuals(
        db=db,
        store=store,
        plan=plan,
        style_id=req.style_id,
        use_ai=req.use_ai,
        max_blocks=req.max_blocks,
        overwrite=req.overwrite,
    )
    _broadcast(request, "plan_updated", plan_id)
    return {
        "ok": True,
        "created_count": res["created_count"],
        "attached_block_ids": res["attached_block_ids"],
        "assets": res["assets"],
        "plan": _sanitize_write_response(res["plan"], user),
    }


@router.post("/plans/{plan_id}/assets/upload")
async def upload_plan_asset_route(
    plan_id: str,
    request: Request,
    file: UploadFile = File(...),
    caption: str = Form(""),
    user: AuthUser = Depends(require_user),
):
    _, store = _get_stores(request)
    plan = _require_plan_write(plan_id, store, user)
    data = await file.read(16 * 1024 * 1024)
    try:
        asset = await asyncio.to_thread(
            save_uploaded_visual_asset,
            store,
            plan,
            data,
            file.filename or "image.png",
            caption,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    _broadcast(request, "plan_updated", plan_id)
    return {"ok": True, "asset": asset}


@router.get("/plans/{plan_id}/assets/{asset_id}/file")
def get_plan_asset_file(
    plan_id: str,
    asset_id: str,
    request: Request,
    download: int = Query(default=0),
    user: AuthUser = Depends(require_user),
):
    db, store = _get_stores(request)
    plan = _require_plan_read(plan_id, db, store, user)
    asset = next((a for a in (plan.get("visual_assets") or []) if str(a.get("id")) == asset_id), None)
    if not asset:
        raise HTTPException(status_code=404, detail="이미지 자산을 찾을 수 없습니다.")
    fp = resolve_asset_file(plan_id, asset)
    if fp is None:
        raise HTTPException(status_code=404, detail="이미지 파일이 디스크에 존재하지 않습니다.")
    st = fp.stat()
    etag = f'W/"ast-{st.st_size}-{st.st_mtime_ns}"'
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag, "Cache-Control": "private, max-age=3600"})
    dl_name = f"{asset.get('title') or asset_id}{fp.suffix}"
    headers = {"ETag": etag, "Cache-Control": "private, max-age=3600"}
    if download:
        headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(dl_name)}"
    return FileResponse(
        path=str(fp),
        media_type=str(asset.get("mime_type") or "image/png"),
        headers=headers,
    )


@router.delete("/plans/{plan_id}/assets/{asset_id}")
async def delete_plan_asset_route(
    plan_id: str,
    asset_id: str,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    _, store = _get_stores(request)
    plan = _require_plan_write(plan_id, store, user)
    ok = delete_visual_asset(store, plan, asset_id)
    if not ok:
        raise HTTPException(status_code=404, detail="이미지 자산을 찾을 수 없습니다.")
    _broadcast(request, "plan_updated", plan_id)
    return {"ok": True}


@router.post("/plans/{plan_id}/creative-addon")
async def add_creative_addon_route(
    plan_id: str,
    req: CreativeAddonReq,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    db, store = _get_stores(request)
    plan = _require_plan_write(plan_id, store, user)
    try:
        res = await generate_creative_addon(db, store, plan, req.addon_id, use_ai=req.use_ai)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    _broadcast(request, "plan_updated", plan_id)
    return {
        "ok": True,
        "block": res["block"],
        "engine": res["engine"],
        "plan": _sanitize_write_response(res["plan"], user),
    }


@router.get("/plans/{plan_id}/handout/html")
async def get_handout_preview_html(
    plan_id: str,
    request: Request,
    variant: str = "student_worksheet",
    theme: str = "academy_workbook",
    user: AuthUser = Depends(require_user),
):
    db, store = _get_stores(request)
    plan = _require_plan_read(plan_id, db, store, user)
    safe = sanitize_plan_for_viewer(plan, viewer_owner_id=user.owner_id, force_strip_private=True)
    return JSONResponse({"html": render_lecture_handout_html(safe, variant=variant, theme=theme)})


def _run_export(
    plan: dict[str, Any],
    fmt: str,
    variant: str,
    theme: str,
    palette: str,
    template: str | None,
    include_private_notes: bool = False,
) -> FileResponse:
    f = fmt.lower().strip()
    if f == "docx":
        path = export_lecture_docx(plan, variant=variant, theme=theme or "academy_workbook")
        media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    elif f == "pdf":
        path = export_lecture_pdf(plan, variant=variant, theme=theme or "academy_workbook")
        media = "application/pdf"
    elif f == "hwpx":
        path = export_lecture_hwpx(plan, variant=variant, theme=theme or "academy_workbook")
        media = "application/hwp+zip"
    elif f == "pptx":
        from core.ppt_architect import PPT_THEMES

        if theme in PPT_THEMES:
            path = export_lecture_flagship_pptx(plan, theme_id=theme, include_private_notes=include_private_notes)
        else:
            pptx_theme = theme if theme in PPTX_THEMES else "sanctuary_dark"
            path = export_lecture_pptx(plan, theme=pptx_theme, include_private_notes=include_private_notes)
        media = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    elif f == "flagship_pptx":
        path = export_lecture_flagship_pptx(plan, theme_id=theme or "sanctuary_parchment", include_private_notes=include_private_notes)
        media = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    elif f == "pack":
        path = export_lecture_pack_zip(plan, theme_id=theme or "sanctuary_parchment", include_private_notes=include_private_notes)
        media = "application/zip"
    elif f == "png":
        safe = sanitize_plan_for_viewer(plan, force_strip_private=True)
        illust = _resolve_plan_illustration_uri(safe)
        path = export_infographic_png(
            safe, template_id=(theme or template or "academy_quadrant"), palette_id=palette, illustration_data_uri=illust
        )
        media = "image/png"
    elif f == "infographic_pdf":
        safe = sanitize_plan_for_viewer(plan, force_strip_private=True)
        illust = _resolve_plan_illustration_uri(safe)
        path = export_infographic_pdf(
            safe, template_id=(theme or template or "academy_quadrant"), palette_id=palette, illustration_data_uri=illust
        )
        media = "application/pdf"
    else:
        raise HTTPException(status_code=400, detail="지원하지 않는 출력 포맷입니다.")

    encoded = quote(path.name)
    return FileResponse(
        path=str(path),
        media_type=media,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded}"},
    )


@router.get("/scripture-lookup")
def lookup_scripture_endpoint(
    request: Request,
    ref: str = Query(..., min_length=2),
    doc_id: str | None = Query(default=None),
    notebook_id: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=50),
    user: AuthUser = Depends(require_user),
):
    db, _ = _get_stores(request)
    res = search_scripture_in_db(db, ref, notebook_id=notebook_id, doc_id=doc_id, limit=limit)
    return {"ok": True, **res}


@router.get("/tri-pillar-graph")
def get_tri_pillar_graph_endpoint(
    request: Request,
    ref: str = Query(default=""),
    doc_id: str = Query(default=""),
    user: AuthUser = Depends(require_user),
):
    db, store = _get_stores(request)
    meeting_store = getattr(request.app.state, "meeting_store", None) or MeetingStore(db_path=db.db_path)
    graph = build_tri_pillar_graph(db, store, meeting_store, ref=ref, doc_id=doc_id)
    return {"ok": True, **graph}


@router.post("/transpile-from-policy")
async def transpile_from_policy_endpoint(
    req: PolicyTranspileReq,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    db, store = _get_stores(request)
    std_store = getattr(request.app.state, "std_store", None) or StandardizationStore(db_path=db.db_path)
    meeting_store = getattr(request.app.state, "meeting_store", None) or MeetingStore(db_path=db.db_path)
    try:
        res = await asyncio.to_thread(
            transpile_policy_to_pulpit,
            db,
            std_store,
            store,
            meeting_store,
            pub_id=req.pub_id,
            doc_id=req.doc_id,
            meeting_id=req.meeting_id,
            target_audience=req.target_audience,
            duration_minutes=req.duration_minutes,
            owner_id=user.owner_id,
            owner_label=user.label or "교역자",
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    _broadcast(request, "plan_created", res["plan"]["id"])
    return {"ok": True, **res}


def _sanitize_lectern_citation(plan: dict[str, Any] | None, pushed: Any) -> dict[str, Any] | None:
    """Reject any pushed lectern citation that references a private_note block, private content, or [비공개] marker."""
    if not isinstance(pushed, dict):
        return None
    if pushed.get("type") == "private_note" or bool(pushed.get("private")):
        return None

    def _iter_strings(obj: Any) -> list[str]:
        out: list[str] = []
        if isinstance(obj, str):
            s = obj.strip()
            if s:
                out.append(s)
        elif isinstance(obj, dict):
            for v in obj.values():
                out.extend(_iter_strings(v))
        elif isinstance(obj, list):
            for v in obj:
                out.extend(_iter_strings(v))
        return out

    pushed_strings = _iter_strings(pushed)
    for s in pushed_strings:
        if "[비공개]" in s:
            return None

    if plan:
        priv_blocks = [
            b for b in (plan.get("blocks") or [])
            if isinstance(b, dict) and (b.get("type") == "private_note" or bool(b.get("private")))
        ]
        priv_ids = {str(b.get("id") or "").strip() for b in priv_blocks if str(b.get("id") or "").strip()}
        cand_bid = str(pushed.get("block_id") or pushed.get("id") or "").strip()
        if cand_bid and cand_bid in priv_ids:
            return None

        priv_tokens: list[str] = []
        for pb in priv_blocks:
            for k in ("title", "body", "quote"):
                raw = str(pb.get(k) or "").strip()
                if len(raw) >= 4:
                    priv_tokens.append(raw)
                for ln in raw.splitlines():
                    ln_s = ln.strip()
                    if len(ln_s) >= 4 and ln_s not in priv_tokens:
                        priv_tokens.append(ln_s)

        for s in pushed_strings:
            for tok in priv_tokens:
                if tok in s:
                    return None
            if len(s) >= 12:
                for pb in priv_blocks:
                    for k in ("body", "quote"):
                        full_val = str(pb.get(k) or "").strip()
                        if full_val and s in full_val:
                            return None

    return pushed


@router.get("/lectern/{plan_id}/state")
def get_lectern_state_endpoint(
    plan_id: str,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    db, store = _get_stores(request)
    plan = _require_plan_read(plan_id, db, store, user)
    state = dict(store.get_lectern_state(plan_id))
    state["pushed_citation"] = _sanitize_lectern_citation(plan, state.get("pushed_citation"))
    return {"ok": True, "state": state}


@router.post("/lectern/{plan_id}/state")
def set_lectern_state_endpoint(
    plan_id: str,
    req: LecternStateReq,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    _, store = _get_stores(request)
    plan = _require_plan_write(plan_id, store, user)
    pushed = _sanitize_lectern_citation(plan, req.pushed_citation)
    clear_cite = req.clear_citation or (req.pushed_citation is not None and pushed is None)
    state = store.set_lectern_state(
        plan_id,
        active_block_idx=req.active_block_idx,
        active_block_id=req.active_block_id,
        black_screen=req.black_screen,
        pushed_citation=pushed,
        clear_citation=clear_cite,
        updated_by=user.owner_id or user.label or "교역자",
    )
    bus = getattr(request.app.state, "events", None)
    if bus is not None:
        bus.publish("lectern_state", plan_id=plan_id, state=state)
    return {"ok": True, "state": state}


@router.get("/plans/{plan_id}/drift")
def check_plan_drift_endpoint(
    plan_id: str,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    db, store = _get_stores(request)
    _require_plan_read(plan_id, db, store, user)
    res = detect_and_heal_plan_citations(db, store, plan_id, auto_heal=False)
    return {"ok": True, **{k: v for k, v in res.items() if k != "plan"}, "plan": _sanitize_write_response(res["plan"], user)}


@router.post("/plans/{plan_id}/heal-drift")
def heal_plan_drift_endpoint(
    plan_id: str,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    db, store = _get_stores(request)
    _require_plan_write(plan_id, store, user)
    res = detect_and_heal_plan_citations(db, store, plan_id, auto_heal=True)
    _broadcast(request, "plan_updated", plan_id)
    return {"ok": True, **{k: v for k, v in res.items() if k != "plan"}, "plan": _sanitize_write_response(res["plan"], user)}


@router.get("/plans/{plan_id}/export")
def export_lecture_file(
    plan_id: str,
    request: Request,
    format: str = Query(default="docx"),
    variant: str = Query(default="student_worksheet"),
    theme: str = Query(default=""),
    template: str | None = None,
    palette: str = "navy",
    include_private_notes: bool = Query(default=False),
    user: AuthUser = Depends(require_user),
):
    db, store = _get_stores(request)
    plan = _require_plan_read(plan_id, db, store, user)
    is_owner = (not plan.get("owner_id")) or (plan.get("owner_id") == user.owner_id)
    allow_private = bool(include_private_notes) and is_owner and format.lower() in ("pptx", "flagship_pptx", "pack")
    export_plan = plan if allow_private else sanitize_plan_for_viewer(plan, force_strip_private=True)
    return _run_export(export_plan, format, variant, theme, palette, template, include_private_notes=allow_private)


@router.get("/plans/{plan_id}/export/{fmt}")
def export_lecture_file_path(
    plan_id: str,
    fmt: str,
    request: Request,
    variant: str = Query(default="student_worksheet"),
    theme: str = Query(default=""),
    template: str | None = None,
    palette: str = "navy",
    include_private_notes: bool = Query(default=False),
    user: AuthUser = Depends(require_user),
):
    db, store = _get_stores(request)
    plan = _require_plan_read(plan_id, db, store, user)
    is_owner = (not plan.get("owner_id")) or (plan.get("owner_id") == user.owner_id)
    allow_private = bool(include_private_notes) and is_owner and fmt.lower() in ("pptx", "flagship_pptx", "pack")
    export_plan = plan if allow_private else sanitize_plan_for_viewer(plan, force_strip_private=True)
    return _run_export(export_plan, fmt, variant, theme, palette, template, include_private_notes=allow_private)


# ---- LV.15: Logos Source Highlights CRUD ----

@router.get("/plans/{plan_id}/highlights")
def list_source_highlights_endpoint(
    plan_id: str,
    request: Request,
    doc_id: str = Query(default="", max_length=80),
    page_no: int | None = Query(default=None, ge=1),
    user: AuthUser = Depends(require_user),
):
    db, store = _get_stores(request)
    _require_plan_read(plan_id, db, store, user)
    items = store.list_source_highlights(plan_id, doc_id=doc_id, page_no=page_no)
    return {"ok": True, "highlights": items}


@router.post("/plans/{plan_id}/highlights")
def create_source_highlight_endpoint(
    plan_id: str,
    req: SourceHighlightReq,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    _, store = _get_stores(request)
    _require_plan_write(plan_id, store, user)
    item = store.create_source_highlight(
        plan_id=plan_id,
        doc_id=req.doc_id,
        page_no=req.page_no,
        quote=req.quote,
        note=req.note,
        color=req.color,
        owner_id=user.owner_id or user.label or "",
    )
    return {"ok": True, "highlight": item}


# ---- LV.17: Lecture One-Click Studio (9 Specialized Lecture/Sermon/Small-Group Tools) ----

class LectureStudioGenerateReq(BaseModel):
    artifact_type: str = Field(..., max_length=40)
    topic: str = Field(default="", max_length=200)
    title: str = Field(default="", max_length=120)
    use_ai: bool = False
    options: dict[str, Any] = Field(default_factory=dict)


class LectureStudioBatchReq(BaseModel):
    artifact_types: list[str] = Field(
        default_factory=lambda: [
            "lecture_slides",
            "lecture_workbook",
            "lecture_smallgroup",
            "lecture_audio",
        ],
        min_length=1,
        max_length=9,
    )
    topic: str = Field(default="", max_length=200)


@router.get("/plans/{plan_id}/studio/types")
def get_lecture_studio_types_endpoint(
    plan_id: str,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    from core.lecture_studio_pack import LECTURE_DEFAULT_BATCH_PACK, LECTURE_STUDIO_TYPES

    db, store = _get_stores(request)
    _require_plan_read(plan_id, db, store, user)
    return {
        "ok": True,
        "types": LECTURE_STUDIO_TYPES,
        "default_batch_pack": LECTURE_DEFAULT_BATCH_PACK,
    }


@router.get("/plans/{plan_id}/studio/customize-meta")
async def get_lecture_studio_customize_meta_endpoint(
    plan_id: str,
    request: Request,
    artifact_type: str = Query(default="lecture_workbook", max_length=40),
    user: AuthUser = Depends(require_user),
):
    from core.lecture_studio_pack import get_lecture_studio_customize_meta

    db, store = _get_stores(request)
    plan = _require_plan_read(plan_id, db, store, user)
    is_owner = (not plan.get("owner_id")) or (plan.get("owner_id") == user.owner_id) or (user.role == "admin")
    safe_plan = plan if is_owner else sanitize_plan_for_viewer(plan, force_strip_private=True)
    meta = await asyncio.to_thread(get_lecture_studio_customize_meta, db, store, safe_plan, artifact_type)
    return meta


@router.get("/plans/{plan_id}/studio/artifacts")
async def list_lecture_studio_artifacts_endpoint(
    plan_id: str,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    from core.lecture_studio_pack import list_lecture_studio_artifacts

    db, store = _get_stores(request)
    _require_plan_read(plan_id, db, store, user)
    items = await asyncio.to_thread(list_lecture_studio_artifacts, db, plan_id)
    return {"ok": True, "items": items}


@router.post("/plans/{plan_id}/studio/generate")
async def generate_lecture_studio_artifact_endpoint(
    plan_id: str,
    body: LectureStudioGenerateReq,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    from core.lecture_studio_pack import generate_lecture_studio_artifact

    db, store = _get_stores(request)
    plan = _require_plan_read(plan_id, db, store, user)
    is_owner = (not plan.get("owner_id")) or (plan.get("owner_id") == user.owner_id) or (user.role == "admin")
    safe_plan = plan if is_owner else sanitize_plan_for_viewer(plan, force_strip_private=True)
    try:
        art = await generate_lecture_studio_artifact(
            db=db,
            lecture_store=store,
            plan=safe_plan,
            artifact_type=body.artifact_type,
            topic=body.topic,
            custom_title=body.title,
            created_by=user.label or "교역자",
            use_ai=body.use_ai,
            options=body.options,
            include_private=is_owner,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "artifact": art}


@router.post("/plans/{plan_id}/studio/generate-batch")
async def generate_lecture_studio_batch_endpoint(
    plan_id: str,
    body: LectureStudioBatchReq,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    from core.lecture_studio_pack import generate_lecture_studio_artifact

    db, store = _get_stores(request)
    plan = _require_plan_read(plan_id, db, store, user)
    is_owner = (not plan.get("owner_id")) or (plan.get("owner_id") == user.owner_id) or (user.role == "admin")
    safe_plan = plan if is_owner else sanitize_plan_for_viewer(plan, force_strip_private=True)
    created: list[dict[str, Any]] = []
    errors: list[str] = []
    for atype in body.artifact_types:
        try:
            art = await generate_lecture_studio_artifact(
                db=db,
                lecture_store=store,
                plan=safe_plan,
                artifact_type=atype,
                topic=body.topic,
                created_by=user.label or "교역자",
                use_ai=False,
                include_private=is_owner,
            )
            created.append(art)
        except Exception as exc:
            errors.append(f"{atype}: {exc}")
    if not created and errors:
        raise HTTPException(status_code=400, detail="; ".join(errors))
    return {"ok": True, "artifacts": created, "errors": errors}


@router.delete("/plans/{plan_id}/highlights/{highlight_id}")
def delete_source_highlight_endpoint(
    plan_id: str,
    highlight_id: str,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    _, store = _get_stores(request)
    _require_plan_write(plan_id, store, user)
    ok = store.delete_source_highlight(plan_id, highlight_id)
    if not ok:
        raise HTTPException(status_code=404, detail="하이라이트를 찾을 수 없습니다.")
    return {"ok": True}
