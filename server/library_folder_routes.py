from __future__ import annotations

import asyncio
import json
import shutil
import tempfile
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field

from core.neural_engine import neural_engine
from core.database import Database
from core.db_pool import shared_pool
from server.backup import create_backup
from core.ingest import SUPPORTED_EXTENSIONS, ingest_file
from core.library_folders import (
    apply_folder_rules_recursively,
    create_folder,
    delete_folder,
    ensure_folder_path,
    get_folder,
    get_folder_documents,
    list_folders,
    move_documents_to_folder,
    reorder_documents,
    reorder_folders,
    should_exclude_relpath,
    update_folder,
)
from server.auth import AuthUser, PinAuthManager, get_client_ip, require_admin, require_user

router = APIRouter(tags=["library-folders"])


class FolderCreateReq(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    parent_id: str = Field(default="")
    recursive_include: bool = Field(default=True)
    inherit_rules: bool = Field(default=False)
    default_category: str = Field(default="", max_length=40)
    default_priority: int | None = Field(default=None, ge=0, le=100)
    auto_pin: bool | None = Field(default=None)
    exclude_patterns: str = Field(default="", max_length=240)
    max_depth: int = Field(default=0, ge=0, le=20)


class FolderUpdateReq(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    parent_id: str | None = Field(default=None)
    recursive_include: bool | None = Field(default=None)
    inherit_rules: bool | None = Field(default=None)
    default_category: str | None = Field(default=None, max_length=40)
    default_priority: int | None = Field(default=None, ge=0, le=100)
    clear_default_priority: bool = Field(default=False)
    auto_pin: bool | None = Field(default=None)
    clear_auto_pin: bool = Field(default=False)
    exclude_patterns: str | None = Field(default=None, max_length=240)
    max_depth: int | None = Field(default=None, ge=0, le=20)


class FolderReorderReq(BaseModel):
    parent_id: str = Field(default="")
    ordered_folder_ids: list[str] = Field(default_factory=list)


class DocumentReorderReq(BaseModel):
    ordered_doc_ids: list[str] = Field(default_factory=list)


class DocumentMoveReq(BaseModel):
    doc_ids: list[str] = Field(default_factory=list)
    folder_id: str = Field(default="")
    apply_folder_rules: bool = Field(default=True)


class ApplyRecursiveReq(BaseModel):
    include_subfolders: bool = Field(default=True)
    max_depth: int = Field(default=0, ge=0, le=20)


@router.get("/api/notebooks/{notebook_id}/folders")
def api_list_folders(
    notebook_id: str,
    request: Request,
    _: AuthUser = Depends(require_user),
) -> list[dict[str, Any]]:
    db: Database = request.app.state.db
    if not db.get_notebook(notebook_id):
        raise HTTPException(status_code=404, detail="노트북을 찾을 수 없습니다.")
    return list_folders(db, notebook_id)


@router.post("/api/notebooks/{notebook_id}/folders")
def api_create_folder(
    notebook_id: str,
    body: FolderCreateReq,
    request: Request,
    user: AuthUser = Depends(require_admin),
) -> dict[str, Any]:
    db: Database = request.app.state.db
    if not db.get_notebook(notebook_id):
        raise HTTPException(status_code=404, detail="노트북을 찾을 수 없습니다.")
    try:
        folder = create_folder(
            db=db,
            notebook_id=notebook_id,
            name=body.name,
            parent_id=body.parent_id,
            recursive_include=body.recursive_include,
            inherit_rules=body.inherit_rules,
            default_category=body.default_category,
            default_priority=body.default_priority,
            auto_pin=body.auto_pin,
            exclude_patterns=body.exclude_patterns,
            max_depth=body.max_depth,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.log_audit(
        "folder_created",
        user.role,
        user.label,
        get_client_ip(request),
        f"라이브러리 폴더 생성: {folder['name']}",
    )
    return folder


@router.put("/api/folders/{folder_id}")
def api_update_folder(
    folder_id: str,
    body: FolderUpdateReq,
    request: Request,
    user: AuthUser = Depends(require_admin),
) -> dict[str, Any]:
    db: Database = request.app.state.db
    try:
        folder = update_folder(
            db=db,
            folder_id=folder_id,
            name=body.name,
            parent_id=body.parent_id,
            recursive_include=body.recursive_include,
            inherit_rules=body.inherit_rules,
            default_category=body.default_category,
            default_priority=body.default_priority,
            clear_default_priority=body.clear_default_priority,
            auto_pin=body.auto_pin,
            clear_auto_pin=body.clear_auto_pin,
            exclude_patterns=body.exclude_patterns,
            max_depth=body.max_depth,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.log_audit(
        "folder_updated",
        user.role,
        user.label,
        get_client_ip(request),
        f"라이브러리 폴더 수정: {folder['name']}",
    )
    return folder


@router.delete("/api/folders/{folder_id}")
def api_delete_folder(
    folder_id: str,
    request: Request,
    mode: str = Query(default="move_to_parent"),
    user: AuthUser = Depends(require_admin),
) -> dict[str, Any]:
    if mode not in {"move_to_parent", "delete_recursive"}:
        raise HTTPException(status_code=400, detail="지원하지 않는 삭제 모드입니다.")
    db: Database = request.app.state.db
    existing = get_folder(db, folder_id)
    if not existing:
        raise HTTPException(status_code=404, detail="폴더를 찾을 수 없습니다.")
    if mode == "delete_recursive":
        auth: PinAuthManager = request.app.state.auth
        auth.verify_admin_pin(request.headers.get("X-Admin-Pin"), get_client_ip(request), user.label)
        create_backup(db.db_path, reason="pre_del_folder")
    try:
        res = delete_folder(db, folder_id, mode=mode)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if mode == "delete_recursive":
        for sp in res.pop("deleted_stored_paths", []) or []:
            try:
                Path(sp).unlink(missing_ok=True)
            except OSError:
                pass
        for did in res.pop("deleted_doc_ids", []) or []:
            try:
                from core.pdf_markdown import delete_document_markdown

                delete_document_markdown(existing["notebook_id"], did)
            except Exception:
                pass
        neural_engine.invalidate_cache(existing["notebook_id"])
        request.app.state.answer_cache.clear()
        if hasattr(request.app.state, "offline_bundle_cache"):
            request.app.state.offline_bundle_cache.pop(existing["notebook_id"], None)
    db.log_audit(
        "folder_deleted",
        user.role,
        user.label,
        get_client_ip(request),
        f"라이브러리 폴더 삭제({mode}): {existing['name']}",
    )
    return res


@router.put("/api/notebooks/{notebook_id}/folders/reorder")
def api_reorder_folders(
    notebook_id: str,
    body: FolderReorderReq,
    request: Request,
    _: AuthUser = Depends(require_admin),
) -> list[dict[str, Any]]:
    db: Database = request.app.state.db
    if not db.get_notebook(notebook_id):
        raise HTTPException(status_code=404, detail="노트북을 찾을 수 없습니다.")
    return reorder_folders(db, notebook_id, body.parent_id, body.ordered_folder_ids)


@router.put("/api/notebooks/{notebook_id}/documents/reorder")
def api_reorder_documents(
    notebook_id: str,
    body: DocumentReorderReq,
    request: Request,
    _: AuthUser = Depends(require_admin),
) -> list[dict[str, Any]]:
    db: Database = request.app.state.db
    if not db.get_notebook(notebook_id):
        raise HTTPException(status_code=404, detail="노트북을 찾을 수 없습니다.")
    return reorder_documents(db, notebook_id, body.ordered_doc_ids)


@router.put("/api/notebooks/{notebook_id}/documents/move")
def api_move_documents(
    notebook_id: str,
    body: DocumentMoveReq,
    request: Request,
    user: AuthUser = Depends(require_admin),
) -> dict[str, Any]:
    db: Database = request.app.state.db
    if not db.get_notebook(notebook_id):
        raise HTTPException(status_code=404, detail="노트북을 찾을 수 없습니다.")
    try:
        res = move_documents_to_folder(
            db=db,
            notebook_id=notebook_id,
            doc_ids=body.doc_ids,
            folder_id=body.folder_id,
            apply_folder_rules=body.apply_folder_rules,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.log_audit(
        "docs_moved",
        user.role,
        user.label,
        get_client_ip(request),
        f"문서 {res['moved']}건 폴더 이동 -> {body.folder_id or '미분류'}",
    )
    return res


@router.get("/api/folders/{folder_id}/documents")
def api_get_folder_documents(
    folder_id: str,
    request: Request,
    notebook_id: str = Query(default=""),
    recursive: bool = Query(default=True),
    max_depth: int = Query(default=0, ge=0, le=20),
    _: AuthUser = Depends(require_user),
) -> list[dict[str, Any]]:
    db: Database = request.app.state.db
    nb_id = notebook_id
    if folder_id not in {"__all__", "__unfiled__"}:
        f = get_folder(db, folder_id)
        if not f:
            raise HTTPException(status_code=404, detail="폴더를 찾을 수 없습니다.")
        nb_id = f["notebook_id"]
    if not nb_id:
        raise HTTPException(status_code=400, detail="notebook_id가 필요합니다.")
    return get_folder_documents(db, nb_id, folder_id, recursive=recursive, max_depth=max_depth)


@router.post("/api/folders/{folder_id}/apply-recursive")
def api_apply_recursive_rules(
    folder_id: str,
    body: ApplyRecursiveReq,
    request: Request,
    user: AuthUser = Depends(require_admin),
) -> dict[str, Any]:
    db: Database = request.app.state.db
    try:
        res = apply_folder_rules_recursively(
            db=db,
            folder_id=folder_id,
            include_subfolders=body.include_subfolders,
            max_depth=body.max_depth,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    db.log_audit(
        "folder_rules_applied",
        user.role,
        user.label,
        get_client_ip(request),
        f"폴더 재귀 규칙 적용: 하위폴더 {res['folders_updated']}개, 문서 {res['docs_updated']}건",
    )
    return res


@router.post("/api/notebooks/{notebook_id}/documents/upload-folder")
async def api_upload_folder_recursive(
    notebook_id: str,
    request: Request,
    files: list[UploadFile] = File(...),
    relative_paths_json: str = Form("[]"),
    base_folder_id: str = Form(""),
    create_subfolders: bool = Form(True),
    max_depth: int = Form(0),
    exclude_patterns: str = Form(""),
    category: str = Form("일반 자료"),
    priority: int = Form(50),
    user: AuthUser = Depends(require_admin),
) -> dict[str, Any]:
    """Recursively import files from a PC folder, mirroring its nested subfolder tree inside the Library."""
    db: Database = request.app.state.db
    if not db.get_notebook(notebook_id):
        raise HTTPException(status_code=404, detail="노트북을 찾을 수 없습니다.")

    clean_base = (base_folder_id or "").strip()
    if clean_base:
        bf = get_folder(db, clean_base)
        if not bf or bf["notebook_id"] != notebook_id:
            raise HTTPException(status_code=400, detail="대상 상위 폴더를 찾을 수 없습니다.")
        if not exclude_patterns and bf.get("exclude_patterns"):
            exclude_patterns = bf["exclude_patterns"]
        if max_depth <= 0 and bf.get("max_depth"):
            max_depth = int(bf["max_depth"])

    try:
        rel_paths = json.loads(relative_paths_json or "[]")
        if not isinstance(rel_paths, list):
            rel_paths = []
    except json.JSONDecodeError:
        rel_paths = []

    tmp_dir = Path(tempfile.mkdtemp(prefix="church_fld_"))
    queued: list[tuple[Path, str, list[str]]] = []
    skipped: list[dict[str, str]] = []

    for idx, uf in enumerate(files):
        raw_rel = str(rel_paths[idx]) if idx < len(rel_paths) and rel_paths[idx] else (uf.filename or f"file_{idx}.pdf")
        norm_rel = raw_rel.replace("\\", "/").strip("/")
        segments = [s.strip() for s in norm_rel.split("/") if s.strip() and s.strip() not in {".", ".."}]
        if not segments:
            continue
        orig_name = Path(segments[-1]).name
        dir_segments = segments[:-1]

        excl, reason = should_exclude_relpath(norm_rel, exclude_patterns=exclude_patterns, max_depth=max_depth)
        if excl:
            skipped.append({"path": norm_rel, "reason": reason})
            continue

        ext = Path(orig_name).suffix.lower()
        if ext not in SUPPORTED_EXTENSIONS:
            skipped.append({"path": norm_rel, "reason": f"미지원 형식({ext or '없음'})"})
            continue

        safe_disk_dir = tmp_dir / f"f_{idx:04d}"
        safe_disk_dir.mkdir(parents=True, exist_ok=True)
        dest = safe_disk_dir / orig_name
        max_upload_bytes = 100 * 1024 * 1024
        total_written = 0
        try:
            with dest.open("wb") as out_f:
                while True:
                    chunk = await uf.read(1024 * 1024)
                    if not chunk:
                        break
                    total_written += len(chunk)
                    if total_written > max_upload_bytes:
                        out_f.close()
                        dest.unlink(missing_ok=True)
                        skipped.append({"path": norm_rel, "reason": "파일 크기 100MB 초과"})
                        total_written = -1
                        break
                    out_f.write(chunk)
        except Exception:
            dest.unlink(missing_ok=True)
            skipped.append({"path": norm_rel, "reason": "파일 저장 실패"})
            continue
        if total_written < 0:
            continue
        queued.append((dest, orig_name, dir_segments))

    if not queued:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise HTTPException(
            status_code=400,
            detail=f"가져올 수 있는 지원 파일이 없습니다. (제외/미지원 {len(skipped)}건)",
        )

    job_id = "job_" + uuid.uuid4().hex[:10]
    db.log_audit(
        "folder_import",
        user.role,
        user.label,
        get_client_ip(request),
        f"PC 폴더 재귀 가져오기 ({len(queued)}건 색인, {len(skipped)}건 제외)",
    )

    job_state: dict[str, Any] = {
        "id": job_id,
        "status": "running",
        "progress": 0,
        "message": f"PC 폴더 재귀 스캔 완료 ({len(queued)}건 색인 시작, {len(skipped)}건 제외)...",
        "documents": [],
        "skipped": skipped[:50],
        "skipped_count": len(skipped),
        "error": "",
    }
    request.app.state.jobs[job_id] = job_state

    def _worker() -> None:
        try:
            all_docs: list[dict[str, Any]] = []
            total_files = len(queued)
            for idx, (path, name, dir_segments) in enumerate(queued):
                base_pct = int((idx / total_files) * 100)
                job_state["progress"] = base_pct
                folder_label = " / ".join(dir_segments) if dir_segments else "루트"
                job_state["message"] = f"[{idx + 1}/{total_files}] ({folder_label}) {name} 파싱 중..."

                target_fid = (
                    ensure_folder_path(db, notebook_id, dir_segments, base_parent_id=clean_base)
                    if (create_subfolders and dir_segments)
                    else clean_base
                )

                def _cb(done: int, total: int, msg: str) -> None:
                    inner_pct = int((done / max(1, total)) * (100 / total_files))
                    job_state["progress"] = min(99, base_pct + inner_pct)
                    job_state["message"] = f"[{idx + 1}/{total_files}] {name}: {msg}"

                ingested = ingest_file(
                    db=db,
                    notebook_id=notebook_id,
                    source_path=path,
                    category=category,
                    priority=priority,
                    progress_cb=_cb,
                )
                doc_ids = [str(d["id"]) for d in ingested if d.get("id")]
                if doc_ids and target_fid:
                    move_documents_to_folder(
                        db=db,
                        notebook_id=notebook_id,
                        doc_ids=doc_ids,
                        folder_id=target_fid,
                        apply_folder_rules=True,
                    )
                all_docs.extend(ingested)

            if neural_engine.is_embed_installed():
                job_state["message"] = "로컬 신경망 벡터 색인 갱신 중..."
                neural_engine.index_notebook_embeddings(db, notebook_id)
            neural_engine.invalidate_cache(notebook_id)
            request.app.state.answer_cache.clear()
            job_state["documents"] = all_docs
            job_state["progress"] = 100
            job_state["status"] = "done"
            job_state["message"] = (
                f"PC 폴더 재귀 가져오기 완료: {len(all_docs)}개 문서 색인"
                + (f" ({len(skipped)}건 제외)" if skipped else "")
            )
        except Exception as exc:
            job_state["status"] = "error"
            job_state["error"] = str(exc)
            job_state["message"] = f"오류 발생: {exc}"
        finally:
            shared_pool.release_thread_conn()
            shutil.rmtree(tmp_dir, ignore_errors=True)

    asyncio.get_running_loop().run_in_executor(None, _worker)
    return {"job_id": job_id, "status": "running", "queued": len(queued), "skipped_count": len(skipped)}
