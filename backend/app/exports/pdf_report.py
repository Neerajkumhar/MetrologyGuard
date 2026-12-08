from io import BytesIO
import json
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image as RLImage, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.models import DeclarationResult, Inspection, InspectionImage, User
from app.storage import StorageBackend


def _pdf_safe(text: str | None) -> str:
    if not text:
        return "-"
    normalized = text.replace("\u20b9", "Rs. ").replace("₹", "Rs. ")
    # ReportLab built-in Helvetica supports Latin-1; replace unsupported glyphs safely
    return normalized.encode("latin-1", errors="replace").decode("latin-1")


def _pdf_para(text: str | None, style) -> Paragraph:
    return Paragraph(escape(_pdf_safe(text)), style)


def generate_pdf_report(
    inspection: Inspection,
    images: list[InspectionImage],
    results: list[DeclarationResult],
    inspector: User | None,
    storage: StorageBackend,
) -> bytes:
    """Generate a formal Legal Metrology compliance inspection report in PDF format."""
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=16 * mm, bottomMargin=16 * mm)
    styles = getSampleStyleSheet()
    story = []

    story.append(Paragraph("CompliLens — Legal Metrology (Packaged Commodities) Rules, 2011 Report", styles["Title"]))
    story.append(Spacer(1, 4 * mm))

    langs: list[str] = []
    for img in images:
        try:
            for l_code in json.loads(img.detected_languages_json or "[]"):
                if l_code not in langs:
                    langs.append(l_code)
        except Exception:
            pass

    meta_rows = [
        ["Reference ID", _pdf_safe(inspection.reference_code), "Overall Status", _pdf_safe(inspection.status.upper())],
        ["Product Name", _pdf_safe(inspection.product_name), "Compliance Score", f"{inspection.compliance_score} / 100"],
        ["Brand / Category", _pdf_safe(f"{inspection.brand or '-'} / {inspection.category}"), "Source Type", _pdf_safe(inspection.source_type)],
        ["Inspector", _pdf_safe(inspector.name if inspector else "System"), "Badge ID", _pdf_safe(inspector.badge_id if inspector else "-")],
        ["Detected Scripts", _pdf_safe(", ".join(langs) or "en"), "Timestamp", _pdf_safe(str(inspection.created_at)[:19])],
    ]
    meta_table = Table(meta_rows, colWidths=[34 * mm, 58 * mm, 34 * mm, 52 * mm])
    meta_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F1F5F9")),
                ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#F1F5F9")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(meta_table)
    story.append(Spacer(1, 6 * mm))

    story.append(Paragraph("Rule-by-Rule Validation Summary", styles["Heading2"]))
    rule_rows = [["Rule", "Declaration", "Status", "Severity", "Extracted / Verified", "Notes"]]
    for r in results:
        val = r.verified_value or r.extracted_value or "-"
        rule_rows.append(
            [
                _pdf_para(r.rule_code, styles["Normal"]),
                _pdf_para(r.rule_name, styles["Normal"]),
                _pdf_para(r.status.upper(), styles["Normal"]),
                _pdf_para(r.severity.upper(), styles["Normal"]),
                _pdf_para(val[:80], styles["Normal"]),
                _pdf_para(r.message[:110], styles["Normal"]),
            ]
        )
    rule_table = Table(rule_rows, colWidths=[16 * mm, 36 * mm, 18 * mm, 20 * mm, 42 * mm, 46 * mm], repeatRows=1)
    rule_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("PADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(rule_table)
    story.append(Spacer(1, 6 * mm))

    # Quality & readability table
    non_ev = [img for img in images if img.panel_type != "evidence"]
    if non_ev:
        story.append(Paragraph("Image Quality & Readability Metrics", styles["Heading2"]))
        q_rows = [["Panel", "Resolution", "Blur Variance", "Contrast", "Scripts"]]
        for img in non_ev:
            q_rows.append(
                [
                    _pdf_safe(img.panel_type.upper()),
                    f"{img.image_width}x{img.image_height}",
                    f"{img.blur_score:.1f}",
                    f"{img.contrast_score:.1f}",
                    _pdf_safe(img.detected_languages_json),
                ]
            )
        q_table = Table(q_rows, colWidths=[28 * mm, 34 * mm, 34 * mm, 30 * mm, 52 * mm])
        q_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E293B")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("PADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(q_table)
        story.append(Spacer(1, 5 * mm))

    # Annotated label & evidence thumbnails
    for img in images[:4]:
        path_to_read = img.annotated_path or img.file_path
        try:
            img_bytes = storage.read_bytes(path_to_read)
            story.append(Paragraph(f"Attachment ({_pdf_safe(img.panel_type.upper())})", styles["Heading3"]))
            rl_img = RLImage(BytesIO(img_bytes), width=110 * mm, height=70 * mm, kind="proportional")
            story.append(rl_img)
            story.append(Spacer(1, 4 * mm))
        except Exception:
            continue

    if inspection.inspector_notes:
        story.append(Paragraph("Inspector Remarks", styles["Heading3"]))
        story.append(_pdf_para(inspection.inspector_notes, styles["Normal"]))

    doc.build(story)
    return buf.getvalue()
