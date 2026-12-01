from __future__ import annotations

from datetime import date

from app.schemas import ExtractionResult, RoutingDecision, ValidationFlag
from app.validators import validate_invoice

DEFAULT_CONFIDENCE_THRESHOLD = 0.85


def route_extraction(
    result: ExtractionResult,
    *,
    validation_flags: list[ValidationFlag] | None = None,
    confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
    reference_date: date | None = None,
) -> RoutingDecision:
    """Route an extraction to AUTO_APPROVED or NEEDS_REVIEW with explicit reasons."""
    schema_ok = result.schema_valid and result.data is not None

    if validation_flags is not None:
        flags = list(validation_flags)
    elif result.data is not None:
        flags = validate_invoice(result.data, reference_date=reference_date)
    else:
        flags = []

    review_reasons: list[str] = []

    if not schema_ok:
        if result.schema_errors:
            review_reasons.append(f"Schema validation failed: {'; '.join(result.schema_errors)}")
        else:
            review_reasons.append("Schema validation failed: extracted invoice data is missing")

    if result.raw_confidence < confidence_threshold:
        review_reasons.append(
            f"Low extraction confidence ({result.raw_confidence:.2f} < {confidence_threshold:.2f})"
        )

    for flag in flags:
        if flag.severity == "critical":
            review_reasons.append(f"[{flag.code}] {flag.message}")

    status = "NEEDS_REVIEW" if review_reasons else "AUTO_APPROVED"
    return RoutingDecision(
        status=status,
        confidence=result.raw_confidence,
        review_reasons=review_reasons,
        validation_flags=flags,
    )
