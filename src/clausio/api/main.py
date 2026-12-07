"""FastAPI application entrypoint with CORS, request IDs, structured logging, and OpenAPI."""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from clausio.api.routes import auth, documents, eval_settings, kb, qa
from clausio.api.state import AppState

logger = logging.getLogger("clausio.api")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)


def create_app(
    *,
    preload_corpus: bool = False,
    require_auth: bool = True,
    db_path: Path | str | None = None,
) -> FastAPI:
    """Create and configure the Clausio FastAPI application."""
    shared_state = AppState(
        preload_corpus=preload_corpus,
        require_auth=require_auth,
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
            "(zero core NLP/RAG, role-separated Admin/User workspace with SQLite + SSE sync)."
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

    @application.get("/health", tags=["health"])
    def health(request: Request) -> dict[str, object]:
        state: AppState = request.app.state.clausio
        return {
            "status": "ok",
            "documents": len(state.documents),
            "rules": len(state.kb.rules),
            "facts": len(state.kb.facts),
            "kb_version": state.kb.version,
            "workspace_revision": state.sync.revision,
            "llm_enabled": state.settings.llm.enabled,
            "require_auth": state.require_auth,
        }

    application.include_router(auth.router)
    application.include_router(documents.router)
    application.include_router(kb.router)
    application.include_router(qa.router)
    application.include_router(eval_settings.router)
    return application


app = create_app(preload_corpus=False, require_auth=True)
