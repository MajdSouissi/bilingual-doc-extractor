from __future__ import annotations

import base64
import os
import time
from collections.abc import Callable
from pathlib import Path

import httpx
from pydantic import BaseModel, Field

from app.pipelines import (
    EXTRACTION_SYSTEM_PROMPT,
    call_ollama_chat,
    get_ollama_base_url,
    parse_json_object,
    validate_invoice_payload,
)
from app.schemas import ExtractionResult, InvoiceData

PIPELINE_NAME = "vlm"


class VLMExtractionWrapper(BaseModel):
    """Structured wrapper schema asking the VLM to self-report confidence alongside InvoiceData."""

    confidence: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Self-reported extraction confidence between 0.0 and 1.0 based on image legibility",
    )
    invoice: InvoiceData


def _coerce_confidence(raw_conf: object, *, schema_valid: bool) -> float:
    """Use VLM confidence if valid in [0, 1], otherwise apply a conservative heuristic."""
    if isinstance(raw_conf, (int, float)) and not isinstance(raw_conf, bool):
        return max(0.0, min(1.0, float(raw_conf)))
    if isinstance(raw_conf, str):
        try:
            return max(0.0, min(1.0, float(raw_conf.strip())))
        except ValueError:
            pass
    return 0.80 if schema_valid else 0.40


def extract_invoice(
    image_path: str | Path,
    *,
    model: str | None = None,
    base_url: str | None = None,
    timeout: float = 180.0,
    http_client: httpx.Client | None = None,
    vlm_caller: Callable[..., str] | None = None,
) -> ExtractionResult:
    """Run Pipeline B: Direct Vision-Language Model extraction via Ollama."""
    start = time.perf_counter()
    path = Path(image_path)
    target_model = model or os.getenv("OLLAMA_VLM_MODEL", "qwen2.5vl:3b")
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

    encoded_image = base64.b64encode(path.read_bytes()).decode("ascii")
    messages = [
        {"role": "system", "content": EXTRACTION_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                "Inspect this Tunisian bilingual (Arabic/French) invoice image and extract all fields "
                "into the JSON wrapper `{confidence, invoice}` matching the schema. "
                "Set `confidence` between 0.0 and 1.0 reflecting visual clarity and certainty."
            ),
            "images": [encoded_image],
        },
    ]

    try:
        caller = vlm_caller or call_ollama_chat
        raw_response = caller(
            model=target_model,
            messages=messages,
            json_schema=VLMExtractionWrapper.model_json_schema(),
            base_url=target_url,
            timeout=timeout,
            http_client=http_client,
        )
    except (httpx.HTTPError, ValueError, TypeError, KeyError, OSError) as exc:
        latency_ms = (time.perf_counter() - start) * 1000.0
        return ExtractionResult(
            data=None,
            raw_confidence=0.0,
            latency_ms=latency_ms,
            pipeline_name=PIPELINE_NAME,
            schema_valid=False,
            schema_errors=[f"Ollama VLM call failed: {exc}"],
            raw_output=None,
        )

    parsed_json, json_err = parse_json_object(raw_response)
    if json_err or parsed_json is None:
        latency_ms = (time.perf_counter() - start) * 1000.0
        return ExtractionResult(
            data=None,
            raw_confidence=0.0,
            latency_ms=latency_ms,
            pipeline_name=PIPELINE_NAME,
            schema_valid=False,
            schema_errors=[json_err or "Failed to parse JSON"],
            raw_output=raw_response,
        )

    if isinstance(parsed_json.get("invoice"), dict):
        invoice_payload = parsed_json["invoice"]
        raw_conf = parsed_json.get("confidence")
    else:
        invoice_payload = parsed_json
        raw_conf = parsed_json.get("confidence")

    invoice_data, schema_errors = validate_invoice_payload(invoice_payload)
    confidence = _coerce_confidence(raw_conf, schema_valid=invoice_data is not None)
    latency_ms = (time.perf_counter() - start) * 1000.0

    if invoice_data is None:
        return ExtractionResult(
            data=None,
            raw_confidence=confidence,
            latency_ms=latency_ms,
            pipeline_name=PIPELINE_NAME,
            schema_valid=False,
            schema_errors=schema_errors,
            raw_output=parsed_json,
        )

    return ExtractionResult(
        data=invoice_data,
        raw_confidence=confidence,
        latency_ms=latency_ms,
        pipeline_name=PIPELINE_NAME,
        schema_valid=True,
        schema_errors=[],
        raw_output=parsed_json,
    )
