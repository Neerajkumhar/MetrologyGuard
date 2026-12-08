from dataclasses import dataclass
import re

# Reference adult male protein RDA used by FSSAI Advertising & Claims Regs, 2018 (ICMR-NIN)
PROTEIN_RDA_G: float = 54.0

# Exact 8 permitted synthetic food colours under FSSAI (Food Products Standards & Food Additives) Regs, 2011
PERMITTED_SYNTHETIC_COLOURS: dict[str, dict[str, str]] = {
    "tartrazine": {"ins": "102", "name": "Tartrazine", "limit": "100 ppm max (200 ppm specified goods)"},
    "sunset yellow": {"ins": "110", "name": "Sunset Yellow FCF", "limit": "100 ppm max (200 ppm specified goods)"},
    "carmoisine": {"ins": "122", "name": "Carmoisine", "limit": "100 ppm max (200 ppm specified goods)"},
    "ponceau 4r": {"ins": "124", "name": "Ponceau 4R", "limit": "100 ppm max (200 ppm specified goods)"},
    "erythrosine": {"ins": "127", "name": "Erythrosine", "limit": "100 ppm max (200 ppm specified goods)"},
    "indigo carmine": {"ins": "132", "name": "Indigo Carmine", "limit": "100 ppm max (200 ppm specified goods)"},
    "brilliant blue": {"ins": "133", "name": "Brilliant Blue FCF", "limit": "100 ppm max (200 ppm specified goods)"},
    "fast green": {"ins": "143", "name": "Fast Green FCF", "limit": "100 ppm max (200 ppm specified goods)"},
}

# Non-permitted / prohibited industrial or toxic synthetic dyes in India
PROHIBITED_COLOURS: dict[str, str] = {
    "metanil yellow": "Prohibited non-permitted synthetic dye (neurotoxic adulterant)",
    "rhodamine b": "Prohibited textile/industrial dye banned in food under FSS Act",
    "sudan i": "Prohibited carcinogenic Sudan dye banned in food",
    "sudan ii": "Prohibited carcinogenic Sudan dye banned in food",
    "sudan iii": "Prohibited carcinogenic Sudan dye banned in food",
    "sudan iv": "Prohibited carcinogenic Sudan dye banned in food",
    "sudan dye": "Prohibited Sudan dye banned in food",
    "orange ii": "Prohibited non-food synthetic dye",
    "auramine": "Prohibited synthetic dye banned under FSSAI Additives 2011",
    "malachite green": "Prohibited industrial dye banned in food",
    "lead chromate": "Prohibited toxic colourant (lead adulterant)",
}

# Permitted artificial / non-nutritive sweeteners requiring rectangular-box declaration (+ PKU warning for aspartame)
ARTIFICIAL_SWEETENERS: dict[str, dict[str, str]] = {
    "acesulfame": {"ins": "950", "name": "Acesulfame Potassium", "warning_kw": "acesulfame"},
    "aspartame": {"ins": "951", "name": "Aspartame (Methyl Ester)", "warning_kw": "phenylketonuric"},
    "saccharin": {"ins": "954", "name": "Sodium Saccharin", "warning_kw": "saccharin"},
    "sucralose": {"ins": "955", "name": "Sucralose", "warning_kw": "sucralose"},
    "steviol": {"ins": "960", "name": "Steviol Glycosides", "warning_kw": "steviol"},
    "neotame": {"ins": "961", "name": "Neotame", "warning_kw": "neotame"},
}

PRESERVATIVES: dict[str, dict[str, str]] = {
    "sorbic acid": {"ins": "200", "name": "Sorbic Acid"},
    "potassium sorbate": {"ins": "202", "name": "Potassium Sorbate"},
    "benzoic acid": {"ins": "210", "name": "Benzoic Acid"},
    "sodium benzoate": {"ins": "211", "name": "Sodium Benzoate"},
    "potassium benzoate": {"ins": "212", "name": "Potassium Benzoate"},
    "sulphur dioxide": {"ins": "220", "name": "Sulphur Dioxide"},
    "sodium metabisulphite": {"ins": "223", "name": "Sodium Metabisulphite"},
    "potassium metabisulphite": {"ins": "224", "name": "Potassium Metabisulphite"},
    "sodium nitrite": {"ins": "250", "name": "Sodium Nitrite"},
    "calcium propionate": {"ins": "282", "name": "Calcium Propionate"},
}

COMMON_ADDITIVES: dict[str, dict[str, str]] = {
    "lecithin": {"ins": "322", "name": "Lecithin", "cls": "Emulsifier"},
    "soy lecithin": {"ins": "322", "name": "Soy Lecithin", "cls": "Emulsifier"},
    "citric acid": {"ins": "330", "name": "Citric Acid", "cls": "Acidity Regulator"},
    "malic acid": {"ins": "296", "name": "Malic Acid", "cls": "Acidity Regulator"},
    "ascorbic acid": {"ins": "300", "name": "Ascorbic Acid", "cls": "Antioxidant"},
    "tocopherol": {"ins": "307", "name": "Tocopherols", "cls": "Antioxidant"},
    "tbhq": {"ins": "319", "name": "TBHQ", "cls": "Antioxidant"},
    "bha": {"ins": "320", "name": "Butylated Hydroxyanisole", "cls": "Antioxidant"},
    "xanthan gum": {"ins": "415", "name": "Xanthan Gum", "cls": "Thickener / Stabilizer"},
    "guar gum": {"ins": "412", "name": "Guar Gum", "cls": "Thickener / Stabilizer"},
    "pectin": {"ins": "440", "name": "Pectin", "cls": "Gelling Agent / Stabilizer"},
    "mono and diglycerides": {"ins": "471", "name": "Mono- and Diglycerides", "cls": "Emulsifier"},
    "sodium bicarbonate": {"ins": "500", "name": "Sodium Bicarbonate", "cls": "Raising Agent"},
    "baking powder": {"ins": "500", "name": "Raising Agent (Baking Powder)", "cls": "Raising Agent"},
    "monosodium glutamate": {"ins": "621", "name": "Monosodium Glutamate (MSG)", "cls": "Flavour Enhancer"},
    "caramel colour": {"ins": "150", "name": "Caramel Colour", "cls": "Natural/Nature-Identical Colour"},
    "beta carotene": {"ins": "160a", "name": "Beta-Carotene", "cls": "Natural Colour"},
    "annatto": {"ins": "160b", "name": "Annatto", "cls": "Natural Colour"},
    "curcumin": {"ins": "100", "name": "Curcumin", "cls": "Natural Colour"},
    "chlorophyll": {"ins": "140", "name": "Chlorophyll", "cls": "Natural Colour"},
}

INS_NUMBER_LOOKUP: dict[str, tuple[str, str, str]] = {
    "100": ("Curcumin", "Colour (Natural)", "permitted"),
    "102": ("Tartrazine", "Synthetic Colour", "permitted_with_limit"),
    "110": ("Sunset Yellow FCF", "Synthetic Colour", "permitted_with_limit"),
    "120": ("Carmine / Cochineal", "Animal-Origin Colour", "permitted_non_veg_alert"),
    "122": ("Carmoisine", "Synthetic Colour", "permitted_with_limit"),
    "124": ("Ponceau 4R", "Synthetic Colour", "permitted_with_limit"),
    "127": ("Erythrosine", "Synthetic Colour", "permitted_with_limit"),
    "132": ("Indigo Carmine", "Synthetic Colour", "permitted_with_limit"),
    "133": ("Brilliant Blue FCF", "Synthetic Colour", "permitted_with_limit"),
    "143": ("Fast Green FCF", "Synthetic Colour", "permitted_with_limit"),
    "150": ("Caramel", "Colour", "permitted"),
    "150a": ("Plain Caramel", "Colour", "permitted"),
    "150d": ("Sulphite Ammonia Caramel", "Colour", "permitted"),
    "160a": ("Beta-Carotene", "Natural Colour", "permitted"),
    "160b": ("Annatto", "Natural Colour", "permitted"),
    "171": ("Titanium Dioxide", "Colour", "permitted_restricted"),
    "200": ("Sorbic Acid", "Preservative", "permitted_with_limit"),
    "202": ("Potassium Sorbate", "Preservative", "permitted_with_limit"),
    "210": ("Benzoic Acid", "Preservative", "permitted_with_limit"),
    "211": ("Sodium Benzoate", "Preservative", "permitted_with_limit"),
    "220": ("Sulphur Dioxide", "Preservative / Allergen", "permitted_with_limit"),
    "223": ("Sodium Metabisulphite", "Preservative / Allergen", "permitted_with_limit"),
    "224": ("Potassium Metabisulphite", "Preservative / Allergen", "permitted_with_limit"),
    "250": ("Sodium Nitrite", "Preservative", "permitted_with_limit"),
    "282": ("Calcium Propionate", "Preservative", "permitted_with_limit"),
    "296": ("Malic Acid", "Acidity Regulator", "permitted"),
    "300": ("Ascorbic Acid", "Antioxidant", "permitted"),
    "307": ("Tocopherols", "Antioxidant", "permitted"),
    "319": ("TBHQ", "Antioxidant", "permitted_with_limit"),
    "320": ("BHA", "Antioxidant", "permitted_with_limit"),
    "322": ("Lecithin", "Emulsifier", "permitted"),
    "330": ("Citric Acid", "Acidity Regulator", "permitted"),
    "412": ("Guar Gum", "Thickener / Stabilizer", "permitted"),
    "415": ("Xanthan Gum", "Thickener / Stabilizer", "permitted"),
    "440": ("Pectin", "Stabilizer / Gelling Agent", "permitted"),
    "471": ("Mono- & Diglycerides of Fatty Acids", "Emulsifier", "permitted"),
    "500": ("Sodium Carbonates", "Raising Agent", "permitted"),
    "503": ("Ammonium Carbonates", "Raising Agent", "permitted"),
    "621": ("Monosodium Glutamate (MSG)", "Flavour Enhancer", "permitted_with_warning"),
    "627": ("Disodium Guanylate", "Flavour Enhancer", "permitted"),
    "631": ("Disodium Inosinate", "Flavour Enhancer", "permitted"),
    "950": ("Acesulfame Potassium", "Artificial Sweetener", "sweetener_warning_required"),
    "951": ("Aspartame", "Artificial Sweetener", "sweetener_pku_warning_required"),
    "954": ("Saccharin", "Artificial Sweetener", "sweetener_warning_required"),
    "955": ("Sucralose", "Artificial Sweetener", "sweetener_warning_required"),
    "960": ("Steviol Glycosides", "Sweetener", "sweetener_warning_required"),
    "961": ("Neotame", "Artificial Sweetener", "sweetener_warning_required"),
}

FUNCTIONAL_CLASS_KEYWORDS: tuple[str, ...] = (
    "acidity regulator",
    "antioxidant",
    "emulsifier",
    "stabilizer",
    "stabiliser",
    "thickener",
    "preservative",
    "colour",
    "color",
    "sweetener",
    "raising agent",
    "flavour enhancer",
    "flavor enhancer",
    "humectant",
    "anti-caking agent",
    "anticaking agent",
    "sequestrant",
    "gelling agent",
)

INS_CODE_RE = re.compile(r"\b(?:INS|E)\s*[-]?\s*(\d{3}[a-z]?)\b", re.IGNORECASE)

# FSSAI Reg 5(2)(c) 9 major allergen classes + sulphites
ALLERGEN_GROUPS: dict[str, tuple[str, ...]] = {
    "Cereals containing Gluten (Wheat/Barley/Rye/Oats)": (
        "wheat",
        "maida",
        "refined wheat",
        "whole wheat",
        "atta",
        "barley",
        "malt",
        "rye",
        "oats",
        "gluten",
        "semolina",
        "suji",
        "sooji",
    ),
    "Milk & Dairy": (
        "milk",
        "milk solids",
        "skim milk",
        "skimmed milk",
        "whey",
        "casein",
        "caseinate",
        "lactose",
        "butter",
        "ghee",
        "cheese",
        "cream",
        "paneer",
        "dairy",
        "curd",
    ),
    "Soybeans": (
        "soy",
        "soya",
        "soybean",
        "soyabean",
        "soy lecithin",
        "soy protein",
        "tofu",
    ),
    "Peanuts": (
        "peanut",
        "peanuts",
        "groundnut",
        "arachis",
    ),
    "Tree Nuts": (
        "almond",
        "almonds",
        "cashew",
        "cashews",
        "pistachio",
        "walnut",
        "hazelnut",
        "pecan",
        "macadamia",
        "brazil nut",
        "pine nut",
        "tree nut",
    ),
    "Eggs": (
        "egg",
        "eggs",
        "egg white",
        "egg yolk",
        "ovalbumin",
        "albumin",
    ),
    "Fish": (
        "fish",
        "anchovy",
        "salmon",
        "tuna",
        "cod",
        "marine collagen",
    ),
    "Crustaceans & Shellfish": (
        "crustacean",
        "shrimp",
        "prawn",
        "crab",
        "lobster",
        "shellfish",
    ),
    "Sulphites (>=10 mg/kg)": (
        "sulphite",
        "sulfite",
        "metabisulphite",
        "metabisulfite",
        "sulphur dioxide",
        "sulfur dioxide",
    ),
}

ADDED_SUGAR_KEYWORDS: tuple[str, ...] = (
    "sugar",
    "cane sugar",
    "sucrose",
    "liquid glucose",
    "glucose syrup",
    "fructose",
    "high fructose corn syrup",
    "hfcs",
    "corn syrup",
    "invert sugar",
    "invert syrup",
    "dextrose",
    "maltose",
    "honey",
    "jaggery",
    "gur",
    "palm sugar",
    "coconut sugar",
    "brown sugar",
    "sugar syrup",
)

NON_VEG_INGREDIENT_KEYWORDS: tuple[str, ...] = (
    "egg",
    "eggs",
    "egg white",
    "egg yolk",
    "gelatin",
    "gelatine",
    "chicken",
    "meat",
    "beef",
    "pork",
    "mutton",
    "fish",
    "shrimp",
    "prawn",
    "carmine",
    "cochineal",
    "ins 120",
    "e120",
    "lard",
    "tallow",
)

EMPHASIZED_CHARACTERIZING_INGREDIENTS: tuple[str, ...] = (
    "almond",
    "cashew",
    "pistachio",
    "walnut",
    "hazelnut",
    "honey",
    "mango",
    "strawberry",
    "orange",
    "apple",
    "oats",
    "ragi",
    "millet",
    "quinoa",
    "butter",
    "ghee",
    "cheese",
    "paneer",
    "cocoa",
    "chocolate",
    "saffron",
    "kesar",
    "cardamom",
    "elaichi",
    "ginger",
    "coconut",
    "raisin",
    "dates",
    "soy",
    "whey",
)

_NON_FOOD_CATEGORY_HINTS = (
    "non-food",
    "non food",
    "electronics",
    "appliances",
    "apparel",
    "clothing",
    "hardware",
    "stationery",
    "cosmetics",
    "personal care",
    "household & cleaning",
    "household",
    "cleaning",
    "general non-food",
)

_NON_FOOD_TEXT_RE = re.compile(
    r"\b(?:watt|voltage|volt|usb[\s-]*[ac]?|bluetooth|hdmi|mah|charger|adapter|power\s*bank|earbuds|headphones|speaker|keyboard|mouse|led\s+bulb|polyester|cotton\s+shirt|shampoo|conditioner|face\s*wash|body\s*lotion|sunscreen|detergent|warranty)\b",
    re.IGNORECASE,
)
_FOOD_TEXT_RE = re.compile(
    r"\b(?:ingredients?\s*[:\-]|nutrition(?:al)?\s*(?:facts?|info(?:rmation)?)|fssai|kcal|carbohydrates?|saturated\s*fat|trans\s*fat|sodium|allergen(?:\s*advice)?|best\s+before|100%\s*veg(?:etarian)?)\b",
    re.IGNORECASE,
)


def classify_scope_and_subcategory(category: str | None, combined_text: str) -> tuple[str, str]:
    """Resolve regulatory_scope ('food_and_lmpc' | 'lmpc_only') and food_sub_category."""
    cat_low = (category or "").strip().lower()
    text_low = (combined_text or "").lower()

    # 1. Explicit non-food categories
    if any(hint in cat_low for hint in _NON_FOOD_CATEGORY_HINTS):
        return "lmpc_only", "non_food_commodity"

    # 2. Explicit specific food sub-categories
    if "tea" in cat_low or "coffee" in cat_low or "spice" in cat_low:
        return "food_and_lmpc", "tea_coffee_spices"
    if "beverage" in cat_low or "liquid" in cat_low or "drink" in cat_low or "juice" in cat_low:
        return "food_and_lmpc", "liquid_beverage"
    if "supplement" in cat_low or "nutraceutical" in cat_low:
        return "food_and_lmpc", "supplement_nutraceutical"
    if "imported food" in cat_low or "imported" in cat_low:
        return "food_and_lmpc", "imported_food"

    # 3. Default / ambiguous category ("FMCG / Packaged Food", "Food & Beverage", "Other", or blank)
    has_non_food_cues = bool(_NON_FOOD_TEXT_RE.search(text_low))
    has_food_cues = bool(_FOOD_TEXT_RE.search(text_low))

    if has_non_food_cues and not has_food_cues:
        return "lmpc_only", "non_food_commodity"

    if (cat_low == "other" or not cat_low) and not has_food_cues:
        return "lmpc_only", "non_food_commodity"

    # Detect food sub-category from label/listing text
    if re.search(r"\b(?:not\s+for\s+medicinal\s+use|nutraceutical|whey\s+protein|dietary\s+supplement|health\s+supplement|capsule|multivitamin)\b", text_low):
        return "food_and_lmpc", "supplement_nutraceutical"
    if re.search(r"\b(?:imported\s+by|importer\s*:|country\s+of\s+origin\s*:\s*(?!india)[a-z]+)\b", text_low):
        return "food_and_lmpc", "imported_food"
    if re.search(r"\b(?:green\s+tea|black\s+tea|masala\s+tea|tea\s+leaves|whole\s+spice|turmeric\s+powder|chilli\s+powder|coriander\s+powder|cumin|pepper|coffee\s+beans|instant\s+coffee)\b", text_low):
        return "food_and_lmpc", "tea_coffee_spices"
    if re.search(r"\b(?:per\s*100\s*ml|net\s*(?:vol|volume)\s*[:.]?\s*\d+\s*(?:ml|l\b)|carbonated\s+water|fruit\s+drink|fruit\s+juice|energy\s+drink|ready\s+to\s+drink)\b", text_low):
        return "food_and_lmpc", "liquid_beverage"

    return "food_and_lmpc", "general_packaged_food"


@dataclass(frozen=True)
class StatutoryClauseDef:
    rule_id: str
    regulation_name: str
    clause_or_schedule: str
    effective_date: str
    legal_status: str  # enforceable | upcoming_draft | superseded
    applicable_categories: tuple[str, ...]
    exemptions_and_provisos: str


STATUTORY_CLAUSES: tuple[StatutoryClauseDef, ...] = (
    StatutoryClauseDef(
        rule_id="FSSAI-LD-5-1",
        regulation_name="FSSAI (Labelling and Display) Regulations, 2020",
        clause_or_schedule="Chapter II, Regulation 5(1)",
        effective_date="2022-01-01",
        legal_status="enforceable",
        applicable_categories=("all_food",),
        exemptions_and_provisos="Must accurately indicate true nature of food; coined/fancy names require generic descriptor.",
    ),
    StatutoryClauseDef(
        rule_id="FSSAI-LD-5-2",
        regulation_name="FSSAI (Labelling and Display) Regulations, 2020",
        clause_or_schedule="Chapter II, Regulation 5(2) (Ingredients, QUID & Allergens)",
        effective_date="2022-01-01",
        legal_status="enforceable",
        applicable_categories=("all_food",),
        exemptions_and_provisos="Single-ingredient foods are exempt from listing ingredients. QUID % applies where characterizing ingredient is emphasized.",
    ),
    StatutoryClauseDef(
        rule_id="FSSAI-LD-5-3",
        regulation_name="FSSAI (Labelling and Display) Regulations, 2020",
        clause_or_schedule="Chapter II, Regulation 5(3) (Nutritional Information)",
        effective_date="2022-01-01",
        legal_status="enforceable",
        applicable_categories=("all_food",),
        exemptions_and_provisos="Single-ingredient minimally processed foods, tea/herbal infusions (no nutritive additives), coffee/chicory, and whole/mixed spices are exempt UNLESS a nutrition/health claim is made.",
    ),
    StatutoryClauseDef(
        rule_id="FSSAI-LD-5-4",
        regulation_name="FSSAI (Labelling and Display) Regulations, 2020",
        clause_or_schedule="Chapter II, Regulation 5(4) (Veg / Non-Veg Symbol)",
        effective_date="2022-01-01",
        legal_status="enforceable",
        applicable_categories=("all_food",),
        exemptions_and_provisos="Green dot in square for Vegetarian; Brown triangle (2020 Regs) / legacy emblem in square for Non-Vegetarian.",
    ),
    StatutoryClauseDef(
        rule_id="FSSAI-LD-5-5",
        regulation_name="FSSAI (Labelling and Display) Regulations, 2020",
        clause_or_schedule="Chapter II, Regulation 5(5) (Declaration of Food Additives)",
        effective_date="2022-01-01",
        legal_status="enforceable",
        applicable_categories=("all_food",),
        exemptions_and_provisos="Functional class name must appear alongside specific chemical name or INS number.",
    ),
    StatutoryClauseDef(
        rule_id="FSSAI-LD-5-7",
        regulation_name="FSSAI (Labelling and Display) Regulations, 2020",
        clause_or_schedule="Chapter II, Regulation 5(6)–5(7) (FBO Details, FSSAI Logo & 14-Digit Licence)",
        effective_date="2022-01-01",
        legal_status="enforceable",
        applicable_categories=("all_food",),
        exemptions_and_provisos="Valid 14-digit FSSAI Licence No. (starting 1 or 2) with FSSAI logo must appear cleanly on label.",
    ),
    StatutoryClauseDef(
        rule_id="FSSAI-LD-5-9-10",
        regulation_name="FSSAI (Labelling and Display) Regulations, 2020",
        clause_or_schedule="Chapter II, Regulation 5(9)–5(10) (Batch/Lot & Date Marking)",
        effective_date="2022-01-01",
        legal_status="enforceable",
        applicable_categories=("all_food",),
        exemptions_and_provisos="Batch/Lot identification and Expiry/Best-Before/Use-By date mandatory on physical pack.",
    ),
    StatutoryClauseDef(
        rule_id="FSSAI-LD-5-12",
        regulation_name="FSSAI (Labelling and Display) Regulations, 2020",
        clause_or_schedule="Chapter II, Regulation 5(12) (Country of Origin & Importer Details)",
        effective_date="2022-01-01",
        legal_status="enforceable",
        applicable_categories=("imported_food", "all_food"),
        exemptions_and_provisos="Mandatory for all imported foods; domestic manufactures remain covered under LMPC / FSSAI manufacturer address rules.",
    ),
    StatutoryClauseDef(
        rule_id="FSSAI-AC-2018-SCH1",
        regulation_name="FSSAI (Advertising and Claims) Regulations, 2018",
        clause_or_schedule="Regulation 6 & Schedule I (Nutrient Content Claims)",
        effective_date="2019-07-01",
        legal_status="enforceable",
        applicable_categories=("all_food",),
        exemptions_and_provisos="Thresholds verified using ICMR-NIN Protein RDA (54g/day) and Schedule I limits per 100g/100ml.",
    ),
    StatutoryClauseDef(
        rule_id="FSSAI-ADD-2011",
        regulation_name="FSSAI (Food Products Standards & Food Additives) Regulations, 2011",
        clause_or_schedule="Chapter 3 & Appendix A (Synthetic Colours, Sweeteners, Preservatives)",
        effective_date="2011-08-05",
        legal_status="enforceable",
        applicable_categories=("all_food",),
        exemptions_and_provisos="Only 8 permitted synthetic colours allowed up to category limits; industrial dyes (Metanil Yellow, Rhodamine B, Sudan) banned; Aspartame requires PKU warning.",
    ),
    StatutoryClauseDef(
        rule_id="FSSAI-PKG-2018-CL3",
        regulation_name="FSSAI (Packaging) Regulations, 2018",
        clause_or_schedule="Clause 3 & Schedules (Food-Grade Packaging & Migration Limits)",
        effective_date="2019-07-01",
        legal_status="enforceable",
        applicable_categories=("all_food",),
        exemptions_and_provisos="Requires food-grade primary contact material (no newspaper/unapproved recycled plastics). Lab migration limits cannot be optically measured from label scan alone.",
    ),
    StatutoryClauseDef(
        rule_id="FSSAI-NUTRA-2016",
        regulation_name="FSSAI (Health Supplements, Nutraceuticals, FSDU, FSMP) Regulations, 2016",
        clause_or_schedule="Regulation 4–6 (Advisory Warnings, Daily Usage & % RDA)",
        effective_date="2018-01-01",
        legal_status="enforceable",
        applicable_categories=("supplement_nutraceutical",),
        exemptions_and_provisos="Applicable to health supplements/nutraceuticals: mandates 'NOT FOR MEDICINAL USE', 'STORE OUT OF REACH OF CHILDREN', daily dosage advisory, and % RDA.",
    ),
    StatutoryClauseDef(
        rule_id="LMPC-2011-R6",
        regulation_name="Legal Metrology (Packaged Commodities) Rules, 2011",
        clause_or_schedule="Rule 6(1) & 2021/2022 Amendments (Rule 6(1)(d) Mfg Date & 6(1)(da) Unit Sale Price)",
        effective_date="2024-01-01",
        legal_status="enforceable",
        applicable_categories=("all_food", "non_food_commodity"),
        exemptions_and_provisos="Unit Sale Price exempt if MRP == Unit Sale Price or multi-piece combo; Rule 6(10) (eff. 2018-01-01) exempts Mfg Date display on e-commerce listings.",
    ),
    StatutoryClauseDef(
        rule_id="LMPC-2011-R6-10A",
        regulation_name="Legal Metrology (Packaged Commodities) Amendment Rules, 2026",
        clause_or_schedule="Rule 6(10A) (E-Commerce Searchable Country of Origin Filter)",
        effective_date="2026-07-01",
        legal_status="enforceable",
        applicable_categories=("e_commerce",),
        exemptions_and_provisos="Platform-level e-commerce search filter obligation for imported commodities; not penalized at single-product label level.",
    ),
    StatutoryClauseDef(
        rule_id="FSSAI-DRAFT-BOLD-2024",
        regulation_name="FSSAI 44th Meeting Draft Proposal (Labelling & Display Amendment)",
        clause_or_schedule="Draft Proposal (July 2024): Bold & Increased Font for Total Sugar, Salt & Saturated Fat + % RDA",
        effective_date="Pending Final Notification",
        legal_status="upcoming_draft",
        applicable_categories=("all_food",),
        exemptions_and_provisos="PROPOSED / NOT YET ENFORCEABLE: Never penalized in compliance score until finalized with effective rollout date (July 1 min 180 days post-gazette).",
    ),
    StatutoryClauseDef(
        rule_id="FSSAI-DRAFT-FOPNL-HEX",
        regulation_name="Front-of-Pack Nutrition Labelling (FoPNL) HFSS Draft Framework",
        clause_or_schedule="Proposed Red Hexagonal Warning Labels ('HIGH FAT / HIGH SUGAR / HIGH SALT')",
        effective_date="Pending Final Notification & 365-Day Window",
        legal_status="upcoming_draft",
        applicable_categories=("all_food",),
        exemptions_and_provisos="UPCOMING REQUIREMENT / NOT CURRENTLY ENFORCEABLE: Tracked for readiness only; zero penalty weight.",
    ),
)
