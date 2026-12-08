import csv
from io import BytesIO, StringIO
import cv2
from docx import Document
import numpy as np


def _png_bytes() -> bytes:
    img = np.full((120, 160, 3), 240, dtype=np.uint8)
    cv2.putText(img, "MRP 99", (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 2)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def test_pdf_docx_and_csv_generation(tmp_path):
    from app.exports.csv_export import generate_csv_export
    from app.exports.docx_report import generate_docx_report
    from app.exports.pdf_report import generate_pdf_report
    from app.models import DeclarationResult, Inspection, InspectionImage, User
    from app.storage import LocalStorageBackend

    storage = LocalStorageBackend(tmp_path)
    ann_key = storage.save_bytes("insp/1/annotated.png", _png_bytes())
    ev_key = storage.save_bytes("insp/1/evidence.png", _png_bytes())

    user = User(id=1, name="Ananya Sharma", email="insp@example.local", password_hash="x", role="inspector", badge_id="LMO-14")
    insp = Inspection(
        id=1,
        reference_code="CL-2026-9001",
        inspector_id=1,
        source_type="image",
        product_name="A & B Spice <Special> ₹199",
        brand="SpiceCo & Sons",
        category="Food & Beverage",
        compliance_score=82,
        status="non_compliant",
        inspector_notes="Price <200 & valid > check.",
    )
    images = [
        InspectionImage(
            id=1,
            inspection_id=1,
            panel_type="pdp",
            file_path=ann_key,
            annotated_path=ann_key,
            detected_languages_json='["en", "hi"]',
            blur_score=140.0,
            contrast_score=42.0,
        ),
        InspectionImage(
            id=2,
            inspection_id=1,
            panel_type="evidence",
            file_path=ev_key,
        ),
    ]
    results = [
        DeclarationResult(
            id=1,
            inspection_id=1,
            rule_code="R-04",
            rule_name="Maximum Retail Price (MRP)",
            status="fail",
            severity="critical",
            extracted_value="₹ 50 & <tag>",
            source_panel="pdp",
            message="Missing mandatory MRP <50g & >10g declaration.",
        ),
        DeclarationResult(
            id=2,
            inspection_id=1,
            rule_code="R-03",
            rule_name="Net Quantity & Standard Units",
            status="pass",
            severity="pass",
            extracted_value="200 g",
            source_panel="pdp",
            message="Standard SI unit.",
        ),
    ]

    pdf_bytes = generate_pdf_report(insp, images, results, user, storage)
    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 1500

    docx_bytes = generate_docx_report(insp, images, results, user, storage)
    doc = Document(BytesIO(docx_bytes))
    full_doc_text = "\n".join(p.text for p in doc.paragraphs)
    for table in doc.tables:
        for row in table.rows:
            full_doc_text += "\n" + " | ".join(c.text for c in row.cells)
    assert "CL-2026-9001" in full_doc_text
    assert "Maximum Retail Price" in full_doc_text

    csv_bytes = generate_csv_export([(insp, results, user)])
    reader = list(csv.DictReader(StringIO(csv_bytes.decode("utf-8"))))
    assert len(reader) == 1
    assert reader[0]["reference_code"] == "CL-2026-9001"
    assert reader[0]["compliance_score"] == "82"
    assert "R-04" in reader[0]["failed_rules"]
