from __future__ import annotations

from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field

from core.bible import search_scripture_in_db
from core.config import DEFAULT_NOTEBOOK_ID
from core.database import Database
from core.infographic import (
    export_infographic_pdf,
    export_infographic_png,
    generate_optional_illustration,
    render_infographic_html,
)
from core.lecture_book import (
    analyze_book_blueprint,
    extract_book_structure_offline,
    get_book_page_content,
    needs_v2_reparse,
    render_book_page_image,
)
from core.lecture_export import (
    PPTX_THEMES,
    VARIANT_LABELS,
    export_lecture_docx,
    export_lecture_hwpx,
    export_lecture_pdf,
    export_lecture_pptx,
    render_lecture_handout_html,
)
from core.lecture_store import (
    BLOCK_TYPES,
    BLOCK_TYPE_LABELS,
    LectureStore,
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
    generate_lecture_plan,
    generate_series_curriculum,
    refine_lecture_block,
    transform_plan_density,
)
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


class BlocksAutosaveReq(BaseModel):
    blocks: list[dict[str, Any]]
    title: str | None = None
    subtitle: str | None = None
    bound_docs: list[dict[str, Any]] | None = None
    duration_minutes: int | None = None
    status: str | None = None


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


def _require_plan_write(plan_id: str, store: LectureStore, user: AuthUser) -> dict[str, Any]:
    existing = store.get_plan(plan_id)
    if not existing:
        raise HTTPException(status_code=404, detail="강의안을 찾을 수 없습니다.")
    if user.role != "admin" and existing.get("owner_id") and existing.get("owner_id") != user.owner_id:
        raise HTTPException(status_code=403, detail="본인이 작성한 강의안만 수정할 수 있습니다.")
    return existing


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
            struct = extract_book_structure_offline(db, doc_id)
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
            struct = extract_book_structure_offline(db, doc_id)
            struct["toc_locked"] = False
            struct["force_overwrite_toc"] = True
            bp = store.upsert_blueprint(struct)
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e))
    else:
        bp = store.get_blueprint_by_doc(doc_id)
        if not bp:
            try:
                bp = store.upsert_blueprint(extract_book_structure_offline(db, doc_id))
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
    try:
        png = render_book_page_image(db, doc_id, page_no, zoom=zoom)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    import hashlib as _hl
    etag = f'W/"{_hl.sha1(png).hexdigest()[:16]}"'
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

    if req.course_id:
        course = store.get_course(req.course_id)
        if course:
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
    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    if "blocks" in updates:
        updates.update(derive_aux_from_blocks({**existing, **updates}))
    updated = store.update_plan(plan_id, updates)
    _broadcast(request, "plan_updated", plan_id)
    return {"plan": updated}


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
    updates: dict[str, Any] = {"blocks": req.blocks}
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
    updated = store.update_plan(plan_id, updates)
    return {"plan": updated}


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
    return {"plan": restored}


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
    _broadcast(request, "plan_deleted", plan_id)
    return {"ok": True}


# ── Deliverables & Exports (strictly non-private on audience surfaces) ───────

@router.get("/plans/{plan_id}/kakao")
async def get_kakao_copy(plan_id: str, request: Request, user: AuthUser = Depends(require_user)):
    db, store = _get_stores(request)
    plan = _require_plan_read(plan_id, db, store, user)
    safe = sanitize_plan_for_viewer(plan, viewer_owner_id=user.owner_id, force_strip_private=True)
    return {"kakao_cards": build_kakao_notice_v2(safe)}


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
    illust = str((safe.get("infographic") or {}).get("illustration_data_uri") or "")
    html_str = render_infographic_html(safe, template_id=tmpl, palette_id=palette, illustration_data_uri=illust)
    return JSONResponse({"html": html_str})


@router.post("/plans/{plan_id}/infographic/illustrate")
async def generate_plan_illustration(plan_id: str, request: Request, user: AuthUser = Depends(require_user)):
    db, store = _get_stores(request)
    plan = _require_plan_write(plan_id, store, user)
    data_uri, message = await generate_optional_illustration(
        db, f"{plan.get('title', '')} {plan.get('subtitle', '')}"
    )
    if data_uri:
        ig = dict(plan.get("infographic") or {})
        ig["illustration_data_uri"] = data_uri
        store.update_plan(plan_id, {"infographic": ig})
    return {"ok": bool(data_uri), "has_illustration": bool(data_uri), "message": message}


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


def _run_export(plan: dict[str, Any], fmt: str, variant: str, theme: str, palette: str, template: str | None) -> FileResponse:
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
        pptx_theme = theme if theme in PPTX_THEMES else "sanctuary_dark"
        path = export_lecture_pptx(plan, theme=pptx_theme)
        media = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    elif f == "png":
        safe = sanitize_plan_for_viewer(plan, force_strip_private=True)
        illust = str((safe.get("infographic") or {}).get("illustration_data_uri") or "")
        path = export_infographic_png(
            safe, template_id=(theme or template or "academy_quadrant"), palette_id=palette, illustration_data_uri=illust
        )
        media = "image/png"
    elif f == "infographic_pdf":
        safe = sanitize_plan_for_viewer(plan, force_strip_private=True)
        illust = str((safe.get("infographic") or {}).get("illustration_data_uri") or "")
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


@router.get("/plans/{plan_id}/export")
def export_lecture_file(
    plan_id: str,
    request: Request,
    format: str = Query(default="docx"),
    variant: str = Query(default="student_worksheet"),
    theme: str = Query(default=""),
    template: str | None = None,
    palette: str = "navy",
    user: AuthUser = Depends(require_user),
):
    db, store = _get_stores(request)
    plan = _require_plan_read(plan_id, db, store, user)
    is_owner = (not plan.get("owner_id")) or (plan.get("owner_id") == user.owner_id)
    # Only owner's PPTX export may embed private_note inside speaker notes; all other formats strip automatically
    export_plan = plan if (is_owner and format.lower() == "pptx") else sanitize_plan_for_viewer(plan, force_strip_private=True)
    return _run_export(export_plan, format, variant, theme, palette, template)


@router.get("/plans/{plan_id}/export/{fmt}")
def export_lecture_file_path(
    plan_id: str,
    fmt: str,
    request: Request,
    variant: str = Query(default="student_worksheet"),
    theme: str = Query(default=""),
    template: str | None = None,
    palette: str = "navy",
    user: AuthUser = Depends(require_user),
):
    db, store = _get_stores(request)
    plan = _require_plan_read(plan_id, db, store, user)
    is_owner = (not plan.get("owner_id")) or (plan.get("owner_id") == user.owner_id)
    export_plan = plan if (is_owner and fmt.lower() == "pptx") else sanitize_plan_for_viewer(plan, force_strip_private=True)
    return _run_export(export_plan, fmt, variant, theme, palette, template)
