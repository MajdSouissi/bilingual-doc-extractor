from __future__ import annotations

import json
import os
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.schemas import (
    ExtractionStatus,
    InvoiceData,
    ResolveReviewResponse,
    ReviewItem,
    ValidationFlag,
)

DEFAULT_DB_PATH = "data/extractions.db"


def get_db_path(db_path: str | Path | None = None) -> Path:
    """Resolve the SQLite database path from argument or DB_PATH env var."""
    if db_path is not None:
        return Path(db_path)
    return Path(os.getenv("DB_PATH", DEFAULT_DB_PATH))


def _connect(db_path: str | Path | None = None) -> sqlite3.Connection:
    path = get_db_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: str | Path | None = None) -> Path:
    """Create the jobs table if it does not already exist."""
    path = get_db_path(db_path)
    with _connect(path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS jobs (
                job_id TEXT PRIMARY KEY,
                filename TEXT NOT NULL,
                image_path TEXT NOT NULL,
                pipeline_name TEXT NOT NULL,
                status TEXT NOT NULL,
                confidence REAL NOT NULL,
                extracted_json TEXT,
                raw_output TEXT,
                review_reasons_json TEXT NOT NULL,
                validation_flags_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.commit()
    return path


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def save_job(
    *,
    filename: str,
    image_path: str,
    pipeline_name: str,
    status: ExtractionStatus | str,
    confidence: float,
    data: InvoiceData | dict[str, Any] | None = None,
    raw_output: dict[str, Any] | str | None = None,
    review_reasons: list[str] | None = None,
    validation_flags: list[ValidationFlag] | None = None,
    job_id: str | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Persist an extraction job into SQLite."""
    resolved_id = job_id or str(uuid.uuid4())
    status_str = status.value if isinstance(status, ExtractionStatus) else str(status)
    now = _utc_now_iso()

    if isinstance(data, InvoiceData):
        extracted_json = data.model_dump_json()
    elif isinstance(data, dict):
        extracted_json = json.dumps(data, ensure_ascii=False)
    else:
        extracted_json = None

    if isinstance(raw_output, dict):
        raw_output_str = json.dumps(raw_output, ensure_ascii=False)
    elif raw_output is not None:
        raw_output_str = str(raw_output)
    else:
        raw_output_str = None

    reasons_json = json.dumps(review_reasons or [], ensure_ascii=False)
    flags_json = json.dumps(
        [f.model_dump(mode="json") for f in (validation_flags or [])],
        ensure_ascii=False,
    )

    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO jobs (
                job_id, filename, image_path, pipeline_name, status, confidence,
                extracted_json, raw_output, review_reasons_json, validation_flags_json,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                resolved_id,
                filename,
                image_path,
                pipeline_name,
                status_str,
                float(confidence),
                extracted_json,
                raw_output_str,
                reasons_json,
                flags_json,
                now,
                now,
            ),
        )
        conn.commit()

    return {
        "job_id": resolved_id,
        "filename": filename,
        "image_path": image_path,
        "pipeline_name": pipeline_name,
        "status": status_str,
        "confidence": float(confidence),
        "created_at": now,
        "updated_at": now,
    }


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    extracted = json.loads(row["extracted_json"]) if row["extracted_json"] else None
    reasons = json.loads(row["review_reasons_json"])
    flags = json.loads(row["validation_flags_json"])
    return {
        "job_id": row["job_id"],
        "filename": row["filename"],
        "image_path": row["image_path"],
        "pipeline_name": row["pipeline_name"],
        "status": row["status"],
        "confidence": row["confidence"],
        "data": extracted,
        "raw_output": row["raw_output"],
        "review_reasons": reasons,
        "validation_flags": flags,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def get_job(job_id: str, db_path: str | Path | None = None) -> dict[str, Any] | None:
    """Fetch a single extraction job by ID."""
    with _connect(db_path) as conn:
        row = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
    if row is None:
        return None
    return _row_to_dict(row)


def list_pending_reviews(db_path: str | Path | None = None) -> list[ReviewItem]:
    """Return all jobs currently awaiting human review, newest first."""
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM jobs WHERE status = ? ORDER BY created_at DESC",
            (ExtractionStatus.NEEDS_REVIEW.value,),
        ).fetchall()

    items: list[ReviewItem] = []
    for row in rows:
        record = _row_to_dict(row)
        items.append(
            ReviewItem(
                job_id=record["job_id"],
                filename=record["filename"],
                image_path=record["image_path"],
                pipeline_name=record["pipeline_name"],
                status=ExtractionStatus(record["status"]),
                confidence=record["confidence"],
                data=record["data"],
                review_reasons=record["review_reasons"],
                validation_flags=[ValidationFlag(**f) for f in record["validation_flags"]],
                created_at=record["created_at"],
            )
        )
    return items


def resolve_review(
    job_id: str,
    data: InvoiceData,
    db_path: str | Path | None = None,
) -> ResolveReviewResponse | None:
    """Save human-corrected invoice JSON and mark the job APPROVED_BY_HUMAN."""
    now = _utc_now_iso()
    with _connect(db_path) as conn:
        cursor = conn.execute(
            """
            UPDATE jobs
            SET extracted_json = ?, status = ?, updated_at = ?
            WHERE job_id = ?
            """,
            (
                data.model_dump_json(),
                ExtractionStatus.APPROVED_BY_HUMAN.value,
                now,
                job_id,
            ),
        )
        conn.commit()
        if cursor.rowcount == 0:
            return None

    return ResolveReviewResponse(
        job_id=job_id,
        status=ExtractionStatus.APPROVED_BY_HUMAN,
        data=data,
    )
