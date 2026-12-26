"""Delta sync (/api/sync), LEXIA Watchtower, Twin-Vault sync, Triple-Context Graph, Annotations & Versions."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from core.config import DEFAULT_NOTEBOOK_ID
from core.database import Database
from core.db_pool import shared_pool
from core.twin_vault import build_triple_context_graph, sync_twin_vault
from server.auth import AuthUser, PinAuthManager, get_client_ip, require_admin, require_user
from server.backup import list_backups
from server.updater import UpdateManager, get_update_public_key_bytes

router = APIRouter(tags=["sync-vault-watchtower"])


class TwinVaultSyncReq(BaseModel):
    notebook_id: str = Field(default=DEFAULT_NOTEBOOK_ID, max_length=80)


class AnnotationUpsertReq(BaseModel):
    annotation_id: str | None = Field(default=None, max_length=64)
    page_no: int = Field(default=1, ge=1, le=5000)
    parent_key: str = Field(default="", max_length=120)
    quote_selector: str = Field(default="", max_length=500)
    bbox: list[float] | None = Field(default=None, max_length=8)
    bbox_json: str | None = Field(default=None, max_length=500)
    color: str = Field(default="brass", max_length=24)
    note: str = Field(default="", max_length=2000)


# ---- Delta Sync (/api/sync) ----
@router.get("/api/sync")
def api_delta_sync(
    request: Request,
    since: int = Query(default=0, ge=0),
    notebook_id: str = Query(default=""),
    limit: int = Query(default=200, ge=1, le=500),
    _: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    db: Database = request.app.state.db
    events = db.list_sync_events(since_seq=since, notebook_id=notebook_id, limit=limit)
    with db.connect() as conn:
        row = conn.execute("SELECT COALESCE(MAX(seq), 0) AS mx FROM sync_log").fetchone()
        latest_seq = int(row["mx"] or 0) if row else 0
    corpus_seq = db.get_corpus_seq(notebook_id) if notebook_id else 0
    return {
        "latest_seq": latest_seq,
        "corpus_seq": corpus_seq,
        "events": events,
    }


# ---- LEXIA Watchtower (5 Security & Integrity Traffic Lights) ----
@router.get("/api/admin/watchtower")
def api_watchtower(
    request: Request,
    _: AuthUser = Depends(require_admin),
) -> dict[str, Any]:
    db: Database = request.app.state.db
    auth: PinAuthManager = request.app.state.auth
    updater: UpdateManager | None = getattr(request.app.state, "updater", None)
    tunnel = getattr(request.app.state, "tunnel", None)

    # 1. PIN status
    using_default_pin = auth.is_using_default_pins()
    pin_light = {
        "id": "pin_changed",
        "title": "접속 PIN 보안",
        "status": "red" if using_default_pin else "green",
        "detail": (
            "기본 PIN(1234 / 0000)이 사용 중입니다. 외부 LAN 연결 전 반드시 변경하세요."
            if using_default_pin
            else "사용자 지정 PIN으로 안전하게 보호되고 있습니다."
        ),
    }

    # 2. Backup verification
    backups = list_backups()
    if not backups:
        backup_light = {
            "id": "backup_verified",
            "title": "자동 백업 상태",
            "status": "red",
            "detail": "생성된 DB 백업이 없습니다. 즉시 백업을 생성하세요.",
            "latest_backup": None,
        }
    else:
        latest = backups[0]
        age_days = 0.0
        try:
            dt = datetime.fromisoformat(str(latest["created_at"]))
            age_days = max(0.0, (datetime.now() - dt).total_seconds() / 86400.0)
        except Exception:
            pass
        b_status = "green" if age_days <= 7.0 else "amber"
        backup_light = {
            "id": "backup_verified",
            "title": "자동 백업 상태",
            "status": b_status,
            "detail": f"최근 백업: {latest['name']} ({round(age_days, 1)}일 전)",
            "latest_backup": latest,
        }

    # 3. Update Ed25519 signature status
    try:
        pk = get_update_public_key_bytes()
        upd_err = updater.state.error if updater else ""
        if upd_err and "서명" in upd_err:
            sig_light = {
                "id": "update_signature_valid",
                "title": "업데이트 서명 검증",
                "status": "red",
                "detail": f"서명 검증 오류 감지: {upd_err}",
            }
        else:
            sig_light = {
                "id": "update_signature_valid",
                "title": "업데이트 서명 검증",
                "status": "green",
                "detail": f"Ed25519 공개키 검증 활성 ({len(pk) * 8}bit, Fail-Closed)",
            }
    except Exception as exc:
        sig_light = {
            "id": "update_signature_valid",
            "title": "업데이트 서명 검증",
            "status": "red",
            "detail": f"공개키 구성 오류: {exc}",
        }

    # 4. Network / LAN / Firewall posture
    lan_opt_in = db.get_setting("lan_opt_in", "0") == "1"
    custom_url = (db.get_setting("custom_public_url", "") or "").strip()
    has_https = bool(custom_url.startswith("https://"))
    if not has_https and tunnel is not None:
        try:
            cf_active = bool(tunnel._cf_proc and tunnel._cf_proc.poll() is None and tunnel._cf_url)
            has_https = cf_active or bool(tunnel.get_tailscale_info().get("funnel_active"))
        except Exception:
            pass
    if lan_opt_in and using_default_pin:
        net_status = "red"
        net_detail = "LAN 허용 상태이나 기본 PIN(1234/0000)이 변경되지 않았습니다."
    elif not lan_opt_in:
        net_status = "green"
        net_detail = "로컬 루프백(127.0.0.1) 전용 바인딩으로 외부 노출이 차단되어 있습니다."
    elif has_https:
        net_status = "green"
        net_detail = "외부 연결 활성 · 사용자 지정 PIN + HTTPS 암호화 터널 보호 중"
    else:
        net_status = "amber"
        net_detail = "내부 Wi-Fi LAN 연결 활성 (HTTPS 터널 미사용)"
    net_light = {
        "id": "network_security",
        "title": "네트워크·LAN 보안",
        "status": net_status,
        "detail": net_detail,
    }

    # 5. SQLite quick_check
    qc_ok = Database._check_sqlite_health(db.db_path) == "ok"
    db_light = {
        "id": "db_integrity",
        "title": "SQLite DB 무결성",
        "status": "green" if qc_ok else "red",
        "detail": "PRAGMA quick_check 정상 (WAL 단일 라이터 활성)" if qc_ok else "DB 무결성 점검 이상 감지",
    }

    lights = [pin_light, backup_light, sig_light, net_light, db_light]
    for lt in lights:
        lt.setdefault("label", lt["title"])
    if any(x["status"] == "red" for x in lights):
        overall = "red"
    elif any(x["status"] == "amber" for x in lights):
        overall = "amber"
    else:
        overall = "green"

    return {
        "ok": True,
        "overall_status": overall,
        "lights": lights,
        "devices_count": len([d for d in auth.list_devices() if not d.get("revoked")]),
    }


# ---- Twin-Vault Bidirectional Sync & Triple-Context Knowledge Graph ----
@router.post("/api/library/twin-vault/sync")
async def api_twin_vault_sync(
    request: Request,
    notebook_id: str = Query(default=""),
    body: TwinVaultSyncReq | None = None,
    user: AuthUser = Depends(require_admin),
) -> dict[str, Any]:
    db: Database = request.app.state.db
    nb_id = (notebook_id or (body.notebook_id if body else "") or DEFAULT_NOTEBOOK_ID).strip()
    if not db.get_notebook(nb_id):
        raise HTTPException(status_code=404, detail="노트북을 찾을 수 없습니다.")

    def _run() -> dict[str, Any]:
        try:
            return sync_twin_vault(db, nb_id)
        finally:
            shared_pool.release_thread_conn()

    res = await asyncio.to_thread(_run)
    if res.get("updated_docs") or res.get("imported_docs"):
        request.app.state.answer_cache.clear()
        if hasattr(request.app.state, "offline_bundle_cache"):
            request.app.state.offline_bundle_cache.pop(nb_id, None)
    db.log_audit(
        "twin_vault_sync",
        user.role,
        user.label,
        get_client_ip(request),
        f"Twin-Vault 동기화: exported={res['exported_docs']}, updated={res['updated_docs']}, imported={res['imported_docs']}",
    )
    return res


@router.get("/api/library/graph")
async def api_library_triple_graph(
    request: Request,
    notebook_id: str = Query(default=DEFAULT_NOTEBOOK_ID),
    doc_id: str = Query(default=""),
    _: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    db: Database = request.app.state.db
    if not db.get_notebook(notebook_id):
        raise HTTPException(status_code=404, detail="노트북을 찾을 수 없습니다.")

    def _run() -> dict[str, Any]:
        try:
            return build_triple_context_graph(db, notebook_id, doc_id=doc_id.strip() or None)
        finally:
            shared_pool.release_thread_conn()

    return await asyncio.to_thread(_run)


# ---- Document Annotations & Version History ----
@router.get("/api/documents/{doc_id}/annotations")
def api_list_annotations(
    doc_id: str,
    request: Request,
    page_no: int | None = Query(default=None, ge=1),
    _: AuthUser = Depends(require_user),
) -> list[dict[str, Any]]:
    db: Database = request.app.state.db
    if not db.get_document(doc_id):
        raise HTTPException(status_code=404, detail="문서를 찾을 수 없습니다.")
    return db.list_annotations(doc_id, page_no=page_no)


@router.post("/api/documents/{doc_id}/annotations")
def api_upsert_annotation(
    doc_id: str,
    body: AnnotationUpsertReq,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    db: Database = request.app.state.db
    doc = db.get_document(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="문서를 찾을 수 없습니다.")
    bbox_vals: list[float] = list(body.bbox or [])
    if not bbox_vals and body.bbox_json:
        try:
            parsed = json.loads(body.bbox_json)
            if isinstance(parsed, list):
                bbox_vals = [float(x) for x in parsed[:8]]
        except Exception:
            bbox_vals = []
    ann = db.upsert_annotation(
        doc_id=doc_id,
        notebook_id=str(doc["notebook_id"]),
        page_no=body.page_no,
        parent_key=body.parent_key,
        quote_selector=body.quote_selector,
        bbox=bbox_vals,
        color=body.color,
        note=body.note,
        owner_id=user.owner_id,
        annotation_id=body.annotation_id,
    )
    return {"ok": True, "annotation": ann}


@router.delete("/api/documents/{doc_id}/annotations")
def api_delete_annotation_query(
    doc_id: str,
    request: Request,
    annotation_id: str = Query(..., min_length=1),
    user: AuthUser = Depends(require_user),
) -> dict[str, bool]:
    db: Database = request.app.state.db
    if not db.get_document(doc_id):
        raise HTTPException(status_code=404, detail="문서를 찾을 수 없습니다.")
    try:
        ok = db.delete_annotation(
            annotation_id,
            owner_id=user.owner_id,
            is_admin=(user.role == "admin"),
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if not ok:
        raise HTTPException(status_code=404, detail="주석을 찾을 수 없습니다.")
    return {"ok": True}


@router.delete("/api/documents/{doc_id}/annotations/{annotation_id}")
def api_delete_annotation(
    doc_id: str,
    annotation_id: str,
    request: Request,
    user: AuthUser = Depends(require_user),
) -> dict[str, bool]:
    db: Database = request.app.state.db
    if not db.get_document(doc_id):
        raise HTTPException(status_code=404, detail="문서를 찾을 수 없습니다.")
    try:
        ok = db.delete_annotation(
            annotation_id,
            owner_id=user.owner_id,
            is_admin=(user.role == "admin"),
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if not ok:
        raise HTTPException(status_code=404, detail="주석을 찾을 수 없습니다.")
    return {"ok": True}


@router.get("/api/documents/{doc_id}/versions")
def api_list_document_versions(
    doc_id: str,
    request: Request,
    _: AuthUser = Depends(require_user),
) -> dict[str, Any]:
    db: Database = request.app.state.db
    if not db.get_document(doc_id):
        raise HTTPException(status_code=404, detail="문서를 찾을 수 없습니다.")
    return {
        "doc_id": doc_id,
        "versions": db.list_document_versions(doc_id),
    }
