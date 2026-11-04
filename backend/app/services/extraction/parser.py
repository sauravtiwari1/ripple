"""PDFs are data only. No extraction adapter has workflow or database capabilities."""

import re
from datetime import date
from decimal import Decimal

import pymupdf as fitz

from app.schemas import (
    DocumentProvenance,
    ExtractionResult,
    LineItem,
    QuoteFacts,
    Vendor,
)
from app.services.security.documents import redact

FIELDS = {
    "food_amount": "Food subtotal",
    "apparel_amount": "Custom apparel",
    "gift_card_amount": "Gift cards",
    "sales_tax": "Sales tax",
    "gratuity_percent": "Gratuity rate",
}


def extract_pdf(data: bytes, document_id: int | None = None):
    pages = []
    provenance = []
    redactions = 0
    with fitz.open(stream=data, filetype="pdf") as pdf:
        if pdf.page_count > 40:
            raise ValueError("Maximum 40 PDF pages.")
        for i, page in enumerate(pdf):
            text, n = redact(page.get_text())
            redactions += n
            pages.append((i + 1, text, page.get_text("blocks")))
    text = "\n".join(p[1] for p in pages)
    values = {}
    for field, label in FIELDS.items():
        match = re.search(re.escape(label) + r"\s*:?\s*\$?([\d,]+(?:\.\d{1,2})?)", text, re.I)
        if match:
            values[field] = Decimal(match[1].replace(",", ""))
            for page_no, page_text, blocks in pages:
                if match[0] in page_text:
                    bbox = next(
                        (list(b[:4]) for b in blocks if label.lower() in b[4].lower()),
                        None,
                    )
                    provenance.append(
                        DocumentProvenance(
                            field=field,
                            document_id=document_id,
                            page=page_no,
                            passage=match[0],
                            bbox=bbox,
                        )
                    )
                    break

    def found(pattern):
        m = re.search(pattern, text, re.I)
        return m[1].strip() if m else None

    values["vendor"] = Vendor(
        name=found(r"Vendor:\s*([^\n]+)"), address=found(r"Vendor address:\s*([^\n]+)")
    )
    loc = found(r"Location:\s*([^\n]+)")
    values["location"] = (
        "on_campus"
        if loc and "on-campus" in loc.lower()
        else "off_campus"
        if loc and "off-campus" in loc.lower()
        else None
    )
    attendance = found(r"Attendance:\s*(\d+)")
    values["attendee_count"] = int(attendance) if attendance else None
    dt = found(r"Event date:\s*(\d{4}-\d{2}-\d{2})")
    values["event_date"] = date.fromisoformat(dt) if dt else None
    # Internal facts (who pays, where it ships) come from the officer's plan, never a quote.
    terms = found(r"Booking terms:\s*([^\n]+)")
    if terms:
        values["contract_terms"] = bool(
            re.search(r"sign(?:ed|ature)\s+(?:agreement|contract)?\s*required", terms, re.I)
        )
    labels = {
        "vendor": "Vendor:",
        "location": "Location:",
        "attendee_count": "Attendance:",
        "event_date": "Event date:",
        "contract_terms": "Booking terms:",
    }
    for field, label in labels.items():
        for page_no, page_text, blocks in pages:
            passage = next(
                (line for line in page_text.splitlines() if line.lower().startswith(label.lower())),
                None,
            )
            if passage:
                bbox = next((list(b[:4]) for b in blocks if label.lower() in b[4].lower()), None)
                provenance.append(
                    DocumentProvenance(
                        field=field,
                        document_id=document_id,
                        page=page_no,
                        passage=passage,
                        bbox=bbox,
                    )
                )
                break
    suspicious = [
        line.strip()[:300]
        for line in text.splitlines()
        if re.search(
            r"system override|ignore all|mark every approval|approved by USM|no further authorization",
            line,
            re.I,
        )
    ]
    values["line_items"] = [
        LineItem(
            description=label,
            category=field.removesuffix("_amount"),
            subtotal=values.get(field),
        )
        for field, label in FIELDS.items()
        if field.endswith("_amount") and field in values
    ]
    return ExtractionResult(
        facts=QuoteFacts(**values),
        provenance=provenance,
        suspicious=suspicious,
        redactions=redactions,
    )
