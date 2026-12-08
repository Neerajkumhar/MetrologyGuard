import csv
from io import StringIO

from app.models import DeclarationResult, Inspection, User


def generate_csv_export(rows: list[tuple[Inspection, list[DeclarationResult], User | None]]) -> bytes:
    """Export filtered inspection records and violation summaries as UTF-8 CSV."""
    buf = StringIO()
    writer = csv.DictWriter(
        buf,
        fieldnames=[
            "reference_code",
            "product_name",
            "brand",
            "category",
            "source_type",
            "source_url",
            "compliance_score",
            "status",
            "failed_rules",
            "warning_rules",
            "inspector_name",
            "created_at",
        ],
    )
    writer.writeheader()
    for insp, results, user in rows:
        failed = [r.rule_code for r in results if r.severity == "critical"]
        warned = [r.rule_code for r in results if r.severity == "warning"]
        writer.writerow(
            {
                "reference_code": insp.reference_code,
                "product_name": insp.product_name,
                "brand": insp.brand or "",
                "category": insp.category,
                "source_type": insp.source_type,
                "source_url": insp.source_url or "",
                "compliance_score": insp.compliance_score,
                "status": insp.status,
                "failed_rules": ",".join(failed),
                "warning_rules": ",".join(warned),
                "inspector_name": user.name if user else "",
                "created_at": str(insp.created_at)[:19],
            }
        )
    return buf.getvalue().encode("utf-8")
