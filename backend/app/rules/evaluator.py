from dataclasses import dataclass
from typing import Any, Optional
from app.models import RuleConfig, SystemSettings
from app.ocr.types import OCRBox
from app.vision.symbols import detect_dietary_symbol
from app.rules.food_kb import classify_scope_and_subcategory
from app.rules.ingredients import analyze_ingredients
from app.rules.keywords import (
    ADDRESS_HINT_RE,
    CONSUMER_CARE_KW_RE,
    DATE_VALUE_RE,
    EXPIRY_ONLY_KW_RE,
    MANUFACTURER_KEYWORDS,
    MFG_DATE_KW_RE,
    MRP_KEYWORD_RE,
    NET_QTY_RE,
    NON_STANDARD_UNIT_RE,
    PHONE_OR_EMAIL_RE,
    PIN_CODE_RE,
    PRICE_AMOUNT_RE,
    TAX_INCLUSIVE_RE,
    normalize_ocr_text,
    parse_price_float,
    schedule_ii_min_font_mm,
)
from app.rules.nutrition import analyze_nutrition_and_claims
from app.rules.profile_extractor import extract_product_profile
from app.rules.regulatory_matrix import build_report_narratives, evaluate_regulatory_matrix
from app.rules.scoring import compute_score_and_status


@dataclass
class PanelInput:
    """Preprocessed image + OCR output for one package face or listing image."""

    panel_type: str  # pdp | back | side | screenshot | evidence
    image_width: int
    image_height: int
    pdp_pixel_height: int
    blur_score: float
    contrast_score: float
    ocr_boxes: list[OCRBox]
    is_web_thumbnail: bool = False
    image_id: Optional[int] = None


@dataclass
class RuleEvaluation:
    rule_code: str
    rule_name: str
    status: str  # pass | warning | fail
    severity: str  # pass | warning | critical
    extracted_value: Optional[str]
    source_panel: Optional[str]
    source_image_id: Optional[int]
    bbox: Optional[tuple[int, int, int, int]]
    estimated_font_mm: Optional[float]
    relative_font_pct: Optional[float]
    message: str


@dataclass
class EvaluationSummary:
    results: list[RuleEvaluation]
    compliance_score: int
    overall_status: str
    avg_ocr_confidence: float
    assessment: Optional[dict[str, Any]] = None


def _flatten_entries(
    panels: list[PanelInput],
    listing_fields: dict[str, str] | None,
) -> list[tuple[str, str, Optional[OCRBox], PanelInput | None]]:
    """Return normalized text lines with source panel and optional OCRBox."""
    entries: list[tuple[str, str, Optional[OCRBox], PanelInput | None]] = []
    for panel in panels:
        for box in panel.ocr_boxes:
            entries.append((normalize_ocr_text(box.text), panel.panel_type, box, panel))
    if listing_fields:
        for key, val in listing_fields.items():
            if val:
                entries.append((normalize_ocr_text(f"{key}: {val}"), "listing", None, None))
    return entries


def _find_first_match(entries, predicate):
    for text, panel_type, box, panel in entries:
        if predicate(text):
            return text, panel_type, box, panel
    return None


def _bbox_list(box: Optional[OCRBox]) -> Optional[tuple[int, int, int, int]]:
    return box.bbox if box else None


def _panel_img_id(panel: PanelInput | None) -> Optional[int]:
    return panel.image_id if panel else None


def evaluate_inspection(
    panels: list[PanelInput],
    listing_fields: dict[str, str] | None,
    product_name: str | None,
    package_width_cm: float | None,
    package_height_cm: float | None,
    rule_configs: list[RuleConfig],
    settings: SystemSettings,
    source_type: str = "image",
    brand: str | None = None,
    category: str | None = None,
    veg_symbol_info: dict[str, Any] | None = None,
) -> EvaluationSummary:
    """Evaluate Legal Metrology (Packaged Commodities) Rules, 2011 across panels and listing text."""
    entries = _flatten_entries(panels, listing_fields)

    all_conf = [b.confidence for p in panels for b in p.ocr_boxes]
    if all_conf:
        avg_conf = round(sum(all_conf) / len(all_conf), 4)
    elif listing_fields and not panels:
        avg_conf = 0.90
    else:
        avg_conf = 0.0

    results: list[RuleEvaluation] = []

    # R-01: Manufacturer / Packer / Importer (prefer label panel match over bare listing text)
    label_entries = [e for e in entries if e[1] != "listing"]
    mfd_match = _find_first_match(
        label_entries,
        lambda t: any(kw in t.lower() for kw in MANUFACTURER_KEYWORDS),
    ) or _find_first_match(
        entries,
        lambda t: any(kw in t.lower() for kw in MANUFACTURER_KEYWORDS),
    )
    if mfd_match:
        text, ptype, box, panel = mfd_match
        same_panel_text = " ".join(e[0] for e in entries if e[1] == ptype)
        has_pin_or_addr = bool(PIN_CODE_RE.search(text)) or (
            bool(PIN_CODE_RE.search(same_panel_text)) and (bool(ADDRESS_HINT_RE.search(same_panel_text)) or len(text) >= 12)
        )
        if has_pin_or_addr:
            results.append(
                RuleEvaluation("R-01", "Manufacturer / Packer / Importer", "pass", "pass", text, ptype, _panel_img_id(panel), _bbox_list(box), None, None, "Manufacturer/packer/importer and address detected.")
            )
        else:
            results.append(
                RuleEvaluation("R-01", "Manufacturer / Packer / Importer", "warning", "warning", text, ptype, _panel_img_id(panel), _bbox_list(box), None, None, "Manufacturer keyword found, but complete address/PIN code was not detected.")
            )
    else:
        results.append(
            RuleEvaluation("R-01", "Manufacturer / Packer / Importer", "fail", "critical", None, None, None, None, None, None, "Missing mandatory manufacturer, packer, or importer name and address.")
        )

    # R-02: Generic / Common Name
    generic_match = _find_first_match(
        entries,
        lambda t: (
            len(t) >= 3
            and not MRP_KEYWORD_RE.search(t)
            and not NET_QTY_RE.search(t)
            and not MFG_DATE_KW_RE.search(t)
            and not EXPIRY_ONLY_KW_RE.search(t)
            and not CONSUMER_CARE_KW_RE.search(t)
            and not any(kw in t.lower() for kw in MANUFACTURER_KEYWORDS)
            and not DATE_VALUE_RE.fullmatch(t.strip())
        ),
    )
    if generic_match or (product_name and len(product_name.strip()) >= 3):
        val = generic_match[0] if generic_match else product_name.strip()  # type: ignore[union-attr]
        ptype = generic_match[1] if generic_match else "metadata"
        box = generic_match[2] if generic_match else None
        panel = generic_match[3] if generic_match else None
        results.append(
            RuleEvaluation("R-02", "Generic / Common Name", "pass", "pass", val, ptype, _panel_img_id(panel), _bbox_list(box), None, None, "Generic/common commodity name detected.")
        )
    else:
        results.append(
            RuleEvaluation("R-02", "Generic / Common Name", "warning", "warning", None, None, None, None, None, None, "Could not verify generic/common commodity name on label.")
        )

    # R-03: Net Quantity & Standard Units
    qty_match = _find_first_match(entries, lambda t: bool(NET_QTY_RE.search(t)))
    non_std_match = _find_first_match(entries, lambda t: bool(NON_STANDARD_UNIT_RE.search(t)))
    if qty_match:
        text, ptype, box, panel = qty_match
        results.append(
            RuleEvaluation("R-03", "Net Quantity & Standard Units", "pass", "pass", text, ptype, _panel_img_id(panel), _bbox_list(box), None, None, "Net quantity declared in standard prescribed metric/count unit.")
        )
    elif non_std_match:
        text, ptype, box, panel = non_std_match
        results.append(
            RuleEvaluation("R-03", "Net Quantity & Standard Units", "fail", "critical", text, ptype, _panel_img_id(panel), _bbox_list(box), None, None, "Non-standard unit (oz/lb) found without mandatory metric equivalent.")
        )
    else:
        results.append(
            RuleEvaluation("R-03", "Net Quantity & Standard Units", "fail", "critical", None, None, None, None, None, None, "Missing mandatory Net Quantity declaration in standard SI units.")
        )

    # R-04: Maximum Retail Price (MRP) — prefer label OCR box so R-07 keeps bounding box for font ratio
    mrp_match = _find_first_match(label_entries, lambda t: bool(MRP_KEYWORD_RE.search(t) and PRICE_AMOUNT_RE.search(t)))
    split_price_match = None
    if not mrp_match:
        mrp_kw_only = _find_first_match(label_entries, lambda t: bool(MRP_KEYWORD_RE.search(t)))
        if mrp_kw_only:
            mrp_match = mrp_kw_only
            split_price_match = _find_first_match(
                [e for e in label_entries if e[1] == mrp_kw_only[1]],
                lambda t: bool(PRICE_AMOUNT_RE.search(t)),
            ) or _find_first_match(entries, lambda t: bool(PRICE_AMOUNT_RE.search(t)))
    if not mrp_match:
        mrp_match = _find_first_match(entries, lambda t: bool(MRP_KEYWORD_RE.search(t) and PRICE_AMOUNT_RE.search(t))) or _find_first_match(
            entries, lambda t: bool(MRP_KEYWORD_RE.search(t))
        )

    listing_price_text = (listing_fields or {}).get("mrp") or (listing_fields or {}).get("price")
    non_listing_entries = [e for e in entries if e[1] != "listing"]
    ocr_price_match = _find_first_match(
        non_listing_entries,
        lambda t: bool(MRP_KEYWORD_RE.search(t) and PRICE_AMOUNT_RE.search(t)),
    ) or (
        _find_first_match(non_listing_entries, lambda t: bool(PRICE_AMOUNT_RE.search(t)))
        if _find_first_match(non_listing_entries, lambda t: bool(MRP_KEYWORD_RE.search(t)))
        else None
    )

    price_mismatch = False
    if listing_price_text and ocr_price_match:
        m_list = PRICE_AMOUNT_RE.search(normalize_ocr_text(listing_price_text))
        m_ocr = PRICE_AMOUNT_RE.search(ocr_price_match[0])
        if m_list and m_ocr:
            v1 = next((g for g in m_list.groups() if g), None)
            v2 = next((g for g in m_ocr.groups() if g), None)
            p1 = parse_price_float(v1) if v1 else None
            p2 = parse_price_float(v2) if v2 else None
            if p1 is not None and p2 is not None and p1 != p2:
                price_mismatch = True

    if mrp_match:
        text, ptype, box, panel = mrp_match
        combined_mrp = f"{text} {split_price_match[0]}" if split_price_match else text
        has_price = bool(PRICE_AMOUNT_RE.search(combined_mrp))
        if not has_price and source_type in {"url", "hybrid"} and listing_price_text and PRICE_AMOUNT_RE.search(normalize_ocr_text(listing_price_text)):
            combined_mrp = f"{combined_mrp} ({listing_price_text})"
            has_price = True
        all_joined_text = " ".join(e[0] for e in entries)
        all_lower = all_joined_text.lower()
        has_tax = (
            bool(TAX_INCLUSIVE_RE.search(combined_mrp))
            or any(TAX_INCLUSIVE_RE.search(e[0]) for e in entries)
            or bool(TAX_INCLUSIVE_RE.search(all_joined_text))
            or (("incl" in all_lower) and ("all tax" in all_lower or "of all tax" in all_lower))
        )
        display_box = split_price_match[2] if split_price_match and split_price_match[2] else box
        if price_mismatch:
            results.append(
                RuleEvaluation("R-04", "Maximum Retail Price (MRP)", "fail", "critical", combined_mrp, ptype, _panel_img_id(panel), _bbox_list(display_box), None, None, "Mismatch between e-commerce listing price and printed package MRP.")
            )
        elif has_price and has_tax:
            results.append(
                RuleEvaluation("R-04", "Maximum Retail Price (MRP)", "pass", "pass", combined_mrp, ptype, _panel_img_id(panel), _bbox_list(display_box), None, None, "MRP with currency and tax-inclusive clause detected.")
            )
        elif has_price:
            results.append(
                RuleEvaluation("R-04", "Maximum Retail Price (MRP)", "warning", "warning", combined_mrp, ptype, _panel_img_id(panel), _bbox_list(display_box), None, None, "MRP amount found, but 'Incl. of all taxes' phrase was not detected.")
            )
        else:
            results.append(
                RuleEvaluation("R-04", "Maximum Retail Price (MRP)", "fail", "critical", text, ptype, _panel_img_id(panel), _bbox_list(box), None, None, "MRP label found without a readable price figure.")
            )
    else:
        results.append(
            RuleEvaluation("R-04", "Maximum Retail Price (MRP)", "fail", "critical", None, None, None, None, None, None, "Missing mandatory Maximum Retail Price (MRP) declaration.")
        )

    # R-05: Month & Year of Manufacture / Packing / Import (distinct from split-box expiry-only)
    mfg_match = _find_first_match(
        entries,
        lambda t: bool(MFG_DATE_KW_RE.search(t) and DATE_VALUE_RE.search(t)),
    )
    if not mfg_match:
        mfg_kw_box = _find_first_match(
            entries,
            lambda t: bool(MFG_DATE_KW_RE.search(t) and not any(kw in t.lower() for kw in MANUFACTURER_KEYWORDS)),
        )
        if mfg_kw_box:
            adj_date = _find_first_match(
                [e for e in entries if e[1] == mfg_kw_box[1] and not EXPIRY_ONLY_KW_RE.search(e[0])],
                lambda t: bool(DATE_VALUE_RE.search(t)),
            )
            if adj_date:
                mfg_match = (f"{mfg_kw_box[0]} {adj_date[0]}", mfg_kw_box[1], adj_date[2], adj_date[3])

    if not mfg_match and source_type == "url":
        # E-commerce studio packshots often print the date template heading ('Date of Packaging') with batch stamped per unit
        template_kw = _find_first_match(
            label_entries,
            lambda t: bool(MFG_DATE_KW_RE.search(t) and not any(kw in t.lower() for kw in MANUFACTURER_KEYWORDS)),
        )
        if template_kw:
            mfg_match = template_kw

    has_expiry_cue = any(EXPIRY_ONLY_KW_RE.search(e[0]) for e in entries)
    if not mfg_match and not has_expiry_cue:
        # Only accept a bare date without Mfg keyword when NO expiry/best-before cue exists on the label
        mfg_match = _find_first_match(entries, lambda t: bool(DATE_VALUE_RE.search(t)))

    exp_only_match = _find_first_match(
        entries,
        lambda t: bool(EXPIRY_ONLY_KW_RE.search(t) or (has_expiry_cue and DATE_VALUE_RE.search(t))),
    )
    if mfg_match:
        text, ptype, box, panel = mfg_match
        results.append(
            RuleEvaluation("R-05", "Month & Year of Mfg / Pkg / Import", "pass", "pass", text, ptype, _panel_img_id(panel), _bbox_list(box), None, None, "Manufacture/packing/import month & year detected.")
        )
    elif exp_only_match:
        text, ptype, box, panel = exp_only_match
        results.append(
            RuleEvaluation("R-05", "Month & Year of Mfg / Pkg / Import", "fail", "critical", text, ptype, _panel_img_id(panel), _bbox_list(box), None, None, "Only expiry/best-before date found; mandatory Mfg/Pkd month & year missing.")
        )
    else:
        results.append(
            RuleEvaluation("R-05", "Month & Year of Mfg / Pkg / Import", "fail", "critical", None, None, None, None, None, None, "Missing mandatory month and year of manufacture, packing, or import.")
        )

    # R-06: Consumer Care Details
    cc_match = _find_first_match(entries, lambda t: bool(CONSUMER_CARE_KW_RE.search(t) or PHONE_OR_EMAIL_RE.search(t)))
    if cc_match:
        text, ptype, box, panel = cc_match
        has_contact = bool(PHONE_OR_EMAIL_RE.search(text)) or any(PHONE_OR_EMAIL_RE.search(e[0]) for e in entries)
        if has_contact:
            results.append(
                RuleEvaluation("R-06", "Consumer Care Details", "pass", "pass", text, ptype, _panel_img_id(panel), _bbox_list(box), None, None, "Consumer care contact (phone/email) detected.")
            )
        else:
            results.append(
                RuleEvaluation("R-06", "Consumer Care Details", "warning", "warning", text, ptype, _panel_img_id(panel), _bbox_list(box), None, None, "Consumer care heading detected, but phone/email contact appears incomplete.")
            )
    else:
        results.append(
            RuleEvaluation("R-06", "Consumer Care Details", "fail", "critical", None, None, None, None, None, None, "Missing mandatory consumer care contact details.")
        )

    # R-07: Font Size & Readability (targets MRP and Net Quantity boxes + image quality)
    non_thumb_panels = [p for p in panels if not p.is_web_thumbnail and p.panel_type != "evidence"]
    if panels and not non_thumb_panels:
        results.append(
            RuleEvaluation(
                "R-07",
                "Font Size & Readability",
                "pass",
                "pass",
                "N/A - web thumbnail",
                "pdp",
                _panel_img_id(panels[0]),
                None,
                None,
                None,
                "N/A - web thumbnail (<500px); upload full-resolution label photo for font-size verification.",
            )
        )
    elif not non_thumb_panels and listing_fields:
        results.append(
            RuleEvaluation("R-07", "Font Size & Readability", "pass", "pass", "Listing text", "listing", None, None, None, None, "Evaluated from listing text.")
        )
    else:
        target_candidates: list[tuple[OCRBox, PanelInput]] = []
        mrp_target_box = split_price_match[2] if split_price_match and split_price_match[2] else (mrp_match[2] if mrp_match else None)
        mrp_target_panel = split_price_match[3] if split_price_match and split_price_match[3] else (mrp_match[3] if mrp_match else None)
        if mrp_target_box and mrp_target_panel and not mrp_target_panel.is_web_thumbnail:
            target_candidates.append((mrp_target_box, mrp_target_panel))
        if qty_match and qty_match[2] is not None and qty_match[3] is not None and not qty_match[3].is_web_thumbnail:
            target_candidates.append((qty_match[2], qty_match[3]))

        min_ratio_pct: Optional[float] = None
        min_font_mm: Optional[float] = None
        target_box: Optional[OCRBox] = None
        target_panel: Optional[PanelInput] = None
        for box, panel in target_candidates:
            denom = max(1, panel.pdp_pixel_height or panel.image_height)
            ratio = round((box.bbox[3] / float(denom)) * 100.0, 2)
            if min_ratio_pct is None or ratio < min_ratio_pct:
                min_ratio_pct = ratio
                target_box = box
                target_panel = panel
            if package_width_cm and package_height_cm and package_width_cm > 0 and package_height_cm > 0:
                mm_val = round((box.bbox[3] / float(denom)) * (package_height_cm * 10.0), 2)
                if min_font_mm is None or mm_val < min_font_mm:
                    min_font_mm = mm_val

        blur_low = any(p.blur_score < settings.min_blur_variance for p in non_thumb_panels)
        contrast_low = any(p.contrast_score < settings.min_contrast_score for p in non_thumb_panels)

        if min_font_mm is not None and package_width_cm and package_height_cm:
            req_mm = schedule_ii_min_font_mm(package_width_cm * package_height_cm)
            if min_font_mm < req_mm:
                results.append(
                    RuleEvaluation(
                        "R-07",
                        "Font Size & Readability",
                        "fail",
                        "critical",
                        f"{min_font_mm} mm (min {req_mm} mm)",
                        target_panel.panel_type if target_panel else None,
                        _panel_img_id(target_panel),
                        _bbox_list(target_box),
                        min_font_mm,
                        min_ratio_pct,
                        f"Calibrated numeral height ({min_font_mm} mm) is below Rule 7 Schedule II minimum ({req_mm} mm).",
                    )
                )
            elif blur_low or contrast_low:
                results.append(
                    RuleEvaluation(
                        "R-07",
                        "Font Size & Readability",
                        "warning",
                        "warning",
                        f"{min_font_mm} mm / low clarity",
                        target_panel.panel_type if target_panel else None,
                        _panel_img_id(target_panel),
                        _bbox_list(target_box),
                        min_font_mm,
                        min_ratio_pct,
                        "Font height meets Schedule II, but image blur or contrast is below threshold.",
                    )
                )
            else:
                results.append(
                    RuleEvaluation(
                        "R-07",
                        "Font Size & Readability",
                        "pass",
                        "pass",
                        f"{min_font_mm} mm ({min_ratio_pct}%)",
                        target_panel.panel_type if target_panel else None,
                        _panel_img_id(target_panel),
                        _bbox_list(target_box),
                        min_font_mm,
                        min_ratio_pct,
                        f"Calibrated font height ({min_font_mm} mm >= {req_mm} mm) and readability pass.",
                    )
                )
        else:
            ratio_low = min_ratio_pct is not None and min_ratio_pct < settings.min_font_ratio_pct
            if blur_low or contrast_low or ratio_low or min_ratio_pct is None:
                reasons = []
                if blur_low:
                    reasons.append("low image sharpness")
                if contrast_low:
                    reasons.append("low contrast")
                if ratio_low:
                    reasons.append(f"relative font ratio {min_ratio_pct}% < {settings.min_font_ratio_pct}%")
                if min_ratio_pct is None and not reasons:
                    reasons.append("MRP/Net Qty bounding box unavailable for height ratio")
                results.append(
                    RuleEvaluation(
                        "R-07",
                        "Font Size & Readability",
                        "warning",
                        "warning",
                        f"Ratio {min_ratio_pct}%" if min_ratio_pct is not None else "Unverified",
                        target_panel.panel_type if target_panel else None,
                        _panel_img_id(target_panel),
                        _bbox_list(target_box),
                        None,
                        min_ratio_pct,
                        f"Needs review: {', '.join(reasons)}. Enter package dimensions for exact mm verification.",
                    )
                )
            else:
                results.append(
                    RuleEvaluation(
                        "R-07",
                        "Font Size & Readability",
                        "pass",
                        "pass",
                        f"Ratio {min_ratio_pct}%",
                        target_panel.panel_type if target_panel else None,
                        _panel_img_id(target_panel),
                        _bbox_list(target_box),
                        None,
                        min_ratio_pct,
                        f"Sharpness, contrast, and relative font ratio ({min_ratio_pct}%) pass.",
                    )
                )

    # R-08: PDP Placement Check
    pdp_panels = [p for p in panels if p.panel_type == "pdp"]
    other_panels = [p for p in panels if p.panel_type in {"back", "side"}]
    if source_type == "url" and listing_fields and (listing_fields.get("mrp") or listing_fields.get("price")) and listing_fields.get("net_quantity"):
        results.append(
            RuleEvaluation("R-08", "PDP Placement Check", "pass", "pass", "Listing PDP verified", "listing", None, None, None, None, "MRP and Net Quantity are displayed on the e-commerce product listing page.")
        )
    elif pdp_panels and other_panels:
        pdp_text = " ".join(normalize_ocr_text(b.text) for p in pdp_panels for b in p.ocr_boxes)
        mrp_on_pdp = bool(MRP_KEYWORD_RE.search(pdp_text))
        qty_on_pdp = bool(NET_QTY_RE.search(pdp_text))
        if mrp_on_pdp and qty_on_pdp:
            results.append(
                RuleEvaluation("R-08", "PDP Placement Check", "pass", "pass", "PDP verified", "pdp", _panel_img_id(pdp_panels[0]), None, None, None, "MRP and Net Quantity are present on the Principal Display Panel.")
            )
        else:
            missing = []
            if not mrp_on_pdp:
                missing.append("MRP")
            if not qty_on_pdp:
                missing.append("Net Quantity")
            results.append(
                RuleEvaluation("R-08", "PDP Placement Check", "warning", "warning", f"Missing on PDP: {', '.join(missing)}", "pdp", _panel_img_id(pdp_panels[0]), None, None, None, f"{', '.join(missing)} not detected on PDP image; verify front-panel placement.")
            )
    else:
        results.append(
            RuleEvaluation("R-08", "PDP Placement Check", "pass", "pass", "Single-panel / listing", panels[0].panel_type if panels else "listing", _panel_img_id(panels[0]) if panels else None, None, None, None, "Primary view evaluated.")
        )

    # Food & FSSAI assessment (R-09..R-12 emitted only when regulatory_scope == 'food_and_lmpc')
    combined_text = "\n".join(e[0] for e in entries)
    if product_name:
        combined_text = f"{product_name}\n{combined_text}"
    if brand:
        combined_text = f"{brand}\n{combined_text}"

    if veg_symbol_info is None:
        sym = detect_dietary_symbol(b"", ocr_text=combined_text)
        v_sym = {
            "status": sym.status,
            "confidence": sym.confidence,
            "bbox": list(sym.bbox) if sym.bbox else None,
            "detection_method": sym.detection_method,
            "message": sym.message,
        }
    else:
        v_sym = veg_symbol_info
    scope, sub_cat = classify_scope_and_subcategory(category, combined_text)

    ing_res = analyze_ingredients(
        combined_text,
        product_name=product_name,
        food_sub_category=sub_cat,
        veg_symbol_status=v_sym.get("status", "not_detected"),
    )
    nut_res = analyze_nutrition_and_claims(
        combined_text,
        product_name=product_name,
        ingredients_analysis=ing_res,
        food_sub_category=sub_cat,
    )

    is_url_only = source_type == "url"
    if scope == "food_and_lmpc":
        # R-09: Ingredients & Additive Declarations
        prohibited_cols = [c for c in ing_res["colours_detected"] if c["status"] in {"prohibited", "prohibited_in_category"}]
        sweet_miss = [s for s in ing_res["sweeteners_detected"] if not s["warning_present"]]
        if prohibited_cols or ing_res["claim_conflicts"]:
            issues = [c["name"] + " (PROHIBITED)" for c in prohibited_cols] + [c["conflict"] for c in ing_res["claim_conflicts"]]
            results.append(
                RuleEvaluation("R-09", "Ingredients & Additive Declarations", "fail", "critical", ing_res["raw_ingredients_text"], "back", None, None, None, None, "; ".join(issues))
            )
        elif ing_res["single_ingredient_exempt"]:
            results.append(
                RuleEvaluation("R-09", "Ingredients & Additive Declarations", "pass", "pass", "Exempt (Single-ingredient)", "back", None, None, None, None, "Single-ingredient spice/tea/coffee exempt from ingredient list under FSSAI Reg 5(2).")
            )
        elif not ing_res["raw_ingredients_text"]:
            sev = "warning" if is_url_only else "critical"
            st = "warning" if is_url_only else "fail"
            msg = "Ingredients list not visible in e-commerce listing — upload back label for verification." if is_url_only else "Missing mandatory Ingredients list (FSSAI Reg 5(2))."
            results.append(RuleEvaluation("R-09", "Ingredients & Additive Declarations", st, sev, None, None, None, None, None, None, msg))
        elif ing_res["ordering_status"] == "fail" or ing_res["percentage_sum_status"] == "fail" or ing_res["quid_missing_ingredients"] or ing_res["bare_ins_missing_class"] or sweet_miss:
            warns = []
            if ing_res["ordering_violations"]:
                warns.append("; ".join(ing_res["ordering_violations"]))
            if ing_res["percentage_sum_status"] == "fail":
                warns.append(f"Declared ingredient % sum is {ing_res['percentage_sum']}% (expected ~100%)")
            if ing_res["quid_missing_ingredients"]:
                warns.append(f"QUID % missing for characterizing ingredient(s): {', '.join(ing_res['quid_missing_ingredients'])}")
            if ing_res["bare_ins_missing_class"]:
                warns.append(f"INS code(s) without functional class: {', '.join(ing_res['bare_ins_missing_class'])}")
            if sweet_miss:
                warns.append(f"Sweetener advisory missing: {', '.join(s['required_warning'] for s in sweet_miss)}")
            results.append(RuleEvaluation("R-09", "Ingredients & Additive Declarations", "warning", "warning", ing_res["raw_ingredients_text"], "back", None, None, None, None, "; ".join(warns)))
        else:
            results.append(RuleEvaluation("R-09", "Ingredients & Additive Declarations", "pass", "pass", ing_res["raw_ingredients_text"], "back", None, None, None, None, f"Parsed {len(ing_res['items'])} ingredient(s); ordering, QUID, and additives verified."))

        # R-10: Nutritional Information & Claims
        failed_claims = [c for c in nut_res["claims_verified"] if c["status"] == "fail"]
        unver_claims = [c for c in nut_res["claims_verified"] if c["status"] == "unverified"]
        if failed_claims or nut_res["arithmetic_errors"]:
            bad_msgs = [c["detail"] for c in failed_claims] + nut_res["arithmetic_errors"]
            results.append(RuleEvaluation("R-10", "Nutritional Information & Claims", "fail", "critical", "; ".join(bad_msgs), "back", None, None, None, None, "; ".join(bad_msgs)))
        elif nut_res["nutrition_exempt"]:
            results.append(RuleEvaluation("R-10", "Nutritional Information & Claims", "pass", "pass", "Exempt (Tea/Coffee/Spices)", "back", None, None, None, None, "Exempt from Nutrition Facts under FSSAI Reg 5(3) (no health/nutrition claim detected)."))
        elif nut_res["panel_status"] == "missing":
            sev = "warning" if is_url_only else "critical"
            st = "warning" if is_url_only else "fail"
            msg = "Nutrition table not present in scraped listing — upload back label for audit." if is_url_only else "Missing mandatory Nutritional Information table (FSSAI Reg 5(3))."
            results.append(RuleEvaluation("R-10", "Nutritional Information & Claims", st, sev, None, None, None, None, None, None, msg))
        elif nut_res["missing_mandatory_nutrients"] or nut_res["atwater_warning"] or unver_claims:
            warns = []
            if nut_res["missing_mandatory_nutrients"]:
                warns.append(f"Missing core rows: {', '.join(nut_res['missing_mandatory_nutrients'])}")
            if nut_res["atwater_warning"]:
                warns.append(nut_res["atwater_warning"])
            if unver_claims:
                warns.append(f"Unverified claims: {', '.join(c['claim'] for c in unver_claims)}")
            results.append(RuleEvaluation("R-10", "Nutritional Information & Claims", "warning", "warning", f"{len(nut_res['metrics'])} metrics checked", "back", None, None, None, None, "; ".join(warns)))
        else:
            results.append(RuleEvaluation("R-10", "Nutritional Information & Claims", "pass", "pass", "Core nutrition & claims verified", "back", None, None, None, None, "Reg 5(3) nutrients & Claims 2018 Schedule I thresholds verified."))

        # R-11: Veg / Non-Veg Symbol & Allergens
        veg_stat = v_sym.get("status", "not_detected")
        veg_conflicts = [c for c in ing_res["claim_conflicts"] if "vegetarian" in c["claim"].lower()]
        if veg_conflicts:
            results.append(RuleEvaluation("R-11", "Veg / Non-Veg Symbol & Allergens", "fail", "critical", veg_stat, "pdp", None, tuple(v_sym["bbox"]) if v_sym.get("bbox") else None, None, None, veg_conflicts[0]["conflict"]))
        elif veg_stat == "not_detected":
            sev = "warning" if is_url_only else "critical"
            st = "warning" if is_url_only else "fail"
            msg = "Veg/Non-Veg emblem not detected in listing thumbnails — verify package face." if is_url_only else "Missing mandatory Veg / Non-Veg symbol (FSSAI Reg 5(4))."
            results.append(RuleEvaluation("R-11", "Veg / Non-Veg Symbol & Allergens", st, sev, None, None, None, None, None, None, msg))
        elif ing_res["missing_allergen_declarations"]:
            results.append(RuleEvaluation("R-11", "Veg / Non-Veg Symbol & Allergens", "warning", "warning", f"{veg_stat} | Undeclared allergens", "back", None, None, None, None, f"Symbol: {veg_stat}. Potential undeclared allergen(s): {', '.join(ing_res['missing_allergen_declarations'])}."))
        else:
            results.append(RuleEvaluation("R-11", "Veg / Non-Veg Symbol & Allergens", "pass", "pass", veg_stat, "pdp", None, tuple(v_sym["bbox"]) if v_sym.get("bbox") else None, None, None, v_sym.get("message", "Veg/Non-Veg & allergen declarations verified.")))

    # Build temporary map for profile extractor & R-12 check (R-05 remains exclusively Mfg Date)
    rule_map = {r.rule_code: r for r in results}
    temp_profile_fields, profile_meta = extract_product_profile(
        full_text=combined_text,
        product_name=product_name,
        brand=brand,
        food_sub_category=sub_cat,
        regulatory_scope=scope,
        listing_fields=listing_fields,
        rule_results_map=rule_map,
        ingredients_analysis=ing_res,
        nutrition_analysis=nut_res,
        veg_symbol_info=v_sym,
        source_type=source_type,
    )

    if scope == "food_and_lmpc":
        lic = profile_meta.get("fssai_license_number")
        has_batch = bool(profile_meta.get("batch_lot_number"))
        has_exp = bool(profile_meta.get("expiry_value"))
        nutra_nc = nut_res.get("nutraceutical_checks") or {}
        nutra_missing = [k.replace("_", " ") for k, ok in nutra_nc.items() if not ok]

        if not lic and not is_url_only:
            results.append(RuleEvaluation("R-12", "FSSAI Logo, Licence, Batch & Expiry", "fail", "critical", profile_meta.get("fssai_present") and "Logo without 14-digit No." or None, "back", None, None, None, None, "Missing valid 14-digit FSSAI Licence No. (Reg 5(7))."))
        elif not lic or not has_batch or not has_exp or nutra_missing:
            notes_12 = []
            if not lic:
                notes_12.append("14-digit FSSAI Licence No. not visible in listing")
            if not has_batch:
                notes_12.append("Batch/Lot No. missing")
            if not has_exp:
                notes_12.append("Best Before / Use-By / Expiry missing")
            if nutra_missing:
                notes_12.append(f"Nutraceutical advisory missing: {', '.join(nutra_missing)}")
            results.append(RuleEvaluation("R-12", "FSSAI Logo, Licence, Batch & Expiry", "warning", "warning", f"Lic: {lic or '-'} | Batch: {profile_meta.get('batch_lot_number') or '-'}", "back", None, None, None, None, "; ".join(notes_12)))
        else:
            results.append(RuleEvaluation("R-12", "FSSAI Logo, Licence, Batch & Expiry", "pass", "pass", f"Lic {lic} | Batch {profile_meta['batch_lot_number']} | {profile_meta['expiry_value']}", "back", None, None, None, None, "14-digit FSSAI Licence, Batch/Lot, and Expiry/Best-Before verified."))

    score, overall_status = compute_score_and_status(
        [(r.rule_code, r.severity) for r in results],
        rule_configs,
        avg_conf,
        settings,
    )

    rule_map = {r.rule_code: r for r in results}
    reg_matrix = evaluate_regulatory_matrix(
        regulatory_scope=scope,
        food_sub_category=sub_cat,
        source_type=source_type,
        rule_results_map=rule_map,
        ingredients_analysis=ing_res,
        nutrition_analysis=nut_res,
        veg_symbol_info=v_sym,
        profile_meta=profile_meta,
    )
    narratives = build_report_narratives(
        product_name=product_name or "Packaged Product",
        regulatory_scope=scope,
        food_sub_category=sub_cat,
        compliance_score=score,
        overall_status=overall_status,
        ingredients_analysis=ing_res,
        nutrition_analysis=nut_res,
        regulatory_matrix=reg_matrix,
    )

    assessment_payload = {
        "regulatory_scope": scope,
        "food_sub_category": sub_cat,
        "profile": temp_profile_fields,
        "ingredients": ing_res,
        "nutrition": nut_res,
        "regulatory_matrix": reg_matrix,
        "narratives": narratives,
        "vision_symbols": v_sym,
    }

    return EvaluationSummary(
        results=results,
        compliance_score=score,
        overall_status=overall_status,
        avg_ocr_confidence=avg_conf,
        assessment=assessment_payload,
    )
