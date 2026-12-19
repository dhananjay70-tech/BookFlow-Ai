"""FastAPI application entrypoint, middleware, health check, and lifecycle management."""

from __future__ import annotations

import logging
import threading
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.config import configure_logging, get_settings
from app.database import get_engine, get_session_factory, init_db
from app.models.job import Job, JobStatus
from app.routes import cover, epub, extraction, jobs, metadata, publishing, upload
from app.schemas.job import HealthResponse
from app.services.epub_validator import EpubValidator
from app.services.kdp_automation import KdpAutomationService
from app.services.ocr_service import OcrService

logger = logging.getLogger(__name__)
_APP_START_MONOTONIC = time.monotonic()


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window API rate limiter."""

    def __init__(self, max_requests: int, window_seconds: int) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, client_key: str) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            q = self._hits[client_key]
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (now - q[0])))
                return False, retry_after
            q.append(now)
            return True, 0


def _recover_interrupted_jobs() -> int:
    """Mark jobs interrupted mid-run by an unexpected shutdown as recoverable failures."""
    SessionFactory = get_session_factory()
    recovered = 0
    with SessionFactory() as db:
        stale = db.query(Job).filter(Job.status == JobStatus.RUNNING.value).all()
        for job in stale:
            job.status = JobStatus.FAILED.value
            job.error_message = (
                "Job was interrupted by server shutdown/restart; "
                "completed checkpoints were preserved for safe resumption."
            )
            recovered += 1
        if recovered:
            db.commit()
    return recovered


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    configure_logging(settings)
    settings.ensure_directories()
    init_db()
    recovered = _recover_interrupted_jobs()
    logger.info(
        "BookFlow AI backend started (recovered_interrupted_jobs=%s)",
        recovered,
    )
    yield
    logger.info("BookFlow AI backend shutting down")


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="PDF to Kindle-compatible EPUB & KDP Publishing Automation Backend",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    rate_limiter = SlidingWindowRateLimiter(
        max_requests=settings.rate_limit_requests,
        window_seconds=settings.rate_limit_window_seconds,
    )

    @app.middleware("http")
    async def rate_limit_and_request_log_middleware(request: Request, call_next):
        t0 = time.perf_counter()
        path = request.url.path

        # Skip rate limiting on health probe and SSE streams
        if path != "/api/health" and not path.endswith("/events"):
            client_ip = request.client.host if request.client else "unknown"
            allowed, retry_after = rate_limiter.check(client_ip)
            if not allowed:
                return JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    content={
                        "detail": "Rate limit exceeded. Please retry later.",
                        "error_code": "rate_limit_exceeded",
                    },
                    headers={"Retry-After": str(retry_after)},
                )

        response = await call_next(request)
        duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        logger.info(
            "HTTP request handled",
            extra={
                "method": request.method,
                "path": path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            },
        )
        return response

    @app.exception_handler(HTTPException)
    async def http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail, "error_code": "http_error"},
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={"detail": exc.errors(), "error_code": "validation_error"},
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled server exception: %s", type(exc).__name__)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "Internal server error.", "error_code": "internal_error"},
        )

    @app.get("/api/health", response_model=HealthResponse, tags=["health"])
    def health_check() -> HealthResponse:
        cfg = get_settings()
        db_ok = False
        try:
            with get_engine().connect() as conn:
                conn.execute(text("SELECT 1"))
            db_ok = True
        except Exception:
            db_ok = False

        ext_tool, _ = EpubValidator._find_external_validator()
        return HealthResponse(
            status="ok" if db_ok else "degraded",
            app_name=cfg.app_name,
            version=cfg.app_version,
            environment=cfg.app_env,
            database_ok=db_ok,
            dependencies={
                "gemini_configured": bool((cfg.gemini_api_key or "").strip()),
                "gemini_model": cfg.gemini_model,
                "playwright_available": KdpAutomationService.check_playwright_available(),
                "ocr": OcrService().capabilities(),
                "external_epub_validator": ext_tool or "internal_only",
            },
            uptime_seconds=round(max(0.0, time.monotonic() - _APP_START_MONOTONIC), 2),
        )

    app.include_router(upload.router)
    app.include_router(extraction.router)
    app.include_router(metadata.router)
    app.include_router(cover.router)
    app.include_router(epub.router)
    app.include_router(publishing.router)
    app.include_router(jobs.router)

    return app


app = create_app()
