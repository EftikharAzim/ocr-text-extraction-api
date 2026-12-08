"""
Tests for the /v1/analyze structured-extraction endpoint.

The LLM provider is replaced with a fake that returns canned JSON, so the suite
runs with no API key, no Ollama, and no network.
"""
import importlib
import json
import sys

import pytest

import services.ocr_service as ocr_service_module
from config.settings import settings
from services.ocr_service import OCRResult, PDFPageResult, PDFResult


class StubOCR:
    """OCRService stub returning fixed text."""

    def __init__(self, text="ACME LTD Invoice #1 Total 110.00", blocks=None, pdf_result=None):
        self.result = OCRResult(
            text=text, confidence=0.97, processing_time_ms=8, blocks=blocks
        )
        self.pdf_result = pdf_result

    async def extract_text(self, image_content, languages=None,
                           mode="document", include_blocks=False):
        return self.result

    async def extract_text_from_pdf(self, pdf_content):
        return self.pdf_result


class FakeProvider:
    """LLM provider stub. Returns a preset raw string, records the call."""

    name = "fake"
    model = "fake-1"

    def __init__(self, raw):
        self._raw = raw
        self.calls = 0
        self.last_prompt = None

    async def generate_json(self, *, system, user, json_schema):
        self.calls += 1
        self.last_prompt = user
        return self._raw


def make_client(ocr_stub, provider=None, enabled=True, monkeypatch=None):
    """Patch OCRService + settings, reimport main, inject the fake provider."""
    ocr_service_module.OCRService = lambda: ocr_stub
    if 'main' in sys.modules:
        del sys.modules['main']
    main = importlib.import_module('main')

    if monkeypatch is not None:
        monkeypatch.setattr(settings, "ANALYZE_ENABLED", enabled)
    if provider is not None:
        main.analysis_service._provider = provider

    from fastapi.testclient import TestClient
    return TestClient(main.app), main


def jpeg(image_bytes_factory):
    return {"image": ("doc.jpg", image_bytes_factory("JPEG", size=(40, 40)), "image/jpeg")}


@pytest.fixture
def pdf_upload():
    return {"pdf": ("invoice.pdf", b"%PDF-1.4 fake pdf bytes", "application/pdf")}


@pytest.mark.unit
class TestAnalyzeEndpoint:

    def test_statement_extracts_ordered_transaction_rows(self, pdf_upload, monkeypatch):
        pages = [PDFPageResult(page=1, text="Opening balance 100\nPaper 7.25\nDeposit 20", confidence=0.95)]
        pdf = PDFResult(text=pages[0].text, pages=pages, total_pages=1)
        provider = FakeProvider(json.dumps({"transactions": [
            {"description": "Paper", "debit": "7.25", "balance": "92.75"},
            {"description": "Deposit", "credit": "20.00", "balance": "112.75"},
        ]}))
        client, _ = make_client(StubOCR(pdf_result=pdf), provider, monkeypatch=monkeypatch)

        response = client.post("/v1/analyze?schema=bank_statement", files=pdf_upload)

        assert response.status_code == 200
        body = response.json()
        assert body["schema_name"] == "bank_statement"
        assert body["total_pages"] == 1
        rows = body["data"]["transactions"]
        assert [row["description"] for row in rows] == ["Paper", "Deposit"]
        assert rows[0]["debit"] == "7.25"
        assert rows[0]["credit"] is None
        assert rows[1]["credit"] == "20.00"
        assert "Exclude opening and closing" in provider.last_prompt

    def test_statement_rejects_partial_pdf_before_model_call(self, pdf_upload, monkeypatch):
        page = PDFPageResult(page=1, text="Transaction 7.25", confidence=0.95)
        pdf = PDFResult(text=page.text, pages=[page], total_pages=6)
        provider = FakeProvider("{}")
        client, _ = make_client(StubOCR(pdf_result=pdf), provider, monkeypatch=monkeypatch)

        response = client.post("/v1/analyze?schema=bank_statement", files=pdf_upload)

        assert response.status_code == 422
        assert response.json()["detail"]["error_code"] == "PDF_INCOMPLETE"
        assert provider.calls == 0

    def test_private_pilot_protects_uploads_and_metrics(self, monkeypatch):
        from utils.cache import DisabledCache

        monkeypatch.setattr(settings, "PRIVATE_PILOT", True)
        monkeypatch.setattr(settings, "API_KEYS", "test-operator")
        client, main = make_client(StubOCR(), FakeProvider("{}"), monkeypatch=monkeypatch)
        headers = {"X-API-Key": "test-operator"}

        assert isinstance(main.analysis_service.cache, DisabledCache)
        assert client.post("/v1/analyze?schema=invoice").status_code == 401
        assert client.post("/v1/extract-text/url", headers=headers).status_code == 404
        assert client.post("/extract-text/url", headers=headers).status_code == 404
        assert client.get("/metrics").status_code == 401
        metrics = client.get("/metrics", headers=headers)
        assert metrics.status_code == 200
        assert metrics.headers["Cache-Control"] == "no-store"
        assert "api_key_usage" not in metrics.json()

    def test_private_pilot_requires_key_at_startup(self):
        from pydantic import ValidationError
        from config.settings import Settings

        with pytest.raises(ValidationError, match="PRIVATE_PILOT requires at least one API key"):
            Settings(PRIVATE_PILOT=True, API_KEYS=" ", _env_file=None)

    def test_layout_and_plain_analysis_use_separate_cache_entries(self, image_bytes_factory, monkeypatch):
        provider = FakeProvider("{}")
        ocr = StubOCR(blocks=[{"text": "Invoice header"}])
        client, _ = make_client(ocr, provider, monkeypatch=monkeypatch)

        plain = client.post("/v1/analyze?schema=invoice", files=jpeg(image_bytes_factory))
        layout = client.post(
            "/v1/analyze?schema=invoice&use_blocks=true", files=jpeg(image_bytes_factory)
        )

        assert plain.status_code == layout.status_code == 200
        assert provider.calls == 2
        assert "Invoice header" in provider.last_prompt
        assert ocr.result.text in provider.last_prompt

    def test_invoice_preserves_decimal_precision(self, image_bytes_factory, monkeypatch):
        amount = "12345678901234.123456"
        client, _ = make_client(
            StubOCR(text=f"Total {amount}"),
            FakeProvider(f'{{"total": {amount}}}'),
            monkeypatch=monkeypatch,
        )

        response = client.post("/v1/analyze?schema=invoice", files=jpeg(image_bytes_factory))

        assert response.status_code == 200
        body = response.json()
        assert body["data"]["total"] == amount
        assert body["field_evidence"]["total"]["snippet"] == f"Total {amount}"

    def test_invoice_evidence_points_to_source_page(self, pdf_upload, monkeypatch):
        pages = [
            PDFPageResult(page=1, text="Example Supplies\nBDT 1,25,000.00", confidence=0.96),
            PDFPageResult(page=2, text="মোট ৳১,২৫,০০০.০০\nBDT", confidence=0.95),
        ]
        pdf = PDFResult(text="\n".join(page.text for page in pages), pages=pages, total_pages=2)
        provider = FakeProvider(json.dumps({
            "vendor_name": "Example Supplies",
            "invoice_number": "IMAGINED-01",
            "currency": "BDT",
            "total": 125000,
        }))
        client, _ = make_client(StubOCR(pdf_result=pdf), provider, monkeypatch=monkeypatch)

        response = client.post("/v1/analyze?schema=invoice", files=pdf_upload)

        assert response.status_code == 200
        assert response.json()["field_evidence"] == {
            "vendor_name": {"page": 1, "snippet": "Example Supplies"},
            "total": {"page": 2, "snippet": "মোট ৳১,২৫,০০০.০০"},
        }

    def test_invoice_photo_evidence_has_no_page(self, image_bytes_factory, monkeypatch):
        provider = FakeProvider(json.dumps({"invoice_number": "AC-01", "total": 42.50}))
        client, _ = make_client(
            StubOCR(text="Invoice AC-01\nSubtotal 42.50\nTotal 142.50"),
            provider,
            monkeypatch=monkeypatch,
        )
        response = client.post("/v1/analyze?schema=invoice", files=jpeg(image_bytes_factory))

        assert response.status_code == 200
        assert response.json()["field_evidence"] == {
            "invoice_number": {"snippet": "Invoice AC-01"},
        }

    def test_disabled_by_default(self, image_bytes_factory, monkeypatch):
        client, _ = make_client(StubOCR(), enabled=False, monkeypatch=monkeypatch)
        resp = client.post("/v1/analyze?schema=invoice", files=jpeg(image_bytes_factory))
        assert resp.status_code == 503
        assert resp.json()["detail"]["error_code"] == "FEATURE_DISABLED"

    def test_unknown_schema_rejected(self, image_bytes_factory, monkeypatch):
        client, _ = make_client(StubOCR(), FakeProvider("{}"), monkeypatch=monkeypatch)
        resp = client.post("/v1/analyze?schema=spaceship", files=jpeg(image_bytes_factory))
        assert resp.status_code == 400
        assert resp.json()["detail"]["error_code"] == "UNKNOWN_SCHEMA"

    def test_successful_invoice_extraction(self, image_bytes_factory, monkeypatch):
        raw = json.dumps({
            "vendor_name": "ACME LTD", "invoice_number": "1",
            "total": 110.00, "line_items": [{"description": "Widget", "amount": 110.0}],
        })
        provider = FakeProvider(raw)
        client, _ = make_client(StubOCR(), provider, monkeypatch=monkeypatch)
        resp = client.post("/v1/analyze?schema=invoice", files=jpeg(image_bytes_factory))
        assert resp.status_code == 200
        body = resp.json()
        assert body["success"] is True
        assert body["schema_name"] == "invoice"
        assert body["data"]["vendor_name"] == "ACME LTD"
        assert body["data"]["total"] == "110.0"
        assert body["provider"] == "fake"
        assert provider.calls == 1

    def test_missing_invoice_fields_are_reported(self, image_bytes_factory, monkeypatch):
        provider = FakeProvider(json.dumps({
            "vendor_name": "ACME LTD", "invoice_number": "  ", "total": 0,
        }))
        client, _ = make_client(StubOCR(), provider, monkeypatch=monkeypatch)

        resp = client.post("/v1/analyze?schema=invoice", files=jpeg(image_bytes_factory))

        assert resp.status_code == 200
        body = resp.json()
        assert set(body["missing_fields"]) == {"invoice_number", "invoice_date", "currency"}
        assert "review" in body["message"].lower()

    def test_complete_pdf_uses_all_pages(self, pdf_upload, monkeypatch):
        pages = [
            PDFPageResult(page=1, text="PDF SUPPLIER Invoice #1", confidence=0.98),
            PDFPageResult(page=2, text="Total 110.00 BDT", confidence=0.96),
        ]
        pdf_result = PDFResult(text="\n".join(page.text for page in pages), pages=pages, total_pages=2)
        provider = FakeProvider(json.dumps({"vendor_name": "PDF SUPPLIER", "total": 110.00}))
        client, _ = make_client(StubOCR(pdf_result=pdf_result), provider, monkeypatch=monkeypatch)

        resp = client.post("/v1/analyze?schema=invoice", files=pdf_upload)

        assert resp.status_code == 200
        body = resp.json()
        assert body["total_pages"] == body["total_pages_processed"] == 2
        assert body["data"]["vendor_name"] == "PDF SUPPLIER"
        assert provider.calls == 1
        for page in pages:
            assert page.text in provider.last_prompt

    @pytest.mark.parametrize(("page_numbers", "total_pages"), [([1], 2), ([1], None), ([1, 1], 2)])
    def test_unconfirmed_pdf_completeness_stops_analysis(
        self, pdf_upload, page_numbers, total_pages, monkeypatch,
    ):
        pdf_result = PDFResult(
            text="Invoice #1",
            pages=[PDFPageResult(page=page, text="Invoice #1", confidence=0.99)
                   for page in page_numbers],
            total_pages=total_pages,
        )
        provider = FakeProvider("{}")
        client, _ = make_client(StubOCR(pdf_result=pdf_result), provider, monkeypatch=monkeypatch)

        resp = client.post("/v1/analyze?schema=invoice", files=pdf_upload)

        assert resp.status_code == 422
        assert resp.json()["detail"]["error_code"] == "PDF_INCOMPLETE"
        assert provider.calls == 0

    def test_missing_upload_is_rejected(self, monkeypatch):
        provider = FakeProvider("{}")
        client, _ = make_client(StubOCR(), provider, monkeypatch=monkeypatch)

        assert client.post("/v1/analyze?schema=invoice").status_code == 422
        assert provider.calls == 0

    def test_two_upload_types_are_rejected(self, pdf_upload, image_bytes_factory, monkeypatch):
        provider = FakeProvider("{}")
        client, _ = make_client(StubOCR(), provider, monkeypatch=monkeypatch)

        files = {**pdf_upload, **jpeg(image_bytes_factory)}
        assert client.post("/v1/analyze?schema=invoice", files=files).status_code == 422
        assert provider.calls == 0

    def test_json_fences_are_tolerated(self, image_bytes_factory, monkeypatch):
        raw = "```json\n{\"merchant_name\": \"Cafe\", \"total\": 12.42}\n```"
        client, _ = make_client(StubOCR(), FakeProvider(raw), monkeypatch=monkeypatch)
        resp = client.post("/v1/analyze?schema=receipt", files=jpeg(image_bytes_factory))
        assert resp.status_code == 200
        assert resp.json()["data"]["merchant_name"] == "Cafe"

    def test_invalid_json_is_502(self, image_bytes_factory, monkeypatch):
        client, _ = make_client(StubOCR(), FakeProvider("not json at all"),
                                monkeypatch=monkeypatch)
        resp = client.post("/v1/analyze?schema=invoice", files=jpeg(image_bytes_factory))
        assert resp.status_code == 502
        assert resp.json()["detail"]["error_code"] == "ANALYSIS_FAILED"

    def test_schema_mismatch_is_502(self, image_bytes_factory, monkeypatch):
        # total must be a number; a string that can't coerce fails validation
        raw = json.dumps({"total": "not-a-number"})
        client, _ = make_client(StubOCR(), FakeProvider(raw), monkeypatch=monkeypatch)
        resp = client.post("/v1/analyze?schema=invoice", files=jpeg(image_bytes_factory))
        assert resp.status_code == 502

    def test_no_text_detected_is_400(self, image_bytes_factory, monkeypatch):
        client, _ = make_client(StubOCR(text=""), FakeProvider("{}"),
                                monkeypatch=monkeypatch)
        resp = client.post("/v1/analyze?schema=invoice", files=jpeg(image_bytes_factory))
        assert resp.status_code == 400
        assert resp.json()["detail"]["error_code"] == "NO_TEXT_DETECTED"

    def test_provider_error_is_503(self, image_bytes_factory, monkeypatch):
        from exceptions.custom_exceptions import ProviderError

        class DeadProvider:
            name, model = "dead", "x"

            async def generate_json(self, *, system, user, json_schema):
                raise ProviderError("connection refused")

        client, _ = make_client(StubOCR(), DeadProvider(), monkeypatch=monkeypatch)
        resp = client.post("/v1/analyze?schema=invoice", files=jpeg(image_bytes_factory))
        assert resp.status_code == 503
        assert resp.json()["detail"]["error_code"] == "PROVIDER_UNAVAILABLE"

    def test_result_is_cached(self, image_bytes_factory, monkeypatch):
        provider = FakeProvider(json.dumps({"vendor_name": "ACME LTD"}))
        client, _ = make_client(StubOCR(), provider, monkeypatch=monkeypatch)
        files = jpeg(image_bytes_factory)
        r1 = client.post("/v1/analyze?schema=invoice", files=files)
        r2 = client.post("/v1/analyze?schema=invoice", files=jpeg(image_bytes_factory))
        assert r1.status_code == r2.status_code == 200
        # Second identical request served from cache: provider called only once
        assert provider.calls == 1
        assert r2.json()["cache_hit"] is True


@pytest.mark.unit
class TestSchemaModels:

    def test_registry_exposed_and_schemas_valid(self):
        from models.analysis import SCHEMA_REGISTRY, get_schema_model
        assert set(SCHEMA_REGISTRY) == {"invoice", "receipt", "bank_statement"}
        # Every preset must produce a JSON schema (used by the provider)
        for name in SCHEMA_REGISTRY:
            schema = get_schema_model(name).model_json_schema()
            assert schema["type"] == "object"

    def test_optional_fields_allow_nulls(self):
        from models.analysis import Invoice
        # A near-empty document must validate (all fields optional)
        inv = Invoice.model_validate({"vendor_name": "X"})
        assert inv.total is None
        assert inv.line_items == []
