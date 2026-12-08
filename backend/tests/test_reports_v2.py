from io import BytesIO
import zipfile
from docx import Document

from app.models import DeclarationResult, Inspection, SystemSettings, User
from app.ocr.types import OCRBox
from app.rules.evaluator import PanelInput, evaluate_inspection


def test_pdf_and_docx_v2_contain_tabular_and_paragraphic_sections(tmp_path):
    from app.exports.docx_report import generate_docx_report
    from app.exports.pdf_report import generate_pdf_report
    from app.storage import LocalStorageBackend

    label = (
        "ProFuel Whey Isolate. High Protein. No Added Sugar. "
        "Net Wt: 500 g. MRP Rs. 1,499.00 incl. of all taxes. Unit Sale Price Rs. 3.00 per g. "
        "Mfd: 10/2026. Batch No: PF901. Best Before 04/2028. FSSAI Lic. No. 10012011000999. "
        "Ingredients: Whey Protein Isolate (92%), Cocoa Powder (5%), Flavour, Emulsifier (INS 322 Soy Lecithin), Sweetener (INS 955 Sucralose). "
        "CONTAINS SUCRALOSE. Allergen Advice: Contains Milk & Soy. NOT FOR MEDICINAL USE. STORE OUT OF REACH OF CHILDREN. Recommended daily usage: 1 scoop (30g). 35% RDA Vitamins. "
        "Nutrition Facts per 100g: Energy 375 kcal, Protein 82.0 g, Carbohydrates 5.0 g, Total Sugars 1.0 g, Added Sugars 0.0 g, Dietary Fibre 2.0 g, Total Fat 2.5 g, Saturated Fat 1.2 g, Trans Fat 0.0 g, Sodium 180 mg. "
        "Serving Size: 30 g, Servings Per Package: 16. Mfd by ProFuel India Pvt Ltd, Pune 411001. care@profuel.in. 100% Vegetarian."
    )
    summary = evaluate_inspection(
        panels=[
            PanelInput(
                panel_type="back",
                image_width=1000,
                image_height=1200,
                pdp_pixel_height=1000,
                blur_score=140.0,
                contrast_score=50.0,
                ocr_boxes=[OCRBox(label, (40, 40, 800, 1000), 0.94, "en")],
            )
        ],
        listing_fields=None,
        product_name="ProFuel Whey Isolate",
        package_width_cm=15.0,
        package_height_cm=22.0,
        rule_configs=[],
        settings=SystemSettings(),
        source_type="image",
        brand="ProFuel",
        category="Health Supplement / Nutraceutical",
    )

    insp = Inspection(
        id=1,
        reference_code="CL-TEST-001",
        inspector_id=1,
        source_type="image",
        product_name="ProFuel Whey Isolate",
        brand="ProFuel",
        category="Health Supplement / Nutraceutical",
        compliance_score=summary.compliance_score,
        status=summary.overall_status,
    )
    results = [
        DeclarationResult(
            inspection_id=1,
            rule_code=r.rule_code,
            rule_name=r.rule_name,
            status=r.status,
            severity=r.severity,
            extracted_value=r.extracted_value,
            message=r.message,
        )
        for r in summary.results
    ]
    user = User(id=1, name="Ananya Sharma", email="a@local", password_hash="x", badge_id="LMO-14")
    storage = LocalStorageBackend(tmp_path)

    pdf_bytes = generate_pdf_report(insp, [], results, user, storage, assessment=summary.assessment)
    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 3000

    docx_bytes = generate_docx_report(insp, [], results, user, storage, assessment=summary.assessment)
    assert zipfile.is_zipfile(BytesIO(docx_bytes))
    doc = Document(BytesIO(docx_bytes))
    all_text = "\n".join(p.text for p in doc.paragraphs)
    for tbl in doc.tables:
        for row in tbl.rows:
            all_text += "\n" + " | ".join(c.text for c in row.cells)

    assert "20-Field Structured Product Profile" in all_text
    assert "Ingredient, Additive & Allergen Verification" in all_text
    assert "Nutritional Facts & Schedule I Claim Verification" in all_text
    assert "Government Regulatory Verification Matrix" in all_text
    assert "Whey Protein Isolate" in all_text
    assert "10012011000999" in all_text
    assert "upcoming_draft" in all_text or "Pending Final Notification" in all_text
    assert len(doc.tables) >= 6


def test_api_persists_returns_and_recomputes_assessment_on_verify(temp_db):
    import cv2
    import numpy as np
    from fastapi.testclient import TestClient

    from app.main import create_app
    from app.ocr.engine import set_ocr_manager
    from app.ocr.types import OCRBox, OCRResult

    class FoodMockOCR:
        def extract(self, image_bgr, language_override=None):
            return OCRResult(
                boxes=[
                    OCRBox("Mfd by Acme Foods Ltd, Pune 411001", (20, 40, 400, 28), 0.94, "en"),
                    OCRBox("Acme Oat Cookies", (20, 80, 250, 26), 0.92, "en"),
                    OCRBox("Net Wt: 100 g", (20, 120, 200, 26), 0.95, "en"),
                    OCRBox("MRP Rs. 50.00 (Incl. of all taxes)", (20, 160, 340, 28), 0.93, "en"),
                    OCRBox("Mfd: 10/2026 | Best Before: 09/2027 | Batch No: OC102", (20, 200, 360, 24), 0.92, "en"),
                    OCRBox("Consumer Care: 1800-11-9000", (20, 240, 260, 24), 0.90, "en"),
                    OCRBox("FSSAI Lic. No. 10014022002711 | 100% Vegetarian", (20, 280, 360, 24), 0.93, "en"),
                    OCRBox("Ingredients: Rolled Oats (60%), Sugar (25%), Butter (15%). Allergen Advice: Contains Oats, Milk.", (20, 320, 500, 24), 0.92, "en"),
                    OCRBox("Nutrition per 100g: Energy 450 kcal, Protein 10g, Carbohydrates 64g, Total Sugars 24g, Added Sugars 24g, Total Fat 17g, Saturated Fat 9g, Trans Fat 0g, Sodium 220mg.", (20, 360, 520, 24), 0.92, "en"),
                ],
                detected_languages=["en"],
                avg_confidence=0.925,
                full_text="Ingredients: Rolled Oats (60%), Sugar (25%), Butter (15%).",
            )

    img = np.full((300, 400, 3), 240, dtype=np.uint8)
    ok, buf = cv2.imencode(".png", img)
    assert ok

    set_ocr_manager(FoodMockOCR())
    app = create_app()
    client = TestClient(app)
    token = client.post("/api/auth/login", json={"email": "inspector@complilens.local", "password": "inspector123"}).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    created = client.post(
        "/api/inspections/scan-images",
        files=[("files", ("pack.png", buf.tobytes(), "image/png"))],
        data={"panel_types": "back", "product_name": "Acme Oat Cookies", "brand": "Acme", "category": "Packaged Food (General)"},
        headers=headers,
    )
    assert created.status_code == 201
    detail = created.json()
    assert detail["assessment"] is not None
    assert detail["assessment"]["regulatory_scope"] == "food_and_lmpc"
    assert len(detail["assessment"]["profile"]) == 20
    assert detail["assessment"]["ingredients"]["percentage_sum"] == 100.0

    # Verify DOCX export streams clean v2 Word document
    docx_res = client.get(f"/api/inspections/{detail['id']}/export?format=docx", headers=headers)
    assert docx_res.status_code == 200
    assert zipfile.is_zipfile(BytesIO(docx_res.content))

    # Re-classify to Electronics & Appliances via /verify -> assessment scope recomputes to lmpc_only
    updated = client.patch(
        f"/api/inspections/{detail['id']}/verify",
        json={"category": "Electronics & Appliances"},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["assessment"]["regulatory_scope"] == "lmpc_only"

