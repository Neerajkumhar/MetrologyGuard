from io import BytesIO
import json
from docx import Document
from docx.shared import Inches

from app.models import DeclarationResult, Inspection, InspectionImage, User
from app.storage import StorageBackend


def generate_docx_report(
    inspection: Inspection,
    images: list[InspectionImage],
    results: list[DeclarationResult],
    inspector: User | None,
    storage: StorageBackend,
) -> bytes:
    """Generate an editable Word (.docx) compliance report for officers."""
    doc = Document()
    doc.add_heading("CompliLens — Legal Metrology Compliance Inspection Report", level=1)
    doc.add_paragraph(
        "Generated under the Legal Metrology Act, 2009 & Legal Metrology (Packaged Commodities) Rules, 2011."
    )

    langs: list[str] = []
    for img in images:
        try:
            for l_code in json.loads(img.detected_languages_json or "[]"):
                if l_code not in langs:
                    langs.append(l_code)
        except Exception:
            pass

    meta_table = doc.add_table(rows=5, cols=2)
    meta_table.style = "Table Grid"
    meta_items = [
        ("Reference Code", f"{inspection.reference_code} | Status: {inspection.status.upper()} ({inspection.compliance_score}/100)"),
        ("Product / Brand / Category", f"{inspection.product_name} / {inspection.brand or '-'} / {inspection.category}"),
        ("Source Type / URL", f"{inspection.source_type} | {inspection.source_url or 'Local package images'}"),
        ("Inspecting Officer", f"{inspector.name if inspector else 'System'} ({inspector.badge_id if inspector else '-'})"),
        ("Detected Languages / Timestamp", f"{', '.join(langs) or 'en'} | {str(inspection.created_at)[:19]}"),
    ]
    for idx, (k, v) in enumerate(meta_items):
        meta_table.rows[idx].cells[0].text = k
        meta_table.rows[idx].cells[1].text = v

    doc.add_heading("Declaration Checklist & Findings", level=2)
    rule_table = doc.add_table(rows=1, cols=6)
    rule_table.style = "Table Grid"
    headers = ["Rule", "Declaration", "Status", "Severity", "Extracted / Verified", "Remarks"]
    for i, h in enumerate(headers):
        rule_table.rows[0].cells[i].text = h

    for r in results:
        row_cells = rule_table.add_row().cells
        row_cells[0].text = r.rule_code
        row_cells[1].text = r.rule_name
        row_cells[2].text = r.status.upper()
        row_cells[3].text = r.severity.upper()
        row_cells[4].text = r.verified_value or r.extracted_value or "-"
        row_cells[5].text = r.message

    doc.add_heading("Inspector Notes & Legal Remarks (Editable)", level=2)
    doc.add_paragraph(inspection.inspector_notes or "Add enforcement remarks, hearing date, or notice details here.")

    for img in images[:4]:
        path_to_read = img.annotated_path or img.file_path
        try:
            data = storage.read_bytes(path_to_read)
            doc.add_heading(f"Image Attachment ({img.panel_type.upper()})", level=3)
            doc.add_picture(BytesIO(data), width=Inches(4.5))
        except Exception:
            continue

    out = BytesIO()
    doc.save(out)
    return out.getvalue()
