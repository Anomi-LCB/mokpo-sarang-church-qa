from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import mimetypes
import re
import shutil
import tempfile
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from core.blast_radius import analyze_blast_radius
from core.church_profile import load_church_profile
from core.config import DEFAULT_NOTEBOOK_ID
from core.database import Database, append_sync_log, bump_corpus_seq
from core.governance_seal import seal_publication, verify_publication_seal
from core.ingest import ingest_file, replace_document_file
from core.lecture_store import LectureStore
from core.meeting_os import MeetingStore
from core.quality_rubric import evaluate_deliverable_quality
from core.retriever import clear_retrieval_cache
from core.std_config import load_std_config, reset_std_config, save_std_config
from core.std_engine import (
    IMAGE_EXTENSIONS,
    MAX_STD_BULK_FILES,
    MAX_STD_BULK_TOTAL_BYTES,
    MAX_STD_FILE_BYTES,
    MIN_STD_DISK_HEADROOM_BYTES,
    STD_ALLOWED_EXTENSIONS,
    STD_LEAF_EXTENSIONS,
    analyze_submission_and_cross_routes,
    check_std_disk_headroom,
    execute_cross_action_sync,
    expand_zip_archive,
    extract_submission_file,
    generate_voting_proposals_for_board,
    is_ignored_bulk_filename,
    is_std_file_limit_reached,
    rematch_deferred_memories_for_board,
    sha256_file_stream,
)
from core.std_publisher import (
    _build_offline_manuscript,
    _render_publication_html,
    build_manuscript_diff_report,
    generate_committee_draft_stream,
    register_publication_forms_to_vault,
    render_manuscript_preview_html,
    run_v4_law_conflict_audit,
    stream_committee_compile,
    typeset_manuscript_to_publication,
    validate_normative_hierarchy,
)
from core.std_store import (
    DuplicateDeviceVoteError,
    StandardizationStore,
    get_std_dir,
    get_std_uploads_dir,
)
from server.auth import AuthUser, get_client_ip, require_admin, require_user
from server.backup import create_backup

router = APIRouter(prefix="/api/std", tags=["standardization"])


class BoardCreateReq(BaseModel):
    title: str = Field(..., min_length=2, max_length=120)
    category: str = Field(default="일반 행정", max_length=60)
    work_type: str = Field(default="규정·서식 표준화", max_length=60)
    description: str = Field(default="", max_length=2000)
    guidelines: str = Field(default="", max_length=3000)
    deadline: str = Field(default="", max_length=40)
    vote_visibility: str = Field(default="named")  # named | anonymous
    submission_anonymous: bool = False
    allow_vote_change: bool = True
    auto_route_enabled: bool = False
    group_id: str = Field(default="", max_length=48)
    quorum_target: int = Field(default=0, ge=0, le=500)


class BoardUpdateReq(BaseModel):
    title: str | None = None
    category: str | None = None
    work_type: str | None = None
    description: str | None = None
    guidelines: str | None = None
    status: str | None = None  # collecting | voting | published
    deadline: str | None = None
    vote_visibility: str | None = None
    submission_anonymous: bool | None = None
    allow_vote_change: bool | None = None
    auto_route_enabled: bool | None = None
    group_id: str | None = None
    quorum_target: int | None = None


class SubmissionUpdateReq(BaseModel):
    title: str | None = Field(default=None, max_length=160)
    notes: str | None = Field(default=None, max_length=5000)
    ai_cluster_key: str | None = Field(default=None, max_length=80)
    reanalyze: bool = False
    use_ai: bool = True


class BulkDeleteSubsReq(BaseModel):
    submission_ids: list[str] = Field(default_factory=list, max_length=500)


class BulkAnalyzeSubsReq(BaseModel):
    submission_ids: list[str] | None = None
    use_ai: bool = True


def _sync_job_checkpoint(store: StandardizationStore | None, job_state: dict[str, Any]) -> None:
    if store is None:
        return
    try:
        store.upsert_job_checkpoint(
            str(job_state.get("id") or ""),
            board_id=str(job_state.get("board_id") or ""),
            job_type=str(job_state.get("kind") or "std_bulk"),
            status=str(job_state.get("status") or "running"),
            stage=str(job_state.get("stage") or ""),
            progress_done=int(job_state.get("processed") or 0),
            progress_total=int(job_state.get("total") or 0),
            error_count=int(job_state.get("failed") or 0),
            message=str(job_state.get("message") or ""),
            meta={
                "error": str(job_state.get("error") or ""),
                "succeeded": int(job_state.get("succeeded") or 0),
                "skipped_duplicates": int(job_state.get("skipped_duplicates") or 0),
            },
        )
    except Exception:
        pass


def _put_app_job(request: Request, job_id: str, job_state: dict[str, Any]) -> None:
    jobs = request.app.state.jobs
    jobs[job_id] = job_state
    while len(jobs) > 100:
        jobs.popitem(last=False)
    _sync_job_checkpoint(getattr(request.app.state, "std_store", None), job_state)


@router.get("/jobs")
def list_std_jobs_route(
    request: Request,
    board_id: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    store: StandardizationStore = request.app.state.std_store
    persisted = store.list_recent_jobs(board_id=board_id, limit=limit)
    live_map: dict[str, dict[str, Any]] = dict(getattr(request.app.state, "jobs", {}) or {})
    merged: list[dict[str, Any]] = []
    seen: set[str] = set()
    for p in persisted:
        jid = str(p.get("id") or "")
        seen.add(jid)
        live = live_map.get(jid)
        if live:
            merged.append({**p, **live, "persisted": True})
        else:
            merged.append(p)
    for jid, live in live_map.items():
        if jid in seen:
            continue
        if board_id and str(live.get("board_id") or "") != board_id:
            continue
        if str(live.get("kind") or "").startswith("std_"):
            merged.append(live)
    return {"jobs": merged[:limit]}


class CrossMemoryActionReq(BaseModel):
    action: str = Field(..., pattern="^(move|copy|merge|dismiss|revert)$")
    target_board_id: str = ""
    merged_title: str = ""


class BatchSubmissionActionReq(BaseModel):
    action: str = Field(..., pattern="^(move|copy|merge)$")
    submission_ids: list[str] = Field(..., min_length=1)
    target_board_id: str = Field(..., min_length=1)
    merged_title: str = ""


class ProposalCreateReq(BaseModel):
    cluster_title: str = Field(..., min_length=2, max_length=140)
    category_tag: str = Field(default="공통 규격", max_length=60)
    summary: str = Field(default="", max_length=1200)
    options: list[dict[str, Any]] = Field(..., min_length=1)


class ProposalOptionUpdateReq(BaseModel):
    label: str | None = Field(default=None, max_length=30)
    title: str | None = Field(default=None, max_length=160)
    content_md: str | None = Field(default=None, max_length=12000)


class VoteCastReq(BaseModel):
    model_config = ConfigDict(extra="ignore")
    option_id: str = Field(..., min_length=1)
    comment: str = Field(default="", max_length=500)


class ProposalUpdateReq(BaseModel):
    status: str | None = None  # open | closed | adopted
    winning_option_id: str | None = None


class CommentCreateReq(BaseModel):
    content: str = Field(..., min_length=2, max_length=2000)
    proposal_id: str = ""
    submission_id: str = ""
    kind: str = Field(default="improvement")  # improvement | question | decision


class CompileReq(BaseModel):
    version_label: str = Field(default="", max_length=30)
    custom_directives: str = Field(default="", max_length=2000)
    approval_preset_id: str = Field(default="", max_length=40)
    custom_approval_slots: list[str] | None = None
    include_images: bool = True
    override_quorum: bool = False
    override_reason: str = Field(default="", max_length=400)


class FinalizeManuscriptReq(BaseModel):
    version_label: str = Field(default="", max_length=30)
    manuscript: dict[str, Any]
    law_audit: list[dict[str, Any]] = Field(default_factory=list)
    vote_summary: list[dict[str, Any]] = Field(default_factory=list)
    approval_preset_id: str = Field(default="", max_length=40)
    custom_approval_slots: list[str] | None = None
    ai_engine: str = Field(default="edited-manuscript", max_length=60)
    include_images: bool = True
    override_quorum: bool = False
    override_reason: str = Field(default="", max_length=400)


class BlastRadiusReq(BaseModel):
    doc_id: str = Field(default="", max_length=80)
    board_id: str = Field(default="", max_length=80)
    edited_clauses: list[dict[str, Any]] | None = None
    create_drift_flags: bool = False


class SealPublicationReq(BaseModel):
    meeting_id: str = Field(default="", max_length=80)


class ForkPublicationReq(BaseModel):
    target_board_id: str = Field(default="", max_length=80)
    version_label: str = Field(default="", max_length=30)


class StdConfigUpdateReq(BaseModel):
    categories: list[dict[str, Any]] | None = None
    work_types: list[str] | None = None
    approval_presets: list[dict[str, Any]] | None = None
    pdf_template: dict[str, Any] | None = None


class PublishToQaReq(BaseModel):
    notebook_id: str = DEFAULT_NOTEBOOK_ID
    replace_doc_id: str = ""  # empty = register as new official doc; non-empty = revise existing doc
    title: str = ""
    category: str = ""
    priority: int = 85


class RegisterFormsReq(BaseModel):
    notebook_id: str = DEFAULT_NOTEBOOK_ID


def _get_store(request: Request) -> StandardizationStore:
    store: StandardizationStore | None = getattr(request.app.state, "std_store", None)
    if store is None:
        db: Database = request.app.state.db
        store = StandardizationStore(db_path=db.db_path)
        request.app.state.std_store = store
    return store


def _get_lecture_store(request: Request) -> LectureStore:
    store: LectureStore | None = getattr(request.app.state, "lecture_store", None)
    if store is None:
        db: Database = request.app.state.db
        store = LectureStore(db_path=db.db_path)
        request.app.state.lecture_store = store
    return store


def _get_meeting_store(request: Request) -> MeetingStore:
    store: MeetingStore | None = getattr(request.app.state, "meeting_store", None)
    if store is None:
        db: Database = request.app.state.db
        store = MeetingStore(db_path=db.db_path)
        request.app.state.meeting_store = store
    return store


def _enforce_compilation_quorum_and_tie_gate(
    *,
    store: StandardizationStore,
    db: Database,
    board: dict[str, Any],
    user: AuthUser,
    request: Request,
    override_quorum: bool = False,
    override_reason: str = "",
) -> None:
    """Hard-block compilation (409) on unmet quorum_target or tied proposal votes."""
    quorum_target = int(board.get("quorum_target") or 0)
    if quorum_target > 0:
        unique_voters = store.count_unique_board_voters(board["id"])
        if unique_voters < quorum_target:
            if override_quorum:
                if user.role != "admin":
                    raise HTTPException(
                        status_code=403,
                        detail="정족수 미달 예외 편찬 승인은 관리자만 실행할 수 있습니다.",
                    )
                db.log_audit(
                    "std_quorum_override",
                    user.role,
                    user.label,
                    get_client_ip(request),
                    f"정족수 예외 편찬: {board['title']} ({unique_voters}/{quorum_target}명) 사유={override_reason or '관리자 승인'}",
                )
            else:
                msg = f"의결 정족수 미달로 편찬을 진행할 수 없습니다 (현재 고유 투표자 {unique_voters}명 / 필요 정족수 {quorum_target}명)."
                gate_meta = base64.b64encode(
                    json.dumps(
                        {
                            "code": "QUORUM_UNMET",
                            "message": msg,
                            "current_voters": unique_voters,
                            "quorum_target": quorum_target,
                        },
                        ensure_ascii=False,
                    ).encode("utf-8")
                ).decode("ascii")
                raise HTTPException(
                    status_code=409,
                    detail=msg,
                    headers={"X-Lexia-Gate-Detail": gate_meta},
                )

    proposals = store.list_proposals(board["id"])
    for prop in proposals:
        if prop.get("winning_option_id"):
            continue
        opts = prop.get("options") or []
        counts = [int(o.get("vote_count") or 0) for o in opts]
        max_v = max(counts, default=0)
        if max_v > 0 and sum(1 for c in counts if c == max_v) > 1:
            msg = f"투표 동률 발생: 안건 '{prop['cluster_title']}'에서 복수 후보안이 {max_v}표로 동률입니다. 재투표하거나 채택안을 확정한 뒤 편찬하세요."
            gate_meta = base64.b64encode(
                json.dumps(
                    {
                        "code": "VOTE_TIE",
                        "message": msg,
                        "proposal_id": prop.get("id", ""),
                        "cluster_title": prop.get("cluster_title", ""),
                        "tied_votes": max_v,
                    },
                    ensure_ascii=False,
                ).encode("utf-8")
            ).decode("ascii")
            raise HTTPException(
                status_code=409,
                detail=msg,
                headers={"X-Lexia-Gate-Detail": gate_meta},
            )


def _can_manage_board(board: dict[str, Any], db: Database, user: AuthUser) -> bool:
    """Admin can manage all boards; a Group Leader can manage standardization boards belonging to their own group."""
    if user.role == "admin":
        return True
    gid = (board.get("group_id") or "").strip()
    if gid and db.get_group_member_role(gid, user.owner_id) == "leader":
        return True
    return False


def _assert_board_access(board: dict[str, Any], db: Database, user: AuthUser) -> None:
    gid = (board.get("group_id") or "").strip()
    if not gid or user.role == "admin":
        return
    if not db.is_group_member(gid, user.owner_id):
        raise HTTPException(status_code=403, detail="이 표준화 과제는 초대된 그룹 멤버만 접근할 수 있습니다.")


def _assert_board_manage(board: dict[str, Any], db: Database, user: AuthUser) -> None:
    if not _can_manage_board(board, db, user):
        raise HTTPException(
            status_code=403,
            detail="관리자 또는 해당 그룹의 그룹장만 이 표준화 과제를 관리할 수 있습니다.",
        )


def _emit_std(request: Request, board_id: str, group_id: str = "", actor_label: str = "") -> None:
    bus = getattr(request.app.state, "events", None)
    if bus is not None:
        bus.publish("std_updated", board_id=board_id, group_id=group_id, actor_label=actor_label)


def _invalidate_qa_cache_and_notify(request: Request, notebook_id: str, actor_label: str = "") -> None:
    cache = getattr(request.app.state, "answer_cache", None)
    if cache is not None:
        try:
            cache.clear()
        except Exception:
            pass
    bus = getattr(request.app.state, "events", None)
    if bus is not None:
        bus.publish("doc_library_updated", notebook_id=notebook_id, actor_label=actor_label)


def _is_deadline_expired(deadline: str) -> bool:
    d_str = (deadline or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d_str):
        return False
    return d_str < date.today().isoformat()


# ---- Church Taxonomy, Approval Lines & PDF Cover Template Config ----
@router.get("/config")
def get_std_config_route(request: Request, _: AuthUser = Depends(require_user)) -> dict[str, Any]:
    return load_std_config(request.app.state.db)


@router.put("/config")
def save_std_config_route(
    body: StdConfigUpdateReq,
    request: Request,
    user: AuthUser = Depends(require_admin),
) -> dict[str, Any]:
    db: Database = request.app.state.db
    current = load_std_config(db)
    merged = {
        "categories": body.categories if body.categories is not None else current["categories"],
        "work_types": body.work_types if body.work_types is not None else current["work_types"],
        "approval_presets": body.approval_presets if body.approval_presets is not None else current["approval_presets"],
        "pdf_template": body.pdf_template if body.pdf_template is not None else current["pdf_template"],
    }
    saved = save_std_config(db, merged)
    db.log_audit(
        "std_config_updated",
        user.role,
        user.label,
        get_client_ip(request),
        f"분류 {len(saved['categories'])}개 · 결재선 {len(saved['approval_presets'])}개 수정",
    )
    return saved


@router.post("/config/reset")
def reset_std_config_route(
    request: Request,
    user: AuthUser = Depends(require_admin),
) -> dict[str, Any]:
    db: Database = request.app.state.db
    cfg = reset_std_config(db)
    db.log_audit("std_config_reset", user.role, user.label, get_client_ip(request), "2025 시행세칙 기본 규격 복원")
    return cfg


# ---- Boards ----
@router.get("/boards")
def list_boards(request: Request, user: AuthUser = Depends(require_user)) -> list[dict[str, Any]]:
    db: Database = request.app.state.db
    allowed_gids = db.get_user_group_ids(user.owner_id)
    boards = _get_store(request).list_boards(allowed_group_ids=allowed_gids, is_admin=(user.role == "admin"))
    for b in boards:
        b["can_manage"] = _can_manage_board(b, db, user)
    return boards


@router.post("/boards")
def create_board(
    body: BoardCreateReq,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    store = _get_store(request)
    db: Database = request.app.state.db
    gid = (body.group_id or "").strip()
    if user.role != "admin":
        if not gid or db.get_group_member_role(gid, user.owner_id) != "leader":
            raise HTTPException(status_code=403, detail="관리자 또는 해당 그룹장만 표준화 모집 게시글을 개설할 수 있습니다.")
    if gid and not db.get_group(gid):
        raise HTTPException(status_code=404, detail="선택한 그룹을 찾을 수 없습니다.")

    board = store.create_board(
        title=body.title,
        category=body.category,
        work_type=body.work_type,
        description=body.description,
        guidelines=body.guidelines,
        deadline=body.deadline,
        vote_visibility=body.vote_visibility,
        submission_anonymous=body.submission_anonymous,
        allow_vote_change=body.allow_vote_change,
        auto_route_enabled=body.auto_route_enabled,
        group_id=gid,
        quorum_target=body.quorum_target,
        created_by=user.label,
    )
    board["can_manage"] = _can_manage_board(board, db, user)
    # Immediately wake up same-scope deferred cross-board memories using active church taxonomy!
    matched_memories = rematch_deferred_memories_for_board(store, board, db=db)
    db.log_audit("std_board_created", user.role, user.label, get_client_ip(request), f"표준화 게시글: {board['title']}")
    _emit_std(request, board["id"], group_id=gid, actor_label=user.label)
    return {**board, "matched_memories": matched_memories}


@router.get("/boards/{board_id}")
def get_board_detail(
    board_id: str,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    store = _get_store(request)
    db: Database = request.app.state.db
    board = store.get_board(board_id)
    if not board:
        raise HTTPException(status_code=404, detail="모집 게시글을 찾을 수 없습니다.")
    _assert_board_access(board, db, user)
    can_manage = _can_manage_board(board, db, user)
    board["can_manage"] = can_manage
    mask_sub = bool(board.get("submission_anonymous")) and not can_manage
    anon_votes = board.get("vote_visibility") == "anonymous"

    allowed_gids = db.get_user_group_ids(user.owner_id)
    visible_ids = (
        None
        if user.role == "admin"
        else {b["id"] for b in store.list_boards(allowed_group_ids=allowed_gids, is_admin=False)}
    )
    subs_lean = store.list_submissions(board_id, mask_anonymous=mask_sub, lean=True)
    seen_hashes: set[str] = set()
    dup_count = 0
    for s in subs_lean:
        fh = str(s.get("file_hash") or "").strip()
        if fh:
            if fh in seen_hashes:
                dup_count += 1
            else:
                seen_hashes.add(fh)
    return {
        "board": board,
        "can_manage": can_manage,
        "submissions": subs_lean,
        "duplicate_count": dup_count,
        "proposals": store.list_proposals(
            board_id,
            viewer_voter_id=user.owner_id or user.label,
            anonymous_votes=anon_votes,
        ),
        "comments": store.list_comments(board_id, mask_anonymous=mask_sub),
        "memories": store.list_cross_memories(board_id=board_id, visible_board_ids=visible_ids),
        "publications": store.list_publications(board_id),
    }


@router.patch("/boards/{board_id}")
def update_board(
    board_id: str,
    body: BoardUpdateReq,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    store = _get_store(request)
    db: Database = request.app.state.db
    board = store.get_board(board_id)
    if not board:
        raise HTTPException(status_code=404, detail="모집 게시글을 찾을 수 없습니다.")
    _assert_board_manage(board, db, user)
    payload = body.model_dump(exclude_none=True)
    # Non-admin group leaders cannot transfer a group board into public or another group
    if user.role != "admin":
        payload.pop("group_id", None)
    updated = store.update_board(board_id, **payload)
    if not updated:
        raise HTTPException(status_code=404, detail="모집 게시글을 찾을 수 없습니다.")
    updated["can_manage"] = _can_manage_board(updated, db, user)
    db.log_audit("std_board_updated", user.role, user.label, get_client_ip(request), f"수정: {updated['title']} ({board_id})")
    _emit_std(request, board_id, group_id=updated.get("group_id", ""), actor_label=user.label)
    return updated


@router.delete("/boards/{board_id}")
def delete_board(
    board_id: str,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, bool]:
    store = _get_store(request)
    db: Database = request.app.state.db
    board = store.get_board(board_id)
    if not board:
        raise HTTPException(status_code=404, detail="모집 게시글을 찾을 수 없습니다.")
    _assert_board_manage(board, db, user)
    gid = board.get("group_id", "")
    ok = store.delete_board(board_id)
    if not ok:
        raise HTTPException(status_code=404, detail="모집 게시글을 찾을 수 없습니다.")
    db.log_audit("std_board_deleted", user.role, user.label, get_client_ip(request), f"삭제: {board['title']} ({board_id})")
    _emit_std(request, board_id, group_id=gid, actor_label=user.label)
    return {"ok": True}


# ---- Submissions (Files [PDF/Office/PPTX/Images] + Pastor Field Notes) ----
@router.post("/boards/{board_id}/submissions")
async def create_submission(
    board_id: str,
    request: Request,
    title: str = Form(""),
    notes: str = Form(""),
    file: UploadFile | None = File(None),
    use_ai: bool = Form(True),
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    store = _get_store(request)
    db: Database = request.app.state.db
    board = store.get_board(board_id)
    if not board:
        raise HTTPException(status_code=404, detail="모집 게시글을 찾을 수 없습니다.")
    _assert_board_access(board, db, user)

    file_name = ""
    file_type = ""
    stored_path = ""
    extracted_text = ""
    file_hash = ""
    file_size = 0
    file_meta: dict[str, Any] = {}
    duplicate_of: dict[str, Any] | None = None

    if file is not None and file.filename:
        orig_name = Path(file.filename).name
        ext = Path(orig_name).suffix.lower()
        if ext == ".zip":
            raise HTTPException(
                status_code=400,
                detail="ZIP 압축 파일은 대량 업로드(/submissions/bulk)로 제출해 주세요.",
            )
        if ext not in STD_LEAF_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail=f"지원하지 않는 파일 형식입니다({orig_name}). 지원 형식: PDF, Word, HWPX, Excel, PPTX, 이미지(PNG·JPG·WEBP 등), TXT, MD, ZIP",
            )
        safe_name = re.sub(r'[\\/:*?"<>|]+', "_", orig_name)
        uploads_dir = get_std_uploads_dir(board_id)
        ok_disk, free_b = check_std_disk_headroom(uploads_dir)
        if not ok_disk:
            raise HTTPException(
                status_code=507,
                detail=f"디스크 여유 공간이 안전 한도(5GB) 미만입니다. (현재 약 {free_b / (1024**3):.1f}GB)",
            )
        dest = uploads_dir / f"{uuid.uuid4().hex[:8]}_{safe_name}"

        hasher = hashlib.sha256()
        total_bytes = 0
        max_file_mb = MAX_STD_FILE_BYTES // (1024 * 1024)
        try:
            with dest.open("wb") as out_f:
                while True:
                    chunk = await file.read(1024 * 256)
                    if not chunk:
                        break
                    total_bytes += len(chunk)
                    if total_bytes > MAX_STD_FILE_BYTES:
                        out_f.close()
                        dest.unlink(missing_ok=True)
                        raise HTTPException(
                            status_code=413,
                            detail=f"파일 크기가 최대 허용 용량({max_file_mb}MB)을 초과했습니다: {orig_name}",
                        )
                    hasher.update(chunk)
                    out_f.write(chunk)
        except HTTPException:
            raise
        except Exception as exc:
            dest.unlink(missing_ok=True)
            raise HTTPException(status_code=500, detail=f"파일 저장 실패: {exc}")

        file_hash = hasher.hexdigest()
        file_size = total_bytes
        dup = store.find_duplicate_submission(board_id, file_hash)
        if dup:
            duplicate_of = {"id": dup["id"], "title": dup["title"], "file_name": dup["file_name"]}

        file_name = orig_name
        file_type = ext.lstrip(".")
        stored_path = str(dest)
        try:
            extracted_text, file_meta = await asyncio.to_thread(extract_submission_file, dest)
        except Exception as exc:
            dest.unlink(missing_ok=True)
            raise HTTPException(
                status_code=400,
                detail=f"첨부 파일을 해석할 수 없습니다({orig_name}): {exc}",
            )

        # Auto-compact heavy uploaded images to crisp WebP when enabled
        if ext in IMAGE_EXTENSIONS:
            try:
                from core.compact_storage import load_storage_policy, optimize_image_file_to_webp

                if load_storage_policy(db).get("compact_images_webp", True):
                    opt_path, _b, opt_after = await asyncio.to_thread(optimize_image_file_to_webp, dest)
                    if opt_path != dest or opt_after < file_size:
                        dest = opt_path
                        stored_path = str(opt_path)
                        file_type = opt_path.suffix.lstrip(".").lower()
                        file_size = opt_after
            except Exception:
                pass
        elif ext == ".pdf":
            try:
                from core.compact_storage import compact_pdf_file, load_storage_policy

                if load_storage_policy(db).get("compact_pdf_streams", True):
                    _b, opt_after = await asyncio.to_thread(compact_pdf_file, dest)
                    if opt_after > 0:
                        file_size = opt_after
            except Exception:
                pass

    final_title = title.strip() or (Path(file_name).stem if file_name else "") or notes.strip()[:40]
    if not final_title:
        raise HTTPException(status_code=400, detail="파일을 첨부하거나 제출 제목/내용을 입력해 주세요.")

    sub = store.create_submission(
        board_id=board_id,
        title=final_title,
        notes=notes,
        author_label=user.label,
        owner_id=user.owner_id,
        is_anonymous=bool(board.get("submission_anonymous")),
        file_name=file_name,
        file_type=file_type,
        stored_path=stored_path,
        extracted_text=extracted_text,
        file_hash=file_hash,
        file_size=file_size,
        meta=file_meta,
    )

    ai_analysis = await analyze_submission_and_cross_routes(
        db=db,
        store=store,
        board=board,
        submission=sub,
        use_ai=use_ai,
    )
    refreshed = store.get_submission(sub["id"]) or sub
    db.log_audit("std_submission_created", user.role, user.label, get_client_ip(request), f"제출: {refreshed['title']} ({board_id})")
    _emit_std(request, board_id, group_id=board.get("group_id", ""), actor_label=user.label)
    return {
        "ok": True,
        "submission": refreshed,
        "duplicate_of": duplicate_of,
        "analysis": ai_analysis,
    }


@router.get("/submissions/{sub_id}")
def get_submission_detail(
    sub_id: str,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    """Return full submission record including untruncated extracted_text."""
    store = _get_store(request)
    db: Database = request.app.state.db
    sub = store.get_submission(sub_id)
    if not sub:
        raise HTTPException(status_code=404, detail="제출 자료를 찾을 수 없습니다.")
    board = store.get_board(sub["board_id"])
    if board:
        _assert_board_access(board, db, user)
        can_manage = _can_manage_board(board, db, user)
        if bool(board.get("submission_anonymous")) and not can_manage and sub.get("is_anonymous"):
            sub["author_label"] = "익명 교역자"
    return sub


@router.get("/submissions/{sub_id}/markdown")
def get_submission_markdown(
    sub_id: str,
    request: Request,
    download: int = 0,
    user: AuthUser = Depends(require_user),
):
    """Export any standardization submission (notes + extracted text) as structured UTF-8 Markdown."""
    from urllib.parse import quote
    from core.pdf_markdown import _safe_md_stem, _yaml_scalar, format_page_to_markdown

    store = _get_store(request)
    db: Database = request.app.state.db
    sub = store.get_submission(sub_id)
    if not sub:
        raise HTTPException(status_code=404, detail="제출 자료를 찾을 수 없습니다.")
    board = store.get_board(sub["board_id"])
    if board:
        _assert_board_access(board, db, user)
        can_manage = _can_manage_board(board, db, user)
        if bool(board.get("submission_anonymous")) and not can_manage and sub.get("is_anonymous"):
            sub["author_label"] = "익명 교역자"

    meta = sub.get("meta") or {}
    rel_folder = str(meta.get("rel_folder") or "").strip()
    body_md, _ = format_page_to_markdown(str(sub.get("extracted_text") or ""), 1, is_ocr=bool(meta.get("ocr_applied")))
    lines = [
        "---",
        f"title: {_yaml_scalar(sub.get('title') or '')}",
        f"submission_id: {_yaml_scalar(sub.get('id') or '')}",
        f"board_id: {_yaml_scalar(sub.get('board_id') or '')}",
        f"source_file: {_yaml_scalar(sub.get('file_name') or '')}",
        f"rel_folder: {_yaml_scalar(rel_folder)}",
        f"author: {_yaml_scalar(sub.get('author_label') or '')}",
        f"cluster: {_yaml_scalar(sub.get('ai_cluster_key') or '')}",
        f"created_at: {_yaml_scalar(sub.get('created_at') or '')}",
        "---",
        "",
        f"# {sub.get('title') or '제출 자료'}",
        "",
    ]
    if sub.get("ai_summary"):
        lines.extend([f"> **AI 요약**: {sub['ai_summary']}", ""])
    if sub.get("notes"):
        lines.extend(["## 제출 메모", "", str(sub["notes"]).strip(), ""])
    lines.extend(["## 본문", "", body_md or "*(추출된 본문 없음)*", ""])
    md_text = "\n".join(lines)
    dl_name = f"{_safe_md_stem(sub.get('title') or sub_id)}.md"

    if download:
        return Response(
            content=md_text.encode("utf-8"),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(dl_name)}"},
        )
    return {
        "id": sub["id"],
        "title": sub.get("title") or "",
        "file_name": dl_name,
        "markdown": md_text,
    }


@router.post("/boards/{board_id}/submissions/bulk")
async def create_submissions_bulk(
    board_id: str,
    request: Request,
    files: list[UploadFile] = File(...),
    relative_paths_json: str = Form("[]"),
    notes: str = Form(""),
    ai_mode: str = Form("fast"),
    skip_duplicates: bool = Form(True),
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    """Bulk ingest up to 3,000 files, nested PC folders, and .zip archives in a background job."""
    store = _get_store(request)
    db: Database = request.app.state.db
    board = store.get_board(board_id)
    if not board:
        raise HTTPException(status_code=404, detail="모집 게시글을 찾을 수 없습니다.")
    _assert_board_access(board, db, user)

    if is_std_file_limit_reached(len(files)):
        raise HTTPException(
            status_code=400,
            detail=f"한 번에 최대 {MAX_STD_BULK_FILES}개 파일까지 업로드할 수 있습니다.",
        )

    try:
        rel_paths = json.loads(relative_paths_json or "[]")
        if not isinstance(rel_paths, list):
            rel_paths = []
    except json.JSONDecodeError:
        rel_paths = []

    use_ai_flag = str(ai_mode or "fast").lower().strip() == "ai"
    tmp_dir = Path(tempfile.mkdtemp(prefix="std_bulk_"))
    queued: list[tuple[Path, str, str]] = []  # (disk_path, orig_name, rel_folder)
    skipped: list[dict[str, str]] = []
    total_uploaded_bytes = 0

    try:
        for idx, uf in enumerate(files):
            raw_rel = str(rel_paths[idx]) if idx < len(rel_paths) and rel_paths[idx] else (uf.filename or f"file_{idx}")
            norm_rel = raw_rel.replace("\\", "/").strip("/")
            parts = [p.strip() for p in norm_rel.split("/") if p.strip() and p.strip() not in {".", ".."}]
            if not parts:
                continue
            if is_ignored_bulk_filename(norm_rel):
                skipped.append({"path": norm_rel, "reason": "시스템/임시 파일 자동 제외"})
                continue

            orig_name = Path(parts[-1]).name
            rel_folder = "/".join(parts[:-1])
            ext = Path(orig_name).suffix.lower()
            if ext not in STD_ALLOWED_EXTENSIONS:
                skipped.append({"path": norm_rel, "reason": f"미지원 형식({ext or '없음'})"})
                continue

            safe_name = re.sub(r'[\\/:*?"<>|]+', "_", orig_name)
            slot_dir = tmp_dir / f"u_{idx:04d}"
            slot_dir.mkdir(parents=True, exist_ok=True)
            dest = slot_dir / safe_name

            file_bytes = 0
            last_disk_check = 0
            max_file_mb = MAX_STD_FILE_BYTES // (1024 * 1024)
            limit_hit = ""
            ok_start, _ = check_std_disk_headroom(tmp_dir)
            if not ok_start:
                skipped.append({"path": norm_rel, "reason": "디스크 여유 공간 안전 한도(5GB) 도달"})
                break
            with dest.open("wb") as out_f:
                while True:
                    chunk = await uf.read(1024 * 256)
                    if not chunk:
                        break
                    file_bytes += len(chunk)
                    total_uploaded_bytes += len(chunk)
                    if ext != ".zip" and file_bytes > MAX_STD_FILE_BYTES:
                        limit_hit = f"개별 파일 용량({max_file_mb}MB) 초과"
                        break
                    if MAX_STD_BULK_TOTAL_BYTES > 0 and total_uploaded_bytes > MAX_STD_BULK_TOTAL_BYTES:
                        limit_hit = f"일괄 업로드 총 용량({MAX_STD_BULK_TOTAL_BYTES // (1024 * 1024)}MB) 초과"
                        break
                    if (total_uploaded_bytes - last_disk_check) >= 16 * 1024 * 1024:
                        last_disk_check = total_uploaded_bytes
                        ok_now, _ = check_std_disk_headroom(tmp_dir)
                        if not ok_now:
                            limit_hit = "디스크 여유 공간 안전 한도(5GB) 도달"
                            break
                    out_f.write(chunk)

            if limit_hit:
                dest.unlink(missing_ok=True)
                skipped.append({"path": norm_rel, "reason": limit_hit})
                if "총 용량" in limit_hit or "여유 공간" in limit_hit:
                    break
                continue

            if ext == ".zip":
                remaining = 0 if MAX_STD_BULK_FILES <= 0 else max(0, MAX_STD_BULK_FILES - len(queued))
                if MAX_STD_BULK_FILES > 0 and remaining == 0:
                    skipped.append({"path": norm_rel, "reason": f"최대 처리 파일 수({MAX_STD_BULK_FILES}개) 초과"})
                    continue
                zip_out = tmp_dir / f"zout_{idx:04d}"
                z_items, z_skipped = await asyncio.to_thread(expand_zip_archive, dest, zip_out, remaining)
                dest.unlink(missing_ok=True)
                skipped.extend(z_skipped)
                for zp, zname, zfolder in z_items:
                    merged_folder = "/".join(x for x in (rel_folder, zfolder) if x)
                    queued.append((zp, zname, merged_folder))
            else:
                if is_std_file_limit_reached(len(queued)):
                    dest.unlink(missing_ok=True)
                    skipped.append({"path": norm_rel, "reason": f"최대 처리 파일 수({MAX_STD_BULK_FILES}개) 초과"})
                    continue
                queued.append((dest, orig_name, rel_folder))
    except Exception as exc:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise HTTPException(status_code=500, detail=f"대량 파일 수신 중 오류: {exc}")

    if not queued:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise HTTPException(
            status_code=400,
            detail=f"업로드할 수 있는 지원 파일이 없습니다. (제외/미지원 {len(skipped)}건)",
        )

    job_id = "stdjob_" + uuid.uuid4().hex[:10]
    job_state: dict[str, Any] = {
        "id": job_id,
        "kind": "std_bulk_upload",
        "board_id": board_id,
        "status": "running",
        "progress": 0,
        "processed": 0,
        "total": len(queued),
        "succeeded": 0,
        "skipped_duplicates": 0,
        "failed": 0,
        "skipped_count": len(skipped),
        "skipped_items": skipped[:50],
        "current_file": "",
        "message": f"대량 자료 {len(queued)}건 추출·분류 준비 중...",
        "error": "",
    }
    _put_app_job(request, job_id, job_state)
    store.create_job(
        job_id,
        board_id,
        kind="bulk_upload",
        total_count=len(queued),
        meta={"ai_mode": ai_mode, "skip_duplicates": skip_duplicates, "notes": notes.strip()},
    )
    job_item_ids = store.add_job_items(
        job_id,
        [
            {"file_name": orig_name, "temp_path": str(src_path), "status": "pending"}
            for src_path, orig_name, _rel in queued
        ],
    )
    queued_with_ids = [(src_path, orig_name, rel_folder, item_id) for (src_path, orig_name, rel_folder), item_id in zip(queued, job_item_ids)]

    db.log_audit(
        "std_bulk_upload",
        user.role,
        user.label,
        get_client_ip(request),
        f"표준화 대량 업로드 시작 ({len(queued)}건, 제외 {len(skipped)}건, 모드={ai_mode})",
    )

    owner_id = user.owner_id
    author_label = user.label
    board_gid = board.get("group_id", "")
    is_anon = bool(board.get("submission_anonymous"))
    uploads_dir = get_std_uploads_dir(board_id)
    staging_dir = get_std_dir() / "job_staging" / job_id
    shared_notes = notes.strip()

    async def _run_bulk_worker() -> None:
        try:
            existing_hashes = store.get_existing_file_hashes(board_id)
            created_subs: list[dict[str, Any]] = []
            loop = asyncio.get_running_loop()

            def _hash_and_extract(item: tuple[Path, str, str, int]) -> dict[str, Any]:
                src_path, orig_name, rel_folder, item_id = item
                h = hashlib.sha256()
                size = 0
                with src_path.open("rb") as rf:
                    while True:
                        buf = rf.read(1024 * 256)
                        if not buf:
                            break
                        h.update(buf)
                        size += len(buf)
                fh = h.hexdigest()
                if skip_duplicates and fh in existing_hashes:
                    return {"duplicate": True, "orig_name": orig_name, "file_hash": fh, "item_id": item_id}
                try:
                    text, meta = extract_submission_file(src_path)
                except Exception as exc:
                    return {"failed": True, "error": str(exc), "src_path": src_path, "orig_name": orig_name, "item_id": item_id}
                if rel_folder:
                    meta["rel_folder"] = rel_folder
                return {
                    "duplicate": False,
                    "failed": False,
                    "src_path": src_path,
                    "orig_name": orig_name,
                    "rel_folder": rel_folder,
                    "file_hash": fh,
                    "file_size": size,
                    "text": text,
                    "meta": meta,
                    "item_id": item_id,
                }

            sem_ai = asyncio.Semaphore(3)
            with ThreadPoolExecutor(max_workers=4) as pool:
                tasks = [loop.run_in_executor(pool, _hash_and_extract, it) for it in queued_with_ids]
                for fut in asyncio.as_completed(tasks):
                    if job_state.get("cancel_requested"):
                        break
                    try:
                        res = await fut
                    except Exception as exc:
                        job_state["failed"] += 1
                        job_state["skipped_items"].append({"path": "추출 오류", "reason": str(exc)[:120]})
                        job_state["processed"] += 1
                        job_state["progress"] = int((job_state["processed"] / max(1, job_state["total"])) * 100)
                        continue

                    if job_state.get("cancel_requested"):
                        break

                    orig_name = res["orig_name"]
                    item_id = int(res.get("item_id") or 0)
                    job_state["current_file"] = orig_name

                    if res.get("failed"):
                        job_state["failed"] += 1
                        err_msg = str(res.get("error") or "추출 실패")[:200]
                        job_state["skipped_items"].append({"path": orig_name, "reason": err_msg})
                        # Preserve failed file in persistent staging so retry-failed works after tmp_dir cleanup
                        staged_path = ""
                        try:
                            src_fail: Path = res["src_path"]
                            if src_fail.exists():
                                staging_dir.mkdir(parents=True, exist_ok=True)
                                dst_fail = staging_dir / f"{item_id}_{re.sub(r'[\\\\/:*?\"<>|]+', '_', orig_name)}"
                                shutil.copy2(str(src_fail), str(dst_fail))
                                staged_path = str(dst_fail)
                        except Exception:
                            pass
                        if item_id:
                            store.update_job_item(item_id, status="failed", error_msg=err_msg, temp_path=staged_path)
                        job_state["processed"] += 1
                        job_state["progress"] = int((job_state["processed"] / max(1, job_state["total"])) * 100)
                        continue

                    if res["duplicate"]:
                        job_state["skipped_duplicates"] += 1
                        if item_id:
                            store.update_job_item(item_id, status="duplicate", temp_path="")
                        job_state["processed"] += 1
                        job_state["progress"] = int((job_state["processed"] / max(1, job_state["total"])) * 100)
                        job_state["message"] = f"[{job_state['processed']}/{job_state['total']}] 중복 건너뜀: {orig_name}"
                        continue

                    fh = res["file_hash"]
                    if skip_duplicates and fh in existing_hashes:
                        job_state["skipped_duplicates"] += 1
                        if item_id:
                            store.update_job_item(item_id, status="duplicate", temp_path="")
                        job_state["processed"] += 1
                        job_state["progress"] = int((job_state["processed"] / max(1, job_state["total"])) * 100)
                        continue

                    src_path: Path = res["src_path"]
                    safe_name = re.sub(r'[\\/:*?"<>|]+', "_", orig_name)
                    final_dest = uploads_dir / f"{uuid.uuid4().hex[:8]}_{safe_name}"
                    try:
                        shutil.move(str(src_path), str(final_dest))
                    except Exception:
                        shutil.copy2(str(src_path), str(final_dest))

                    final_ext = final_dest.suffix.lower()
                    final_size = res["file_size"]
                    if final_ext in IMAGE_EXTENSIONS:
                        try:
                            from core.compact_storage import load_storage_policy, optimize_image_file_to_webp

                            if load_storage_policy(db).get("compact_images_webp", True):
                                opt_path, _b, opt_after = await asyncio.to_thread(optimize_image_file_to_webp, final_dest)
                                if opt_path != final_dest or opt_after < final_size:
                                    final_dest = opt_path
                                    final_ext = opt_path.suffix.lower()
                                    final_size = opt_after
                        except Exception:
                            pass
                    elif final_ext == ".pdf":
                        try:
                            from core.compact_storage import compact_pdf_file, load_storage_policy

                            if load_storage_policy(db).get("compact_pdf_streams", True):
                                _b, opt_after = await asyncio.to_thread(compact_pdf_file, final_dest)
                                if opt_after > 0:
                                    final_size = opt_after
                        except Exception:
                            pass

                    title_stem = Path(orig_name).stem[:120] or orig_name
                    sub = store.create_submission(
                        board_id=board_id,
                        title=title_stem,
                        notes=shared_notes,
                        author_label=author_label,
                        owner_id=owner_id,
                        is_anonymous=is_anon,
                        file_name=orig_name,
                        file_type=final_ext.lstrip("."),
                        stored_path=str(final_dest),
                        extracted_text=res["text"],
                        file_hash=fh,
                        file_size=final_size,
                        meta=res["meta"],
                    )
                    if item_id:
                        store.update_job_item(item_id, status="done", submission_id=sub["id"], temp_path="")
                    existing_hashes[fh] = {"id": sub["id"], "title": sub["title"], "file_name": orig_name}
                    created_subs.append(sub)
                    job_state["succeeded"] += 1

                    # Fast heuristic classification runs inline (~1ms); AI mode deferred to parallel batch below
                    if not use_ai_flag:
                        await analyze_submission_and_cross_routes(
                            db=db, store=store, board=board, submission=sub, use_ai=False
                        )

                    job_state["processed"] += 1
                    pct_scale = 70 if use_ai_flag else 100
                    job_state["progress"] = min(99, int((job_state["processed"] / max(1, job_state["total"])) * pct_scale))
                    job_state["message"] = (
                        f"[{job_state['processed']}/{job_state['total']}] 추출 완료: {orig_name} "
                        f"(성공 {job_state['succeeded']} · 중복 {job_state['skipped_duplicates']})"
                    )

            if use_ai_flag and created_subs and not job_state.get("cancel_requested"):
                from core.std_optimizer import analyze_submissions_batch_token_optimized

                def _ai_progress(done_cnt: int, total_cnt: int, msg: str) -> None:
                    job_state["progress"] = min(99, 70 + int((done_cnt / max(1, total_cnt)) * 29))
                    job_state["message"] = msg

                opt_stats = await analyze_submissions_batch_token_optimized(
                    db=db,
                    store=store,
                    board=board,
                    submissions=created_subs,
                    batch_size=12,
                    progress_cb=_ai_progress,
                )
                job_state["optimization"] = opt_stats
                saved_pct = opt_stats.get("estimated_tokens_saved_pct", 0.0)
                canon_cnt = opt_stats.get("canonical_count", len(created_subs))
                if saved_pct > 0:
                    job_state["message"] = (
                        f"대량 최적화 완료: {len(created_subs)}건 → 핵심 계열 {canon_cnt}개 압축 "
                        f"(토큰 약 {saved_pct:.0f}% 절감)"
                    )

            if job_state.get("cancel_requested"):
                job_state["status"] = "cancelled"
                job_state["current_file"] = ""
                job_state["message"] = f"대량 업로드 취소됨 (이미 저장된 {job_state['succeeded']}건은 유지됨)"
                store.update_job(
                    job_id,
                    status="cancelled",
                    done_count=job_state["succeeded"],
                    error_count=job_state["failed"],
                )
                _emit_std(request, board_id, group_id=board_gid, actor_label=author_label)
                return

            job_state["progress"] = 100
            job_state["status"] = "done"
            job_state["current_file"] = ""
            opt_suffix = ""
            opt_info = job_state.get("optimization")
            if isinstance(opt_info, dict) and opt_info.get("estimated_tokens_saved_pct", 0) > 0:
                opt_suffix = (
                    f" · 핵심 계열 {opt_info['canonical_count']}개 무손실 압축 "
                    f"(토큰 약 {opt_info['estimated_tokens_saved_pct']:.0f}% 절감)"
                )
            job_state["message"] = (
                f"대량 업로드 완료: 성공 {job_state['succeeded']}건"
                + (f", 중복 제외 {job_state['skipped_duplicates']}건" if job_state["skipped_duplicates"] else "")
                + (f", 실패 {job_state['failed']}건" if job_state["failed"] else "")
                + opt_suffix
            )
            store.update_job(
                job_id,
                status="done",
                done_count=job_state["succeeded"] + job_state["skipped_duplicates"],
                error_count=job_state["failed"],
            )
            _emit_std(request, board_id, group_id=board_gid, actor_label=author_label)
        except Exception as exc:
            job_state["status"] = "error"
            job_state["error"] = str(exc)
            job_state["message"] = f"대량 업로드 오류: {exc}"
            store.update_job(job_id, status="error", error_count=job_state.get("failed", 0) + 1)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    asyncio.create_task(_run_bulk_worker())
    return {
        "ok": True,
        "job_id": job_id,
        "queued": len(queued),
        "skipped_count": len(skipped),
        "skipped_items": skipped[:30],
    }


@router.post("/boards/{board_id}/submissions/bulk-delete")
def bulk_delete_submissions_route(
    board_id: str,
    body: BulkDeleteSubsReq,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    store = _get_store(request)
    db: Database = request.app.state.db
    board = store.get_board(board_id)
    if not board:
        raise HTTPException(status_code=404, detail="게시글을 찾을 수 없습니다.")
    can_manage = _can_manage_board(board, db, user)
    if not can_manage:
        # Non-managers can delete only their own submissions
        for sid in body.submission_ids:
            s = store.get_submission(sid)
            if s and s["board_id"] == board_id and s.get("owner_id") != user.owner_id:
                raise HTTPException(status_code=403, detail="본인 제출 자료, 그룹장 또는 관리자만 일괄 삭제할 수 있습니다.")
    deleted = store.bulk_delete_submissions(board_id, body.submission_ids)
    db.log_audit(
        "std_bulk_delete",
        user.role,
        user.label,
        get_client_ip(request),
        f"표준화 자료 일괄 삭제 ({deleted}건) — {board['title']}",
    )
    _emit_std(request, board_id, group_id=board.get("group_id", ""), actor_label=user.label)
    return {"ok": True, "deleted": deleted}


@router.post("/boards/{board_id}/submissions/bulk-analyze")
async def bulk_analyze_submissions_route(
    board_id: str,
    body: BulkAnalyzeSubsReq,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    store = _get_store(request)
    db: Database = request.app.state.db
    board = store.get_board(board_id)
    if not board:
        raise HTTPException(status_code=404, detail="게시글을 찾을 수 없습니다.")
    _assert_board_manage(board, db, user)

    all_subs = store.list_submissions(board_id, include_archived=False)
    if body.submission_ids:
        id_set = set(body.submission_ids)
        targets = [s for s in all_subs if s["id"] in id_set]
    else:
        targets = all_subs

    if not targets:
        raise HTTPException(status_code=400, detail="재분석할 제출 자료가 없습니다.")

    job_id = "stdan_" + uuid.uuid4().hex[:10]
    job_state: dict[str, Any] = {
        "id": job_id,
        "kind": "std_bulk_analyze",
        "board_id": board_id,
        "status": "running",
        "progress": 0,
        "processed": 0,
        "total": len(targets),
        "succeeded": 0,
        "failed": 0,
        "current_file": "",
        "message": f"제출 자료 {len(targets)}건 일괄 재분석 시작...",
        "error": "",
    }
    _put_app_job(request, job_id, job_state)

    board_gid = board.get("group_id", "")
    actor_label = user.label

    async def _run_analyze_worker() -> None:
        try:
            if body.use_ai:
                from core.std_optimizer import analyze_submissions_batch_token_optimized

                def _opt_progress(done_cnt: int, total_cnt: int, msg: str) -> None:
                    job_state["processed"] = done_cnt
                    job_state["progress"] = min(99, int((done_cnt / max(1, total_cnt)) * 100))
                    job_state["message"] = msg

                opt_stats = await analyze_submissions_batch_token_optimized(
                    db=db,
                    store=store,
                    board=board,
                    submissions=targets,
                    batch_size=12,
                    progress_cb=_opt_progress,
                    cancel_check=lambda: bool(job_state.get("cancel_requested")),
                )
                job_state["optimization"] = opt_stats
                if job_state.get("cancel_requested"):
                    job_state["status"] = "cancelled"
                    job_state["current_file"] = ""
                    job_state["message"] = f"일괄 재분석 취소됨 ({job_state['processed']}건 처리)"
                    _sync_job_checkpoint(store, job_state)
                    _emit_std(request, board_id, group_id=board_gid, actor_label=actor_label)
                    return
                job_state["succeeded"] = len(targets)
                job_state["processed"] = len(targets)
                job_state["progress"] = 100
                job_state["status"] = "done"
                job_state["current_file"] = ""
                saved_pct = opt_stats.get("estimated_tokens_saved_pct", 0.0)
                job_state["message"] = (
                    f"최적화 AI 재분석 완료: {len(targets)}건 "
                    f"(계열 {opt_stats.get('canonical_count', len(targets))}개 · 토큰 절감 약 {saved_pct:.0f}%)"
                )
                _sync_job_checkpoint(store, job_state)
                _emit_std(request, board_id, group_id=board_gid, actor_label=actor_label)
                return

            sem = asyncio.Semaphore(4)

            async def _one(sub_item: dict[str, Any]) -> None:
                if job_state.get("cancel_requested"):
                    return
                async with sem:
                    if job_state.get("cancel_requested"):
                        return
                    job_state["current_file"] = sub_item.get("file_name") or sub_item["title"]
                    try:
                        await analyze_submission_and_cross_routes(
                            db=db, store=store, board=board, submission=sub_item, use_ai=False
                        )
                        job_state["succeeded"] += 1
                    except Exception:
                        job_state["failed"] += 1
                    finally:
                        job_state["processed"] += 1
                        job_state["progress"] = min(99, int((job_state["processed"] / max(1, job_state["total"])) * 100))
                        job_state["message"] = f"일괄 분석 중 ({job_state['processed']}/{job_state['total']})"

            await asyncio.gather(*(_one(s) for s in targets))
            if job_state.get("cancel_requested"):
                job_state["status"] = "cancelled"
                job_state["current_file"] = ""
                job_state["message"] = f"일괄 재분석 취소됨 ({job_state['succeeded']}건 완료)"
                _sync_job_checkpoint(store, job_state)
                _emit_std(request, board_id, group_id=board_gid, actor_label=actor_label)
                return
            job_state["progress"] = 100
            job_state["status"] = "done"
            job_state["current_file"] = ""
            job_state["message"] = f"일괄 재분석 완료: 성공 {job_state['succeeded']}건" + (
                f", 실패 {job_state['failed']}건" if job_state["failed"] else ""
            )
            _sync_job_checkpoint(store, job_state)
            _emit_std(request, board_id, group_id=board_gid, actor_label=actor_label)
        except Exception as exc:
            job_state["status"] = "error"
            job_state["error"] = str(exc)
            job_state["message"] = f"일괄 재분석 오류: {exc}"
            _sync_job_checkpoint(store, job_state)

    asyncio.create_task(_run_analyze_worker())
    return {"ok": True, "job_id": job_id, "total": len(targets)}


# ---- LV.14: FTS5 Server-Paginated Search, Single-Session 3,000-File Upload & Live A4 Preview ----

@router.get("/capacity")
def get_std_capacity_route(
    request: Request,
    _: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    """Return live disk headroom, per-file streaming limit, and compact storage policy."""
    from core.compact_storage import load_storage_policy

    db: Database = request.app.state.db
    std_dir = get_std_dir()
    ok_disk, free_bytes = check_std_disk_headroom(std_dir)
    policy = load_storage_policy(db)
    return {
        "ok": True,
        "disk_ok": ok_disk,
        "unlimited_files": MAX_STD_BULK_FILES <= 0,
        "max_bulk_files": MAX_STD_BULK_FILES,
        "max_file_mb": MAX_STD_FILE_BYTES // (1024 * 1024),
        "min_headroom_gb": MIN_STD_DISK_HEADROOM_BYTES // (1024 ** 3),
        "free_gb": round(free_bytes / (1024 ** 3), 1),
        "compact_policy": policy,
    }


class UploadSessionCreateReq(BaseModel):
    total_expected: int = Field(default=0, ge=0)
    use_ai: bool = False
    skip_duplicates: bool = True


class ManuscriptPreviewReq(BaseModel):
    version_label: str = Field(default="v1.0-preview", max_length=40)
    manuscript: dict[str, Any]
    law_audit: list[dict[str, Any]] = Field(default_factory=list)
    approval_preset_id: str = Field(default="", max_length=80)
    custom_approval_slots: list[str] = Field(default_factory=list)
    revalidate: bool = False


@router.get("/boards/{board_id}/submissions")
def search_board_submissions_paginated_route(
    board_id: str,
    request: Request,
    q: str = Query(default="", max_length=200),
    cluster: str = Query(default="", max_length=120),
    status: str = Query(default="active", max_length=24),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    sort: str = Query(default="newest", max_length=20),
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    store = _get_store(request)
    db: Database = request.app.state.db
    board = store.get_board(board_id)
    if not board:
        raise HTTPException(status_code=404, detail="게시글을 찾을 수 없습니다.")
    _assert_board_access(board, db, user)
    mask_anon = bool(board.get("submission_anonymous")) and user.role != "admin"
    return store.search_submissions_paginated(
        board_id=board_id,
        query=q,
        cluster=cluster,
        status=status,
        page=page,
        page_size=page_size,
        sort=sort,
        mask_author=mask_anon,
    )


@router.post("/boards/{board_id}/upload-sessions")
def create_upload_session_route(
    board_id: str,
    body: UploadSessionCreateReq,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    store = _get_store(request)
    db: Database = request.app.state.db
    board = store.get_board(board_id)
    if not board:
        raise HTTPException(status_code=404, detail="게시글을 찾을 수 없습니다.")
    _assert_board_access(board, db, user)
    sess = store.create_upload_session(
        board_id=board_id,
        created_by=user.label,
        use_ai=body.use_ai,
        skip_duplicates=body.skip_duplicates,
        total_expected=body.total_expected,
    )
    return {"ok": True, "session_id": sess["id"], "board_id": board_id, "status": "open"}


@router.post("/upload-sessions/{session_id}/chunk")
async def upload_session_chunk_route(
    session_id: str,
    request: Request,
    files: list[UploadFile] = File(...),
    rel_paths: list[str] = Form(default=[]),
    chunk_index: int = Form(default=0),
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    store = _get_store(request)
    db: Database = request.app.state.db
    sess = store.get_upload_session(session_id)
    if not sess or sess.get("status") != "open":
        raise HTTPException(status_code=404, detail="유효한 업로드 세션을 찾을 수 없습니다.")
    board = store.get_board(sess["board_id"])
    if not board:
        raise HTTPException(status_code=404, detail="게시글을 찾을 수 없습니다.")
    _assert_board_access(board, db, user)

    already = len(sess.get("staged_files") or [])
    if is_std_file_limit_reached(already):
        raise HTTPException(status_code=400, detail=f"최대 업로드 한도({MAX_STD_BULK_FILES}건)에 도달했습니다.")

    sess_dir = get_std_dir() / "sessions" / session_id
    sess_dir.mkdir(parents=True, exist_ok=True)
    staged_add: list[dict[str, Any]] = []
    skipped_add: list[dict[str, str]] = []
    max_file_mb = MAX_STD_FILE_BYTES // (1024 * 1024)

    for idx, up in enumerate(files):
        raw_name = (up.filename or f"file_{idx}").strip()
        rel_path = rel_paths[idx] if idx < len(rel_paths) else raw_name
        if is_ignored_bulk_filename(raw_name):
            skipped_add.append({"name": raw_name, "reason": "시스템 임시 파일 제외"})
            continue
        ext = Path(raw_name).suffix.lower()
        if ext not in STD_ALLOWED_EXTENSIONS:
            skipped_add.append({"name": raw_name, "reason": f"미지원 확장자({ext or '없음'})"})
            continue
        if is_std_file_limit_reached(already + len(staged_add)):
            skipped_add.append({"name": raw_name, "reason": f"세션 한도 초과({MAX_STD_BULK_FILES}건)"})
            continue
        ok_disk, free_b = check_std_disk_headroom(sess_dir)
        if not ok_disk:
            raise HTTPException(
                status_code=507,
                detail=f"디스크 여유 공간이 안전 한도(5GB) 미만입니다. (현재 약 {free_b / (1024**3):.1f}GB)",
            )
        safe_fname = f"{uuid.uuid4().hex[:10]}_{re.sub(r'[\\/:*?\"<>|]+', '_', Path(raw_name).name)}"
        dest = sess_dir / safe_fname
        written = 0
        last_disk_check = 0
        skip_reason = ""
        try:
            with dest.open("wb") as out_f:
                while True:
                    chunk = await up.read(1024 * 256)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > MAX_STD_FILE_BYTES:
                        skip_reason = f"파일 용량 초과({max_file_mb}MB)"
                        break
                    if (written - last_disk_check) >= 4 * 1024 * 1024:
                        last_disk_check = written
                        ok_now, _ = check_std_disk_headroom(sess_dir)
                        if not ok_now:
                            skip_reason = "디스크 여유 공간 안전 한도(5GB) 도달"
                            break
                    out_f.write(chunk)
        except Exception as exc:
            dest.unlink(missing_ok=True)
            skipped_add.append({"name": raw_name, "reason": f"저장 실패: {exc}"})
            continue
        if skip_reason:
            dest.unlink(missing_ok=True)
            skipped_add.append({"name": raw_name, "reason": skip_reason})
            if "여유 공간" in skip_reason:
                break
            continue
        if written <= 0:
            dest.unlink(missing_ok=True)
            skipped_add.append({"name": raw_name, "reason": "빈 파일"})
            continue
        rel_folder = str(Path(rel_path).parent).replace("\\", "/") if "/" in rel_path.replace("\\", "/") else ""
        if rel_folder == ".":
            rel_folder = ""
        staged_add.append({
            "temp_path": str(dest),
            "orig_name": Path(raw_name).name,
            "rel_folder": rel_folder,
            "size": written,
        })

    updated = store.append_upload_session_chunk(session_id, staged_add, skipped_add)
    return {
        "ok": True,
        "session_id": session_id,
        "chunk_index": chunk_index,
        "staged_count": len(staged_add),
        "total_staged": len((updated or {}).get("staged_files") or []),
        "skipped_count": len(skipped_add),
    }


@router.post("/upload-sessions/{session_id}/commit")
async def commit_upload_session_route(
    session_id: str,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    store = _get_store(request)
    db: Database = request.app.state.db
    sess = store.get_upload_session(session_id)
    if not sess or sess.get("status") != "open":
        raise HTTPException(status_code=404, detail="커밋할 업로드 세션이 없습니다.")
    board_id = sess["board_id"]
    board = store.get_board(board_id)
    if not board:
        raise HTTPException(status_code=404, detail="게시글을 찾을 수 없습니다.")
    _assert_board_access(board, db, user)

    staged = list(sess.get("staged_files") or [])
    skipped = list(sess.get("skipped_items") or [])
    if not staged:
        store.finalize_upload_session(session_id, status="empty", job_id="")
        raise HTTPException(status_code=400, detail="처리할 유효 파일이 없습니다.")

    job_id = "stdbulk_" + uuid.uuid4().hex[:10]
    store.finalize_upload_session(session_id, status="committed", job_id=job_id)

    use_ai = bool(sess.get("use_ai"))
    skip_dups = bool(sess.get("skip_duplicates", True))
    board_gid = board.get("group_id", "")
    actor_label = user.label
    actor_id = user.owner_id
    mask_anon = bool(board.get("submission_anonymous")) and user.role != "admin"
    job_state: dict[str, Any] = {
        "id": job_id,
        "kind": "std_bulk_upload",
        "board_id": board_id,
        "status": "running",
        "progress": 0,
        "processed": 0,
        "total": len(staged),
        "succeeded": 0,
        "skipped_duplicates": 0,
        "failed": 0,
        "skipped_count": len(skipped),
        "skipped_items": skipped[:100],
        "current_file": "",
        "message": f"단일 세션 {len(staged)}건 병렬 처리 시작...",
        "error": "",
    }
    _put_app_job(request, job_id, job_state)

    async def _run_session_worker() -> None:
        uploads_dir = get_std_uploads_dir(board_id)
        uploads_dir.mkdir(parents=True, exist_ok=True)
        sess_dir = get_std_dir() / "sessions" / session_id
        created_subs: list[dict[str, Any]] = []
        seen_hashes: set[str] = set()

        def _extract_one(it: dict[str, Any]) -> dict[str, Any]:
            tp = Path(it["temp_path"])
            fh = sha256_file_stream(tp)
            ext = Path(it["orig_name"]).suffix.lower()
            text, ext_meta = extract_submission_file(tp)
            return {**it, "file_hash": fh, "ext": ext, "text": text, "ext_meta": ext_meta}

        try:
            loop = asyncio.get_running_loop()
            with ThreadPoolExecutor(max_workers=4) as pool:
                for start in range(0, len(staged), 24):
                    if job_state.get("cancel_requested"):
                        break
                    batch = staged[start : start + 24]
                    results = await asyncio.gather(
                        *(loop.run_in_executor(pool, _extract_one, it) for it in batch),
                        return_exceptions=True,
                    )
                    for it, res in zip(batch, results):
                        job_state["current_file"] = it.get("orig_name", "")
                        if isinstance(res, Exception):
                            job_state["failed"] += 1
                            job_state["processed"] += 1
                            continue
                        fh = res["file_hash"]
                        if skip_dups and (fh in seen_hashes or store.find_duplicate_submission(board_id, fh)):
                            Path(res["temp_path"]).unlink(missing_ok=True)
                            job_state["skipped_duplicates"] += 1
                            job_state["processed"] += 1
                            continue
                        seen_hashes.add(fh)
                        safe_orig = re.sub(r'[\\/:*?"<>|]+', "_", Path(res["orig_name"]).name)
                        saved_name = f"{uuid.uuid4().hex[:10]}_{safe_orig}"
                        saved_path = uploads_dir / saved_name
                        src_tp = Path(res["temp_path"])
                        shutil.move(str(src_tp), str(saved_path))
                        final_size = int(res.get("size") or (saved_path.stat().st_size if saved_path.exists() else 0))
                        final_ext = res["ext"].lstrip(".")
                        extra_meta: dict[str, Any] = {"rel_folder": res.get("rel_folder", "")}
                        try:
                            from core.compact_storage import (
                                compact_pdf_file,
                                load_storage_policy,
                                optimize_image_file_to_webp,
                            )
                            policy = load_storage_policy(db)
                            if res["ext"] in IMAGE_EXTENSIONS and policy.get("compact_images_webp", True):
                                opt_p, _b, opt_a = await asyncio.to_thread(optimize_image_file_to_webp, saved_path)
                                if opt_p != saved_path or opt_a < final_size:
                                    saved_path = opt_p
                                    final_ext = opt_p.suffix.lstrip(".").lower()
                                    final_size = opt_a
                            elif res["ext"] == ".pdf" and policy.get("compact_pdf_streams", True):
                                _b, opt_a = await asyncio.to_thread(compact_pdf_file, saved_path)
                                if opt_a > 0:
                                    final_size = opt_a
                            if policy.get("prune_original_after_index", False) and str(res.get("text") or "").strip():
                                import gzip
                                gz_path = saved_path.with_suffix(".md.gz")
                                gz_path.write_bytes(gzip.compress(str(res["text"]).encode("utf-8"), compresslevel=6))
                                saved_path.unlink(missing_ok=True)
                                saved_path = gz_path
                                final_size = gz_path.stat().st_size
                                extra_meta["pruned_original_to_mdgz"] = True
                        except Exception:
                            pass
                        title_stem = Path(res["orig_name"]).stem[:140]
                        sub = store.create_submission(
                            board_id=board_id,
                            title=title_stem,
                            notes="",
                            author_label="익명" if mask_anon else actor_label,
                            owner_id=actor_id,
                            is_anonymous=mask_anon,
                            file_name=res["orig_name"],
                            file_type=final_ext,
                            stored_path=str(saved_path),
                            extracted_text=res["text"],
                            file_hash=fh,
                            file_size=final_size,
                            meta=extra_meta,
                        )
                        created_subs.append(sub)
                        await analyze_submission_and_cross_routes(
                            db=db, store=store, board=board, submission=sub, use_ai=False
                        )
                        job_state["succeeded"] += 1
                        job_state["processed"] += 1
                    job_state["progress"] = min(85 if use_ai else 99, int((job_state["processed"] / max(1, len(staged))) * (85 if use_ai else 100)))
                    job_state["message"] = f"파일 처리 중 ({job_state['processed']}/{len(staged)})"
                    _sync_job_checkpoint(store, job_state)

            if use_ai and created_subs and not job_state.get("cancel_requested"):
                from core.std_optimizer import analyze_submissions_batch_token_optimized

                def _ai_prog(done_c: int, tot_c: int, msg: str) -> None:
                    job_state["progress"] = 85 + int((done_c / max(1, tot_c)) * 14)
                    job_state["message"] = msg

                opt_stats = await analyze_submissions_batch_token_optimized(
                    db=db,
                    store=store,
                    board=board,
                    submissions=created_subs,
                    batch_size=12,
                    progress_cb=_ai_prog,
                    cancel_check=lambda: bool(job_state.get("cancel_requested")),
                )
                job_state["optimization"] = opt_stats

            job_state["progress"] = 100
            job_state["status"] = "cancelled" if job_state.get("cancel_requested") else "done"
            job_state["current_file"] = ""
            job_state["message"] = (
                f"완료: 등록 {job_state['succeeded']}건"
                + (f", 중복 제외 {job_state['skipped_duplicates']}건" if job_state["skipped_duplicates"] else "")
                + (f", 실패 {job_state['failed']}건" if job_state["failed"] else "")
            )
            _sync_job_checkpoint(store, job_state)
            _emit_std(request, board_id, group_id=board_gid, actor_label=actor_label)
        except Exception as exc:
            job_state["status"] = "error"
            job_state["error"] = str(exc)
            job_state["message"] = f"세션 처리 오류: {exc}"
            _sync_job_checkpoint(store, job_state)
        finally:
            if sess_dir.exists():
                shutil.rmtree(sess_dir, ignore_errors=True)

    asyncio.create_task(_run_session_worker())
    return {"ok": True, "job_id": job_id, "total": len(staged), "skipped_count": len(skipped), "skipped_items": skipped[:50]}


@router.post("/boards/{board_id}/manuscript-preview")
def preview_manuscript_html_route(
    board_id: str,
    body: ManuscriptPreviewReq,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    store = _get_store(request)
    db: Database = request.app.state.db
    board = store.get_board(board_id)
    if not board:
        raise HTTPException(status_code=404, detail="게시글을 찾을 수 없습니다.")
    _assert_board_access(board, db, user)

    audit = body.law_audit
    if body.revalidate:
        subs = store.list_submissions(board_id, include_archived=False)
        audit = validate_normative_hierarchy(db, board, subs, [], manuscript=body.manuscript)

    slots = [s.strip() for s in (body.custom_approval_slots or []) if s.strip()] or None
    html_out = render_manuscript_preview_html(
        db=db,
        board=board,
        manuscript=body.manuscript,
        law_audit=audit,
        version_label=body.version_label,
        approval_slots=slots,
    )
    return {"ok": True, "html": html_out, "law_audit": audit}


@router.get("/submissions/{sub_id}/file")
def get_submission_file(
    sub_id: str,
    request: Request,
    download: int = 0,
    user: AuthUser = Depends(require_user),
) -> FileResponse:
    """Serve original uploaded file (inline image/PDF preview or attachment download) with strict board access check."""
    store = _get_store(request)
    db: Database = request.app.state.db
    sub = store.get_submission(sub_id)
    if not sub:
        raise HTTPException(status_code=404, detail="제출 자료를 찾을 수 없습니다.")
    board = store.get_board(sub["board_id"])
    if board:
        _assert_board_access(board, db, user)
    sp = (sub.get("stored_path") or "").strip()
    if not sp or not Path(sp).exists():
        raise HTTPException(status_code=404, detail="원본 첨부 파일이 존재하지 않습니다.")

    p = Path(sp)
    orig_name = sub.get("file_name") or p.name
    media_type, _ = mimetypes.guess_type(orig_name)
    if not media_type:
        if p.suffix.lower() == ".hwpx":
            media_type = "application/hwp+zip"
        elif p.suffix.lower() == ".pptx":
            media_type = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
        else:
            media_type = "application/octet-stream"

    encoded = quote(orig_name)
    is_inline_safe = (p.suffix.lower() in IMAGE_EXTENSIONS or p.suffix.lower() == ".pdf") and not download
    disp = "inline" if is_inline_safe else "attachment"
    return FileResponse(
        path=str(p),
        media_type=media_type,
        headers={
            "Content-Disposition": f"{disp}; filename*=UTF-8''{encoded}",
            "Cache-Control": "private, max-age=300",
        },
    )


@router.patch("/submissions/{sub_id}")
async def update_submission(
    sub_id: str,
    body: SubmissionUpdateReq,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    store = _get_store(request)
    db: Database = request.app.state.db
    sub = store.get_submission(sub_id)
    if not sub:
        raise HTTPException(status_code=404, detail="제출 자료를 찾을 수 없습니다.")
    board = store.get_board(sub["board_id"])
    if not board:
        raise HTTPException(status_code=404, detail="게시글을 찾을 수 없습니다.")
    can_manage = _can_manage_board(board, db, user)
    if not can_manage and sub["owner_id"] != user.owner_id:
        raise HTTPException(status_code=403, detail="본인 제출 자료, 그룹장 또는 관리자만 수정할 수 있습니다.")

    updated = store.update_submission(
        sub_id=sub_id,
        title=body.title,
        notes=body.notes,
        ai_cluster_key=body.ai_cluster_key,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="제출 자료를 찾을 수 없습니다.")

    analysis = None
    if body.reanalyze:
        analysis = await analyze_submission_and_cross_routes(
            db=db,
            store=store,
            board=board,
            submission=updated,
            use_ai=body.use_ai,
        )
        updated = store.get_submission(sub_id) or updated

    _emit_std(request, board["id"], group_id=board.get("group_id", ""), actor_label=user.label)
    db.log_audit("std_submission_updated", user.role, user.label, get_client_ip(request), f"자료 수정: {updated['title']} ({sub_id})")
    return {"ok": True, "submission": updated, "analysis": analysis}


@router.delete("/submissions/{sub_id}")
def delete_submission(
    sub_id: str,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, bool]:
    store = _get_store(request)
    db: Database = request.app.state.db
    sub = store.get_submission(sub_id)
    if not sub:
        raise HTTPException(status_code=404, detail="제출 자료를 찾을 수 없습니다.")
    board = store.get_board(sub["board_id"])
    can_manage = _can_manage_board(board, db, user) if board else (user.role == "admin")
    if not can_manage and sub["owner_id"] != user.owner_id:
        raise HTTPException(status_code=403, detail="본인 제출 자료, 그룹장 또는 관리자만 삭제할 수 있습니다.")
    store.delete_submission(sub_id)
    db.log_audit("std_submission_deleted", user.role, user.label, get_client_ip(request), f"자료 삭제: {sub['title']} ({sub_id})")
    if board:
        _emit_std(request, board["id"], group_id=board.get("group_id", ""), actor_label=user.label)
    return {"ok": True}


@router.get("/jobs/{job_id}")
def get_std_job_status(
    job_id: str,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    store = _get_store(request)
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="표준화 작업 이력을 찾을 수 없습니다.")
    board = store.get_board(job["board_id"])
    if board:
        _assert_board_access(board, request.app.state.db, user)
    return job


@router.post("/jobs/{job_id}/retry-failed")
async def retry_failed_std_job(
    job_id: str,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    """Retry failed items stored in SQLite std_job_items for a bulk standardization job."""
    store = _get_store(request)
    db: Database = request.app.state.db
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="표준화 작업 이력을 찾을 수 없습니다.")
    board = store.get_board(job["board_id"])
    if not board:
        raise HTTPException(status_code=404, detail="게시글을 찾을 수 없습니다.")
    _assert_board_manage(board, db, user)

    failed_items = store.list_failed_job_items(job_id)
    if not failed_items:
        return {"ok": True, "retried": 0, "succeeded": 0, "failed": 0, "job": job}

    uploads_dir = get_std_uploads_dir(board["id"])
    notes = str((job.get("meta") or {}).get("notes") or "")
    succeeded = 0
    still_failed = 0

    for item in failed_items:
        src = Path(str(item.get("temp_path") or ""))
        if not src.exists():
            still_failed += 1
            store.update_job_item(int(item["id"]), status="failed", error_msg="재시도할 원본 임시 파일이 없습니다.")
            continue
        try:
            text, meta = await asyncio.to_thread(extract_submission_file, src)
            raw_bytes = src.read_bytes()
            fh = hashlib.sha256(raw_bytes).hexdigest()
            orig_name = str(item.get("file_name") or src.name)
            safe_name = re.sub(r'[\\/:*?"<>|]+', "_", orig_name)
            final_dest = uploads_dir / f"{uuid.uuid4().hex[:8]}_{safe_name}"
            shutil.copy2(str(src), str(final_dest))
            sub = store.create_submission(
                board_id=board["id"],
                title=Path(orig_name).stem[:120] or orig_name,
                notes=notes,
                author_label=user.label,
                owner_id=user.owner_id,
                is_anonymous=bool(board.get("submission_anonymous")),
                file_name=orig_name,
                file_type=final_dest.suffix.lstrip(".").lower(),
                stored_path=str(final_dest),
                extracted_text=text,
                file_hash=fh,
                file_size=len(raw_bytes),
                meta=meta,
            )
            await analyze_submission_and_cross_routes(db=db, store=store, board=board, submission=sub, use_ai=False)
            store.update_job_item(int(item["id"]), status="done", submission_id=sub["id"], temp_path="")
            try:
                src.unlink(missing_ok=True)
            except OSError:
                pass
            succeeded += 1
        except Exception as exc:
            still_failed += 1
            store.update_job_item(int(item["id"]), status="failed", error_msg=str(exc)[:200])

    refreshed_job = store.get_job(job_id)
    done_cnt = sum(1 for it in (refreshed_job or {}).get("items", []) if it["status"] in ("done", "duplicate"))
    err_cnt = sum(1 for it in (refreshed_job or {}).get("items", []) if it["status"] == "failed")
    updated_job = store.update_job(
        job_id,
        status="done" if err_cnt == 0 else "partial_error",
        done_count=done_cnt,
        error_count=err_cnt,
    )
    db.log_audit(
        "std_job_retry_failed",
        user.role,
        user.label,
        get_client_ip(request),
        f"실패 항목 재시도 ({job_id}): 성공 {succeeded}건 / 실패 {still_failed}건",
    )
    _emit_std(request, board["id"], group_id=board.get("group_id", ""), actor_label=user.label)
    return {"ok": True, "retried": len(failed_items), "succeeded": succeeded, "failed": still_failed, "job": updated_job}


# ---- Cross-Board AI Memory & Manual Move / Copy / Merge / Undo ----
@router.get("/cross-memory")
def list_cross_memory(
    request: Request,
    board_id: str = "",
    status: str = "",
    user: AuthUser = Depends(require_user),
) -> list[dict[str, Any]]:
    store = _get_store(request)
    db: Database = request.app.state.db
    if user.role == "admin":
        return store.list_cross_memories(board_id=board_id, status=status)
    allowed_gids = db.get_user_group_ids(user.owner_id)
    visible_ids = {b["id"] for b in store.list_boards(allowed_group_ids=allowed_gids, is_admin=False)}
    return store.list_cross_memories(board_id=board_id, status=status, visible_board_ids=visible_ids)


@router.post("/boards/{board_id}/scan-memory")
def scan_deferred_memory(
    board_id: str,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    store = _get_store(request)
    db: Database = request.app.state.db
    board = store.get_board(board_id)
    if not board:
        raise HTTPException(status_code=404, detail="게시글을 찾을 수 없습니다.")
    _assert_board_manage(board, db, user)
    matched = rematch_deferred_memories_for_board(store, board, db=db)
    if matched:
        _emit_std(request, board_id, group_id=board.get("group_id", ""), actor_label=user.label)
    return {"ok": True, "matched": matched}


@router.post("/cross-memory/{mem_id}/apply")
def apply_cross_memory(
    mem_id: str,
    body: CrossMemoryActionReq,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    store = _get_store(request)
    db: Database = request.app.state.db
    mem = store.get_cross_memory(mem_id)
    if not mem:
        raise HTTPException(status_code=404, detail="교차 분류 기억 항목을 찾을 수 없습니다.")
    src_board = store.get_board(mem["source_board_id"])
    target_id = body.target_board_id.strip() or mem["target_board_id"]
    tgt_board = store.get_board(target_id) if target_id else None

    if user.role != "admin":
        if not src_board or not _can_manage_board(src_board, db, user):
            raise HTTPException(status_code=403, detail="해당 그룹장 또는 관리자만 교차 분류를 적용할 수 있습니다.")
        if tgt_board and not _can_manage_board(tgt_board, db, user):
            raise HTTPException(status_code=403, detail="대상 게시글의 관리 권한이 없습니다.")

    try:
        res = execute_cross_action_sync(
            store=store,
            action=body.action,
            submission_ids=[mem["submission_id"]],
            target_board_id=target_id,
            memory_id=mem_id,
            merged_title=body.merged_title,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    db.log_audit(
        "std_cross_action",
        user.role,
        user.label,
        get_client_ip(request),
        f"{body.action}: {mem['submission_title']} -> {target_id}",
    )
    _emit_std(request, mem["source_board_id"], group_id=(src_board or {}).get("group_id", ""), actor_label=user.label)
    if target_id and target_id != mem["source_board_id"]:
        _emit_std(request, target_id, group_id=(tgt_board or {}).get("group_id", ""), actor_label=user.label)
    return {"ok": True, "result": res, "memory": store.get_cross_memory(mem_id)}


@router.post("/submissions/batch-action")
def batch_submission_action(
    body: BatchSubmissionActionReq,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    store = _get_store(request)
    db: Database = request.app.state.db
    tgt_board = store.get_board(body.target_board_id)
    if not tgt_board:
        raise HTTPException(status_code=404, detail="대상 모집 게시글을 찾을 수 없습니다.")
    _assert_board_manage(tgt_board, db, user)

    if user.role != "admin":
        for sid in body.submission_ids:
            s = store.get_submission(sid)
            if s:
                sb = store.get_board(s["board_id"])
                if sb:
                    _assert_board_manage(sb, db, user)

    try:
        res = execute_cross_action_sync(
            store=store,
            action=body.action,
            submission_ids=body.submission_ids,
            target_board_id=body.target_board_id,
            merged_title=body.merged_title,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    db.log_audit(
        "std_manual_batch",
        user.role,
        user.label,
        get_client_ip(request),
        f"수동 {body.action} ({len(body.submission_ids)}건) -> {body.target_board_id}",
    )
    _emit_std(request, body.target_board_id, group_id=tgt_board.get("group_id", ""), actor_label=user.label)
    return {"ok": True, "result": res}


# ---- Proposals, Options, Voting & Improvement Comments ----
@router.post("/boards/{board_id}/generate-proposals")
async def generate_proposals(
    board_id: str,
    request: Request,
    use_ai: bool = True,
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    store = _get_store(request)
    db: Database = request.app.state.db
    board = store.get_board(board_id)
    if not board:
        raise HTTPException(status_code=404, detail="게시글을 찾을 수 없습니다.")
    _assert_board_manage(board, db, user)
    created = await generate_voting_proposals_for_board(db, store, board, use_ai=use_ai)
    _emit_std(request, board_id, group_id=board.get("group_id", ""), actor_label=user.label)
    total_subs = len(store.list_submissions(board_id, include_archived=False))
    return {
        "ok": True,
        "created": created,
        "count": len(created),
        "optimization_summary": {
            "total_submissions_covered": total_subs,
            "mode": "hierarchical_map_reduce" if use_ai else "offline_lossless",
            "max_bulk_files": MAX_STD_BULK_FILES,
            "unlimited_files": MAX_STD_BULK_FILES <= 0,
        },
    }


@router.post("/boards/{board_id}/proposals")
def create_proposal_manual(
    board_id: str,
    body: ProposalCreateReq,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    store = _get_store(request)
    db: Database = request.app.state.db
    board = store.get_board(board_id)
    if not board:
        raise HTTPException(status_code=404, detail="게시글을 찾을 수 없습니다.")
    _assert_board_manage(board, db, user)
    created = store.create_proposal(
        board_id=board_id,
        cluster_title=body.cluster_title,
        category_tag=body.category_tag,
        summary=body.summary,
        options=body.options,
    )
    db.log_audit("std_proposal_created", user.role, user.label, get_client_ip(request), f"투표 안건 생성: {body.cluster_title}")
    _emit_std(request, board_id, group_id=board.get("group_id", ""), actor_label=user.label)
    return created


@router.patch("/proposal-options/{option_id}")
def update_proposal_option_route(
    option_id: str,
    body: ProposalOptionUpdateReq,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    """Allow admin or group leader to polish proposal option wording before/after adoption."""
    store = _get_store(request)
    db: Database = request.app.state.db
    opt = store.get_proposal_option(option_id)
    if not opt:
        raise HTTPException(status_code=404, detail="투표 후보안을 찾을 수 없습니다.")
    prop = store.get_proposal(opt["proposal_id"])
    if not prop:
        raise HTTPException(status_code=404, detail="투표 안건을 찾을 수 없습니다.")
    board = store.get_board(prop["board_id"])
    if board:
        _assert_board_manage(board, db, user)
    updated = store.update_proposal_option(
        option_id=option_id,
        label=body.label,
        title=body.title,
        content_md=body.content_md,
    )
    db.log_audit("std_option_updated", user.role, user.label, get_client_ip(request), f"후보안 수정: {option_id}")
    if board:
        _emit_std(request, board["id"], group_id=board.get("group_id", ""), actor_label=user.label)
    return {"ok": True, "option": updated}


@router.post("/proposals/{proposal_id}/vote")
def cast_vote(
    proposal_id: str,
    body: VoteCastReq,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    store = _get_store(request)
    db: Database = request.app.state.db
    prop = store.get_proposal(proposal_id)
    if not prop:
        raise HTTPException(status_code=404, detail="투표 안건을 찾을 수 없습니다.")
    if prop["status"] != "open":
        raise HTTPException(status_code=400, detail="이미 마감된 투표 안건입니다.")
    board = store.get_board(prop["board_id"])
    if board:
        _assert_board_access(board, db, user)
        if _is_deadline_expired(board.get("deadline", "")):
            raise HTTPException(
                status_code=400,
                detail=f"마감일({board['deadline']})이 지나 투표가 자동 마감되었습니다.",
            )
    allow_change = bool(board.get("allow_vote_change", 1)) if board else True
    anon_votes = (board.get("vote_visibility") == "anonymous") if board else False
    # P0-13: strictly derive voter identity from authenticated user + device binding (ignore any body voter_id/client_id)
    voter_id = user.owner_id or user.label
    device_id = (
        getattr(user, "device_id", "")
        or request.cookies.get("lexia_device_id", "")
        or request.headers.get("X-Device-Id", "")
    ).strip()
    try:
        updated = store.cast_vote(
            proposal_id=proposal_id,
            option_id=body.option_id,
            voter_id=voter_id,
            voter_label=user.label,
            comment=body.comment,
            allow_change=allow_change,
            anonymous_votes=anon_votes,
            device_id=device_id,
        )
        db.log_audit(
            "std_vote_cast",
            user.role,
            user.label,
            get_client_ip(request),
            f"투표 참여: proposal={proposal_id}, option={body.option_id}",
        )
        if board:
            _emit_std(request, board["id"], group_id=board.get("group_id", ""), actor_label=user.label)
    except DuplicateDeviceVoteError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"ok": True, "proposal": updated}


@router.patch("/proposals/{proposal_id}")
def update_proposal(
    proposal_id: str,
    body: ProposalUpdateReq,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    store = _get_store(request)
    db: Database = request.app.state.db
    prop = store.get_proposal(proposal_id)
    if not prop:
        raise HTTPException(status_code=404, detail="투표 안건을 찾을 수 없습니다.")
    board = store.get_board(prop["board_id"])
    if board:
        _assert_board_manage(board, db, user)
    try:
        updated = store.update_proposal(
            proposal_id, status=body.status, winning_option_id=body.winning_option_id
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not updated:
        raise HTTPException(status_code=404, detail="투표 안건을 찾을 수 없습니다.")
    db.log_audit("std_proposal_updated", user.role, user.label, get_client_ip(request), f"안건 상태 변경: {proposal_id} -> {updated.get('status')}")
    if board:
        _emit_std(request, board["id"], group_id=board.get("group_id", ""), actor_label=user.label)
    return updated


@router.delete("/proposals/{proposal_id}")
def delete_proposal(
    proposal_id: str,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, bool]:
    store = _get_store(request)
    db: Database = request.app.state.db
    prop = store.get_proposal(proposal_id)
    if not prop:
        raise HTTPException(status_code=404, detail="투표 안건을 찾을 수 없습니다.")
    board = store.get_board(prop["board_id"])
    if board:
        _assert_board_manage(board, db, user)
    ok = store.delete_proposal(proposal_id)
    if not ok:
        raise HTTPException(status_code=404, detail="투표 안건을 찾을 수 없습니다.")
    db.log_audit("std_proposal_deleted", user.role, user.label, get_client_ip(request), f"안건 삭제: {proposal_id}")
    if board:
        _emit_std(request, board["id"], group_id=board.get("group_id", ""), actor_label=user.label)
    return {"ok": True}


@router.post("/boards/{board_id}/comments")
def add_comment(
    board_id: str,
    body: CommentCreateReq,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    store = _get_store(request)
    board = store.get_board(board_id)
    if not board:
        raise HTTPException(status_code=404, detail="게시글을 찾을 수 없습니다.")
    _assert_board_access(board, request.app.state.db, user)
    out = store.add_comment(
        board_id=board_id,
        content=body.content,
        author_label=user.label,
        owner_id=user.owner_id,
        proposal_id=body.proposal_id,
        submission_id=body.submission_id,
        kind=body.kind,
    )
    _emit_std(request, board_id, group_id=board.get("group_id", ""), actor_label=user.label)
    return out


# ---- 4-Role Expert Committee Compilation (1-Click & 2-Stage Draft-Edit-Finalize) ----
@router.post("/boards/{board_id}/compile/stream")
async def compile_publication_stream(
    board_id: str,
    body: CompileReq,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> StreamingResponse:
    store = _get_store(request)
    db: Database = request.app.state.db
    board = store.get_board(board_id)
    if not board:
        raise HTTPException(status_code=404, detail="게시글을 찾을 수 없습니다.")
    _assert_board_manage(board, db, user)
    _enforce_compilation_quorum_and_tie_gate(
        store=store,
        db=db,
        board=board,
        user=user,
        request=request,
        override_quorum=body.override_quorum,
        override_reason=body.override_reason,
    )
    db.log_audit("std_compile_stream", user.role, user.label, get_client_ip(request), f"1-클릭 편찬 시작: {board['title']}")

    def _sse(ev: str, payload: dict[str, Any]) -> str:
        return f"event: {ev}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"

    async def gen():
        try:
            async for item in stream_committee_compile(
                db=db,
                store=store,
                board=board,
                version_label=body.version_label,
                custom_directives=body.custom_directives,
                created_by=user.label,
                approval_preset_id=body.approval_preset_id,
                custom_approval_slots=body.custom_approval_slots,
                include_images=body.include_images,
            ):
                ev = item.pop("event", "stage")
                if ev == "done":
                    _emit_std(request, board_id, group_id=board.get("group_id", ""), actor_label=user.label)
                yield _sse(ev, item)
        except Exception as exc:
            yield _sse("error", {"message": str(exc)})

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/boards/{board_id}/compile/draft-stream")
async def compile_draft_stream(
    board_id: str,
    body: CompileReq,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> StreamingResponse:
    """Stages 1-3: generate an editable structured manuscript + real v4.0 law audit before typesetting."""
    store = _get_store(request)
    db: Database = request.app.state.db
    board = store.get_board(board_id)
    if not board:
        raise HTTPException(status_code=404, detail="게시글을 찾을 수 없습니다.")
    _assert_board_manage(board, db, user)
    _enforce_compilation_quorum_and_tie_gate(
        store=store,
        db=db,
        board=board,
        user=user,
        request=request,
        override_quorum=body.override_quorum,
        override_reason=body.override_reason,
    )

    def _sse(ev: str, payload: dict[str, Any]) -> str:
        return f"event: {ev}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"

    async def gen():
        try:
            async for item in generate_committee_draft_stream(
                db=db,
                store=store,
                board=board,
                version_label=body.version_label,
                custom_directives=body.custom_directives,
                approval_preset_id=body.approval_preset_id,
                custom_approval_slots=body.custom_approval_slots,
            ):
                ev = item.pop("event", "stage")
                yield _sse(ev, item)
        except Exception as exc:
            yield _sse("error", {"message": str(exc)})

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/boards/{board_id}/compile/finalize")
async def compile_finalize_manuscript(
    board_id: str,
    body: FinalizeManuscriptReq,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    """Stage 4: typeset user-reviewed/edited manuscript into A4 PDF + Word(.docx) + Hangul(.hwpx) + Diff Table + SHA-256 Seal."""
    store = _get_store(request)
    db: Database = request.app.state.db
    board = store.get_board(board_id)
    if not board:
        raise HTTPException(status_code=404, detail="게시글을 찾을 수 없습니다.")
    _assert_board_manage(board, db, user)
    _enforce_compilation_quorum_and_tie_gate(
        store=store,
        db=db,
        board=board,
        user=user,
        request=request,
        override_quorum=body.override_quorum,
        override_reason=body.override_reason,
    )

    pub = await typeset_manuscript_to_publication(
        db=db,
        store=store,
        board=board,
        manuscript=body.manuscript,
        law_audit=body.law_audit,
        vote_summary=body.vote_summary,
        version_label=body.version_label,
        created_by=user.label,
        approval_preset_id=body.approval_preset_id,
        custom_approval_slots=body.custom_approval_slots,
        ai_engine=body.ai_engine,
        include_images=body.include_images,
    )
    db.log_audit(
        "std_compile_finalized",
        user.role,
        user.label,
        get_client_ip(request),
        f"최종 조판·봉인 완료: {pub['title']} ({pub['version_label']}, seal={str(pub.get('seal_sha256') or '')[:12]})",
    )
    _emit_std(request, board_id, group_id=board.get("group_id", ""), actor_label=user.label)
    return {
        "ok": True,
        "publication": {k: v for k, v in pub.items() if k not in ("html_snapshot", "manuscript")},
    }


@router.post("/boards/{board_id}/evaluate-quality")
def evaluate_board_quality(
    board_id: str,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    """Evaluate the board's real latest compiled publication (HTML/DOCX/HWPX) or draft preview."""
    store = _get_store(request)
    db: Database = request.app.state.db
    board = store.get_board(board_id)
    if not board:
        raise HTTPException(status_code=404, detail="게시글을 찾을 수 없습니다.")
    _assert_board_access(board, db, user)

    church_name = (
        str((load_std_config(db).get("pdf_template") or {}).get("church_name") or "").strip()
        or str(load_church_profile(db).get("church_name") or "").strip()
    )
    pub = store.get_latest_publication(board_id)
    if pub:
        payload: dict[str, Any] = {"html": pub.get("html_snapshot", "")}
        dp = (pub.get("docx_path") or "").strip()
        hp = (pub.get("hwpx_path") or "").strip()
        if dp and Path(dp).exists():
            payload["docx_path"] = dp
        if hp and Path(hp).exists():
            payload["hwpx_path"] = hp
        ms = pub.get("manuscript") or {}
        if isinstance(ms, dict) and ms:
            flat_parts: list[str] = [str(ms.get("purpose") or ""), str(ms.get("executive_summary") or "")]
            for ch in ms.get("chapters") or []:
                if not isinstance(ch, dict):
                    continue
                flat_parts.append(str(ch.get("title") or ""))
                for art in ch.get("articles") or []:
                    if isinstance(art, dict):
                        flat_parts.append(f"{art.get('number', '')} {art.get('title', '')} {art.get('body', '')}")
            joined = "\n".join(p.strip() for p in flat_parts if p and p.strip())
            if joined:
                payload["text"] = joined
        source_kind = "publication"
        source_label = f"최신 편찬본 {pub.get('version_label', '')} ({pub.get('title', board['title'])})"
    else:
        subs = store.list_submissions(board_id)
        proposals = store.list_proposals(board_id)
        ms = _build_offline_manuscript(board, subs, proposals, [], [], church_name=church_name)
        draft_html = _render_publication_html(
            board=board,
            manuscript=ms,
            law_audit=[],
            vote_summary=[],
            version_label="초안",
            created_by=user.label,
            pdf_template={"church_name": church_name} if church_name else None,
        )
        payload = {"html": draft_html}
        source_kind = "draft_preview"
        source_label = "편찬 전 실시간 초안 미리보기"

    ctx = {"church_name": church_name} if church_name else {}
    report = evaluate_deliverable_quality("manual", payload, context=ctx)
    return {"ok": True, "source_kind": source_kind, "source_label": source_label, **report}


@router.get("/publications/compare")
def compare_publications_ab(
    request: Request,
    left_id: str = Query(..., min_length=1),
    right_id: str = Query(..., min_length=1),
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    """Compare any two publications A <-> B using Myers/LCS diff without truncation (P0-12)."""
    store = _get_store(request)
    db: Database = request.app.state.db
    left = store.get_publication(left_id)
    right = store.get_publication(right_id)
    if not left or not right:
        raise HTTPException(status_code=404, detail="비교할 편찬 문서를 모두 찾을 수 없습니다.")
    for pub in (left, right):
        b = store.get_board(pub["board_id"])
        if b:
            _assert_board_access(b, db, user)
    diff_report = build_manuscript_diff_report(
        left.get("manuscript") or {},
        right.get("manuscript") or {},
        prev_version=left.get("version_label", ""),
        curr_version=right.get("version_label", ""),
    )
    return {
        "left": {"id": left["id"], "title": left["title"], "version_label": left["version_label"]},
        "right": {"id": right["id"], "title": right["title"], "version_label": right["version_label"]},
        "diff_report": diff_report,
    }


@router.get("/publications/{pub_id}/seal")
def get_publication_seal(
    pub_id: str,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    """Retrieve SHA-256 governance seal manifest + offline QR stamp (auto-seals if legacy unsealed)."""
    store = _get_store(request)
    db: Database = request.app.state.db
    pub = store.get_publication(pub_id)
    if not pub:
        raise HTTPException(status_code=404, detail="편찬 문서를 찾을 수 없습니다.")
    board = store.get_board(pub["board_id"])
    if board:
        _assert_board_access(board, db, user)
    if not str(pub.get("seal_sha256") or "").strip():
        return seal_publication(store, pub_id, db=db)
    return verify_publication_seal(store, pub_id)


@router.post("/publications/{pub_id}/seal")
def seal_publication_route(
    pub_id: str,
    request: Request,
    body: SealPublicationReq = Body(default_factory=SealPublicationReq),
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    store = _get_store(request)
    db: Database = request.app.state.db
    pub = store.get_publication(pub_id)
    if not pub:
        raise HTTPException(status_code=404, detail="편찬 문서를 찾을 수 없습니다.")
    board = store.get_board(pub["board_id"])
    if board:
        _assert_board_manage(board, db, user)
    res = seal_publication(store, pub_id, meeting_id=body.meeting_id, db=db)
    db.log_audit(
        "std_pub_sealed",
        user.role,
        user.label,
        get_client_ip(request),
        f"봉인 생성: {pub['title']} (seal={res['seal_sha256'][:12]}, meeting={body.meeting_id or '-'})",
    )
    return res


@router.post("/publications/{pub_id}/verify-seal")
def verify_publication_seal_route(
    pub_id: str,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    store = _get_store(request)
    db: Database = request.app.state.db
    pub = store.get_publication(pub_id)
    if not pub:
        raise HTTPException(status_code=404, detail="편찬 문서를 찾을 수 없습니다.")
    board = store.get_board(pub["board_id"])
    if board:
        _assert_board_access(board, db, user)
    return verify_publication_seal(store, pub_id)


@router.post("/publications/{pub_id}/fork")
async def fork_publication_draft(
    pub_id: str,
    request: Request,
    body: ForkPublicationReq = Body(default_factory=ForkPublicationReq),
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    """Fork a compiled publication (e.g. v1.0 -> v1.1) into an editable draft manuscript."""
    store = _get_store(request)
    db: Database = request.app.state.db
    pub = store.get_publication(pub_id)
    if not pub:
        raise HTTPException(status_code=404, detail="원본 편찬 문서를 찾을 수 없습니다.")
    src_board = store.get_board(pub["board_id"])
    if src_board:
        _assert_board_access(src_board, db, user)

    target_bid = body.target_board_id.strip() or pub["board_id"]
    target_board = store.get_board(target_bid)
    if not target_board:
        raise HTTPException(status_code=404, detail="대상 표준화 게시글을 찾을 수 없습니다.")
    _assert_board_manage(target_board, db, user)

    next_ver = body.version_label.strip()
    if not next_ver:
        m_ver = re.match(r"^v?(\d+)\.(\d+)$", str(pub.get("version_label") or "v1.0").strip(), flags=re.I)
        if m_ver:
            next_ver = f"v{m_ver.group(1)}.{int(m_ver.group(2)) + 1}"
        else:
            next_ver = f"v1.{len(store.list_publications(target_bid))}"

    forked_ms = json.loads(json.dumps(pub.get("manuscript") or {}, ensure_ascii=False))
    if not forked_ms:
        forked_ms = {"title": pub.get("title", target_board["title"]), "chapters": [], "standard_forms": [], "checklists": []}
    subs = store.list_submissions(target_bid, include_archived=False)
    fresh_audit = await asyncio.to_thread(run_v4_law_conflict_audit, db, target_board, subs, [], forked_ms)
    db.log_audit(
        "std_pub_forked",
        user.role,
        user.label,
        get_client_ip(request),
        f"개정 초안 포크: {pub['title']} ({pub['version_label']} -> {next_ver})",
    )
    return {
        "ok": True,
        "source_pub_id": pub_id,
        "board_id": target_bid,
        "version_label": next_ver,
        "manuscript": forked_ms,
        "law_audit": fresh_audit,
        "vote_summary": [],
    }


@router.post("/blast-radius")
def run_blast_radius_analysis(
    body: BlastRadiusReq,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    """Flagship #1: Constitutional Blast-Radius Radar + 5-Tuple Deontic Linter."""
    store = _get_store(request)
    db: Database = request.app.state.db
    if body.board_id:
        board = store.get_board(body.board_id)
        if not board:
            raise HTTPException(status_code=404, detail="게시글을 찾을 수 없습니다.")
        _assert_board_access(board, db, user)

    viewer_groups = db.get_user_group_ids(user.owner_id)
    lecture_store = _get_lecture_store(request)
    meeting_store = _get_meeting_store(request)

    report = analyze_blast_radius(
        db,
        store,
        lecture_store,
        meeting_store,
        doc_id=body.doc_id.strip(),
        board_id=body.board_id.strip(),
        edited_clauses=body.edited_clauses,
        viewer_owner_id=user.owner_id,
        viewer_is_admin=(user.role == "admin"),
        viewer_group_ids=viewer_groups,
    )

    flagged_lectures = 0
    if body.create_drift_flags:
        target_lids = [
            str(lec.get("id") or "")
            for lec in (report.get("impacted_lectures") or [])
            if not lec.get("masked") and str(lec.get("id") or "")
        ]
        if target_lids:
            with lecture_store.write_tx() as conn:
                cols = {r[1] for r in conn.execute("PRAGMA table_info(lecture_plans)").fetchall()}
                if "drift_status" in cols:
                    for lid in target_lids:
                        cur = conn.execute("UPDATE lecture_plans SET drift_status = 'shifted' WHERE id = ?", (lid,))
                        flagged_lectures += max(0, cur.rowcount)
    report["flagged_lectures"] = flagged_lectures
    db.log_audit(
        "std_blast_radius",
        user.role,
        user.label,
        get_client_ip(request),
        f"파급도 레이더 실행: doc={body.doc_id or '-'}, board={body.board_id or '-'}, warnings={report['summary']['warning_count']}",
    )
    return {"ok": True, **report}


@router.get("/publications/{pub_id}/preview")
def preview_publication_html(
    pub_id: str,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> HTMLResponse:
    store = _get_store(request)
    pub = store.get_publication(pub_id)
    if not pub:
        raise HTTPException(status_code=404, detail="편찬 문서를 찾을 수 없습니다.")
    board = store.get_board(pub["board_id"])
    if board:
        _assert_board_access(board, request.app.state.db, user)
    return HTMLResponse(pub.get("html_snapshot", "<p>미리보기 없음</p>"))


@router.get("/publications/{pub_id}/diff")
def get_publication_diff(
    pub_id: str,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    store = _get_store(request)
    pub = store.get_publication(pub_id)
    if not pub:
        raise HTTPException(status_code=404, detail="편찬 문서를 찾을 수 없습니다.")
    board = store.get_board(pub["board_id"])
    if board:
        _assert_board_access(board, request.app.state.db, user)
    return {
        "id": pub["id"],
        "version_label": pub["version_label"],
        "title": pub["title"],
        "diff_report": pub.get("diff_report") or {},
        "manuscript": pub.get("manuscript") or {},
        "law_audit": pub.get("law_audit") or [],
    }


@router.get("/publications/{pub_id}/download/{fmt}")
def download_publication(
    pub_id: str,
    fmt: str,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> FileResponse:
    store = _get_store(request)
    pub = store.get_publication(pub_id)
    if not pub:
        raise HTTPException(status_code=404, detail="편찬 문서를 찾을 수 없습니다.")
    board = store.get_board(pub["board_id"])
    if board:
        _assert_board_access(board, request.app.state.db, user)
    fmt_l = fmt.lower()
    if fmt_l == "pdf":
        p = Path(pub["pdf_path"])
        media = "application/pdf"
    elif fmt_l == "docx":
        p = Path(pub["docx_path"])
        media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    elif fmt_l == "hwpx":
        hp = (pub.get("hwpx_path") or "").strip()
        if not hp:
            raise HTTPException(status_code=404, detail="이 판본에는 한글(HWPX) 파일이 없습니다.")
        p = Path(hp)
        media = "application/hwp+zip"
    else:
        raise HTTPException(status_code=400, detail="지원 형식: pdf, docx, hwpx")
    if not p.exists():
        raise HTTPException(status_code=404, detail="생성된 파일이 존재하지 않습니다.")
    encoded = quote(p.name)
    return FileResponse(
        path=str(p),
        media_type=media,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded}"},
    )


@router.post("/publications/{pub_id}/publish-to-qa")
async def publish_to_qa_notebook(
    pub_id: str,
    body: PublishToQaReq,
    request: Request,
    user: AuthUser = Depends(require_admin),
) -> dict[str, Any]:
    """1-click promote compiled official PDF into the main '행정 Q&A' search notebook (new doc or in-place revision)."""
    store = _get_store(request)
    db: Database = request.app.state.db
    pub = store.get_publication(pub_id)
    if not pub:
        raise HTTPException(status_code=404, detail="편찬 문서를 찾을 수 없습니다.")
    pdf_path = Path(pub["pdf_path"])
    if not pdf_path.exists():
        raise HTTPException(status_code=404, detail="편찬된 PDF 파일을 찾을 수 없습니다.")

    board = store.get_board(pub["board_id"])
    doc_title = body.title.strip() or f"{pub['title']} ({pub['version_label']})"
    doc_cat = body.category.strip() or (board["category"] if board else "표준 행정 규정")

    create_backup(db.db_path, reason="pre_std_publish")

    if body.replace_doc_id.strip():
        updated = await asyncio.to_thread(
            replace_document_file,
            db=db,
            doc_id=body.replace_doc_id.strip(),
            source_path=pdf_path,
            title=doc_title,
            category=doc_cat,
            priority=body.priority,
        )
        doc_rec = updated
    else:
        ingested = await asyncio.to_thread(
            ingest_file,
            db=db,
            notebook_id=body.notebook_id or DEFAULT_NOTEBOOK_ID,
            source_path=pdf_path,
            title=doc_title,
            category=doc_cat,
            priority=body.priority,
        )
        doc_rec = ingested[0]

    store.mark_publication_linked_doc(pub_id, doc_rec["id"])
    with db.write_tx() as conn:
        bump_corpus_seq(conn, doc_rec["notebook_id"])
        append_sync_log(
            conn,
            doc_rec["notebook_id"],
            "document",
            doc_rec["id"],
            "std_published_to_qa",
            {"pub_id": pub_id, "title": doc_rec["title"]},
        )
    clear_retrieval_cache()
    _invalidate_qa_cache_and_notify(request, doc_rec["notebook_id"], actor_label=user.label)
    if board:
        _emit_std(request, board["id"], group_id=board.get("group_id", ""), actor_label=user.label)
    db.log_audit(
        "std_published_to_qa",
        user.role,
        user.label,
        get_client_ip(request),
        f"행정Q&A 정식 편입: {doc_rec['title']} (doc_id={doc_rec['id']})",
    )
    return {"ok": True, "document": doc_rec}


@router.post("/publications/{pub_id}/register-forms")
async def register_publication_forms(
    pub_id: str,
    body: RegisterFormsReq,
    request: Request,
    user: AuthUser = Depends(require_admin),
) -> dict[str, Any]:
    """1-click push compiled standard forms directly into the right-side Forms Vault (작성·PDF·DOCX·HWPX·XLSX)."""
    store = _get_store(request)
    db: Database = request.app.state.db
    pub = store.get_publication(pub_id)
    if not pub:
        raise HTTPException(status_code=404, detail="편찬 문서를 찾을 수 없습니다.")

    try:
        res = await asyncio.to_thread(
            register_publication_forms_to_vault,
            db,
            store,
            pub,
            body.notebook_id or DEFAULT_NOTEBOOK_ID,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    _invalidate_qa_cache_and_notify(request, res["document"]["notebook_id"], actor_label=user.label)
    board = store.get_board(pub["board_id"])
    if board:
        _emit_std(request, board["id"], group_id=board.get("group_id", ""), actor_label=user.label)
    db.log_audit(
        "std_forms_registered",
        user.role,
        user.label,
        get_client_ip(request),
        f"서식 보관함 등록: {pub['title']} ({res['registered_count']}종)",
    )
    return {"ok": True, **res}
