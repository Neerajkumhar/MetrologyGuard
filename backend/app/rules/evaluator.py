from dataclasses import dataclass
from typing import Optional
from app.models import RuleConfig, SystemSettings
from app.ocr.types import OCRBox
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

    score, overall_status = compute_score_and_status(
        [(r.rule_code, r.severity) for r in results],
        rule_configs,
        avg_conf,
        settings,
    )
    return EvaluationSummary(
        results=results,
        compliance_score=score,
        overall_status=overall_status,
        avg_ocr_confidence=avg_conf,
    )
