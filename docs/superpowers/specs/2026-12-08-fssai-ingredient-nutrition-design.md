# MetrologyGuard v2 — Comprehensive Food & Packaged Commodity Verification Design

**Date:** 2026-12-08  
**Project:** MetrologyGuard (formerly CompliLens, `C:\Users\Lenovo\Downloads\MetrologyGuard`)  
**Engine Mode:** 100% Offline Deterministic Compliance Engine (Zero external API keys, Zero cost)

---

## 1. Goal & Scope

Expand MetrologyGuard from an 8-rule Legal Metrology (Packaged Commodities) Rules, 2011 scanner (`R-01`..`R-08`) into a full-spectrum Indian Food & Packaged Commodity regulatory audit platform covering:

1. **20-Field Structured Label & Listing Extraction** (`ProductProfile`)
2. **Ingredient Verification Engine** (ordering, percentages & QUID triggers, percentage sum consistency, INS food additives/colours/sweeteners/preservatives classification, permitted vs. prohibited substances, 9 major allergen classes + sulphites, claim-vs-ingredient conflict detection)
3. **Nutritional & Claims Verification Engine** (12 core nutritional attributes + schedule-driven thresholds & validations for *High Protein*, *Low Fat*, *Sugar Free*, *No Added Sugar*, analytical tolerance/energy consistency check, and category exemptions)
4. **Government Regulatory Matrix Verification** (verified citations across FSSAI Labelling & Display Regulations 2020, FSSAI Advertising & Claims Regulations 2018, FSSAI Packaging Regulations 2018, FSSAI Food Products Standards & Food Additives Regulations 2011, and Legal Metrology Packaged Commodities Rules 2011 — explicitly separating **Enforceable**, **Exempt**, **Superseded**, and **Draft / Upcoming [Not Enforceable]** rules)
5. **OpenCV Visual Symbol Detection** (FSSAI Reg 5(4) Vegetarian green-dot-in-square and Non-Vegetarian brown-triangle-in-square / legacy brown-dot-in-square detection directly from package pixels)
6. **Tabular & Paragraphic Compliance Reports** in both **PDF** (ReportLab) and **Word (`.docx`)** formats, plus structured UI tabs on the Inspection Detail page.

---

## 2. Architecture Overview

The pipeline extends `_run_pipeline_and_persist` in `backend/app/routers/inspections.py` while keeping all existing `R-01`..`R-08` endpoints, auth flows, and tests backward-compatible.

```
[Images + Listing Fields + Category + Product Name]
        │
        ▼
[1. Vision & OCR]
  - preprocess_image() (existing CLAHE, blur, contrast, PDP height)
  - detect_dietary_symbol() (NEW OpenCV HSV + shape Veg/Non-Veg detector)
  - Multi-script OCR (existing RapidOCR + EasyOCR/Tesseract)
        │
        ▼
[2. Deterministic Parsers & Extractors]
  - extract_product_profile()       -> 20 structured fields
  - analyze_ingredients()           -> IngredientAnalysis
  - analyze_nutrition_and_claims()  -> NutritionAnalysis
        │
        ▼
[3. Regulatory & Scoring Evaluators]
  - evaluate_inspection() (existing R-01..R-08 + extended R-09..R-12)
  - evaluate_regulatory_matrix()    -> RegulatoryAudit (cited clauses + dates + status)
  - build_report_narratives()       -> Executive summary & section paragraphs
        │
        ▼
[4. Persistence & Exports]
  - Existing: Inspection, InspectionImage, DeclarationResult (R-01..R-12)
  - NEW Table: FoodComplianceAssessment (1:1 JSON-structured audit payload per inspection)
  - PDF & DOCX generators -> Multi-section Tabular + Paragraphic Reports
  - Next.js Inspection Detail UI -> Overview / 20 Fields / Ingredients / Nutrition / Regulations tabs
```

---

## 3. Data Model & Schema Strategy

To preserve 100% compatibility with existing SQLite databases created before v2 (avoiding breaking schema drift on `SQLModel.metadata.create_all`), v2 adds a dedicated `FoodComplianceAssessment` table rather than altering required columns on `inspections`:

### New Table: `food_compliance_assessments` (`FoodComplianceAssessment`)
- `id`: `Optional[int] = Field(default=None, primary_key=True)`
- `inspection_id`: `int = Field(foreign_key="inspections.id", index=True, unique=True)`
- `regulatory_scope`: `str` (`"food_and_lmpc"` | `"lmpc_only"`) — whether FSSAI rules apply based on category & detected food cues
- `food_sub_category`: `str` (`"general_packaged_food"` | `"tea_coffee_spices"` | `"liquid_beverage"` | `"supplement_nutraceutical"` | `"imported_food"` | `"non_food_commodity"`)
- `profile_json`: `str` (20-field structured extraction dictionary)
- `ingredients_json`: `str` (`IngredientAnalysis` serialized payload)
- `nutrition_json`: `str` (`NutritionAnalysis` serialized payload)
- `regulatory_json`: `str` (List of evaluated statutory rules + draft/upcoming watchlist)
- `narratives_json`: `str` (Paragraphic executive summary, ingredient narrative, nutrition narrative, regulatory narrative)
- `vision_symbols_json`: `str` (Veg/Non-Veg detection result + bbox + confidence)
- `updated_at`: `datetime`

### Extended `DEFAULT_RULES` (`RuleConfig` & `DeclarationResult`)
Existing `R-01`..`R-08` remain intact with default weights (`18` critical, `7` warning).  
V2 seeds 4 FSSAI declaration rules idempotently in `seed_initial_data()` so `DeclarationResult` rows and weighted compliance scoring natively integrate food compliance:
- `R-09`: `Ingredients & Additive Declarations` (`FSSAI Labelling Reg 5(2), 5(5)`) — weight `18` / `7`
- `R-10`: `Nutritional Information & Claims` (`FSSAI Labelling Reg 5(3) & Claims 2018`) — weight `18` / `7`
- `R-11`: `Veg / Non-Veg Symbol & Allergens` (`FSSAI Labelling Reg 5(4), 5(2)(c)`) — weight `18` / `7`
- `R-12`: `FSSAI Logo, Licence & Date/Batch` (`FSSAI Labelling Reg 5(7), 5(9), 5(10)`) — weight `18` / `7`

**Category Applicability Guard (Critical):**  
When `regulatory_scope == "lmpc_only"` (e.g., an electronics gadget or non-food hardware item), `R-09`..`R-12` are NOT emitted as failures; if checked, they are marked `status="pass"`, `severity="pass"`, `message="Exempt / Not Applicable: Non-food commodity governed by LMPC 2011 only."` so non-food scans like Amazon electronics/accessories continue scoring accurately without false FSSAI failures.

---

## 4. Detailed Verification Modules

### Module 4.1: 20-Field Structured Extractor (`backend/app/rules/profile_extractor.py`)
Combines panel OCR text (prioritizing back/pdp panel boxes over web listing text), `Inspection` inputs (`product_name`, `brand`, `category`), `listing_fields`, `DeclarationResult` findings (`R-01`..`R-08`), and OpenCV symbol results to extract a canonical 20-field dictionary (`{field_key, label, value, status, source_panel, source_image_id, confidence}`):

1. `brand_name` — Brand name (from `Inspection.brand`, e-commerce listing, or prominent front-panel tokens)
2. `product_name` — Generic/trade product name
3. `food_category` — Detected category + sub-category (`Tea/Spices`, `Beverage`, `Bakery/Snack`, `Dairy`, `Health Supplement`, `Non-Food`, etc.)
4. `product_variant` — Variant / flavour tokens (e.g., `Chocolate`, `Masala`, `Vanilla`, `Classic`, `Zero Sugar`, regex over front/listing title)
5. `net_quantity` — Net weight/volume/count (reuses & refines `NET_QTY_RE` + Unit Sale Price context)
6. `ingredients_list` — Raw cleaned ingredients string extracted after `"Ingredients:"` / `"Made from:"` header
7. `ingredient_percentages` — Parsed list of `{name, pct}` items (e.g. `Wheat Flour (62%)`, `Cocoa Solids (18.5%)`)
8. `nutritional_values` — Parsed 12-row nutrient table dictionary (`per_100` & `per_serve` values)
9. `allergen_declarations` — Extracted explicit `"Contains ..."` / `"Allergen Advice:"` statement + inferred allergens from ingredient text
10. `veg_nonveg_symbol` — OpenCV detection (`veg`, `non_veg`, `not_detected`) corroborated with keyword cues (`100% Vegetarian`, `Contains Egg`)
11. `fssai_logo_and_license` — Extracted 14-digit FSSAI License No. matching `(?:FSSAI|Lic\.?\s*No\.?|FSSL)[:\s-]*([12]\d{13})` + presence cue
12. `manufacturer_marketer_details` — Manufacturer / Marketed By / Packed By entity + PIN/address
13. `importer_details` — Importer name/address if `"Imported by"` / `"Importer"` detected (marked `Exempt / Domestic` when domestic mfg detected)
14. `country_of_origin` — Declared Country of Origin (e.g., `India`, `Made in India`, `Product of ...`)
15. `batch_lot_number` — Batch / Lot / Code number matching `(?:Batch|Lot|B\.?\s*No\.?)[:\s#-]*([A-Z0-9/-]{3,})`
16. `manufacturing_date` — MFG / PKD Month & Year (mandatory physical label requirement per LMPC Jan 1, 2024; explicitly notes LMPC Rule 6(10) e-commerce exemption when inspecting web-only listings)
17. `expiry_use_by_best_before` — Best Before / Use By / Expiry date or shelf-life duration (e.g., `12 months from manufacture`)
18. `mrp` — MRP inclusive of taxes + Unit Sale Price verification (`LMPC Rule 6(1)(da)` effective Jan 1, 2024)
19. `consumer_care_details` — Consumer care email, toll-free/phone, and redressal address
20. `storage_usage_instructions` — Storage conditions (`Store in a cool, dry place`) & usage directions (`Directions for use`)

---

### Module 4.2: Ingredient Verification Engine (`backend/app/rules/ingredients.py` + `app/rules/food_kb.py`)

Uses an offline curated Indian FSSAI Knowledge Base (`food_kb.py`):

1. **Ingredient Tokenization & Compound Handling:**
   - Splits declaration text after `"Ingredients:"` respecting parentheses (e.g., `Milk Chocolate (Sugar, Cocoa Butter, Milk Solids (12%))`) and commas/semicolons while preserving nested compound ingredients.
2. **Descending Order & Percentage Verification:**
   - Extracts numeric percentages `(\d+(?:\.\d+)?)\s*%` attached to ingredients.
   - **Ordering Check (`Reg 5(2)(a)`):** If two or more top-level ingredients carry declared percentages, verifies monotonic non-increasing order (`pct[i] >= pct[i+1]`). Flags violation if a minor-percentage item precedes a larger one.
   - **Sum Check:** When all top-level ingredients carry percentages (complete breakdown), checks `95.0% <= sum(pcts) <= 105.0%` (allowing moisture/process tolerance) and warns/fails if `> 105%` or `< 90%`.
   - **QUID (Quantitative Ingredient Declaration) Trigger Check (`Reg 5(2)`):** Scans `product_name` and claims for emphasized characterizing ingredients (e.g., `"Almond"`, `"Honey"`, `"Mango"`, `"Oats"`, `"Ragi"`, `"Butter"`, `"Saffron"`). If emphasized in the product name/variant (and not merely flavouring) yet missing `%` in the ingredients list, emits a `warning` noting QUID requirement.
3. **Additives, Colours, Sweeteners & Preservatives Classification (`Reg 5(5)` & FSSAI 2011 Additives Regs):**
   - Matches functional class prefixes (`Acidity Regulator`, `Emulsifier`, `Antioxidant`, `Stabilizer`, `Thickener`, `Preservative`, `Colour`, `Sweetener`, `Raising Agent`), **INS / E-codes** (e.g., `INS 322`, `E322`, `INS 102`, `INS 211`, `INS 955`), and common chemical names against `food_kb.py`:
     - **8 Permitted Synthetic Colours (FSSAI 2011):** `Tartrazine (INS 102)`, `Sunset Yellow FCF (INS 110)`, `Carmoisine (INS 122)`, `Ponceau 4R (INS 124)`, `Erythrosine (INS 127)`, `Indigo Carmine (INS 132)`, `Brilliant Blue FCF (INS 133)`, `Fast Green FCF (INS 143)` -> tagged `permitted_with_limit` (max 100 ppm general / 200 ppm specified categories; prohibited in basic staples/spices/tea/coffee/milk).
     - **Prohibited / Non-Permitted Colours:** `Metanil Yellow`, `Rhodamine B`, `Sudan I/II/III/IV`, `Orange II`, `Auramine`, `Malachite Green`, `Lead Chromate`, `Copper Sulphate` -> **`CRITICAL FAIL`** if found!
     - **Sweeteners:** `Acesulfame Potassium (INS 950)`, `Aspartame (INS 951)`, `Saccharin (INS 954)`, `Sucralose (INS 955)`, `Steviol Glycosides (INS 960)`, `Neotame (INS 961)` -> checks mandatory FSSAI rectangular warning text (e.g. `CONTAINS ...` and for Aspartame `"NOT RECOMMENDED FOR PHENYLKETONURICS"`).
     - **Preservatives:** `Sorbic acid / Potassium Sorbate (INS 200–203)`, `Benzoic acid / Sodium Benzoate (INS 210–213)`, `Sulphites / Metabisulphite (INS 220–228)`, `Nitrites/Nitrates (INS 249–252)`, `Propionates (INS 280–283)`.
     - **Single-class Additive Check:** Flags bare INS codes missing a functional class name (`warning` per Reg 5(5)).
4. **Allergen Verification (`Reg 5(2)(c)`):**
   - Scans ingredients against India's mandatory allergen groups: `Cereals containing Gluten` (wheat/maida/attā/barley/rye/oats), `Milk & Dairy` (whey/casein/lactose/butter/ghee/milk solids), `Soybeans`, `Peanuts`, `Tree Nuts` (almond/cashew/pistachio/walnut/hazelnut), `Eggs`, `Fish`, `Crustaceans`, and `Sulphites >= 10 mg/kg`.
   - Compares allergens detected inside the ingredient list against explicit `"Contains ..."` / `"Allergen"` declarations. Flags **Missing Allergen Declaration** (`warning`/`fail`) if an allergen ingredient is present without an explicit allergen statement or bold/plain disclosure.
5. **Ingredient vs. Claim Inconsistency Checks:**
   - `"No Added Sugar"` / `"Unsweetened"` vs. presence of `sugar`, `sucrose`, `glucose`, `fructose`, `dextrose`, `maltodextrin`, `invert syrup`, `honey`, `jaggery`, `corn syrup` -> **`FAIL`**
   - `"Artificial Flavour Free"` / `"No Preservatives"` / `"No Artificial Colours"` vs. synthetic INS/chemical additives found in ingredient list -> **`FAIL`**
   - `"100% Vegetarian"` / Green dot vs. `egg`, `gelatin`, `meat`, `fish`, `poultry`, `carmine (INS 120)` -> **`CRITICAL FAIL`**
   - `"Caffeine Free"` vs. `caffeine`, `coffee`, `green tea extract`, `guarana` -> **`FAIL`**

---

### Module 4.3: Nutritional & Claims Verification Engine (`backend/app/rules/nutrition.py`)

1. **12-Parameter Structured Extractor:**
   Extracts `per_100g_or_ml` and `per_serve` numeric values (normalizing OCR typos like `g`/`9` carefully when adjacent to units, `kcal`, `mg`) from the Nutrition Facts panel & listing text:
   - `energy_kcal`
   - `protein_g`
   - `total_fat_g`
   - `saturated_fat_g`
   - `trans_fat_g`
   - `carbohydrates_g`
   - `total_sugars_g`
   - `added_sugars_g`
   - `dietary_fibre_g`
   - `sodium_mg` (auto-converting Salt `g` via `Na (mg) ≈ Salt (g) * 400` if only salt is stated, annotated as derived)
   - `serving_size` (string + numeric value + `g`/`ml` unit)
   - `servings_per_package` (float; also cross-checks `net_qty / serving_size` when both exist)

2. **Mandatory Panel & Exemption Check (`FSSAI Labelling Reg 5(3)`):**
   - Checks category exemptions first:
     - Single-ingredient foods, pure tea/herbal infusions (no nutritive additives), coffee/chicory, and whole/mixed spices (`tea_coffee_spices` sub-category) are marked **EXEMPT from mandatory Nutrition Table** UNLESS a nutrition/health claim is detected on the label!
   - For non-exempt packaged foods, checks mandatory core nutrients: Energy, Protein, Carbohydrate, Total Sugars, Added Sugars, Total Fat, Saturated Fat, Trans Fat, Sodium. Missing required lines emit `warning` or `fail`.

3. **Arithmetic & Label Sanity Checks:**
   - `added_sugars_g <= total_sugars_g` (fail if violated)
   - `saturated_fat_g + trans_fat_g <= total_fat_g` (tolerance `+0.2g` for rounding; fail if exceeded)
   - `total_sugars_g <= carbohydrates_g` (tolerance `+0.5g`)
   - **Atwater Energy Cross-Check:** `estimated_kcal = 4 * protein + 4 * carbs + 9 * total_fat`. If declared `energy_kcal` deviates by `> 25%` (beyond FSSAI's 25% tolerance — accounting for dietary fibre if declared), flags an analytical inconsistency `warning`.

4. **Schedule I Claim Validation (`FSSAI Advertising & Claims Regs 2018`):**
   - Automatically detects claims on Front/Back/Title (`High Protein` / `Rich in Protein`, `Low Fat` / `Fat Free`, `Sugar Free` / `Zero Sugar`, `No Added Sugar`, `High Fibre`, `Low Sodium`):
     - **High Protein / Rich in Protein:** Uses ICMR-NIN reference adult protein RDA = **54 g/day**.
       - Solid food: Pass if `protein_g_per_100g >= 10.8` (`>= 20% RDA / 100g`) OR (`energy_kcal > 0` and `(protein_g / energy_kcal * 100) >= 5.4` i.e. `>= 10% RDA / 100 kcal`).
       - Liquid beverage: Pass if `protein_g_per_100ml >= 5.4` (`>= 10% RDA / 100ml`) OR `>= 5.4 g / 100 kcal`.
     - **Low Fat:** Solid `total_fat_g <= 3.0 g / 100g`; Liquid `total_fat_g <= 1.5 g / 100ml`.
     - **Sugar Free:** `total_sugars_g <= 0.5 g / 100g or 100ml`.
     - **No Added Sugar:** Both `added_sugars_g == 0` (if declared) AND no added sugar/syrup/honey keywords found in ingredients list.
   - Any claimed threshold failure emits a `fail` with exact numeric comparison (`"Declared 2.1g protein/100g vs required >= 10.8g/100g under FSSAI Claims 2018 Schedule I"`).

---

### Module 4.4: Government Regulatory Registry & Evaluator (`backend/app/rules/regulatory_registry.py`)

Structured static database of Indian regulatory clauses. Each entry carries exact metadata:
- `rule_id`
- `regulation_name`
- `clause_or_schedule`
- `effective_date` (`YYYY-MM-DD`)
- `legal_status`: `"enforceable"` | `"upcoming_draft"` | `"superseded"`
- `applicable_categories`: list of food/commodity sub-categories
- `exemptions_and_provisos`: explicit statutory exemptions & transitional notes
- `evaluation_status`: `"pass"` | `"warning"` | `"fail"` | `"exempt"` | `"informational_only"`
- `finding_summary`: specific verification rationale linked to extracted evidence

**Included Statutory Instruments:**
1. **FSSAI (Labelling and Display) Regulations, 2020** (Main Chapter II Reg 5 effective **2022-01-01**):
   - Reg 5(1) Name of Food, Reg 5(2) Ingredients List & QUID & Allergens, Reg 5(3) Nutritional Information (+ Tea/Spices/Single-Ingredient exemptions), Reg 5(4) Veg/Non-Veg Symbol, Reg 5(5) Food Additives, Reg 5(6) Manufacturer/Packer/Importer, Reg 5(7) FSSAI Logo & 14-digit License, Reg 5(8) Net Qty/MRP/Consumer Care, Reg 5(9) Batch/Lot, Reg 5(10) Date Marking, Reg 5(12) Country of Origin (Imported).
2. **FSSAI (Advertising and Claims) Regulations, 2018** (Effective **2019-07-01** / Schedule I Nutrition Claims & Reg 6 Equivalents):
   - Protein (`54g` ICMR-NIN RDA), Low Fat (`<=3g/100g`), Sugar Free (`<=0.5g/100g`), No Added Sugar, Prohibited/Misleading ingredient-free claims.
3. **FSSAI (Packaging) Regulations, 2018** (Effective **2019-07-01**):
   - Clause 3 Food-grade packaging & material declarations check (informational / packaging compliance checklist where pack material cues like `PET`, `HDPE`, `Food Grade`, recycling code appear).
4. **FSSAI (Food Products Standards & Food Additives) Regulations, 2011**:
   - Permitted synthetic colours limit & category check, non-permitted toxic dyes ban, artificial sweeteners mandatory rectangular-box warnings (Aspartame PKU warning, etc.).
5. **Legal Metrology (Packaged Commodities) Rules, 2011** (+ Amendments):
   - Rule 6(1) Mandatory Declarations; Rule 6(1)(da) Unit Sale Price (Effective **2024-01-01**, exempt when MRP == Unit Sale Price or multi-piece combo); Rule 6(1)(d) Month & Year of Manufacture mandatory omission of *"or pre-packed or imported"* (Effective **2024-01-01**); Rule 6(10) E-commerce display exemptions (Effective **2018-01-01**).
6. **Non-Enforceable Watchlist (`legal_status="upcoming_draft"`, NEVER counted in penalty score!):**
   - *FSSAI Draft Bold/Increased Font Labelling (44th Meeting Proposal, July 2024)* for Total Sugar, Salt & Saturated Fat % RDA — tagged `informational_only` (`Draft / Not Yet Effective — zero score impact`).
   - *FoPNL Hexagonal Warning Symbols ("HIGH FAT / HIGH SUGAR / HIGH SALT")* awaiting finalized notification & 365-day transition — tagged `informational_only`.
   - *LMPC Rule 6(10A) E-commerce Searchable Country of Origin Filter* (Notified 2026-02-13, Effective **2026-07-01**) — automatically compares against inspection date; treated as enforceable only on/after `2026-07-01` and only applicable to e-commerce listing platforms (not physical label inspection).

---

### Module 4.5: OpenCV Veg / Non-Veg Symbol Detector (`backend/app/vision/symbols.py`)

Runs inside `_run_pipeline_and_persist` across uploaded package images:
- Converts BGR image to HSV, searches compact square contour candidates (`aspect_ratio 0.8..1.25`, edge area within plausible label badge bounds `0.0004..0.06` of frame area):
  - **Green Mask (Veg):** HSV Hue `35..85`, Sat `>= 50`, Val `>= 40` -> checks nested inner circular blob inside square contour -> returns `veg` with `(x, y, w, h)` bbox.
  - **Brown/Red Mask (Non-Veg):** HSV Hue `0..22` or `165..179`, Sat `>= 50` -> checks inner **triangular** contour (`approxPolyDP` 3 vertices per FSSAI 2020 Reg 5(4)) OR circular dot (legacy pre-2020) inside square contour -> returns `non_veg` with `(x, y, w, h)` bbox.
- Also checks text cues (`"Vegetarian"`, `"100% Veg"`, `"Contains Egg"`, `"Non-Veg"`) so web screenshots/low-res thumbnails without visible high-res symbol still corroborate accurately without false critical fails when badge isn't legible.

---

### Module 4.6: Tabular & Paragraphic PDF and Word (`.docx`) Reports

Upgrade `backend/app/exports/pdf_report.py` and `backend/app/exports/docx_report.py` so every downloaded PDF and `.docx` contains both **structured tables** AND **comprehensive narrative paragraphs**:

1. **Section 1 — Executive Summary (Paragraphic + KPI Header Table):**
   - Inspection reference, compliance score & status, source, category, overall narrative summary explaining key passes, fails, and category exemptions.
2. **Section 2 — 20-Field Structured Product Profile (Tabular):**
   - Clean 4-column table (`#`, `Field`, `Extracted / Verified Value`, `Verification Status & Source`).
3. **Section 3 — Ingredient & Additive Verification (Paragraphic Analysis + Tables):**
   - Narrative assessment of ingredient ordering, percentage sums, QUID obligations, and claim consistency.
   - **Table 3A:** Declared Ingredients & Percentages (rank, ingredient, declared %, QUID/order check).
   - **Table 3B:** Identified Additives, Colours, Sweeteners & Preservatives (name/INS code, functional class, Indian regulatory status / limits, warning requirement check).
   - **Table 3C:** Allergen Declaration Audit (allergen group detected in ingredients vs. explicit allergen notice).
4. **Section 4 — Nutritional Facts & Claim Substantiation (Paragraphic Analysis + Tables):**
   - Narrative assessment of Regulation 5(3) completeness, exemptions, energy/nutrient cross-checks, and Claims 2018 checks.
   - **Table 4A:** 12-Parameter Nutrition Facts Table (Nutrient, Per 100g/ml, Per Serve, Consistency Status).
   - **Table 4B:** Detected Claims Validation Table (Claim Detected, Statutory Threshold, Measured Product Value, Pass/Fail).
5. **Section 5 — Government Regulatory Matrix (Tabular + Paragraphic Citations):**
   - **Table 5:** Each rule evaluated with `Regulation`, `Clause / Schedule`, `Effective Date`, `Legal Status (Enforceable / Draft-Not Effective / Exempt)`, `Applicability`, `Outcome`.
   - Separate highlighted callout subsection for **Upcoming / Proposed Provisions (Not Penalized)** so auditors clearly see draft rules vs. current law.
6. **Section 6 — Declaration Checklist (`R-01`..`R-12`) & Visual Evidence (Tabular + Annotated Images):**
   - Existing rule summary table + embedded annotated package faces + Inspector editable legal remarks in DOCX.

---

### Module 4.7: API & Frontend Extensions

- **`GET /api/inspections/{id}`** adds optional `assessment` object containing `{regulatory_scope, food_sub_category, profile, ingredients, nutrition, regulatory_matrix, narratives, vision_symbols}` (returns `null` gracefully for pre-v2 seeded inspections).
- **Frontend `/scan` page (`frontend/src/app/scan/page.tsx`):** Update default/preset category options so users can choose `Packaged Food (General)`, `Tea / Coffee / Spices`, `Beverage / Liquid Food`, `Health Supplement / Nutraceutical`, or `General Non-Food / Electronics`.
- **Frontend `/inspections/[id]` page (`frontend/src/app/inspections/[id]/page.tsx`):** Add clean tabbed views above/alongside the existing rule checklist:
  - `Declarations (R-01..R-12)` (existing interactive view + BBoxCanvas + Verify modal)
  - `20-Field Profile` (tabular view of all 20 extracted attributes + Veg/Non-Veg badge)
  - `Ingredients & Additives` (ordering, % breakdown, INS additive tags, allergens, claim conflicts)
  - `Nutrition & Claims` (12-nutrient grid + High Protein / Low Fat / Sugar Free / No Added Sugar audit cards)
  - `Regulatory Matrix` (clauses, effective dates, exemptions, and clearly badged Draft/Not-Enforceable watchlist)
  - PDF & Word (`.docx`) download buttons continue calling `/api/inspections/{id}/export?format=pdf|docx` with the upgraded tabular + paragraphic reports.

---

## 5. Testing & Verification Strategy

- **Unit Tests (Offline, Fast):**
  - `tests/test_ingredients.py`: Descending percentage validation, complete vs incomplete sums, QUID trigger detection, prohibited synthetic dye critical fail, Aspartame PKU warning check, hidden allergen mismatch, *"No Added Sugar"* + *glucose syrup* conflict.
  - `tests/test_nutrition.py`: 12-nutrient parser across table & inline OCR text, *High Protein* solid/liquid pass & fail vs. 54g RDA, *Low Fat*, *Sugar Free*, *No Added Sugar*, added > total sugar error, Tea/Spice nutrition exemption vs. exemption override when a nutrition claim is made.
  - `tests/test_regulatory_matrix.py`: Verifies draft rules (Bold Sugar/Salt, Hexagonal FoPNL) NEVER lower compliance score; non-food items (`lmpc_only`) do not fail FSSAI rules.
  - `tests/test_vision_symbols.py`: Synthetic OpenCV green-dot-in-square (Veg) and brown-triangle-in-square (Non-Veg) symbol images correctly classified with bboxes.
  - `tests/test_reports_v2.py`: Generates PDF & `.docx` from full `FoodComplianceAssessment` and asserts non-empty valid PDF/ZIP-DOCX bytes containing tabular headers, paragraphs, 20 fields, ingredients, nutrients, and regulatory citations.
- **Integration & Live Verification:**
  - Full `.\.venv\Scripts\python.exe -m pytest tests -v` pass with zero skipped or relaxed assertions.
  - Live API smoke check against `https://amzn.in/d/00orYASP` and packaged food sample labels to verify real-world extraction, score fairness, and PDF/DOCX downloads.
  - `npx tsc --noEmit` & `npm run lint` clean on frontend.

---

## 6. Specification Clarifications (Architectural Decisions)

### 6.1 Scoring Boundaries, `R-05` vs `R-12`, and `R-09`..`R-12` Severity Roll-up
- **Single Source of Truth for Scoring:** `compliance_score` and `overall_status` are computed **exclusively** from `DeclarationResult` (`R-01`..`R-12`) via `compute_score_and_status()` and `recompute_from_declarations()`. Entries in `FoodComplianceAssessment.regulatory_json` provide legal citations, clauses, effective dates, and statutory statuses without deducting separate points.
- **`R-05` vs `R-12` Non-Overlap:** `R-05` governs exclusively *Month & Year of Manufacture / Packing* (`LMPC Rule 6(1)(d)`). `R-12` covers *FSSAI Logo/14-digit Licence, Batch/Lot Number, and Best Before / Use-By / Expiry Date* (`FSSAI Reg 5(7), 5(9), 5(10)`), ensuring a missing Mfg Date is never double-penalized.
- **Exact Severity Roll-up Rules (`food_and_lmpc`):**
  - `R-09` (*Ingredients & Additives*): `critical` if prohibited substance/non-permitted colour detected, OR claim-vs-ingredient contradiction (e.g., *"No Added Sugar"* + glucose/sucrose), OR missing ingredients list on non-exempt physical label; `warning` if `%` descending-order error, complete `%` sum outside `95%–105%`, missing QUID `%`, bare INS code without functional class, or missing sweetener statutory advisory.
  - `R-10` (*Nutrition & Claims*): `critical` if detected nutrition claim fails Schedule I numeric threshold, OR `added_sugars > total_sugars`, OR mandatory Nutrition Table absent on non-exempt physical label; `warning` if secondary rows missing (`trans_fat`, `added_sugars`, `sodium`), Atwater energy differs by `> 25%`, or supplement `% RDA` missing.
  - `R-11` (*Veg / Non-Veg Symbol & Allergens*): `critical` if dietary symbol/claim contradicts ingredients (Green/Veg + egg/gelatin/meat/carmine), OR symbol missing on physical packaged food label; `warning` if ingredient allergen lacks explicit allergen statement or thumbnail resolution prevents symbol confirmation when text is ambiguous.
  - `R-12` (*FSSAI Licence, Batch & Expiry*): `critical` if 14-digit FSSAI licence (`[12]\d{13}`) missing on physical food label scan; `warning` if Batch/Lot or Best-Before/Expiry is missing, or if `supplement_nutraceutical` lacks *"NOT FOR MEDICINAL USE"* / recommended daily usage / *"STORE OUT OF REACH OF CHILDREN"*.

### 6.2 `url` / `hybrid` Scans & LMPC Rule 6(10A)
- On **`source_type == "url"`** (where only marketplace HTML + scraped thumbnails exist without inspector-uploaded close-up back labels):
  - Positive violations detected in scraped text/images (prohibited additive, failed nutrition claim, dietary contradiction) still emit `fail / critical`.
  - **Missing-only** back-of-pack FSSAI items (no ingredients list, no nutrition table, no batch/expiry, no legible Veg badge in listing photos) are downgraded on `R-09`..`R-12` from `critical` to **`warning`** (`"Not present in scraped e-commerce listing — upload back-of-pack photo for full FSSAI verification"`), preventing unfair auto-fails when marketplaces omit back-panel data.
  - On **`image`** and **`hybrid`** scans (where physical package images are uploaded), full enforcement applies.
- **LMPC Rule 6(10A)** (Searchable/Sortable Country-of-Origin filter on e-commerce platforms, notified 2026-02-13, effective **2026-07-01**): When `inspection_date >= 2026-07-01`, recorded with `legal_status="enforceable"` and `evaluation_status="informational_only"` (*"Platform-level marketplace filter obligation; single-product URL scan verifies Country of Origin declaration under LMPC Rule 6(1)"*), so it never deducts from a product's compliance score.

### 6.3 Precedence for `regulatory_scope` / `food_sub_category` & DB Persistence
- **Scope & Sub-Category Resolver (`classify_scope_and_subcategory`):**
  1. Explicit non-food categories (`Non-Food`, `Electronics`, `Appliances`, `Apparel`, `Hardware`, `Cosmetics`, `General Non-Food / Electronics`) -> `regulatory_scope = "lmpc_only"`, `food_sub_category = "non_food_commodity"`.
  2. Explicit specific food categories (`Tea / Coffee / Spices` -> `tea_coffee_spices`, `Beverage / Liquid Food` -> `liquid_beverage`, `Health Supplement / Nutraceutical` -> `supplement_nutraceutical`, `Imported Food` -> `imported_food`) -> `regulatory_scope = "food_and_lmpc"` with that sub-category.
  3. Default/ambiguous categories (`"FMCG / Packaged Food"`, `"Food & Beverage"`, `"Other"`, or blank): scan OCR + listing cues. If electronics/non-food cues (`watt`, `voltage`, `usb`, `bluetooth`, `hdmi`, `polyester`, `shampoo`, etc.) match with zero food cues (`ingredients`, `nutrition`, `fssai`, `kcal`, `protein`, `carbohydrate`, `edible`, `tea`, `spice`) -> classify **`lmpc_only`**. If `"Other"` or blank has neither cue -> default **`lmpc_only`**. Otherwise classify **`food_and_lmpc`** and auto-refine sub-category (`tea/masala/spice` -> `tea_coffee_spices`, liquid `ml/l` + `drink/juice/beverage` -> `liquid_beverage`, `whey/supplement/capsule/not for medicinal use` -> `supplement_nutraceutical`, `"imported by"` -> `imported_food`, fallback `general_packaged_food`).
- **Persistence Count:** `lmpc_only` inspections persist **8 rows** (`R-01`..`R-08`) in `DeclarationResult` and mark FSSAI rules `"exempt"` inside `FoodComplianceAssessment.regulatory_json`. `food_and_lmpc` inspections persist **12 rows** (`R-01`..`R-12`).

### 6.4 `/verify` Re-evaluation Behavior
- On `PATCH /api/inspections/{id}/verify`, when the inspector edits `DeclarationResult` rows only, `compliance_score` and `overall_status` recompute via `recompute_from_declarations()`, and matching entries in `FoodComplianceAssessment.regulatory_json` / `narratives_json` sync to reflect manual overrides.
- If the inspector updates `category`, `product_name`, or `brand`, the endpoint reconstructs OCR panels from persisted `InspectionImage.ocr_raw_json` + updated metadata + any manually verified `DeclarationResult.verified_value` strings, re-runs `evaluate_food_assessment()`, and updates the `FoodComplianceAssessment` row in place. (Direct UI editing of arbitrary 20-field JSON subfields is outside v2 scope; overrides operate via `/verify` metadata + `R-01`..`R-12` fields + notes).

### 6.5 Nutraceutical Declarations & Additional Schedule I Nutrition Thresholds
- **`supplement_nutraceutical` (FSSAI Health Supplements & Nutraceuticals Regulations, 2016):** Extracts and checks mandatory declarations:
  - `"NOT FOR MEDICINAL USE"`
  - Recommended daily usage advisory & `"Not to exceed the recommended daily usage"`
  - `"STORE OUT OF REACH OF CHILDREN"`
  - `% RDA` declaration for added vitamins/minerals
- **Schedule I Nutrition Claim Thresholds (FSSAI Advertising & Claims 2018):**
  - *Fat Free:* `total_fat <= 0.5 g / 100 g` (solid) or `<= 0.5 g / 100 ml` (liquid)
  - *High Fibre / Rich in Fibre:* `dietary_fibre >= 6.0 g / 100 g` (solid) or `>= 3.0 g / 100 kcal`
  - *Low Sodium:* `sodium <= 120 mg / 100 g` (solid) or `<= 120 mg / 100 ml` (liquid)
- **`per_serve` Normalization:** Whenever `per_100` values are absent on a label that provides `per_serve` values alongside a numeric `serving_size` (`g` or `ml`), compute `per_100 = per_serve * (100.0 / serving_size)` (flagged `derived_from_serve=True`) before evaluating claims and energy cross-checks.

