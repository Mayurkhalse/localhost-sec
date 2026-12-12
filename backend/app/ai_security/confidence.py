"""
Confidence Assessment & Calibration for Domain C.
Model-generated confidence is NOT treated as calibrated probability; it is bounded
and penalized by evidence gaps, injection warnings, or unverified claims.
"""

from backend.app.ai_security.context_builder import ScopedSecurityContext


def calibrate_confidence(
    raw_model_confidence: float,
    context: ScopedSecurityContext,
    verified_evidence_count: int,
    unverified_warnings: int,
) -> float:
    base = max(0.0, min(1.0, float(raw_model_confidence)))
    total_ev = max(1, len(context.evidence_items))
    coverage = min(1.0, verified_evidence_count / total_ev)
    penalty = min(0.4, 0.15 * unverified_warnings)
    calibrated = max(0.05, min(0.99, (0.65 * base + 0.35 * coverage) - penalty))
    return round(calibrated, 4)
