from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.schemas import ExtractionResult, InvoiceData, LineItem


def _valid_invoice(**overrides) -> InvoiceData:
    payload = {
        "invoice_number": "FAC-2026-0101",
        "issue_date": date(2026, 1, 14),
        "vendor_name": "Société Carthage Solutions / شركة قرطاج للحلول",
        "vendor_tax_id": "1482930/R/A/M/000",
        "currency": "TND",
        "line_items": [
            LineItem(
                description="Développement module facturation",
                quantity=1.0,
                unit_price=1000.0,
                line_total=1000.0,
            )
        ],
        "subtotal_ht": 1000.0,
        "tax_tva": 190.0,
        "total_ttc": 1190.0,
    }
    payload.update(overrides)
    return InvoiceData(**payload)


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test_extractions.db"))
    monkeypatch.setenv("UPLOADS_DIR", str(tmp_path / "uploads"))
    with TestClient(app) as test_client:
        yield test_client


def test_health(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_extract_auto_approved_and_image_served(client: TestClient, monkeypatch) -> None:
    def fake_ocr_llm(image_path):
        return ExtractionResult(
            data=_valid_invoice(),
            raw_confidence=0.94,
            latency_ms=120.5,
            pipeline_name="ocr_llm",
        )

    monkeypatch.setattr("app.main.ocr_llm.extract_invoice", fake_ocr_llm)

    resp = client.post(
        "/extract",
        params={"pipeline": "ocr_llm"},
        files={"file": ("invoice_01.png", b"\x89PNG\r\n\x1a\nfake", "image/png")},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "AUTO_APPROVED"
    assert body["pipeline_name"] == "ocr_llm"
    assert body["confidence"] == pytest.approx(0.94)
    assert body["review_reasons"] == []
    assert body["data"]["invoice_number"] == "FAC-2026-0101"

    reviews_resp = client.get("/reviews")
    assert reviews_resp.status_code == 200
    assert reviews_resp.json() == []


def test_extract_needs_review_and_resolve_workflow(client: TestClient, monkeypatch) -> None:
    def fake_vlm(image_path):
        bad_invoice = _valid_invoice(total_ttc=1500.0)
        return ExtractionResult(
            data=bad_invoice,
            raw_confidence=0.72,
            latency_ms=450.0,
            pipeline_name="vlm",
        )

    monkeypatch.setattr("app.main.vlm.extract_invoice", fake_vlm)

    extract_resp = client.post(
        "/extract",
        params={"pipeline": "vlm"},
        files={"file": ("degraded_01.jpg", b"\xff\xd8\xff\xe0fakejpg", "image/jpeg")},
    )
    assert extract_resp.status_code == 200
    extracted = extract_resp.json()
    job_id = extracted["job_id"]
    assert extracted["status"] == "NEEDS_REVIEW"
    assert any("TOTAL_MISMATCH" in r for r in extracted["review_reasons"])
    assert any("0.72 < 0.85" in r for r in extracted["review_reasons"])

    reviews_resp = client.get("/reviews")
    assert reviews_resp.status_code == 200
    reviews = reviews_resp.json()
    assert len(reviews) == 1
    assert reviews[0]["job_id"] == job_id
    assert reviews[0]["status"] == "NEEDS_REVIEW"

    img_resp = client.get(reviews[0]["image_path"])
    assert img_resp.status_code == 200
    assert img_resp.content == b"\xff\xd8\xff\xe0fakejpg"

    corrected = _valid_invoice().model_dump(mode="json")
    resolve_resp = client.post(f"/reviews/{job_id}/resolve", json={"data": corrected})
    assert resolve_resp.status_code == 200
    resolved = resolve_resp.json()
    assert resolved["job_id"] == job_id
    assert resolved["status"] == "APPROVED_BY_HUMAN"
    assert resolved["data"]["total_ttc"] == pytest.approx(1190.0)

    after_reviews = client.get("/reviews").json()
    assert after_reviews == []


def test_extract_rejects_unsupported_extension(client: TestClient) -> None:
    resp = client.post(
        "/extract",
        params={"pipeline": "ocr_llm"},
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert resp.status_code == 400


def test_resolve_unknown_job_returns_404(client: TestClient) -> None:
    corrected = _valid_invoice().model_dump(mode="json")
    resp = client.post("/reviews/does-not-exist/resolve", json={"data": corrected})
    assert resp.status_code == 404
