import re
from typing import Any, Optional

from app.rules.food_kb import ADDED_SUGAR_KEYWORDS, PROTEIN_RDA_G

_SERVING_SIZE_RE = re.compile(
    r"(?:serving\s*size|serve\s*size|per\s*serve(?:\s*size)?)\s*[:\-(\s]*(\d+(?:\.\d+)?)\s*(g|gm|gms|grams?|ml|l)\b",
    re.IGNORECASE,
)
_SERVINGS_COUNT_RE = re.compile(
    r"(?:servings?\s*per\s*(?:pack(?:age)?|container))\s*[:\-]?\s*(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
_PER_SERVE_ONLY_HINT_RE = re.compile(
    r"\b(?:per\s*serve|per\s*serving)\b",
    re.IGNORECASE,
)
_PER_100_HINT_RE = re.compile(
    r"\bper\s*100\s*(?:g|gm|ml)\b",
    re.IGNORECASE,
)


def _extract_metric_pair(
    text: str,
    patterns: tuple[str, ...],
    per_serve_mode: bool,
    unit_hint: str = "",
) -> tuple[Optional[float], Optional[float]]:
    """Extract (per_100, per_serve) float tuple for a nutrient label."""
    for pat in patterns:
        rx = re.compile(
            rf"(?:{pat})\s*[:\-|]*\s*(?:approx\.?\s*)?(<|less\s+than)?\s*(\d+(?:\.\d+)?)\s*(?:kcal|kj|mg|g|gm|%)?(?:\s*[|/]\s*(\d+(?:\.\d+)?)\s*(?:kcal|kj|mg|g|gm|%)?)?",
            re.IGNORECASE,
        )
        m = rx.search(text)
        if not m:
            continue
        first = float(m.group(2))
        second = float(m.group(3)) if m.group(3) else None
        if second is not None:
            return first, second
        if per_serve_mode:
            return None, first
        return first, None
    return None, None


_CLAIM_SPECS: list[tuple[str, re.Pattern[str]]] = [
    ("High Protein / Rich in Protein", re.compile(r"\b(?:high\s+protein|rich\s+in\s+protein|protein[\s-]*rich)\b", re.IGNORECASE)),
    ("Low Fat", re.compile(r"\b(?:low[\s-]*fat|low\s+in\s+fat)\b", re.IGNORECASE)),
    ("Fat Free", re.compile(r"\b(?:fat[\s-]*free|zero[\s-]*fat|0%\s*fat)\b", re.IGNORECASE)),
    ("Sugar Free", re.compile(r"\b(?:sugar[\s-]*free|zero[\s-]*sugar)\b", re.IGNORECASE)),
    ("No Added Sugar", re.compile(r"\b(?:no\s+added\s+sugars?|zero\s+added\s+sugars?|unsweetened)\b", re.IGNORECASE)),
    ("High Fibre / Rich in Fibre", re.compile(r"\b(?:high\s+fib(?:re|er)|rich\s+in\s+fib(?:re|er)|fib(?:re|er)[\s-]*rich)\b", re.IGNORECASE)),
    ("Low Sodium", re.compile(r"\b(?:low[\s-]*sodium|low[\s-]*salt)\b", re.IGNORECASE)),
]


def analyze_nutrition_and_claims(
    full_text: str,
    product_name: str | None = None,
    ingredients_analysis: dict[str, Any] | None = None,
    food_sub_category: str = "general_packaged_food",
) -> dict[str, Any]:
    """Extract 12 nutritional attributes, verify arithmetic/tolerance, check exemptions & FSSAI Claims 2018."""
    text = full_text or ""
    text_low = text.lower()
    title_and_text = f"{product_name or ''} {text}"

    has_per_100 = bool(_PER_100_HINT_RE.search(text))
    has_per_serve = bool(_PER_SERVE_ONLY_HINT_RE.search(text))
    per_serve_only = has_per_serve and not has_per_100

    serving_m = _SERVING_SIZE_RE.search(text)
    serving_size_val: Optional[float] = None
    serving_unit: Optional[str] = None
    serving_size_str: Optional[str] = None
    if serving_m:
        serving_size_val = float(serving_m.group(1))
        serving_unit = serving_m.group(2).lower()
        if serving_unit in {"gm", "gms", "gram", "grams"}:
            serving_unit = "g"
        serving_size_str = f"{int(serving_size_val) if serving_size_val.is_integer() else serving_size_val} {serving_unit}"

    servings_m = _SERVINGS_COUNT_RE.search(text)
    servings_per_pack = float(servings_m.group(1)) if servings_m else None

    nutrient_defs: list[tuple[str, str, tuple[str, ...], str]] = [
        ("energy_kcal", "Energy", (r"\benergy(?:\s*\(?\s*kcal\s*\)?)?", r"\bcalories"), "kcal"),
        ("protein_g", "Protein", (r"\bprotein",), "g"),
        ("total_fat_g", "Total Fat", (r"\btotal\s+fat", r"(?<!saturated\s)(?<!trans\s)\bfat"), "g"),
        ("saturated_fat_g", "Saturated Fat", (r"\bsaturated\s+fat(?:ty\s+acids)?", r"\bsat\.?\s*fat"), "g"),
        ("trans_fat_g", "Trans Fat", (r"\btrans\s+fat(?:ty\s+acids)?",), "g"),
        ("carbohydrates_g", "Carbohydrates", (r"\btotal\s+carbohydrates?", r"\bcarbohydrates?"), "g"),
        ("total_sugars_g", "Total Sugars", (r"\btotal\s+sugars?", r"(?<!added\s)(?<!no\s)\bsugars?"), "g"),
        ("added_sugars_g", "Added Sugars", (r"\badded\s+sugars?",), "g"),
        ("dietary_fibre_g", "Dietary Fibre", (r"\bdietary\s+fib(?:re|er)", r"\bfib(?:re|er)"), "g"),
        ("sodium_mg", "Sodium", (r"\bsodium",), "mg"),
    ]

    metrics: dict[str, dict[str, Any]] = {}
    derived_from_serve = False
    detected_count = 0

    for key, label, pats, unit in nutrient_defs:
        p100, pserve = _extract_metric_pair(text, pats, per_serve_mode=per_serve_only, unit_hint=unit)
        # Check salt -> sodium fallback if sodium missing
        if key == "sodium_mg" and p100 is None and pserve is None:
            salt100, saltserve = _extract_metric_pair(text, (r"\bsalt",), per_serve_mode=per_serve_only, unit_hint="g")
            if salt100 is not None:
                p100 = round(salt100 * 400.0, 2)
            if saltserve is not None:
                pserve = round(saltserve * 400.0, 2)

        # Normalize per_serve -> per_100 when per_100 is absent and serving_size_val > 0
        item_derived = False
        if p100 is None and pserve is not None and serving_size_val and serving_size_val > 0:
            p100 = round(pserve * (100.0 / serving_size_val), 2)
            derived_from_serve = True
            item_derived = True

        if p100 is not None or pserve is not None:
            detected_count += 1

        metrics[key] = {
            "label": label,
            "unit": unit,
            "per_100": p100,
            "per_serve": pserve,
            "derived_from_serve": item_derived,
        }

    # Detect claims made anywhere on label/title
    claims_detected_names: list[str] = []
    for c_name, c_rx in _CLAIM_SPECS:
        if c_rx.search(title_and_text):
            claims_detected_names.append(c_name)

    # Check exemption under Reg 5(3)
    nutrition_exempt = False
    if food_sub_category == "tea_coffee_spices" and not claims_detected_names and detected_count == 0:
        nutrition_exempt = True

    if nutrition_exempt:
        panel_status = "exempt"
    elif detected_count >= 5:
        panel_status = "present"
    elif detected_count >= 1:
        panel_status = "partial"
    else:
        panel_status = "missing"

    # Missing mandatory core FSSAI Reg 5(3) nutrients
    core_keys = (
        ("energy_kcal", "Energy"),
        ("protein_g", "Protein"),
        ("carbohydrates_g", "Carbohydrates"),
        ("total_sugars_g", "Total Sugars"),
        ("added_sugars_g", "Added Sugars"),
        ("total_fat_g", "Total Fat"),
        ("saturated_fat_g", "Saturated Fat"),
        ("trans_fat_g", "Trans Fat"),
        ("sodium_mg", "Sodium"),
    )
    missing_mandatory_nutrients = (
        []
        if nutrition_exempt
        else [lbl for k, lbl in core_keys if metrics[k]["per_100"] is None and metrics[k]["per_serve"] is None]
    )

    # Arithmetic & Atwater energy consistency checks
    arithmetic_errors: list[str] = []
    energy = metrics["energy_kcal"]["per_100"]
    prot = metrics["protein_g"]["per_100"]
    carb = metrics["carbohydrates_g"]["per_100"]
    tfat = metrics["total_fat_g"]["per_100"]
    sfat = metrics["saturated_fat_g"]["per_100"]
    trfat = metrics["trans_fat_g"]["per_100"]
    tsug = metrics["total_sugars_g"]["per_100"]
    asug = metrics["added_sugars_g"]["per_100"]

    if asug is not None and tsug is not None and asug > tsug + 0.1:
        arithmetic_errors.append(f"Added Sugars ({asug}g) exceeds Total Sugars ({tsug}g).")
    if tsug is not None and carb is not None and tsug > carb + 0.5:
        arithmetic_errors.append(f"Total Sugars ({tsug}g) exceeds Total Carbohydrates ({carb}g).")
    if sfat is not None and tfat is not None and (sfat + (trfat or 0.0)) > tfat + 0.3:
        arithmetic_errors.append(
            f"Saturated + Trans Fat ({round(sfat + (trfat or 0.0), 2)}g) exceeds Total Fat ({tfat}g)."
        )

    atwater_warning: str | None = None
    if energy is not None and prot is not None and carb is not None and tfat is not None and energy > 0:
        est_kcal = (4.0 * prot) + (4.0 * carb) + (9.0 * tfat)
        rel_diff = abs(energy - est_kcal) / max(energy, est_kcal, 1.0)
        if rel_diff > 0.25:
            atwater_warning = (
                f"Declared energy ({energy} kcal) deviates >25% from Atwater estimate ({round(est_kcal, 1)} kcal)."
            )

    # Validate each detected claim against FSSAI Advertising & Claims Regs, 2018 Schedule I
    is_liquid = food_sub_category == "liquid_beverage" or serving_unit == "ml" or bool(re.search(r"\bper\s*100\s*ml\b", text_low))
    basis = "100 ml" if is_liquid else "100 g"
    claims_verified: list[dict[str, Any]] = []
    ing_low = ((ingredients_analysis or {}).get("raw_ingredients_text") or "").lower()

    for c_name in claims_detected_names:
        if c_name == "High Protein / Rich in Protein":
            req_g = round((0.10 if is_liquid else 0.20) * PROTEIN_RDA_G, 1)  # 5.4g liquid / 10.8g solid
            req_per_100kcal = round(0.10 * PROTEIN_RDA_G, 1)  # 5.4g per 100 kcal
            if prot is None:
                claims_verified.append(
                    {
                        "claim": c_name,
                        "status": "unverified",
                        "threshold": f">= {req_g} g per {basis} or >= {req_per_100kcal} g per 100 kcal",
                        "measured": "Protein value not detected",
                        "detail": "Protein value missing to substantiate High Protein claim.",
                    }
                )
            else:
                per_100kcal = round((prot / energy) * 100.0, 2) if (energy and energy > 0) else 0.0
                passed = prot >= req_g or (energy and energy > 0 and per_100kcal >= req_per_100kcal)
                claims_verified.append(
                    {
                        "claim": c_name,
                        "status": "pass" if passed else "fail",
                        "threshold": f">= {req_g} g per {basis} (or >= {req_per_100kcal} g / 100 kcal; RDA {PROTEIN_RDA_G}g)",
                        "measured": f"{prot} g per {basis}" + (f" ({per_100kcal} g / 100 kcal)" if per_100kcal else ""),
                        "detail": "Meets FSSAI Claims 2018 Schedule I High Protein threshold." if passed else f"Protein {prot}g/{basis} is below mandatory {req_g}g/{basis}.",
                    }
                )

        elif c_name == "Low Fat":
            limit = 1.5 if is_liquid else 3.0
            if tfat is None:
                claims_verified.append({"claim": c_name, "status": "unverified", "threshold": f"<= {limit} g per {basis}", "measured": "Total Fat not detected", "detail": "Total Fat missing."})
            else:
                passed = tfat <= limit
                claims_verified.append(
                    {
                        "claim": c_name,
                        "status": "pass" if passed else "fail",
                        "threshold": f"<= {limit} g per {basis}",
                        "measured": f"{tfat} g per {basis}",
                        "detail": "Meets Schedule I Low Fat limit." if passed else f"Total Fat {tfat}g exceeds <= {limit}g/{basis} limit.",
                    }
                )

        elif c_name == "Fat Free":
            limit = 0.5
            if tfat is None:
                claims_verified.append({"claim": c_name, "status": "unverified", "threshold": f"<= {limit} g per {basis}", "measured": "Total Fat not detected", "detail": "Total Fat missing."})
            else:
                passed = tfat <= limit
                claims_verified.append(
                    {
                        "claim": c_name,
                        "status": "pass" if passed else "fail",
                        "threshold": f"<= {limit} g per {basis}",
                        "measured": f"{tfat} g per {basis}",
                        "detail": "Meets Schedule I Fat Free limit." if passed else f"Total Fat {tfat}g exceeds <= 0.5g/{basis} Fat Free limit.",
                    }
                )

        elif c_name == "Sugar Free":
            limit = 0.5
            if tsug is None:
                claims_verified.append({"claim": c_name, "status": "unverified", "threshold": f"<= {limit} g sugars per {basis}", "measured": "Total Sugars not detected", "detail": "Total Sugars missing."})
            else:
                passed = tsug <= limit
                claims_verified.append(
                    {
                        "claim": c_name,
                        "status": "pass" if passed else "fail",
                        "threshold": f"<= {limit} g sugars per {basis}",
                        "measured": f"{tsug} g per {basis}",
                        "detail": "Meets Schedule I Sugar Free threshold." if passed else f"Declared sugars {tsug}g/{basis} exceeds 0.5g Sugar Free cap.",
                    }
                )

        elif c_name == "No Added Sugar":
            added_ing = [kw for kw in ADDED_SUGAR_KEYWORDS if re.search(rf"\b{re.escape(kw)}\b", ing_low)]
            has_nonzero_added_sugars = asug is not None and asug > 0.5
            if added_ing or has_nonzero_added_sugars:
                claims_verified.append(
                    {
                        "claim": c_name,
                        "status": "fail",
                        "threshold": "Added Sugars <= 0.5g & no added mono/disaccharides/syrups/honey in ingredients",
                        "measured": f"Added Sugars: {asug if asug is not None else 'N/A'}g; Sweetener ingredients: {', '.join(added_ing) or 'none'}",
                        "detail": "Violates No Added Sugar condition under FSSAI Claims 2018.",
                    }
                )
            elif asug is not None or ing_low:
                claims_verified.append(
                    {
                        "claim": c_name,
                        "status": "pass",
                        "threshold": "0g Added Sugars & no added sugars in ingredients",
                        "measured": f"Added Sugars: {asug if asug is not None else 0.0}g",
                        "detail": "No added sugars detected in nutrient panel or ingredients list.",
                    }
                )
            else:
                claims_verified.append({"claim": c_name, "status": "unverified", "threshold": "0g Added Sugars & no sugar ingredients", "measured": "Not declared", "detail": "Added Sugars / ingredients missing."})

        elif c_name == "High Fibre / Rich in Fibre":
            fib = metrics["dietary_fibre_g"]["per_100"]
            if fib is None:
                claims_verified.append({"claim": c_name, "status": "unverified", "threshold": ">= 6.0 g / 100 g (or >= 3.0 g / 100 kcal)", "measured": "Dietary Fibre not detected", "detail": "Dietary Fibre line missing."})
            else:
                per_kcal_fib = round((fib / energy) * 100.0, 2) if (energy and energy > 0) else 0.0
                passed = fib >= 6.0 or (is_liquid and energy and energy > 0 and per_kcal_fib >= 3.0)
                claims_verified.append(
                    {
                        "claim": c_name,
                        "status": "pass" if passed else "fail",
                        "threshold": ">= 6.0 g / 100 g (or >= 3.0 g / 100 kcal)",
                        "measured": f"{fib} g per {basis}",
                        "detail": "Meets Schedule I High Fibre threshold." if passed else f"Dietary Fibre {fib}g below mandatory 6g/100g threshold.",
                    }
                )

        elif c_name == "Low Sodium":
            sod = metrics["sodium_mg"]["per_100"]
            if sod is None:
                claims_verified.append({"claim": c_name, "status": "unverified", "threshold": f"<= 120 mg per {basis}", "measured": "Sodium not detected", "detail": "Sodium line missing."})
            else:
                passed = sod <= 120.0
                claims_verified.append(
                    {
                        "claim": c_name,
                        "status": "pass" if passed else "fail",
                        "threshold": f"<= 120 mg per {basis}",
                        "measured": f"{sod} mg per {basis}",
                        "detail": "Meets Schedule I Low Sodium (<= 120 mg/100g) limit." if passed else f"Sodium {sod}mg exceeds 120mg Low Sodium cap.",
                    }
                )

    nutraceutical_checks: dict[str, bool] | None = None
    if food_sub_category == "supplement_nutraceutical":
        nutraceutical_checks = {
            "not_for_medicinal_use": bool(re.search(r"not\s+for\s+medicinal\s+use", text_low)),
            "recommended_usage_warning": bool(re.search(r"(?:not\s+to\s+exceed.*recommended.*usage|recommended\s+(?:daily\s+)?(?:usage|dosage))", text_low)),
            "store_out_of_reach_of_children": bool(re.search(r"(?:out\s+of\s+reach\s+of\s+children|keep\s+away\s+from\s+children)", text_low)),
            "rda_pct_declared": bool(re.search(r"%\s*rda|\brda\b", text_low)),
        }

    return {
        "panel_status": panel_status,
        "nutrition_exempt": nutrition_exempt,
        "is_liquid": is_liquid,
        "derived_from_serve": derived_from_serve,
        "serving_size": serving_size_str,
        "serving_size_value": serving_size_val,
        "serving_size_unit": serving_unit,
        "servings_per_package": servings_per_pack,
        "metrics": metrics,
        "missing_mandatory_nutrients": missing_mandatory_nutrients,
        "arithmetic_errors": arithmetic_errors,
        "atwater_warning": atwater_warning,
        "claims_verified": claims_verified,
        "nutraceutical_checks": nutraceutical_checks,
    }
