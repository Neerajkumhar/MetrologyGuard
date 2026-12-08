from app.models import RuleConfig, SystemSettings
from app.ocr.types import OCRBox
from app.rules.evaluator import PanelInput, evaluate_inspection


def _food_panel(text: str, panel_type: str = "back") -> PanelInput:
    return PanelInput(
        panel_type=panel_type,
        image_width=1000,
        image_height=1200,
        pdp_pixel_height=1000,
        blur_score=140.0,
        contrast_score=55.0,
        ocr_boxes=[OCRBox(text=text, bbox=(50, 50, 800, 1100), confidence=0.92, script="en")],
        is_web_thumbnail=False,
        image_id=0,
    )


def test_full_food_inspection_evaluates_12_rules_and_keeps_draft_rules_zero_penalty():
    label = (
        "NutriCrunch Classic Oats Biscuits. Vanilla Flavour. "
        "Net Wt: 200 g. MRP Rs. 80.00 (incl. of all taxes). Unit Sale Price: Rs. 0.40 per g. "
        "Mfd: 10/2026 | Best Before: 09/2027 | Batch No: B2491X. "
        "FSSAI Lic. No. 10014022002711. Country of Origin: India. "
        "Ingredients: Rolled Oats (55%), Whole Wheat Flour (30%), Vegetable Oil (12%), Iodized Salt (3%). "
        "Allergen Advice: Contains Oats and Wheat (Gluten). "
        "Nutrition Facts per 100g: Energy 445 kcal, Protein 11.2 g, Carbohydrates 62.0 g, "
        "Total Sugars 4.0 g, Added Sugars 0.0 g, Dietary Fibre 9.0 g, Total Fat 16.0 g, Saturated Fat 6.5 g, Trans Fat 0.0 g, Sodium 320 mg. "
        "Serving Size: 25g, Servings Per Package: 8. "
        "Manufactured by NutriCrunch Foods Pvt Ltd, Plot 12, Industrial Estate, Jaipur 302013. "
        "Consumer Care: care@nutricrunch.in, 1800-112-3456. Store in a cool, dry place. Vegetarian."
    )
    summary = evaluate_inspection(
        panels=[_food_panel(label, "pdp"), _food_panel(label, "back")],
        listing_fields=None,
        product_name="NutriCrunch Classic Oats Biscuits",
        package_width_cm=15.0,
        package_height_cm=20.0,
        rule_configs=[],
        settings=SystemSettings(),
        source_type="image",
        brand="NutriCrunch",
        category="Packaged Food (General)",
    )
    assert summary.assessment is not None
    assert summary.assessment["regulatory_scope"] == "food_and_lmpc"
    codes = [r.rule_code for r in summary.results]
    assert "R-09" in codes and "R-12" in codes
    # 20 fields extracted
    profile_map = {f["field_key"]: f for f in summary.assessment["profile"]}
    assert len(profile_map) == 20
    assert "10014022002711" in (profile_map["fssai_logo_and_license"]["value"] or "")
    assert "B2491X" in (profile_map["batch_lot_number"]["value"] or "")
    # Draft rules exist in matrix as upcoming_draft / informational_only and do NOT lower score
    drafts = [m for m in summary.assessment["regulatory_matrix"] if m["legal_status"] == "upcoming_draft"]
    assert len(drafts) >= 2
    assert all(d["evaluation_status"] == "informational_only" for d in drafts)
    assert summary.compliance_score == 100
    assert summary.overall_status == "compliant"


def test_non_food_electronics_auto_scopes_lmpc_only_with_8_rules():
    listing = {
        "title": "Boat Rockerz 255 Pro+ Bluetooth Neckband 60H Playback USB-C Fast Charging",
        "brand": "boAt",
        "manufacturer": "Imagine Marketing Ltd, Mumbai 400093",
        "mrp": "MRP Rs. 1,299.00 inclusive of all taxes",
        "net_quantity": "1 Unit",
        "consumer_care": "info@imaginemarketingindia.com 1800-103-6464",
        "country_of_origin": "India",
    }
    summary = evaluate_inspection(
        panels=[],
        listing_fields=listing,
        product_name="boAt Rockerz 255 Bluetooth Neckband",
        package_width_cm=None,
        package_height_cm=None,
        rule_configs=[],
        settings=SystemSettings(),
        source_type="url",
        brand="boAt",
        category="FMCG / Packaged Food",  # Default left unchanged by user!
    )
    assert summary.assessment is not None
    assert summary.assessment["regulatory_scope"] == "lmpc_only"
    assert summary.assessment["food_sub_category"] == "non_food_commodity"
    assert [r.rule_code for r in summary.results] == [f"R-0{i}" for i in range(1, 9)]
    # All FSSAI entries marked exempt
    fssai_rows = [m for m in summary.assessment["regulatory_matrix"] if m["regulation_name"].startswith("FSSAI")]
    assert all(row["evaluation_status"] == "exempt" for row in fssai_rows)


def test_url_scan_downgrades_missing_back_panel_to_warning_but_fails_positive_violations():
    # URL listing with NO back-panel nutrition/ingredients: should NOT emit critical fail for missing panels
    listing_missing = {
        "title": "Delicious Masala Namkeen",
        "manufacturer": "SpiceCo India, Delhi 110001",
        "mrp": "Rs. 50 incl. of all taxes",
        "net_quantity": "200 g",
        "consumer_care": "care@spiceco.in",
    }
    s_miss = evaluate_inspection(
        panels=[],
        listing_fields=listing_missing,
        product_name="Delicious Masala Namkeen",
        package_width_cm=None,
        package_height_cm=None,
        rule_configs=[],
        settings=SystemSettings(),
        source_type="url",
        category="Packaged Food (General)",
    )
    r9_to_12 = [r for r in s_miss.results if r.rule_code in {"R-09", "R-10", "R-11", "R-12"}]
    assert all(r.severity != "critical" for r in r9_to_12)

    # URL listing WITH positive prohibited dye Metanil Yellow -> MUST be critical!
    listing_bad = {**listing_missing, "ingredients": "Ingredients: Chickpea Flour, Salt, Metanil Yellow."}
    s_bad = evaluate_inspection(
        panels=[],
        listing_fields=listing_bad,
        product_name="Delicious Masala Namkeen",
        package_width_cm=None,
        package_height_cm=None,
        rule_configs=[],
        settings=SystemSettings(),
        source_type="url",
        category="Packaged Food (General)",
    )
    r09 = next(r for r in s_bad.results if r.rule_code == "R-09")
    assert r09.severity == "critical"


def test_r05_mfg_date_missing_does_not_double_penalize_r12():
    # Has Batch, Expiry & FSSAI license, ONLY missing Mfg date (realistic separate OCR line boxes)
    lines = [
        "Crunchy Snacks",
        "Net Wt: 100 g",
        "MRP Rs. 40 incl. of all taxes",
        "Best Before 12/2027",
        "Batch No: L9982",
        "FSSAI Lic. No. 11223344556677",
        "Ingredients: Corn Grits (80%), Vegetable Oil (18%), Salt (2%)",
        "Allergen: None",
        "Nutrition Facts per 100g: Energy 480 kcal, Protein 7 g, Carbohydrate 65 g, Total Sugars 1 g, Added Sugars 0 g, Total Fat 20 g, Saturated Fat 8 g, Trans Fat 0 g, Sodium 400 mg",
        "Mfd by Crunchy Co, Mumbai 400001",
        "care@crunchy.in",
        "100% Vegetarian",
    ]
    panel = PanelInput(
        panel_type="back",
        image_width=1000,
        image_height=1200,
        pdp_pixel_height=1000,
        blur_score=140.0,
        contrast_score=55.0,
        ocr_boxes=[OCRBox(text=ln, bbox=(50, 40 + i * 50, 700, 30), confidence=0.92, script="en") for i, ln in enumerate(lines)],
        is_web_thumbnail=False,
        image_id=0,
    )
    summary = evaluate_inspection(
        panels=[panel],
        listing_fields=None,
        product_name="Crunchy Snacks",
        package_width_cm=12.0,
        package_height_cm=18.0,
        rule_configs=[],
        settings=SystemSettings(),
        source_type="image",
        category="Packaged Food (General)",
    )
    r05 = next(r for r in summary.results if r.rule_code == "R-05")
    r12 = next(r for r in summary.results if r.rule_code == "R-12")
    assert r05.severity == "critical"
    assert r12.status == "pass"
