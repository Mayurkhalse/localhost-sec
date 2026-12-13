"""
Explainable Risk Scoring & Incident Prioritization Engine (Sprint 06 / 06.1).
Bounded [0.0, 100.0] deterministic heuristic scoring; never overrides AEGIS severity
or authorizes defense execution from threat-intel reputation alone.
"""

import math
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class RiskScoreBreakdown(BaseModel):
    total_score: float = Field(..., ge=0.0, le=100.0)
    priority_tier: str  # P1_CRITICAL | P2_HIGH | P3_MEDIUM | P4_LOW
    severity_component: float
    confidence_component: float
    correlation_component: float
    asset_criticality_component: float
    intel_component: float
    factors: List[str] = Field(default_factory=list)


DEFAULT_SEVERITY_WEIGHTS: Dict[str, float] = {
    "critical": 40.0,
    "high": 30.0,
    "medium": 18.0,
    "low": 8.0,
}

DEFAULT_ASSET_CRITICALITY: Dict[str, float] = {
    "database": 15.0,
    "auth_service": 15.0,
    "admin_service": 14.0,
    "app_api": 10.0,
    "app_service": 10.0,
    "edge_gateway": 10.0,
    "ci_runner": 8.0,
    "internal_service": 7.0,
}


def _safe_unit_float(value: Any, default: float) -> float:
    """Safely parse and clamp to [0.0, 1.0], rejecting bool, NaN, inf, and non-numeric values."""
    if isinstance(value, bool) or value is None:
        return default
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    if math.isnan(num) or math.isinf(num):
        return default
    return max(0.0, min(1.0, num))


def _safe_pos_int(value: Any, default: int = 1, cap: int = 10_000) -> int:
    """Safely parse positive int >= 1, rejecting bool, NaN, inf, and non-numeric values."""
    if isinstance(value, bool) or value is None:
        return default
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    if math.isnan(num) or math.isinf(num):
        return default
    return max(1, min(cap, int(num)))


class RiskScoringEngine:
    """Reproducible, configurable deterministic heuristic risk prioritization calculator."""

    def __init__(
        self,
        severity_weights: Optional[Dict[str, float]] = None,
        asset_criticality: Optional[Dict[str, float]] = None,
    ) -> None:
        self.severity_weights = dict(severity_weights or DEFAULT_SEVERITY_WEIGHTS)
        self.asset_criticality = dict(asset_criticality or DEFAULT_ASSET_CRITICALITY)

    def score_incident(
        self,
        severity: str,
        confidence: Any = 0.85,
        detection_count: Any = 1,
        distinct_techniques: Any = 1,
        target_service: str = "app_api",
        intel_confidence: Any = 0.0,
    ) -> RiskScoreBreakdown:
        sev_key = (str(severity) if severity is not None else "medium").strip().lower()
        sev_comp = self.severity_weights.get(sev_key, 18.0)

        conf_clamped = _safe_unit_float(confidence, default=0.0)
        conf_comp = round(conf_clamped * 20.0, 2)

        det_cnt = _safe_pos_int(detection_count, default=1)
        tech_cnt = _safe_pos_int(distinct_techniques, default=1)
        corr_comp = round(min(15.0, (det_cnt - 1) * 3.0 + (tech_cnt - 1) * 6.0), 2)

        asset_comp = self.asset_criticality.get(target_service, 5.0)
        intel_clamped = _safe_unit_float(intel_confidence, default=0.0)
        intel_comp = round(intel_clamped * 10.0, 2)

        raw_total = sev_comp + conf_comp + corr_comp + asset_comp + intel_comp
        total = round(max(0.0, min(100.0, raw_total)), 2)

        if total >= 75.0:
            tier = "P1_CRITICAL"
        elif total >= 55.0:
            tier = "P2_HIGH"
        elif total >= 35.0:
            tier = "P3_MEDIUM"
        else:
            tier = "P4_LOW"

        factors = [
            f"AEGIS severity={sev_key.upper()} (+{sev_comp})",
            f"Detection confidence={conf_clamped:.2f} (+{conf_comp})",
            f"Correlation density={det_cnt} dets / {tech_cnt} techs (+{corr_comp})",
            f"Asset criticality ({target_service}) (+{asset_comp})",
        ]
        if intel_comp > 0:
            factors.append(f"Threat-intel enrichment (+{intel_comp})")

        return RiskScoreBreakdown(
            total_score=total,
            priority_tier=tier,
            severity_component=sev_comp,
            confidence_component=conf_comp,
            correlation_component=corr_comp,
            asset_criticality_component=asset_comp,
            intel_component=intel_comp,
            factors=factors,
        )


risk_scorer = RiskScoringEngine()
