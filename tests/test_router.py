from __future__ import annotations

from datetime import date

from app.router import route_extraction
from app.schemas import ExtractionResult, InvoiceData, LineItem, ValidationFlag


def _valid_invoice(**overrides) -> InvoiceData:
    payload = {
        "invoice_number": "FAC-2026-0100",
        "issue_date": "2026-10-20",
        "vendor_name": "مؤسسة المتوسط / Entreprise Méditerranée",
        "vendor_tax_id": "1234567/R/A/M/000",
        "currency": "TND",
        "line_items": [
            LineItem(description="Service IT", quantity=1, unit_price=200.0, line_total=200.0),
        ],
        "subtotal_ht": 200.0,
        "tax_tva": 38.0,
        "total_ttc": 238.0,
    }
    payload.update(overrides)
    return InvoiceData(**payload)


def test_auto_approved_above_threshold_and_valid() -> None:
    result = ExtractionResult(
        data=_valid_invoice(),
        raw_confidence=0.92,
        latency_ms=420.0,
        pipeline_name="ocr_llm",
    )
    decision = route_extraction(result, reference_date=date(2026, 11, 1))
    assert decision.status == "AUTO_APPROVED"
    assert decision.review_reasons == []
    assert decision.validation_flags == []


def test_auto_approved_at_exact_threshold() -> None:
    result = ExtractionResult(
        data=_valid_invoice(),
        raw_confidence=0.85,
        latency_ms=300.0,
        pipeline_name="vlm",
    )
    decision = route_extraction(result, reference_date=date(2026, 11, 1))
    assert decision.status == "AUTO_APPROVED"
    assert decision.review_reasons == []


def test_low_confidence_routes_to_needs_review() -> None:
    result = ExtractionResult(
        data=_valid_invoice(),
        raw_confidence=0.84,
        latency_ms=350.0,
        pipeline_name="ocr_llm",
    )
    decision = route_extraction(result, reference_date=date(2026, 11, 1))
    assert decision.status == "NEEDS_REVIEW"
    assert len(decision.review_reasons) == 1
    assert "0.84 < 0.85" in decision.review_reasons[0]


def test_critical_validator_flag_overrides_high_confidence() -> None:
    bad_invoice = _valid_invoice(total_ttc=250.0)
    result = ExtractionResult(
        data=bad_invoice,
        raw_confidence=0.99,
        latency_ms=250.0,
        pipeline_name="vlm",
    )
    decision = route_extraction(result, reference_date=date(2026, 11, 1))
    assert decision.status == "NEEDS_REVIEW"
    assert any("TOTAL_MISMATCH" in reason for reason in decision.review_reasons)


def test_schema_invalid_routes_to_needs_review() -> None:
    result = ExtractionResult(
        data=None,
        raw_confidence=0.95,
        latency_ms=500.0,
        pipeline_name="ocr_llm",
        schema_valid=False,
        schema_errors=["issue_date: invalid format"],
    )
    decision = route_extraction(result, reference_date=date(2026, 11, 1))
    assert decision.status == "NEEDS_REVIEW"
    assert any("Schema validation failed" in reason for reason in decision.review_reasons)
    assert any("issue_date" in reason for reason in decision.review_reasons)


def test_warning_flag_does_not_trigger_review_when_confident() -> None:
    warning = ValidationFlag(
        code="CUSTOM_WARNING",
        field="vendor_name",
        message="Minor formatting warning",
        severity="warning",
    )
    result = ExtractionResult(
        data=_valid_invoice(),
        raw_confidence=0.90,
        latency_ms=180.0,
        pipeline_name="ocr_llm",
    )
    decision = route_extraction(
        result,
        validation_flags=[warning],
        reference_date=date(2026, 11, 1),
    )
    assert decision.status == "AUTO_APPROVED"
    assert decision.review_reasons == []
    assert decision.validation_flags == [warning]


def test_multiple_failures_accumulate_reasons() -> None:
    bad_invoice = _valid_invoice(
        vendor_tax_id="BAD-MF",
        total_ttc=999.0,
        issue_date="2026-12-01",
    )
    result = ExtractionResult(
        data=bad_invoice,
        raw_confidence=0.60,
        latency_ms=410.0,
        pipeline_name="vlm",
    )
    decision = route_extraction(result, reference_date=date(2026, 11, 1))
    assert decision.status == "NEEDS_REVIEW"
    joined = "\n".join(decision.review_reasons)
    assert "0.60 < 0.85" in joined
    assert "TOTAL_MISMATCH" in joined
    assert "FUTURE_ISSUE_DATE" in joined
    assert "INVALID_TAX_ID" in joined


def test_custom_confidence_threshold() -> None:
    result = ExtractionResult(
        data=_valid_invoice(),
        raw_confidence=0.78,
        latency_ms=200.0,
        pipeline_name="ocr_llm",
    )
    decision = route_extraction(
        result,
        confidence_threshold=0.75,
        reference_date=date(2026, 11, 1),
    )
    assert decision.status == "AUTO_APPROVED"
