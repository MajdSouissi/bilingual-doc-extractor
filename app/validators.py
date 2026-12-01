from __future__ import annotations

import re
from datetime import date

from app.schemas import InvoiceData, ValidationFlag

MATH_TOLERANCE = 0.05
# Tunisian Matricule Fiscal: 7 digits, optional '/', control letter, TVA code, category, 3-digit branch
MATRICULE_FISCAL_RE = re.compile(r"^\d{7}/?[A-Z]/[ABPDN]/[MCPNE]/\d{3}$")


def validate_invoice(
    invoice: InvoiceData,
    *,
    tolerance: float = MATH_TOLERANCE,
    reference_date: date | None = None,
) -> list[ValidationFlag]:
    """Run deterministic arithmetic, date, and Tunisian Matricule Fiscal checks."""
    flags: list[ValidationFlag] = []
    # Small epsilon prevents IEEE-754 float representation noise (e.g. 0.050000000000000044)
    # from falsely failing exact boundary tolerances.
    effective_tolerance = tolerance + 1e-9

    if invoice.total_ttc <= 0:
        flags.append(
            ValidationFlag(
                code="MISSING_OR_ZERO_TOTAL",
                field="total_ttc",
                message=f"total_ttc must be greater than 0 (got {invoice.total_ttc:.3f})",
                severity="critical",
            )
        )

    ttc_diff = abs((invoice.subtotal_ht + invoice.tax_tva) - invoice.total_ttc)
    if ttc_diff > effective_tolerance:
        flags.append(
            ValidationFlag(
                code="TOTAL_MISMATCH",
                field="total_ttc",
                message=(
                    f"subtotal_ht ({invoice.subtotal_ht:.3f}) + tax_tva ({invoice.tax_tva:.3f}) "
                    f"!= total_ttc ({invoice.total_ttc:.3f}); diff={ttc_diff:.3f}"
                ),
                severity="critical",
            )
        )

    if not invoice.line_items:
        flags.append(
            ValidationFlag(
                code="EMPTY_LINE_ITEMS",
                field="line_items",
                message="Invoice contains no line items",
                severity="critical",
            )
        )
    else:
        for idx, item in enumerate(invoice.line_items):
            expected_line_total = item.quantity * item.unit_price
            item_diff = abs(expected_line_total - item.line_total)
            if item_diff > effective_tolerance:
                flags.append(
                    ValidationFlag(
                        code="LINE_ITEM_MATH_MISMATCH",
                        field=f"line_items[{idx}].line_total",
                        message=(
                            f"Line {idx} quantity ({item.quantity:g}) * unit_price "
                            f"({item.unit_price:.3f}) != line_total ({item.line_total:.3f}); "
                            f"diff={item_diff:.3f}"
                        ),
                        severity="critical",
                    )
                )

        items_sum = sum(item.line_total for item in invoice.line_items)
        ht_diff = abs(items_sum - invoice.subtotal_ht)
        if ht_diff > effective_tolerance:
            flags.append(
                ValidationFlag(
                    code="LINE_ITEMS_SUM_MISMATCH",
                    field="subtotal_ht",
                    message=(
                        f"Sum of line_items ({items_sum:.3f}) != subtotal_ht "
                        f"({invoice.subtotal_ht:.3f}); diff={ht_diff:.3f}"
                    ),
                    severity="critical",
                )
            )

    today = reference_date or date.today()
    if invoice.issue_date > today:
        flags.append(
            ValidationFlag(
                code="FUTURE_ISSUE_DATE",
                field="issue_date",
                message=(
                    f"issue_date ({invoice.issue_date.isoformat()}) is in the future "
                    f"(reference date: {today.isoformat()})"
                ),
                severity="critical",
            )
        )

    if not MATRICULE_FISCAL_RE.fullmatch(invoice.vendor_tax_id):
        flags.append(
            ValidationFlag(
                code="INVALID_TAX_ID",
                field="vendor_tax_id",
                message=(
                    f"vendor_tax_id '{invoice.vendor_tax_id}' does not match Tunisian "
                    "Matricule Fiscal format NNNNNNN/X/[ABPDN]/[MCPNE]/NNN"
                ),
                severity="critical",
            )
        )

    return flags
