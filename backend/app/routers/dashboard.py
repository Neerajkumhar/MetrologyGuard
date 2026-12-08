from collections import Counter
from fastapi import APIRouter, Depends, Query
from sqlmodel import Session, select

from app.auth import get_current_user
from app.db import get_session
from app.models import DeclarationResult, Inspection, User

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/stats")
def get_dashboard_stats(
    mine_only: bool = Query(False),
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    stmt = select(Inspection).order_by(Inspection.created_at.desc())
    if mine_only:
        stmt = stmt.where(Inspection.inspector_id == current_user.id)
    inspections = session.exec(stmt).all()

    total = len(inspections)
    compliant = sum(1 for i in inspections if i.status == "compliant")
    needs_review = sum(1 for i in inspections if i.status == "needs_review")
    non_compliant = sum(1 for i in inspections if i.status == "non_compliant")
    compliance_rate = round((compliant / total) * 100.0, 1) if total else 0.0

    insp_ids = [i.id for i in inspections if i.id is not None]
    violation_counts: Counter[str] = Counter()
    rule_labels: dict[str, str] = {}
    if insp_ids:
        results = session.exec(select(DeclarationResult).where(DeclarationResult.inspection_id.in_(insp_ids))).all()
        for r in results:
            rule_labels[r.rule_code] = r.rule_name
            if r.severity in {"critical", "warning"}:
                violation_counts[r.rule_code] += 1

    breakdown = [
        {
            "rule_code": code,
            "rule_name": rule_labels.get(code, code),
            "violations": count,
        }
        for code, count in sorted(violation_counts.items())
    ]

    recent = [
        {
            "id": i.id,
            "reference_code": i.reference_code,
            "product_name": i.product_name,
            "source_type": i.source_type,
            "compliance_score": i.compliance_score,
            "status": i.status,
            "created_at": i.created_at.isoformat(),
        }
        for i in inspections[:8]
    ]

    return {
        "total_inspections": total,
        "compliant_count": compliant,
        "needs_review_count": needs_review,
        "non_compliant_count": non_compliant,
        "compliance_rate_pct": compliance_rate,
        "violation_breakdown": breakdown,
        "recent_inspections": recent,
    }
