"""Exercise /v1/analyze from uploaded files to structured invoice fields."""

import argparse
import math
import os
import time
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from statistics import median

import httpx
from PIL import ImageFont, features

from evals.invoice_fixtures import INVOICES, InvoiceFixture
from models.analysis import INVOICE_REVIEW_FIELDS


@dataclass
class Result:
    name: str
    elapsed_ms: float
    outcome: str
    fields: dict = field(default_factory=dict)
    problem: str = ""


def normalized_text(value):
    return unicodedata.normalize("NFC", " ".join(value.split())).casefold()


def same_value(name, expected, value):
    if name == "total":
        try:
            return Decimal(expected) == Decimal(str(value))
        except InvalidOperation:
            return False
    return isinstance(value, str) and normalized_text(expected) == normalized_text(value)


def score_field(name, expected, value):
    if value is None or (isinstance(value, str) and not value.strip()):
        return "correct" if expected is None else "missing"
    if expected is None:
        return "unexpected"
    return "correct" if same_value(name, expected, value) else "wrong"


def request_result(fixture, response, elapsed_ms):
    try:
        payload = response.json()
    except ValueError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    detail = payload.get("detail")
    code = detail.get("error_code") if isinstance(detail, dict) else None
    if fixture.rejection_code:
        if response.status_code == 422 and code == fixture.rejection_code:
            return Result(fixture.name, elapsed_ms, "expected rejection")
        return Result(
            fixture.name, elapsed_ms, "failed",
            problem=f"expected 422 {fixture.rejection_code}, got {response.status_code} {code or ''}".strip(),
        )

    data = payload.get("data")
    if not response.is_success or payload.get("success") is not True or not isinstance(data, dict):
        return Result(
            fixture.name, elapsed_ms, "failed",
            fields=dict.fromkeys(INVOICE_REVIEW_FIELDS, "failed"),
            problem=f"HTTP {response.status_code} {code or 'without a successful invoice result'}",
        )

    scores = {
        name: score_field(name, fixture.expected[name], data.get(name))
        for name in INVOICE_REVIEW_FIELDS
    }
    return Result(
        fixture.name, elapsed_ms, "scored", scores, page_problem(fixture, payload),
    )


def page_problem(fixture, payload):
    if fixture.total_page is None:
        return ""
    pages = len(fixture.pages)
    if payload.get("total_pages") != pages or payload.get("total_pages_processed") != pages:
        return f"expected {pages} PDF pages to be processed"
    evidence = payload.get("field_evidence") or {}
    total = evidence.get("total") if isinstance(evidence, dict) else None
    if not isinstance(total, dict) or total.get("page") != fixture.total_page:
        return f"expected total evidence on page {fixture.total_page}"
    return ""


def evaluate(client: httpx.Client, endpoint: str, fixture: InvoiceFixture, bangla_font=None):
    content = fixture.render(bangla_font)
    upload_field = "pdf" if fixture.format == "PDF" else "image"
    started = time.monotonic()
    try:
        response = client.post(
            endpoint,
            params={"schema": "invoice"},
            files={upload_field: (fixture.filename, content, fixture.mime_type)},
        )
    except httpx.RequestError as error:
        failed_fields = {} if fixture.rejection_code else dict.fromkeys(INVOICE_REVIEW_FIELDS, "failed")
        return Result(
            fixture.name, (time.monotonic() - started) * 1000, "failed", failed_fields,
            type(error).__name__,
        )
    return request_result(fixture, response, (time.monotonic() - started) * 1000)


def report(results):
    failures = 0
    counts = {name: Counter() for name in INVOICE_REVIEW_FIELDS}
    for result in results:
        errors = [f"{key}={status}" for key, status in result.fields.items() if status != "correct"]
        if result.problem:
            errors.append(result.problem)
        if result.outcome == "failed" or errors:
            failures += 1
        for name, status in result.fields.items():
            counts[name][status] += 1
        notes = "; ".join(errors) or result.outcome
        print(f"{result.name:<23} {result.elapsed_ms / 1000:>6.2f}s  {notes}")

    print()
    statuses = ("correct", "wrong", "missing", "unexpected", "failed")
    print(f"{'field':<16}" + "".join(f"{name:>12}" for name in statuses))
    for name, field_counts in counts.items():
        print(f"{name:<16}" + "".join(f"{field_counts[status]:>12}" for status in statuses))

    times = sorted(result.elapsed_ms / 1000 for result in results)
    p95 = times[math.ceil(0.95 * len(times)) - 1]
    request_failures = sum(result.outcome == "failed" for result in results)
    print(f"Cases with errors: {failures}/{len(results)}. Failed requests: {request_failures}.")
    print(f"HTTP round trip: median {median(times):.2f}s, p95 {p95:.2f}s.")
    return failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8080", help="Running staging service URL")
    parser.add_argument("--bangla-font", help="Path to a Bangla OpenType/TrueType font; enables two extra cases")
    parser.add_argument("--timeout", default=120.0, type=float, help="Request timeout in seconds")
    args = parser.parse_args()
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--timeout must be a finite positive number")
    if args.bangla_font:
        if not features.check_feature("raqm"):
            parser.error("--bangla-font requires Pillow with libraqm for Bangla text shaping")
        try:
            ImageFont.truetype(args.bangla_font, 32, layout_engine=ImageFont.Layout.RAQM)
        except OSError:
            parser.error("--bangla-font must point to a readable font file")
    else:
        print("Bangla cases skipped. Supply --bangla-font with Pillow libraqm support to include them.")

    fixtures = [fixture for fixture in INVOICES if args.bangla_font or not fixture.needs_bangla_font]
    key = os.environ.get("OCR_EVAL_API_KEY")
    headers = {"X-API-Key": key} if key else {}
    with httpx.Client(timeout=args.timeout, headers=headers, follow_redirects=False) as client:
        endpoint = args.base_url.rstrip("/") + "/v1/analyze"
        results = [evaluate(client, endpoint, fixture, args.bangla_font) for fixture in fixtures]
    return int(report(results) > 0)


if __name__ == "__main__":
    raise SystemExit(main())
