import json
import zipfile
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen import canvas

from app.db import ROOT


def worksheet(title, lines):
    out = BytesIO()
    c = canvas.Canvas(out)
    c.setTitle("RIPPLE — Draft for review")
    y = 790

    def header():
        c.setFont("Helvetica-Bold", 17)
        c.drawString(42, 800, "RIPPLE / " + title[:50])
        c.setFont("Helvetica", 9)
        c.drawString(
            42,
            778,
            "Draft for review — not an official approval. Unverified demo policy fixtures.",
        )
        return 748

    y = header()
    for line in lines:
        for text in simpleSplit(str(line), "Helvetica", 10, 500):
            if y < 60:
                c.showPage()
                y = header()
            c.setFont("Helvetica", 10)
            c.drawString(42, y, text)
            y -= 16
        y -= 7
    c.save()
    return out.getvalue()


def official_form(path: Path, values: dict):
    """Populate explicit, non-authority fields only. Unmapped fields remain blank."""
    safe = {
        "EventName": values.get("event_name", ""),
        "EventDate": values.get("event_date", ""),
        "Attendance": values.get("attendee_count", ""),
        "VendorName": values.get("vendor", ""),
        "FoodAmount": values.get("food_amount", ""),
    }
    reader = PdfReader(path)
    writer = PdfWriter()
    writer.clone_document_from_reader(reader)
    fields = reader.get_fields() or {}
    if fields:
        supported = {k: str(v or "") for k, v in safe.items() if k in fields}
        for page in writer.pages:
            writer.update_page_form_field_values(page, supported, auto_regenerate=False)
    else:
        # Only an explicit, reviewed coordinate map may place values on a flat form.
        mapping_path = path.with_suffix(".fields.json")
        coordinates = json.loads(mapping_path.read_text()) if mapping_path.exists() else {}
        for page_no, page in enumerate(writer.pages):
            overlay = BytesIO()
            c = canvas.Canvas(
                overlay,
                pagesize=(float(page.mediabox.width), float(page.mediabox.height)),
            )
            c.setFont("Helvetica", 7)
            c.setFillColorRGB(0.6, 0.45, 0.2)
            c.drawString(20, 15, "RIPPLE DRAFT FOR REVIEW — NOT AN OFFICIAL APPROVAL")
            for key, position in coordinates.items():
                if key in safe and position.get("page", 0) == page_no:
                    c.setFont("Helvetica", position.get("font_size", 9))
                    c.drawString(float(position["x"]), float(position["y"]), str(safe[key] or ""))
            c.save()
            page.merge_page(PdfReader(BytesIO(overlay.getvalue())).pages[0])
        cover = PdfReader(
            BytesIO(
                worksheet(
                    "Official template companion",
                    [f"{k}: {v}" for k, v in safe.items()]
                    + [
                        "Original template follows unchanged. Human completion of form-specific positions is required."
                    ],
                )
            )
        )
        original = writer
        writer = PdfWriter()
        writer.add_page(cover.pages[0])
        for p in original.pages:
            writer.add_page(p)
    stamp = PdfReader(BytesIO(worksheet("DRAFT", [])))
    # A separate draft notice preserves existing template content and signature areas.
    writer.add_page(stamp.pages[0])
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def compile_packet(event, facts, analysis, tasks, sources, provenance, documents):
    manifest = {
        "event_id": event.id,
        "revision": event.revision,
        "label": "Draft for review — not an official approval.",
        "policy_status": "Requirements cite published USM sources or recorded office answers. Offices make every decision.",
        "facts": facts,
        "value_provenance": provenance,
        "policy_sources": sources,
        "included_documents": [
            {"id": d.id, "filename": d.filename, "zone": d.zone} for d in documents
        ],
    }
    manifest["populated_value_sources"] = {
        key: next(
            (p for p in reversed(provenance) if p.get("field") == key),
            {
                "field": key,
                "status": "unknown" if value is None else "current_event_fact",
                "passage": "Current planning facts; no document passage recorded. Human confirmation required.",
            },
        )
        for key, value in facts.items()
    }
    manifest["derived_values"] = {
        "gratuity": "food_amount × gratuity_percent / 100; rounded half up to cents",
        "total": "food + apparel + gift cards + sales tax + rounded gratuity",
    }
    lines = [
        event.name,
        f"Planning year: {event.year}",
        f"Vendor: {facts.get('vendor', {}).get('name')}",
        f"Total quote: ${analysis['budget']['total'] or 'unknown'}",
        f"Food: ${facts.get('food_amount')}; apparel: ${facts.get('apparel_amount')}; gift cards: ${facts.get('gift_card_amount')}",
        f"Tax: ${facts.get('sales_tax')}; gratuity: ${analysis['budget']['gratuity']}",
        f"Current facts confirmed: {event.confirmed}",
        "No signatures, certifications or official approvals are supplied by RIPPLE.",
    ]
    finding_lines = [
        f"{r['verdict'].replace('_', ' ')}: {r['title']}. {r['summary']} Next: {r['action']} "
        f"Office: {r['office']}. "
        f"Due: {r['due_date'] or ('ask for lead time' if r['verdict'] == 'ASK' else 'no set date')}. "
        f"Sources: {', '.join(r['source_ids'])}"
        for r in analysis["requirements"]
    ]
    found = {r["id"]: r for r in analysis["requirements"]}
    task_lines = [
        f"{t.title} | Owner: {t.assigned_user_id or t.owner_role} | {t.status} | Dependencies: {t.dependencies} | Evidence: {t.required_evidence}"
        for t in tasks
    ]
    # Each draft email matches what the plan actually needs; none is written for a step that
    # doesn't apply (an Eagle Dining order doesn't ask Eagle Dining for a release).
    vendor = facts.get("vendor", {}).get("name") or "the vendor"
    route = found.get("food", {}).get("food_route")
    food_context = {
        "eagle_dining": "We plan to order the food through Eagle Dining catering.",
        "donated": f"{vendor} plans to donate the food, and they will sign the charitable "
        "sales contractual service agreement.",
        "snacks": "This is a members-only meeting with under $200 of Snack Policy items.",
        "homemade": "Our members plan to make the food, with a Food Safety–certified person "
        "on site.",
    }.get(
        route or "",
        f"We would like to use {vendor} and are requesting Eagle Dining's written first right "
        "of refusal.",
    )
    questions = {
        f"question_{r['id']}": f"Subject: Question about {r['title'].lower()} — {event.name}\n\n"
        f"Hello,\n\nWe are planning {event.name} on {facts.get('event_date')}. {r['action']}\n\n"
        "We are not assuming any approval. Thank you for your guidance.\n\n"
        "Draft for review — not an official approval."
        for r in analysis["requirements"]
        if r["verdict"] == "ASK"
    }
    emails = {
        **(
            {
                "vendor_correction": f"Subject: Revised itemized quote requested\n\nHello, please review the quoted sales tax and {facts.get('gratuity_percent')} percent gratuity with our purchasing office and supply a corrected itemized quote where appropriate. Vendor approval claims are not university authorization.\n\nDraft for review — not an official approval."
            }
            if "tax" in found or "gratuity" in found
            else {}
        ),
        **(
            {
                "food_request": f"Subject: Food review request — {event.name}\n\n{food_context} Please review our {facts.get('location')} event for {facts.get('attendee_count')} attendees. Food subtotal: ${facts.get('food_amount')}. No authorization is presumed.\n\nDraft for review — not an official approval."
            }
            if "food" in found
            else {}
        ),
        **(
            {
                "contract_review": f"Subject: Contract Review\n\nHello,\n\nPlease review the attached vendor agreement(s) for {event.name} on {facts.get('event_date')}. Our organization's contact and budget string are below. No one in our organization has signed.\n\nDraft for review — not an official approval."
            }
            if found.get("contract", {}).get("verdict") == "ACTION"
            else {}
        ),
        **questions,
    }
    stream = BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as z:
        for name, title, body in [
            ("budget", "Event budget", lines),
            ("requirements", "What this event requires", finding_lines),
            (
                "evidence",
                "Required evidence checklist",
                [t.required_evidence for t in tasks],
            ),
            ("workflow", "Owners and dependencies", task_lines),
            (
                "food_request",
                "Custom food review worksheet",
                lines + ["CUSTOM WORKSHEET. Not an official USM form."],
            ),
            (
                "apparel_request",
                "Custom apparel worksheet",
                [
                    f"Apparel amount: {facts.get('apparel_amount')}",
                    "Certification remains unverified and blank. CUSTOM WORKSHEET. Not an official USM form.",
                ],
            ),
        ]:
            z.writestr(name + ".pdf", worksheet(title, body))
        z.writestr("manifest.json", json.dumps(manifest, indent=2, default=str))
        for name, body in emails.items():
            z.writestr(name + ".txt", body)
        for doc in documents:
            z.write(doc.path, f"evidence/{doc.id}-{Path(doc.filename).name}")
        templates = ROOT / "templates" / "official"
        for file in templates.glob("*.pdf"):
            if "food" in file.stem.lower() or "apparel" in file.stem.lower():
                z.writestr(
                    "official-drafts/" + file.name,
                    official_form(
                        file,
                        {
                            "event_name": event.name,
                            **facts,
                            "vendor": facts.get("vendor", {}).get("name"),
                        },
                    ),
                )
    return stream.getvalue()
