from __future__ import annotations

import os
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from app.db import init_db, list_pending_reviews, resolve_review, save_job
from app.pipelines import ocr_llm, vlm
from app.router import route_extraction
from app.schemas import (
    ExtractionResponse,
    ExtractionStatus,
    ResolveReviewRequest,
    ResolveReviewResponse,
    ReviewItem,
)

ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg"}


def get_uploads_dir() -> Path:
    return Path(os.getenv("UPLOADS_DIR", "data/uploads"))


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    init_db()
    get_uploads_dir().mkdir(parents=True, exist_ok=True)
    yield


app = FastAPI(
    title="Bilingual Tunisian Invoice Extractor",
    version="0.1.0",
    lifespan=lifespan,
)


@app.get("/health")
def health() -> dict[str, str]:
    """Simple liveness endpoint."""
    return {"status": "ok"}


@app.post("/extract", response_model=ExtractionResponse)
async def extract_invoice_endpoint(
    file: Annotated[UploadFile, File(...)],
    pipeline: Annotated[Literal["ocr_llm", "vlm"], Query()] = "ocr_llm",
) -> ExtractionResponse:
    """Upload a bilingual invoice image, run extraction + routing, and persist to SQLite."""
    original_name = Path(file.filename or "invoice.png").name
    ext = Path(original_name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file extension '{ext}'. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")

    job_id = str(uuid.uuid4())
    uploads_dir = get_uploads_dir()
    uploads_dir.mkdir(parents=True, exist_ok=True)
    stored_filename = f"{job_id}_{original_name}"
    saved_path = uploads_dir / stored_filename
    saved_path.write_bytes(content)

    extractor = ocr_llm.extract_invoice if pipeline == "ocr_llm" else vlm.extract_invoice
    result = await run_in_threadpool(extractor, saved_path)
    decision = route_extraction(result)
    status = ExtractionStatus(decision.status)
    public_image_path = f"/uploads/{stored_filename}"

    save_job(
        job_id=job_id,
        filename=original_name,
        image_path=public_image_path,
        pipeline_name=result.pipeline_name,
        status=status,
        confidence=decision.confidence,
        data=result.data,
        raw_output=result.raw_output,
        review_reasons=decision.review_reasons,
        validation_flags=decision.validation_flags,
    )

    return ExtractionResponse(
        job_id=job_id,
        status=status,
        pipeline_name=result.pipeline_name,
        confidence=decision.confidence,
        latency_ms=result.latency_ms,
        data=result.data,
        raw_output=result.raw_output,
        review_reasons=decision.review_reasons,
        validation_flags=decision.validation_flags,
    )


@app.get("/reviews", response_model=list[ReviewItem])
def get_reviews() -> list[ReviewItem]:
    """Return all extractions awaiting human review."""
    return list_pending_reviews()


@app.post("/reviews/{job_id}/resolve", response_model=ResolveReviewResponse)
def resolve_review_endpoint(job_id: str, payload: ResolveReviewRequest) -> ResolveReviewResponse:
    """Persist human-corrected invoice JSON and mark job APPROVED_BY_HUMAN."""
    resolved = resolve_review(job_id, payload.data)
    if resolved is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found")
    return resolved


@app.get("/uploads/{filename}")
def get_uploaded_image(filename: str) -> FileResponse:
    """Serve uploaded invoice images for the Streamlit review UI."""
    safe_name = Path(filename).name
    target = get_uploads_dir() / safe_name
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Uploaded image not found")
    return FileResponse(target)
