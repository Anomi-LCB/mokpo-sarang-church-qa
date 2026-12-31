"""LEXIA Health, Readiness (/api/readyz) & Per-Route Performance Diagnostics Router."""
from __future__ import annotations

import shutil
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from core.answer_cache import TwoLayerAnswerCache
from core.config import APP_NAME, APP_VERSION
from core.database import Database
from core.db_pool import shared_pool
from core.neural_engine import neural_engine
from server.auth import PinAuthManager
from server.queue_manager import QueryQueueManager

router = APIRouter(tags=["health"])


def _is_direct_loopback(request: Request) -> bool:
    host = (request.client.host if request.client else "") or ""
    if host not in {"127.0.0.1", "::1", "localhost", "testclient"}:
        return False
    # Do not trust proxied loopback headers as direct local machine access
    for hdr in ("x-forwarded-for", "x-real-ip", "cf-connecting-ip", "x-forwarded-host"):
        if request.headers.get(hdr):
            return False
    return True


@router.get("/api/health")
def health(request: Request) -> dict[str, Any]:
    db: Database = request.app.state.db
    q: QueryQueueManager = request.app.state.queue
    return {
        "status": "ok",
        "app": APP_NAME,
        "version": APP_VERSION,
        "engine_tier": f"v{APP_VERSION}",
        "notebooks": len(db.list_notebooks()),
        "queue": q.status(),
    }


@router.get("/api/readyz")
def readiness(request: Request) -> dict[str, Any]:
    """Readiness probe checking SQLite WAL connectivity, FTS5 table health, and disk free space."""
    db: Database = request.app.state.db
    checks: dict[str, Any] = {}
    ok = True

    try:
        with db.connect() as conn:
            journal = str(conn.execute("PRAGMA journal_mode").fetchone()[0] or "").lower()
            nb_cnt = int(conn.execute("SELECT COUNT(*) FROM notebooks").fetchone()[0])
            fts_row = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='chunks_fts' LIMIT 1"
            ).fetchone()
            checks["sqlite"] = {"ok": True, "journal_mode": journal, "notebooks": nb_cnt}
            checks["fts5"] = {"ok": bool(fts_row)}
            if not fts_row:
                ok = False
    except Exception as exc:
        checks["sqlite"] = {"ok": False, "error": str(exc)[:160]}
        checks["fts5"] = {"ok": False}
        ok = False

    try:
        usage = shutil.disk_usage(db.db_path.parent)
        free_mb = round(usage.free / (1024 * 1024), 1)
        disk_ok = free_mb >= 64.0
        checks["disk"] = {"ok": disk_ok, "free_mb": free_mb}
        if not disk_ok:
            ok = False
    except Exception as exc:
        checks["disk"] = {"ok": False, "error": str(exc)[:120]}
        ok = False

    if not ok:
        raise HTTPException(status_code=503, detail={"status": "not_ready", "checks": checks})

    return {
        "status": "ready",
        "version": APP_VERSION,
        "semantic_engine": "onnx" if neural_engine.is_embed_installed() else "local_numpy_256d",
        "checks": checks,
    }


@router.get("/api/internal/perf-stats")
def internal_perf_stats(request: Request) -> dict[str, Any]:
    auth: PinAuthManager = request.app.state.auth
    user = auth.get_user_from_request(request)
    if not _is_direct_loopback(request) and not (user and user.role == "admin"):
        raise HTTPException(status_code=403, detail="로컬 장치 또는 관리자만 성능 통계를 조회할 수 있습니다.")

    db: Database = request.app.state.db
    q: QueryQueueManager = request.app.state.queue
    cache: TwoLayerAnswerCache = request.app.state.answer_cache
    lats = sorted(getattr(request.app.state, "perf_latencies", []) or [])
    n = len(lats)
    p50 = round(lats[int(n * 0.50)], 2) if n else 0.0
    p95 = round(lats[min(n - 1, int(n * 0.95))], 2) if n else 0.0
    c_stats = cache.stats()
    total_c = c_stats["hits"] + c_stats["misses"]

    raw_routes: dict[str, dict[str, Any]] = getattr(request.app.state, "route_metrics", {}) or {}
    route_summaries: list[dict[str, Any]] = []
    for rkey, bkt in raw_routes.items():
        rl = sorted(bkt.get("latencies") or [])
        rn = len(rl)
        route_summaries.append(
            {
                "route": rkey,
                "count": int(bkt.get("count") or 0),
                "errors_4xx": int(bkt.get("errors_4xx") or 0),
                "errors_5xx": int(bkt.get("errors_5xx") or 0),
                "p50_ms": round(rl[int(rn * 0.50)], 2) if rn else 0.0,
                "p95_ms": round(rl[min(rn - 1, int(rn * 0.95))], 2) if rn else 0.0,
            }
        )
    route_summaries.sort(key=lambda x: (-x["count"], -x["p95_ms"]))

    db_size_mb = 0.0
    wal_size_mb = 0.0
    try:
        if db.db_path.exists():
            db_size_mb = round(db.db_path.stat().st_size / (1024 * 1024), 2)
        wal_path = db.db_path.with_name(db.db_path.name + "-wal")
        if wal_path.exists():
            wal_size_mb = round(wal_path.stat().st_size / (1024 * 1024), 2)
    except OSError:
        pass

    return {
        "ok": True,
        "version": APP_VERSION,
        "engine_tier": f"v{APP_VERSION}",
        "request_count": int(getattr(request.app.state, "perf_req_count", 0)),
        "sample_size": n,
        "p50_ms": p50,
        "p95_ms": p95,
        "db_size_mb": db_size_mb,
        "wal_size_mb": wal_size_mb,
        "cache": {
            **c_stats,
            "hit_rate": round(c_stats["hits"] / total_c, 3) if total_c > 0 else 0.0,
        },
        "active_db_conns": shared_pool.active_connection_count(db.db_path),
        "queue": q.status(),
        "top_routes": route_summaries[:20],
    }
