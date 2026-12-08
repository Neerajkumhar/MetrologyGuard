from io import BytesIO
import json
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image as RLImage, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.models import DeclarationResult, Inspection, InspectionImage, User
from app.storage import StorageBackend


def _pdf_safe(text: str | None) -> str:
    if not text:
        return "-"
    normalized = str(text).replace("\u20b9", "Rs. ").replace("₹", "Rs. ")
    return normalized.encode("latin-1", errors="replace").decode("latin-1")


def _pdf_para(text: str | None, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(_pdf_safe(text)), style)


def _styled_table(rows: list[list[Any]], col_widths: list[float], header_bg: str = "#0F172A") -> Table:
    tbl = Table(rows, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(header_bg)),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                ("FONTSIZE", (0, 0), (-1, -1), 7.8),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("PADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return tbl


def generate_pdf_report(
    inspection: Inspection,
    images: list[InspectionImage],
    results: list[DeclarationResult],
    inspector: User | None,
    storage: StorageBackend,
    assessment: dict[str, Any] | None = None,
) -> bytes:
    """Generate a formal Tabular & Paragraphic FSSAI + Legal Metrology compliance report in PDF format."""
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=14 * mm, bottomMargin=14 * mm)
    base_styles = getSampleStyleSheet()
    cell_style = ParagraphStyle("Cell", parent=base_styles["Normal"], fontSize=7.6, leading=9.8)
    hdr_style = ParagraphStyle("HdrCell", parent=base_styles["Normal"], fontSize=7.8, leading=9.8, textColor=colors.white)
    body_style = ParagraphStyle("BodyNarrative", parent=base_styles["Normal"], fontSize=9.0, leading=13.0, spaceAfter=4)

    story: list[Any] = []
    story.append(Paragraph("MetrologyGuard — Indian FSSAI & Legal Metrology Compliance Report", base_styles["Title"]))
    story.append(Spacer(1, 3 * mm))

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
    meta_table = Table(meta_rows, colWidths=[32 * mm, 60 * mm, 32 * mm, 58 * mm])
    meta_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F1F5F9")),
                ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#F1F5F9")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("FONTSIZE", (0, 0), (-1, -1), 8.2),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("PADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(meta_table)
    story.append(Spacer(1, 5 * mm))

    if assessment:
        narratives = assessment.get("narratives", {})
        if narratives.get("executive_summary"):
            story.append(Paragraph("1. Executive Summary", base_styles["Heading2"]))
            story.append(_pdf_para(narratives["executive_summary"], body_style))
            story.append(Spacer(1, 3 * mm))

        # Section 2: 20-Field Structured Product Profile
        profile = assessment.get("profile", [])
        if profile:
            story.append(Paragraph("2. 20-Field Structured Product Profile", base_styles["Heading2"]))
            p_rows: list[list[Any]] = [
                [_pdf_para("#", hdr_style), _pdf_para("Attribute", hdr_style), _pdf_para("Extracted / Verified Value", hdr_style), _pdf_para("Status & Source", hdr_style)]
            ]
            for fld in profile:
                p_rows.append(
                    [
                        _pdf_para(str(fld.get("index", "-")), cell_style),
                        _pdf_para(fld.get("label"), cell_style),
                        _pdf_para((fld.get("value") or "-")[:220], cell_style),
                        _pdf_para(f"{str(fld.get('status', '-')).upper()} ({fld.get('source_panel', '-')})", cell_style),
                    ]
                )
            story.append(_styled_table(p_rows, [9 * mm, 46 * mm, 92 * mm, 35 * mm]))
            story.append(Spacer(1, 5 * mm))

        # Section 3: Ingredient, Additive & Allergen Verification
        ing = assessment.get("ingredients", {})
        story.append(Paragraph("3. Ingredient, Additive & Allergen Verification", base_styles["Heading2"]))
        if narratives.get("ingredient_narrative"):
            story.append(_pdf_para(narratives["ingredient_narrative"], body_style))
        if ing.get("items"):
            i_rows = [[_pdf_para("Rank", hdr_style), _pdf_para("Ingredient", hdr_style), _pdf_para("Declared %", hdr_style), _pdf_para("Order / Status", hdr_style)]]
            for it in ing["items"][:30]:
                pct_txt = f"{it['percentage']}%" if it.get("percentage") is not None else "-"
                i_rows.append([_pdf_para(str(it["rank"]), cell_style), _pdf_para(it["name"], cell_style), _pdf_para(pct_txt, cell_style), _pdf_para(ing.get("ordering_status", "-").upper(), cell_style)])
            story.append(_styled_table(i_rows, [14 * mm, 92 * mm, 28 * mm, 48 * mm], "#1E293B"))
            story.append(Spacer(1, 3 * mm))

        adds = ing.get("additives_detected", [])
        cols = [c for c in ing.get("colours_detected", []) if c.get("status") == "prohibited"]
        all_add_rows = cols + adds
        if all_add_rows:
            a_rows = [[_pdf_para("INS", hdr_style), _pdf_para("Additive / Colour / Sweetener", hdr_style), _pdf_para("Functional Class", hdr_style), _pdf_para("Regulatory Status", hdr_style)]]
            for ad in all_add_rows[:25]:
                a_rows.append([_pdf_para(ad.get("ins", "-"), cell_style), _pdf_para(ad.get("name"), cell_style), _pdf_para(ad.get("type", "-"), cell_style), _pdf_para(ad.get("details") or ad.get("status", "-"), cell_style)])
            story.append(_styled_table(a_rows, [20 * mm, 52 * mm, 42 * mm, 68 * mm], "#334155"))
            story.append(Spacer(1, 3 * mm))

        if ing.get("inferred_allergens") or ing.get("explicit_allergen_declaration"):
            story.append(
                _pdf_para(
                    f"Allergen Audit — Detected in Ingredients: {', '.join(ing.get('inferred_allergens', [])) or 'None'} | "
                    f"Explicit Notice: {ing.get('explicit_allergen_declaration') or 'None'} | "
                    f"Missing Declarations: {', '.join(ing.get('missing_allergen_declarations', [])) or 'None'}",
                    body_style,
                )
            )
        story.append(Spacer(1, 4 * mm))

        # Section 4: Nutritional Facts & Schedule I Claim Verification
        nut = assessment.get("nutrition", {})
        story.append(Paragraph("4. Nutritional Facts & Schedule I Claim Verification", base_styles["Heading2"]))
        if narratives.get("nutrition_narrative"):
            story.append(_pdf_para(narratives["nutrition_narrative"], body_style))
        metrics = nut.get("metrics", {})
        if metrics:
            n_rows = [[_pdf_para("Nutrient Parameter", hdr_style), _pdf_para("Per 100 g/ml", hdr_style), _pdf_para("Per Serve", hdr_style), _pdf_para("Notes", hdr_style)]]
            for m in metrics.values():
                p100 = f"{m['per_100']} {m['unit']}" if m.get("per_100") is not None else "-"
                psrv = f"{m['per_serve']} {m['unit']}" if m.get("per_serve") is not None else "-"
                note = "Derived from serve" if m.get("derived_from_serve") else "Declared"
                n_rows.append([_pdf_para(m["label"], cell_style), _pdf_para(p100, cell_style), _pdf_para(psrv, cell_style), _pdf_para(note, cell_style)])
            n_rows.append([_pdf_para("Serving Size", cell_style), _pdf_para(nut.get("serving_size") or "-", cell_style), _pdf_para("-", cell_style), _pdf_para("Declared portion", cell_style)])
            n_rows.append([_pdf_para("Servings Per Package", cell_style), _pdf_para(str(nut.get("servings_per_package") or "-"), cell_style), _pdf_para("-", cell_style), _pdf_para("Pack servings", cell_style)])
            story.append(_styled_table(n_rows, [62 * mm, 40 * mm, 40 * mm, 40 * mm], "#1E293B"))
            story.append(Spacer(1, 3 * mm))

        claims = nut.get("claims_verified", [])
        if claims:
            c_rows = [[_pdf_para("Claim Detected", hdr_style), _pdf_para("Statutory Threshold", hdr_style), _pdf_para("Measured", hdr_style), _pdf_para("Outcome", hdr_style)]]
            for c in claims:
                c_rows.append([_pdf_para(c["claim"], cell_style), _pdf_para(c["threshold"], cell_style), _pdf_para(c["measured"], cell_style), _pdf_para(c["status"].upper(), cell_style)])
            story.append(_styled_table(c_rows, [42 * mm, 58 * mm, 52 * mm, 30 * mm], "#0F172A"))
        story.append(Spacer(1, 5 * mm))

        # Section 5: Government Regulatory Matrix
        reg_matrix = assessment.get("regulatory_matrix", [])
        story.append(Paragraph("5. Government Regulatory Verification Matrix", base_styles["Heading2"]))
        if narratives.get("regulatory_narrative"):
            story.append(_pdf_para(narratives["regulatory_narrative"], body_style))
        if reg_matrix:
            m_rows = [[_pdf_para("Regulation & Clause", hdr_style), _pdf_para("Effective", hdr_style), _pdf_para("Legal Status", hdr_style), _pdf_para("Outcome & Findings", hdr_style)]]
            for item in reg_matrix:
                m_rows.append(
                    [
                        _pdf_para(f"{item['regulation_name']} — {item['clause_or_schedule']}", cell_style),
                        _pdf_para(item["effective_date"], cell_style),
                        _pdf_para(item["legal_status"], cell_style),
                        _pdf_para(f"[{item['evaluation_status'].upper()}] {item['finding_summary']}", cell_style),
                    ]
                )
            story.append(_styled_table(m_rows, [62 * mm, 24 * mm, 26 * mm, 70 * mm], "#0F172A"))
            story.append(Spacer(1, 5 * mm))

    story.append(Paragraph("Rule-by-Rule Validation Summary (R-01 to R-12)", base_styles["Heading2"]))
    rule_rows: list[list[Any]] = [
        [_pdf_para("Rule", hdr_style), _pdf_para("Declaration", hdr_style), _pdf_para("Status", hdr_style), _pdf_para("Severity", hdr_style), _pdf_para("Extracted / Verified", hdr_style), _pdf_para("Notes", hdr_style)]
    ]
    for r in results:
        val = r.verified_value or r.extracted_value or "-"
        rule_rows.append(
            [
                _pdf_para(r.rule_code, cell_style),
                _pdf_para(r.rule_name, cell_style),
                _pdf_para(r.status.upper(), cell_style),
                _pdf_para(r.severity.upper(), cell_style),
                _pdf_para(val[:90], cell_style),
                _pdf_para(r.message[:120], cell_style),
            ]
        )
    story.append(_styled_table(rule_rows, [14 * mm, 38 * mm, 18 * mm, 20 * mm, 44 * mm, 48 * mm]))
    story.append(Spacer(1, 5 * mm))

    non_ev = [img for img in images if img.panel_type != "evidence"]
    if non_ev:
        story.append(Paragraph("Image Quality & Readability Metrics", base_styles["Heading2"]))
        q_rows = [["Panel", "Resolution", "Blur Variance", "Contrast", "Scripts"]]
        for img in non_ev:
            q_rows.append([_pdf_safe(img.panel_type.upper()), f"{img.image_width}x{img.image_height}", f"{img.blur_score:.1f}", f"{img.contrast_score:.1f}", _pdf_safe(img.detected_languages_json)])
        story.append(_styled_table(q_rows, [28 * mm, 34 * mm, 34 * mm, 30 * mm, 56 * mm], "#1E293B"))
        story.append(Spacer(1, 4 * mm))

    for img in images[:4]:
        path_to_read = img.annotated_path or img.file_path
        try:
            img_bytes = storage.read_bytes(path_to_read)
            story.append(Paragraph(f"Attachment ({_pdf_safe(img.panel_type.upper())})", base_styles["Heading3"]))
            story.append(RLImage(BytesIO(img_bytes), width=110 * mm, height=70 * mm, kind="proportional"))
            story.append(Spacer(1, 3 * mm))
        except Exception:
            continue

    if inspection.inspector_notes:
        story.append(Paragraph("Inspector Remarks", base_styles["Heading3"]))
        story.append(_pdf_para(inspection.inspector_notes, body_style))

    doc.build(story)
    return buf.getvalue()
