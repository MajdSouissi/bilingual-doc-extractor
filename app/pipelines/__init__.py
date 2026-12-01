"""Extraction pipelines (OCR+LLM and VLM) and shared Ollama/JSON helpers."""

from __future__ import annotations

import json
import os
import re
from typing import Any

import httpx
from pydantic import ValidationError

from app.schemas import InvoiceData

EXTRACTION_SYSTEM_PROMPT = """You are a precise Tunisian bilingual (Arabic and French) invoice data extractor.
Extract structured invoice fields strictly matching the provided JSON schema.

Rules:
1. Normalize issue_date to ISO format YYYY-MM-DD (for example: 14/06/2026 -> 2026-06-14).
2. Normalize all monetary amounts and quantities to JSON floats:
   - Strip thousand-separator spaces and currency suffixes (e.g. "1 457.700 TND" -> 1457.7, "3 340.000 TND" -> 3340.0).
   - Never drop digits or trailing zeros before the decimal point (e.g. "3 340.000" is 3340.0, NOT 334.0).
   - Convert decimal commas to dots if present (e.g. "125,500" -> 125.5).
3. For invoice_number, extract ONLY the identifier code without prefixes like "N°", "No", "FACTURE", or "عدد" (e.g. "FAC-2026-0101" or "2026-0401-FA").
4. For vendor_tax_id (Matricule Fiscal), extract ONLY the 5-segment identifier (e.g. "1482930/R/A/M/000" or "0945123K/A/M/001"), WITHOUT labels like "Matricule Fiscal" or Arabic text. If OCR interleaved Arabic text inside the Matricule Fiscal (e.g. "1482930 :المعرف الجبائي/R/A/M/000"), strip the Arabic label and reconstruct "1482930/R/A/M/000".
5. Keep vendor_name and line item descriptions cleanly as written (Arabic, French, or bilingual), without including the Matricule Fiscal or client name in vendor_name.
6. Extract EVERY line item row from the invoice table into line_items (do not omit line items).
7. Do NOT alter or recalculate numbers from the document — extract the exact values shown for subtotal_ht, tax_tva, and total_ttc.
8. Set currency to "TND" unless another currency is explicitly shown.
9. Output ONLY valid JSON matching the schema."""

_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def get_ollama_base_url() -> str:
    return os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")


def strip_code_fences(text: str) -> str:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = _FENCE_RE.sub("", cleaned).strip()
    return cleaned


def parse_json_object(raw_text: str) -> tuple[dict[str, Any] | None, str | None]:
    """Parse a JSON object from model output, recovering from markdown fences if needed."""
    cleaned = strip_code_fences(raw_text)
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end > start:
            try:
                parsed = json.loads(cleaned[start : end + 1])
            except json.JSONDecodeError as exc:
                return None, f"Invalid JSON output: {exc}"
        else:
            return None, "Model output did not contain a valid JSON object"

    if not isinstance(parsed, dict):
        return None, f"Expected JSON object, got {type(parsed).__name__}"
    return parsed, None


def validate_invoice_payload(payload: dict[str, Any]) -> tuple[InvoiceData | None, list[str]]:
    """Validate a raw dictionary against InvoiceData without raising."""
    try:
        return InvoiceData.model_validate(payload), []
    except ValidationError as exc:
        errors = [
            f"{'.'.join(str(part) for part in err['loc'])}: {err['msg']}"
            for err in exc.errors()
        ]
        return None, errors


def call_ollama_chat(
    *,
    model: str,
    messages: list[dict[str, Any]],
    json_schema: dict[str, Any],
    base_url: str | None = None,
    timeout: float = 180.0,
    http_client: httpx.Client | None = None,
) -> str:
    """Call Ollama /api/chat with structured JSON schema output."""
    url = f"{(base_url or get_ollama_base_url()).rstrip('/')}/api/chat"
    body = {
        "model": model,
        "messages": messages,
        "stream": False,
        "format": json_schema,
        "options": {"temperature": 0.0},
    }

    if http_client is not None:
        resp = http_client.post(url, json=body)
        resp.raise_for_status()
        payload = resp.json()
    else:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, json=body)
            resp.raise_for_status()
            payload = resp.json()

    message = payload.get("message") or {}
    content = message.get("content")
    if not isinstance(content, str):
        raise TypeError(f"Unexpected Ollama response payload: {payload}")
    return content
