import re
from typing import Any, Optional

_VARIANT_RE = re.compile(
    r"\b(vanilla|chocolate|dark\s+chocolate|strawberry|mango|masala|classic|original|mint|lemon|lime|orange|spicy|salted|peri[\s-]*peri|caramel|hazelnut|almond|zero\s+sugar|sugar\s+free|unflavou?red|tomato|cheese)\b",
    re.IGNORECASE,
)
_FSSAI_LIC_RE = re.compile(
    r"(?:fssai\s*(?:lic(?:ence|ense)?\.?\s*(?:no\.?)?)?|lic\.?\s*no\.?|fssl)\s*[:\-#]*\s*([12]\d{13})\b|\b([12]\d{13})\b",
    re.IGNORECASE,
)
_IMPORTER_RE = re.compile(
    r"(?:imported\s+(?:&|and)?\s*marketed\s+by|imported\s+by|importer\s*(?:name|details)?)\s*[:\-]?\s*([^\n|;]+)",
    re.IGNORECASE,
)
_COUNTRY_ORIGIN_RE = re.compile(
    r"(?:country\s+of\s+origin|product\s+of|made\s+in)\s*[:\-]?\s*([A-Za-z][A-Za-z\s]{2,30}?)(?=$|\s*[.,;|\n])",
    re.IGNORECASE,
)
_BATCH_LOT_RE = re.compile(
    r"(?:batch\s*(?:no\.?|number)?|lot\s*(?:no\.?|number)?|b\.?\s*no\.?)\s*[:\-#]*\s*([A-Z0-9][A-Z0-9/\-]{2,20})\b",
    re.IGNORECASE,
)
_EXPIRY_RE = re.compile(
    r"(?:best\s+before|use\s+by|exp(?:iry)?\.?(?:\s*date)?)\s*[:\-]?\s*([^\n|;]{4,45})",
    re.IGNORECASE,
)
_STORAGE_USAGE_RE = re.compile(
    r"(?:(?:store|storage(?:\s+instructions?)?|keep)\s+(?:in\s+a\s+)?[^\n.;]+|(?:directions?\s+for\s+use|how\s+to\s+(?:use|prepare)|preparation|usage)\s*[:\-]?\s*[^\n.;]+)",
    re.IGNORECASE,
)
_USP_RE = re.compile(
    r"(?:unit\s*sale\s*price|usp)\s*[:\-]?\s*(?:rs\.?|₹|inr)?\s*\d+(?:\.\d+)?\s*(?:per|/)\s*[a-z]+",
    re.IGNORECASE,
)


def extract_product_profile(
    *,
    full_text: str,
    product_name: str | None,
    brand: str | None,
    food_sub_category: str,
    regulatory_scope: str,
    listing_fields: dict[str, str] | None,
    rule_results_map: dict[str, Any],
    ingredients_analysis: dict[str, Any],
    nutrition_analysis: dict[str, Any],
    veg_symbol_info: dict[str, Any],
    source_type: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Build canonical 20-field ProductProfile rows plus key auxiliary flags (fssai, batch, expiry, importer)."""
    lf = listing_fields or {}
    text = full_text or ""

    def _rule_val(code: str) -> Optional[str]:
        r = rule_results_map.get(code)
        if not r:
            return None
        return r.extracted_value

    def _rule_src(code: str) -> str:
        r = rule_results_map.get(code)
        return (r.source_panel if r and r.source_panel else "extracted")

    def _rule_img(code: str) -> Optional[int]:
        r = rule_results_map.get(code)
        return r.source_image_id if r else None

    brand_val = (brand or lf.get("brand") or "").strip() or None
    prod_val = (product_name or _rule_val("R-02") or lf.get("title") or "").strip() or None

    variant_matches = list(dict.fromkeys(m.group(1).title() for m in _VARIANT_RE.finditer(f"{prod_val or ''} {text[:400]}")))
    variant_val = ", ".join(variant_matches[:3]) if variant_matches else lf.get("flavour") or lf.get("variant")

    net_qty_val = _rule_val("R-03") or lf.get("net_quantity")
    ing_raw = ingredients_analysis.get("raw_ingredients_text")
    ing_pcts = [
        f"{it['name']} ({it['percentage']}%)"
        for it in ingredients_analysis.get("items", [])
        if it.get("percentage") is not None
    ]
    ing_pct_val = ", ".join(ing_pcts) if ing_pcts else ("Declared without numeric %" if ing_raw else None)

    metrics = nutrition_analysis.get("metrics", {})
    nut_summary_parts = [
        f"{m['label']}: {m['per_100'] if m['per_100'] is not None else m['per_serve']}{m['unit']}"
        for m in metrics.values()
        if m.get("per_100") is not None or m.get("per_serve") is not None
    ]
    if nutrition_analysis.get("nutrition_exempt"):
        nut_val = "EXEMPT (Tea / Coffee / Whole Spice with no nutrition claim)"
    elif nut_summary_parts:
        nut_val = "; ".join(nut_summary_parts)
    else:
        nut_val = None

    allergen_exp = ingredients_analysis.get("explicit_allergen_declaration")
    allergen_inf = ingredients_analysis.get("inferred_allergens", [])
    allergen_val = allergen_exp or (
        f"Inferred from ingredients ({', '.join(allergen_inf)}) — no explicit statement" if allergen_inf else None
    )

    veg_stat = veg_symbol_info.get("status", "not_detected")
    veg_val = (
        f"Vegetarian ({veg_symbol_info.get('detection_method', 'detected')})"
        if veg_stat == "veg"
        else f"Non-Vegetarian ({veg_symbol_info.get('detection_method', 'detected')})"
        if veg_stat == "non_veg"
        else None
    )

    fssai_m = _FSSAI_LIC_RE.search(text)
    fssai_lic = (fssai_m.group(1) or fssai_m.group(2)) if fssai_m else None
    fssai_present = bool(fssai_lic or "fssai" in text.lower())
    fssai_val = (
        f"FSSAI Lic. No. {fssai_lic}"
        if fssai_lic
        else ("FSSAI mention detected (14-digit licence number not legible)" if fssai_present else None)
    )

    mfd_val = _rule_val("R-01") or lf.get("manufacturer") or lf.get("packer")
    imp_m = _IMPORTER_RE.search(text)
    importer_val = (imp_m.group(0).strip() if imp_m else None) or lf.get("importer")
    is_imported = bool(importer_val or food_sub_category == "imported_food")

    coo_m = _COUNTRY_ORIGIN_RE.search(text)
    coo_val = (coo_m.group(1).strip().title() if coo_m else None) or lf.get("country_of_origin")
    if not coo_val and "india" in (mfd_val or "").lower():
        coo_val = "India (inferred from domestic address)"

    batch_m = _BATCH_LOT_RE.search(text)
    batch_val = batch_m.group(1).strip() if batch_m else None

    mfg_date_val = _rule_val("R-05")
    exp_m = _EXPIRY_RE.search(text)
    expiry_val = exp_m.group(0).strip() if exp_m else lf.get("expiry_date")

    mrp_val = _rule_val("R-04") or lf.get("mrp") or lf.get("price")
    usp_m = _USP_RE.search(text)
    if mrp_val and usp_m:
        mrp_val = f"{mrp_val} | {usp_m.group(0)}"

    care_val = _rule_val("R-06") or lf.get("consumer_care")
    storage_hits = [m.group(0).strip() for m in _STORAGE_USAGE_RE.finditer(text)]
    storage_val = " | ".join(dict.fromkeys(storage_hits)) if storage_hits else None

    is_food = regulatory_scope == "food_and_lmpc"
    is_url_only = source_type == "url"

    def _row(num: int, key: str, label: str, val: Optional[str], status: str, panel: str = "label", img_id: Optional[int] = None) -> dict[str, Any]:
        return {
            "index": num,
            "field_key": key,
            "label": label,
            "value": val,
            "status": status,
            "source_panel": panel,
            "source_image_id": img_id,
        }

    cat_label = f"{regulatory_scope.upper()} ({food_sub_category.replace('_', ' ').title()})"

    fields = [
        _row(1, "brand_name", "Brand Name", brand_val, "present" if brand_val else "missing", "pdp/listing"),
        _row(2, "product_name", "Product Name", prod_val, "present" if prod_val else "missing", _rule_src("R-02"), _rule_img("R-02")),
        _row(3, "food_category", "Food Category / Scope", cat_label, "present", "classifier"),
        _row(4, "product_variant", "Product Variant / Flavour", variant_val, "present" if variant_val else "not_applicable_or_none", "pdp/listing"),
        _row(5, "net_quantity", "Net Quantity", net_qty_val, "present" if net_qty_val else "missing", _rule_src("R-03"), _rule_img("R-03")),
        _row(6, "ingredients_list", "Ingredients List", ing_raw, "present" if ing_raw else ("exempt" if (not is_food or ingredients_analysis.get("single_ingredient_exempt")) else ("not_in_url_listing" if is_url_only else "missing")), "back/listing"),
        _row(7, "ingredient_percentages", "Ingredient Percentages (QUID)", ing_pct_val, "present" if ing_pcts else ("exempt" if not is_food else ("warning" if ingredients_analysis.get("quid_missing_ingredients") else "not_declared")), "back/listing"),
        _row(8, "nutritional_values", "Nutritional Values", nut_val, "exempt" if (not is_food or nutrition_analysis.get("nutrition_exempt")) else ("present" if nut_summary_parts else ("not_in_url_listing" if is_url_only else "missing")), "back/listing"),
        _row(9, "allergen_declarations", "Allergen Declarations", allergen_val, "exempt" if not is_food else ("warning" if ingredients_analysis.get("missing_allergen_declarations") else ("present" if allergen_val else "none_detected")), "back/listing"),
        _row(10, "veg_nonveg_symbol", "Vegetarian / Non-Vegetarian Symbol", veg_val, "exempt" if not is_food else ("present" if veg_val else ("not_in_url_listing" if is_url_only else "missing")), "pdp/back"),
        _row(11, "fssai_logo_and_license", "FSSAI Logo & 14-Digit Licence No.", fssai_val, "exempt" if not is_food else ("present" if fssai_lic else ("partial" if fssai_present else ("not_in_url_listing" if is_url_only else "missing"))), "back/pdp"),
        _row(12, "manufacturer_marketer_details", "Manufacturer / Marketer Details", mfd_val, "present" if mfd_val else "missing", _rule_src("R-01"), _rule_img("R-01")),
        _row(13, "importer_details", "Importer Details", importer_val or ("Exempt (Domestic Product)" if not is_imported else None), "present" if importer_val else ("exempt" if not is_imported else "missing"), "back/listing"),
        _row(14, "country_of_origin", "Country of Origin", coo_val, "present" if coo_val else ("missing" if is_imported else "not_detected"), "back/listing"),
        _row(15, "batch_lot_number", "Batch / Lot Number", batch_val, "present" if batch_val else ("not_in_url_listing" if is_url_only else "missing"), "back"),
        _row(16, "manufacturing_date", "Manufacturing Date", mfg_date_val or ("Exempt on E-Commerce per LMPC Rule 6(10)" if is_url_only else None), "present" if mfg_date_val else ("exempt_url" if is_url_only else "missing"), _rule_src("R-05"), _rule_img("R-05")),
        _row(17, "expiry_use_by_best_before", "Expiry / Use-By / Best-Before Date", expiry_val, "present" if expiry_val else ("not_in_url_listing" if is_url_only else "missing"), "back"),
        _row(18, "mrp", "MRP & Unit Sale Price", mrp_val, "present" if mrp_val else "missing", _rule_src("R-04"), _rule_img("R-04")),
        _row(19, "consumer_care_details", "Consumer Care Details", care_val, "present" if care_val else "missing", _rule_src("R-06"), _rule_img("R-06")),
        _row(20, "storage_usage_instructions", "Storage & Usage Instructions", storage_val, "present" if storage_val else "not_detected", "back/listing"),
    ]

    meta = {
        "fssai_license_number": fssai_lic,
        "fssai_present": fssai_present,
        "batch_lot_number": batch_val,
        "expiry_value": expiry_val,
        "importer_details": importer_val,
        "country_of_origin": coo_val,
        "is_imported": is_imported,
        "storage_usage": storage_val,
    }
    return fields, meta
