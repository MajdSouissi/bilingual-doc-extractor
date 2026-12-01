# Benchmark Results: OCR+LLM vs VLM on Tunisian Bilingual Invoices

Evaluated **20** invoice(s) across splits `clean, degraded`.

## Summary Table

| Pipeline | Split | Docs | Schema Validity | Math Pass | Key-Field Accuracy | Edge-Case Catch | Auto-Approved | Needs Review | Avg Latency (s/doc) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `ocr_llm` | `clean` | 20 | 100.0% | 45.0% | 80.0% | 3/3 (100.0%) | 30.0% | 70.0% | 14.25 |
| `ocr_llm` | `degraded` | 20 | 100.0% | 15.0% | 57.5% | 3/3 (100.0%) | 5.0% | 95.0% | 13.00 |
| `vlm` | `clean` | 20 | 100.0% | 30.0% | 74.2% | 3/3 (100.0%) | 20.0% | 80.0% | 28.51 |
| `vlm` | `degraded` | 20 | 100.0% | 15.0% | 55.8% | 3/3 (100.0%) | 10.0% | 90.0% | 28.25 |

## Key-Field Exact Match Breakdown

| Pipeline | Split | `invoice_number` | `issue_date` | `vendor_tax_id` | `subtotal_ht` | `tax_tva` | `total_ttc` |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `ocr_llm` | `clean` | 95.0% | 100.0% | 55.0% | 65.0% | 90.0% | 75.0% |
| `ocr_llm` | `degraded` | 100.0% | 80.0% | 15.0% | 45.0% | 55.0% | 50.0% |
| `vlm` | `clean` | 85.0% | 100.0% | 55.0% | 45.0% | 95.0% | 65.0% |
| `vlm` | `degraded` | 55.0% | 100.0% | 20.0% | 35.0% | 80.0% | 45.0% |

## Edge-Case Routing Verification (`invoice_18`, `invoice_19`, `invoice_20`)

| Doc | Split | Pipeline | Status | Validation Flags | Review Reasons |
| --- | --- | --- | --- | --- | --- |
| `invoice_18` | `clean` | `ocr_llm` | `NEEDS_REVIEW` | `TOTAL_MISMATCH` | [TOTAL_MISMATCH] subtotal_ht (2350.000) + tax_tva (446.500) != total_ttc (2806.500); diff=10.000 |
| `invoice_19` | `clean` | `ocr_llm` | `NEEDS_REVIEW` | `LINE_ITEM_MATH_MISMATCH, LINE_ITEMS_SUM_MISMATCH, INVALID_TAX_ID` | [LINE_ITEM_MATH_MISMATCH] Line 0 quantity (190) * unit_price (49.530) != line_total (876.270); diff=8534.430; [LINE_ITEMS_SUM_MISMATCH] Sum of line_items (2441.260) != subtotal_ht (950.000); diff=1491.260; [INVALID_TAX_ID] vendor_tax_id '1458920/X/Z/M/000' does not match Tunisian Matricule Fiscal format NNNNNNN/X/[ABPDN]/[MCPNE]/NNN |
| `invoice_20` | `clean` | `ocr_llm` | `NEEDS_REVIEW` | `LINE_ITEMS_SUM_MISMATCH` | [LINE_ITEMS_SUM_MISMATCH] Sum of line_items (900.000) != subtotal_ht (905.000); diff=5.000 |
| `invoice_18` | `degraded` | `ocr_llm` | `NEEDS_REVIEW` | `TOTAL_MISMATCH` | [TOTAL_MISMATCH] subtotal_ht (2350.000) + tax_tva (446.500) != total_ttc (2806.500); diff=10.000 |
| `invoice_19` | `degraded` | `ocr_llm` | `NEEDS_REVIEW` | `LINE_ITEMS_SUM_MISMATCH, INVALID_TAX_ID` | [LINE_ITEMS_SUM_MISMATCH] Sum of line_items (1775.000) != subtotal_ht (337.250); diff=1437.750; [INVALID_TAX_ID] vendor_tax_id '145890/X/Z/M/00' does not match Tunisian Matricule Fiscal format NNNNNNN/X/[ABPDN]/[MCPNE]/NNN |
| `invoice_20` | `degraded` | `ocr_llm` | `NEEDS_REVIEW` | `LINE_ITEMS_SUM_MISMATCH, INVALID_TAX_ID` | [LINE_ITEMS_SUM_MISMATCH] Sum of line_items (4280.000) != subtotal_ht (171.950); diff=4108.050; [INVALID_TAX_ID] vendor_tax_id '16341/R/A/M/00' does not match Tunisian Matricule Fiscal format NNNNNNN/X/[ABPDN]/[MCPNE]/NNN |
| `invoice_18` | `clean` | `vlm` | `NEEDS_REVIEW` | `TOTAL_MISMATCH` | [TOTAL_MISMATCH] subtotal_ht (2350.000) + tax_tva (446.500) != total_ttc (2806.500); diff=10.000 |
| `invoice_19` | `clean` | `vlm` | `NEEDS_REVIEW` | `LINE_ITEMS_SUM_MISMATCH, INVALID_TAX_ID` | [LINE_ITEMS_SUM_MISMATCH] Sum of line_items (1775.000) != subtotal_ht (950.000); diff=825.000; [INVALID_TAX_ID] vendor_tax_id '3000 صفاقس' does not match Tunisian Matricule Fiscal format NNNNNNN/X/[ABPDN]/[MCPNE]/NNN |
| `invoice_20` | `clean` | `vlm` | `NEEDS_REVIEW` | `LINE_ITEMS_SUM_MISMATCH` | [LINE_ITEMS_SUM_MISMATCH] Sum of line_items (900.000) != subtotal_ht (905.000); diff=5.000 |
| `invoice_18` | `degraded` | `vlm` | `NEEDS_REVIEW` | `TOTAL_MISMATCH, LINE_ITEM_MATH_MISMATCH, LINE_ITEM_MATH_MISMATCH, LINE_ITEMS_SUM_MISMATCH` | [TOTAL_MISMATCH] subtotal_ht (240.000) + tax_tva (446.500) != total_ttc (2806.500); diff=2120.000; [LINE_ITEM_MATH_MISMATCH] Line 0 quantity (4) * unit_price (310.000) != line_total (240.000); diff=1000.000; [LINE_ITEM_MATH_MISMATCH] Line 1 quantity (6) * unit_price (185.000) != line_total (110.000); diff=1000.000; [LINE_ITEMS_SUM_MISMATCH] Sum of line_items (350.000) != subtotal_ht (240.000); diff=110.000 |
| `invoice_19` | `degraded` | `vlm` | `NEEDS_REVIEW` | `LINE_ITEMS_SUM_MISMATCH` | [LINE_ITEMS_SUM_MISMATCH] Sum of line_items (1775.000) != subtotal_ht (950.000); diff=825.000 |
| `invoice_20` | `degraded` | `vlm` | `NEEDS_REVIEW` | `LINE_ITEMS_SUM_MISMATCH` | [LINE_ITEMS_SUM_MISMATCH] Sum of line_items (900.000) != subtotal_ht (905.000); diff=5.000 |
