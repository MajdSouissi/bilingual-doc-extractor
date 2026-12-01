from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError

from app.schemas import InvoiceData, LineItem
from app.validators import validate_invoice


def _make_valid_invoice(**overrides) -> InvoiceData:
    payload = {
        "invoice_number": "FAC-2026-0042",
        "issue_date": "2026-10-15",
        "vendor_name": "شركة النور للتجهيز / Société Ennour",
        "vendor_tax_id": "1234567/R/A/M/000",
        "currency": "TND",
        "line_items": [
            {
                "description": "خدمة استشارية / Prestation conseil",
                "quantity": 2,
                "unit_price": 150.0,
                "line_total": 300.0,
            },
            {
                "description": "لوازم مكتبية / Fournitures bureau",
                "quantity": 1,
                "unit_price": 100.0,
                "line_total": 100.0,
            },
        ],
        "subtotal_ht": 400.0,
        "tax_tva": 76.0,
        "total_ttc": 476.0,
    }
    payload.update(overrides)
    return InvoiceData(**payload)


def test_valid_bilingual_invoice_passes() -> None:
    invoice = _make_valid_invoice()
    flags = validate_invoice(invoice, reference_date=date(2026, 11, 1))
    assert flags == []


def test_total_ttc_within_tolerance_passes() -> None:
    invoice = _make_valid_invoice(total_ttc=476.05)
    flags = validate_invoice(invoice, reference_date=date(2026, 11, 1))
    assert flags == []


def test_total_ttc_mismatch_flagged() -> None:
    invoice = _make_valid_invoice(total_ttc=476.06)
    flags = validate_invoice(invoice, reference_date=date(2026, 11, 1))
    codes = [f.code for f in flags]
    assert "TOTAL_MISMATCH" in codes
    assert all(f.severity == "critical" for f in flags)


def test_line_items_sum_within_tolerance_passes() -> None:
    invoice = _make_valid_invoice(subtotal_ht=400.05, total_ttc=476.05)
    flags = validate_invoice(invoice, reference_date=date(2026, 11, 1))
    assert flags == []


def test_line_items_sum_mismatch_flagged() -> None:
    invoice = _make_valid_invoice(subtotal_ht=400.10, total_ttc=476.10)
    flags = validate_invoice(invoice, reference_date=date(2026, 11, 1))
    assert [f.code for f in flags] == ["LINE_ITEMS_SUM_MISMATCH"]


def test_single_line_item_math_mismatch_flagged() -> None:
    items = [
        LineItem(description="Article A", quantity=3, unit_price=50.0, line_total=160.0),
    ]
    invoice = _make_valid_invoice(
        line_items=items,
        subtotal_ht=160.0,
        tax_tva=30.4,
        total_ttc=190.4,
    )
    flags = validate_invoice(invoice, reference_date=date(2026, 11, 1))
    assert [f.code for f in flags] == ["LINE_ITEM_MATH_MISMATCH"]
    assert flags[0].field == "line_items[0].line_total"


def test_empty_line_items_flagged() -> None:
    invoice = _make_valid_invoice(line_items=[])
    flags = validate_invoice(invoice, reference_date=date(2026, 11, 1))
    assert [f.code for f in flags] == ["EMPTY_LINE_ITEMS"]


def test_zero_total_ttc_flagged() -> None:
    items = [LineItem(description="Gratuit", quantity=1, unit_price=0.0, line_total=0.0)]
    invoice = _make_valid_invoice(
        line_items=items,
        subtotal_ht=0.0,
        tax_tva=0.0,
        total_ttc=0.0,
    )
    flags = validate_invoice(invoice, reference_date=date(2026, 11, 1))
    assert [f.code for f in flags] == ["MISSING_OR_ZERO_TOTAL"]


def test_issue_date_equal_to_reference_date_passes() -> None:
    invoice = _make_valid_invoice(issue_date="2026-11-01")
    flags = validate_invoice(invoice, reference_date=date(2026, 11, 1))
    assert flags == []


def test_future_issue_date_flagged() -> None:
    invoice = _make_valid_invoice(issue_date="2026-11-02")
    flags = validate_invoice(invoice, reference_date=date(2026, 11, 1))
    assert [f.code for f in flags] == ["FUTURE_ISSUE_DATE"]


@pytest.mark.parametrize(
    "tax_id",
    [
        "1234567/R/A/M/000",
        "1234567R/A/M/000",
        "0987654/B/P/C/001",
        "7654321/K/N/P/012",
        "1122334/M/D/N/000",
        "5566778Z/B/E/003",
    ],
)
def test_valid_matricule_fiscal_formats(tax_id: str) -> None:
    invoice = _make_valid_invoice(vendor_tax_id=tax_id)
    flags = validate_invoice(invoice, reference_date=date(2026, 11, 1))
    assert flags == []


@pytest.mark.parametrize(
    "bad_tax_id",
    [
        "123456/R/A/M/000",      # 6 digits instead of 7
        "12345678/R/A/M/000",    # 8 digits instead of 7
        "1234567/A/M/000",       # missing TVA/control segment (4 segments)
        "1234567-R-A-M-000",     # wrong separator
        "1234567/r/A/M/000",     # lowercase control letter
        "1234567/R/Z/M/000",     # invalid TVA code (not in ABPDN)
        "1234567/R/A/X/000",     # invalid category code (not in MCPNE)
        "1234567/AB/A/M/000",    # two control letters
        "1234567/R/A/M/00",      # 2 branch digits
        "ABCDEFG/R/A/M/000",     # letters instead of digits
    ],
)
def test_invalid_matricule_fiscal_flagged(bad_tax_id: str) -> None:
    invoice = _make_valid_invoice(vendor_tax_id=bad_tax_id)
    flags = validate_invoice(invoice, reference_date=date(2026, 11, 1))
    assert [f.code for f in flags] == ["INVALID_TAX_ID"]


@pytest.mark.parametrize(
    "bad_date",
    [
        "15/10/2026",
        "20261015",
        "2026-02-30",
        "2026-10-15T10:00:00",
        1700000000,
    ],
)
def test_schema_rejects_non_iso_dates(bad_date) -> None:
    with pytest.raises(ValidationError):
        _make_valid_invoice(issue_date=bad_date)
