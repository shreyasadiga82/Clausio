"""FastAPI application entrypoint with CORS, request IDs, structured logging, and OpenAPI."""

from __future__ import annotations

import logging
import os
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from clausio.api.routes import auth, documents, eval_settings, kb, qa
from clausio.api.state import ROOT, AppState

logger = logging.getLogger("clausio.api")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)


def env_auth_enabled() -> bool:
    """Return True only when CLAUSIO_AUTH explicitly enables multi-user login mode."""
    return os.environ.get("CLAUSIO_AUTH", "").strip().lower() in {"1", "true", "on", "yes"}


def env_preload_corpus(require_auth: bool) -> bool:
    """Return True in Demo Mode or when CLAUSIO_PRELOAD_CORPUS=on."""
    raw = os.environ.get("CLAUSIO_PRELOAD_CORPUS", "").strip().lower()
    if raw in {"1", "true", "on", "yes"}:
        return True
    if raw in {"0", "false", "off", "no"}:
        return False
    return not require_auth


def create_app(
    *,
    preload_corpus: bool | None = None,
    require_auth: bool | None = None,
    db_path: Path | str | None = None,
) -> FastAPI:
    """Create and configure the Clausio FastAPI application (defaults to Demo Mode)."""
    effective_require_auth = env_auth_enabled() if require_auth is None else require_auth
    effective_preload = (
        env_preload_corpus(effective_require_auth) if preload_corpus is None else preload_corpus
    )
    shared_state = AppState(
        preload_corpus=effective_preload,
        require_auth=effective_require_auth,
        db_path=db_path,
    )

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        if getattr(application.state, "clausio", None) is None:
            application.state.clausio = shared_state
        yield

    application = FastAPI(
        title="Clausio API",
        version="0.2.0",
        description=(
            "Explainable Document Question Answering via Knowledge Bases and Logical Inference "
            "(zero core NLP/RAG; Demo Mode by default, optional role-separated Auth via CLAUSIO_AUTH=on)."
        ),
        lifespan=lifespan,
    )
    application.state.clausio = shared_state

    allowed_origins = list(
        {
            shared_state.auth_config.public_url.rstrip("/"),
            "http://127.0.0.1:5173",
            "http://localhost:5173",
            "http://127.0.0.1:5179",
            "http://localhost:5179",
            "http://127.0.0.1:4173",
            "http://localhost:4173",
            "http://127.0.0.1:8000",
            "http://localhost:8000",
        }
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.middleware("http")
    async def request_id_and_logging(request: Request, call_next: Any) -> Response:
        req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())[:8]
        t0 = time.perf_counter()
        response: Response = await call_next(request)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        response.headers["X-Request-ID"] = req_id
        logger.info(
            '{"request_id": "%s", "method": "%s", "path": "%s", "status": %d, "ms": %.2f}',
            req_id,
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
        )
        return response

    web_dist = ROOT / "web" / "dist"
    index_file = web_dist / "index.html"
    assets_dir = web_dist / "assets"
    if assets_dir.is_dir():
        application.mount("/assets", StaticFiles(directory=str(assets_dir)), name="web-assets")

    _spa_skip_prefixes = (
        "/docs",
        "/redoc",
        "/openapi.json",
        "/assets",
        "/auth/",
        "/events/",
        "/health",
        "/eval/report-pack.zip",
        "/kb/export",
    )

    @application.middleware("http")
    async def spa_html_fallback(request: Request, call_next: Any) -> Response:
        if request.method == "GET" and index_file.is_file():
            req_path = request.url.path
            rel_name = req_path.lstrip("/")
            if rel_name and "/" not in rel_name:
                static_cand = (web_dist / rel_name).resolve()
                if static_cand.is_file() and web_dist.resolve() in static_cand.parents:
                    return FileResponse(static_cand)
            accept = request.headers.get("accept", "").lower()
            if req_path == "/" or (
                "text/html" in accept and not req_path.startswith(_spa_skip_prefixes)
            ):
                return FileResponse(
                    index_file,
                    headers={"Vary": "Accept", "Cache-Control": "no-store"},
                )
        response: Response = await call_next(request)
        return response

    @application.get("/health", tags=["health"])
    def health(request: Request) -> dict[str, object]:
        state: AppState = request.app.state.clausio
        clauses_count = sum(len(d.clauses) for d in state.documents.values())
        return {
            "status": "ok",
            "documents": len(state.documents),
            "clauses": clauses_count,
            "rules": len(state.kb.rules),
            "facts": len(state.kb.facts),
            "kb_version": state.kb.version,
            "workspace_revision": state.sync.revision,
            "llm_enabled": state.settings.llm.enabled,
            "require_auth": state.require_auth,
            "demo_mode": not state.require_auth,
        }

    application.include_router(auth.router)
    application.include_router(documents.router)
    application.include_router(kb.router)
    application.include_router(qa.router)
    application.include_router(eval_settings.router)
    return application


app = create_app()
