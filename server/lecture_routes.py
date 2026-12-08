from __future__ import annotations

from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from core.config import DEFAULT_NOTEBOOK_ID
from core.database import Database
from core.hymn_catalog import get_full_catalog, recommend_verified_hymns
from core.infographic import (
    INFOGRAPHIC_TEMPLATES,
    PALETTES,
    export_infographic_pdf,
    export_infographic_png,
    generate_optional_illustration,
    render_infographic_html,
)
from core.lecture_book import analyze_book_blueprint, extract_book_structure_offline
from core.lecture_export import (
    VARIANT_LABELS,
    export_lecture_docx,
    export_lecture_hwpx,
    export_lecture_pdf,
    export_lecture_pptx,
    render_lecture_handout_html,
)
from core.lecture_store import LectureStore
from core.lecture_studio import (
    AUDIENCE_PRESETS,
    PREP_MODES,
    generate_lecture_plan,
    generate_series_curriculum,
)
from server.auth import AuthUser, require_user

router = APIRouter(prefix="/api/lecture", tags=["lecture-studio"])


class BookAnalyzeReq(BaseModel):
    mode: str = Field(default="hybrid")  # quick | chapter | hybrid | full
    chapter_indices: list[int] | None = None
    page_start: int | None = None
    page_end: int | None = None
    use_ai: bool = True


class LectureGenerateReq(BaseModel):
    doc_id: str = Field(..., min_length=1)
    chapter_index: int | None = None
    page_start: int | None = None
    page_end: int | None = None
    prep_mode: str = Field(default="standard")  # sos_5min | standard | deep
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
    audience_preset: str | None = None
    duration_minutes: int | None = None
    author_intent_note: str | None = None
    core_summary_3lines: list[str] | None = None
    segments: list[dict[str, Any]] | None = None
    anticipated_qa: list[dict[str, Any]] | None = None
    homework: dict[str, Any] | None = None
    hymns: list[dict[str, Any]] | None = None
    worksheet: dict[str, Any] | None = None
    infographic: dict[str, Any] | None = None
    kakao_cards: dict[str, Any] | None = None
    group_id: str | None = None
    is_shared: bool | None = None
    bump_version: bool = False


class CourseGenerateReq(BaseModel):
    doc_id: str = Field(..., min_length=1)
    title: str = Field(default="", max_length=120)
    total_weeks: int = Field(default=8, ge=1, le=24)
    audience_preset: str = Field(default="discipleship")
    duration_minutes: int = Field(default=60, ge=15, le=240)
    group_id: str = Field(default="", max_length=60)
    is_shared: bool = False
    use_ai: bool = True


class CustomHymnCreateReq(BaseModel):
    kind: str = Field(default="ccm")  # hymnal | ccm | gospel
    number: str = Field(default="", max_length=16)
    title: str = Field(..., min_length=1, max_length=120)
    artist: str = Field(default="", max_length=80)
    themes: list[str] = Field(default_factory=list)
    mood: str = Field(default="경배·은혜", max_length=40)
    timing: str = Field(default="여는 찬양", max_length=40)
    note: str = Field(default="", max_length=300)


def _get_stores(request: Request) -> tuple[Database, LectureStore]:
    db: Database = request.app.state.db
    store: LectureStore = request.app.state.lecture_store
    return db, store


def _user_group_ids(db: Database, user: AuthUser) -> list[str]:
    if not user.owner_id:
        return []
    try:
        groups = db.list_groups_for_user(user.owner_id, is_admin=(user.role == "admin"))
        return [str(g["id"]) for g in groups]
    except Exception:
        return []


def _broadcast(request: Request, action: str, item_id: str = "") -> None:
    try:
        request.app.state.events.publish("lecture_updated", {"action": action, "id": item_id})
    except Exception:
        pass


@router.get("/meta")
async def get_lecture_meta(request: Request, user: AuthUser = Depends(require_user)):
    _, store = _get_stores(request)
    return {
        "audience_presets": AUDIENCE_PRESETS,
        "prep_modes": PREP_MODES,
        "infographic_templates": INFOGRAPHIC_TEMPLATES,
        "palettes": [
            {"id": pid, "primary": p["primary"], "soft": p["soft"]}
            for pid, p in PALETTES.items()
        ],
        "export_variants": [{"id": k, "label": v} for k, v in VARIANT_LABELS.items()],
        "custom_hymns_count": len(store.list_custom_hymns()),
    }


@router.get("/books")
async def list_lecture_books(
    request: Request,
    notebook_id: str = Query(default=DEFAULT_NOTEBOOK_ID),
    user: AuthUser = Depends(require_user),
):
    db, store = _get_stores(request)
    docs = db.list_documents(notebook_id)
    bp_map = {bp["doc_id"]: bp for bp in store.list_blueprints()}
    items: list[dict[str, Any]] = []
    for d in docs:
        bp = bp_map.get(d["id"])
        chapters = (bp or {}).get("chapters") or []
        analyzed_ch = sum(1 for c in chapters if c.get("analyzed"))
        items.append(
            {
                "doc_id": d["id"],
                "title": d["title"],
                "category": d.get("category", "일반 자료"),
                "page_count": int(d.get("page_count") or 0),
                "file_type": d.get("file_type", ""),
                "has_blueprint": bp is not None,
                "blueprint_status": (bp or {}).get("status", "not_started"),
                "chapter_count": len(chapters),
                "analyzed_chapters": analyzed_ch,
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
    if bp is None:
        try:
            struct = extract_book_structure_offline(db, doc_id)
            bp = store.upsert_blueprint(struct)
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e))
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
            title=req.title,
            total_weeks=req.total_weeks,
            audience_preset=req.audience_preset,
            duration_minutes=req.duration_minutes,
            group_id=req.group_id,
            is_shared=req.is_shared,
            owner_id=user.owner_id,
            owner_label=user.label or "교역자",
            use_ai=req.use_ai,
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    _broadcast(request, "course_created", course["id"])
    return {"course": course}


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


# ── Lecture Plans & Lecture Bank ─────────────────────────────────────────────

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
    return {"plans": plans}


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
            chapter_index=req.chapter_index,
            page_start=req.page_start,
            page_end=req.page_end,
            prep_mode=req.prep_mode,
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

    # If generated for a specific week of a series course, link plan_id back into the course curriculum
    if req.course_id:
        course = store.get_course(req.course_id)
        if course:
            curr = list(course.get("curriculum") or [])
            changed = False
            for wk in curr:
                if int(wk.get("week_no") or 0) == int(req.week_no):
                    wk["plan_id"] = plan["id"]
                    changed = True
            if changed:
                store.update_course(req.course_id, {"curriculum": curr})

    _broadcast(request, "plan_created", plan["id"])
    return {"plan": plan}


@router.get("/plans/{plan_id}")
async def get_plan_detail(plan_id: str, request: Request, user: AuthUser = Depends(require_user)):
    _, store = _get_stores(request)
    plan = store.get_plan(plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="강의안을 찾을 수 없습니다.")
    return {"plan": plan}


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
    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    updated = store.update_plan(plan_id, updates)
    _broadcast(request, "plan_updated", plan_id)
    return {"plan": updated}


@router.post("/plans/{plan_id}/clone")
async def clone_plan_from_bank(plan_id: str, request: Request, user: AuthUser = Depends(require_user)):
    _, store = _get_stores(request)
    cloned = store.clone_plan(plan_id, owner_id=user.owner_id, owner_label=user.label or "교역자")
    if not cloned:
        raise HTTPException(status_code=404, detail="복제할 강의안을 찾을 수 없습니다.")
    _broadcast(request, "plan_cloned", cloned["id"])
    return {"plan": cloned}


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


# ── Infographic Preview & 7-Format Exports ───────────────────────────────────

@router.get("/plans/{plan_id}/infographic/html")
async def get_infographic_html(
    plan_id: str,
    request: Request,
    template: str | None = None,
    palette: str = "navy",
    user: AuthUser = Depends(require_user),
):
    _, store = _get_stores(request)
    plan = store.get_plan(plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="강의안을 찾을 수 없습니다.")
    illust = str((plan.get("infographic") or {}).get("illustration_data_uri") or "")
    html_str = render_infographic_html(plan, template_id=template, palette_id=palette, illustration_data_uri=illust)
    return JSONResponse({"html": html_str})


@router.post("/plans/{plan_id}/infographic/illustrate")
async def generate_plan_illustration(plan_id: str, request: Request, user: AuthUser = Depends(require_user)):
    db, store = _get_stores(request)
    plan = store.get_plan(plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="강의안을 찾을 수 없습니다.")
    data_uri, message = await generate_optional_illustration(db, f"{plan.get('title', '')} {plan.get('subtitle', '')}")
    if data_uri:
        ig = dict(plan.get("infographic") or {})
        ig["illustration_data_uri"] = data_uri
        store.update_plan(plan_id, {"infographic": ig})
    return {"ok": bool(data_uri), "has_illustration": bool(data_uri), "message": message}


@router.get("/plans/{plan_id}/handout/html")
async def get_handout_preview_html(
    plan_id: str,
    request: Request,
    variant: str = "teacher",
    user: AuthUser = Depends(require_user),
):
    _, store = _get_stores(request)
    plan = store.get_plan(plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="강의안을 찾을 수 없습니다.")
    return JSONResponse({"html": render_lecture_handout_html(plan, variant=variant)})


@router.get("/plans/{plan_id}/export")
async def export_lecture_file(
    plan_id: str,
    request: Request,
    format: str = Query(default="docx"),  # docx | pdf | hwpx | pptx | png | infographic_pdf
    variant: str = Query(default="teacher"),
    template: str | None = None,
    palette: str = "navy",
    user: AuthUser = Depends(require_user),
):
    _, store = _get_stores(request)
    plan = store.get_plan(plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="강의안을 찾을 수 없습니다.")

    fmt = format.lower().strip()
    illust = str((plan.get("infographic") or {}).get("illustration_data_uri") or "")

    if fmt == "docx":
        path = export_lecture_docx(plan, variant=variant)
        media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    elif fmt == "pdf":
        path = export_lecture_pdf(plan, variant=variant)
        media = "application/pdf"
    elif fmt == "hwpx":
        path = export_lecture_hwpx(plan, variant=variant)
        media = "application/hwp+zip"
    elif fmt == "pptx":
        path = export_lecture_pptx(plan)
        media = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    elif fmt == "png":
        path = export_infographic_png(plan, template_id=template, palette_id=palette, illustration_data_uri=illust)
        media = "image/png"
    elif fmt == "infographic_pdf":
        path = export_infographic_pdf(plan, template_id=template, palette_id=palette, illustration_data_uri=illust)
        media = "application/pdf"
    else:
        raise HTTPException(status_code=400, detail="지원하지 않는 출력 포맷입니다.")

    encoded = quote(path.name)
    return FileResponse(
        path=str(path),
        media_type=media,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded}"},
    )


# ── Verified Hymn & Church Favorite Catalog ──────────────────────────────────

@router.get("/hymns")
async def search_hymns(
    request: Request,
    q: str = "",
    audience: str = "discipleship",
    user: AuthUser = Depends(require_user),
):
    _, store = _get_stores(request)
    custom = store.list_custom_hymns()
    if q.strip():
        recs = recommend_verified_hymns(q, audience=audience, custom_hymns=custom, top_k=12)
    else:
        recs = get_full_catalog(custom)[:60]
    return {"hymns": recs, "custom_hymns": custom, "total_catalog": len(get_full_catalog(custom))}


@router.post("/hymns/custom")
async def add_custom_hymn(
    req: CustomHymnCreateReq,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    _, store = _get_stores(request)
    item = store.add_custom_hymn({**req.model_dump(), "created_by": user.label or "교역자"})
    _broadcast(request, "hymn_added", item["id"])
    return {"hymn": item}


@router.delete("/hymns/custom/{hymn_id}")
async def delete_custom_hymn(hymn_id: str, request: Request, user: AuthUser = Depends(require_user)):
    _, store = _get_stores(request)
    ok = store.delete_custom_hymn(hymn_id)
    if not ok:
        raise HTTPException(status_code=404, detail="찬양 항목을 찾을 수 없습니다.")
    _broadcast(request, "hymn_deleted", hymn_id)
    return {"ok": True}
