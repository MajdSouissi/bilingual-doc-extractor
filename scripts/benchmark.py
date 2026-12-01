from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.pipelines import ocr_llm, vlm
from app.router import route_extraction
from app.schemas import InvoiceData

DATA_DIR = ROOT_DIR / "data"
CLEAN_DIR = DATA_DIR / "clean"
DEGRADED_DIR = DATA_DIR / "degraded"
GT_DIR = DATA_DIR / "ground_truth"
MANIFEST_PATH = DATA_DIR / "manifest.json"
RAW_RESULTS_PATH = DATA_DIR / "benchmark_raw.json"
MARKDOWN_RESULTS_PATH = ROOT_DIR / "benchmark_results.md"

KEY_FIELDS = (
    "invoice_number",
    "issue_date",
    "vendor_tax_id",
    "subtotal_ht",
    "tax_tva",
    "total_ttc",
)
FLOAT_FIELDS = {"subtotal_ht", "tax_tva", "total_ttc"}


def _compare_field(field: str, predicted: InvoiceData, ground_truth: InvoiceData) -> bool:
    pred_val = getattr(predicted, field)
    gt_val = getattr(ground_truth, field)
    if field in FLOAT_FIELDS:
        return abs(float(pred_val) - float(gt_val)) <= 0.01
    if field == "issue_date":
        return pred_val == gt_val
    return str(pred_val).strip() == str(gt_val).strip()


def _evaluate_record(
    *,
    doc_id: str,
    split: str,
    pipeline_name: str,
    image_path: Path,
    ground_truth: InvoiceData,
    is_edge_case: bool,
) -> dict[str, Any]:
    runner = ocr_llm.extract_invoice if pipeline_name == "ocr_llm" else vlm.extract_invoice
    result = runner(image_path)
    decision = route_extraction(result)

    field_matches: dict[str, bool] = {}
    if result.schema_valid and result.data is not None:
        for field in KEY_FIELDS:
            field_matches[field] = _compare_field(field, result.data, ground_truth)
    else:
        for field in KEY_FIELDS:
            field_matches[field] = False

    exact_match_score = sum(field_matches.values()) / len(KEY_FIELDS)
    return {
        "doc_id": doc_id,
        "split": split,
        "pipeline": pipeline_name,
        "is_edge_case": is_edge_case,
        "schema_valid": result.schema_valid,
        "schema_errors": result.schema_errors,
        "raw_confidence": round(result.raw_confidence, 4),
        "latency_ms": round(result.latency_ms, 2),
        "routing_status": decision.status,
        "review_reasons": decision.review_reasons,
        "validation_codes": [f.code for f in decision.validation_flags],
        "field_matches": field_matches,
        "key_field_accuracy": round(exact_match_score, 4),
        "extracted_data": result.data.model_dump(mode="json") if result.data else None,
    }


def _aggregate_group(records: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(records)
    if n == 0:
        return {
            "count": 0,
            "schema_validity_pct": 0.0,
            "key_field_accuracy_pct": 0.0,
            "edge_cases_total": 0,
            "edge_cases_caught": 0,
            "edge_catch_pct": None,
            "auto_approved_pct": 0.0,
            "needs_review_pct": 0.0,
            "avg_latency_s": 0.0,
        }

    schema_valid_count = sum(1 for r in records if r["schema_valid"])
    math_codes = {
        "TOTAL_MISMATCH",
        "LINE_ITEMS_SUM_MISMATCH",
        "LINE_ITEM_MATH_MISMATCH",
        "MISSING_OR_ZERO_TOTAL",
    }
    math_pass_count = sum(
        1 for r in records if r["schema_valid"] and not (set(r["validation_codes"]) & math_codes)
    )
    key_acc = sum(r["key_field_accuracy"] for r in records) / n
    auto_count = sum(1 for r in records if r["routing_status"] == "AUTO_APPROVED")
    review_count = sum(1 for r in records if r["routing_status"] == "NEEDS_REVIEW")
    avg_latency_s = sum(r["latency_ms"] for r in records) / n / 1000.0

    edge_records = [r for r in records if r["is_edge_case"]]
    edge_caught = sum(1 for r in edge_records if r["routing_status"] == "NEEDS_REVIEW")
    edge_catch_pct = (edge_caught / len(edge_records) * 100.0) if edge_records else None

    return {
        "count": n,
        "schema_validity_pct": round(schema_valid_count / n * 100.0, 1),
        "math_pass_pct": round(math_pass_count / n * 100.0, 1),
        "key_field_accuracy_pct": round(key_acc * 100.0, 1),
        "edge_cases_total": len(edge_records),
        "edge_cases_caught": edge_caught,
        "edge_catch_pct": round(edge_catch_pct, 1) if edge_catch_pct is not None else None,
        "auto_approved_pct": round(auto_count / n * 100.0, 1),
        "needs_review_pct": round(review_count / n * 100.0, 1),
        "avg_latency_s": round(avg_latency_s, 2),
    }


def _build_markdown_report(
    records: list[dict[str, Any]],
    pipelines: list[str],
    splits: list[str],
) -> str:
    lines = [
        "# Benchmark Results: OCR+LLM vs VLM on Tunisian Bilingual Invoices",
        "",
        f"Evaluated **{len({r['doc_id'] for r in records})}** invoice(s) across splits `{', '.join(splits)}`.",
        "",
        "## Summary Table",
        "",
        "| Pipeline | Split | Docs | Schema Validity | Math Pass | Key-Field Accuracy | Edge-Case Catch | Auto-Approved | Needs Review | Avg Latency (s/doc) |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]

    for pipeline in pipelines:
        for split in splits:
            subset = [r for r in records if r["pipeline"] == pipeline and r["split"] == split]
            stats = _aggregate_group(subset)
            edge_str = (
                f"{stats['edge_cases_caught']}/{stats['edge_cases_total']} ({stats['edge_catch_pct']:.1f}%)"
                if stats["edge_cases_total"] > 0
                else "N/A"
            )
            lines.append(
                f"| `{pipeline}` | `{split}` | {stats['count']} | "
                f"{stats['schema_validity_pct']:.1f}% | {stats['math_pass_pct']:.1f}% | "
                f"{stats['key_field_accuracy_pct']:.1f}% | "
                f"{edge_str} | {stats['auto_approved_pct']:.1f}% | {stats['needs_review_pct']:.1f}% | "
                f"{stats['avg_latency_s']:.2f} |"
            )

    lines.extend(
        [
            "",
            "## Key-Field Exact Match Breakdown",
            "",
            "| Pipeline | Split | `invoice_number` | `issue_date` | `vendor_tax_id` | `subtotal_ht` | `tax_tva` | `total_ttc` |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )

    for pipeline in pipelines:
        for split in splits:
            subset = [r for r in records if r["pipeline"] == pipeline and r["split"] == split]
            n = len(subset) or 1
            cols = []
            for field in KEY_FIELDS:
                pct = sum(1 for r in subset if r["field_matches"][field]) / n * 100.0
                cols.append(f"{pct:.1f}%")
            lines.append(f"| `{pipeline}` | `{split}` | " + " | ".join(cols) + " |")

    edge_records = [r for r in records if r["is_edge_case"]]
    if edge_records:
        lines.extend(
            [
                "",
                "## Edge-Case Routing Verification (`invoice_18`, `invoice_19`, `invoice_20`)",
                "",
                "| Doc | Split | Pipeline | Status | Validation Flags | Review Reasons |",
                "| --- | --- | --- | --- | --- | --- |",
            ]
        )
        for r in edge_records:
            flags = ", ".join(r["validation_codes"]) or "None"
            reasons = "; ".join(r["review_reasons"]) or "None"
            lines.append(
                f"| `{r['doc_id']}` | `{r['split']}` | `{r['pipeline']}` | "
                f"`{r['routing_status']}` | `{flags}` | {reasons} |"
            )

    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark OCR+LLM vs VLM on Tunisian invoices.")
    parser.add_argument("--limit", type=int, default=None, help="Limit number of invoices per split.")
    parser.add_argument(
        "--pipeline",
        choices=["all", "ocr_llm", "vlm"],
        default="all",
        help="Which extraction pipeline(s) to evaluate.",
    )
    parser.add_argument(
        "--splits",
        choices=["all", "clean", "degraded"],
        default="all",
        help="Which dataset split(s) to evaluate.",
    )
    args = parser.parse_args()

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    entries = manifest["invoices"]
    if args.limit is not None:
        entries = entries[: args.limit]

    pipelines = ["ocr_llm", "vlm"] if args.pipeline == "all" else [args.pipeline]
    splits = ["clean", "degraded"] if args.splits == "all" else [args.splits]

    records: list[dict[str, Any]] = []
    total_runs = len(entries) * len(pipelines) * len(splits)
    step_idx = 0

    for pipeline_name in pipelines:
        for split in splits:
            img_dir = CLEAN_DIR if split == "clean" else DEGRADED_DIR
            for entry in entries:
                step_idx += 1
                doc_id = entry["id"]
                img_path = img_dir / f"{doc_id}.png"
                gt_path = GT_DIR / f"{doc_id}.json"
                ground_truth = InvoiceData.model_validate_json(gt_path.read_text(encoding="utf-8"))

                record = _evaluate_record(
                    doc_id=doc_id,
                    split=split,
                    pipeline_name=pipeline_name,
                    image_path=img_path,
                    ground_truth=ground_truth,
                    is_edge_case=bool(entry.get("is_edge_case")),
                )
                records.append(record)
                print(
                    f"[{step_idx}/{total_runs}] {pipeline_name} | {split} | {doc_id} -> "
                    f"schema={record['schema_valid']} acc={record['key_field_accuracy']:.2f} "
                    f"status={record['routing_status']} ({record['latency_ms']:.0f} ms)",
                    flush=True,
                )

    RAW_RESULTS_PATH.write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
    markdown = _build_markdown_report(records, pipelines, splits)
    MARKDOWN_RESULTS_PATH.write_text(markdown, encoding="utf-8")
    print(f"\nSaved raw results to {RAW_RESULTS_PATH} and summary to {MARKDOWN_RESULTS_PATH}")


if __name__ == "__main__":
    main()
