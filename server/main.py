from __future__ import annotations

import asyncio
import gzip
import hashlib
import json
import os
import re
import shutil
import tempfile
import time
import urllib.request
import uuid
from collections import OrderedDict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

from fastapi import Body, Depends, FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.gzip import GZipMiddleware

from server.logging_config import configure_logging

from core.config import (
    APP_NAME,
    APP_VERSION,
    DEFAULT_NOTEBOOK_ID,
    DEFAULT_PORT,
    get_base_dir,
    get_downloads_dir,
    get_exports_dir,
    get_resource_dir,
    resolve_stored_path,
)
from core.answer_cache import TwoLayerAnswerCache
from core.church_profile import load_church_profile
from core.database import Database
from core.db_pool import shared_pool
from core.keycite import enrich_citations_with_keycite
from core.quality_rubric import evaluate_deliverable_quality, polish_korean_prose, recursive_refine_text
from core.forms import (
    export_editable_docx,
    export_editable_hwpx,
    export_original_pdf,
    export_table_xlsx,
    render_pdf_page_png,
)
from core.ingest import SUPPORTED_EXTENSIONS, ingest_file, reindex_notebook_v4, replace_document_file
from core.korean_nlp import is_kiwi_available
from core.neural_engine import neural_engine
from core.report import export_qa_report_docx
from core.retriever import build_qa_synthesis_matrix, format_instant_search_answer, retrieve
from core.verifier import build_double_verify_prompt, resolve_hierarchy_conflicts, verify_citations
from server.middleware import register_platform_middleware
from server.routers.health import router as health_router
from server.auth import (
    COOKIE_NAME,
    DEVICE_COOKIE_NAME,
    AuthUser,
    PinAuthManager,
    get_client_ip,
    is_real_non_loopback_lan,
    require_admin,
    require_user,
)
from server.backup import create_backup, ensure_daily_backup, get_backup_path, list_backups, restore_backup
from server.cli_providers import (
    NO_EVIDENCE_MESSAGE,
    NoExternalAIConfiguredError,
    build_grounded_prompt,
    close_shared_http_client,
    detect_cli_providers,
    generate_autofill_structure,
    get_api_providers_status,
    import_initial_ai_config,
    load_ai_config,
    save_ai_api_key,
    stream_cli_with_failover,
    test_ai_connection,
)
from server.discovery import DiscoveryResponder
from server.emergency_kit import router as emergency_kit_router
from server.event_bus import RealtimeEventBus
from server.groups_routes import router as groups_router
from server.lecture_routes import router as lecture_router
from server.library_folder_routes import router as library_folder_router
from server.ollama_manager import OllamaManager
from server.packs_routes import router as packs_router
from server.phase2_routes import router as phase2_router
from server.queue_manager import QueryQueueManager
from server.std_routes import router as std_router
from server.studio_routes import router as studio_router
from server.sync_routes import router as sync_router
from server.tunnel import (
    NetworkTunnelManager,
    download_and_launch_tailscale_installer,
    get_windows_startup_status,
    make_qr_data_uri,
    probe_url_health,
    set_windows_startup_enabled,
)
from server.updater import UpdateManager, get_local_releases_dir, get_updates_dir
from core.lecture_store import LectureStore
from core.meeting_os import MeetingStore
from core.std_store import StandardizationStore


class LoginReq(BaseModel):
    pin: str = Field(..., min_length=1, max_length=64)
    label: str = Field(default="", max_length=40)
    client_id: str = Field(default="", max_length=48)
    device_id: str = Field(default="", max_length=48)
    device_name: str = Field(default="", max_length=60)


class QrPairCreateReq(BaseModel):
    role: str = Field(default="member", max_length=16)
    label: str = Field(default="", max_length=40)
    ttl_seconds: int = Field(default=300, ge=30, le=900)


class QrPairRedeemReq(BaseModel):
    code: str = Field(..., min_length=6, max_length=128)
    device_name: str = Field(default="", max_length=60)
    device_id: str = Field(default="", max_length=48)
    client_id: str = Field(default="", max_length=48)


class PinUpdateReq(BaseModel):
    member_pin: str | None = None
    admin_pin: str | None = None
    revoke_existing: bool = True


class NotebookCreateReq(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    description: str = Field(default="", max_length=300)
    system_rules: str = Field(default="", max_length=4000)


class NotebookUpdateReq(BaseModel):
    name: str | None = None
    description: str | None = None
    system_rules: str | None = None


class ChatStreamReq(BaseModel):
    notebook_id: str = DEFAULT_NOTEBOOK_ID
    session_id: str | None = None
    group_id: str = ""
    query: str = Field(..., min_length=1, max_length=3000)
    doc_ids: list[str] | None = None
    mode: str = Field(default="auto")  # auto | practical | strict | advisory
    instant: bool = False
    double_verify: bool = False
    skip_user_message: bool = False
    provider: str | None = None


class AutofillReq(BaseModel):
    instruction: str = Field(default="", max_length=3000)
    use_cli: bool = True
    profile: dict[str, str] | None = None


class QualityEvaluateReq(BaseModel):
    deliverable_type: str = Field(default="qa", max_length=40)
    payload: dict[str, Any] = Field(default_factory=dict)
    context: dict[str, Any] = Field(default_factory=dict)


class FormRenderDocxReq(BaseModel):
    document_title: str = Field(..., min_length=1, max_length=160)
    fields: list[dict[str, str]] = Field(default_factory=list)
    body_paragraphs: list[str] = Field(default_factory=list)
    date_line: str = Field(default="", max_length=120)
    signer_line: str = Field(default="", max_length=160)
    recipient_line: str = Field(default="", max_length=160)


class FeedbackCreateReq(BaseModel):
    category: str = Field(default="bug")  # bug | ux | feature | doc
    title: str = Field(..., min_length=2, max_length=160)
    description: str = Field(..., min_length=4, max_length=5000)
    device_info: str = Field(default="", max_length=300)
    context_info: str = Field(default="", max_length=500)


class FeedbackUpdateReq(BaseModel):
    status: str | None = None  # open | reviewing | resolved
    creator_note: str | None = Field(default=None, max_length=2000)


class CreatorSettingsReq(BaseModel):
    new_creator_pin: str | None = None
    creator_relay_url: str | None = None
    creator_relay_token_out: str | None = None


class CliSettingsReq(BaseModel):
    connection_mode: str = "auto"  # auto | cli | api
    provider: str = "claude"
    model: str = ""
    api_provider: str = "anthropic"
    api_model: str = ""
    api_base_url: str = ""
    api_key: str | None = None
    clear_api_key: bool = False
    max_concurrent: int = 2
    custom_public_url: str = ""
    cli_failover_enabled: bool = True
    default_double_verify: bool = False
    default_chat_shared: bool = False
    audit_log_enabled: bool = True
    local_auto_login: bool = True
    keep_tray_on_close: bool = False


class AiConnectionTestReq(BaseModel):
    mode: str = "api"  # api | cli
    provider: str = "anthropic"
    api_key: str | None = None
    model: str | None = None
    base_url: str | None = None


class QuickGeminiConnectReq(BaseModel):
    api_key: str = Field(..., min_length=8, max_length=300)
    model: str = Field(default="gemini-2.5-flash", max_length=80)
    connection_mode: str = Field(default="api")  # api | auto


class OllamaModelReq(BaseModel):
    model: str = Field(default="gemma3:4b", min_length=2, max_length=100)


class MarkdownConvertAllReq(BaseModel):
    doc_ids: list[str] = Field(default_factory=list)
    force: bool = False


class StoragePolicyReq(BaseModel):
    compact_markdown_gzip: bool | None = None
    compact_pdf_streams: bool | None = None
    compact_images_webp: bool | None = None
    prune_original_after_index: bool | None = None
    strict_lossless: bool | None = None
    cas_dedup_enabled: bool | None = None
    auto_optimize_enabled: bool | None = None
    auto_optimize_interval_hours: int | None = None
    auto_mirror_on_optimize: bool | None = None
    media_lossless_remux: bool | None = None


class StorageOptimizeReq(BaseModel):
    compact_pdfs: bool = False
    clean_exports_days: int = 7
    compact_db: bool = True


class StoragePruneOriginalsReq(BaseModel):
    notebook_id: str = ""
    doc_ids: list[str] = Field(default_factory=list)


class UpdateSettingsReq(BaseModel):
    channel: str | None = None  # github | custom
    github_repo: str | None = None
    custom_url: str | None = None
    auto_check: bool | None = None
    skipped_version: str | None = None


class UpdateSkipReq(BaseModel):
    version: str = Field(..., min_length=1, max_length=40)


class TunnelActionReq(BaseModel):
    kind: str = "tailscale"
    token: str = ""


class SessionUpdateReq(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=80)
    is_shared: bool | None = None
    group_id: str | None = None


class DocumentLibraryMetaReq(BaseModel):
    is_pinned_default: bool | None = None
    tags: list[str] | None = None


class DocumentMetaUpdateReq(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    category: str | None = Field(default=None, min_length=1, max_length=40)
    priority: int | None = Field(default=None, ge=0, le=100)


class ReportExportReq(BaseModel):
    notebook_name: str = "목포사랑의교회 법규·행정"
    question: str = Field(..., min_length=1, max_length=3000)
    answer: str = Field(..., min_length=1, max_length=30000)
    mode: str = "practical"
    citations: list[dict[str, Any]] = Field(default_factory=list)
    verification: dict[str, Any] | None = None


def _find_apk_path() -> Path | None:
    candidates = [
        get_downloads_dir() / "목포사랑의교회-행정Q&A.apk",
        get_downloads_dir() / "church-search.apk",
        get_base_dir() / "dist" / "목포사랑의교회-행정Q&A.apk",
        get_base_dir() / "dist" / "church-search.apk",
        get_resource_dir() / "dist" / "목포사랑의교회-행정Q&A.apk",
        get_resource_dir() / "dist" / "church-search.apk",
    ]
    for p in candidates:
        if p.exists() and p.stat().st_size > 1024:
            return p
    return None


def _find_frontend_dist() -> Path | None:
    candidates = [
        get_resource_dir() / "frontend" / "dist",
        get_base_dir() / "frontend" / "dist",
    ]
    for p in candidates:
        if (p / "index.html").exists():
            return p
    return None


def create_app(
    db_path: Path | None = None,
    port: int | None = None,
    on_shutdown: Any = None,
    on_show_window: Any = None,
) -> FastAPI:
    active_port = port or int(os.environ.get("CHURCH_SEARCH_PORT", str(DEFAULT_PORT)))

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db = Database(db_path=db_path)
        db.ensure_default_notebook()
        import_initial_ai_config(db, db.db_path.parent)
        ensure_daily_backup(db.db_path)
        auth = PinAuthManager(db)
        max_c = int(db.get_setting("max_concurrent_cli", "2") or "2")
        queue_mgr = QueryQueueManager(max_concurrent=max_c)
        tunnel_mgr = NetworkTunnelManager(port=active_port)
        updater = UpdateManager(port=active_port, on_shutdown=on_shutdown)

        def _discovery_info() -> dict[str, str]:
            custom_url = db.get_setting("custom_public_url", "") or ""
            summary = tunnel_mgr.get_network_summary(custom_public_url=custom_url, apk_available=False, include_qr=False)
            return {
                "lan_url": str(summary.get("lan_url", "")),
                "primary_external_url": str(summary.get("primary_external_url", "")),
            }

        discovery = DiscoveryResponder(port=active_port, info_provider=_discovery_info)
        discovery.start()

        app.state.db = db
        app.state.std_store = StandardizationStore(db_path=db.db_path)
        try:
            app.state.std_store.mark_interrupted_jobs_on_startup()
        except Exception:
            pass
        app.state.lecture_store = LectureStore(db_path=db.db_path)
        app.state.meeting_store = MeetingStore(db_path=db.db_path)
        app.state.auth = auth
        app.state.queue = queue_mgr
        app.state.tunnel = tunnel_mgr
        app.state.updater = updater
        app.state.events = RealtimeEventBus()
        app.state.discovery = discovery
        app.state.ollama = OllamaManager()
        app.state.jobs = OrderedDict()
        app.state.offline_bundle_cache = OrderedDict()
        app.state.answer_cache = TwoLayerAnswerCache(db_path=db.db_path)
        app.state.perf_latencies = deque(maxlen=500)
        app.state.perf_req_count = 0
        app.state.route_metrics = {}
        # Pre-warm Kiwi Korean tokenizer in background so first instant search skips ~1.4s cold start
        import threading
        from core.korean_nlp import get_kiwi
        threading.Thread(target=get_kiwi, name="lexia-kiwi-warmup", daemon=True).start()

        # Lightweight background lossless Smart Vault scheduler (disabled under pytest)
        vault_task: asyncio.Task[None] | None = None
        if not os.environ.get("PYTEST_CURRENT_TEST"):
            async def _auto_vault_scheduler() -> None:
                from datetime import datetime, timezone
                from core.compact_storage import load_storage_policy
                from core.smart_vault import get_smart_vault_status, run_full_smart_vault_optimize

                await asyncio.sleep(180)
                while True:
                    try:
                        pol = load_storage_policy(db)
                        if pol.get("auto_optimize_enabled", True):
                            interval_h = max(1, int(pol.get("auto_optimize_interval_hours") or 24))
                            st = await asyncio.to_thread(get_smart_vault_status, db)
                            last_ts = str((st.get("last_run") or {}).get("finished_at") or "")
                            should_run = not last_ts
                            if last_ts:
                                try:
                                    last_dt = datetime.fromisoformat(last_ts.replace("Z", "+00:00"))
                                    elapsed_h = (datetime.now(timezone.utc) - last_dt.astimezone(timezone.utc)).total_seconds() / 3600.0
                                    should_run = elapsed_h >= interval_h
                                except Exception:
                                    should_run = True
                            if should_run:
                                await asyncio.to_thread(run_full_smart_vault_optimize, db, "scheduled")
                    except asyncio.CancelledError:
                        break
                    except Exception:
                        pass
                    await asyncio.sleep(3600)

            vault_task = asyncio.create_task(_auto_vault_scheduler())

        try:
            yield
        finally:
            if vault_task is not None:
                vault_task.cancel()
                try:
                    await vault_task
                except (asyncio.CancelledError, Exception):
                    pass
            discovery.stop()
            tunnel_mgr.stop_cloudflare_tunnel()
            await close_shared_http_client()
            for _attr in ("std_store", "lecture_store", "meeting_store"):
                _st = getattr(app.state, _attr, None)
                if _st is not None and hasattr(_st, "close_pooled_connections"):
                    _st.close_pooled_connections()
            db.close_pooled_connections()

    logger = configure_logging()
    app = FastAPI(title=APP_NAME, lifespan=lifespan)

    @app.exception_handler(Exception)
    async def global_unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content={"detail": "서버 내부 오류가 발생했습니다. 잠시 후 다시 시도하세요."},
        )
    app.include_router(std_router)
    app.include_router(groups_router)
    app.include_router(packs_router)
    app.include_router(lecture_router)
    app.include_router(library_folder_router)
    app.include_router(phase2_router)
    app.include_router(sync_router)
    app.include_router(emergency_kit_router)
    app.include_router(studio_router)

    # Hardened CORS: reflect only local/LAN/Tailscale-IP origins (never wildcard *.trycloudflare.com / *.ts.net)
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1|192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+|100\.\d+\.\d+\.\d+)(:\d+)?$",
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Admin-Pin",
            "X-Creator-Pin",
            "X-Creator-Token",
            "X-Device-Id",
        ],
    )

    def _is_same_origin_url(source_url: str, request: Request) -> bool:
        try:
            parsed = urlparse(source_url)
        except Exception:
            return False
        src_host = (parsed.hostname or "").lower()
        if not src_host:
            return False
        req_host_hdr = (request.headers.get("host") or request.url.netloc or "").strip().lower()
        req_parsed = urlparse(f"http://{req_host_hdr}") if req_host_hdr else None
        exp_host = (req_parsed.hostname or "").lower() if req_parsed else ""
        exp_port = req_parsed.port if req_parsed else None
        src_port = parsed.port
        if src_host in ("127.0.0.1", "localhost", "::1") and exp_host in ("127.0.0.1", "localhost", "::1"):
            return src_port is None or exp_port is None or src_port == exp_port
        return src_host == exp_host and (src_port == exp_port or (src_port is None and exp_port in (80, 443, None)))

    register_platform_middleware(app, _is_same_origin_url)
    app.include_router(health_router)

    # ---- Native Desktop Window Activation & Worker Lifecycle (loopback only) ----
    @app.post("/api/internal/show-window")
    def internal_show_window(request: Request) -> dict[str, Any]:
        if not _is_direct_loopback(request):
            raise HTTPException(status_code=403, detail="로컬 장치에서만 앱 창을 활성화할 수 있습니다.")
        if on_show_window is None:
            return {"ok": True, "shown": False}
        try:
            shown = bool(on_show_window())
        except Exception:
            shown = False
        return {"ok": True, "shown": shown}

    @app.get("/api/internal/desktop-prefs")
    def internal_desktop_prefs(request: Request) -> dict[str, Any]:
        if not _is_direct_loopback(request):
            raise HTTPException(status_code=403, detail="로컬 장치에서만 조회할 수 있습니다.")
        db: Database = request.app.state.db
        return {
            "ok": True,
            "pid": os.getpid(),
            "keep_tray_on_close": db.get_setting("keep_tray_on_close", "0") == "1",
            "local_auto_login": db.get_setting("local_auto_login", "1") == "1",
        }

    @app.post("/api/internal/shutdown")
    def internal_shutdown(request: Request) -> dict[str, Any]:
        if not _is_direct_loopback(request):
            raise HTTPException(status_code=403, detail="로컬 장치에서만 서버를 종료할 수 있습니다.")
        if on_shutdown is not None:
            import threading

            def _trigger() -> None:
                import time

                time.sleep(0.08)
                try:
                    on_shutdown()
                except Exception as exc:
                    logger.warning("Internal shutdown callback failed: %s", exc)

            threading.Thread(target=_trigger, daemon=True).start()
        return {"ok": True, "shutting_down": on_shutdown is not None}

    def _is_direct_loopback(request: Request) -> bool:
        """Return True ONLY for direct local-PC requests (never via reverse proxy, tunnel, LAN, or DNS rebinding)."""
        host = ((request.client.host if request.client else "") or "").strip().lower()
        if host not in ("127.0.0.1", "::1", "localhost"):
            return False
        for hdr in ("x-forwarded-for", "x-forwarded-host", "cf-connecting-ip", "true-client-ip"):
            if request.headers.get(hdr):
                return False
        hdr_host = (request.headers.get("host") or "").strip().lower()
        if hdr_host:
            parsed_host = urlparse(f"http://{hdr_host}").hostname or ""
            if parsed_host not in ("127.0.0.1", "localhost", "::1"):
                return False
        origin = (request.headers.get("origin") or "").strip()
        if origin:
            origin_host = (urlparse(origin).hostname or "").lower()
            if origin_host not in ("127.0.0.1", "localhost", "::1"):
                return False
        return True

    # ---- Auth, QR 1-Time Pairing, Device Sessions & Short-lived File Tickets ----
    @app.post("/api/auth/login")
    def login(body: LoginReq, request: Request, response: Response) -> dict[str, Any]:
        auth: PinAuthManager = request.app.state.auth
        db: Database = request.app.state.db
        if is_real_non_loopback_lan(request) and auth.is_using_default_pins():
            raise HTTPException(
                status_code=403,
                detail="외부 LAN 접속 전에 기본 PIN(1234/0000)을 반드시 변경해야 합니다.",
            )
        ip = get_client_ip(request)
        user = auth.authenticate_pin(body.pin, client_ip=ip, label=body.label, client_id=body.client_id)
        db.upsert_member(user.owner_id, user.label, user.role)
        req_dev_id = (
            body.device_id
            or request.headers.get("X-Device-Id")
            or request.cookies.get(DEVICE_COOKIE_NAME)
            or ""
        )
        sid, dev_id = auth.register_device_session(
            user,
            device_id=req_dev_id,
            device_name=body.device_name or user.label,
        )
        token = auth.issue_token(user)
        is_https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
        auth.set_cookie(response, token, is_https=is_https)
        auth.set_device_cookie(response, dev_id, is_https=is_https)
        response.delete_cookie("church_local_locked", path="/")
        return {
            "ok": True,
            "role": user.role,
            "label": user.label,
            "owner_id": user.owner_id,
            "device_id": dev_id,
            "session_id": sid,
            "can_create_group": db.can_user_create_group(user.owner_id, user.role),
            "is_default_pin": auth.is_using_default_pins() if user.role == "admin" else False,
            "token": token,
        }

    @app.post("/api/auth/logout")
    def logout(request: Request, response: Response) -> dict[str, bool]:
        auth: PinAuthManager = request.app.state.auth
        cur_user = auth.get_user_from_request(request)
        if cur_user and cur_user.session_id:
            auth.logout_session(cur_user.session_id)
        auth.clear_cookie(response)
        response.headers["X-Lexia-Wipe-Offline"] = "1"
        if _is_direct_loopback(request):
            response.set_cookie(
                key="church_local_locked",
                value="1",
                httponly=True,
                samesite="lax",
                path="/",
            )
        return {"ok": True}

    @app.get("/api/auth/me")
    def auth_me(request: Request, response: Response) -> dict[str, Any]:
        auth: PinAuthManager = request.app.state.auth
        db: Database = request.app.state.db
        user = auth.get_user_from_request(request)
        is_loopback = _is_direct_loopback(request)
        local_auto = db.get_setting("local_auto_login", "1") == "1"

        if not user:
            if is_loopback and local_auto and request.cookies.get("church_local_locked") != "1":
                dev_id = request.cookies.get(DEVICE_COOKIE_NAME) or "dev_local_pc"
                user = AuthUser(
                    role="admin",
                    label="내 PC",
                    owner_id="local_pc_owner",
                    device_id=dev_id,
                )
                db.upsert_member(user.owner_id, user.label, user.role)
                token = auth.issue_token(user)
                is_https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
                auth.set_cookie(response, token, is_https=is_https)
                auth.set_device_cookie(response, dev_id, is_https=is_https)
                return {
                    "authenticated": True,
                    "role": user.role,
                    "label": user.label,
                    "owner_id": user.owner_id,
                    "device_id": dev_id,
                    "can_create_group": True,
                    "is_default_pin": False,
                    "local_auto_login": True,
                    "default_double_verify": db.get_setting("default_double_verify", "0") == "1",
                    "token": token,
                }
            if getattr(request.state, "wipe_offline", False):
                response.headers["X-Lexia-Wipe-Offline"] = "1"
            return {"authenticated": False}

        db.upsert_member(user.owner_id, user.label, user.role)
        suppress_default_pin_nag = is_loopback and local_auto
        auth_hdr = request.headers.get("Authorization", "")
        active_tok = auth_hdr[7:].strip() if auth_hdr.lower().startswith("bearer ") else auth.issue_token(user)
        return {
            "authenticated": True,
            "role": user.role,
            "label": user.label,
            "owner_id": user.owner_id,
            "device_id": user.device_id,
            "can_create_group": db.can_user_create_group(user.owner_id, user.role),
            "is_default_pin": False if suppress_default_pin_nag else (auth.is_using_default_pins() if user.role == "admin" else False),
            "local_auto_login": is_loopback and local_auto,
            "default_double_verify": db.get_setting("default_double_verify", "0") == "1",
            "token": active_tok,
        }

    @app.post("/api/auth/qr-pair/create")
    def qr_pair_create(
        request: Request,
        body: QrPairCreateReq | None = None,
    ) -> dict[str, Any]:
        auth: PinAuthManager = request.app.state.auth
        db: Database = request.app.state.db
        user = auth.get_user_from_request(request)
        if not _is_direct_loopback(request):
            if not user:
                raise HTTPException(status_code=401, detail="PIN/비밀번호 로그인이 필요합니다.")
            if user.role != "admin":
                raise HTTPException(status_code=403, detail="관리자만 1회용 QR 페어링 코드를 발급할 수 있습니다.")
        req_body = body or QrPairCreateReq()
        tok = auth.create_qr_pairing_token(
            role=req_body.role,
            label=req_body.label,
            created_by=user.label if user else "내 PC",
            ttl_seconds=req_body.ttl_seconds,
        )
        tunnel: NetworkTunnelManager = request.app.state.tunnel
        custom_url = db.get_setting("custom_public_url", "") or ""
        saved_lan = db.get_setting("preferred_lan_ip", "") or ""
        summary = tunnel.get_network_summary(
            custom_public_url=custom_url,
            apk_available=False,
            preferred_lan_ip=saved_lan,
            include_qr=False,
        )
        base_url = str(summary.get("primary_external_url") or summary.get("lan_url") or request.base_url).rstrip("/")
        pair_url = f"{base_url}/connect?pair={quote(tok['code'], safe='')}"
        db.log_audit(
            "qr_pair_created",
            user.role if user else "admin",
            user.label if user else "내 PC",
            get_client_ip(request),
            f"1회용 QR 페어링 코드 발급 ({tok['role']})",
        )
        qr_uri = make_qr_data_uri(pair_url)
        return {
            "ok": True,
            **tok,
            "pair_url": pair_url,
            "qr_url": pair_url,
            "qr_data_url": qr_uri,
            "qr_data_uri": qr_uri,
        }

    @app.post("/api/auth/qr-pair/redeem")
    def qr_pair_redeem(
        body: QrPairRedeemReq,
        request: Request,
        response: Response,
    ) -> dict[str, Any]:
        auth: PinAuthManager = request.app.state.auth
        db: Database = request.app.state.db
        ip = get_client_ip(request)
        req_dev_id = body.device_id or body.client_id or request.headers.get("X-Device-Id") or ""
        user, sid, dev_id = auth.redeem_qr_pairing_token(
            body.code,
            client_ip=ip,
            device_name=body.device_name,
            device_id=req_dev_id,
        )
        token = auth.issue_token(user)
        is_https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
        auth.set_cookie(response, token, is_https=is_https)
        auth.set_device_cookie(response, dev_id, is_https=is_https)
        return {
            "ok": True,
            "role": user.role,
            "label": user.label,
            "owner_id": user.owner_id,
            "device_id": dev_id,
            "session_id": sid,
            "can_create_group": db.can_user_create_group(user.owner_id, user.role),
            "token": token,
        }

    @app.get("/api/auth/devices")
    def list_auth_devices(request: Request, _: AuthUser = Depends(require_admin)) -> dict[str, Any]:
        auth: PinAuthManager = request.app.state.auth
        return {"devices": auth.list_devices()}

    @app.delete("/api/auth/devices/{device_id}")
    def revoke_auth_device(
        device_id: str,
        request: Request,
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        auth: PinAuthManager = request.app.state.auth
        db: Database = request.app.state.db
        cnt = auth.revoke_device(device_id)
        if cnt == 0:
            raise HTTPException(status_code=404, detail="해당 기기 세션을 찾을 수 없거나 이미 해지되었습니다.")
        db.log_audit("device_revoked", user.role, user.label, get_client_ip(request), f"기기 접근 해지: {device_id}")
        return {"ok": True, "device_id": device_id, "revoked": True, "revoked_count": cnt}

    @app.post("/api/auth/ticket")
    def issue_ticket(request: Request, user: AuthUser = Depends(require_user)) -> dict[str, Any]:
        auth: PinAuthManager = request.app.state.auth
        return {"ticket": auth.issue_file_ticket(user), "expires_in": 120}

    @app.put("/api/admin/pins")
    def update_pins(
        body: PinUpdateReq,
        request: Request,
        response: Response,
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        auth: PinAuthManager = request.app.state.auth
        db: Database = request.app.state.db
        auth.update_pins(
            member_pin=body.member_pin,
            admin_pin=body.admin_pin,
            revoke_existing=body.revoke_existing,
        )
        db.log_audit("pin_updated", user.role, user.label, get_client_ip(request), "PIN/비밀번호 변경 및 기존 세션 정리")
        # Re-issue fresh session token for the current admin so they stay signed in seamlessly
        fresh = auth.issue_token(user)
        is_https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
        auth.set_cookie(response, fresh, is_https=is_https)
        return {"ok": True, "token": fresh, "is_default_pin": auth.is_using_default_pins()}

    @app.post("/api/admin/revoke-sessions")
    def revoke_sessions(
        request: Request,
        response: Response,
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        auth: PinAuthManager = request.app.state.auth
        db: Database = request.app.state.db
        ver = auth.revoke_all_sessions()
        db.log_audit("sessions_revoked", user.role, user.label, get_client_ip(request), f"전체 기기 로그아웃 (v{ver})")
        fresh = auth.issue_token(user)
        is_https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
        auth.set_cookie(response, fresh, is_https=is_https)
        return {"ok": True, "token": fresh, "token_version": ver}

    # ---- Notebooks ----
    @app.get("/api/notebooks")
    def list_notebooks(request: Request, _: AuthUser = Depends(require_user)) -> list[dict[str, Any]]:
        return request.app.state.db.list_notebooks()

    @app.post("/api/notebooks")
    def create_notebook(
        body: NotebookCreateReq,
        request: Request,
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        db: Database = request.app.state.db
        slug = re.sub(r"[^a-z0-9가-힣]+", "-", body.name.lower()).strip("-")[:24]
        nb_id = f"nb-{slug or 'custom'}-{uuid.uuid4().hex[:6]}"
        nb = db.create_notebook(
            notebook_id=nb_id,
            name=body.name.strip(),
            description=body.description.strip(),
            system_rules=body.system_rules.strip(),
        )
        db.log_audit("notebook_created", user.role, user.label, get_client_ip(request), f"노트북 생성: {nb['name']}")
        return nb

    @app.put("/api/notebooks/{notebook_id}")
    def update_notebook(
        notebook_id: str,
        body: NotebookUpdateReq,
        request: Request,
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        db: Database = request.app.state.db
        nb = db.update_notebook(
            notebook_id=notebook_id,
            name=body.name,
            description=body.description,
            system_rules=body.system_rules,
        )
        if not nb:
            raise HTTPException(status_code=404, detail="노트북을 찾을 수 없습니다.")
        request.app.state.answer_cache.clear()
        request.app.state.offline_bundle_cache.pop(notebook_id, None)
        db.log_audit("notebook_updated", user.role, user.label, get_client_ip(request), f"노트북 규칙 수정: {nb['name']}")
        return nb

    @app.delete("/api/notebooks/{notebook_id}")
    def delete_notebook(
        notebook_id: str,
        request: Request,
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, bool]:
        if notebook_id == DEFAULT_NOTEBOOK_ID:
            raise HTTPException(status_code=400, detail="기본 노트북은 삭제할 수 없습니다.")
        auth: PinAuthManager = request.app.state.auth
        auth.verify_admin_pin(request.headers.get("X-Admin-Pin"), get_client_ip(request), user.label)
        db: Database = request.app.state.db
        create_backup(db.db_path, reason="pre_del_nb")
        ok = db.delete_notebook(notebook_id)
        if not ok:
            raise HTTPException(status_code=404, detail="노트북을 찾을 수 없습니다.")
        db.log_audit("notebook_deleted", user.role, user.label, get_client_ip(request), f"노트북 삭제: {notebook_id}")
        return {"ok": True}

    # ---- Documents ----
    @app.get("/api/notebooks/{notebook_id}/documents")
    def list_documents(notebook_id: str, request: Request, _: AuthUser = Depends(require_user)) -> list[dict[str, Any]]:
        return request.app.state.db.list_documents(notebook_id)

    @app.get("/api/notebooks/{notebook_id}/offline-bundle")
    def get_offline_bundle(notebook_id: str, request: Request, _: AuthUser = Depends(require_user)) -> Response:
        db: Database = request.app.state.db
        # Fast 0.2ms fingerprint for ETag + in-memory gzip cache (avoids repeated 919p JSON serialization)
        with db.connect() as conn:
            nb_row = conn.execute("SELECT updated_at FROM notebooks WHERE id = ?", (notebook_id,)).fetchone()
            if not nb_row:
                raise HTTPException(status_code=404, detail="노트북을 찾을 수 없습니다.")
            d_stat = conn.execute(
                "SELECT COUNT(*) AS cnt, COALESCE(SUM(total_chars), 0) AS chars, COALESCE(MAX(created_at), '') AS mx "
                "FROM documents WHERE notebook_id = ? AND status = 'ready'",
                (notebook_id,),
            ).fetchone()
            f_stat = conn.execute(
                "SELECT COUNT(*) AS cnt FROM forms_catalog WHERE notebook_id = ?",
                (notebook_id,),
            ).fetchone()
        etag = f'W/"nb-{notebook_id}-{d_stat["cnt"]}-{d_stat["chars"]}-{d_stat["mx"]}-{f_stat["cnt"]}"'
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers={"ETag": etag, "Cache-Control": "private, max-age=60"})

        cache: dict[str, tuple[str, bytes, bytes]] = getattr(request.app.state, "offline_bundle_cache", {})
        cached = cache.get(notebook_id)
        if cached and cached[0] == etag:
            raw, gz = cached[1], cached[2]
        else:
            bundle = db.export_offline_bundle(notebook_id)
            if not bundle:
                raise HTTPException(status_code=404, detail="노트북을 찾을 수 없습니다.")
            raw = json.dumps(bundle, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            gz = gzip.compress(raw, compresslevel=5)
            cache[notebook_id] = (etag, raw, gz)
            if isinstance(cache, OrderedDict):
                cache.move_to_end(notebook_id)
            while len(cache) > 4:
                if isinstance(cache, OrderedDict):
                    cache.popitem(last=False)
                else:
                    cache.pop(next(iter(cache)), None)
            request.app.state.offline_bundle_cache = cache

        accept_enc = (request.headers.get("accept-encoding") or "").lower()
        if "gzip" in accept_enc:
            return Response(
                content=gz,
                media_type="application/json; charset=utf-8",
                headers={
                    "Content-Encoding": "gzip",
                    "ETag": etag,
                    "Cache-Control": "private, max-age=60",
                    "Vary": "Accept-Encoding",
                },
            )
        return Response(
            content=raw,
            media_type="application/json; charset=utf-8",
            headers={"ETag": etag, "Cache-Control": "private, max-age=60"},
        )

    @app.post("/api/notebooks/{notebook_id}/documents/upload")
    async def upload_documents(
        notebook_id: str,
        request: Request,
        files: list[UploadFile] = File(...),
        category: str = Form("일반 자료"),
        priority: int = Form(50),
        folder_id: str = Form(""),
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        db: Database = request.app.state.db
        if not db.get_notebook(notebook_id):
            raise HTTPException(status_code=404, detail="노트북을 찾을 수 없습니다.")

        max_upload_bytes = 100 * 1024 * 1024
        job_id = "job_" + uuid.uuid4().hex[:10]
        tmp_dir = Path(tempfile.mkdtemp(prefix="church_up_"))
        saved_paths: list[tuple[Path, str]] = []
        try:
            for idx, uf in enumerate(files):
                orig_name = Path(uf.filename or "document.pdf").name
                ext = Path(orig_name).suffix.lower()
                if ext not in SUPPORTED_EXTENSIONS:
                    raise HTTPException(
                        status_code=400,
                        detail=f"지원하지 않는 파일 형식입니다({orig_name}). 지원: {', '.join(sorted(SUPPORTED_EXTENSIONS))}",
                    )
                item_dir = tmp_dir / f"{idx:03d}"
                item_dir.mkdir(parents=True, exist_ok=True)
                dest = item_dir / orig_name
                total_written = 0
                with dest.open("wb") as out_f:
                    while True:
                        chunk = await uf.read(1024 * 1024)
                        if not chunk:
                            break
                        total_written += len(chunk)
                        if total_written > max_upload_bytes:
                            raise HTTPException(
                                status_code=413,
                                detail=f"파일 크기가 제한(100MB)을 초과했습니다: {orig_name}",
                            )
                        out_f.write(chunk)
                saved_paths.append((dest, orig_name))
        except Exception:
            shutil.rmtree(tmp_dir, ignore_errors=True)
            raise

        db.log_audit(
            "doc_upload",
            user.role,
            user.label,
            get_client_ip(request),
            f"파일 업로드 ({len(saved_paths)}건): {', '.join(n for _, n in saved_paths[:3])}",
        )

        job_state: dict[str, Any] = {
            "id": job_id,
            "status": "running",
            "progress": 0,
            "message": f"{len(saved_paths)}개 파일 분석 준비 중...",
            "documents": [],
            "error": "",
        }
        request.app.state.jobs[job_id] = job_state
        while len(request.app.state.jobs) > 100:
            request.app.state.jobs.popitem(last=False)

        def _worker() -> None:
            try:
                all_docs: list[dict[str, Any]] = []
                total_files = len(saved_paths)
                for idx, (path, name) in enumerate(saved_paths):
                    if job_state.get("cancel_requested"):
                        job_state["status"] = "cancelled"
                        job_state["message"] = f"취소됨 ({len(all_docs)}개 문서 완료)"
                        return
                    base_pct = int((idx / total_files) * 100)
                    job_state["progress"] = base_pct
                    job_state["message"] = f"[{idx + 1}/{total_files}] {name} 파싱 및 색인 중..."

                    def _cb(done: int, total: int, msg: str) -> None:
                        if job_state.get("cancel_requested"):
                            raise RuntimeError("사용자 요청으로 색인이 취소되었습니다.")
                        inner_pct = int((done / max(1, total)) * (100 / total_files))
                        job_state["progress"] = min(99, base_pct + inner_pct)
                        job_state["message"] = f"[{idx + 1}/{total_files}] {name}: {msg}"

                    ingested = ingest_file(
                        db=db,
                        notebook_id=notebook_id,
                        source_path=path,
                        title=Path(name).stem,
                        category=category,
                        priority=priority,
                        progress_cb=_cb,
                    )
                    if folder_id.strip():
                        from core.library_folders import move_documents_to_folder

                        doc_ids = [str(d["id"]) for d in ingested if d.get("id")]
                        if doc_ids:
                            try:
                                move_documents_to_folder(
                                    db=db,
                                    notebook_id=notebook_id,
                                    doc_ids=doc_ids,
                                    folder_id=folder_id.strip(),
                                    apply_folder_rules=True,
                                )
                            except ValueError:
                                pass
                    all_docs.extend(ingested)
                if neural_engine.is_embed_installed():
                    job_state["message"] = "로컬 신경망 벡터 색인 갱신 중..."
                    neural_engine.index_notebook_embeddings(db, notebook_id)
                neural_engine.invalidate_cache(notebook_id)
                request.app.state.answer_cache.clear()
                job_state["documents"] = all_docs
                job_state["progress"] = 100
                job_state["status"] = "done"
                job_state["message"] = f"총 {len(all_docs)}개 문서 색인 완료"
            except Exception as exc:
                job_state["status"] = "error"
                job_state["error"] = str(exc)
                job_state["message"] = f"오류 발생: {exc}"
            finally:
                shared_pool.release_thread_conn()
                shutil.rmtree(tmp_dir, ignore_errors=True)

        asyncio.get_running_loop().run_in_executor(None, _worker)
        return {"job_id": job_id, "status": "running"}

    @app.get("/api/jobs/{job_id}")
    def get_job(job_id: str, request: Request, user: AuthUser = Depends(require_user)) -> dict[str, Any]:
        job = request.app.state.jobs.get(job_id)
        if not job:
            std_store: StandardizationStore | None = getattr(request.app.state, "std_store", None)
            if std_store is not None:
                persisted = std_store.get_job_checkpoint(job_id)
                if persisted:
                    return persisted
            raise HTTPException(status_code=404, detail="작업을 찾을 수 없습니다.")
        owner = str(job.get("owner_label") or "")
        if owner and user.role != "admin" and owner != user.label:
            raise HTTPException(status_code=403, detail="해당 작업에 접근 권한이 없습니다.")
        return job

    @app.post("/api/jobs/{job_id}/cancel")
    def cancel_job(job_id: str, request: Request, user: AuthUser = Depends(require_user)) -> dict[str, Any]:
        job = request.app.state.jobs.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="작업을 찾을 수 없습니다.")
        owner = str(job.get("owner_label") or "")
        if owner and user.role != "admin" and owner != user.label:
            raise HTTPException(status_code=403, detail="해당 작업을 취소할 권한이 없습니다.")
        if job.get("status") == "running":
            job["cancel_requested"] = True
            job["message"] = "취소 요청 처리 중..."
        return {
            "ok": True,
            "id": job_id,
            "status": job.get("status"),
            "cancel_requested": bool(job.get("cancel_requested")),
        }

    @app.put("/api/documents/{doc_id}")
    def update_document_meta(
        doc_id: str,
        body: DocumentMetaUpdateReq,
        request: Request,
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        db: Database = request.app.state.db
        doc = db.get_document(doc_id)
        if not doc:
            raise HTTPException(status_code=404, detail="문서를 찾을 수 없습니다.")
        updated = dict(doc)
        if body.title is not None:
            updated["title"] = body.title.strip()
        if body.category is not None:
            updated["category"] = body.category.strip()
        if body.priority is not None:
            updated["priority"] = body.priority
        db.upsert_document(updated)
        request.app.state.answer_cache.clear()
        request.app.state.offline_bundle_cache.pop(updated.get("notebook_id"), None)
        db.log_audit("doc_updated", user.role, user.label, get_client_ip(request), f"문서 정보 수정: {updated['title']}")
        return updated

    @app.post("/api/documents/{doc_id}/replace")
    async def replace_document(
        doc_id: str,
        request: Request,
        file: UploadFile = File(...),
        title: str = Form(""),
        category: str = Form(""),
        priority: int | None = Form(None),
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        db: Database = request.app.state.db
        existing = db.get_document(doc_id)
        if not existing:
            raise HTTPException(status_code=404, detail="문서를 찾을 수 없습니다.")

        orig_name = Path(file.filename or "document.pdf").name
        ext = Path(orig_name).suffix.lower()
        if ext not in SUPPORTED_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail=f"지원하지 않는 파일 형식입니다({orig_name}). 지원: {', '.join(sorted(SUPPORTED_EXTENSIONS))}",
            )

        max_upload_bytes = 100 * 1024 * 1024
        job_id = "job_" + uuid.uuid4().hex[:10]
        tmp_dir = Path(tempfile.mkdtemp(prefix="church_rep_"))
        dest = tmp_dir / orig_name
        total_written = 0
        try:
            with dest.open("wb") as out_f:
                while True:
                    chunk = await file.read(1024 * 1024)
                    if not chunk:
                        break
                    total_written += len(chunk)
                    if total_written > max_upload_bytes:
                        raise HTTPException(
                            status_code=413,
                            detail=f"파일 크기가 제한(100MB)을 초과했습니다: {orig_name}",
                        )
                    out_f.write(chunk)
        except Exception:
            shutil.rmtree(tmp_dir, ignore_errors=True)
            raise
        await asyncio.to_thread(create_backup, db.db_path, reason="pre_update_doc")

        db.log_audit(
            "doc_replaced",
            user.role,
            user.label,
            get_client_ip(request),
            f"문서 파일 교체: {existing['title']} <- {orig_name}",
        )

        job_state: dict[str, Any] = {
            "id": job_id,
            "status": "running",
            "progress": 5,
            "message": f"{orig_name} 업데이트 준비 중...",
            "documents": [],
            "error": "",
        }
        request.app.state.jobs[job_id] = job_state
        while len(request.app.state.jobs) > 100:
            request.app.state.jobs.popitem(last=False)

        def _worker() -> None:
            try:
                def _cb(done: int, total: int, msg: str) -> None:
                    if job_state.get("cancel_requested"):
                        raise RuntimeError("사용자 요청으로 업데이트가 취소되었습니다.")
                    job_state["progress"] = min(98, max(8, int((done / max(1, total)) * 95)))
                    job_state["message"] = f"{orig_name}: {msg}"

                updated_doc = replace_document_file(
                    db=db,
                    doc_id=doc_id,
                    source_path=dest,
                    title=title.strip() or None,
                    category=category.strip() or None,
                    priority=priority,
                    progress_cb=_cb,
                )
                if neural_engine.is_embed_installed():
                    job_state["message"] = "로컬 신경망 벡터 색인 갱신 중..."
                    neural_engine.index_notebook_embeddings(db, existing["notebook_id"])
                neural_engine.invalidate_cache(existing["notebook_id"])
                request.app.state.answer_cache.clear()
                job_state["documents"] = [updated_doc]
                job_state["progress"] = 100
                job_state["status"] = "done"
                job_state["message"] = f"{updated_doc['title']} 업데이트 완료"
            except Exception as exc:
                job_state["status"] = "error"
                job_state["error"] = str(exc)
                job_state["message"] = f"업데이트 오류: {exc}"
            finally:
                shared_pool.release_thread_conn()
                shutil.rmtree(tmp_dir, ignore_errors=True)

        asyncio.get_running_loop().run_in_executor(None, _worker)
        return {"job_id": job_id, "status": "running"}

    @app.delete("/api/documents/{doc_id}")
    def delete_document(
        doc_id: str,
        request: Request,
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, bool]:
        auth: PinAuthManager = request.app.state.auth
        auth.verify_admin_pin(request.headers.get("X-Admin-Pin"), get_client_ip(request), user.label)
        db: Database = request.app.state.db
        doc = db.get_document(doc_id)
        if not doc:
            raise HTTPException(status_code=404, detail="문서를 찾을 수 없습니다.")
        create_backup(db.db_path, reason="pre_del_doc")
        db.delete_document(doc_id)
        neural_engine.invalidate_cache(doc.get("notebook_id"))
        request.app.state.answer_cache.clear()
        request.app.state.offline_bundle_cache.pop(doc.get("notebook_id"), None)
        try:
            from core.lecture_store import get_lecture_exports_dir
            shutil.rmtree(get_lecture_exports_dir() / "page_cache" / doc_id, ignore_errors=True)
        except Exception as exc:
            logger.debug("Failed to clear lecture page cache for %s: %s", doc_id, exc)
        db.log_audit("doc_deleted", user.role, user.label, get_client_ip(request), f"문서 삭제: {doc['title']}")
        try:
            Path(doc["stored_path"]).unlink(missing_ok=True)
        except OSError:
            pass
        try:
            from core.pdf_markdown import delete_document_markdown

            delete_document_markdown(doc.get("notebook_id", ""), doc_id)
        except Exception:
            pass
        return {"ok": True}

    @app.get("/api/documents/{doc_id}/page/{page_no}.png")
    def get_document_page_image(
        doc_id: str,
        page_no: int,
        request: Request,
        dpi: int = 160,
        _: AuthUser = Depends(require_user),
    ) -> Response:
        db: Database = request.app.state.db
        doc = db.get_document(doc_id)
        if not doc:
            raise HTTPException(status_code=404, detail="문서를 찾을 수 없습니다.")
        pdf_path = Path(resolve_stored_path(str(doc.get("stored_path") or ""), doc.get("notebook_id")))
        if pdf_path.suffix.lower() != ".pdf" or not pdf_path.exists():
            raise HTTPException(status_code=400, detail="PDF 문서만 페이지 이미지 미리보기를 지원합니다.")
        png = render_pdf_page_png(pdf_path, page_no=page_no, dpi=min(240, max(90, dpi)))
        import hashlib as _hl
        etag = f'W/"{_hl.sha1(png).hexdigest()[:16]}"'
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers={"ETag": etag, "Cache-Control": "private, max-age=3600"})
        return Response(
            content=png,
            media_type="image/png",
            headers={"ETag": etag, "Cache-Control": "private, max-age=3600"},
        )

    def _build_page_payload(db: Database, doc_id: str, page_no: int) -> dict[str, Any]:
        page = db.get_page_text(doc_id, page_no)
        doc = db.get_document(doc_id)
        if not page or not doc:
            raise HTTPException(status_code=404, detail="페이지를 찾을 수 없습니다.")
        raw_sp = str(doc.get("stored_path") or "").strip()
        has_original = bool(raw_sp and Path(resolve_stored_path(raw_sp, doc.get("notebook_id"))).exists())
        try:
            bboxes = json.loads(page.get("ocr_bboxes_json") or "[]")
            if not isinstance(bboxes, list):
                bboxes = []
        except Exception:
            bboxes = []
        page_offset = int(doc.get("page_offset") or 0)
        kc_map = enrich_citations_with_keycite(
            db,
            str(doc.get("notebook_id") or ""),
            [
                {
                    "id": 0,
                    "doc_id": doc_id,
                    "doc_title": doc["title"],
                    "doc_category": doc.get("category") or "",
                    "doc_priority": int(doc.get("priority") or 50),
                    "content": page.get("text") or "",
                    "parent_key": "",
                    "chunk_type": "clause",
                }
            ],
        )
        return {
            "doc_id": doc_id,
            "doc_title": doc["title"],
            "file_type": doc["file_type"],
            "page_count": doc["page_count"],
            "page_no": page_no,
            "printed_page": str(max(1, page_no - page_offset)) if page_offset else str(page_no),
            "page_offset": page_offset,
            "is_ocr": bool(page["is_ocr"]),
            "has_original": has_original,
            "text": page["text"],
            "bboxes": bboxes,
            "keycite": kc_map.get(0, {}),
        }

    @app.get("/api/documents/{doc_id}/page/{page_no}")
    def get_document_page_detail(
        doc_id: str,
        page_no: int,
        request: Request,
        _: AuthUser = Depends(require_user),
    ) -> dict[str, Any]:
        return _build_page_payload(request.app.state.db, doc_id, page_no)

    @app.get("/api/documents/{doc_id}/page/{page_no}/text")
    def get_document_page_text(
        doc_id: str,
        page_no: int,
        request: Request,
        _: AuthUser = Depends(require_user),
    ) -> dict[str, Any]:
        return _build_page_payload(request.app.state.db, doc_id, page_no)

    # ---- Native PDF -> Markdown (.md) Persistent Archive & Converter ----
    @app.get("/api/documents/{doc_id}/markdown")
    async def get_document_markdown_route(
        doc_id: str,
        request: Request,
        refresh: int = 0,
        _: AuthUser = Depends(require_user),
    ) -> dict[str, Any]:
        from core.pdf_markdown import ensure_document_markdown

        db: Database = request.app.state.db
        try:
            return await asyncio.to_thread(ensure_document_markdown, db, doc_id, bool(refresh))
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/documents/{doc_id}/markdown/download")
    async def download_document_markdown_route(
        doc_id: str,
        request: Request,
        refresh: int = 0,
        _: AuthUser = Depends(require_user),
    ) -> Response:
        from urllib.parse import quote
        from core.pdf_markdown import _safe_md_stem, ensure_document_markdown

        db: Database = request.app.state.db
        try:
            info = await asyncio.to_thread(ensure_document_markdown, db, doc_id, bool(refresh))
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        dl_name = f"{_safe_md_stem(info['title'])}.md"
        return Response(
            content=info["content"].encode("utf-8"),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(dl_name)}"},
        )

    # ---- Ultra-Compact Storage Audit, Policy & Optimizer ----
    @app.get("/api/storage/audit")
    async def get_storage_audit_route(
        request: Request,
        _: AuthUser = Depends(require_user),
    ) -> dict[str, Any]:
        from core.compact_storage import get_storage_audit

        return await asyncio.to_thread(get_storage_audit, request.app.state.db)

    @app.put("/api/storage/policy")
    def update_storage_policy_route(
        body: StoragePolicyReq,
        request: Request,
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        from core.compact_storage import save_storage_policy

        db: Database = request.app.state.db
        policy = save_storage_policy(db, body.model_dump(exclude_none=True))
        db.log_audit("storage_policy", user.role, user.label, get_client_ip(request), f"저장공간 정책 변경: {policy}")
        return {"ok": True, "policy": policy}

    @app.post("/api/storage/optimize")
    async def optimize_storage_route(
        body: StorageOptimizeReq,
        request: Request,
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        from core.compact_storage import optimize_storage

        db: Database = request.app.state.db
        res = await asyncio.to_thread(
            optimize_storage,
            db,
            body.compact_pdfs,
            body.clean_exports_days,
            body.compact_db,
        )
        saved_mb = round(res["saved_bytes"] / (1024 * 1024), 2)
        db.log_audit("storage_optimize", user.role, user.label, get_client_ip(request), f"안전 저장공간 최적화: {saved_mb}MB 절감")
        return res

    @app.get("/api/storage/vault-status")
    async def get_smart_vault_status_route(
        request: Request,
        _: AuthUser = Depends(require_user),
    ) -> dict[str, Any]:
        from core.smart_vault import get_smart_vault_status

        return await asyncio.to_thread(get_smart_vault_status, request.app.state.db)

    @app.post("/api/storage/vault-optimize")
    async def run_smart_vault_optimize_route(
        request: Request,
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        from core.smart_vault import run_full_smart_vault_optimize

        db: Database = request.app.state.db
        res = await asyncio.to_thread(run_full_smart_vault_optimize, db, "manual")
        saved_mb = round(res["total_saved_bytes"] / (1024 * 1024), 2)
        db.log_audit("smart_vault_optimize", user.role, user.label, get_client_ip(request), f"무손실 스마트 볼트 최적화: {saved_mb}MB 절감")
        return res

    @app.post("/api/storage/vault-verify")
    async def verify_smart_vault_route(
        request: Request,
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        from core.smart_vault import verify_vault_integrity

        db: Database = request.app.state.db
        res = await asyncio.to_thread(verify_vault_integrity, db)
        db.log_audit(
            "smart_vault_verify",
            user.role,
            user.label,
            get_client_ip(request),
            f"무결성 검증: {res['valid']}/{res['checked']} 정상 ({res['accelerator']})",
        )
        return res

    @app.post("/api/storage/prune-originals")
    async def prune_originals_route(
        body: StoragePruneOriginalsReq,
        request: Request,
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        from core.compact_storage import get_storage_audit, prune_document_original_to_markdown_only

        auth: PinAuthManager = request.app.state.auth
        auth.verify_admin_pin(request.headers.get("X-Admin-Pin"), get_client_ip(request), user.label)
        db: Database = request.app.state.db
        create_backup(db.db_path, reason="pre_prune_orig")

        target_ids: list[str] = list(body.doc_ids or [])
        if not target_ids and body.notebook_id:
            target_ids = [
                d["id"]
                for d in db.list_documents(body.notebook_id)
                if d.get("status") == "ready" and str(d.get("stored_path") or "").strip()
            ]
        pruned_count = 0
        reclaimed = 0
        errors: list[str] = []
        for did in target_ids:
            try:
                r = await asyncio.to_thread(prune_document_original_to_markdown_only, db, did)
                if r["reclaimed_bytes"] > 0:
                    pruned_count += 1
                    reclaimed += r["reclaimed_bytes"]
            except Exception as exc:
                errors.append(str(exc))

        db.log_audit(
            "storage_prune_originals",
            user.role,
            user.label,
            get_client_ip(request),
            f"원본 비우기(.md.gz 유지): {pruned_count}권, {round(reclaimed / (1024 * 1024), 2)}MB 회수",
        )
        return {
            "ok": True,
            "pruned_count": pruned_count,
            "reclaimed_bytes": reclaimed,
            "errors": errors,
            "audit": await asyncio.to_thread(get_storage_audit, db),
        }

    @app.get("/api/notebooks/{notebook_id}/markdown/status")
    def get_notebook_markdown_status_route(
        notebook_id: str,
        request: Request,
        _: AuthUser = Depends(require_user),
    ) -> dict[str, Any]:
        from core.pdf_markdown import get_notebook_markdown_status

        return get_notebook_markdown_status(request.app.state.db, notebook_id)

    @app.post("/api/notebooks/{notebook_id}/markdown/convert-all")
    async def convert_all_notebook_markdown_route(
        notebook_id: str,
        body: MarkdownConvertAllReq,
        request: Request,
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        from core.pdf_markdown import sync_notebook_markdowns

        db: Database = request.app.state.db
        res = await asyncio.to_thread(
            sync_notebook_markdowns,
            db,
            notebook_id,
            body.doc_ids or None,
            body.force,
        )
        db.log_audit(
            "markdown_convert_all",
            user.role,
            user.label,
            get_client_ip(request),
            f"Markdown 일괄 변환 ({res['converted']}건 신규, {res['skipped']}건 유지, {res['failed']}건 실패)",
        )
        return res

    @app.get("/api/notebooks/{notebook_id}/markdown/export-zip")
    async def export_notebook_markdown_zip_route(
        notebook_id: str,
        request: Request,
        _: AuthUser = Depends(require_user),
    ) -> Response:
        from urllib.parse import quote
        from core.pdf_markdown import _safe_md_stem, build_markdown_export_zip

        db: Database = request.app.state.db
        zip_bytes, count = await asyncio.to_thread(build_markdown_export_zip, db, notebook_id, None)
        nb = db.get_notebook(notebook_id)
        dl_name = f"{_safe_md_stem((nb or {}).get('name') or notebook_id)}_markdown.zip"
        return Response(
            content=zip_bytes,
            media_type="application/zip",
            headers={
                "Content-Disposition": f"attachment; filename*=UTF-8''{quote(dl_name)}",
                "X-Markdown-Count": str(count),
            },
        )

    @app.post("/api/tools/pdf-to-markdown")
    async def standalone_pdf_to_markdown_route(
        request: Request,
        file: UploadFile = File(...),
        save_to_exports: bool = Form(True),
        user: AuthUser = Depends(require_user),
    ) -> dict[str, Any]:
        from core.config import get_exports_dir
        from core.pdf_markdown import _safe_md_stem, convert_pdf_file_to_markdown

        orig_name = Path(file.filename or "document.pdf").name
        if Path(orig_name).suffix.lower() != ".pdf":
            raise HTTPException(status_code=400, detail="PDF(.pdf) 파일만 Markdown으로 변환할 수 있습니다.")

        max_bytes = 50 * 1024 * 1024
        tmp_dir = Path(tempfile.mkdtemp(prefix="pdf2md_"))
        tmp_pdf = tmp_dir / "input.pdf"
        total = 0
        try:
            with tmp_pdf.open("wb") as out_f:
                while True:
                    chunk = await file.read(1024 * 256)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_bytes:
                        raise HTTPException(status_code=413, detail="PDF 파일 크기는 최대 50MB까지 지원합니다.")
                    out_f.write(chunk)
            stem = Path(orig_name).stem or "document"
            md_text, meta = await asyncio.to_thread(convert_pdf_file_to_markdown, tmp_pdf, stem)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

        safe_name = f"{_safe_md_stem(meta['title'])}.md"
        saved_path = ""
        if save_to_exports:
            exp_dir = get_exports_dir() / "markdown"
            exp_dir.mkdir(parents=True, exist_ok=True)
            out_md = exp_dir / safe_name
            out_md.write_text(md_text, encoding="utf-8")
            saved_path = str(out_md)

        db: Database = request.app.state.db
        db.log_audit(
            "pdf_to_markdown",
            user.role,
            user.label,
            get_client_ip(request),
            f"PDF→MD 변환: {orig_name} ({meta['page_count']}쪽)",
        )
        return {
            "ok": True,
            "title": meta["title"],
            "file_name": safe_name,
            "saved_path": saved_path,
            "page_count": meta["page_count"],
            "ocr_pages": meta["ocr_pages"],
            "char_count": meta["char_count"],
            "markdown": md_text,
        }

    # ---- Forms & Tables Vault + AI Autofill ----
    @app.get("/api/notebooks/{notebook_id}/forms")
    def list_forms(
        notebook_id: str,
        request: Request,
        q: str = "",
        _: AuthUser = Depends(require_user),
    ) -> list[dict[str, Any]]:
        return request.app.state.db.list_forms(notebook_id, query=q)

    @app.get("/api/forms/{form_id}/download/{fmt}")
    def download_form(
        form_id: str,
        fmt: str,
        request: Request,
        _: AuthUser = Depends(require_user),
    ) -> FileResponse:
        db: Database = request.app.state.db
        form = db.get_form(form_id)
        if not form:
            raise HTTPException(status_code=404, detail="서식을 찾을 수 없습니다.")
        fmt_low = fmt.lower()
        if fmt_low == "pdf":
            try:
                out = export_original_pdf(form)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            media = "application/pdf"
        elif fmt_low == "docx":
            out = export_editable_docx(form)
            media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        elif fmt_low == "hwpx":
            out = export_editable_hwpx(form)
            media = "application/hwp+zip"
        elif fmt_low == "xlsx":
            out = export_table_xlsx(form)
            media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        else:
            raise HTTPException(status_code=400, detail="지원 형식: pdf, docx, hwpx, xlsx")
        encoded = quote(out.name)
        return FileResponse(
            path=str(out),
            media_type=media,
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded}"},
        )

    @app.post("/api/forms/{form_id}/autofill")
    async def autofill_form(
        form_id: str,
        body: AutofillReq,
        request: Request,
        _: AuthUser = Depends(require_user),
    ) -> dict[str, Any]:
        db: Database = request.app.state.db
        q_mgr: QueryQueueManager = request.app.state.queue
        form = db.get_form(form_id)
        if not form:
            raise HTTPException(status_code=404, detail="서식을 찾을 수 없습니다.")

        ai_cfg = load_ai_config(db)
        provider_id = ai_cfg.cli_provider
        failover_enabled = ai_cfg.failover_enabled
        ticket = "af_" + uuid.uuid4().hex[:8]
        acquired = False
        try:
            if body.use_cli:
                async for st in q_mgr.wait_turn(ticket):
                    if st["stage"] == "acquired":
                        acquired = True
            structured = await generate_autofill_structure(
                provider_id=provider_id,
                form=form,
                user_instruction=body.instruction,
                use_cli=body.use_cli,
                failover_enabled=failover_enabled,
                profile=body.profile,
                ai_config=ai_cfg,
                church_name=str(load_church_profile(db).get("church_name") or "우리 교회"),
            )
            out_docx = export_editable_docx(form, filled_data=structured)
            return {
                "ok": True,
                "filename": out_docx.name,
                "download_url": f"/api/exports/autofill/{quote(out_docx.name)}",
                "structured": structured,
            }
        finally:
            if acquired:
                await q_mgr.release(ticket)

    @app.post("/api/forms/{form_id}/render-docx")
    def render_edited_form_docx(
        form_id: str,
        body: FormRenderDocxReq,
        request: Request,
        _: AuthUser = Depends(require_user),
    ) -> dict[str, Any]:
        """Instant 100% offline DOCX rendering directly from the user's live edited A4 preview."""
        db: Database = request.app.state.db
        form = db.get_form(form_id)
        if not form:
            raise HTTPException(status_code=404, detail="서식을 찾을 수 없습니다.")
        structured = {
            "document_title": body.document_title,
            "fields": body.fields,
            "body_paragraphs": body.body_paragraphs,
            "date_line": body.date_line,
            "signer_line": body.signer_line,
            "recipient_line": body.recipient_line,
        }
        out_docx = export_editable_docx(form, filled_data=structured)
        return {
            "ok": True,
            "filename": out_docx.name,
            "download_url": f"/api/exports/autofill/{quote(out_docx.name)}",
        }

    @app.post("/api/forms/{form_id}/render-hwpx")
    def render_edited_form_hwpx(
        form_id: str,
        body: FormRenderDocxReq,
        request: Request,
        _: AuthUser = Depends(require_user),
    ) -> dict[str, Any]:
        """Instant 100% offline HWPX rendering directly from the user's live edited A4 preview."""
        db: Database = request.app.state.db
        form = db.get_form(form_id)
        if not form:
            raise HTTPException(status_code=404, detail="서식을 찾을 수 없습니다.")
        structured = {
            "document_title": body.document_title,
            "fields": body.fields,
            "body_paragraphs": body.body_paragraphs,
            "date_line": body.date_line,
            "signer_line": body.signer_line,
            "recipient_line": body.recipient_line,
        }
        out_hwpx = export_editable_hwpx(form, filled_data=structured)
        return {
            "ok": True,
            "filename": out_hwpx.name,
            "download_url": f"/api/exports/autofill/{quote(out_hwpx.name)}",
        }

    @app.get("/api/exports/autofill/{filename}")
    def download_autofill_file(
        filename: str,
        request: Request,
        _: AuthUser = Depends(require_user),
    ) -> FileResponse:
        safe_name = Path(filename).name
        target = get_exports_dir() / "autofill" / safe_name
        if not target.exists():
            raise HTTPException(status_code=404, detail="생성된 파일을 찾을 수 없습니다.")
        encoded = quote(safe_name)
        media = (
            "application/hwp+zip"
            if safe_name.lower().endswith(".hwpx")
            else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        )
        return FileResponse(
            path=str(target),
            media_type=media,
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded}"},
        )

    # ---- 1-Click Executive Meeting Report Export (.docx) ----
    @app.post("/api/reports/export-docx")
    def export_report(
        body: ReportExportReq,
        request: Request,
        user: AuthUser = Depends(require_user),
    ) -> dict[str, Any]:
        out = export_qa_report_docx(
            notebook_name=body.notebook_name,
            question=body.question,
            answer=body.answer,
            mode=body.mode,
            citations=body.citations,
            verification=body.verification,
            author_label=user.label,
        )
        return {
            "ok": True,
            "filename": out.name,
            "download_url": f"/api/exports/reports/{quote(out.name)}",
        }

    @app.get("/api/exports/reports/{filename}")
    def download_report_file(
        filename: str,
        request: Request,
        _: AuthUser = Depends(require_user),
    ) -> FileResponse:
        safe_name = Path(filename).name
        target = get_exports_dir() / "reports" / safe_name
        if not target.exists():
            raise HTTPException(status_code=404, detail="보고서 파일을 찾을 수 없습니다.")
        encoded = quote(safe_name)
        return FileResponse(
            path=str(target),
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded}"},
        )

    # ---- Document Library Pin / Tag Metadata ----
    @app.patch("/api/documents/{doc_id}/library")
    def update_document_library_route(
        doc_id: str,
        body: DocumentLibraryMetaReq,
        request: Request,
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        db: Database = request.app.state.db
        updated = db.update_document_library_meta(
            doc_id,
            is_pinned_default=body.is_pinned_default,
            tags=body.tags,
        )
        if not updated:
            raise HTTPException(status_code=404, detail="문서를 찾을 수 없습니다.")
        db.log_audit(
            "doc_library_updated",
            user.role,
            user.label,
            get_client_ip(request),
            f"{updated['title']} 필수고정={updated['is_pinned_default']}",
        )
        return updated

    # ---- Chat Sessions (Private + Group Collaborative + Team-Shared) & Streaming Grounded QA ----
    def _can_access_session(db: Database, sess: dict[str, Any], user: AuthUser) -> bool:
        gid = (sess.get("group_id") or "").strip()
        if user.role == "admin":
            return bool(sess.get("is_shared")) or bool(gid) or sess.get("owner_id", "") in ("", user.owner_id)
        if gid:
            return db.is_group_member(gid, user.owner_id) or sess.get("owner_id", "") == user.owner_id
        return bool(sess.get("is_shared")) or sess.get("owner_id", "") == user.owner_id

    def _can_modify_session(sess: dict[str, Any], user: AuthUser) -> bool:
        if user.role == "admin":
            return True
        return sess.get("owner_id", "") == user.owner_id

    @app.get("/api/notebooks/{notebook_id}/sessions")
    def list_sessions(
        notebook_id: str,
        request: Request,
        user: AuthUser = Depends(require_user),
    ) -> list[dict[str, Any]]:
        return request.app.state.db.list_sessions(
            notebook_id,
            owner_id=user.owner_id,
            is_admin=(user.role == "admin"),
        )

    @app.get("/api/sessions/{session_id}/messages")
    def get_messages(
        session_id: str,
        request: Request,
        user: AuthUser = Depends(require_user),
    ) -> list[dict[str, Any]]:
        db: Database = request.app.state.db
        sess = db.get_session(session_id)
        if not sess:
            raise HTTPException(status_code=404, detail="대화 기록을 찾을 수 없습니다.")
        if not _can_access_session(db, sess, user):
            raise HTTPException(status_code=403, detail="비공개 또는 미참여 그룹 대화에 접근할 권한이 없습니다.")
        return db.get_session_messages(session_id)

    @app.patch("/api/sessions/{session_id}")
    def update_session_route(
        session_id: str,
        body: SessionUpdateReq,
        request: Request,
        user: AuthUser = Depends(require_user),
    ) -> dict[str, Any]:
        db: Database = request.app.state.db
        sess = db.get_session(session_id)
        if not sess:
            raise HTTPException(status_code=404, detail="대화 기록을 찾을 수 없습니다.")
        if not _can_modify_session(sess, user):
            raise HTTPException(status_code=403, detail="본인 대화 또는 관리자만 수정할 수 있습니다.")
        if body.group_id is not None and body.group_id.strip():
            gid = body.group_id.strip()
            if not db.get_group(gid):
                raise HTTPException(status_code=404, detail="선택한 그룹을 찾을 수 없습니다.")
            if user.role != "admin" and not db.is_group_member(gid, user.owner_id):
                raise HTTPException(status_code=403, detail="내가 속한 그룹에만 대화를 공유할 수 있습니다.")
        updated = db.update_session(session_id, title=body.title, is_shared=body.is_shared, group_id=body.group_id)
        if not updated:
            raise HTTPException(status_code=404, detail="대화 기록을 찾을 수 없습니다.")
        request.app.state.events.publish(
            "chat_updated",
            session_id=session_id,
            group_id=updated.get("group_id", ""),
            actor_label=user.label,
        )
        return updated

    @app.delete("/api/sessions/{session_id}")
    def delete_session(
        session_id: str,
        request: Request,
        user: AuthUser = Depends(require_user),
    ) -> dict[str, bool]:
        db: Database = request.app.state.db
        sess = db.get_session(session_id)
        if not sess:
            raise HTTPException(status_code=404, detail="대화 기록을 찾을 수 없습니다.")
        if not _can_modify_session(sess, user):
            raise HTTPException(status_code=403, detail="본인 대화 또는 관리자만 삭제할 수 있습니다.")
        gid = sess.get("group_id", "")
        db.delete_session(session_id)
        request.app.state.events.publish("chat_updated", session_id=session_id, group_id=gid, actor_label=user.label)
        return {"ok": True}

    @app.post("/api/chat/stream")
    async def chat_stream(
        body: ChatStreamReq,
        request: Request,
        user: AuthUser = Depends(require_user),
    ) -> StreamingResponse:
        db: Database = request.app.state.db
        q_mgr: QueryQueueManager = request.app.state.queue
        events: RealtimeEventBus = request.app.state.events

        async def _db_run(fn: Any, *args: Any, **kwargs: Any) -> Any:
            def _wrapped() -> Any:
                try:
                    return fn(*args, **kwargs)
                finally:
                    shared_pool.release_thread_conn()

            return await asyncio.to_thread(_wrapped)

        def _prepare_chat_turn() -> dict[str, Any]:
            nb_row = db.get_notebook(body.notebook_id)
            if not nb_row:
                return {"not_found": True}
            default_shared = db.get_setting("default_chat_shared", "0") == "1"
            sid = body.session_id or ("sess_" + uuid.uuid4().hex[:10])
            existing_sess = db.get_session(sid)
            if existing_sess and not _can_access_session(db, existing_sess, user):
                sid = "sess_" + uuid.uuid4().hex[:10]
                existing_sess = None
            req_group = (body.group_id or "").strip()
            if req_group and user.role != "admin" and not db.is_group_member(req_group, user.owner_id):
                req_group = ""
            active_gid = (existing_sess.get("group_id", "") if existing_sess else req_group) or ""
            db.create_session(
                sid,
                body.notebook_id,
                user_label=user.label,
                title=body.query[:36],
                owner_id=user.owner_id,
                is_shared=(False if active_gid else default_shared),
                group_id=active_gid,
            )
            hist = db.get_session_messages(sid)
            eff_mode = "instant" if body.instant else body.mode
            if not body.skip_user_message:
                db.add_message(
                    sid,
                    "user",
                    body.query,
                    mode=eff_mode,
                    author_label=user.label,
                    author_owner_id=user.owner_id,
                )
            cfg = load_ai_config(db)
            return {
                "not_found": False,
                "nb": nb_row,
                "session_id": sid,
                "active_group_id": active_gid,
                "history": hist,
                "effective_mode": eff_mode,
                "ai_cfg": cfg,
            }

        prep = await _db_run(_prepare_chat_turn)
        if prep.get("not_found"):
            raise HTTPException(status_code=404, detail="노트북을 찾을 수 없습니다.")

        nb = prep["nb"]
        session_id = prep["session_id"]
        active_group_id = prep["active_group_id"]
        history = prep["history"]
        effective_mode = prep["effective_mode"]
        ai_cfg = prep["ai_cfg"]
        events.publish("chat_updated", session_id=session_id, group_id=active_group_id, actor_label=user.label)

        provider_id = body.provider or (
            f"api:{ai_cfg.api_provider}" if ai_cfg.connection_mode == "api" else ai_cfg.cli_provider
        )
        cli_model = ai_cfg.api_model if provider_id.startswith("api:") else ai_cfg.cli_model
        failover_enabled = ai_cfg.failover_enabled
        client_ip = get_client_ip(request)

        def _sse(event: str, payload: dict[str, Any]) -> str:
            return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"

        def _run_retrieval_and_context() -> tuple[Any, dict[tuple[str, int], list[dict[str, Any]]], dict[str, int], dict[int, dict[str, Any]], str]:
            ret = retrieve(db, body.notebook_id, body.query, body.doc_ids, 8, history)
            page_bboxes: dict[tuple[str, int], list[dict[str, Any]]] = {}
            page_offsets: dict[str, int] = {}
            kc_map: dict[int, dict[str, Any]] = {}
            if ret.has_evidence and ret.chunks:
                doc_ids_set = {str(c.get("doc_id") or "") for c in ret.chunks if c.get("doc_id")}
                for did in doc_ids_set:
                    d_meta = db.get_document(did)
                    if d_meta:
                        page_offsets[did] = int(d_meta.get("page_offset") or 0)
                for ch in ret.chunks:
                    did = str(ch.get("doc_id") or "")
                    p_s = int(ch.get("page_start") or 1)
                    p_e = int(ch.get("page_end") or p_s)
                    if did and not any((did, p) in page_bboxes for p in range(p_s, p_e + 1)):
                        for pr in db.get_page_range(did, p_s, p_e):
                            try:
                                bb = json.loads(pr.get("ocr_bboxes_json") or "[]")
                                if isinstance(bb, list):
                                    page_bboxes[(did, int(pr["page_no"]))] = bb
                            except Exception:
                                page_bboxes[(did, int(pr["page_no"]))] = []
                    if isinstance(ch.get("keycite"), dict):
                        kc_map[int(ch["id"])] = ch["keycite"]
                if len(kc_map) < len(ret.chunks):
                    kc_map.update(enrich_citations_with_keycite(db, body.notebook_id, ret.chunks))
            cfp = db.get_corpus_fingerprint(body.notebook_id)
            return ret, page_bboxes, page_offsets, kc_map, cfp

        async def event_gen():
            ticket = "q_" + uuid.uuid4().hex[:8]
            acquired = False
            try:
                yield _sse("meta", {"session_id": session_id, "provider": "local-instant" if body.instant else provider_id})
                yield _sse("status", {"stage": "searching", "message": "선택된 문서에서 근거 조항과 서식을 검색 중..."})

                retrieval, page_bboxes, page_offsets, kc_map, corpus_fp = await _db_run(_run_retrieval_and_context)

                citations = []
                for c in retrieval.chunks:
                    did = str(c["doc_id"])
                    p_s = int(c["page_start"])
                    p_off = int(page_offsets.get(did, 0) or 0)
                    printed_pg = str(max(1, p_s - p_off)) if p_off else str(p_s)
                    full_body = str(c.get("parent_content") or c.get("content") or "")
                    citations.append(
                        {
                            "chunk_id": c["id"],
                            "doc_id": did,
                            "doc_title": c["doc_title"],
                            "doc_category": c["doc_category"],
                            "heading": c["heading"],
                            "section_path": c["section_path"],
                            "page_start": p_s,
                            "page_end": c["page_end"],
                            "printed_page": printed_pg,
                            "excerpt": c["content"][:550],
                            "full_excerpt_len": len(full_body),
                            "score": c["score"],
                            "via_xref": c.get("via_xref", ""),
                            "keycite": kc_map.get(int(c["id"]), c.get("keycite") or {}),
                            "bboxes": page_bboxes.get((did, p_s), [])[:24],
                        }
                    )
                forms_payload = [
                    {
                        "id": f["id"],
                        "doc_id": f["doc_id"],
                        "doc_title": f["doc_title"],
                        "title": f["title"],
                        "category": f["category"],
                        "form_type": f["form_type"],
                        "page_start": f["page_start"],
                        "page_end": f["page_end"],
                        "fields": f["fields"],
                    }
                    for f in retrieval.forms
                ]

                try:
                    _nb_hier = json.loads((nb.get("hierarchy_json") or "[]") if isinstance(nb, dict) else "[]")
                except Exception:
                    _nb_hier = []
                _hier_conflicts = resolve_hierarchy_conflicts(retrieval, _nb_hier)
                _synth_matrix = build_qa_synthesis_matrix(retrieval.chunks, _nb_hier)

                def _emit_evidence(cites: list[dict[str, Any]], frms: list[dict[str, Any]]) -> str:
                    return _sse(
                        "evidence",
                        {
                            "has_evidence": retrieval.has_evidence,
                            "confidence": retrieval.confidence,
                            "citations": cites,
                            "forms": frms,
                            "hierarchy_conflicts": _hier_conflicts,
                            "synthesis_matrix": _synth_matrix,
                            "searched_docs": retrieval.searched_doc_titles,
                            "engine": {
                                "elapsed_ms": retrieval.elapsed_ms,
                                "used_neural_dense": retrieval.used_neural_dense,
                                "used_reranker": retrieval.used_reranker,
                                "xref_hops": retrieval.xref_hops,
                                "followup_rewritten": retrieval.followup_rewritten,
                                "effective_query": retrieval.effective_query,
                            },
                        },
                    )

                # Grounding Gate: block hallucination immediately if no supporting evidence exists
                if not retrieval.has_evidence:
                    yield _emit_evidence(citations, forms_payload)
                    v_empty = {
                        "status": "no_evidence",
                        "verified_count": 0,
                        "unverified_refs": [],
                        "unverified_numbers": [],
                        "claim_ledger": [],
                        "summary": "근거 미발견 차단",
                    }
                    await _db_run(
                        db.add_message,
                        session_id,
                        "assistant",
                        NO_EVIDENCE_MESSAGE,
                        mode=effective_mode,
                        citations=[],
                        forms=[],
                        verification=v_empty,
                        provider="grounding-gate",
                    )
                    await _db_run(db.log_audit, "query_blocked", user.role, user.label, client_ip, f"근거 없음 차단 ({effective_mode})")
                    yield _sse("delta", {"text": NO_EVIDENCE_MESSAGE})
                    yield _sse("verification", v_empty)
                    yield _sse("done", {"has_evidence": False, "provider": "grounding-gate", "verification": v_empty})
                    return

                # Instant Local Search Mode (<50ms, 100% offline, zero LLM wait)
                if body.instant:
                    yield _emit_evidence(citations, forms_payload)
                    instant_md = format_instant_search_answer(body.query, retrieval)
                    v_inst = {
                        "status": "verified",
                        "verified_count": len(citations),
                        "unverified_refs": [],
                        "unverified_numbers": [],
                        "claim_ledger": [],
                        "summary": f"원문 직접 추출 {len(citations)}건 (오프라인 즉시 검색 · {retrieval.elapsed_ms:.0f}ms)",
                    }
                    await _db_run(
                        db.add_message,
                        session_id,
                        "assistant",
                        instant_md,
                        mode="instant",
                        citations=citations,
                        forms=forms_payload,
                        verification=v_inst,
                        provider="local-instant",
                    )
                    events.publish("chat_updated", session_id=session_id, group_id=active_group_id, actor_label=user.label)
                    await _db_run(db.log_audit, "query_instant", user.role, user.label, client_ip, f"즉시 원문 검색 ({len(citations)}건)")
                    yield _sse("delta", {"text": instant_md})
                    yield _sse("verification", v_inst)
                    yield _sse("done", {"has_evidence": True, "provider": "local-instant", "verification": v_inst})
                    return

                # Two-Layer Verified Answer Cache (<15ms exact or semantic hit, zero LLM wait!)
                answer_cache: TwoLayerAnswerCache = request.app.state.answer_cache
                rules_hash = hashlib.sha1((nb.get("system_rules") or "").encode("utf-8")).hexdigest()[:12]
                query_vec = None
                if not retrieval.followup_rewritten:
                    # Check Layer-1 exact cache (<1ms) BEFORE running ONNX embedding encoding
                    cached_ans = answer_cache.get_exact(
                        body.notebook_id,
                        corpus_fp,
                        body.doc_ids,
                        body.mode,
                        body.double_verify,
                        retrieval.effective_query,
                        provider=provider_id,
                        model=cli_model or "",
                        rules_hash=rules_hash,
                    )
                    if cached_ans is None:
                        if neural_engine.is_embed_installed():
                            try:
                                qv = await asyncio.to_thread(neural_engine.encode_texts, [body.query], True)
                                if qv.shape[0] > 0:
                                    query_vec = qv[0]
                            except Exception:
                                query_vec = None
                        cached_ans = answer_cache.get(
                            body.notebook_id,
                            corpus_fp,
                            body.doc_ids,
                            body.mode,
                            body.double_verify,
                            retrieval.effective_query,
                            query_vec=query_vec,
                            provider=provider_id,
                            model=cli_model or "",
                            rules_hash=rules_hash,
                        )
                    if cached_ans:
                        c_text = str(cached_ans["text"])
                        c_ver = dict(cached_ans.get("verification") or {})
                        c_cites = cached_ans.get("citations") if isinstance(cached_ans.get("citations"), list) else citations
                        c_forms = cached_ans.get("forms") if isinstance(cached_ans.get("forms"), list) else forms_payload
                        sem_tag = (
                            f"유사 질문 캐시({cached_ans['semantic_hit']:.2f})"
                            if cached_ans.get("semantic_hit")
                            else "검증 답변 즉시 캐시"
                        )
                        c_ver["summary"] = f"{sem_tag} · {c_ver.get('summary', '근거 검증됨')}"
                        c_ver["cache_hit"] = True
                        c_prov = f"{cached_ans.get('provider', provider_id)} (cache)"
                        await _db_run(
                            db.add_message,
                            session_id,
                            "assistant",
                            c_text,
                            mode=body.mode,
                            citations=c_cites,
                            forms=c_forms,
                            verification=c_ver,
                            provider=c_prov,
                        )
                        events.publish("chat_updated", session_id=session_id, group_id=active_group_id, actor_label=user.label)
                        await _db_run(db.log_audit, "query_cache_hit", user.role, user.label, client_ip, f"모드={body.mode} {sem_tag}")
                        yield _emit_evidence(c_cites, c_forms)
                        yield _sse("status", {"stage": "cache_hit", "message": f"{sem_tag} 적중 — 0.01초 즉시 응답"})
                        yield _sse("delta", {"text": c_text})
                        yield _sse("verification", c_ver)
                        yield _sse("done", {"has_evidence": True, "provider": c_prov, "verification": c_ver})
                        return

                yield _emit_evidence(citations, forms_payload)

                # Enter multi-user CLI worker queue
                async for q_state in q_mgr.wait_turn(ticket):
                    if q_state["stage"] == "queued":
                        yield _sse(
                            "status",
                            {
                                "stage": "queued",
                                "position": q_state["position"],
                                "message": f"다른 팀원의 질문 처리 중 — 대기열 {q_state['position']}번째...",
                            },
                        )
                    elif q_state["stage"] == "acquired":
                        acquired = True

                engine_display = (
                    f"{provider_id[4:].upper()} API"
                    if provider_id.startswith("api:")
                    else f"{provider_id.upper()} CLI"
                )
                yield _sse("status", {"stage": "generating", "message": f"{engine_display}로 근거 기반 답변 생성 중..."})

                prompt = build_grounded_prompt(
                    notebook=nb,
                    query=body.query,
                    retrieval=retrieval,
                    mode=body.mode,
                    history=[{"role": m["role"], "content": m["content"]} for m in history],
                )

                active_provider = provider_id
                switch_queue: list[str] = []

                async def _on_switch(old_p: str, new_p: str) -> None:
                    switch_queue.append(f"{old_p.upper()} 지연/오류 → {new_p.upper()} 자동 전환 중...")

                full_parts: list[str] = []
                offline_fallback_used = False
                local_pc_engine_used = False
                client_aborted = False
                try:
                    async for used_pid, piece in stream_cli_with_failover(
                        provider_id,
                        prompt,
                        model=cli_model or None,
                        failover_enabled=failover_enabled,
                        on_switch=_on_switch,
                        ai_config=ai_cfg,
                    ):
                        while switch_queue:
                            yield _sse("status", {"stage": "failover", "message": switch_queue.pop(0)})
                        active_provider = used_pid
                        if await request.is_disconnected():
                            client_aborted = True
                            break
                        full_parts.append(piece)
                        yield _sse("delta", {"text": piece})
                except NoExternalAIConfiguredError:
                    # First-class 100% local standalone PC engine (zero error banner, zero token cost)
                    local_pc_engine_used = True
                    active_provider = "local-pc-engine"
                    yield _sse(
                        "status",
                        {
                            "stage": "local_pc_engine",
                            "message": f"PC 로컬 내장 엔진으로 원문 조항 {len(citations)}건 즉시 추출 완료 (토큰 0원)",
                        },
                    )
                    instant_md = format_instant_search_answer(body.query, retrieval)
                    full_parts.append(instant_md)
                    yield _sse("delta", {"text": instant_md})
                except Exception:
                    if full_parts:
                        raise
                    # Seamless 100% offline fallback: never break when internet or CLI/API is unavailable
                    offline_fallback_used = True
                    active_provider = "local-offline-fallback"
                    yield _sse(
                        "status",
                        {
                            "stage": "offline_fallback",
                            "message": "오프라인/AI 연결 불가 → PC 내장 즉시 원문 검색으로 자동 전환됨",
                        },
                    )
                    instant_md = (
                        "> **오프라인 원문 검색 자동 전환**: 현재 인터넷 또는 AI 엔진(CLI/API)에 연결할 수 없어, "
                        "PC 내부 색인에서 관련 원문 조항을 즉시 추출했습니다.\n\n"
                        + format_instant_search_answer(body.query, retrieval)
                    )
                    full_parts.append(instant_md)
                    yield _sse("delta", {"text": instant_md})

                if client_aborted:
                    logger.info("Chat stream aborted by client; skipping DB write, verify, and cache.")
                    return

                full_text = "".join(full_parts).strip() or NO_EVIDENCE_MESSAGE
                is_negative = (not offline_fallback_used and not local_pc_engine_used) and (
                    "찾을 수 없습니다" in full_text[:120] or "정보가 없습니다" in full_text[:120]
                )

                # Optional 2-Pass AI Strict Verification against raw RAG excerpts
                double_verified = False
                if (
                    body.double_verify
                    and not is_negative
                    and not offline_fallback_used
                    and not local_pc_engine_used
                    and not await request.is_disconnected()
                ):
                    yield _sse("status", {"stage": "verifying", "message": "이중 원문 재대조 수행 중 (조항·숫자·쪽수 검수)..."})
                    pass1_ver = await asyncio.to_thread(
                        verify_citations, full_text, retrieval, page_bboxes=page_bboxes, page_offsets=page_offsets
                    )
                    pass1_unv = len(pass1_ver.get("unverified_refs") or [])
                    v_prompt = build_double_verify_prompt(body.query, full_text, retrieval)
                    v_parts: list[str] = []
                    try:
                        async for _, v_piece in stream_cli_with_failover(
                            active_provider,
                            v_prompt,
                            model=cli_model or None,
                            failover_enabled=failover_enabled,
                            timeout_sec=120,
                            ai_config=ai_cfg,
                        ):
                            if await request.is_disconnected():
                                client_aborted = True
                                break
                            v_parts.append(v_piece)
                        if client_aborted:
                            logger.info("Chat stream aborted during double verification; skipping persist/cache.")
                            return
                        refined = "".join(v_parts).strip()
                        if len(refined) > 30:
                            pass2_ver = await asyncio.to_thread(
                                verify_citations, refined, retrieval, page_bboxes=page_bboxes, page_offsets=page_offsets
                            )
                            pass2_unv = len(pass2_ver.get("unverified_refs") or [])
                            if pass2_unv <= pass1_unv:
                                full_text = refined
                                double_verified = True
                                yield _sse("replace", {"text": full_text})
                            else:
                                logger.info(
                                    "Double verification pass increased unverified refs (%d -> %d); keeping pass-1 answer.",
                                    pass1_unv,
                                    pass2_unv,
                                )
                    except Exception as exc:
                        logger.warning("Double verification pass failed; keeping initial answer: %s", exc)

                # Deterministic Post-Generation Citation Verifier (with Claim-to-Span Ledger & Bbox)
                if local_pc_engine_used:
                    verification = {
                        "status": "verified",
                        "verified_count": len(citations),
                        "unverified_refs": [],
                        "unverified_numbers": [],
                        "claim_ledger": [],
                        "summary": f"PC 로컬 엔진 원문 추출 {len(citations)}건 (토큰 0원 · {retrieval.elapsed_ms:.0f}ms)",
                    }
                elif offline_fallback_used:
                    verification = {
                        "status": "verified",
                        "verified_count": len(citations),
                        "unverified_refs": [],
                        "unverified_numbers": [],
                        "claim_ledger": [],
                        "summary": f"오프라인 자동 전환 · 원문 직접 추출 {len(citations)}건",
                    }
                elif not is_negative:
                    verification = await asyncio.to_thread(
                        verify_citations,
                        full_text,
                        retrieval,
                        page_bboxes=page_bboxes,
                        page_offsets=page_offsets,
                    )
                else:
                    verification = {
                        "status": "no_evidence",
                        "verified_count": 0,
                        "unverified_refs": [],
                        "unverified_numbers": [],
                        "claim_ledger": [],
                        "summary": "근거 미발견 안내",
                    }
                if double_verified and verification.get("status") == "verified":
                    verification["summary"] = f"이중 원문 대조 완료 · {verification['summary']}"
                verification["double_verified"] = double_verified

                if not is_negative and full_text.strip():
                    polished = await asyncio.to_thread(polish_korean_prose, full_text, kind="qa")
                    if polished != full_text:
                        full_text = polished
                        yield _sse("replace", {"text": full_text})
                    q_report = await asyncio.to_thread(
                        evaluate_deliverable_quality,
                        "qa",
                        {
                            "text": full_text,
                            "citations": citations,
                            "verification": verification,
                        },
                    )
                    if (
                        not offline_fallback_used
                        and not local_pc_engine_used
                        and q_report["overall_score"] < 85.0
                        and not await request.is_disconnected()
                    ):
                        try:
                            ref_text, ref_report = await recursive_refine_text(
                                db,
                                full_text,
                                deliverable_type="qa",
                                context={"citations": citations, "verification": verification},
                                target_score=90.0,
                                max_rounds=1,
                                use_ai=True,
                            )
                            if ref_text != full_text and ref_report["overall_score"] > q_report["overall_score"]:
                                ref_ver = await asyncio.to_thread(
                                    verify_citations,
                                    ref_text,
                                    retrieval,
                                    page_bboxes=page_bboxes,
                                    page_offsets=page_offsets,
                                )
                                if len(ref_ver.get("unverified_refs") or []) <= len(verification.get("unverified_refs") or []):
                                    full_text = ref_text
                                    verification = {
                                        **ref_ver,
                                        "double_verified": double_verified,
                                        **(
                                            {"summary": f"이중 원문 대조 완료 · {ref_ver['summary']}"}
                                            if (double_verified and ref_ver.get("status") == "verified")
                                            else {}
                                        ),
                                    }
                                    q_report = ref_report
                                    yield _sse("replace", {"text": full_text})
                        except Exception as exc:
                            logger.debug("QA recursive_refine_text skipped: %s", exc)
                    verification["quality_score"] = q_report["overall_score"]

                # P0-11: ONLY cache status == "verified" (never cache partial as verified!)
                if (
                    not is_negative
                    and not offline_fallback_used
                    and not local_pc_engine_used
                    and not retrieval.followup_rewritten
                    and verification.get("status") == "verified"
                    and len(full_text) >= 40
                ):
                    answer_cache.put(
                        body.notebook_id,
                        corpus_fp,
                        body.doc_ids,
                        body.mode,
                        body.double_verify,
                        retrieval.effective_query,
                        payload={
                            "text": full_text,
                            "verification": verification,
                            "citations": citations,
                            "forms": forms_payload,
                            "provider": active_provider,
                        },
                        query_vec=query_vec,
                        provider=provider_id,
                        model=cli_model or "",
                        rules_hash=rules_hash,
                    )

                await _db_run(
                    db.add_message,
                    session_id,
                    "assistant",
                    full_text,
                    mode=body.mode,
                    citations=[] if is_negative else citations,
                    forms=[] if is_negative else forms_payload,
                    verification=verification,
                    provider=active_provider,
                )
                events.publish("chat_updated", session_id=session_id, group_id=active_group_id, actor_label=user.label)
                await _db_run(
                    db.log_audit,
                    "query_ai",
                    user.role,
                    user.label,
                    client_ip,
                    f"모드={body.mode} 엔진={active_provider} 검증={verification.get('status')}",
                )
                yield _sse("verification", verification)
                yield _sse(
                    "done",
                    {
                        "has_evidence": not is_negative,
                        "provider": active_provider,
                        "verification": verification,
                        **({"polished_text": full_text} if (not is_negative and full_text.strip()) else {}),
                    },
                )
            except Exception as exc:
                yield _sse("error", {"message": str(exc)})
            finally:
                if acquired:
                    await q_mgr.release(ticket)

        return StreamingResponse(
            event_gen(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    # ---- Admin Settings, CLI/API Engines, Security, Audit Logs & Backups ----
    @app.get("/api/admin/cli")
    def get_cli_settings(request: Request, user: AuthUser = Depends(require_user)) -> dict[str, Any]:
        db: Database = request.app.state.db
        q_mgr: QueryQueueManager = request.app.state.queue
        auth: PinAuthManager = request.app.state.auth
        ai_cfg = load_ai_config(db)
        cli_list = detect_cli_providers()
        providers = [p.__dict__ for p in cli_list]
        api_providers = get_api_providers_status(db)

        avail_cli = [p for p in cli_list if p.available]
        sel_api = next((a for a in api_providers if a["id"] == ai_cfg.api_provider), None)
        if ai_cfg.connection_mode == "api":
            if sel_api and sel_api["configured"]:
                if ai_cfg.api_provider == "gemini_api":
                    active_summary = f"무료 Google Gemini ({ai_cfg.effective_api_model()})"
                elif ai_cfg.api_provider == "openai_compatible" and "11434" in ai_cfg.effective_api_base_url():
                    active_summary = f"로컬 무료 AI · Ollama ({ai_cfg.effective_api_model()})"
                else:
                    active_summary = f"API 직접 연결 · {sel_api['name']} ({ai_cfg.effective_api_model()})"
            else:
                active_summary = "API 직접 연결 (API 키 미입력 — 오프라인 원문 검색 동작 중)"
        elif ai_cfg.connection_mode == "cli":
            if avail_cli:
                sel_c = next((c for c in avail_cli if c.id == ai_cfg.cli_provider), avail_cli[0])
                active_summary = f"구독 CLI · {sel_c.name}"
            else:
                active_summary = "구독 CLI 미감지 (오프라인 원문 검색 동작 중)"
        else:
            if avail_cli:
                sel_c = next((c for c in avail_cli if c.id == ai_cfg.cli_provider), avail_cli[0])
                extra = f" + {sel_api['name']} 백업" if (sel_api and sel_api["has_key"]) else ""
                active_summary = f"자동 모드 · {sel_c.name}{extra}"
            elif sel_api and sel_api["has_key"]:
                active_summary = f"자동 모드 · {sel_api['name']} ({ai_cfg.effective_api_model()})"
            elif ai_cfg.api_provider == "openai_compatible" and (ai_cfg.api_model.strip() or ai_cfg.api_base_url.strip()):
                active_summary = f"로컬 무료 AI · Ollama ({ai_cfg.effective_api_model()})"
            else:
                active_summary = "PC 로컬 내장 엔진 v4.0 (인터넷·토큰 0원 · 완전 오프라인)"

        is_admin = user.role == "admin"
        safe_providers = (
            providers
            if is_admin
            else [{k: v for k, v in p.items() if k != "binary_path"} for p in providers]
        )
        safe_api_providers = (
            api_providers
            if is_admin
            else [{k: v for k, v in a.items() if k not in ("masked_key", "key_preview")} for a in api_providers]
        )
        return {
            "connection_mode": ai_cfg.connection_mode,
            "provider": ai_cfg.cli_provider,
            "model": ai_cfg.cli_model,
            "api_provider": ai_cfg.api_provider,
            "api_model": ai_cfg.api_model,
            "api_base_url": ai_cfg.api_base_url if is_admin else "",
            "active_engine_summary": active_summary,
            "max_concurrent": q_mgr.max_concurrent,
            "custom_public_url": db.get_setting("custom_public_url", "") if is_admin else "",
            "cli_failover_enabled": ai_cfg.failover_enabled,
            "default_double_verify": db.get_setting("default_double_verify", "0") == "1",
            "default_chat_shared": db.get_setting("default_chat_shared", "0") == "1",
            "audit_log_enabled": (db.get_setting("audit_log_enabled", "1") == "1") if is_admin else False,
            "local_auto_login": (db.get_setting("local_auto_login", "1") == "1") if is_admin else False,
            "keep_tray_on_close": (db.get_setting("keep_tray_on_close", "0") == "1") if is_admin else False,
            "is_default_pin": auth.is_using_default_pins() if is_admin else False,
            "queue": q_mgr.status(),
            "providers": safe_providers,
            "api_providers": safe_api_providers,
        }

    @app.put("/api/admin/cli")
    async def update_cli_settings(
        body: CliSettingsReq,
        request: Request,
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        db: Database = request.app.state.db
        q_mgr: QueryQueueManager = request.app.state.queue
        mode = body.connection_mode if body.connection_mode in {"auto", "cli", "api"} else "auto"
        db.set_setting("ai_connection_mode", mode)
        db.set_setting("cli_provider", body.provider)
        db.set_setting("cli_model", body.model.strip())
        db.set_setting("ai_api_provider", body.api_provider)
        db.set_setting("ai_api_model", body.api_model.strip())
        db.set_setting("ai_api_base_url", body.api_base_url.strip())
        if body.clear_api_key:
            save_ai_api_key(db, body.api_provider, "")
        elif body.api_key is not None and body.api_key.strip():
            save_ai_api_key(db, body.api_provider, body.api_key.strip())
        db.set_setting("max_concurrent_cli", str(max(1, min(6, body.max_concurrent))))
        db.set_setting("custom_public_url", body.custom_public_url.strip())
        db.set_setting("cli_failover_enabled", "1" if body.cli_failover_enabled else "0")
        db.set_setting("default_double_verify", "1" if body.default_double_verify else "0")
        db.set_setting("default_chat_shared", "1" if body.default_chat_shared else "0")
        db.set_setting("audit_log_enabled", "1" if body.audit_log_enabled else "0")
        db.set_setting("local_auto_login", "1" if body.local_auto_login else "0")
        db.set_setting("keep_tray_on_close", "1" if body.keep_tray_on_close else "0")
        await q_mgr.set_max_concurrent(body.max_concurrent)
        db.log_audit(
            "settings_updated",
            user.role,
            user.label,
            get_client_ip(request),
            f"방식={mode} CLI={body.provider} API={body.api_provider} 폴백={body.cli_failover_enabled}",
        )
        return {"ok": True}

    @app.post("/api/admin/ai/test")
    async def test_ai_connection_route(
        body: AiConnectionTestReq,
        request: Request,
        _: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        db: Database = request.app.state.db
        ai_cfg = load_ai_config(db)
        override_url = (body.base_url or "").strip().rstrip("/")
        saved_url = (ai_cfg.effective_api_base_url() or "").strip().rstrip("/")
        if override_url and override_url != saved_url and not (body.api_key or "").strip():
            raise HTTPException(
                status_code=400,
                detail="사용자 지정 엔드포인트 테스트 시에는 API 키를 직접 입력해야 합니다.",
            )
        return await test_ai_connection(
            ai_config=ai_cfg,
            mode=body.mode,
            provider_id=body.provider,
            override_api_key=body.api_key,
            override_model=body.model,
            override_base_url=body.base_url,
        )

    @app.post("/api/admin/ai/quick-connect-gemini")
    async def quick_connect_gemini_route(
        body: QuickGeminiConnectReq,
        request: Request,
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        """1-click free Google Gemini API key validation, DPAPI encryption, and activation."""
        db: Database = request.app.state.db
        ai_cfg = load_ai_config(db)
        clean_key = body.api_key.strip()
        clean_model = (body.model or "gemini-2.5-flash").strip() or "gemini-2.5-flash"
        probe = await test_ai_connection(
            ai_config=ai_cfg,
            mode="api",
            provider_id="gemini_api",
            override_api_key=clean_key,
            override_model=clean_model,
        )
        if not probe.get("ok"):
            return {
                "ok": False,
                "message": probe.get("message") or "Gemini API 키 연결에 실패했습니다. 키를 다시 확인해 주세요.",
                "latency_ms": probe.get("latency_ms", 0),
            }
        save_ai_api_key(db, "gemini_api", clean_key)
        conn_mode = body.connection_mode if body.connection_mode in {"api", "auto"} else "api"
        db.set_setting("ai_connection_mode", conn_mode)
        db.set_setting("ai_api_provider", "gemini_api")
        db.set_setting("ai_api_model", clean_model)
        db.set_setting("ai_api_base_url", "")
        db.log_audit(
            "settings_updated",
            user.role,
            user.label,
            get_client_ip(request),
            f"무료 Gemini 1클릭 연결 완료 ({clean_model})",
        )
        return {
            "ok": True,
            "model": clean_model,
            "latency_ms": probe.get("latency_ms", 0),
            "message": f"무료 Google Gemini({clean_model}) 연결 완료! ({probe.get('latency_ms', 0)}ms)",
        }

    @app.get("/api/admin/ollama/status")
    async def get_ollama_status_route(
        request: Request,
        _: AuthUser = Depends(require_user),
    ) -> dict[str, Any]:
        ollama: OllamaManager = request.app.state.ollama
        return await ollama.get_status()

    @app.post("/api/admin/ollama/setup")
    async def setup_ollama_route(
        body: OllamaModelReq,
        request: Request,
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        ollama: OllamaManager = request.app.state.ollama
        db: Database = request.app.state.db
        res = ollama.start_setup(db, body.model)
        db.log_audit(
            "settings_updated",
            user.role,
            user.label,
            get_client_ip(request),
            f"로컬 무료 AI(Ollama) 자동 준비 시작 ({body.model})",
        )
        return res

    @app.post("/api/admin/ollama/activate")
    async def activate_ollama_route(
        body: OllamaModelReq,
        request: Request,
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        ollama: OllamaManager = request.app.state.ollama
        db: Database = request.app.state.db
        running = await ollama.ensure_running(wait_sec=12)
        if not running:
            raise HTTPException(
                status_code=400,
                detail="로컬 Ollama 엔진이 실행 중이지 않습니다. [1클릭 설치·연결]을 눌러 먼저 준비해 주세요.",
            )
        clean_model = body.model.strip()
        ollama.activate_in_db(db, clean_model)
        db.log_audit(
            "settings_updated",
            user.role,
            user.label,
            get_client_ip(request),
            f"로컬 무료 AI(Ollama) 활성화 ({clean_model})",
        )
        return {
            "ok": True,
            "model": clean_model,
            "message": f"로컬 무료 AI({clean_model})로 전환되었습니다. 이제 토큰 비용 0원으로 동작합니다.",
        }

    # ---- Opt-In Auto-Update (GitHub Releases + Custom Feed + Offline Patch ZIP) ----
    @app.get("/api/updates/check")
    async def check_updates_route(
        request: Request,
        force: bool = False,
        _: AuthUser = Depends(require_user),
    ) -> dict[str, Any]:
        updater: UpdateManager = request.app.state.updater
        return await updater.check_for_updates(request.app.state.db, force=force)

    @app.get("/api/updates/status")
    def update_status_route(
        request: Request,
        _: AuthUser = Depends(require_user),
    ) -> dict[str, Any]:
        updater: UpdateManager = request.app.state.updater
        return {
            "current_version": APP_VERSION,
            "progress": updater.get_progress_dict(),
        }

    @app.put("/api/updates/settings")
    def update_settings_route(
        body: UpdateSettingsReq,
        request: Request,
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        updater: UpdateManager = request.app.state.updater
        cfg = updater.save_settings(
            request.app.state.db,
            channel=body.channel,
            github_repo=body.github_repo,
            custom_url=body.custom_url,
            auto_check=body.auto_check,
            skipped_version=body.skipped_version,
        )
        request.app.state.db.log_audit(
            "update_settings",
            user.role,
            user.label,
            get_client_ip(request),
            f"채널={cfg['channel']} 자동확인={cfg['auto_check']}",
        )
        return {"ok": True, "settings": cfg}

    @app.post("/api/updates/skip")
    def skip_update_version_route(
        body: UpdateSkipReq,
        request: Request,
        user: AuthUser = Depends(require_user),
    ) -> dict[str, Any]:
        updater: UpdateManager = request.app.state.updater
        if user.role == "admin":
            updater.save_settings(request.app.state.db, skipped_version=body.version)
        return {"ok": True, "skipped_version": body.version.strip().lstrip("vV")}

    @app.post("/api/updates/download")
    async def download_update_route(
        request: Request,
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        updater: UpdateManager = request.app.state.updater
        try:
            res = await updater.start_download(request.app.state.db)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        request.app.state.db.log_audit(
            "update_download",
            user.role,
            user.label,
            get_client_ip(request),
            f"대상={updater.state.target_version}",
        )
        return res

    @app.post("/api/updates/upload-patch")
    async def upload_offline_patch_route(
        request: Request,
        file: UploadFile = File(...),
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        if not (file.filename or "").lower().endswith(".zip"):
            raise HTTPException(status_code=400, detail=".zip 형식의 업데이트 패치 파일만 업로드할 수 있습니다.")
        updater: UpdateManager = request.app.state.updater
        tmp_zip = get_updates_dir() / f"uploaded_{uuid.uuid4().hex[:8]}.zip"
        try:
            with tmp_zip.open("wb") as out_f:
                while True:
                    chunk = await file.read(1024 * 1024)
                    if not chunk:
                        break
                    out_f.write(chunk)
            res = await asyncio.to_thread(updater.stage_local_patch_zip, tmp_zip, Path(file.filename or "").stem)
            request.app.state.db.log_audit(
                "update_upload_patch",
                user.role,
                user.label,
                get_client_ip(request),
                f"로컬 패치 검증 완료 ({res['version']})",
            )
            return res
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            tmp_zip.unlink(missing_ok=True)

    @app.post("/api/updates/apply")
    def apply_update_route(
        request: Request,
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        updater: UpdateManager = request.app.state.updater
        db: Database = request.app.state.db
        try:
            res = updater.apply_staged_update(db)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        db.log_audit(
            "update_apply",
            user.role,
            user.label,
            get_client_ip(request),
            f"v{APP_VERSION} -> v{updater.state.target_version} ({res.get('install_mode')})",
        )
        return res

    @app.get("/api/updates/local-manifest.json")
    def serve_local_update_manifest() -> FileResponse:
        manifest_path = get_local_releases_dir() / "update-manifest.json"
        if not manifest_path.exists():
            raise HTTPException(status_code=404, detail="로컬 릴리즈 매니페스트가 아직 생성되지 않았습니다.")
        return FileResponse(path=str(manifest_path), media_type="application/json")

    @app.get("/api/updates/local-assets/{filename}")
    def serve_local_update_asset(filename: str) -> FileResponse:
        safe = Path(filename).name
        target = get_local_releases_dir() / safe
        if not target.exists() or not target.is_file():
            raise HTTPException(status_code=404, detail="릴리즈 파일을 찾을 수 없습니다.")
        return FileResponse(path=str(target), media_type="application/octet-stream", filename=safe)

    @app.get("/api/admin/audit-logs")
    def get_audit_logs(request: Request, limit: int = 80, _: AuthUser = Depends(require_admin)) -> list[dict[str, Any]]:
        return request.app.state.db.list_audit_logs(limit=min(300, max(10, limit)))

    @app.delete("/api/admin/audit-logs")
    def clear_audit_logs(request: Request, _: AuthUser = Depends(require_admin)) -> dict[str, bool]:
        request.app.state.db.clear_audit_logs()
        return {"ok": True}

    @app.get("/api/admin/backups")
    def get_backups_route(_: AuthUser = Depends(require_admin)) -> list[dict[str, Any]]:
        return list_backups()

    @app.post("/api/admin/backups")
    def create_backup_route(request: Request, user: AuthUser = Depends(require_admin)) -> dict[str, Any]:
        db: Database = request.app.state.db
        info = create_backup(db.db_path, reason="manual")
        db.log_audit("backup_created", user.role, user.label, get_client_ip(request), info["name"])
        return info

    @app.get("/api/admin/backups/{name}/download")
    def download_backup_route(name: str, _: AuthUser = Depends(require_admin)) -> FileResponse:
        path = get_backup_path(name)
        if not path:
            raise HTTPException(status_code=404, detail="백업 파일을 찾을 수 없습니다.")
        return FileResponse(path=str(path), media_type="application/octet-stream", filename=path.name)

    @app.post("/api/admin/backups/{name}/restore")
    def restore_backup_route(
        name: str,
        request: Request,
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        db: Database = request.app.state.db
        for _attr in ("std_store", "lecture_store", "meeting_store"):
            _st = getattr(request.app.state, _attr, None)
            if _st is not None and hasattr(_st, "close_pooled_connections"):
                _st.close_pooled_connections()
        db.close_pooled_connections()
        try:
            res = restore_backup(db.db_path, name)
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="백업 파일을 찾을 수 없습니다.")
        request.app.state.answer_cache.clear()
        neural_engine.invalidate_cache()
        db.log_audit("backup_restored", user.role, user.label, get_client_ip(request), f"복구: {name}")
        return {"ok": True, **res}

    # ---- LV.20: Cloud Mirror Backup, Unified iCal Feed & AI Monthly Token Budget Guard ----
    @app.get("/api/admin/sync-bridge")
    def get_sync_bridge_route(request: Request, _: AuthUser = Depends(require_admin)) -> dict[str, Any]:
        from core.ai_budget import get_ai_budget_status
        from core.sync_bridge import get_mirror_config, get_or_create_ical_token

        db: Database = request.app.state.db
        tok = get_or_create_ical_token(db)
        return {
            "mirror": get_mirror_config(db),
            "ical": {
                "token": tok,
                "feed_path": f"/api/calendar/feed.ics?token={tok}",
            },
            "ai_budget": get_ai_budget_status(db),
        }

    @app.put("/api/admin/sync-bridge/mirror")
    def update_mirror_config_route(
        request: Request,
        body: dict[str, Any] = Body(...),
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        from core.sync_bridge import save_mirror_config

        db: Database = request.app.state.db
        try:
            cfg = save_mirror_config(
                db,
                enabled=body.get("enabled") if "enabled" in body else None,
                target_dir=body.get("target_dir") if "target_dir" in body else None,
                keep_last=body.get("keep_last") if "keep_last" in body else None,
                include_markdown=body.get("include_markdown") if "include_markdown" in body else None,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        db.log_audit("mirror_config_updated", user.role, user.label, get_client_ip(request), str(cfg.get("target_dir") or ""))
        return {"ok": True, "mirror": cfg}

    @app.post("/api/admin/sync-bridge/mirror/run")
    def run_mirror_backup_route(
        request: Request,
        body: dict[str, Any] = Body(default={}),
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        from core.sync_bridge import run_cloud_mirror_backup

        db: Database = request.app.state.db
        try:
            res = run_cloud_mirror_backup(
                db,
                target_dir=body.get("target_dir"),
                keep_last=body.get("keep_last"),
                include_markdown=body.get("include_markdown"),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"미러 백업 실패: {exc}")
        db.log_audit("mirror_backup_created", user.role, user.label, get_client_ip(request), str(res.get("name") or ""))
        return res

    @app.post("/api/admin/sync-bridge/ical/rotate")
    def rotate_ical_token_route(request: Request, user: AuthUser = Depends(require_admin)) -> dict[str, Any]:
        from core.sync_bridge import rotate_ical_token

        db: Database = request.app.state.db
        tok = rotate_ical_token(db)
        db.log_audit("ical_token_rotated", user.role, user.label, get_client_ip(request), "통합 캘린더 토큰 재발급")
        return {"ok": True, "token": tok, "feed_path": f"/api/calendar/feed.ics?token={tok}"}

    @app.get("/api/calendar/feed.ics")
    def get_unified_ical_feed_route(
        request: Request,
        token: str = Query(default=""),
    ) -> Response:
        import hmac

        from core.sync_bridge import build_unified_ical_feed, get_or_create_ical_token

        db: Database = request.app.state.db
        expected = get_or_create_ical_token(db)
        authed = False
        if token and hmac.compare_digest(token.strip(), expected):
            authed = True
        else:
            try:
                user = request.app.state.auth.get_user_from_request(request)
                if user is not None:
                    authed = True
            except Exception:
                authed = False
        if not authed:
            raise HTTPException(status_code=401, detail="유효한 캘린더 구독 토큰 또는 로그인이 필요합니다.")

        ics_text = build_unified_ical_feed(
            db=db,
            std_store=getattr(request.app.state, "std_store", None),
            lecture_store=getattr(request.app.state, "lecture_store", None),
            meeting_store=getattr(request.app.state, "meeting_store", None),
        )
        return Response(
            content=ics_text.encode("utf-8"),
            media_type="text/calendar; charset=utf-8",
            headers={"Content-Disposition": 'inline; filename="lexia-church-calendar.ics"'},
        )

    @app.get("/api/admin/ai-budget")
    def get_ai_budget_route(request: Request, _: AuthUser = Depends(require_admin)) -> dict[str, Any]:
        from core.ai_budget import get_ai_budget_status

        return get_ai_budget_status(request.app.state.db)

    @app.put("/api/admin/ai-budget")
    def update_ai_budget_route(
        request: Request,
        body: dict[str, Any] = Body(...),
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        from core.ai_budget import save_ai_budget_config

        db: Database = request.app.state.db
        status = save_ai_budget_config(
            db,
            monthly_token_limit=int(body.get("monthly_token_limit") or 0),
            warn_threshold_pct=int(body.get("warn_threshold_pct") or 80),
            enforce_hard_cap=bool(body.get("enforce_hard_cap", False)),
        )
        db.log_audit(
            "ai_budget_updated",
            user.role,
            user.label,
            get_client_ip(request),
            f"한도 {status['monthly_token_limit']:,} 토큰",
        )
        return status

    # ---- Engine v4.0 Status, Local ONNX Neural Pack & Precision Re-Index ----
    @app.get("/api/engine/status")
    def get_engine_status_route(
        request: Request,
        notebook_id: str = DEFAULT_NOTEBOOK_ID,
        _: AuthUser = Depends(require_user),
    ) -> dict[str, Any]:
        db: Database = request.app.state.db
        cache: TwoLayerAnswerCache = request.app.state.answer_cache
        return {
            "version": APP_VERSION,
            "kiwi_active": is_kiwi_available(),
            "stats": db.get_engine_stats(notebook_id),
            "cache": cache.stats(),
            "neural": neural_engine.status(db, notebook_id),
        }

    @app.post("/api/admin/engine/reindex")
    async def reindex_engine_v4_route(
        request: Request,
        notebook_id: str = DEFAULT_NOTEBOOK_ID,
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        db: Database = request.app.state.db
        if not db.get_notebook(notebook_id):
            raise HTTPException(status_code=404, detail="노트북을 찾을 수 없습니다.")

        create_backup(db.db_path, reason="pre_v4_reindex")
        job_id = "job_" + uuid.uuid4().hex[:10]
        job_state: dict[str, Any] = {
            "id": job_id,
            "status": "running",
            "progress": 2,
            "message": "엔진 v4.0 계층 청킹 · Kiwi 형태소 · 교차참조 그래프 재색인 준비 중...",
            "documents": [],
            "error": "",
        }
        request.app.state.jobs[job_id] = job_state
        while len(request.app.state.jobs) > 100:
            request.app.state.jobs.popitem(last=False)

        def _worker() -> None:
            try:
                def _cb(pct: int, msg: str) -> None:
                    if job_state.get("cancel_requested"):
                        raise RuntimeError("사용자 요청으로 재색인이 취소되었습니다.")
                    job_state["progress"] = min(99, max(2, pct))
                    job_state["message"] = msg

                res = reindex_notebook_v4(db, notebook_id, progress_cb=_cb)
                request.app.state.answer_cache.clear()
                job_state["progress"] = 100
                job_state["status"] = "done"
                job_state["result"] = res
                job_state["message"] = (
                    f"v4.0 정밀 재색인 완료 — 청크 {res['chunks']}개 · 교차참조 {res['cross_refs']}건 · "
                    f"구조화 표 {res['tables_extracted']}개"
                )
            except Exception as exc:
                job_state["status"] = "error"
                job_state["error"] = str(exc)
                job_state["message"] = f"재색인 오류: {exc}"
            finally:
                shared_pool.release_thread_conn()

        db.log_audit("engine_reindex_v4", user.role, user.label, get_client_ip(request), f"노트북={notebook_id}")
        asyncio.get_running_loop().run_in_executor(None, _worker)
        return {"ok": True, "job_id": job_id, "status": "running"}

    @app.post("/api/admin/engine/neural/install")
    async def install_neural_pack_route(
        request: Request,
        notebook_id: str = DEFAULT_NOTEBOOK_ID,
        include_reranker: bool = True,
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        db: Database = request.app.state.db
        if neural_engine.install_state.get("status") in ("downloading", "indexing"):
            return {"ok": True, "already_running": True, "neural": neural_engine.status(db, notebook_id)}

        def _worker() -> None:
            try:
                neural_engine.download_and_install_pack(db, notebook_id, include_reranker=include_reranker)
                request.app.state.answer_cache.clear()
            except Exception as exc:
                logger.warning("Neural pack install worker failed: %s", exc)
            finally:
                shared_pool.release_thread_conn()

        db.log_audit(
            "neural_pack_install",
            user.role,
            user.label,
            get_client_ip(request),
            f"노트북={notebook_id} 리랭커={include_reranker}",
        )
        asyncio.get_running_loop().run_in_executor(None, _worker)
        return {"ok": True, "started": True, "neural": neural_engine.status(db, notebook_id)}

    @app.delete("/api/admin/engine/neural")
    def remove_neural_pack_route(
        request: Request,
        notebook_id: str = DEFAULT_NOTEBOOK_ID,
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        db: Database = request.app.state.db
        neural_engine.remove_pack(db)
        request.app.state.answer_cache.clear()
        db.log_audit("neural_pack_removed", user.role, user.label, get_client_ip(request), "로컬 ONNX 신경망 팩 제거")
        return {"ok": True, "neural": neural_engine.status(db, notebook_id)}

    @app.post("/api/admin/engine/cache/clear")
    def clear_engine_cache_route(
        request: Request,
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        request.app.state.answer_cache.clear()
        neural_engine.invalidate_cache()
        request.app.state.db.log_audit("engine_cache_cleared", user.role, user.label, get_client_ip(request), "답변·벡터 캐시 초기화")
        return {"ok": True, "cache": request.app.state.answer_cache.stats()}

    @app.get("/api/admin/network")
    def get_network(request: Request, lan_ip: str = "", _: AuthUser = Depends(require_user)) -> dict[str, Any]:
        db: Database = request.app.state.db
        tunnel: NetworkTunnelManager = request.app.state.tunnel
        custom_url = db.get_setting("custom_public_url", "") or ""
        saved_lan = db.get_setting("preferred_lan_ip", "") or ""
        apk = _find_apk_path()
        summary = tunnel.get_network_summary(
            custom_public_url=custom_url,
            apk_available=bool(apk),
            preferred_lan_ip=lan_ip.strip() or saved_lan,
        )
        summary["keep_tray_on_close"] = db.get_setting("keep_tray_on_close", "0") == "1"
        summary["lan_opt_in"] = db.get_setting("lan_opt_in", "0") == "1"
        return summary

    @app.put("/api/admin/network/lan-ip")
    def set_preferred_lan_ip(body: dict[str, str], request: Request, _: AuthUser = Depends(require_admin)) -> dict[str, Any]:
        db: Database = request.app.state.db
        tunnel: NetworkTunnelManager = request.app.state.tunnel
        chosen = str(body.get("lan_ip") or "").strip()
        db.set_setting("preferred_lan_ip", chosen)
        custom_url = db.get_setting("custom_public_url", "") or ""
        apk = _find_apk_path()
        summary = tunnel.get_network_summary(
            custom_public_url=custom_url,
            apk_available=bool(apk),
            preferred_lan_ip=chosen,
        )
        summary["keep_tray_on_close"] = db.get_setting("keep_tray_on_close", "0") == "1"
        summary["lan_opt_in"] = db.get_setting("lan_opt_in", "0") == "1"
        return summary

    @app.put("/api/admin/network/mobile-host")
    def update_mobile_host_settings(
        body: dict[str, Any],
        request: Request,
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        """Toggle Windows auto-startup, tray keep-alive, and explicit LAN binding opt-in."""
        db: Database = request.app.state.db
        auth: PinAuthManager = request.app.state.auth
        messages: list[str] = []
        startup_res = get_windows_startup_status()
        if "lan_opt_in" in body and body["lan_opt_in"] is not None:
            want_lan = bool(body["lan_opt_in"])
            if want_lan and auth.is_using_default_pins():
                raise HTTPException(
                    status_code=403,
                    detail="기본 PIN(1234/0000)을 변경해야 외부 LAN 바인딩을 활성화할 수 있습니다.",
                )
            db.set_setting("lan_opt_in", "1" if want_lan else "0")
            messages.append(
                "외부 LAN 접속 허용이 켜졌습니다 (다음 서버 시작 시 적용)."
                if want_lan
                else "로컬 전용(127.0.0.1) 바인딩으로 잠갔습니다."
            )
            db.log_audit(
                "settings_updated",
                user.role,
                user.label,
                get_client_ip(request),
                f"LAN 바인딩 허용 변경: {'켜짐' if want_lan else '꺼짐'}",
            )
        if "windows_startup" in body and body["windows_startup"] is not None:
            want_startup = bool(body["windows_startup"])
            startup_res = set_windows_startup_enabled(want_startup)
            if startup_res.get("message"):
                messages.append(str(startup_res["message"]))
            db.log_audit(
                "settings_updated",
                user.role,
                user.label,
                get_client_ip(request),
                f"Windows 자동 실행 변경: {'켜짐' if want_startup else '꺼짐'}",
            )
        if "keep_tray_on_close" in body and body["keep_tray_on_close"] is not None:
            want_tray = bool(body["keep_tray_on_close"])
            db.set_setting("keep_tray_on_close", "1" if want_tray else "0")
            messages.append(
                "창 닫기(×) 시 백그라운드 서버 유지가 켜졌습니다."
                if want_tray
                else "창 닫기(×) 시 일반 프로그램처럼 완전히 종료되도록 설정되었습니다."
            )
            db.log_audit(
                "settings_updated",
                user.role,
                user.label,
                get_client_ip(request),
                f"백그라운드 트레이 유지 변경: {'켜짐' if want_tray else '꺼짐'}",
            )
        return {
            "ok": True,
            "windows_startup": {
                "supported": bool(startup_res.get("supported", False)),
                "enabled": bool(startup_res.get("enabled", False)),
            },
            "keep_tray_on_close": db.get_setting("keep_tray_on_close", "0") == "1",
            "lan_opt_in": db.get_setting("lan_opt_in", "0") == "1",
            "message": " ".join(messages) or "모바일 연결 설정이 저장되었습니다.",
        }

    @app.post("/api/admin/network/tailscale/install")
    async def install_tailscale_route(
        request: Request,
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        """Download official Tailscale Windows installer on demand and launch its wizard."""
        res = await asyncio.to_thread(download_and_launch_tailscale_installer)
        request.app.state.db.log_audit(
            "tailscale_install_requested",
            user.role,
            user.label,
            get_client_ip(request),
            f"Tailscale 앱 내 설치 실행 ok={res.get('ok')}",
        )
        return res

    @app.get("/api/admin/network/test")
    async def test_network_reachability(request: Request, _: AuthUser = Depends(require_user)) -> dict[str, Any]:
        db: Database = request.app.state.db
        tunnel: NetworkTunnelManager = request.app.state.tunnel
        custom_url = db.get_setting("custom_public_url", "") or ""
        saved_lan = db.get_setting("preferred_lan_ip", "") or ""
        summary = tunnel.get_network_summary(
            custom_public_url=custom_url,
            apk_available=bool(_find_apk_path()),
            preferred_lan_ip=saved_lan,
        )
        lan_probe = await asyncio.to_thread(probe_url_health, summary["lan_url"], 3.0)
        pub_probe = (
            await asyncio.to_thread(probe_url_health, summary["public_https_url"], 5.0)
            if summary["has_public_https"]
            else None
        )
        return {
            "ok": bool(pub_probe["ok"]) if pub_probe else bool(lan_probe["ok"]),
            "access_scope": summary["access_scope"],
            "lan": lan_probe,
            "public": pub_probe,
        }

    @app.post("/api/admin/tunnel/start")
    async def start_tunnel(body: TunnelActionReq, request: Request, _: AuthUser = Depends(require_admin)) -> dict[str, Any]:
        tunnel: NetworkTunnelManager = request.app.state.tunnel
        if body.kind == "cloudflare":
            return await asyncio.to_thread(tunnel.start_cloudflare_tunnel, body.token, True)
        return await asyncio.to_thread(tunnel.start_tailscale_funnel)

    @app.post("/api/admin/tunnel/stop")
    async def stop_tunnel(body: TunnelActionReq, request: Request, _: AuthUser = Depends(require_admin)) -> dict[str, Any]:
        tunnel: NetworkTunnelManager = request.app.state.tunnel
        if body.kind == "cloudflare":
            await asyncio.to_thread(tunnel.stop_cloudflare_tunnel)
            return {"ok": True, "message": "Cloudflare 외부 연결을 껐습니다."}
        return await asyncio.to_thread(tunnel.stop_tailscale_funnel)

    # ---- Creator-Only Feedback / Bug / Improvement Reporting ----
    def _relay_feedback_to_creator(relay_url: str, relay_token: str, payload: dict[str, Any]) -> bool:
        if not relay_url.strip() or not relay_token.strip():
            return False
        target = relay_url.strip().rstrip("/")
        if not target.endswith("/api/feedback/relay"):
            target = target + "/api/feedback/relay"
        try:
            req = urllib.request.Request(
                target,
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                headers={
                    "Content-Type": "application/json; charset=utf-8",
                    "X-Creator-Token": relay_token.strip(),
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                return 200 <= resp.status < 300
        except Exception as exc:
            logger.debug("Feedback relay request failed: %s", exc)
            return False

    @app.post("/api/feedback")
    async def submit_feedback(
        body: FeedbackCreateReq,
        request: Request,
        user: AuthUser = Depends(require_user),
    ) -> dict[str, Any]:
        """Any authenticated user can submit a report; only the Creator can read the inbox."""
        db: Database = request.app.state.db
        ip = get_client_ip(request)
        rec = db.create_feedback(
            category=body.category,
            title=body.title,
            description=body.description,
            reporter_label=user.label,
            reporter_role=user.role,
            client_ip=ip,
            device_info=body.device_info,
            app_version=APP_VERSION,
            context_info=body.context_info,
            relayed_remote=False,
        )
        relay_url = (db.get_setting("creator_relay_url", "") or "").strip()
        relay_tok = (db.get_setting("creator_relay_token_out", "") or "").strip()
        relayed = False
        if relay_url and relay_tok:
            relayed = await asyncio.to_thread(
                _relay_feedback_to_creator,
                relay_url,
                relay_tok,
                {
                    "category": rec["category"],
                    "title": rec["title"],
                    "description": rec["description"],
                    "reporter_label": rec["reporter_label"],
                    "reporter_role": rec["reporter_role"],
                    "device_info": rec["device_info"],
                    "app_version": rec["app_version"],
                    "context_info": f"[원격 PC 전달] {rec['context_info']}".strip(),
                },
            )
            if relayed:
                db.update_feedback(rec["id"], relayed_remote=True)
        db.log_audit("feedback_submitted", user.role, user.label, ip, f"[{rec['category']}] {rec['title'][:80]}")
        return {
            "ok": True,
            "id": rec["id"],
            "relayed_remote": relayed,
            "created_at": rec["created_at"],
        }

    @app.post("/api/feedback/relay")
    def receive_relayed_feedback(body: dict[str, Any], request: Request) -> dict[str, Any]:
        """Receive feedback forwarded from other PC installations strictly via Creator secret token."""
        auth: PinAuthManager = request.app.state.auth
        db: Database = request.app.state.db
        token = request.headers.get("X-Creator-Token", "")
        if not auth.verify_relay_token(token):
            raise HTTPException(status_code=403, detail="유효하지 않은 제작자 수신 토큰입니다.")
        title = str(body.get("title", "")).strip()
        desc = str(body.get("description", "")).strip()
        if len(title) < 2 or len(desc) < 4:
            raise HTTPException(status_code=400, detail="제보 제목과 내용이 필요합니다.")
        rec = db.create_feedback(
            category=str(body.get("category", "bug")),
            title=title,
            description=desc,
            reporter_label=str(body.get("reporter_label", "원격 사용자")),
            reporter_role=str(body.get("reporter_role", "member")),
            client_ip=get_client_ip(request),
            device_info=str(body.get("device_info", "")),
            app_version=str(body.get("app_version", "")),
            context_info=str(body.get("context_info", "[원격 PC 전달]")),
            relayed_remote=True,
        )
        return {"ok": True, "id": rec["id"]}

    @app.get("/api/admin/feedback")
    def list_feedback_creator(
        request: Request,
        status: str = "",
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        auth: PinAuthManager = request.app.state.auth
        auth.verify_creator_pin(request.headers.get("X-Creator-Pin"), get_client_ip(request), user.label)
        db: Database = request.app.state.db
        items = db.list_feedback(status=status)
        return {
            "items": items,
            "open_count": db.count_open_feedback(),
            "has_custom_creator_pin": auth.has_custom_creator_pin(),
            "creator_relay_token": auth.get_or_create_relay_token(),
            "creator_relay_url": db.get_setting("creator_relay_url", "") or "",
            "creator_relay_token_out": db.get_setting("creator_relay_token_out", "") or "",
        }

    @app.patch("/api/admin/feedback/{feedback_id}")
    def update_feedback_creator(
        feedback_id: int,
        body: FeedbackUpdateReq,
        request: Request,
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        auth: PinAuthManager = request.app.state.auth
        auth.verify_creator_pin(request.headers.get("X-Creator-Pin"), get_client_ip(request), user.label)
        updated = request.app.state.db.update_feedback(feedback_id, status=body.status, creator_note=body.creator_note)
        if not updated:
            raise HTTPException(status_code=404, detail="제보 항목을 찾을 수 없습니다.")
        return updated

    @app.delete("/api/admin/feedback/{feedback_id}")
    def delete_feedback_creator(
        feedback_id: int,
        request: Request,
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, bool]:
        auth: PinAuthManager = request.app.state.auth
        auth.verify_creator_pin(request.headers.get("X-Creator-Pin"), get_client_ip(request), user.label)
        ok = request.app.state.db.delete_feedback(feedback_id)
        if not ok:
            raise HTTPException(status_code=404, detail="제보 항목을 찾을 수 없습니다.")
        return {"ok": True}

    @app.put("/api/admin/creator-settings")
    def update_creator_settings(
        body: CreatorSettingsReq,
        request: Request,
        user: AuthUser = Depends(require_admin),
    ) -> dict[str, Any]:
        auth: PinAuthManager = request.app.state.auth
        auth.verify_creator_pin(request.headers.get("X-Creator-Pin"), get_client_ip(request), user.label)
        db: Database = request.app.state.db
        if body.new_creator_pin:
            auth.set_creator_pin(body.new_creator_pin)
        if body.creator_relay_url is not None:
            db.set_setting("creator_relay_url", body.creator_relay_url.strip())
        if body.creator_relay_token_out is not None:
            db.set_setting("creator_relay_token_out", body.creator_relay_token_out.strip())
        db.log_audit("creator_settings", user.role, user.label, get_client_ip(request), "제작자 제보함 설정 변경")
        return {"ok": True, "has_custom_creator_pin": auth.has_custom_creator_pin()}

    # ---- Camera-Universal Smart Connect Landing Page (/connect) ----
    @app.get("/connect", response_class=HTMLResponse)
    def smart_connect_page(request: Request, url: str = "", lan: str = "", pair: str = "") -> HTMLResponse:
        """
        Universal mobile landing page scanned by ANY iPhone or Android default camera.
        Eliminates unsupported custom-scheme camera errors and guides Android/iOS cleanly in 1 tap.
        """
        import html as _html

        base = (url or str(request.base_url)).strip().rstrip("/")
        lan_clean = (lan or base).strip().rstrip("/")
        deep_link = f"churchsearch://connect?url={quote(base, safe='')}&lan={quote(lan_clean, safe='')}"
        apk_exists = bool(_find_apk_path())
        is_https = base.lower().startswith("https://")
        safe_base = _html.escape(base, quote=True)
        safe_deep = _html.escape(deep_link, quote=True)
        pair_clean = pair.strip()
        pair_js = json.dumps(pair_clean)
        pair_banner = (
            '<div id="pairBox" class="tip" style="border-color:#0f4c81;background:#eef5fb;color:#0f3a61;margin-bottom:12px;">'
            '1회용 기기 페어링 코드가 확인되었습니다. 연결을 완료하려면 아래 버튼을 누르세요.'
            '<button id="pairBtn" class="btn btn-app" style="margin-top:10px;margin-bottom:0;border:none;cursor:pointer;">'
            '1회용 QR 페어링으로 자동 로그인</button></div>'
            if pair_clean
            else ""
        )
        apk_btn = (
            '<a class="btn btn-sec" href="/downloads/mokpo-sarang-qa.apk">안드로이드 앱(.apk) 다운로드 · 설치</a>'
            if apk_exists
            else ""
        )
        ios_note = (
            "Safari 하단의 <strong>공유 버튼 → 홈 화면에 추가</strong>를 누르면 앱처럼 바로 열리고 오프라인 검색도 지원됩니다."
            if is_https
            else "현재 교회 내부 Wi-Fi 주소(HTTP)로 연결되었습니다. 웹 화면에서 바로 검색·서식 작성을 사용할 수 있습니다."
        )
        page_html = f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover" />
<title>{_html.escape(APP_NAME)} · 모바일 빠른 연결</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin:0; font-family:-apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo","Malgun Gothic",sans-serif; background:#f7f7f5; color:#18181b; padding:24px 16px; word-break:keep-all; }}
  .card {{ max-width:420px; margin:20px auto; background:#fff; border:1px solid rgba(0,0,0,0.08); border-radius:20px; padding:24px 20px; box-shadow:0 8px 28px rgba(0,0,0,0.06); }}
  .badge {{ display:inline-block; font-size:12px; font-weight:700; color:#0f4c81; background:rgba(15,76,129,0.1); padding:4px 10px; border-radius:99px; }}
  h1 {{ margin:12px 0 6px; font-size:20px; letter-spacing:-0.02em; }}
  .sub {{ margin:0 0 18px; font-size:13.5px; line-height:1.55; color:#52525b; }}
  .url {{ background:#f4f4f2; border-radius:10px; padding:10px 12px; font-size:12px; color:#3f3f46; word-break:break-all; margin-bottom:16px; }}
  .btn {{ display:block; width:100%; text-align:center; text-decoration:none; font-weight:700; font-size:14.5px; padding:13px 16px; border-radius:12px; margin-bottom:10px; }}
  .btn-pri {{ background:#18181b; color:#fff; }}
  .btn-app {{ background:#0f4c81; color:#fff; }}
  .btn-sec {{ background:#f4f4f2; color:#18181b; border:1px solid rgba(0,0,0,0.1); }}
  .tip {{ margin-top:14px; padding:12px; border-radius:12px; background:#fafaf9; border:1px solid rgba(0,0,0,0.06); font-size:12.5px; line-height:1.6; color:#52525b; }}
  .android-only {{ display:none; }}
</style>
</head>
<body>
  <div class="card">
    <span class="badge">모바일 간편 연결</span>
    <h1>{_html.escape(APP_NAME)}</h1>
    <p class="sub">서버 연결이 확인되었습니다. 사용 중인 기기에 맞는 버튼을 한 번만 눌러 바로 시작하세요.</p>
    <div class="url">{safe_base}</div>
    {pair_banner}
    <a class="btn btn-pri" href="/">웹으로 바로 시작하기 (아이폰 · 안드로이드)</a>
    <div id="androidBox" class="android-only">
      <a class="btn btn-app" href="{safe_deep}">설치된 안드로이드 앱 자동 연결</a>
      {apk_btn}
    </div>
    <div class="tip" id="iosTip">{ios_note}</div>
  </div>
  <script>
    if (/Android/i.test(navigator.userAgent || "")) {{
      var box = document.getElementById("androidBox");
      if (box) box.style.display = "block";
    }}
    var pairCode = {pair_js};
    var pairBtn = document.getElementById("pairBtn");
    if (pairCode && pairBtn) {{
      pairBtn.addEventListener("click", function() {{
        pairBtn.disabled = true;
        pairBtn.textContent = "페어링 처리 중...";
        fetch("/api/auth/qr-pair/redeem", {{
          method: "POST",
          headers: {{ "Content-Type": "application/json" }},
          body: JSON.stringify({{ code: pairCode, device_name: navigator.platform || "모바일 기기" }})
        }}).then(function(r) {{
          if (!r.ok) throw new Error("코드 만료 또는 이미 사용됨");
          return r.json();
        }}).then(function() {{
          window.location.href = "/";
        }}).catch(function(e) {{
          pairBtn.disabled = false;
          pairBtn.textContent = "페어링 실패: " + e.message;
        }});
      }});
    }}
  </script>
</body>
</html>"""
        return HTMLResponse(page_html)

    # ---- Android APK direct download (supports both legacy & branded paths) ----
    @app.get("/downloads/church-search.apk")
    @app.get("/downloads/mokpo-sarang-qa.apk")
    def download_apk() -> FileResponse:
        apk = _find_apk_path()
        if not apk:
            raise HTTPException(status_code=404, detail="안드로이드 APK 파일이 아직 빌드되지 않았습니다.")
        encoded = quote("목포사랑의교회-행정Q&A.apk")
        return FileResponse(
            path=str(apk),
            media_type="application/vnd.android.package-archive",
            headers={"Content-Disposition": f"attachment; filename=\"mokpo-sarang-qa.apk\"; filename*=UTF-8''{encoded}"},
        )

    # ---- 54-Criterion Expert Quality Rubric Audit API ----
    @app.post("/api/quality/evaluate")
    def evaluate_quality_endpoint(
        body: QualityEvaluateReq,
        user: AuthUser = Depends(require_user),
    ) -> dict[str, Any]:
        report = evaluate_deliverable_quality(
            body.deliverable_type,
            body.payload,
            context=body.context,
        )
        return {"ok": True, **report}

    # ---- Frontend SPA Static Serving ----
    dist_dir = _find_frontend_dist()
    if dist_dir:
        assets_dir = dist_dir / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        def serve_spa(full_path: str, request: Request):
            if full_path.startswith("api/") or full_path.startswith("downloads/"):
                raise HTTPException(status_code=404, detail="Not found")
            if full_path == "sw.js":
                if _is_direct_loopback(request):
                    # Desktop local app serves straight from SSD; return a self-destructing SW so any
                    # legacy cached registration on 127.0.0.1 immediately unregisters and wipes caches.
                    kill_sw = (
                        "self.addEventListener('install', () => self.skipWaiting());\n"
                        "self.addEventListener('activate', (e) => {\n"
                        "  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.map((k) => caches.delete(k))))"
                        ".then(() => self.registration.unregister()));\n"
                        "});\n"
                    )
                    return Response(
                        content=kill_sw,
                        media_type="application/javascript",
                        headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
                    )
                sw_file = dist_dir / "sw.js"
                if sw_file.exists():
                    return FileResponse(
                        str(sw_file),
                        media_type="application/javascript",
                        headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
                    )
            dist_root = dist_dir.resolve()
            if full_path:
                if "\\" in full_path or ":" in full_path or ".." in full_path.split("/") or Path(full_path).is_absolute():
                    raise HTTPException(status_code=404, detail="Not found")
                candidate = (dist_root / full_path).resolve()
                if not candidate.is_relative_to(dist_root):
                    raise HTTPException(status_code=404, detail="Not found")
                if candidate.exists() and candidate.is_file():
                    if candidate.name == "index.html":
                        return FileResponse(
                            str(candidate),
                            headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
                        )
                    return FileResponse(
                        str(candidate),
                        headers={"Cache-Control": "public, max-age=86400"},
                    )
            return FileResponse(
                str(dist_root / "index.html"),
                headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
            )
    else:
        @app.get("/")
        def root_placeholder() -> HTMLResponse:
            return HTMLResponse("<h3>프론트엔드 빌드 대기 중 (frontend/dist 없음)</h3>")

    return app


app = create_app()
