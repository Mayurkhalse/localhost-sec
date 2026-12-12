"""
Runtime Database Persistence Service (Task F).
Persists RLAction, ActionApproval, SecurityViolation, and EvaluationResult records
using the existing SQLAlchemy ORM models and transaction boundaries.
"""

import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.db.models import (
    ActionApproval,
    EvaluationResult,
    RLAction,
    SecurityViolation,
    SimulationRun,
)
from backend.db.postgres import SessionLocal

logger = logging.getLogger("localhost.persistence")

ENV_ID_TO_DB = {
    "env_a_baseline": "ENV-A",
    "env_b_adaptive": "ENV-B",
    "env_c_hardened": "ENV-C",
    "env_d_experimental": "ENV-D",
}

SCENARIO_TO_DB = {
    "black_sky": ("brute_force", "T1110"),
    "held_out_evaluation": ("service_discovery", "T1046"),
    "quiescent": ("brute_force", "T1110"),
}


class PersistenceOutcome(BaseModel):
    """Structured outcome for runtime episode persistence."""

    success: bool
    status: str  # "persisted" | "degraded_failed"
    run_id: Optional[str] = None
    persisted_counts: Dict[str, int] = Field(default_factory=dict)
    failed_table: Optional[str] = None
    failed_operation: Optional[str] = None
    error: Optional[str] = None


class RuntimePersistenceService:
    """Persists Domain A RL decisions, DDPS approvals/violations, and evaluation results."""

    def __init__(self) -> None:
        self.last_outcome: Optional[PersistenceOutcome] = None

    @staticmethod
    def _get_session(db: Optional[Session] = None) -> tuple[Session, bool]:
        if db is not None:
            return db, False
        return SessionLocal(), True

    def persist_episode_records(
        self,
        experiment_id: str,
        environment_id: str,
        scenario_name: str,
        step_records: List[Dict[str, Any]],
        final_metrics: Dict[str, Any],
        db: Optional[Session] = None,
    ) -> Optional[str]:
        """
        Persists a SimulationRun, its RLAction / ActionApproval / SecurityViolation rows,
        and a single EvaluationResult in one transaction. Returns run_id string on success.
        Detailed outcome is always stored in `self.last_outcome`.
        """
        outcome = self.persist_episode_records_with_outcome(
            experiment_id=experiment_id,
            environment_id=environment_id,
            scenario_name=scenario_name,
            step_records=step_records,
            final_metrics=final_metrics,
            db=db,
        )
        return outcome.run_id if outcome.success else None

    def persist_episode_records_with_outcome(
        self,
        experiment_id: str,
        environment_id: str,
        scenario_name: str,
        step_records: List[Dict[str, Any]],
        final_metrics: Dict[str, Any],
        db: Optional[Session] = None,
    ) -> PersistenceOutcome:
        """
        Persists episode records atomically and returns a structured PersistenceOutcome
        distinguishing successful commit from degraded/failed persistence.
        """
        session, should_close = self._get_session(db)
        db_env_id = ENV_ID_TO_DB.get(environment_id, "ENV-B")
        db_scenario_id, default_tech = SCENARIO_TO_DB.get(scenario_name, ("brute_force", "T1110"))
        run_uuid = uuid.uuid4()
        current_table = "simulation_runs"
        current_op = "insert"
        counts = {
            "simulation_runs": 0,
            "rl_actions": 0,
            "action_approvals": 0,
            "security_violations": 0,
            "evaluation_results": 0,
        }

        try:
            now = datetime.now(timezone.utc)
            sim_run = SimulationRun(
                run_id=run_uuid,
                environment_id=db_env_id,
                experiment_mode="adaptive"
                if "adaptive" in environment_id or "experimental" in environment_id
                else "static",
                scenario_id=db_scenario_id,
                ground_truth_technique_id=default_tech,
                catalog_version_id="attack-stix-v16.1",
                status="completed",
                configuration={"experiment_id": experiment_id, "scenario_name": scenario_name},
                started_at=now,
                ended_at=now,
            )
            session.add(sim_run)
            session.flush()
            counts["simulation_runs"] += 1

            for rec in step_records:
                corr_id = uuid.uuid4()
                current_table = "rl_actions"
                current_op = "insert"
                rl_act = RLAction(
                    rl_action_id=uuid.uuid4(),
                    run_id=run_uuid,
                    correlation_id=corr_id,
                    step_number=int(rec.get("step", 0)),
                    state_vector=rec.get("state_vector", []),
                    proposed_module="ddps_multi_layer",
                    proposed_action=",".join(str(x) for x in rec.get("proposed_action", [])),
                    proposed_parameters={"enforced_policy": rec.get("enforced_policy", {})},
                    step_reward=rec.get("reward"),
                )
                session.add(rl_act)
                session.flush()
                counts["rl_actions"] += 1

                current_table = "action_approvals"
                current_op = "insert"
                approved = bool(rec.get("is_approved", True))
                rejection_reason = rec.get("rejection_reason")
                approval = ActionApproval(
                    approval_id=uuid.uuid4(),
                    run_id=run_uuid,
                    rl_action_id=rl_act.rl_action_id,
                    correlation_id=corr_id,
                    schema_valid=True,
                    parameter_bounds_valid=True,
                    security_invariant_valid=approved,
                    stability_check_valid=approved,
                    ddps_decision="approved" if approved else "rejected",
                    rejection_reason=rejection_reason,
                )
                session.add(approval)
                session.flush()
                counts["action_approvals"] += 1

                current_table = "security_violations"
                current_op = "insert"
                for viol in rec.get("violations", []):
                    session.add(
                        SecurityViolation(
                            violation_id=uuid.uuid4(),
                            run_id=run_uuid,
                            approval_id=approval.approval_id,
                            violated_invariant_code=viol.get("invariant_code", "OMEGA"),
                            attempted_action=viol.get("attempted_action", {}),
                            severity=viol.get("severity", "high"),
                        )
                    )
                    counts["security_violations"] += 1

            # Avoid duplicate EvaluationResult
            current_table = "evaluation_results"
            current_op = "query"
            existing_eval = session.query(EvaluationResult).filter_by(run_id=run_uuid).first()
            if not existing_eval:
                current_op = "insert"
                avail_pct = final_metrics.get("effective_availability_pct")
                legit_rate = round(float(avail_pct) / 100.0, 4) if avail_pct is not None else None
                mttc = final_metrics.get("mean_time_to_containment_s")
                blast = final_metrics.get("blast_radius_factor")
                rdi = final_metrics.get("resilience_degradation_index")
                session.add(
                    EvaluationResult(
                        run_id=run_uuid,
                        environment_id=db_env_id,
                        technique_id=default_tech,
                        ground_truth_matched=True,
                        detection_time_ms=None,
                        mitigation_time_ms=round(float(mttc) * 1000.0, 2) if mttc is not None else None,
                        legitimate_success_rate=legit_rate,
                        false_positive_rate=None,
                        latency_p50_ms=None,
                        latency_p95_ms=None,
                        recovery_time_ms=None,
                        blast_radius_fraction=round(float(blast), 4) if blast is not None else None,
                        resource_degradation_index=min(9.9999, round(float(rdi), 4)) if rdi is not None else None,
                    )
                )
                counts["evaluation_results"] += 1

            current_table = "transaction"
            current_op = "commit"
            session.commit()
            outcome = PersistenceOutcome(
                success=True,
                status="persisted",
                run_id=str(run_uuid),
                persisted_counts=counts,
            )
            self.last_outcome = outcome
            return outcome
        except Exception as exc:
            session.rollback()
            logger.error(
                "Runtime persistence failed for %s on %s (%s): %s",
                experiment_id,
                current_table,
                current_op,
                exc,
            )
            outcome = PersistenceOutcome(
                success=False,
                status="degraded_failed",
                run_id=None,
                persisted_counts={},
                failed_table=current_table,
                failed_operation=current_op,
                error=f"{type(exc).__name__}: {exc}",
            )
            self.last_outcome = outcome
            return outcome
        finally:
            if should_close:
                session.close()


persistence_service = RuntimePersistenceService()
