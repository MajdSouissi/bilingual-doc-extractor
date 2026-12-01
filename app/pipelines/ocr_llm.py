from __future__ import annotations

import os
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from app.pipelines import (
    EXTRACTION_SYSTEM_PROMPT,
    call_ollama_chat,
    get_ollama_base_url,
    parse_json_object,
    validate_invoice_payload,
)
from app.schemas import ExtractionResult, InvoiceData

PIPELINE_NAME = "ocr_llm"
_OCR_ENGINE: Any | None = None


def _ensure_paddlex_env() -> None:
    """Configure PaddleX env vars cleanly, falling back to a writable cache dir if needed."""
    os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
    os.environ.setdefault("FLAGS_use_mkldnn", "0")
    if "PADDLE_PDX_CACHE_HOME" not in os.environ:
        default_cache = Path.home() / ".paddlex"
        probe_dir = default_cache / "temp"
        try:
            probe_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            fallback = Path(tempfile.gettempdir()) / "paddlex_cache"
            fallback.mkdir(parents=True, exist_ok=True)
            os.environ["PADDLE_PDX_CACHE_HOME"] = str(fallback)


def _get_ocr_engine() -> Any:
    """Lazily initialize and reuse the bilingual PaddleOCR engine."""
    global _OCR_ENGINE
    if _OCR_ENGINE is None:
        _ensure_paddlex_env()
        from paddleocr import PaddleOCR

        _OCR_ENGINE = PaddleOCR(
            text_detection_model_name="PP-OCRv5_mobile_det",
            text_recognition_model_name="arabic_PP-OCRv5_mobile_rec",
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=False,
            enable_mkldnn=False,
            cpu_threads=min(os.cpu_count() or 4, 8),
            text_det_limit_side_len=736,
        )
    return _OCR_ENGINE


def _clamp_confidence(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def _poly_bounds(poly: Any) -> tuple[float, float]:
    """Return (x_left, y_center) from a 4-point polygon or 4-element bbox."""
    try:
        if hasattr(poly, "tolist"):
            poly = poly.tolist()
        if isinstance(poly, (list, tuple)) and poly:
            if isinstance(poly[0], (list, tuple)):
                xs = [float(pt[0]) for pt in poly]
                ys = [float(pt[1]) for pt in poly]
                return min(xs), sum(ys) / len(ys)
            if len(poly) >= 4:
                return float(poly[0]), (float(poly[1]) + float(poly[3])) / 2.0
    except (TypeError, ValueError, IndexError):
        pass
    return 0.0, 0.0


def _parse_ocr_output(raw_result: Any) -> list[tuple[str, float, float, float]]:
    """Normalize PaddleOCR v3 dict results or v2 nested-list results to (text, conf, x, y)."""
    lines: list[tuple[str, float, float, float]] = []
    if not raw_result:
        return lines

    # PaddleOCR v3 returns a list of page dict-like objects with rec_texts/rec_scores/dt_polys
    first = raw_result[0] if isinstance(raw_result, list) else raw_result
    if isinstance(first, dict) or (hasattr(first, "get") and "rec_texts" in first):
        for page in raw_result if isinstance(raw_result, list) else [raw_result]:
            texts = page.get("rec_texts") or []
            scores = page.get("rec_scores") or []
            polys = page.get("dt_polys") or page.get("rec_polys") or page.get("rec_boxes") or []
            for idx, text in enumerate(texts):
                cleaned = str(text).strip()
                if not cleaned:
                    continue
                conf = float(scores[idx]) if idx < len(scores) else 0.0
                x, y = _poly_bounds(polys[idx]) if idx < len(polys) else (0.0, float(idx * 20))
                lines.append((cleaned, _clamp_confidence(conf), x, y))
        return lines

    # PaddleOCR v2 compatibility: [[[box, (text, conf)], ...]]
    for page in raw_result:
        if not page:
            continue
        for item in page:
            if not isinstance(item, (list, tuple)) or len(item) < 2:
                continue
            box, text_info = item[0], item[1]
            if not isinstance(text_info, (list, tuple)) or len(text_info) < 2:
                continue
            cleaned = str(text_info[0]).strip()
            if not cleaned:
                continue
            conf = _clamp_confidence(float(text_info[1]))
            x, y = _poly_bounds(box)
            lines.append((cleaned, conf, x, y))

    return lines


def _format_ocr_lines(lines: list[tuple[str, float, float, float]]) -> str:
    """Group OCR detections by visual row top-to-bottom to preserve invoice table layout."""
    if not lines:
        return ""

    sorted_lines = sorted(lines, key=lambda item: (item[3], item[2]))
    rows: list[list[tuple[str, float, float, float]]] = []
    row_threshold_px = 14.0

    for item in sorted_lines:
        if not rows or abs(item[3] - rows[-1][0][3]) > row_threshold_px:
            rows.append([item])
        else:
            rows[-1].append(item)

    formatted_rows: list[str] = []
    for row in rows:
        row_sorted = sorted(row, key=lambda item: item[2])
        formatted_rows.append(" | ".join(entry[0] for entry in row_sorted))
    return "\n".join(formatted_rows)


def extract_invoice(
    image_path: str | Path,
    *,
    model: str | None = None,
    base_url: str | None = None,
    timeout: float = 180.0,
    ocr_engine: Any | None = None,
    http_client: httpx.Client | None = None,
    llm_caller: Callable[..., str] | None = None,
) -> ExtractionResult:
    """Run Pipeline A: PaddleOCR (ar + fr/latin) -> Ollama structured JSON extraction."""
    start = time.perf_counter()
    path = Path(image_path)
    target_model = model or os.getenv("OLLAMA_LLM_MODEL", "qwen2.5:3b")
    target_url = base_url or get_ollama_base_url()

    if not path.exists():
        latency_ms = (time.perf_counter() - start) * 1000.0
        return ExtractionResult(
            data=None,
            raw_confidence=0.0,
            latency_ms=latency_ms,
            pipeline_name=PIPELINE_NAME,
            schema_valid=False,
            schema_errors=[f"Image file not found: {path}"],
            raw_output=None,
        )

    try:
        engine = ocr_engine or _get_ocr_engine()
        if hasattr(engine, "predict"):
            raw_ocr = engine.predict(str(path))
        else:
            raw_ocr = engine.ocr(str(path))
    except Exception as exc:  # noqa: BLE001 - PaddleX can raise bare Exception on model/runtime errors
        latency_ms = (time.perf_counter() - start) * 1000.0
        return ExtractionResult(
            data=None,
            raw_confidence=0.0,
            latency_ms=latency_ms,
            pipeline_name=PIPELINE_NAME,
            schema_valid=False,
            schema_errors=[f"OCR execution failed: {exc}"],
            raw_output=None,
        )

    parsed_lines = _parse_ocr_output(raw_ocr)
    if not parsed_lines:
        latency_ms = (time.perf_counter() - start) * 1000.0
        return ExtractionResult(
            data=None,
            raw_confidence=0.0,
            latency_ms=latency_ms,
            pipeline_name=PIPELINE_NAME,
            schema_valid=False,
            schema_errors=["OCR detected no text lines on document"],
            raw_output="",
        )

    mean_conf = _clamp_confidence(sum(item[1] for item in parsed_lines) / len(parsed_lines))
    ocr_text = _format_ocr_lines(parsed_lines)

    messages = [
        {"role": "system", "content": EXTRACTION_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                "Extract the Tunisian invoice fields from the following bilingual OCR text "
                "(rows ordered top-to-bottom, columns separated by ' | '):\n\n"
                f"{ocr_text}"
            ),
        },
    ]

    try:
        caller = llm_caller or call_ollama_chat
        raw_response = caller(
            model=target_model,
            messages=messages,
            json_schema=InvoiceData.model_json_schema(),
            base_url=target_url,
            timeout=timeout,
            http_client=http_client,
        )
    except (httpx.HTTPError, ValueError, TypeError, KeyError, OSError) as exc:
        latency_ms = (time.perf_counter() - start) * 1000.0
        return ExtractionResult(
            data=None,
            raw_confidence=mean_conf,
            latency_ms=latency_ms,
            pipeline_name=PIPELINE_NAME,
            schema_valid=False,
            schema_errors=[f"Ollama LLM call failed: {exc}"],
            raw_output=ocr_text,
        )

    parsed_json, json_err = parse_json_object(raw_response)
    if json_err or parsed_json is None:
        latency_ms = (time.perf_counter() - start) * 1000.0
        return ExtractionResult(
            data=None,
            raw_confidence=mean_conf,
            latency_ms=latency_ms,
            pipeline_name=PIPELINE_NAME,
            schema_valid=False,
            schema_errors=[json_err or "Failed to parse JSON"],
            raw_output=raw_response,
        )

    invoice_data, schema_errors = validate_invoice_payload(parsed_json)
    latency_ms = (time.perf_counter() - start) * 1000.0

    if invoice_data is None:
        return ExtractionResult(
            data=None,
            raw_confidence=mean_conf,
            latency_ms=latency_ms,
            pipeline_name=PIPELINE_NAME,
            schema_valid=False,
            schema_errors=schema_errors,
            raw_output=parsed_json,
        )

    return ExtractionResult(
        data=invoice_data,
        raw_confidence=mean_conf,
        latency_ms=latency_ms,
        pipeline_name=PIPELINE_NAME,
        schema_valid=True,
        schema_errors=[],
        raw_output=parsed_json,
    )
