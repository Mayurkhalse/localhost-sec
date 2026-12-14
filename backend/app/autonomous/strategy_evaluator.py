"""
Defense Strategy Evaluator (Sprint 11).
Compares candidate 8-head defensive strategies against Domain A / DDPS Ω1-Ω5 invariants
and persisted simulation evaluations. Never executes actions or mutates policy weights.
"""

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from backend.app.ddps.policy_stack import DynamicDefensivePolicyStack
from backend.app.enterprise.audit_service import audit_service
from backend.app.schemas.models import DefensiveActionProposal
from backend.db.models import EvaluationResult, SecurityIncident, StrategyEvaluationRecord


_DEFAULT_STRATEGIES: List[Dict[str, Any]] = [
    {
        "name": "conservative_rate_limit",
        "action": {
            "edge_rate_limit_level": 1,
            "connection_limit_level": 1,
            "app_quota_level": 1,
            "auth_throttle_level": 1,
            "app_concurrency_level": 0,
            "segmentation_mode": 0,
            "egress_limit_level": 0,
            "workload_priority_level": 1,
        },
        "base_eff": 0.62,
        "op_impact": 0.12,
        "res_cost": 0.15,
    },
    {
        "name": "balanced_ddps_containment",
        "action": {
            "edge_rate_limit_level": 2,
            "connection_limit_level": 1,
            "app_quota_level": 2,
            "auth_throttle_level": 2,
            "app_concurrency_level": 1,
            "segmentation_mode": 1,
            "egress_limit_level": 1,
            "workload_priority_level": 1,
        },
        "base_eff": 0.84,
        "op_impact": 0.28,
        "res_cost": 0.32,
    },
    {
        "name": "strict_isolation_quarantine",
        "action": {
            "edge_rate_limit_level": 2,
            "connection_limit_level": 2,
            "app_quota_level": 2,
            "auth_throttle_level": 2,
            "app_concurrency_level": 2,
            "segmentation_mode": 2,
            "egress_limit_level": 2,
            "workload_priority_level": 2,
        },
        "base_eff": 0.91,
        "op_impact": 0.62,
        "res_cost": 0.58,
    },
]


class DefenseStrategyEvaluator:
    """Evaluates and ranks candidate defense strategies under DDPS Ω1-Ω5 without execution."""

    def evaluate_strategies(
        self,
        db: Session,
        tenant_id: str,
        actor_username: str,
        incident_id: Optional[str] = None,
        investigation_id: Optional[str] = None,
        custom_strategies: Optional[List[Dict[str, Any]]] = None,
    ) -> List[Dict[str, Any]]:
        scope = (tenant_id or "default").strip()
        inc: Optional[SecurityIncident] = None
        if incident_id:
            inc = db.query(SecurityIncident).filter_by(incident_id=uuid.UUID(incident_id)).first()
            if not inc:
                raise KeyError(f"Incident {incident_id} not found")
            if scope != "default" and not (inc.correlation_key or "").startswith(f"{scope}:"):
                raise PermissionError("Cross-tenant incident access denied")

        tech = (inc.technique_id if inc else "T1190").upper()
        sev = (inc.severity if inc else "MEDIUM").upper()
        threat_ctx = {"technique_id": tech, "severity": sev, "target_service": inc.target_service if inc else "app_api"}

        # Pull real Domain A evaluation evidence if available
        eval_rows = (
            db.query(EvaluationResult)
            .filter(EvaluationResult.technique_id == tech)
            .order_by(EvaluationResult.computed_at.desc())
            .limit(3)
            .all()
        )
        supporting_refs = [f"eval:{e.eval_id}" for e in eval_rows]
        if inc:
            supporting_refs.insert(0, f"incident:{inc.incident_id}")

        sim_bonus = 0.0
        if eval_rows:
            rates = [float(e.legitimate_success_rate) for e in eval_rows if e.legitimate_success_rate is not None]
            if rates:
                sim_bonus = round((sum(rates) / len(rates)) * 0.05, 4)

        strategies = custom_strategies or _DEFAULT_STRATEGIES
        out: List[Dict[str, Any]] = []
        now = datetime.now(timezone.utc)

        for strat in strategies:
            action_dict = strat["action"]
            proposal = DefensiveActionProposal(**action_dict)
            ddps_res = DynamicDefensivePolicyStack().validate_action(
                proposed_action=proposal, current_state={"tier": 0}
            )

            eff = round(min(0.95, float(strat.get("base_eff", 0.5)) + sim_bonus), 4) if ddps_res.is_approved else 0.0
            op_impact = round(float(strat.get("op_impact", 0.3)), 4)
            res_cost = round(float(strat.get("res_cost", 0.3)), 4)
            residual_risk = round(max(0.05, 1.0 - eff), 4)
            conf = round(0.78 if eval_rows else 0.55, 4)
            limitations = (
                "Simulated effectiveness from Domain A metrics; real-world impact requires operator verification."
                if eval_rows
                else "No Domain A EvaluationResult for technique; using baseline heuristic bounds."
            )
            rationale = (
                f"Strategy '{strat['name']}' yields effectiveness={eff:.2f}, residual_risk={residual_risk:.2f}, "
                f"operational_impact={op_impact:.2f}; DDPS={'ALLOWED' if ddps_res.is_approved else 'BLOCKED'}."
            )

            rec = StrategyEvaluationRecord(
                evaluation_id=uuid.uuid4(),
                tenant_id=scope,
                incident_id=inc.incident_id if inc else None,
                investigation_id=uuid.UUID(investigation_id) if investigation_id else None,
                strategy_name=str(strat["name"])[:64],
                candidate_strategy=action_dict,
                threat_context=threat_ctx,
                expected_effectiveness=eff,
                residual_risk=residual_risk,
                operational_impact=op_impact,
                resource_cost=res_cost,
                confidence=conf,
                limitations=limitations,
                ddps_allowed=ddps_res.is_approved,
                ddps_reasons=ddps_res.rejected_reasons,
                supporting_evidence=supporting_refs,
                recommended_approval_required=True,
                rationale=rationale,
                created_at=now,
            )
            db.add(rec)
            db.flush()
            out.append(self._serialize(rec))

        db.commit()
        out.sort(
            key=lambda x: (x["ddps_allowed"], x["expected_effectiveness"] - x["operational_impact"] * 0.4), reverse=True
        )
        audit_service.record_event(
            db,
            tenant_id=scope,
            actor_username=actor_username,
            action="STRATEGIES_EVALUATED",
            resource_type="strategy_evaluation",
            resource_id=out[0]["evaluation_id"] if out else "none",
            after_state={"count": len(out), "top_strategy": out[0]["strategy_name"] if out else None},
        )
        return out

    def list_evaluations(self, db: Session, tenant_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        scope = (tenant_id or "default").strip()
        q = db.query(StrategyEvaluationRecord)
        if scope != "default":
            q = q.filter(StrategyEvaluationRecord.tenant_id == scope)
        rows = q.order_by(StrategyEvaluationRecord.created_at.desc()).limit(max(1, min(100, limit))).all()
        return [self._serialize(r) for r in rows]

    @staticmethod
    def _serialize(r: StrategyEvaluationRecord) -> Dict[str, Any]:
        return {
            "evaluation_id": str(r.evaluation_id),
            "tenant_id": r.tenant_id,
            "incident_id": str(r.incident_id) if r.incident_id else None,
            "investigation_id": str(r.investigation_id) if r.investigation_id else None,
            "strategy_name": r.strategy_name,
            "candidate_strategy": r.candidate_strategy,
            "threat_context": r.threat_context,
            "expected_effectiveness": float(r.expected_effectiveness),
            "residual_risk": float(r.residual_risk),
            "operational_impact": float(r.operational_impact),
            "resource_cost": float(r.resource_cost),
            "confidence": float(r.confidence),
            "limitations": r.limitations,
            "ddps_allowed": r.ddps_allowed,
            "ddps_reasons": r.ddps_reasons,
            "supporting_evidence": r.supporting_evidence,
            "recommended_approval_required": r.recommended_approval_required,
            "rationale": r.rationale,
            "created_at": r.created_at.isoformat(),
        }


strategy_evaluator = DefenseStrategyEvaluator()
