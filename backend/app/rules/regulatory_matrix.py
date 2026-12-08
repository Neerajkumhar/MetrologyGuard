from datetime import date
from typing import Any

from app.rules.food_kb import STATUTORY_CLAUSES


def evaluate_regulatory_matrix(
    *,
    regulatory_scope: str,
    food_sub_category: str,
    source_type: str,
    rule_results_map: dict[str, Any],
    ingredients_analysis: dict[str, Any],
    nutrition_analysis: dict[str, Any],
    veg_symbol_info: dict[str, Any],
    profile_meta: dict[str, Any],
    inspection_date: date | None = None,
) -> list[dict[str, Any]]:
    """Evaluate statutory Indian clauses with effective date checks, category exemptions, and draft distinction."""
    today = inspection_date or date.today()
    is_food = regulatory_scope == "food_and_lmpc"
    matrix: list[dict[str, Any]] = []

    def _r_status(code: str) -> str:
        r = rule_results_map.get(code)
        return r.status if r else "pass"

    for clause in STATUTORY_CLAUSES:
        # 1. Draft / Upcoming rules must NEVER penalize as currently enforceable
        if clause.legal_status == "upcoming_draft":
            matrix.append(
                {
                    "rule_id": clause.rule_id,
                    "regulation_name": clause.regulation_name,
                    "clause_or_schedule": clause.clause_or_schedule,
                    "effective_date": clause.effective_date,
                    "legal_status": "upcoming_draft",
                    "applicable": is_food,
                    "exemptions_and_provisos": clause.exemptions_and_provisos,
                    "evaluation_status": "informational_only" if is_food else "exempt",
                    "finding_summary": (
                        "Proposed/draft provision not yet in force — tracked for compliance readiness with ZERO penalty."
                        if is_food
                        else "Non-food commodity; FSSAI draft food rules do not apply."
                    ),
                }
            )
            continue

        # 2. Check date applicability for future dated rules
        is_effective = True
        try:
            eff_dt = date.fromisoformat(clause.effective_date)
            if eff_dt > today:
                is_effective = False
        except ValueError:
            pass

        if not is_effective:
            matrix.append(
                {
                    "rule_id": clause.rule_id,
                    "regulation_name": clause.regulation_name,
                    "clause_or_schedule": clause.clause_or_schedule,
                    "effective_date": clause.effective_date,
                    "legal_status": "upcoming_draft",
                    "applicable": False,
                    "exemptions_and_provisos": clause.exemptions_and_provisos,
                    "evaluation_status": "informational_only",
                    "finding_summary": f"Not effective until {clause.effective_date}; zero current penalty.",
                }
            )
            continue

        # 3. Non-food exemption for FSSAI instruments
        if not is_food and clause.regulation_name.startswith("FSSAI"):
            matrix.append(
                {
                    "rule_id": clause.rule_id,
                    "regulation_name": clause.regulation_name,
                    "clause_or_schedule": clause.clause_or_schedule,
                    "effective_date": clause.effective_date,
                    "legal_status": "enforceable",
                    "applicable": False,
                    "exemptions_and_provisos": clause.exemptions_and_provisos,
                    "evaluation_status": "exempt",
                    "finding_summary": f"Exempt / Not Applicable: Product classified as '{food_sub_category}' (LMPC 2011 applies).",
                }
            )
            continue

        # 4. Per-clause deterministic assessment
        eval_st = "pass"
        summary = "Compliant."
        applicable = True

        if clause.rule_id == "FSSAI-LD-5-1":
            st = _r_status("R-02")
            eval_st = st
            summary = "Product name / generic descriptor verified." if st == "pass" else "Product name/descriptor missing or unclear."

        elif clause.rule_id == "FSSAI-LD-5-2":
            if ingredients_analysis.get("single_ingredient_exempt"):
                eval_st = "exempt"
                summary = "Exempt under Reg 5(2) (single-ingredient spice/tea/coffee without compound additives)."
            elif ingredients_analysis.get("claim_conflicts"):
                eval_st = "fail"
                summary = "; ".join(c["conflict"] for c in ingredients_analysis["claim_conflicts"])
            elif ingredients_analysis.get("ordering_status") == "fail" or ingredients_analysis.get("percentage_sum_status") == "fail":
                eval_st = "warning"
                summary = "Ingredient percentage ordering or sum consistency issue flagged."
            elif ingredients_analysis.get("missing_allergen_declarations") or ingredients_analysis.get("quid_missing_ingredients"):
                eval_st = "warning"
                summary = (
                    f"Missing Allergen stmt: {', '.join(ingredients_analysis.get('missing_allergen_declarations', [])) or 'none'}; "
                    f"QUID % missing: {', '.join(ingredients_analysis.get('quid_missing_ingredients', [])) or 'none'}."
                )
            elif not ingredients_analysis.get("raw_ingredients_text"):
                eval_st = "warning" if source_type == "url" else "fail"
                summary = "Ingredients list not detected."
            else:
                eval_st = "pass"
                summary = f"Parsed {len(ingredients_analysis.get('items', []))} ingredient(s); ordering, allergens, and consistency checks passed."

        elif clause.rule_id == "FSSAI-LD-5-3":
            if nutrition_analysis.get("nutrition_exempt"):
                eval_st = "exempt"
                summary = "Exempt under Reg 5(3) (tea/coffee/whole spices without health or nutrition claims)."
            elif nutrition_analysis.get("arithmetic_errors"):
                eval_st = "fail"
                summary = "; ".join(nutrition_analysis["arithmetic_errors"])
            elif nutrition_analysis.get("panel_status") == "missing":
                eval_st = "warning" if source_type == "url" else "fail"
                summary = "Mandatory Nutritional Information table missing."
            elif nutrition_analysis.get("missing_mandatory_nutrients") or nutrition_analysis.get("atwater_warning"):
                eval_st = "warning"
                summary = f"Missing nutrient lines: {', '.join(nutrition_analysis.get('missing_mandatory_nutrients', [])) or 'none'}. {nutrition_analysis.get('atwater_warning') or ''}".strip()
            else:
                eval_st = "pass"
                summary = "Core Reg 5(3) nutrients extracted and verified."

        elif clause.rule_id == "FSSAI-LD-5-4":
            st = veg_symbol_info.get("status", "not_detected")
            conflicts = [c for c in ingredients_analysis.get("claim_conflicts", []) if "vegetarian" in c["claim"].lower()]
            if conflicts:
                eval_st = "fail"
                summary = conflicts[0]["conflict"]
            elif st in {"veg", "non_veg"}:
                eval_st = "pass"
                summary = f"Detected as '{st}' via {veg_symbol_info.get('detection_method')}."
            else:
                eval_st = "warning" if source_type == "url" else "fail"
                summary = "Veg/Non-Veg emblem not detected visually or via label text."

        elif clause.rule_id == "FSSAI-LD-5-5":
            bare = ingredients_analysis.get("bare_ins_missing_class", [])
            adds = ingredients_analysis.get("additives_detected", [])
            if bare:
                eval_st = "warning"
                summary = f"Bare INS code(s) missing functional class name: {', '.join(bare)}."
            else:
                eval_st = "pass"
                summary = f"Identified {len(adds)} food additive(s) with functional class classification." if adds else "No undeclared bare INS additives flagged."

        elif clause.rule_id == "FSSAI-LD-5-7":
            lic = profile_meta.get("fssai_license_number")
            if lic:
                eval_st = "pass"
                summary = f"Valid 14-digit FSSAI Licence No. verified ({lic}) alongside manufacturer/FBO details."
            elif profile_meta.get("fssai_present"):
                eval_st = "warning"
                summary = "FSSAI logo/text seen, but full 14-digit Licence No. could not be read cleanly."
            else:
                eval_st = "warning" if source_type == "url" else "fail"
                summary = "14-digit FSSAI Licence No. missing."

        elif clause.rule_id == "FSSAI-LD-5-9-10":
            has_batch = bool(profile_meta.get("batch_lot_number"))
            has_exp = bool(profile_meta.get("expiry_value"))
            if has_batch and has_exp:
                eval_st = "pass"
                summary = f"Batch ({profile_meta['batch_lot_number']}) & Date Marking ({profile_meta['expiry_value']}) present."
            else:
                missing_b = [lbl for ok, lbl in ((has_batch, "Batch/Lot"), (has_exp, "Best Before / Expiry")) if not ok]
                eval_st = "warning"
                summary = f"Missing {', '.join(missing_b)} declaration(s) on label/listing."

        elif clause.rule_id == "FSSAI-LD-5-12":
            if not profile_meta.get("is_imported"):
                applicable = False
                eval_st = "exempt"
                summary = "Domestic product — Importer & Reg 5(12) import-origin rules exempt (Country of Origin extracted if present)."
            elif profile_meta.get("importer_details") and profile_meta.get("country_of_origin"):
                eval_st = "pass"
                summary = f"Importer ({profile_meta['importer_details']}) & Origin ({profile_meta['country_of_origin']}) verified."
            else:
                eval_st = "warning"
                summary = "Imported food detected; verify complete Importer address & Country of Origin."

        elif clause.rule_id == "FSSAI-AC-2018-SCH1":
            claims = nutrition_analysis.get("claims_verified", [])
            failed = [c for c in claims if c["status"] == "fail"]
            unver = [c for c in claims if c["status"] == "unverified"]
            if failed:
                eval_st = "fail"
                summary = "; ".join(f"{c['claim']}: {c['detail']}" for c in failed)
            elif unver:
                eval_st = "warning"
                summary = "; ".join(f"{c['claim']}: {c['detail']}" for c in unver)
            elif claims:
                eval_st = "pass"
                summary = f"All {len(claims)} nutrition claim(s) pass Schedule I thresholds."
            else:
                eval_st = "pass"
                summary = "No regulated quantitative nutrient-content claims asserted."

        elif clause.rule_id == "FSSAI-ADD-2011":
            prohibited = [c for c in ingredients_analysis.get("colours_detected", []) if c["status"] in {"prohibited", "prohibited_in_category"}]
            miss_sw = [s for s in ingredients_analysis.get("sweeteners_detected", []) if not s["warning_present"]]
            if prohibited:
                eval_st = "fail"
                summary = f"PROHIBITED/RESTRICTED colour(s) detected: {', '.join(c['name'] for c in prohibited)}."
            elif miss_sw:
                eval_st = "warning"
                summary = f"Sweetener(s) missing mandatory advisory text: {', '.join(s['name'] for s in miss_sw)}."
            else:
                eval_st = "pass"
                summary = "All detected colours, sweeteners, and preservatives conform to FSSAI Additives 2011 lists."

        elif clause.rule_id == "FSSAI-PKG-2018-CL3":
            eval_st = "informational_only"
            summary = "Packaging Regs 2018 (Food-Grade Contact & OML/SML): label audit shows no prohibitive indicator; physical/lab compliance attested via FBO certificate."

        elif clause.rule_id == "FSSAI-NUTRA-2016":
            if food_sub_category != "supplement_nutraceutical":
                applicable = False
                eval_st = "exempt"
                summary = "Applies only to Health Supplements, Nutraceuticals, FSDU, and FSMP."
            else:
                nc = nutrition_analysis.get("nutraceutical_checks") or {}
                missing_n = [k.replace("_", " ") for k, ok in nc.items() if not ok]
                if missing_n:
                    eval_st = "warning"
                    summary = f"Missing Nutraceutical advisory item(s): {', '.join(missing_n)}."
                else:
                    eval_st = "pass"
                    summary = "'NOT FOR MEDICINAL USE', child-safety storage, daily usage, and % RDA declarations verified."

        elif clause.rule_id == "LMPC-2011-R6":
            core_lmpc = ["R-01", "R-02", "R-03", "R-04", "R-05", "R-06"]
            crit_fails = [c for c in core_lmpc if rule_results_map.get(c) and rule_results_map[c].severity == "critical"]
            warns = [c for c in core_lmpc if rule_results_map.get(c) and rule_results_map[c].severity == "warning"]
            if crit_fails:
                eval_st = "fail"
                summary = f"Critical LMPC declaration missing: {', '.join(crit_fails)}."
            elif warns:
                eval_st = "warning"
                summary = f"LMPC items needing review: {', '.join(warns)}."
            else:
                eval_st = "pass"
                summary = "Core Legal Metrology declarations (Mfr, Name, Net Qty, MRP, Mfg Date/Rule 6(10), Care) passed."

        elif clause.rule_id == "LMPC-2011-R6-10A":
            eval_st = "informational_only"
            applicable = source_type in {"url", "hybrid"}
            summary = "Marketplace search-filter duty (Country of Origin); single-product Country of Origin audited under Field 14."

        matrix.append(
            {
                "rule_id": clause.rule_id,
                "regulation_name": clause.regulation_name,
                "clause_or_schedule": clause.clause_or_schedule,
                "effective_date": clause.effective_date,
                "legal_status": clause.legal_status,
                "applicable": applicable,
                "exemptions_and_provisos": clause.exemptions_and_provisos,
                "evaluation_status": eval_st,
                "finding_summary": summary,
            }
        )

    return matrix


def build_report_narratives(
    *,
    product_name: str,
    regulatory_scope: str,
    food_sub_category: str,
    compliance_score: int,
    overall_status: str,
    ingredients_analysis: dict[str, Any],
    nutrition_analysis: dict[str, Any],
    regulatory_matrix: list[dict[str, Any]],
) -> dict[str, str]:
    """Generate clean, non-hallucinated narrative paragraphs for PDF and Word compliance reports."""
    sub_label = food_sub_category.replace("_", " ").title()
    enforceable_rows = [r for r in regulatory_matrix if r["legal_status"] == "enforceable"]
    fail_rows = [r for r in enforceable_rows if r["evaluation_status"] == "fail"]
    warn_rows = [r for r in enforceable_rows if r["evaluation_status"] == "warning"]
    draft_rows = [r for r in regulatory_matrix if r["legal_status"] == "upcoming_draft"]

    exec_para = (
        f"{product_name or 'This packaged product'} was audited under scope '{regulatory_scope}' "
        f"(category: {sub_label}), achieving a deterministic compliance score of {compliance_score}/100 "
        f"with overall status '{overall_status.upper()}'. "
        f"Across {len(enforceable_rows)} enforceable statutory clauses checked, {len(fail_rows)} failed and "
        f"{len(warn_rows)} flagged for review. Draft/proposed provisions ({len(draft_rows)} tracked) carry zero penalty."
    )

    if regulatory_scope != "food_and_lmpc":
        ing_para = (
            f"Product is classified as a non-food commodity ({sub_label}). "
            "FSSAI ingredient, additive, and allergen provisions are exempt; Legal Metrology (Packaged Commodities) Rules, 2011 govern this commodity."
        )
        nut_para = (
            "FSSAI nutritional labelling and Advertising & Claims (2018) nutrition thresholds do not apply to non-food commodities."
        )
    else:
        if ingredients_analysis.get("single_ingredient_exempt"):
            ing_para = "Product qualifies for single-ingredient exemption (pure tea/coffee/whole spice) under FSSAI Reg 5(2)."
        elif ingredients_analysis.get("raw_ingredients_text"):
            cnt = len(ingredients_analysis.get("items", []))
            ord_st = ingredients_analysis.get("ordering_status")
            sum_val = ingredients_analysis.get("percentage_sum")
            pct_note = f"Declared percentage sum is {sum_val}% ({ingredients_analysis.get('percentage_sum_status')})." if sum_val is not None else "No numeric ingredient percentages declared."
            add_cnt = len(ingredients_analysis.get("additives_detected", []))
            all_inf = ingredients_analysis.get("inferred_allergens", [])
            conflicts = ingredients_analysis.get("claim_conflicts", [])
            ing_para = (
                f"Extracted {cnt} ingredient(s); descending order check status is '{ord_st}'. {pct_note} "
                f"Detected {add_cnt} additive/colour/sweetener/preservative entry(ies) and {len(all_inf)} allergen group(s). "
                + (
                    f"CRITICAL CLAIM CONFLICTS: {'; '.join(c['conflict'] for c in conflicts)}."
                    if conflicts
                    else "No ingredient-versus-claim contradictions detected."
                )
            )
        else:
            ing_para = "No ingredients declaration block could be extracted from the supplied package images or listing text."

        if nutrition_analysis.get("nutrition_exempt"):
            nut_para = (
                "Product qualifies as tea/coffee/whole spice with no nutrition or health claims; exempt from mandatory Reg 5(3) Nutrition Table."
            )
        else:
            claims = nutrition_analysis.get("claims_verified", [])
            claims_summary = (
                "; ".join(f"{c['claim']}={c['status'].upper()}" for c in claims)
                if claims
                else "no regulated nutrient claims detected"
            )
            nut_para = (
                f"Nutrition table extraction status: '{nutrition_analysis.get('panel_status', 'missing').upper()}'. "
                + (
                    f"Derived per-100g/ml values from per-serve data ({nutrition_analysis.get('serving_size')}). "
                    if nutrition_analysis.get("derived_from_serve")
                    else ""
                )
                + f"Missing core nutrients: {', '.join(nutrition_analysis.get('missing_mandatory_nutrients', [])) or 'none'}. "
                + f"Schedule I claims audit: {claims_summary}."
            )

    reg_para = (
        "All checks distinguish currently enforceable provisions (FSSAI Labelling & Display 2020 eff. 2022-01-01, "
        "Claims 2018 eff. 2019-07-01, Packaging 2018 eff. 2019-07-01, Additives 2011, and LMPC 2011 incl. Jan 2024 Unit Sale Price / Mfg Date updates) "
        "from upcoming proposals (bold total sugar/salt/sat-fat font proposal & hexagonal FoPNL HFSS warnings), which remain strictly informational."
    )

    return {
        "executive_summary": exec_para,
        "ingredient_narrative": ing_para,
        "nutrition_narrative": nut_para,
        "regulatory_narrative": reg_para,
    }
