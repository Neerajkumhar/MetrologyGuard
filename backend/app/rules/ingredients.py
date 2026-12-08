import re
from typing import Any

from app.rules.food_kb import (
    ADDED_SUGAR_KEYWORDS,
    ALLERGEN_GROUPS,
    ARTIFICIAL_SWEETENERS,
    COMMON_ADDITIVES,
    EMPHASIZED_CHARACTERIZING_INGREDIENTS,
    FUNCTIONAL_CLASS_KEYWORDS,
    INS_CODE_RE,
    INS_NUMBER_LOOKUP,
    NON_VEG_INGREDIENT_KEYWORDS,
    PERMITTED_SYNTHETIC_COLOURS,
    PRESERVATIVES,
    PROHIBITED_COLOURS,
)

_ING_HEADER_RE = re.compile(
    r"(?:ingredients?\s*(?:list)?\s*[:\-]|made\s+(?:exclusively\s+)?from\s*[:\-])\s*",
    re.IGNORECASE,
)
_ING_STOP_RE = re.compile(
    r"(?:\b(?:allergen\s*(?:advice|info(?:rmation)?|declaration)?|contains\s+(?:wheat|milk|soy|nuts|egg|artificial\s+sweetener)|nutrition(?:al)?\s*(?:facts?|info(?:rmation)?|value)|manufactured\s+by|marketed\s+by|packed\s+by|net\s*(?:wt|weight|qty|quantity|vol)|mrp|batch\s*(?:no)?|best\s+before|use\s+by|storage|directions\s+for\s+use|fssai)\b)",
    re.IGNORECASE,
)
_PCT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")
_EXPLICIT_ALLERGEN_RE = re.compile(
    r"(?:(?:allergen\s*(?:advice|info(?:rmation)?|warning|declaration)?\s*[:\-]|may\s+contain\s*[:\-]?)[^.\n]*|contains\s+(?:permitted|added|wheat|gluten|milk|dairy|soy|soya|peanut|nut|egg|fish|crustacean|sulphite|sulfite|mustard|sesame)[^.\n]*)",
    re.IGNORECASE,
)


def extract_ingredients_block(full_text: str) -> str | None:
    """Locate and clean the ingredients section from OCR/listing text."""
    if not full_text:
        return None
    m = _ING_HEADER_RE.search(full_text)
    if not m:
        return None
    tail = full_text[m.end() :]
    stop_m = _ING_STOP_RE.search(tail)
    block = tail[: stop_m.start()] if stop_m else tail[:700]
    cleaned = re.sub(r"\s+", " ", block).strip(" .,:;-")
    return cleaned or None


def split_top_level_ingredients(block: str) -> list[str]:
    """Split an ingredient string by comma/semicolon while keeping parenthesized sub-lists intact."""
    parts: list[str] = []
    current: list[str] = []
    depth = 0
    for ch in block:
        if ch in "([":
            depth += 1
            current.append(ch)
        elif ch in ")]":
            depth = max(0, depth - 1)
            current.append(ch)
        elif ch in ",;" and depth == 0:
            token = "".join(current).strip(" .")
            if token:
                parts.append(token)
            current = []
        else:
            current.append(ch)
    last = "".join(current).strip(" .")
    if last:
        parts.append(last)
    return parts


def _detect_word_token(haystack: str, needle: str) -> bool:
    return bool(re.search(rf"\b{re.escape(needle)}\b", haystack, re.IGNORECASE))


def analyze_ingredients(
    full_text: str,
    product_name: str | None = None,
    food_sub_category: str = "general_packaged_food",
    veg_symbol_status: str = "not_detected",
) -> dict[str, Any]:
    """Run deterministic FSSAI Ingredient, QUID, Additive, Allergen & Claim conflict verification."""
    text = full_text or ""
    text_low = text.lower()
    raw_block = extract_ingredients_block(text)

    single_ingredient_exempt = False
    if not raw_block and food_sub_category == "tea_coffee_spices":
        # Pure single spice / loose leaf tea / whole coffee beans exempt under Reg 5(2)
        if re.search(r"\b(?:100%\s*pure|whole|single\s*origin|tea|turmeric|chilli|cumin|pepper|coffee)\b", f"{product_name or ''} {text_low}", re.IGNORECASE):
            single_ingredient_exempt = True

    items: list[dict[str, Any]] = []
    tokens = split_top_level_ingredients(raw_block) if raw_block else []

    for idx, tok in enumerate(tokens, start=1):
        # Extract percentage belonging to top-level item (prefer outer percentage if nested)
        pct_matches = _PCT_RE.findall(tok)
        pct_val = float(pct_matches[0]) if pct_matches else None
        clean_name = _PCT_RE.sub("", tok).strip(" ()-")
        items.append(
            {
                "rank": idx,
                "raw": tok,
                "name": clean_name or tok,
                "percentage": pct_val,
            }
        )

    # 1. Ordering check across consecutive declared percentages
    with_pct = [it for it in items if it["percentage"] is not None]
    ordering_violations: list[str] = []
    for prev, curr in zip(with_pct, with_pct[1:]):
        if curr["percentage"] > prev["percentage"]:
            ordering_violations.append(
                f"#{curr['rank']} '{curr['name']}' ({curr['percentage']}%) appears after lower #{prev['rank']} '{prev['name']}' ({prev['percentage']}%)"
            )

    if not raw_block:
        ordering_status = "exempt" if single_ingredient_exempt else "missing"
    elif len(with_pct) >= 2:
        ordering_status = "fail" if ordering_violations else "pass"
    else:
        ordering_status = "unverifiable_no_pct"

    # 2. Complete vs partial percentage sum check
    pct_sum = round(sum(it["percentage"] for it in with_pct), 2) if with_pct else None
    all_have_pct = bool(items) and len(with_pct) == len(items)
    if pct_sum is None:
        percentage_sum_status = "not_declared"
    elif all_have_pct:
        if 95.0 <= pct_sum <= 105.0:
            percentage_sum_status = "pass"
        else:
            percentage_sum_status = "fail"
    else:
        percentage_sum_status = "fail" if pct_sum > 102.0 else "partial_declared"

    # 3. QUID check for characterizing ingredients emphasized in product name
    title_low = (product_name or "").lower()
    quid_required: list[str] = []
    quid_missing: list[str] = []
    if raw_block and not single_ingredient_exempt:
        ing_low = raw_block.lower()
        for char_kw in EMPHASIZED_CHARACTERIZING_INGREDIENTS:
            if _detect_word_token(title_low, char_kw) and not re.search(rf"\b{re.escape(char_kw)}\s+flavou?r", title_low):
                quid_required.append(char_kw)
                # Check if ingredient matches and has a percentage attached
                matched_item = next((it for it in items if char_kw in it["raw"].lower()), None)
                if matched_item and matched_item["percentage"] is None:
                    quid_missing.append(char_kw)

    # 4. Additives, Synthetic/Prohibited Colours, Sweeteners, Preservatives
    scan_target = raw_block or text
    scan_low = scan_target.lower()
    additives_detected: list[dict[str, Any]] = []
    colours_detected: list[dict[str, Any]] = []
    sweeteners_detected: list[dict[str, Any]] = []
    preservatives_detected: list[dict[str, Any]] = []
    seen_additives: set[str] = set()

    # Check prohibited colours anywhere in ingredients/label text
    for bad_dye, reason in PROHIBITED_COLOURS.items():
        if bad_dye in text_low:
            colours_detected.append(
                {
                    "name": bad_dye.title(),
                    "ins": "PROHIBITED",
                    "type": "Non-Permitted Synthetic Dye",
                    "status": "prohibited",
                    "details": reason,
                }
            )

    # Check 8 permitted synthetic colours by name
    for kw, info in PERMITTED_SYNTHETIC_COLOURS.items():
        if kw in scan_low:
            key = f"ins-{info['ins']}"
            if key not in seen_additives:
                seen_additives.add(key)
                c_status = (
                    "prohibited_in_category"
                    if food_sub_category == "tea_coffee_spices"
                    else "permitted_with_limit"
                )
                entry = {
                    "name": info["name"],
                    "ins": info["ins"],
                    "type": "Permitted Synthetic Colour",
                    "status": c_status,
                    "details": info["limit"],
                }
                colours_detected.append(entry)
                additives_detected.append(entry)

    # Check sweeteners by name
    for kw, info in ARTIFICIAL_SWEETENERS.items():
        if _detect_word_token(scan_low, kw):
            key = f"ins-{info['ins']}"
            if key not in seen_additives:
                seen_additives.add(key)
                has_decl = "contains artificial sweetener" in text_low or info["name"].lower().split()[0] in text_low
                has_pku = info["ins"] != "951" or "phenylketonuric" in text_low
                s_entry = {
                    "name": info["name"],
                    "ins": info["ins"],
                    "warning_present": bool(has_decl and has_pku),
                    "required_warning": (
                        "CONTAINS ASPARTAME + 'NOT RECOMMENDED FOR PHENYLKETONURICS'"
                        if info["ins"] == "951"
                        else f"Rectangular-box declaration: 'CONTAINS {info['name'].upper()}'"
                    ),
                }
                sweeteners_detected.append(s_entry)
                additives_detected.append(
                    {
                        "name": info["name"],
                        "ins": info["ins"],
                        "type": "Artificial Sweetener",
                        "status": "pass" if s_entry["warning_present"] else "warning_missing",
                        "details": s_entry["required_warning"],
                    }
                )

    # Check preservatives by name
    for kw, info in PRESERVATIVES.items():
        if kw in scan_low:
            key = f"ins-{info['ins']}"
            if key not in seen_additives:
                seen_additives.add(key)
                p_entry = {"name": info["name"], "ins": info["ins"], "type": "Preservative", "status": "permitted_with_limit"}
                preservatives_detected.append(p_entry)
                additives_detected.append(p_entry)

    # Check common additives by name
    for kw, info in COMMON_ADDITIVES.items():
        if _detect_word_token(scan_low, kw):
            key = f"ins-{info['ins']}"
            if key not in seen_additives:
                seen_additives.add(key)
                entry = {"name": info["name"], "ins": info["ins"], "type": info["cls"], "status": "permitted"}
                if "colour" in info["cls"].lower():
                    colours_detected.append({**entry, "details": "Natural / permitted food colour"})
                additives_detected.append(entry)

    # Check INS/E codes directly
    has_functional_class = any(fc in scan_low for fc in FUNCTIONAL_CLASS_KEYWORDS)
    bare_ins_missing_class: list[str] = []
    for ins_match in INS_CODE_RE.finditer(scan_target):
        code = ins_match.group(1).lower()
        key = f"ins-{code}"
        meta = INS_NUMBER_LOOKUP.get(code)
        if not has_functional_class:
            bare_ins_missing_class.append(f"INS {code.upper()}")
        if key not in seen_additives:
            seen_additives.add(key)
            name, cls, st = meta if meta else (f"Additive INS {code.upper()}", "Food Additive", "permitted")
            entry = {"name": name, "ins": code.upper(), "type": cls, "status": st}
            additives_detected.append(entry)
            if "colour" in cls.lower():
                colours_detected.append({**entry, "details": f"{cls} (FSSAI Additives 2011)"})
            if "preservative" in cls.lower():
                preservatives_detected.append(entry)
            if "sweetener" in cls.lower():
                has_pku = code != "951" or "phenylketonuric" in text_low
                has_decl = "sweetener" in text_low
                sweeteners_detected.append(
                    {
                        "name": name,
                        "ins": code.upper(),
                        "warning_present": bool(has_decl and has_pku),
                        "required_warning": (
                            "NOT RECOMMENDED FOR PHENYLKETONURICS" if code == "951" else f"CONTAINS {name.upper()}"
                        ),
                    }
                )

    # 5. Allergen verification (FSSAI Reg 5(2)(c))
    allergen_target_low = (raw_block or "").lower()
    inferred_allergens: list[str] = []
    for group_name, kws in ALLERGEN_GROUPS.items():
        if any(_detect_word_token(allergen_target_low, kw) for kw in kws):
            inferred_allergens.append(group_name)

    explicit_allergen_matches = [m.group(0).strip() for m in _EXPLICIT_ALLERGEN_RE.finditer(text)]
    explicit_allergen_str = " | ".join(explicit_allergen_matches) if explicit_allergen_matches else None
    missing_allergen_declarations: list[str] = []
    if inferred_allergens:
        exp_low = (explicit_allergen_str or "").lower()
        for grp in inferred_allergens:
            kws = ALLERGEN_GROUPS[grp]
            if not explicit_allergen_str or not (
                any(_detect_word_token(exp_low, kw) for kw in kws)
                or grp.split()[0].lower().rstrip("s") in exp_low
            ):
                missing_allergen_declarations.append(grp)

    # 6. Ingredient vs. Claim Consistency Audit
    claim_conflicts: list[dict[str, str]] = []
    claim_haystack = f"{product_name or ''} {text}".lower()

    if re.search(r"\b(?:no\s+added\s+sugar|zero\s+added\s+sugar|unsweetened|sugar\s*free)\b", claim_haystack):
        found_sugars = [kw for kw in ADDED_SUGAR_KEYWORDS if _detect_word_token(allergen_target_low, kw)]
        if found_sugars:
            claim_conflicts.append(
                {
                    "claim": "No Added Sugar / Sugar Free",
                    "conflict": f"Ingredients contain sweetening sugar(s): {', '.join(found_sugars)}",
                    "severity": "critical",
                }
            )

    if re.search(r"\b(?:100%\s*veg(?:etarian)?|pure\s*veg(?:etarian)?|vegetarian)\b", claim_haystack) or veg_symbol_status == "veg":
        found_nonveg = [kw for kw in NON_VEG_INGREDIENT_KEYWORDS if _detect_word_token(allergen_target_low, kw)]
        if found_nonveg:
            claim_conflicts.append(
                {
                    "claim": "Vegetarian Declaration / Green Symbol",
                    "conflict": f"Animal-origin ingredient found: {', '.join(found_nonveg)}",
                    "severity": "critical",
                }
            )

    if re.search(r"\b(?:no\s+preservatives|preservative\s*free|no\s+added\s+preservatives)\b", claim_haystack) and preservatives_detected:
        claim_conflicts.append(
            {
                "claim": "No Preservatives / Preservative Free",
                "conflict": f"Preservative(s) declared in ingredients: {', '.join(p['name'] for p in preservatives_detected)}",
                "severity": "critical",
            }
        )

    if re.search(r"\b(?:no\s+artificial\s+colou?rs?|no\s+synthetic\s+colou?rs?)\b", claim_haystack):
        syn_cols = [c["name"] for c in colours_detected if "synthetic" in c.get("type", "").lower() or c["status"] == "prohibited"]
        if syn_cols:
            claim_conflicts.append(
                {
                    "claim": "No Artificial / Synthetic Colours",
                    "conflict": f"Synthetic colour(s) found: {', '.join(syn_cols)}",
                    "severity": "critical",
                }
            )

    if re.search(r"\bcaffeine[\s-]*free\b", claim_haystack) and any(_detect_word_token(allergen_target_low, ckw) for ckw in ("caffeine", "coffee", "guarana", "cola nut")):
        claim_conflicts.append(
            {
                "claim": "Caffeine Free",
                "conflict": "Caffeinated ingredient detected in ingredients list",
                "severity": "critical",
            }
        )

    return {
        "raw_ingredients_text": raw_block,
        "single_ingredient_exempt": single_ingredient_exempt,
        "items": items,
        "ordering_status": ordering_status,
        "ordering_violations": ordering_violations,
        "percentage_sum": pct_sum,
        "percentage_sum_status": percentage_sum_status,
        "quid_required_ingredients": quid_required,
        "quid_missing_ingredients": quid_missing,
        "additives_detected": additives_detected,
        "colours_detected": colours_detected,
        "sweeteners_detected": sweeteners_detected,
        "preservatives_detected": preservatives_detected,
        "bare_ins_missing_class": bare_ins_missing_class,
        "inferred_allergens": inferred_allergens,
        "explicit_allergen_declaration": explicit_allergen_str,
        "missing_allergen_declarations": missing_allergen_declarations,
        "claim_conflicts": claim_conflicts,
    }
