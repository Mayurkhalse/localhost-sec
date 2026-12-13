"""
Behavioral Anomaly Detection (Sprint 07 Phase 3).
Explainable deterministic statistical baselines (Welford online mean/variance) with
tenant/range isolation, cold-start protection, missing-telemetry rejection, and dedup.
"""

import math
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.db.models import AnomalyRecord, BehavioralBaseline

BASELINE_VERSION = "behav-v1"
MIN_BASELINE_SAMPLES = 5


class BehavioralAnomalyOutput(BaseModel):
    anomaly_id: Optional[str] = None
    scope_id: str
    entity: str
    metric_name: str
    observation_window_s: int = 300
    baseline_value: float
    observed_value: float
    deviation_score: float
    confidence: float = Field(0.0, ge=0.0, le=1.0)
    severity: str
    reason: str
    supporting_events: List[str] = Field(default_factory=list)
    baseline_version: str = BASELINE_VERSION
    cold_start: bool = False
    status: str = "OK"  # OK | ANOMALY | COLD_START | MISSING_TELEMETRY | DUPLICATE
    detected_at: str


class BehavioralAnomalyEngine:
    """Deterministic, scope-isolated statistical baseline and anomaly detector."""

    def __init__(self, min_samples: int = MIN_BASELINE_SAMPLES, z_threshold: float = 3.0) -> None:
        self.min_samples = max(3, int(min_samples))
        self.z_threshold = max(1.5, float(z_threshold))
        self._seen_events: set[str] = set()

    def evaluate_metric(
        self,
        db: Session,
        scope_id: str,
        entity: str,
        metric_name: str,
        observed_value: Any,
        event_id: Optional[str] = None,
        observation_window_s: int = 300,
    ) -> BehavioralAnomalyOutput:
        now_iso = datetime.now(timezone.utc).isoformat()
        scope = (scope_id or "default").strip()
        ent = (entity or "").strip()
        metric = (metric_name or "").strip()

        if isinstance(observed_value, bool) or observed_value is None:
            return BehavioralAnomalyOutput(
                scope_id=scope,
                entity=ent,
                metric_name=metric,
                baseline_value=0.0,
                observed_value=0.0,
                deviation_score=0.0,
                confidence=0.0,
                severity="low",
                reason="Missing or boolean telemetry rejected (not classified as normal)",
                status="MISSING_TELEMETRY",
                detected_at=now_iso,
            )
        try:
            val = float(observed_value)
        except (TypeError, ValueError):
            return BehavioralAnomalyOutput(
                scope_id=scope,
                entity=ent,
                metric_name=metric,
                baseline_value=0.0,
                observed_value=0.0,
                deviation_score=0.0,
                confidence=0.0,
                severity="low",
                reason="Non-numeric telemetry rejected",
                status="MISSING_TELEMETRY",
                detected_at=now_iso,
            )
        if math.isnan(val) or math.isinf(val):
            return BehavioralAnomalyOutput(
                scope_id=scope,
                entity=ent,
                metric_name=metric,
                baseline_value=0.0,
                observed_value=0.0,
                deviation_score=0.0,
                confidence=0.0,
                severity="low",
                reason="Non-finite telemetry (NaN/Inf) rejected",
                status="MISSING_TELEMETRY",
                detected_at=now_iso,
            )

        if event_id:
            dedup_key = f"{scope}:{ent}:{metric}:{event_id}"
            if dedup_key in self._seen_events:
                return BehavioralAnomalyOutput(
                    scope_id=scope,
                    entity=ent,
                    metric_name=metric,
                    baseline_value=val,
                    observed_value=val,
                    deviation_score=0.0,
                    confidence=0.0,
                    severity="low",
                    reason="Duplicate event suppressed without inflating baseline or score",
                    supporting_events=[event_id],
                    status="DUPLICATE",
                    detected_at=now_iso,
                )
            self._seen_events.add(dedup_key)

        bl = db.query(BehavioralBaseline).filter_by(scope_id=scope, entity=ent, metric_name=metric).first()
        if not bl:
            bl = BehavioralBaseline(
                baseline_id=uuid.uuid4(),
                scope_id=scope,
                entity=ent,
                metric_name=metric,
                sample_count=0,
                mean_value=0.0,
                m2_value=0.0,
                baseline_version=BASELINE_VERSION,
            )
            db.add(bl)
            db.flush()

        n = int(bl.sample_count)
        mean = float(bl.mean_value)
        m2 = float(bl.m2_value)

        if n < self.min_samples:
            new_n = n + 1
            delta = val - mean
            new_mean = mean + delta / new_n
            delta2 = val - new_mean
            new_m2 = m2 + delta * delta2
            bl.sample_count = new_n
            bl.mean_value = round(new_mean, 4)
            bl.m2_value = round(new_m2, 4)
            bl.updated_at = datetime.now(timezone.utc)
            db.commit()
            return BehavioralAnomalyOutput(
                scope_id=scope,
                entity=ent,
                metric_name=metric,
                observation_window_s=observation_window_s,
                baseline_value=round(new_mean, 4),
                observed_value=val,
                deviation_score=0.0,
                confidence=0.0,
                severity="low",
                reason=f"Cold-start baseline calibration ({new_n}/{self.min_samples} samples)",
                supporting_events=[event_id] if event_id else [],
                cold_start=True,
                status="COLD_START",
                detected_at=now_iso,
            )

        variance = max(1e-6, m2 / max(1, n - 1))
        stddev = math.sqrt(variance)
        # If baseline is constant (stddev ~ 0), require meaningful relative/absolute shift
        eff_std = max(stddev, max(1.0, abs(mean) * 0.1))
        z_score = abs(val - mean) / eff_std

        if z_score >= self.z_threshold:
            conf = round(min(0.98, max(0.5, 0.5 + (z_score - self.z_threshold) * 0.1)), 4)
            sev = "critical" if z_score >= 6.0 else "high" if z_score >= 4.5 else "medium"
            reason = (
                f"Behavioral anomaly on {ent}.{metric}: observed={val:.2f} vs "
                f"baseline={mean:.2f} (z={z_score:.2f} >= {self.z_threshold})"
            )
            rec = AnomalyRecord(
                anomaly_id=uuid.uuid4(),
                scope_id=scope,
                entity=ent,
                metric_name=metric,
                observation_window_s=observation_window_s,
                baseline_value=round(mean, 4),
                observed_value=round(val, 4),
                deviation_score=round(z_score, 4),
                confidence=conf,
                severity=sev,
                reason=reason,
                supporting_events=[event_id] if event_id else [],
                baseline_version=BASELINE_VERSION,
            )
            db.add(rec)
            db.commit()
            return BehavioralAnomalyOutput(
                anomaly_id=str(rec.anomaly_id),
                scope_id=scope,
                entity=ent,
                metric_name=metric,
                observation_window_s=observation_window_s,
                baseline_value=round(mean, 4),
                observed_value=round(val, 4),
                deviation_score=round(z_score, 4),
                confidence=conf,
                severity=sev,
                reason=reason,
                supporting_events=[event_id] if event_id else [],
                status="ANOMALY",
                detected_at=now_iso,
            )

        # Normal observation updates baseline
        new_n = n + 1
        delta = val - mean
        new_mean = mean + delta / new_n
        delta2 = val - new_mean
        bl.sample_count = new_n
        bl.mean_value = round(new_mean, 4)
        bl.m2_value = round(m2 + delta * delta2, 4)
        bl.updated_at = datetime.now(timezone.utc)
        db.commit()
        return BehavioralAnomalyOutput(
            scope_id=scope,
            entity=ent,
            metric_name=metric,
            observation_window_s=observation_window_s,
            baseline_value=round(mean, 4),
            observed_value=round(val, 4),
            deviation_score=round(z_score, 4),
            confidence=0.1,
            severity="low",
            reason="Observation within expected baseline",
            supporting_events=[event_id] if event_id else [],
            status="OK",
            detected_at=now_iso,
        )

    def list_anomalies(
        self, db: Session, scope_id: Optional[str] = None, limit: int = 50, offset: int = 0
    ) -> List[Dict[str, Any]]:
        q = db.query(AnomalyRecord)
        if scope_id:
            q = q.filter(AnomalyRecord.scope_id == scope_id.strip())
        rows = q.order_by(AnomalyRecord.detected_at.desc()).offset(max(0, offset)).limit(max(1, min(200, limit))).all()
        return [
            {
                "anomaly_id": str(r.anomaly_id),
                "scope_id": r.scope_id,
                "entity": r.entity,
                "metric_name": r.metric_name,
                "baseline_value": float(r.baseline_value),
                "observed_value": float(r.observed_value),
                "deviation_score": float(r.deviation_score),
                "confidence": float(r.confidence),
                "severity": r.severity,
                "reason": r.reason,
                "baseline_version": r.baseline_version,
                "detected_at": r.detected_at.isoformat(),
            }
            for r in rows
        ]


behavioral_engine = BehavioralAnomalyEngine()
