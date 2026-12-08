from app.models import RuleConfig, SystemSettings
from app.ocr.types import OCRBox
from app.seed import DEFAULT_RULES


def _default_configs():
    rules = [
        RuleConfig(rule_code=code, rule_name=name, weight_critical=wc, weight_warning=ww, is_enabled=True)
        for code, name, wc, ww in DEFAULT_RULES
    ]
    settings = SystemSettings(
        min_blur_variance=80.0,
        min_contrast_score=25.0,
        min_font_ratio_pct=1.5,
        min_ocr_confidence=0.65,
    )
    return rules, settings


def test_rules_compliant_missing_mrp_expiry_multilingual_thumbnail_and_pdp():
    from app.rules.evaluator import PanelInput, evaluate_inspection

    rules, settings = _default_configs()

    # 1) Fully compliant English label with calibrated 12x15cm PDP (180 cm2 -> min 4mm)
    # pdp_pixel_height=1000, bbox_h=30 -> 30/1000 * 150mm = 4.5mm >= 4.0mm
    compliant_boxes = [
        OCRBox("Mfd by Sunrise Foods Pvt Ltd, Plot 14, Jaipur 302001", (20, 40, 500, 30), 0.95),
        OCRBox("Roasted Masala Peanuts", (20, 90, 300, 25), 0.93),
        OCRBox("Net Wt: 200 g", (20, 140, 220, 30), 0.96),
        OCRBox("MRP Rs. 60.00 (Incl. of all taxes)", (20, 190, 340, 32), 0.95),
        OCRBox("Pkd: 11/2026", (20, 240, 180, 24), 0.92),
        OCRBox("Consumer Care: 1800-11-2233 care@sunrisefoods.in", (20, 280, 460, 24), 0.91),
    ]
    res1 = evaluate_inspection(
        panels=[PanelInput("pdp", 1000, 1000, 1000, 150.0, 45.0, compliant_boxes)],
        listing_fields=None,
        product_name="Roasted Masala Peanuts",
        package_width_cm=12.0,
        package_height_cm=15.0,
        rule_configs=rules,
        settings=settings,
    )
    assert res1.compliance_score == 100
    assert res1.overall_status == "compliant"

    # 2) Missing MRP alone -> score 82, R-04 Critical -> forces non_compliant!
    no_mrp_boxes = [b for b in compliant_boxes if "MRP" not in b.text]
    res2 = evaluate_inspection(
        panels=[PanelInput("pdp", 1000, 1000, 1000, 150.0, 45.0, no_mrp_boxes)],
        listing_fields=None,
        product_name="Roasted Masala Peanuts",
        package_width_cm=12.0,
        package_height_cm=15.0,
        rule_configs=rules,
        settings=settings,
    )
    assert res2.compliance_score == 82
    assert res2.overall_status == "non_compliant"

    # 3) Expiry date ONLY ("Best Before 12/2027") without Mfg/Pkd -> R-05 Critical
    exp_only_boxes = [b for b in compliant_boxes if "Pkd" not in b.text] + [
        OCRBox("Best Before 12/2027", (20, 240, 200, 24), 0.92)
    ]
    res3 = evaluate_inspection(
        panels=[PanelInput("pdp", 1000, 1000, 1000, 150.0, 45.0, exp_only_boxes)],
        listing_fields=None,
        product_name="Roasted Masala Peanuts",
        package_width_cm=None,
        package_height_cm=None,
        rule_configs=rules,
        settings=settings,
    )
    r05 = next(r for r in res3.results if r.rule_code == "R-05")
    assert r05.severity == "critical"
    assert res3.overall_status == "non_compliant"

    # 4) Multilingual Hindi + Arabic + OCR noise (Rs -> ?, O in date)
    multi_boxes = [
        OCRBox("निर्माता: हिमालय फूड्स, दिल्ली 110001", (10, 20, 400, 28), 0.90, "hi"),
        OCRBox("शुद्ध वजन: 500 ग्राम", (10, 60, 250, 28), 0.91, "hi"),
        OCRBox("أقصى سعر التجزئة MRP INR 120 Incl. of all taxes", (10, 100, 450, 28), 0.90, "arabic"),
        OCRBox("Mfg: 10/2026", (10, 140, 180, 24), 0.89, "en"),
        OCRBox("ग्राहक सेवा helpline@himalaya.in", (10, 180, 300, 24), 0.88, "hi"),
    ]
    res4 = evaluate_inspection(
        panels=[PanelInput("pdp", 1000, 1000, 1000, 140.0, 40.0, multi_boxes)],
        listing_fields=None,
        product_name="Masala Mix",
        package_width_cm=None,
        package_height_cm=None,
        rule_configs=rules,
        settings=settings,
    )
    passed_codes = {r.rule_code for r in res4.results if r.status == "pass"}
    assert {"R-01", "R-03", "R-04", "R-05", "R-06"}.issubset(passed_codes)

    # 5) Uncalibrated tiny font ratio (<1.5%) -> R-07 Warning (never Critical), status needs_review
    tiny_boxes = [
        OCRBox("Mfd by Sunrise Foods, Jaipur 302001", (20, 40, 400, 20), 0.90),
        OCRBox("Product: Peanuts", (20, 80, 200, 20), 0.90),
        OCRBox("Net Wt: 200 g", (20, 120, 200, 10), 0.90),  # 10/1000 = 1.0% < 1.5%
        OCRBox("MRP Rs. 60.00 (Incl. of all taxes)", (20, 160, 250, 10), 0.90),
        OCRBox("Pkd: 11/2026", (20, 200, 150, 20), 0.90),
        OCRBox("Consumer Care: 1800-11-2233", (20, 240, 250, 20), 0.90),
    ]
    res5 = evaluate_inspection(
        panels=[PanelInput("pdp", 1000, 1000, 1000, 120.0, 35.0, tiny_boxes)],
        listing_fields=None,
        product_name="Peanuts",
        package_width_cm=None,
        package_height_cm=None,
        rule_configs=rules,
        settings=settings,
    )
    r07_uncal = next(r for r in res5.results if r.rule_code == "R-07")
    assert r07_uncal.severity == "warning"
    assert res5.overall_status == "needs_review"

    # 6) Low-res web thumbnail (<500px) -> R-07 marks N/A - web thumbnail (pass)
    res6 = evaluate_inspection(
        panels=[PanelInput("pdp", 320, 320, 320, 20.0, 15.0, compliant_boxes, is_web_thumbnail=True)],
        listing_fields=None,
        product_name="Peanuts",
        package_width_cm=None,
        package_height_cm=None,
        rule_configs=rules,
        settings=settings,
    )
    r07_thumb = next(r for r in res6.results if r.rule_code == "R-07")
    assert r07_thumb.status == "pass"
    assert "web thumbnail" in r07_thumb.message.lower()

    # 7) Multi-panel PDP check: MRP/Net Qty only on "back" while "pdp" exists -> R-08 Warning
    res7 = evaluate_inspection(
        panels=[
            PanelInput("pdp", 1000, 1000, 1000, 140.0, 40.0, [OCRBox("Tasty Bites Snacks", (20, 20, 300, 40), 0.95)]),
            PanelInput("back", 1000, 1000, 1000, 140.0, 40.0, compliant_boxes),
        ],
        listing_fields=None,
        product_name="Tasty Bites",
        package_width_cm=None,
        package_height_cm=None,
        rule_configs=rules,
        settings=settings,
    )
    r08 = next(r for r in res7.results if r.rule_code == "R-08")
    assert r08.severity == "warning"
