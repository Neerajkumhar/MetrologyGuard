from datetime import datetime, timezone
from typing import Optional
from sqlmodel import Field, SQLModel


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class User(SQLModel, table=True):
    __tablename__ = "users"

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    email: str = Field(index=True, unique=True)
    password_hash: str
    role: str = Field(default="inspector")  # inspector | admin
    badge_id: str = Field(default="LMO-001")
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=utc_now)


class Inspection(SQLModel, table=True):
    __tablename__ = "inspections"

    id: Optional[int] = Field(default=None, primary_key=True)
    reference_code: str = Field(index=True, unique=True)
    inspector_id: int = Field(foreign_key="users.id", index=True)
    source_type: str = Field(default="image")  # image | url | hybrid
    source_url: Optional[str] = None
    fetch_status: Optional[str] = None  # ok | blocked | error | None
    product_name: str = Field(default="Unnamed Packaged Commodity", index=True)
    brand: Optional[str] = Field(default=None, index=True)
    category: str = Field(default="FMCG / Packaged Food", index=True)
    package_width_cm: Optional[float] = None
    package_height_cm: Optional[float] = None
    compliance_score: int = Field(default=0)
    status: str = Field(default="needs_review", index=True)  # compliant | needs_review | non_compliant
    inspector_notes: Optional[str] = None
    created_at: datetime = Field(default_factory=utc_now, index=True)
    updated_at: datetime = Field(default_factory=utc_now)


class InspectionImage(SQLModel, table=True):
    __tablename__ = "inspection_images"

    id: Optional[int] = Field(default=None, primary_key=True)
    inspection_id: int = Field(foreign_key="inspections.id", index=True)
    panel_type: str = Field(default="pdp")  # pdp | back | side | screenshot | evidence
    file_path: str
    annotated_path: Optional[str] = None
    detected_languages_json: str = Field(default="[]")
    pdp_pixel_height: int = Field(default=0)
    image_width: int = Field(default=0)
    image_height: int = Field(default=0)
    blur_score: float = Field(default=0.0)
    contrast_score: float = Field(default=0.0)
    ocr_raw_json: str = Field(default="[]")
    created_at: datetime = Field(default_factory=utc_now)


class DeclarationResult(SQLModel, table=True):
    __tablename__ = "declaration_results"

    id: Optional[int] = Field(default=None, primary_key=True)
    inspection_id: int = Field(foreign_key="inspections.id", index=True)
    rule_code: str = Field(index=True)  # R-01 .. R-08
    rule_name: str
    status: str  # pass | warning | fail
    severity: str  # pass | warning | critical
    extracted_value: Optional[str] = None
    verified_value: Optional[str] = None
    source_panel: Optional[str] = None
    source_image_id: Optional[int] = None
    bbox_json: Optional[str] = None
    estimated_font_mm: Optional[float] = None
    relative_font_pct: Optional[float] = None
    message: str = Field(default="")
    is_manually_overridden: bool = Field(default=False)


class RuleConfig(SQLModel, table=True):
    __tablename__ = "rule_configs"

    id: Optional[int] = Field(default=None, primary_key=True)
    rule_code: str = Field(index=True, unique=True)
    rule_name: str
    weight_critical: int = Field(default=18)
    weight_warning: int = Field(default=7)
    is_enabled: bool = Field(default=True)
    updated_by: Optional[int] = Field(default=None, foreign_key="users.id")
    updated_at: datetime = Field(default_factory=utc_now)


class SystemSettings(SQLModel, table=True):
    __tablename__ = "system_settings"

    id: Optional[int] = Field(default=None, primary_key=True)
    min_blur_variance: float = Field(default=80.0)
    min_contrast_score: float = Field(default=25.0)
    min_font_ratio_pct: float = Field(default=1.5)
    min_ocr_confidence: float = Field(default=0.65)
    updated_by: Optional[int] = Field(default=None, foreign_key="users.id")
    updated_at: datetime = Field(default_factory=utc_now)


class FoodComplianceAssessment(SQLModel, table=True):
    __tablename__ = "food_compliance_assessments"

    id: Optional[int] = Field(default=None, primary_key=True)
    inspection_id: int = Field(foreign_key="inspections.id", index=True, unique=True)
    regulatory_scope: str = Field(default="lmpc_only")  # food_and_lmpc | lmpc_only
    food_sub_category: str = Field(default="non_food_commodity")
    profile_json: str = Field(default="[]")
    ingredients_json: str = Field(default="{}")
    nutrition_json: str = Field(default="{}")
    regulatory_json: str = Field(default="[]")
    narratives_json: str = Field(default="{}")
    vision_symbols_json: str = Field(default="{}")
    updated_at: datetime = Field(default_factory=utc_now)
