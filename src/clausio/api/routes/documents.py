"""Document upload, listing, and detail endpoints."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, File, HTTPException, Request, UploadFile

from clausio.api.schemas import DocumentSummary, DocumentUploadResponse
from clausio.api.state import AppState
from clausio.ingest import Document

router = APIRouter(tags=["documents"])


def _state(request: Request) -> AppState:
    return request.app.state.clausio  # type: ignore[no-any-return]


@router.get("/documents", response_model=list[DocumentSummary])
def list_documents(request: Request) -> list[DocumentSummary]:
    """List all ingested documents in the current workspace."""
    state = _state(request)
    return [
        DocumentSummary(
            id=d.id,
            title=d.title,
            pages=d.pages,
            clauses_count=len(d.clauses),
            tables_count=len(d.tables),
            warnings_count=len(d.warnings),
        )
        for d in state.documents.values()
    ]


@router.get("/documents/{doc_id}", response_model=Document)
def get_document(doc_id: str, request: Request) -> Document:
    """Return full clause tree, tables, and warnings for a specific document."""
    state = _state(request)
    doc = state.documents.get(doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail=f"Document '{doc_id}' not found")
    return doc


@router.post("/documents", response_model=DocumentUploadResponse)
async def upload_document(
    request: Request,
    file: Annotated[UploadFile, File(...)],
) -> DocumentUploadResponse:
    """Upload a DOCX, PDF, or TXT document, ingest it, and run declarative extraction."""
    state = _state(request)
    filename = file.filename or "uploaded.txt"
    suffix = Path(filename).suffix.lower()
    if suffix not in {".docx", ".pdf", ".txt", ".md"}:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{suffix}'. Allowed: .docx, .pdf, .txt, .md",
        )

    doc_id = Path(filename).stem
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir) / filename
        with tmp_path.open("wb") as out:
            shutil.copyfileobj(file.file, out)
        doc, report = state.ingest_and_extract(tmp_path, doc_id=doc_id)

    return DocumentUploadResponse(
        document=doc,
        extraction=report,
        kb_version=state.kb.version,
    )
