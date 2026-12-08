from app.rules.ingredients import analyze_ingredients
from app.rules.nutrition import analyze_nutrition_and_claims


def test_extracts_all_12_nutrients_and_validates_claims_solid():
    label = (
        "High Protein Bar. Low Sodium. High Fibre. "
        "Nutritional Information per 100g: "
        "Serving Size: 50g | Servings Per Package: 4 | "
        "Energy 380 kcal | Protein 24.0 g | Carbohydrate 42.0 g | "
        "Total Sugars 6.0 g | Added Sugars 0.0 g | Dietary Fibre 8.5 g | "
        "Total Fat 10.0 g | Saturated Fat 3.5 g | Trans Fat 0.0 g | Sodium 95 mg. "
        "Ingredients: Whey Protein Isolate (35%), Oats (30%), Chicory Root Fibre, Almonds."
    )
    ing = analyze_ingredients(label, product_name="High Protein Bar", food_sub_category="general_packaged_food")
    nut = analyze_nutrition_and_claims(label, product_name="High Protein Bar", ingredients_analysis=ing, food_sub_category="general_packaged_food")

    assert nut["serving_size"] == "50 g"
    assert nut["servings_per_package"] == 4.0
    m = nut["metrics"]
    assert m["energy_kcal"]["per_100"] == 380.0
    assert m["protein_g"]["per_100"] == 24.0
    assert m["total_fat_g"]["per_100"] == 10.0
    assert m["saturated_fat_g"]["per_100"] == 3.5
    assert m["trans_fat_g"]["per_100"] == 0.0
    assert m["carbohydrates_g"]["per_100"] == 42.0
    assert m["total_sugars_g"]["per_100"] == 6.0
    assert m["added_sugars_g"]["per_100"] == 0.0
    assert m["dietary_fibre_g"]["per_100"] == 8.5
    assert m["sodium_mg"]["per_100"] == 95.0

    claims = {c["claim"]: c for c in nut["claims_verified"]}
    assert claims["High Protein / Rich in Protein"]["status"] == "pass"
    assert claims["Low Sodium"]["status"] == "pass"
    assert claims["High Fibre / Rich in Fibre"]["status"] == "pass"
    assert not nut["arithmetic_errors"]


def test_claim_failures_sugar_free_low_fat_and_per_serve_normalization():
    # Only per serve printed (serving size 25g -> multiply by 4 for per 100g)
    label = (
        "High Protein & Sugar Free Shake Mix! Low Fat! "
        "Nutrition Facts (Per Serve 25g): "
        "Energy 95 kcal, Protein 1.5 g, Carbohydrates 18.0 g, Total Sugars 8.0 g, Added Sugars 9.0 g, "
        "Total Fat 2.0 g, Saturated Fat 1.0 g, Trans Fat 0.0 g, Sodium 110 mg."
    )
    ing = analyze_ingredients(label, product_name="High Protein & Sugar Free Shake Mix", food_sub_category="general_packaged_food")
    nut = analyze_nutrition_and_claims(label, product_name="High Protein & Sugar Free Shake Mix", ingredients_analysis=ing, food_sub_category="general_packaged_food")

    # Protein per 100g normalized = 1.5 * 4 = 6.0g (< 10.8g required -> fail)
    # Total sugars normalized = 32g (> 0.5g -> Sugar Free fail)
    # Total fat normalized = 8.0g (> 3.0g -> Low Fat fail)
    assert nut["derived_from_serve"] is True
    assert nut["metrics"]["protein_g"]["per_100"] == 6.0
    claims = {c["claim"]: c for c in nut["claims_verified"]}
    assert claims["High Protein / Rich in Protein"]["status"] == "fail"
    assert claims["Sugar Free"]["status"] == "fail"
    assert claims["Low Fat"]["status"] == "fail"
    # Added sugars (9g) > Total sugars (8g) arithmetic sanity error
    assert any("added sugar" in err.lower() for err in nut["arithmetic_errors"])


def test_tea_spices_exemption_and_override_when_claim_present():
    tea_plain = "Assam CTC Black Tea Leaves. Best before 12 months. Net Wt 250g."
    ing_plain = analyze_ingredients(tea_plain, product_name="Assam Black Tea", food_sub_category="tea_coffee_spices")
    nut_plain = analyze_nutrition_and_claims(tea_plain, product_name="Assam Black Tea", ingredients_analysis=ing_plain, food_sub_category="tea_coffee_spices")
    assert nut_plain["nutrition_exempt"] is True
    assert nut_plain["panel_status"] == "exempt"

    tea_claim = "High Fibre Slimming Green Tea. Net Wt 100g."
    ing_claim = analyze_ingredients(tea_claim, product_name="High Fibre Slimming Green Tea", food_sub_category="tea_coffee_spices")
    nut_claim = analyze_nutrition_and_claims(tea_claim, product_name="High Fibre Slimming Green Tea", ingredients_analysis=ing_claim, food_sub_category="tea_coffee_spices")
    assert nut_claim["nutrition_exempt"] is False
    assert nut_claim["panel_status"] == "missing"


def test_nutraceutical_advisory_checks():
    nutra_ok = (
        "Whey Gold Health Supplement. Serving Size: 30 g. "
        "NOT FOR MEDICINAL USE. NOT TO EXCEED THE RECOMMENDED DAILY USAGE. "
        "STORE OUT OF REACH OF CHILDREN. Contains 50% RDA Vitamin C & Zinc. "
        "Nutrition per 100g: Energy 370 kcal, Protein 76 g, Total Fat 3 g, Saturated Fat 1.5 g, Trans Fat 0 g, "
        "Carbohydrate 9 g, Total Sugars 2 g, Added Sugars 0 g, Sodium 150 mg."
    )
    ing = analyze_ingredients(nutra_ok, product_name="Whey Gold Health Supplement", food_sub_category="supplement_nutraceutical")
    nut = analyze_nutrition_and_claims(nutra_ok, product_name="Whey Gold Health Supplement", ingredients_analysis=ing, food_sub_category="supplement_nutraceutical")
    assert nut["nutraceutical_checks"] is not None
    assert nut["nutraceutical_checks"]["not_for_medicinal_use"] is True
    assert nut["nutraceutical_checks"]["store_out_of_reach_of_children"] is True
    assert nut["nutraceutical_checks"]["rda_pct_declared"] is True
