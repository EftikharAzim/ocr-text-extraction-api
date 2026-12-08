"""Locate extracted invoice values in the OCR returned for this upload."""

import re
import unicodedata
from decimal import Decimal

from models.analysis import FieldEvidence, INVOICE_REVIEW_FIELDS


_AMOUNT = re.compile(
    r"(?<![\w.,+\-])[+\-]?(?:\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})+,\d{3}|\d+)(?:\.\d+)?"
    r"(?![\w]|[.,]\d)"
)
_TOTAL_LABEL = re.compile(r"\b(?:grand total|total due|amount due|total)\b|মোট", re.IGNORECASE)
_OTHER_TOTAL_LABEL = re.compile(r"\b(?:sub\s*total|tax total|total tax)\b|উপমোট", re.IGNORECASE)


def find_invoice_evidence(
    data: dict, sources: list[tuple[int | None, str]]
) -> dict[str, FieldEvidence]:
    """Return candidate source lines, omitting missing or ambiguous matches."""
    evidence = {}
    for field in INVOICE_REVIEW_FIELDS:
        value = data.get(field)
        if value is None or not str(value).strip():
            continue
        exact_value = unicodedata.normalize("NFC", " ".join(str(value).split()))
        pattern = re.compile(rf"(?<!\w){re.escape(exact_value)}(?!\w)", re.IGNORECASE)
        target_amount = Decimal(exact_value) if field == "total" else None
        candidates = []
        labeled_totals = []
        for page, text in sources:
            for raw_line in text.splitlines():
                line = unicodedata.normalize("NFC", " ".join(raw_line.split()))
                if target_amount is not None:
                    if _OTHER_TOTAL_LABEL.search(line):
                        continue
                    matches = [
                        match for match in _AMOUNT.finditer(line)
                        if Decimal(match[0].replace(",", "")) == target_amount
                    ]
                else:
                    matches = list(pattern.finditer(line))
                for match in matches:
                    start = max(0, match.start() - 65)
                    end = min(len(line), match.end() + 65)
                    context = FieldEvidence(snippet=line[start:end], page=page)
                    candidates.append(context)
                    if target_amount is not None and _TOTAL_LABEL.search(line):
                        labeled_totals.append(context)
        candidates = labeled_totals or candidates
        if len(candidates) == 1:
            evidence[field] = candidates[0]
    return evidence
