from io import BytesIO
import json
from typing import Any

from docx import Document
from docx.shared import Inches

from app.models import DeclarationResult, Inspection, InspectionImage, User
from app.storage import StorageBackend


def _fill_table(doc: Document, headers: list[str], rows: list[list[str]]) -> None:
    tbl = doc.add_table(rows=1, cols=len(headers))
    tbl.style = "Table Grid"
    for idx, h in enumerate(headers):
        tbl.rows[0].cells[idx].text = h
    for row_vals in rows:
        cells = tbl.add_row().cells
        for idx, val in enumerate(row_vals):
            cells[idx].text = str(val if val is not None else "-")


def generate_docx_report(
    inspection: Inspection,
    images: list[InspectionImage],
    results: list[DeclarationResult],
    inspector: User | None,
    storage: StorageBackend,
    assessment: dict[str, Any] | None = None,
) -> bytes:
    """Generate a Tabular & Paragraphic editable Word (.docx) FSSAI + LMPC compliance report."""
    doc = Document()
    doc.add_heading("MetrologyGuard — Indian FSSAI & Legal Metrology Compliance Report", level=1)
    doc.add_paragraph(
        "Generated under FSSAI (Labelling and Display) Regulations 2020, FSSAI (Advertising and Claims) Regulations 2018, "
        "FSSAI (Packaging) Regulations 2018, FSSAI (Food Products Standards & Food Additives) Regulations 2011, and Legal Metrology (Packaged Commodities) Rules 2011."
    )

    langs: list[str] = []
    for img in images:
        try:
            for l_code in json.loads(img.detected_languages_json or "[]"):
                if l_code not in langs:
                    langs.append(l_code)
        except Exception:
            pass

    _fill_table(
        doc,
        ["Inspection Attribute", "Value"],
        [
            ["Reference Code", f"{inspection.reference_code} | Status: {inspection.status.upper()} ({inspection.compliance_score}/100)"],
            ["Product / Brand / Category", f"{inspection.product_name} / {inspection.brand or '-'} / {inspection.category}"],
            ["Source Type / URL", f"{inspection.source_type} | {inspection.source_url or 'Local package images'}"],
            ["Inspecting Officer", f"{inspector.name if inspector else 'System'} ({inspector.badge_id if inspector else '-'})"],
            ["Detected Languages / Timestamp", f"{', '.join(langs) or 'en'} | {str(inspection.created_at)[:19]}"],
        ],
    )

    if assessment:
        narratives = assessment.get("narratives", {})
        if narratives.get("executive_summary"):
            doc.add_heading("1. Executive Summary", level=2)
            doc.add_paragraph(narratives["executive_summary"])

        profile = assessment.get("profile", [])
        if profile:
            doc.add_heading("2. 20-Field Structured Product Profile", level=2)
            _fill_table(
                doc,
                ["#", "Field", "Extracted / Verified Value", "Status & Source"],
                [
                    [
                        str(f.get("index", "-")),
                        str(f.get("label", "-")),
                        str(f.get("value") or "-"),
                        f"{str(f.get('status', '-')).upper()} ({f.get('source_panel', '-')})",
                    ]
                    for f in profile
                ],
            )

        ing = assessment.get("ingredients", {})
        doc.add_heading("3. Ingredient, Additive & Allergen Verification", level=2)
        if narratives.get("ingredient_narrative"):
            doc.add_paragraph(narratives["ingredient_narrative"])
        if ing.get("items"):
            _fill_table(
                doc,
                ["Rank", "Ingredient", "Declared %", "Order Check"],
                [
                    [
                        str(it["rank"]),
                        str(it["name"]),
                        f"{it['percentage']}%" if it.get("percentage") is not None else "-",
                        str(ing.get("ordering_status", "-")).upper(),
                    ]
                    for it in ing["items"]
                ],
            )
        adds = [c for c in ing.get("colours_detected", []) if c.get("status") == "prohibited"] + ing.get("additives_detected", [])
        if adds:
            doc.add_heading("Detected Additives, Colours, Sweeteners & Preservatives", level=3)
            _fill_table(
                doc,
                ["INS Code", "Substance", "Functional Class", "Regulatory Status / Warning"],
                [
                    [
                        str(ad.get("ins", "-")),
                        str(ad.get("name", "-")),
                        str(ad.get("type", "-")),
                        str(ad.get("details") or ad.get("status", "-")),
                    ]
                    for ad in adds
                ],
            )
        doc.add_paragraph(
            f"Allergen Verification — Inferred from Ingredients: {', '.join(ing.get('inferred_allergens', [])) or 'None'} | "
            f"Explicit Allergen Declaration: {ing.get('explicit_allergen_declaration') or 'None'} | "
            f"Missing Declarations: {', '.join(ing.get('missing_allergen_declarations', [])) or 'None'}"
        )

        nut = assessment.get("nutrition", {})
        doc.add_heading("4. Nutritional Facts & Schedule I Claim Verification", level=2)
        if narratives.get("nutrition_narrative"):
            doc.add_paragraph(narratives["nutrition_narrative"])
        metrics = nut.get("metrics", {})
        if metrics:
            n_rows = [
                [
                    m["label"],
                    f"{m['per_100']} {m['unit']}" if m.get("per_100") is not None else "-",
                    f"{m['per_serve']} {m['unit']}" if m.get("per_serve") is not None else "-",
                    "Derived from serve" if m.get("derived_from_serve") else "Declared",
                ]
                for m in metrics.values()
            ]
            n_rows.append(["Serving Size", nut.get("serving_size") or "-", "-", "Declared"])
            n_rows.append(["Servings Per Package", str(nut.get("servings_per_package") or "-"), "-", "Declared"])
            _fill_table(doc, ["Nutrient", "Per 100 g/ml", "Per Serve", "Basis"], n_rows)

        claims = nut.get("claims_verified", [])
        if claims:
            doc.add_heading("Nutrition & Health Claim Substantiation (FSSAI Claims 2018)", level=3)
            _fill_table(
                doc,
                ["Claim", "Threshold", "Measured", "Outcome", "Detail"],
                [[c["claim"], c["threshold"], c["measured"], c["status"].upper(), c["detail"]] for c in claims],
            )

        reg_matrix = assessment.get("regulatory_matrix", [])
        doc.add_heading("5. Government Regulatory Verification Matrix", level=2)
        if narratives.get("regulatory_narrative"):
            doc.add_paragraph(narratives["regulatory_narrative"])
        if reg_matrix:
            _fill_table(
                doc,
                ["Rule ID", "Regulation", "Clause / Schedule", "Effective Date", "Legal Status", "Outcome & Findings"],
                [
                    [
                        item["rule_id"],
                        item["regulation_name"],
                        item["clause_or_schedule"],
                        item["effective_date"],
                        item["legal_status"],
                        f"[{item['evaluation_status'].upper()}] {item['finding_summary']}",
                    ]
                    for item in reg_matrix
                ],
            )

    doc.add_heading("Declaration Checklist & Findings (R-01 to R-12)", level=2)
    _fill_table(
        doc,
        ["Rule", "Declaration", "Status", "Severity", "Extracted / Verified", "Remarks"],
        [
            [r.rule_code, r.rule_name, r.status.upper(), r.severity.upper(), r.verified_value or r.extracted_value or "-", r.message]
            for r in results
        ],
    )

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
