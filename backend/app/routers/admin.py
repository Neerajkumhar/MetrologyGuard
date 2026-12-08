from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlmodel import Session, select

from app.auth import hash_password, require_admin
from app.db import get_session
from app.models import RuleConfig, SystemSettings, User
from app.routers.auth import UserPublic, to_public

router = APIRouter(prefix="/api/admin", tags=["admin"])


class CreateUserRequest(BaseModel):
    name: str
    email: str
    password: str
    role: str = "inspector"
    badge_id: str = "LMO-NEW"


class UpdateUserRequest(BaseModel):
    name: Optional[str] = None
    role: Optional[str] = None
    badge_id: Optional[str] = None
    is_active: Optional[bool] = None


class UpdateRuleRequest(BaseModel):
    weight_critical: Optional[int] = None
    weight_warning: Optional[int] = None
    is_enabled: Optional[bool] = None


class UpdateSettingsRequest(BaseModel):
    min_blur_variance: Optional[float] = None
    min_contrast_score: Optional[float] = None
    min_font_ratio_pct: Optional[float] = None
    min_ocr_confidence: Optional[float] = None


@router.get("/users", response_model=list[UserPublic])
def list_users(
    _: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    users = session.exec(select(User).order_by(User.id)).all()
    return [to_public(u) for u in users]


@router.post("/users", response_model=UserPublic, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: CreateUserRequest,
    _: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    email = payload.email.strip().lower()
    if payload.role not in {"inspector", "admin"}:
        raise HTTPException(status_code=400, detail="Role must be 'inspector' or 'admin'")
    if session.exec(select(User).where(User.email == email)).first():
        raise HTTPException(status_code=409, detail="Email already registered")
    user = User(
        name=payload.name.strip(),
        email=email,
        password_hash=hash_password(payload.password),
        role=payload.role,
        badge_id=payload.badge_id.strip(),
        is_active=True,
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return to_public(user)


@router.patch("/users/{user_id}", response_model=UserPublic)
def update_user(
    user_id: int,
    payload: UpdateUserRequest,
    _: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    user = session.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if payload.name is not None:
        user.name = payload.name.strip()
    if payload.role is not None:
        if payload.role not in {"inspector", "admin"}:
            raise HTTPException(status_code=400, detail="Role must be 'inspector' or 'admin'")
        user.role = payload.role
    if payload.badge_id is not None:
        user.badge_id = payload.badge_id.strip()
    if payload.is_active is not None:
        user.is_active = payload.is_active
    session.add(user)
    session.commit()
    session.refresh(user)
    return to_public(user)


@router.get("/rules", response_model=list[RuleConfig])
def list_rules(
    _: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    return session.exec(select(RuleConfig).order_by(RuleConfig.rule_code)).all()


@router.patch("/rules/{rule_code}", response_model=RuleConfig)
def update_rule(
    rule_code: str,
    payload: UpdateRuleRequest,
    admin: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    rule = session.exec(select(RuleConfig).where(RuleConfig.rule_code == rule_code)).first()
    if not rule:
        raise HTTPException(status_code=404, detail="Rule not found")
    if payload.weight_critical is not None:
        rule.weight_critical = max(0, payload.weight_critical)
    if payload.weight_warning is not None:
        rule.weight_warning = max(0, payload.weight_warning)
    if payload.is_enabled is not None:
        rule.is_enabled = payload.is_enabled
    rule.updated_by = admin.id
    rule.updated_at = datetime.now(timezone.utc)
    session.add(rule)
    session.commit()
    session.refresh(rule)
    return rule


@router.get("/settings", response_model=SystemSettings)
def get_system_settings(
    _: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    row = session.exec(select(SystemSettings)).first()
    if not row:
        raise HTTPException(status_code=404, detail="System settings not initialized")
    return row


@router.patch("/settings", response_model=SystemSettings)
def update_system_settings(
    payload: UpdateSettingsRequest,
    admin: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    row = session.exec(select(SystemSettings)).first()
    if not row:
        raise HTTPException(status_code=404, detail="System settings not initialized")
    if payload.min_blur_variance is not None:
        row.min_blur_variance = max(0.0, payload.min_blur_variance)
    if payload.min_contrast_score is not None:
        row.min_contrast_score = max(0.0, payload.min_contrast_score)
    if payload.min_font_ratio_pct is not None:
        row.min_font_ratio_pct = max(0.1, payload.min_font_ratio_pct)
    if payload.min_ocr_confidence is not None:
        row.min_ocr_confidence = min(1.0, max(0.0, payload.min_ocr_confidence))
    row.updated_by = admin.id
    row.updated_at = datetime.now(timezone.utc)
    session.add(row)
    session.commit()
    session.refresh(row)
    return row
