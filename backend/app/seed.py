import json
import bcrypt
from sqlmodel import Session, select

from app.models import DeclarationResult, Inspection, RuleConfig, SystemSettings, User

DEFAULT_RULES = [
    ("R-01", "Manufacturer / Packer / Importer", 18, 7),
    ("R-02", "Generic / Common Name", 18, 7),
    ("R-03", "Net Quantity & Standard Units", 18, 7),
    ("R-04", "Maximum Retail Price (MRP)", 18, 7),
    ("R-05", "Month & Year of Mfg / Pkg / Import", 18, 7),
    ("R-06", "Consumer Care Details", 18, 7),
    ("R-07", "Font Size & Readability", 18, 7),
    ("R-08", "PDP Placement Check", 18, 7),
    ("R-09", "Ingredients & Additive Declarations", 18, 7),
    ("R-10", "Nutritional Information & Claims", 18, 7),
    ("R-11", "Veg / Non-Veg Symbol & Allergens", 18, 7),
    ("R-12", "FSSAI Logo, Licence, Batch & Expiry", 18, 7),
]


def _hash(pw: str) -> str:
    return bcrypt.hashpw(pw.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def seed_initial_data(session: Session) -> None:
    """Idempotently seed demo users, rules, settings, and sample inspections."""
    admin = session.exec(select(User).where(User.email == "admin@complilens.local")).first()
    if not admin:
        admin = User(
            name="Dr. Rajesh Verma (Senior LMO)",
            email="admin@complilens.local",
            password_hash=_hash("admin123"),
            role="admin",
            badge_id="LMO-ADM-01",
            is_active=True,
        )
        session.add(admin)
        session.commit()
        session.refresh(admin)

    inspector = session.exec(select(User).where(User.email == "inspector@complilens.local")).first()
    if not inspector:
        inspector = User(
            name="Ananya Sharma (Field Inspector)",
            email="inspector@complilens.local",
            password_hash=_hash("inspector123"),
            role="inspector",
            badge_id="LMO-INSP-14",
            is_active=True,
        )
        session.add(inspector)
        session.commit()
        session.refresh(inspector)

    for code, name, w_crit, w_warn in DEFAULT_RULES:
        existing_rule = session.exec(select(RuleConfig).where(RuleConfig.rule_code == code)).first()
        if not existing_rule:
            session.add(
                RuleConfig(
                    rule_code=code,
                    rule_name=name,
                    weight_critical=w_crit,
                    weight_warning=w_warn,
                    is_enabled=True,
                    updated_by=admin.id,
                )
            )

    settings_row = session.exec(select(SystemSettings)).first()
    if not settings_row:
        session.add(
            SystemSettings(
                min_blur_variance=80.0,
                min_contrast_score=25.0,
                min_font_ratio_pct=1.5,
                min_ocr_confidence=0.65,
                updated_by=admin.id,
            )
        )
    session.commit()

    existing_inspections = session.exec(select(Inspection)).first()
    if existing_inspections:
        return

    samples = [
        {
            "reference_code": "CL-2026-0001",
            "source_type": "image",
            "product_name": "Masala Oats Classic 500g",
            "brand": "Saffola Demo",
            "category": "Food & Beverage",
            "compliance_score": 100,
            "status": "compliant",
            "results": [
                ("R-01", "Manufacturer / Packer / Importer", "pass", "pass", "Mfd by Marico Ltd, Mumbai 400098", "All manufacturer details valid."),
                ("R-02", "Generic / Common Name", "pass", "pass", "Rolled Oats with Spices", "Generic name detected."),
                ("R-03", "Net Quantity & Standard Units", "pass", "pass", "Net Wt: 500 g", "Valid metric unit."),
                ("R-04", "Maximum Retail Price (MRP)", "pass", "pass", "MRP Rs. 199.00 (Incl. of all taxes)", "Valid MRP format."),
                ("R-05", "Month & Year of Mfg / Pkg / Import", "pass", "pass", "Pkd: 10/2026", "Valid manufacture/packing date."),
                ("R-06", "Consumer Care Details", "pass", "pass", "Customer Care: 1800-22-2248, customercare@example.in", "Consumer care valid."),
                ("R-07", "Font Size & Readability", "pass", "pass", "Font ratio 3.2%", "Sharpness and font proportions pass."),
                ("R-08", "PDP Placement Check", "pass", "pass", "PDP verified", "Net Qty and MRP present on PDP."),
            ],
        },
        {
            "reference_code": "CL-2026-0002",
            "source_type": "url",
            "source_url": "https://example-store.local/products/spice-mix-100g",
            "fetch_status": "ok",
            "product_name": "Royal Garam Masala 100g",
            "brand": "Royal Spices",
            "category": "Food & Beverage",
            "compliance_score": 64,
            "status": "non_compliant",
            "results": [
                ("R-01", "Manufacturer / Packer / Importer", "fail", "critical", None, "Missing complete manufacturer/packer address with PIN code."),
                ("R-02", "Generic / Common Name", "pass", "pass", "Blended Spices", "Generic name present."),
                ("R-03", "Net Quantity & Standard Units", "pass", "pass", "100 g", "Standard SI unit."),
                ("R-04", "Maximum Retail Price (MRP)", "pass", "pass", "MRP ₹85 (Incl. of all taxes)", "Valid MRP."),
                ("R-05", "Month & Year of Mfg / Pkg / Import", "fail", "critical", "Best Before 12/2027", "Only expiry/best-before found; Mfg/Pkd month & year missing."),
                ("R-06", "Consumer Care Details", "pass", "pass", "care@royalspices.example", "Email contact present."),
                ("R-07", "Font Size & Readability", "pass", "pass", "N/A - web thumbnail", "Web thumbnail advisory."),
                ("R-08", "PDP Placement Check", "pass", "pass", "Primary image", "Primary listing image checked."),
            ],
        },
        {
            "reference_code": "CL-2026-0003",
            "source_type": "image",
            "product_name": "Herbal Face Wash 150ml",
            "brand": "Botanica Care",
            "category": "Cosmetics & Personal Care",
            "compliance_score": 93,
            "status": "needs_review",
            "results": [
                ("R-01", "Manufacturer / Packer / Importer", "pass", "pass", "Mfd by Botanica Labs, Jaipur 302001", "Manufacturer address verified."),
                ("R-02", "Generic / Common Name", "pass", "pass", "Cleansing Gel", "Generic name found."),
                ("R-03", "Net Quantity & Standard Units", "pass", "pass", "Net Vol: 150 ml", "Valid metric volume."),
                ("R-04", "Maximum Retail Price (MRP)", "pass", "pass", "MRP Rs. 240.00 Incl. of all taxes", "Valid MRP."),
                ("R-05", "Month & Year of Mfg / Pkg / Import", "pass", "pass", "Mfg: Nov 2026", "Valid Mfg month & year."),
                ("R-06", "Consumer Care Details", "pass", "pass", "1800-103-4500", "Helpline detected."),
                ("R-07", "Font Size & Readability", "warning", "warning", "Font ratio 1.2%", "MRP font ratio below 1.5% threshold; verify physical height."),
                ("R-08", "PDP Placement Check", "pass", "pass", "PDP verified", "MRP and Net Qty on front panel."),
            ],
        },
    ]

    for sample in samples:
        insp = Inspection(
            reference_code=sample["reference_code"],
            inspector_id=inspector.id,
            source_type=sample["source_type"],
            source_url=sample.get("source_url"),
            fetch_status=sample.get("fetch_status"),
            product_name=sample["product_name"],
            brand=sample["brand"],
            category=sample["category"],
            compliance_score=sample["compliance_score"],
            status=sample["status"],
            inspector_notes="Seeded demonstration inspection record.",
        )
        session.add(insp)
        session.commit()
        session.refresh(insp)

        for code, name, st, sev, val, msg in sample["results"]:
            session.add(
                DeclarationResult(
                    inspection_id=insp.id,
                    rule_code=code,
                    rule_name=name,
                    status=st,
                    severity=sev,
                    extracted_value=val,
                    source_panel="pdp",
                    bbox_json=json.dumps([20, 20, 120, 30]) if val else None,
                    message=msg,
                )
            )
    session.commit()
