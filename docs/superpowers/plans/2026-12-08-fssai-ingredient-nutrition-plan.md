# MetrologyGuard v2 Implementation Plan

> **For agentic workers:** Execute task-by-task with strict RED → GREEN TDD (`.\.venv\Scripts\python.exe -m pytest tests -v`). Do NOT alter existing `R-01`..`R-08` scoring weights or break existing SQLite DBs without automatic table/migration handling.

**Goal:** Expand MetrologyGuard into a 100% offline Indian FSSAI + Legal Metrology compliance analyzer featuring 20-field extraction, Ingredient/Additive/Allergen verification, 12-nutrient + Claims 2018 verification, OpenCV Veg/Non-Veg detection, Indian Regulatory Matrix audit (separating Enforceable vs. Draft/Not-Effective rules), and Tabular + Paragraphic PDF/Word reports.

**Architecture:** Modular offline extractors (`vision/symbols.py`, `rules/food_kb.py`, `rules/ingredients.py`, `rules/nutrition.py`, `rules/profile_extractor.py`, `rules/regulatory_matrix.py`) integrated into `rules/evaluator.py` and persisted in a new `FoodComplianceAssessment` SQLModel table alongside `DeclarationResult` (`R-01`..`R-08` for non-food `lmpc_only`; `R-01`..`R-12` for `food_and_lmpc`).

**Design Spec:** [2026-12-08-fssai-ingredient-nutrition-design.md](file:///C:/Users/Lenovo/Downloads/MetrologyGuard/docs/superpowers/specs/2026-12-08-fssai-ingredient-nutrition-design.md)

---

### Task 1: OpenCV Veg / Non-Veg Symbol Detector
**Files:**
- Create: `backend/app/vision/symbols.py`
- Create: `backend/tests/test_vision_symbols.py`

1. Write failing tests in `tests/test_vision_symbols.py` creating synthetic BGR PNG bytes:
   - Green square containing solid green circle -> `{"status": "veg", "confidence": >0.7, "bbox": [...]}`
   - Brown/red square containing brown/red solid triangle -> `{"status": "non_veg", "confidence": >0.7, "bbox": [...]}`
   - Plain white image with no symbol -> `{"status": "not_detected", "bbox": None}`
2. Run pytest (`.\.venv\Scripts\python.exe -m pytest tests/test_vision_symbols.py -v`) and verify failure (module missing).
3. Implement `detect_dietary_symbol(image_bytes: bytes, ocr_text: str = "") -> DietarySymbolResult` in `backend/app/vision/symbols.py` using HSV thresholding + square border & inner circle/triangle contour detection + text fallback corroboration (`100% vegetarian`, `eggless`, `contains egg`, etc.).
4. Re-run pytest and confirm all tests in `tests/test_vision_symbols.py` pass.

---

### Task 2: Curated Offline Indian Food & Regulatory Knowledge Base
**Files:**
- Create: `backend/app/rules/food_kb.py`

1. Implement deterministic offline dictionaries & helpers:
   - `classify_scope_and_subcategory(category: str | None, combined_text: str) -> tuple[str, str]` returning `(regulatory_scope, food_sub_category)` with exact precedence from Spec Section 6.3.
   - `PERMITTED_SYNTHETIC_COLOURS` (the exact 8 colours under FSSAI Additives 2011: Tartrazine INS 102, Sunset Yellow FCF INS 110, Carmoisine INS 122, Ponceau 4R INS 124, Erythrosine INS 127, Indigo Carmine INS 132, Brilliant Blue FCF INS 133, Fast Green FCF INS 143 + limits & restricted staple/tea/milk categories).
   - `PROHIBITED_COLOURS` (`metanil yellow`, `rhodamine b`, `sudan`, `orange ii`, `auramine`, `malachite green`, `lead chromate`).
   - `ARTIFICIAL_SWEETENERS` (`aspartame`/`ins 951` requiring PKU warning, `acesulfame`/`ins 950`, `sucralose`/`ins 955`, `saccharin`/`ins 954`, `neotame`/`ins 961`, `steviol`/`ins 960`).
   - `PRESERVATIVES` (`ins 200`-`203`, `210`-`213`, `220`-`228`, `249`-`252`, `280`-`283`, `sodium benzoate`, `potassium sorbate`, etc.) and `FUNCTIONAL_CLASSES` + `INS_CODE_RE`.
   - `ALLERGEN_GROUPS` (9 groups: Gluten cereals, Milk/Dairy, Soybeans, Peanuts, Tree Nuts, Eggs, Fish, Crustaceans, Sulphites).
   - `EMPHASIZED_CHARACTERIZING_INGREDIENTS` list for QUID checks (`almond`, `cashew`, `pistachio`, `honey`, `mango`, `strawberry`, `oats`, `ragi`, `millet`, `butter`, `ghee`, `cocoa`, `saffron`, `kesar`, `paneer`, `cheese`).
   - `PROTEIN_RDA_G = 54.0` (ICMR-NIN reference adult male) and `CLAIM_THRESHOLDS` (`High Protein`, `Low Fat`, `Fat Free`, `Sugar Free`, `No Added Sugar`, `High Fibre`, `Low Sodium`).
   - `STATUTORY_CLAUSES` catalog with Regulation, Clause/Schedule, Effective Date (`YYYY-MM-DD`), Legal Status (`enforceable` | `upcoming_draft` | `superseded`), Applicable Categories, and Exemptions.

---

### Task 3: Ingredient Verification Engine
**Files:**
- Create: `backend/app/rules/ingredients.py`
- Create: `backend/tests/test_ingredients.py`

1. Write failing tests covering:
   - Parenthesis-aware ingredient splitting + percentage extraction (`Wheat Flour (62%), Sugar (20%), Vegetable Oil (18%)`).
   - Ordering check violation (smaller `%` preceding larger `%`).
   - Complete percentage sum violation (`sum > 105%` or `< 90%`) vs partial breakdown (`< all items have %`).
   - QUID trigger (`Almond Cookie` product name without almond `%`).
   - Permitted synthetic colour (`INS 102`) vs prohibited colour (`Metanil Yellow` -> critical fail).
   - Artificial sweetener (`Aspartame / INS 951`) missing PKU warning flag vs passing with `"NOT RECOMMENDED FOR PHENYLKETONURICS"`.
   - Allergen detection (`Wheat Flour`, `Skim Milk Powder`) flagged if explicit allergen statement is absent.
   - Claim-vs-ingredient contradiction (*"No Added Sugar"* + `Liquid Glucose` in ingredients; *"100% Vegetarian"* + `Gelatin`).
2. Run pytest to verify failure.
3. Implement `analyze_ingredients(full_text: str, product_name: str | None, food_sub_category: str, veg_symbol_status: str) -> IngredientAnalysis` in `backend/app/rules/ingredients.py`.
4. Run pytest until green.

---

### Task 4: Nutritional & Claims Verification Engine
**Files:**
- Create: `backend/app/rules/nutrition.py`
- Create: `backend/tests/test_nutrition.py`

1. Write failing tests covering:
   - Extraction of all 12 metrics (`energy_kcal`, `protein_g`, `total_fat_g`, `saturated_fat_g`, `trans_fat_g`, `carbohydrates_g`, `total_sugars_g`, `added_sugars_g`, `dietary_fibre_g`, `sodium_mg`, `serving_size`, `servings_per_package`) across multi-line & inline OCR patterns, plus `per_serve -> per_100` normalization when only `per_serve` is given.
   - Arithmetic sanity (`added_sugars > total_sugars` fail; Atwater deviation `> 25%` warning).
   - Schedule I claim checks (`High Protein` pass at `>= 10.8g/100g` solid and `>= 5.4g/100ml` liquid, fail below; `Low Fat`, `Fat Free`, `Sugar Free`, `No Added Sugar`, `High Fibre`, `Low Sodium`).
   - Tea/Spices exemption (`tea_coffee_spices` with no claims -> exempt pass; with `"High Fibre"` claim -> nutrition becomes mandatory!).
   - Nutraceutical 2016 advisory checks (`NOT FOR MEDICINAL USE`, `STORE OUT OF REACH OF CHILDREN`, recommended usage, `% RDA`).
2. Run pytest to verify failure.
3. Implement `analyze_nutrition_and_claims(full_text: str, product_name: str | None, ingredients_analysis: IngredientAnalysis, food_sub_category: str) -> NutritionAnalysis` in `backend/app/rules/nutrition.py`.
4. Run pytest until green.

---

### Task 5: 20-Field Extractor, Regulatory Matrix, DB Model & Rule Integration
**Files:**
- Modify: `backend/app/models.py` (add `FoodComplianceAssessment`)
- Modify: `backend/app/seed.py` (add `R-09`..`R-12` to `DEFAULT_RULES`)
- Create: `backend/app/rules/profile_extractor.py`
- Create: `backend/app/rules/regulatory_matrix.py`
- Modify: `backend/app/rules/evaluator.py`
- Create: `backend/tests/test_regulatory_matrix.py`

1. Write failing tests in `tests/test_regulatory_matrix.py`:
   - Full packaged snack label -> extracts all 20 fields cleanly, checks `R-01`..`R-12`, ensures draft rules (*Bold Sugar/Salt*, *Hexagonal FoPNL*) have `legal_status="upcoming_draft"` and `evaluation_status="informational_only"` with **zero score penalty**.
   - Non-food electronics input (`category="Electronics & Appliances"` or `"FMCG / Packaged Food"` + `"Bluetooth Wireless Earbuds 20W USB-C"`) -> classifies `lmpc_only`, returns 8 rules (`R-01`..`R-08`), marks FSSAI matrix entries `"exempt"`, scores `100` when LMPC fields pass.
   - URL-only scan missing back-of-pack ingredients/nutrition -> downgrades missingness on `R-09`..`R-12` to `warning` (not `critical`), while keeping positive violations (`Metanil Yellow`, `"Sugar Free"` with 18g sugar) as `critical`.
   - `R-05` vs `R-12` boundary check: missing Mfg Date penalizes `R-05` only, not `R-12`.
2. Implement `FoodComplianceAssessment` model, `DEFAULT_RULES` extension, `profile_extractor.py`, `regulatory_matrix.py` (including narrative paragraph builder), and update `evaluator.py` while keeping `evaluate_inspection` signature backward-compatible (`category: str | None = None`, `assessment_out: dict | None = None` or `summary.assessment` attribute on `EvaluationSummary`).
3. Run full backend test suite (`pytest tests -v`) to confirm backward compatibility + new tests pass!

---

### Task 6: Tabular & Paragraphic PDF & Word Reports + Router Persistence
**Files:**
- Modify: `backend/app/exports/pdf_report.py`
- Modify: `backend/app/exports/docx_report.py`
- Modify: `backend/app/routers/inspections.py`
- Create: `backend/tests/test_reports_v2.py`

1. Write failing tests in `tests/test_reports_v2.py`:
   - Build a realistic packaged-food `Inspection` + `FoodComplianceAssessment` and invoke `generate_pdf_report(..., assessment=...)` and `generate_docx_report(..., assessment=...)`.
   - Assert PDF begins with `%PDF` and extracted text (or passed story content) contains executive summary narrative, 20-field table headings, Ingredient & Additive sections, Nutrition & Claims tables, and Government Regulatory Matrix citing effective dates and upcoming draft notes.
   - Assert DOCX is valid `.docx` containing multiple tables and headings covering all 6 report sections.
   - Assert `/api/inspections/scan-images`, `/api/inspections/{id}`, and `PATCH /api/inspections/{id}/verify` (updating `category` from food to tea/spices or non-food) correctly persist, return, and recompute `assessment`.
2. Update `pdf_report.py`, `docx_report.py`, and `routers/inspections.py` (including ensuring existing seeded inspections render cleanly if `assessment` is `None` or auto-computed).
3. Run `pytest tests -v`.

---

### Task 7: Frontend UI Tabs & Scan Category Presets
**Files:**
- Modify: `frontend/src/lib/api.ts`
- Modify: `frontend/src/app/scan/page.tsx`
- Modify: `frontend/src/app/inspections/[id]/page.tsx`

1. Add TypeScript interfaces for `FoodComplianceAssessment` in `frontend/src/lib/api.ts` (`ProductProfileField`, `IngredientAnalysis`, `NutritionAnalysis`, `RegulatoryClauseEvaluation`, `NarrativesPayload`, `VisionSymbolInfo`, attached as optional `assessment?: FoodComplianceAssessment | null` on `InspectionDetail`).
2. Update `CATEGORIES` in `frontend/src/app/scan/page.tsx` to include `Packaged Food (General)`, `Tea / Coffee / Spices`, `Beverage / Liquid Food`, `Health Supplement / Nutraceutical`, `Imported Food`, `Electronics & Appliances`, `Cosmetics & Personal Care`, `General Non-Food / Other`.
3. Update `frontend/src/app/inspections/[id]/page.tsx` with clean tab switcher (`Checklist (R-01..R-12)`, `20-Field Profile`, `Ingredients & Additives`, `Nutrition & Claims`, `Regulatory Matrix`) displaying scope/sub-category badge, Veg/Non-Veg visual indicator, narrative summaries, structured tables, and Clear Draft/Not-Enforceable badges alongside existing `BBoxCanvas`, Verify modal, and PDF/DOCX export buttons.
4. Run `npx tsc --noEmit` and `npm run lint` to confirm 0 errors.

---

### Task 8: Final Verification, Live Smoke Test & Git Push
1. Restart backend daemon cleanly so schema `FoodComplianceAssessment` is initialized on DB, or add/verify safe migration on startup.
2. Run `.\.venv\Scripts\python.exe -m pytest tests -v` and confirm all tests pass.
3. Run live smoke test against backend (`scan-url` on `https://amzn.in/d/00orYASP` and `scan-images` on a synthetic/real food label, verifying PDF & DOCX downloads).
4. Commit and push to `https://github.com/Neerajkumhar/MetrologyGuard.git` (`main`).
