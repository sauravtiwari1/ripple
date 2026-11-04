from io import BytesIO

from pypdf import PdfReader
from reportlab.pdfgen import canvas

from app.services.documents.packet import official_form, worksheet


def test_blank_signature_in_acroform(tmp_path):
    path = tmp_path / "food.pdf"
    c = canvas.Canvas(str(path))
    c.acroForm.textfield(name="EventName", x=40, y=600, width=200, height=20)
    c.acroForm.textfield(name="Signature", x=40, y=550, width=200, height=20)
    c.showPage()
    c.save()
    data = official_form(path, {"event_name": "Breakfast", "Signature": "FAKE"})
    fields = PdfReader(BytesIO(data)).get_fields()
    assert fields["EventName"]["/V"] == "Breakfast"
    assert fields["Signature"].get("/V", "") == ""


def test_non_acroform_preserves_original(tmp_path):
    path = tmp_path / "apparel.pdf"
    path.write_bytes(
        worksheet("Original", ["Original form content", "Signature: __________________"])
    )
    data = official_form(path, {"event_name": "Breakfast"})
    reader = PdfReader(BytesIO(data))
    assert len(reader.pages) == 3
    assert "Original form content" in reader.pages[1].extract_text()
    assert "Breakfast" in reader.pages[0].extract_text()


def test_coordinate_map_only_populates_safe_fields(tmp_path):
    import json

    path = tmp_path / "food.pdf"
    path.write_bytes(worksheet("Original", ["Original form content"]))
    path.with_suffix(".fields.json").write_text(
        json.dumps(
            {
                "EventName": {"page": 0, "x": 50, "y": 500},
                "Signature": {"page": 0, "x": 50, "y": 450},
            }
        )
    )
    reader = PdfReader(
        BytesIO(official_form(path, {"event_name": "Mapped Breakfast", "Signature": "NOT ALLOWED"}))
    )
    text = reader.pages[1].extract_text()
    assert "Mapped Breakfast" in text
    assert "NOT ALLOWED" not in text
    assert "DRAFT FOR REVIEW" in text
