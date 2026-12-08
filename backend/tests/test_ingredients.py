from app.rules.ingredients import analyze_ingredients


def test_ordering_and_complete_percentage_sum_pass():
    txt = (
        "Ingredients: Whole Wheat Flour (62%), Sugar (20%), Vegetable Oil (15%), Salt (3%). "
        "Allergen Advice: Contains Wheat (Gluten). Packed in India."
    )
    res = analyze_ingredients(txt, product_name="Whole Wheat Biscuits", food_sub_category="general_packaged_food", veg_symbol_status="veg")
    assert res["raw_ingredients_text"] is not None
    assert len(res["items"]) == 4
    assert res["ordering_status"] == "pass"
    assert res["percentage_sum"] == 100.0
    assert res["percentage_sum_status"] == "pass"
    assert not res["claim_conflicts"]


def test_ordering_violation_and_sum_out_of_range_flagged():
    txt = (
        "Ingredients: Sugar (20%), Cocoa Solids (45%), Edible Vegetable Oil (20%), Skim Milk Solids (25%)."
    )
    res = analyze_ingredients(txt, product_name="Choco Spread", food_sub_category="general_packaged_food", veg_symbol_status="veg")
    assert res["ordering_status"] == "fail"
    assert res["percentage_sum"] == 110.0
    assert res["percentage_sum_status"] == "fail"
    # Milk solids present without allergen declaration
    assert "Milk & Dairy" in res["missing_allergen_declarations"]


def test_quid_trigger_prohibited_dye_sweetener_warning_and_claim_conflict():
    txt = (
        "Almond Milk Drink. No Added Sugar. 100% Vegetarian. "
        "Ingredients: Water, Liquid Glucose, Almonds, Metanil Yellow, Gelatin, "
        "Artificial Sweetener (INS 951), Preservative (INS 211)."
    )
    res = analyze_ingredients(txt, product_name="Almond Milk Drink No Added Sugar", food_sub_category="liquid_beverage", veg_symbol_status="veg")
    assert "almond" in [q.lower() for q in res["quid_missing_ingredients"]]
    assert any(c["status"] == "prohibited" for c in res["colours_detected"])
    assert any(s["ins"] == "951" and not s["warning_present"] for s in res["sweeteners_detected"])
    assert any(p["ins"] == "211" for p in res["preservatives_detected"])
    assert len(res["claim_conflicts"]) >= 2  # No Added Sugar + liquid glucose; Vegetarian + gelatin


def test_aspartame_with_pku_warning_and_single_ingredient_spice_exempt():
    txt_sweet = (
        "Ingredients: Carbonated Water, Acidity Regulator (INS 338), Sweetener (INS 951 Aspartame). "
        "CONTAINS ARTIFICIAL SWEETENER. NOT RECOMMENDED FOR PHENYLKETONURICS."
    )
    res_sweet = analyze_ingredients(txt_sweet, product_name="Diet Cola", food_sub_category="liquid_beverage", veg_symbol_status="veg")
    assert any(s["ins"] == "951" and s["warning_present"] for s in res_sweet["sweeteners_detected"])

    txt_spice = "Whole Turmeric Powder. Net Wt 200g."
    res_spice = analyze_ingredients(txt_spice, product_name="Pure Turmeric Powder", food_sub_category="tea_coffee_spices", veg_symbol_status="veg")
    assert res_spice["single_ingredient_exempt"] is True
