from __future__ import annotations

import asyncio
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from core.config import (
    DEFAULT_NOTEBOOK_ID,
    DEFAULT_PACK_CATALOG_URL,
    DEFAULT_PACK_RELEASE_TAG,
    DEFAULT_UPDATE_REPO,
    get_packs_dir,
)
from core.database import Database
from core.neural_engine import neural_engine
from server.auth import AuthUser, get_client_ip, require_admin, require_user
from server.pdf_packs import (
    InvalidPackCodeError,
    _load_local_catalog,
    clear_pending_pack_requests,
    create_encrypted_pack_from_pdf,
    download_and_install_pack,
    export_document_to_encrypted_pack,
    fetch_remote_catalog,
    get_pending_pack_requests,
    remove_hosted_pack,
)

router = APIRouter(prefix="/api/packs", tags=["pdf-packs"])


class PackDownloadItem(BaseModel):
    pack_id: str = Field(..., min_length=1, max_length=40)
    code: str = Field(..., min_length=2, max_length=120)


class PackDownloadReq(BaseModel):
    notebook_id: str = Field(default=DEFAULT_NOTEBOOK_ID, max_length=80)
    catalog_url: str = Field(default="", max_length=500)
    items: list[PackDownloadItem] = Field(..., min_length=1, max_length=40)


class PackSettingsReq(BaseModel):
    catalog_url: str = Field(default="", max_length=500)


@router.get("/catalog")
def get_hosted_pack_catalog() -> dict[str, Any]:
    """Serve this PC/server's own hosted encrypted PDF pack catalog (safe metadata only, zero codes)."""
    return _load_local_catalog(get_packs_dir())


@router.get("/files/{filename}")
def download_hosted_pack_file(filename: str) -> FileResponse:
    """Serve a locally hosted encrypted .qapack file."""
    safe = Path(filename).name
    if not safe.endswith(".qapack"):
        raise HTTPException(status_code=404, detail="지원하지 않는 파일 형식입니다.")
    target = get_packs_dir() / safe
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="요청하신 PDF 팩 파일을 찾을 수 없습니다.")
    return FileResponse(path=str(target), media_type="application/octet-stream", filename=safe)


@router.get("/remote-catalog")
async def get_remote_pack_catalog(
    request: Request,
    url: str = "",
    notebook_id: str = DEFAULT_NOTEBOOK_ID,
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    """Fetch remote (or local-hosted) PDF pack catalog and annotate which packs are already installed."""
    if url.strip() and user.role != "admin":
        raise HTTPException(status_code=403, detail="사용자 지정 카탈로그 URL 조회는 관리자만 가능합니다.")
    db: Database = request.app.state.db
    saved_url = (db.get_setting("pdf_pack_catalog_url", "") or "").strip()
    pending = get_pending_pack_requests(db.db_path.parent)
    pending_url = str((pending or {}).get("catalog_url") or "").strip()
    target_url = (url or "").strip() or pending_url or saved_url or DEFAULT_PACK_CATALOG_URL

    try:
        cat = await fetch_remote_catalog(target_url)
    except Exception as exc:
        return {
            "ok": False,
            "error": str(exc),
            "catalog_url": target_url,
            "default_catalog_url": DEFAULT_PACK_CATALOG_URL,
            "packs": [],
            "hosted_packs": _load_local_catalog(get_packs_dir()).get("packs", []),
            "pending_installer_request": pending,
            "gh_available": bool(shutil.which("gh")),
        }

    existing_docs = db.list_documents(notebook_id)
    existing_ids = {str(d["id"]) for d in existing_docs}
    existing_titles = {str(d["title"]).strip() for d in existing_docs}

    packs_out = []
    for p in cat.get("packs", []):
        item = dict(p)
        item["installed"] = (
            str(item.get("doc_id") or "") in existing_ids
            or str(item.get("title") or "").strip() in existing_titles
        )
        packs_out.append(item)

    return {
        "ok": True,
        "catalog_url": cat.get("catalog_url", target_url),
        "default_catalog_url": DEFAULT_PACK_CATALOG_URL,
        "updated_at": cat.get("updated_at", ""),
        "fallback_local": bool(cat.get("fallback_local", False)),
        "warning": str(cat.get("warning") or ""),
        "packs": packs_out,
        "hosted_packs": _load_local_catalog(get_packs_dir()).get("packs", []),
        "pending_installer_request": pending,
        "gh_available": bool(shutil.which("gh")),
    }


@router.put("/settings")
def update_pack_settings(
    body: PackSettingsReq,
    request: Request,
    user: AuthUser = Depends(require_admin),
) -> dict[str, Any]:
    db: Database = request.app.state.db
    clean = body.catalog_url.strip()
    db.set_setting("pdf_pack_catalog_url", clean)
    db.log_audit("settings_updated", user.role, user.label, get_client_ip(request), f"PDF 자료 서버 주소 변경: {clean or '기본 서버'}")
    return {"ok": True, "catalog_url": clean or DEFAULT_PACK_CATALOG_URL}


@router.post("/pending/dismiss")
def dismiss_pending_packs(request: Request, _: AuthUser = Depends(require_user)) -> dict[str, bool]:
    clear_pending_pack_requests(request.app.state.db.db_path.parent)
    return {"ok": True}


@router.post("/download")
async def download_selected_packs(
    body: PackDownloadReq,
    request: Request,
    user: AuthUser = Depends(require_admin),
) -> dict[str, Any]:
    """Start background download + code decryption + instant DB import for selected PDF packs."""
    db: Database = request.app.state.db
    if not db.get_notebook(body.notebook_id):
        raise HTTPException(status_code=404, detail="노트북을 찾을 수 없습니다.")

    saved_url = (db.get_setting("pdf_pack_catalog_url", "") or "").strip()
    target_url = body.catalog_url.strip() or saved_url or DEFAULT_PACK_CATALOG_URL
    try:
        cat = await fetch_remote_catalog(target_url)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    pack_map = {str(p.get("pack_id")): p for p in cat.get("packs", []) if p.get("pack_id")}
    missing = [it.pack_id for it in body.items if it.pack_id not in pack_map]
    if missing:
        raise HTTPException(status_code=404, detail=f"서버 목록에 없는 자료 ID입니다: {', '.join(missing)}")

    job_id = "pack_" + uuid.uuid4().hex[:10]
    job_state: dict[str, Any] = {
        "id": job_id,
        "status": "running",
        "progress": 2,
        "message": f"선택한 {len(body.items)}개 PDF 자료 다운로드 준비 중...",
        "documents": [],
        "results": [],
        "error": "",
    }
    request.app.state.jobs[job_id] = job_state

    async def _runner() -> None:
        total_items = len(body.items)
        results: list[dict[str, Any]] = []
        installed_titles: list[str] = []
        errors: list[str] = []

        for idx, item in enumerate(body.items):
            entry = pack_map[item.pack_id]
            title = str(entry.get("title") or item.pack_id)
            base_pct = int((idx / total_items) * 100)
            span = max(1, int(100 / total_items))

            def _cb(sub_pct: int, msg: str) -> None:
                job_state["progress"] = min(99, base_pct + int((sub_pct / 100.0) * span))
                job_state["message"] = f"[{idx + 1}/{total_items}] {msg}"

            try:
                res = await download_and_install_pack(
                    db,
                    entry,
                    code=item.code,
                    notebook_id=body.notebook_id,
                    progress_cb=_cb,
                )
                results.append({"pack_id": item.pack_id, "title": title, "status": "ok", "result": res})
                installed_titles.append(title)
            except InvalidPackCodeError as exc:
                msg = f"{title}: {exc}"
                results.append({"pack_id": item.pack_id, "title": title, "status": "wrong_code", "error": str(exc)})
                errors.append(msg)
            except Exception as exc:
                msg = f"{title}: {exc}"
                results.append({"pack_id": item.pack_id, "title": title, "status": "error", "error": str(exc)})
                errors.append(msg)

        job_state["results"] = results
        if installed_titles:
            request.app.state.answer_cache.clear()
            neural_engine.invalidate_cache()
            clear_pending_pack_requests(db.db_path.parent)
            request.app.state.events.publish("docs_updated", notebook_id=body.notebook_id, actor_label=user.label)
            db.log_audit(
                "pack_downloaded",
                user.role,
                user.label,
                get_client_ip(request),
                f"코드 다운로드 {len(installed_titles)}건: {', '.join(installed_titles[:4])}",
            )

        if errors and not installed_titles:
            job_state["status"] = "error"
            job_state["progress"] = 100
            job_state["error"] = " / ".join(errors)
            job_state["message"] = errors[0]
        elif errors:
            job_state["status"] = "done"
            job_state["progress"] = 100
            job_state["error"] = " / ".join(errors)
            job_state["message"] = f"{len(installed_titles)}개 설치 완료 · {len(errors)}개 코드/오류 확인 필요"
        else:
            job_state["status"] = "done"
            job_state["progress"] = 100
            job_state["message"] = f"선택한 {len(installed_titles)}개 PDF 자료 설치 완료!"

    asyncio.create_task(_runner())
    return {"ok": True, "job_id": job_id, "status": "running"}


@router.post("/publish")
async def publish_new_pdf_pack(
    request: Request,
    pack_id: str = Form(...),
    code: str = Form(...),
    title: str = Form(default=""),
    category: str = Form(default="일반 자료"),
    priority: int = Form(default=60),
    description: str = Form(default=""),
    doc_id: str = Form(default=""),
    sync_github: bool = Form(default=False),
    file: UploadFile | None = File(default=None),
    user: AuthUser = Depends(require_admin),
) -> dict[str, Any]:
    """Admin/Creator 1-click upload: encrypt any PDF (or existing DB doc) with a code and publish to server."""
    db: Database = request.app.state.db
    packs_dir = get_packs_dir()
    base_url = (
        f"https://github.com/{DEFAULT_UPDATE_REPO}/releases/download/{DEFAULT_PACK_RELEASE_TAG}"
        if sync_github
        else ""
    )

    if sync_github:
        # Preserve existing cloud catalog entries (e.g. a1~a4) so publishing a5 from a clean PC never drops prior packs.
        try:
            remote_cat = await fetch_remote_catalog(DEFAULT_PACK_CATALOG_URL)
            local_cat = _load_local_catalog(packs_dir)
            merged_by_id = {
                str(p.get("pack_id")): p for p in remote_cat.get("packs", []) if p.get("pack_id")
            }
            for lp in local_cat.get("packs", []):
                if lp.get("pack_id"):
                    merged_by_id[str(lp["pack_id"])] = lp
            if merged_by_id:
                from server.pdf_packs import _save_local_catalog

                merged_list = sorted(
                    merged_by_id.values(),
                    key=lambda x: (-int(x.get("priority", 0)), str(x.get("pack_id", ""))),
                )
                _save_local_catalog(packs_dir, {"version": 1, "packs": merged_list})
        except Exception:
            pass

    if file is not None and file.filename:
        if not file.filename.lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail="PDF 파일만 코드 팩으로 발행할 수 있습니다.")
        raw = await file.read()
        with tempfile.TemporaryDirectory(prefix="pack_pub_") as td:
            tmp_pdf = Path(td) / Path(file.filename).name
            tmp_pdf.write_bytes(raw)
            entry = await asyncio.to_thread(
                create_encrypted_pack_from_pdf,
                tmp_pdf,
                pack_id,
                code,
                title=title,
                category=category,
                priority=priority,
                description=description,
                out_dir=packs_dir,
                download_base_url=base_url,
            )
    elif doc_id.strip():
        entry = await asyncio.to_thread(
            export_document_to_encrypted_pack,
            db,
            doc_id.strip(),
            pack_id,
            code,
            title=title,
            category=category,
            priority=priority,
            description=description,
            out_dir=packs_dir,
            download_base_url=base_url,
        )
    else:
        raise HTTPException(status_code=400, detail="업로드할 PDF 파일 또는 내 서고 문서를 선택해 주세요.")

    github_synced = False
    github_msg = ""
    if sync_github:
        gh = shutil.which("gh")
        if not gh:
            github_msg = "로컬 서버 발행 완료 (이 PC에 GitHub CLI가 없어 클라우드 동기화는 건너뛰었습니다)."
        else:
            def _push_gh() -> None:
                files = [packs_dir / "pdf-catalog.json", packs_dir / entry["filename"]]
                chk = subprocess.run([gh, "release", "view", DEFAULT_PACK_RELEASE_TAG, "--repo", DEFAULT_UPDATE_REPO], capture_output=True)
                if chk.returncode != 0:
                    subprocess.run(
                        [
                            gh, "release", "create", DEFAULT_PACK_RELEASE_TAG,
                            "--repo", DEFAULT_UPDATE_REPO,
                            "--title", "암호화 PDF 자료 팩 서버 (pdf-packs)",
                            "--notes", "코드 잠금 암호화 PDF 자료 팩 서버",
                            "--prerelease",
                            *[str(f) for f in files],
                        ],
                        check=True,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                else:
                    subprocess.run(
                        [gh, "release", "upload", DEFAULT_PACK_RELEASE_TAG, "--repo", DEFAULT_UPDATE_REPO, "--clobber", *[str(f) for f in files]],
                        check=True,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )

            try:
                await asyncio.to_thread(_push_gh)
                github_synced = True
                github_msg = "로컬 서버 + 24시간 클라우드 서버(GitHub) 발행 완료!"
            except Exception as exc:
                github_msg = f"로컬 서버 발행 완료 (클라우드 동기화 오류: {exc})"

    db.log_audit(
        "pack_published",
        user.role,
        user.label,
        get_client_ip(request),
        f"팩 발행 {entry['pack_id']} ({entry['title']}) cloud={github_synced}",
    )
    return {
        "ok": True,
        "entry": entry,
        "github_synced": github_synced,
        "message": github_msg or f"'{entry['title']}' ({entry['pack_id']}) 암호화 팩이 서버에 발행되었습니다.",
    }


@router.delete("/hosted/{pack_id}")
def delete_hosted_pack_route(
    pack_id: str,
    request: Request,
    user: AuthUser = Depends(require_admin),
) -> dict[str, bool]:
    ok = remove_hosted_pack(pack_id)
    if not ok:
        raise HTTPException(status_code=404, detail="삭제할 로컬 발행 팩을 찾을 수 없습니다.")
    request.app.state.db.log_audit("pack_deleted", user.role, user.label, get_client_ip(request), f"발행 팩 삭제: {pack_id}")
    return {"ok": True}
