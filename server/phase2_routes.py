from __future__ import annotations

from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from core.church_profile import load_church_profile, reset_church_profile, save_church_profile
from core.config import DEFAULT_NOTEBOOK_ID
from core.database import Database
from core.meeting_os import (
    MEETING_TYPES,
    MeetingStore,
    check_meeting_quorum_and_rules,
    compare_documents_diff,
    export_meeting_docx,
    publish_meeting_to_qa,
)
from core.ocr_cleaner import clean_document_ocr_in_db
from server.auth import AuthUser, require_admin, require_user

router = APIRouter(tags=["phase2-admin-os"])


class ChurchProfileUpdateReq(BaseModel):
    church_name: str | None = None
    app_title: str | None = None
    denomination: str | None = None
    short_mark: str | None = None
    primary_color: str | None = None
    tagline: str | None = None
    hierarchy: list[dict[str, Any]] | None = None
    departments: list[str] | None = None
    approval_slots: list[str] | None = None
    discipleship_tracks: list[str] | None = None
    sync_default_notebook: bool = True


class MeetingCreateReq(BaseModel):
    meeting_type: str = Field(default="당회")
    title: str = Field(..., min_length=1, max_length=160)
    meeting_date: str = Field(default="")
    location: str = Field(default="본당 / 당회실")
    chairperson: str = Field(default="당회장")
    secretary: str = Field(default="서기")
    total_members: int = Field(default=0, ge=0, le=50000)
    present_members: int = Field(default=0, ge=0, le=50000)
    proxy_members: int = Field(default=0, ge=0, le=50000)
    resolution_kind: str = Field(default="general")  # general | officer_election | bylaw_amendment
    agenda: list[dict[str, Any]] = Field(default_factory=list)
    notes: str = Field(default="", max_length=8000)


class MeetingUpdateReq(BaseModel):
    meeting_type: str | None = None
    title: str | None = None
    meeting_date: str | None = None
    location: str | None = None
    chairperson: str | None = None
    secretary: str | None = None
    total_members: int | None = None
    present_members: int | None = None
    proxy_members: int | None = None
    resolution_kind: str | None = None
    agenda: list[dict[str, Any]] | None = None
    notes: str | None = None


class QuorumAuditReq(BaseModel):
    meeting_type: str = Field(default="당회")
    total_members: int = Field(default=0, ge=0)
    present_members: int = Field(default=0, ge=0)
    proxy_members: int = Field(default=0, ge=0)
    resolution_kind: str = Field(default="general")
    notebook_id: str = DEFAULT_NOTEBOOK_ID


# ── 1. Church Profile (Whitelabel / Multi-Church Distribution) ───────────────

@router.get("/api/profile")
def get_church_profile(request: Request):
    """Publicly readable church branding & metadata for login screen, toolbar, and exports."""
    db: Database = request.app.state.db
    return {"profile": load_church_profile(db)}


@router.put("/api/profile")
def update_church_profile(
    req: ChurchProfileUpdateReq,
    request: Request,
    admin: AuthUser = Depends(require_admin),
):
    db: Database = request.app.state.db
    payload = {k: v for k, v in req.model_dump().items() if k != "sync_default_notebook" and v is not None}
    saved = save_church_profile(db, payload, sync_default_notebook=req.sync_default_notebook)
    try:
        request.app.state.events.publish("profile_updated", church_name=saved["church_name"])
    except Exception:
        pass
    return {"ok": True, "profile": saved}


@router.post("/api/profile/reset")
def reset_profile_to_default(request: Request, admin: AuthUser = Depends(require_admin)):
    db: Database = request.app.state.db
    saved = reset_church_profile(db)
    return {"ok": True, "profile": saved}


@router.get("/api/profile/export")
def export_profile_json(request: Request, admin: AuthUser = Depends(require_admin)):
    db: Database = request.app.state.db
    prof = load_church_profile(db)
    encoded = quote(f"{prof['church_name']}_프로필.json")
    return JSONResponse(
        content=prof,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded}"},
    )


# ── 2. Scanned PDF OCR Auto-Cleaner Pipeline ─────────────────────────────────

@router.post("/api/admin/ocr-clean/{doc_id}")
def run_ocr_clean_for_doc(doc_id: str, request: Request, admin: AuthUser = Depends(require_admin)):
    db: Database = request.app.state.db
    try:
        report = clean_document_ocr_in_db(db, doc_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    doc = db.get_document(doc_id)
    if doc:
        request.app.state.answer_cache.clear()
        if hasattr(request.app.state, "offline_bundle_cache"):
            request.app.state.offline_bundle_cache.pop(doc.get("notebook_id"), None)
    return {"ok": True, "report": report}


@router.post("/api/admin/ocr-clean-all")
def run_ocr_clean_all(
    request: Request,
    notebook_id: str = Query(default=DEFAULT_NOTEBOOK_ID),
    admin: AuthUser = Depends(require_admin),
):
    db: Database = request.app.state.db
    docs = db.list_documents(notebook_id)
    reports = []
    total_fixes = 0
    for d in docs:
        rep = clean_document_ocr_in_db(db, d["id"])
        reports.append(rep)
        total_fixes += int(rep["total_fixes"])
    if total_fixes > 0:
        request.app.state.answer_cache.clear()
        if hasattr(request.app.state, "offline_bundle_cache"):
            request.app.state.offline_bundle_cache.pop(notebook_id, None)
    return {"ok": True, "total_fixes": total_fixes, "reports": reports}


# ── 3. Admin OS: Meetings, Quorum Audit, Q&A Resolution Publishing, Law Diff ─

@router.get("/api/admin-os/meetings")
def list_meetings(request: Request, user: AuthUser = Depends(require_user)):
    store: MeetingStore = request.app.state.meeting_store
    return {"meeting_types": MEETING_TYPES, "meetings": store.list_meetings()}


@router.post("/api/admin-os/quorum-audit")
def audit_quorum(req: QuorumAuditReq, request: Request, user: AuthUser = Depends(require_user)):
    db: Database = request.app.state.db
    return {
        "audit": check_meeting_quorum_and_rules(
            db,
            req.meeting_type,
            req.total_members,
            req.present_members,
            req.proxy_members,
            req.resolution_kind,
            req.notebook_id,
        )
    }


@router.post("/api/admin-os/meetings")
def create_meeting(req: MeetingCreateReq, request: Request, user: AuthUser = Depends(require_user)):
    db: Database = request.app.state.db
    store: MeetingStore = request.app.state.meeting_store
    m = store.create_meeting(
        db,
        {**req.model_dump(), "owner_id": user.owner_id, "owner_label": user.label or "행정실"},
    )
    return {"meeting": m}


@router.patch("/api/admin-os/meetings/{meeting_id}")
def update_meeting(
    meeting_id: str,
    req: MeetingUpdateReq,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    db: Database = request.app.state.db
    store: MeetingStore = request.app.state.meeting_store
    existing = store.get_meeting(meeting_id)
    if not existing:
        raise HTTPException(status_code=404, detail="회의록을 찾을 수 없습니다.")
    if user.role != "admin" and existing.get("owner_id") and existing.get("owner_id") != user.owner_id:
        raise HTTPException(status_code=403, detail="본인이 작성한 회의록 또는 관리자만 수정할 수 있습니다.")
    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    updated = store.update_meeting(db, meeting_id, updates)
    if not updated:
        raise HTTPException(status_code=404, detail="회의록을 찾을 수 없습니다.")
    return {"meeting": updated}


@router.delete("/api/admin-os/meetings/{meeting_id}")
def delete_meeting(meeting_id: str, request: Request, user: AuthUser = Depends(require_user)):
    store: MeetingStore = request.app.state.meeting_store
    existing = store.get_meeting(meeting_id)
    if not existing:
        raise HTTPException(status_code=404, detail="회의록을 찾을 수 없습니다.")
    if user.role != "admin" and existing.get("owner_id") and existing.get("owner_id") != user.owner_id:
        raise HTTPException(status_code=403, detail="본인이 작성한 회의록 또는 관리자만 삭제할 수 있습니다.")
    store.delete_meeting(meeting_id)
    return {"ok": True}


@router.get("/api/admin-os/meetings/{meeting_id}/export-docx")
def export_meeting_word(meeting_id: str, request: Request, user: AuthUser = Depends(require_user)):
    db: Database = request.app.state.db
    store: MeetingStore = request.app.state.meeting_store
    m = store.get_meeting(meeting_id)
    if not m:
        raise HTTPException(status_code=404, detail="회의록을 찾을 수 없습니다.")
    path = export_meeting_docx(db, m)
    encoded = quote(path.name)
    return FileResponse(
        path=str(path),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded}"},
    )


@router.post("/api/admin-os/meetings/{meeting_id}/publish-qa")
def publish_meeting_resolutions(
    meeting_id: str,
    request: Request,
    notebook_id: str = Query(default=DEFAULT_NOTEBOOK_ID),
    admin: AuthUser = Depends(require_admin),
):
    db: Database = request.app.state.db
    store: MeetingStore = request.app.state.meeting_store
    try:
        res = publish_meeting_to_qa(db, store, meeting_id, notebook_id=notebook_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    request.app.state.answer_cache.clear()
    if hasattr(request.app.state, "offline_bundle_cache"):
        request.app.state.offline_bundle_cache.pop(notebook_id, None)
    return {"ok": True, **res}


@router.get("/api/admin-os/diff")
def compare_regulation_documents(
    request: Request,
    old_doc_id: str = Query(..., min_length=1),
    new_doc_id: str = Query(..., min_length=1),
    user: AuthUser = Depends(require_user),
):
    db: Database = request.app.state.db
    try:
        diff = compare_documents_diff(db, old_doc_id, new_doc_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {"diff": diff}
