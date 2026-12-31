"""LEXIA Platform Middleware — Security Headers (CSP), Request-Id & Per-Route Telemetry."""
from __future__ import annotations

import time
import uuid
from collections import deque
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.middleware.gzip import GZipMiddleware


class SafeGZipMiddleware(GZipMiddleware):
    """Skip gzip compression on SSE streams and pre-compressed binaries to keep TTFT instant."""

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope.get("type") == "http":
            path = str(scope.get("path") or "")
            if path.endswith("/stream") or path.endswith(".gz") or path.startswith("/downloads/"):
                await self.app(scope, receive, send)
                return
        await super().__call__(scope, receive, send)


CSP_POLICY = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://fonts.googleapis.com; "
    "img-src 'self' data: blob:; "
    "font-src 'self' data: https://cdn.jsdelivr.net https://fonts.gstatic.com; "
    "connect-src 'self' http: https: ws: wss:; "
    "media-src 'self' blob: data:; "
    "frame-ancestors 'self'"
)


def _record_route_metric(app_state: Any, route_key: str, status_code: int, dur_ms: float) -> None:
    lat_q = getattr(app_state, "perf_latencies", None)
    if lat_q is not None:
        lat_q.append(dur_ms)
        app_state.perf_req_count = int(getattr(app_state, "perf_req_count", 0)) + 1

    metrics = getattr(app_state, "route_metrics", None)
    if metrics is None:
        metrics = {}
        app_state.route_metrics = metrics
    # Bound cardinality against arbitrary 404 probes
    if route_key not in metrics and len(metrics) >= 120:
        route_key = "__other__"
    bucket = metrics.get(route_key)
    if bucket is None:
        bucket = {"count": 0, "errors_4xx": 0, "errors_5xx": 0, "latencies": deque(maxlen=120)}
        metrics[route_key] = bucket
    bucket["count"] += 1
    if 400 <= status_code < 500:
        bucket["errors_4xx"] += 1
    elif status_code >= 500:
        bucket["errors_5xx"] += 1
    bucket["latencies"].append(dur_ms)


def register_platform_middleware(app: FastAPI, is_same_origin_fn: Any) -> None:
    """Attach CSRF origin check, X-Request-Id correlation, per-route metrics, and fixed CSP."""
    app.add_middleware(SafeGZipMiddleware, minimum_size=768)

    @app.middleware("http")
    async def security_and_perf_headers(request: Request, call_next: Any) -> Any:
        t0 = time.perf_counter()
        req_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        req_id = "".join(ch for ch in req_id if ch.isalnum() or ch in "-_")[:32] or uuid.uuid4().hex[:12]
        request.state.request_id = req_id

        # CSRF defense-in-depth for cookie-authenticated API mutations
        if request.method in {"POST", "PUT", "PATCH", "DELETE"} and request.url.path.startswith("/api/"):
            sec_fetch_site = (request.headers.get("sec-fetch-site") or "").strip().lower()
            origin = (request.headers.get("origin") or "").strip()
            referer = (request.headers.get("referer") or "").strip()
            csrf_blocked_msg = ""
            if sec_fetch_site == "cross-site":
                csrf_blocked_msg = "허용되지 않은 교차 사이트(Sec-Fetch-Site) 요청입니다."
            elif origin and not is_same_origin_fn(origin, request):
                csrf_blocked_msg = "허용되지 않은 교차 출처(Origin) 요청입니다."
            elif not origin and referer and not is_same_origin_fn(referer, request):
                csrf_blocked_msg = "허용되지 않은 참조 출처(Referer) 요청입니다."
            if csrf_blocked_msg:
                res = JSONResponse(
                    status_code=403,
                    content={"detail": csrf_blocked_msg},
                )
                res.headers["X-Request-Id"] = req_id
                return res

        response = await call_next(request)
        dur_ms = (time.perf_counter() - t0) * 1000.0
        route_obj = request.scope.get("route")
        route_path = getattr(route_obj, "path", None) or (
            "/assets/*" if request.url.path.startswith("/assets/") else "__unmatched__"
        )
        _record_route_metric(request.app.state, f"{request.method} {route_path}", response.status_code, dur_ms)

        response.headers["X-Request-Id"] = req_id
        response.headers["Server-Timing"] = f"app;dur={dur_ms:.1f}"
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Content-Security-Policy", CSP_POLICY)
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
        if getattr(request.state, "wipe_offline", False):
            response.headers["X-Lexia-Wipe-Offline"] = "1"
        if request.url.path.startswith("/assets/"):
            response.headers.setdefault("Cache-Control", "public, max-age=31536000, immutable")
        return response
