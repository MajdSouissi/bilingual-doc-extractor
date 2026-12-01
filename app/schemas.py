from __future__ import annotations

import re
from datetime import date, datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class ExtractionStatus(str, Enum):
    """Workflow states for an invoice extraction job."""

    AUTO_APPROVED = "AUTO_APPROVED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    APPROVED_BY_HUMAN = "APPROVED_BY_HUMAN"


class LineItem(BaseModel):
    """Single billed line item on an invoice."""

    model_config = ConfigDict(str_strip_whitespace=True)

    description: str = Field(..., min_length=1, description="Item description (Arabic or French)")
    quantity: float = Field(..., gt=0, description="Item quantity")
    unit_price: float = Field(..., ge=0, description="Unit price excluding tax")
    line_total: float = Field(..., ge=0, description="Line total excluding tax")


class InvoiceData(BaseModel):
    """Strict schema for an extracted Tunisian bilingual invoice."""

    model_config = ConfigDict(str_strip_whitespace=True)

    invoice_number: str = Field(..., min_length=1, description="Invoice number/identifier")
    issue_date: date = Field(..., description="Issue date in ISO YYYY-MM-DD format")
    vendor_name: str = Field(..., min_length=1, description="Vendor name in Arabic or French")
    vendor_tax_id: str = Field(
        ...,
        min_length=1,
        description="Tunisian Matricule Fiscal (e.g., 1234567/R/A/M/000 or 1234567R/A/M/000)",
    )
    currency: str = Field(default="TND", min_length=1, description="Currency code")
    line_items: list[LineItem] = Field(default_factory=list, description="Invoice line items")
    subtotal_ht: float = Field(..., ge=0, description="Subtotal excluding tax (HT)")
    tax_tva: float = Field(..., ge=0, description="Tax amount (TVA)")
    total_ttc: float = Field(..., ge=0, description="Total including tax (TTC)")

    @field_validator("issue_date", mode="before")
    @classmethod
    def _parse_strict_iso_date(cls, value: Any) -> date:
        if isinstance(value, date) and not isinstance(value, datetime):
            return value
        if isinstance(value, str):
            text = value.strip()
            if not ISO_DATE_RE.fullmatch(text):
                raise ValueError("issue_date must match ISO format YYYY-MM-DD")
            try:
                return date.fromisoformat(text)
            except ValueError as exc:
                raise ValueError("issue_date is not a valid calendar date") from exc
        raise ValueError("issue_date must be an ISO date string (YYYY-MM-DD)")


class ValidationFlag(BaseModel):
    """Structured deterministic validation finding."""

    code: str = Field(..., min_length=1)
    field: str = Field(..., min_length=1)
    message: str = Field(..., min_length=1)
    severity: Literal["critical", "warning"] = "critical"


class ExtractionResult(BaseModel):
    """Unified output returned by both OCR+LLM and VLM extraction pipelines."""

    data: InvoiceData | None = None
    raw_confidence: float = Field(..., ge=0.0, le=1.0)
    latency_ms: float = Field(..., ge=0.0)
    pipeline_name: str = Field(..., min_length=1)
    schema_valid: bool = True
    schema_errors: list[str] = Field(default_factory=list)
    raw_output: dict[str, Any] | str | None = None

    @model_validator(mode="after")
    def _sync_schema_validity(self) -> ExtractionResult:
        if self.data is None:
            self.schema_valid = False
        return self


class RoutingDecision(BaseModel):
    """Explainable routing outcome produced from confidence, schema, and validators."""

    status: Literal["AUTO_APPROVED", "NEEDS_REVIEW"]
    confidence: float = Field(..., ge=0.0, le=1.0)
    review_reasons: list[str] = Field(default_factory=list)
    validation_flags: list[ValidationFlag] = Field(default_factory=list)


class ExtractionResponse(BaseModel):
    """API response returned by POST /extract."""

    job_id: str
    status: ExtractionStatus
    pipeline_name: str
    confidence: float = Field(..., ge=0.0, le=1.0)
    latency_ms: float = Field(..., ge=0.0)
    data: InvoiceData | None = None
    raw_output: dict[str, Any] | str | None = None
    review_reasons: list[str] = Field(default_factory=list)
    validation_flags: list[ValidationFlag] = Field(default_factory=list)


class ReviewItem(BaseModel):
    """Pending review item returned by GET /reviews."""

    job_id: str
    filename: str
    image_path: str
    pipeline_name: str
    status: ExtractionStatus
    confidence: float = Field(..., ge=0.0, le=1.0)
    data: dict[str, Any] | None = None
    review_reasons: list[str] = Field(default_factory=list)
    validation_flags: list[ValidationFlag] = Field(default_factory=list)
    created_at: str


class ResolveReviewRequest(BaseModel):
    """Human-corrected invoice payload submitted to POST /reviews/{job_id}/resolve."""

    data: InvoiceData


class ResolveReviewResponse(BaseModel):
    """API response returned after a human review is resolved."""

    job_id: str
    status: ExtractionStatus
    data: InvoiceData
