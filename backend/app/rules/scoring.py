from typing import Sequence
from app.models import DeclarationResult, RuleConfig, SystemSettings


def compute_score_and_status(
    severities_by_rule: Sequence[tuple[str, str]],
    rule_configs: Sequence[RuleConfig],
    avg_ocr_confidence: float,
    settings: SystemSettings,
) -> tuple[int, str]:
    """Compute weighted compliance score (0..100) and deterministic overall status."""
    cfg_map = {r.rule_code: r for r in rule_configs}
    score = 100
    has_critical = False
    has_warning = False

    for code, severity in severities_by_rule:
        cfg = cfg_map.get(code)
        if cfg is not None and not cfg.is_enabled:
            continue
        w_crit = cfg.weight_critical if cfg else 18
        w_warn = cfg.weight_warning if cfg else 7
        sev = severity.lower()
        if sev == "critical":
            has_critical = True
            score -= w_crit
        elif sev == "warning":
            has_warning = True
            score -= w_warn

    clamped = max(0, min(100, score))
    if has_critical:
        return clamped, "non_compliant"
    if has_warning or avg_ocr_confidence < settings.min_ocr_confidence:
        return clamped, "needs_review"
    return clamped, "compliant"


def recompute_from_declarations(
    declarations: Sequence[DeclarationResult],
    rule_configs: Sequence[RuleConfig],
    avg_ocr_confidence: float,
    settings: SystemSettings,
) -> tuple[int, str]:
    """Recalculate score and status after manual inspector verification."""
    pairs = [(d.rule_code, d.severity) for d in declarations]
    return compute_score_and_status(pairs, rule_configs, avg_ocr_confidence, settings)
