"""Document upload, listing, and detail endpoints."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile

from clausio.api.deps import require_admin, require_user
from clausio.api.schemas import DocumentSummary, DocumentUploadResponse
from clausio.api.state import AppState
from clausio.api.storage import UserRecord
from clausio.ingest import Document

MAX_UPLOAD_BYTES = 20 * 1024 * 1024

router = APIRouter(tags=["documents"])


def _state(request: Request) -> AppState:
    return request.app.state.clausio  # type: ignore[no-any-return]


@router.get("/documents", response_model=list[DocumentSummary])
def list_documents(
    request: Request,
    _user: Annotated[UserRecord, Depends(require_user)],
) -> list[DocumentSummary]:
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
def get_document(
    doc_id: str,
    request: Request,
    _user: Annotated[UserRecord, Depends(require_user)],
) -> Document:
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
    admin: Annotated[UserRecord, Depends(require_admin)],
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
        total_bytes = 0
        with tmp_path.open("wb") as out:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > MAX_UPLOAD_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail=f"File exceeds maximum 20 MB upload limit ({total_bytes} bytes).",
                    )
                out.write(chunk)
        if total_bytes == 0:
            raise HTTPException(status_code=400, detail="Uploaded file is empty.")
        try:
            doc, report = state.ingest_and_extract(tmp_path, doc_id=doc_id, uploaded_by=admin.id)
        except Exception as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Unable to ingest '{filename}': {exc}",
            ) from exc

    return DocumentUploadResponse(
        document=doc,
        extraction=report,
        kb_version=state.kb.version,
    )


@router.delete("/documents/{doc_id}")
def delete_document(
    doc_id: str,
    request: Request,
    admin: Annotated[UserRecord, Depends(require_admin)],
) -> dict[str, object]:
    """Delete a document and its provenance-linked facts, rules, and review items."""
    state = _state(request)
    if not state.delete_document(doc_id, actor_id=admin.id):
        raise HTTPException(status_code=404, detail=f"Document '{doc_id}' not found")
    return {"deleted": True, "doc_id": doc_id, "kb_version": state.kb.version}
