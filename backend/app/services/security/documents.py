import re

from fastapi import HTTPException

MAX_UPLOAD = 8 * 1024 * 1024
RETENTION_DEFAULT_DAYS = 365


def safe_filename(name):
    return (
        re.sub(r"[^A-Za-z0-9._ -]", "_", name.replace("\\", "/").rsplit("/", 1)[-1])[:140]
        or "document.pdf"
    )


PATTERNS = [
    r"\b(?:\d[\s-]*?){13,19}\b",
    r"\b\d{3}-\d{2}-\d{4}\b",
    r"(?i)(?:password|passcode|authorization|api[_ -]?key|access[_ -]?token|token|bank account|routing number)\s*[:=]\s*(?:Bearer\s+)?\S+",
    r"\bsk-[A-Za-z0-9_-]{12,}\b",
]


def redact(text):
    count = 0
    for pattern in PATTERNS:
        text, n = re.subn(pattern, "[REDACTED SENSITIVE FIELD]", text)
        count += n
    return text, count


def validate_pdf(data):
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "PDF exceeds the 8 MB limit.")
    if not data.startswith(b"%PDF-"):
        raise HTTPException(415, "Only valid PDF files are supported.")


def ensure_safe_text(value):
    """Reject recognized secrets rather than storing or echoing them in provenance."""
    if value and redact(value)[1]:
        raise ValueError(
            "Sensitive content is not permitted. Remove credentials or financial identifiers."
        )
    return value


def inspect_pdf(data, filename="document.pdf"):
    """Screen decoded non-page channels; active content is never accepted."""
    import json

    import pymupdf as fitz

    try:
        ensure_safe_text(filename)
        with fitz.open(stream=data, filetype="pdf") as pdf:
            if pdf.needs_pass or not 0 < pdf.page_count <= 40:
                raise ValueError("Unsupported encrypted or oversized PDF.")
            if pdf.embfile_count():
                raise ValueError("Embedded attachments are not supported.")
            metadata = pdf.metadata or {}
            # PDF timestamps contain 14 digits but are not payment-card numbers.
            screened = {
                key: value
                for key, value in metadata.items()
                if key not in ("creationDate", "modDate")
                or not re.fullmatch(r"D:\d{14}(?:[Zz]|[+-]\d{2}'?\d{2}'?)?", value or "")
            }
            ensure_safe_text(json.dumps(screened))
            ensure_safe_text(pdf.get_xml_metadata())
            for page in pdf:
                for annotation in page.annots() or []:
                    ensure_safe_text(json.dumps(annotation.info))
                for widget in page.widgets() or []:
                    ensure_safe_text(f"{widget.field_name}: {widget.field_value}")
                for link in page.get_links():
                    ensure_safe_text(str(link.get("uri", "")))
            for xref in range(1, pdf.xref_length()):
                obj = pdf.xref_object(xref)
                if re.search(
                    r"/(?:JavaScript|JS|Launch|EmbeddedFile|RichMedia|SubmitForm|ImportData|GoToR)\b",
                    obj,
                ):
                    raise ValueError("Active PDF actions are not supported.")
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(
            422,
            "PDF rejected: remove sensitive fields, embedded attachments, active actions, or encryption.",
        ) from exc
