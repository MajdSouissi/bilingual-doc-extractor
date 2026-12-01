from __future__ import annotations

import json
from datetime import date

import httpx
import pytest

from app.pipelines import ocr_llm, vlm
from app.schemas import InvoiceData


def _sample_invoice_dict(**overrides) -> dict:
    payload = {
        "invoice_number": "FAC-2026-0101",
        "issue_date": "2026-01-14",
        "vendor_name": "Société Carthage Solutions / شركة قرطاج للحلول",
        "vendor_tax_id": "1482930/R/A/M/000",
        "currency": "TND",
        "line_items": [
            {
                "description": "Développement module facturation",
                "quantity": 1.0,
                "unit_price": 1850.0,
                "line_total": 1850.0,
            }
        ],
        "subtotal_ht": 1850.0,
        "tax_tva": 351.5,
        "total_ttc": 2201.5,
    }
    payload.update(overrides)
    return payload


class _FakePaddleV3Engine:
    def predict(self, image_path: str):
        return [
            {
                "rec_texts": [
                    "Société Carthage Solutions",
                    "FACTURE N° FAC-2026-0101",
                    "1482930/R/A/M/000",
                    "1 850.000 TND",
                ],
                "rec_scores": [0.96, 0.94, 0.92, 0.90],
                "dt_polys": [
                    [[10, 10], [200, 10], [200, 30], [10, 30]],
                    [[250, 10], [450, 10], [450, 30], [250, 30]],
                    [[10, 50], [200, 50], [200, 70], [10, 70]],
                    [[300, 120], [450, 120], [450, 140], [300, 140]],
                ],
            }
        ]


class _FakePaddleV2Engine:
    def ocr(self, image_path: str):
        return [
            [
                [[[10, 10], [100, 10], [100, 30], [10, 30]], ("شركة النور", 0.88)],
                [[[10, 50], [100, 50], [100, 70], [10, 70]], ("2026-04-02", 0.92)],
            ]
        ]


class _FakeEmptyEngine:
    def predict(self, image_path: str):
        return [{"rec_texts": [], "rec_scores": [], "dt_polys": []}]


def test_ocr_llm_happy_path_v3_output(tmp_path) -> None:
    img = tmp_path / "invoice.png"
    img.write_bytes(b"fake-png")

    captured: dict = {}

    def fake_llm(**kwargs) -> str:
        captured.update(kwargs)
        return json.dumps(_sample_invoice_dict())

    res = ocr_llm.extract_invoice(
        img,
        ocr_engine=_FakePaddleV3Engine(),
        llm_caller=fake_llm,
    )

    assert res.pipeline_name == "ocr_llm"
    assert res.schema_valid is True
    assert isinstance(res.data, InvoiceData)
    assert res.data.invoice_number == "FAC-2026-0101"
    assert res.data.issue_date == date(2026, 1, 14)
    assert res.raw_confidence == pytest.approx(0.93, abs=1e-6)
    assert res.latency_ms >= 0.0
    assert "Société Carthage Solutions | FACTURE N° FAC-2026-0101" in captured["messages"][1]["content"]


def test_ocr_llm_v2_engine_and_schema_error_does_not_crash(tmp_path) -> None:
    img = tmp_path / "invoice.png"
    img.write_bytes(b"fake-png")

    bad_payload = _sample_invoice_dict(issue_date="14/01/2026")
    res = ocr_llm.extract_invoice(
        img,
        ocr_engine=_FakePaddleV2Engine(),
        llm_caller=lambda **kwargs: json.dumps(bad_payload),
    )

    assert res.pipeline_name == "ocr_llm"
    assert res.schema_valid is False
    assert res.data is None
    assert any("issue_date" in err for err in res.schema_errors)
    assert res.raw_confidence == pytest.approx(0.90, abs=1e-6)


def test_ocr_llm_empty_ocr_returns_schema_invalid(tmp_path) -> None:
    img = tmp_path / "blank.png"
    img.write_bytes(b"fake-png")

    res = ocr_llm.extract_invoice(img, ocr_engine=_FakeEmptyEngine())
    assert res.schema_valid is False
    assert res.data is None
    assert res.raw_confidence == 0.0
    assert res.schema_errors


def test_ocr_llm_http_transport_with_mock_client(tmp_path) -> None:
    img = tmp_path / "invoice.png"
    img.write_bytes(b"fake-png")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/chat"
        body = json.loads(request.content)
        assert body["model"] == "qwen2.5:3b"
        return httpx.Response(200, json={"message": {"content": json.dumps(_sample_invoice_dict())}})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    res = ocr_llm.extract_invoice(
        img,
        ocr_engine=_FakePaddleV3Engine(),
        http_client=client,
    )
    assert res.schema_valid is True
    assert res.data is not None


def test_vlm_happy_path_wrapper_json(tmp_path) -> None:
    img = tmp_path / "invoice.png"
    img.write_bytes(b"fake-image-bytes")

    captured: dict = {}

    def fake_vlm(**kwargs) -> str:
        captured.update(kwargs)
        return json.dumps({"confidence": 0.94, "invoice": _sample_invoice_dict()})

    res = vlm.extract_invoice(img, vlm_caller=fake_vlm)

    assert res.pipeline_name == "vlm"
    assert res.schema_valid is True
    assert res.data is not None
    assert res.raw_confidence == pytest.approx(0.94, abs=1e-6)
    assert len(captured["messages"][1]["images"]) == 1


def test_vlm_flat_fallback_and_omitted_confidence(tmp_path) -> None:
    img = tmp_path / "invoice.png"
    img.write_bytes(b"fake-image-bytes")

    res = vlm.extract_invoice(
        img,
        vlm_caller=lambda **kwargs: f"```json\n{json.dumps(_sample_invoice_dict())}\n```",
    )

    assert res.schema_valid is True
    assert res.data is not None
    assert res.raw_confidence == pytest.approx(0.80, abs=1e-6)


def test_vlm_invalid_json_or_http_error_does_not_crash(tmp_path) -> None:
    img = tmp_path / "invoice.png"
    img.write_bytes(b"fake-image-bytes")

    res_bad_json = vlm.extract_invoice(img, vlm_caller=lambda **kwargs: "not json at all")
    assert res_bad_json.schema_valid is False
    assert res_bad_json.data is None
    assert res_bad_json.schema_errors

    def error_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="server error")

    client = httpx.Client(transport=httpx.MockTransport(error_handler))
    res_http_err = vlm.extract_invoice(img, http_client=client)
    assert res_http_err.schema_valid is False
    assert res_http_err.data is None
    assert any("Ollama VLM call failed" in err for err in res_http_err.schema_errors)
