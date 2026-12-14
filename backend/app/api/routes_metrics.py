"""
FastAPI Routes for Metrics and Evaluation Reports.
Computes real metrics via MetricsAggregationService; never returns fabricated numbers.
"""

import uuid
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.gemma.service import GemmaReasoningService
from backend.app.orchestrator.metrics_service import metrics_aggregator
from backend.app.orchestrator.training_service import trainer_service
from backend.db.models import SimulationRun
from backend.db.postgres import get_db

router = APIRouter(prefix="/api/v1", tags=["Metrics & Reports"])
gemma = GemmaReasoningService()


@router.get("/metrics/{experiment_id}")
def get_experiment_metrics(experiment_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Retrieves accumulated training metrics and aggregated statistics for an experiment."""
    exp = trainer_service.get_experiment(experiment_id)
    if exp is not None:
        aggregated = metrics_aggregator.aggregate_episodes(exp.get("episodes", []))
        return {
            "experiment_id": experiment_id,
            "status": trainer_service.get_status(),
            "aggregated_metrics": aggregated,
            "metrics": exp.get("episodes", []),
        }

    # Check if experiment_id corresponds to a SimulationRun UUID in DB
    try:
        run_uuid = uuid.UUID(experiment_id)
        sim_metrics = metrics_aggregator.aggregate_simulation_from_db(db, run_uuid)
        if sim_metrics:
            return {
                "experiment_id": experiment_id,
                "status": {"state": sim_metrics["status"]},
                "aggregated_metrics": sim_metrics,
                "metrics": [],
            }
    except ValueError:
        pass

    return {
        "experiment_id": experiment_id,
        "metrics": trainer_service.get_metrics(),
        "status": trainer_service.get_status(),
    }


@router.get("/experiments/{experiment_id}/report")
def get_experiment_report(experiment_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Generates a resilience report from actual experiment or simulation records."""
    exp = trainer_service.get_experiment(experiment_id)
    if exp is not None:
        episodes = exp.get("episodes", [])
        aggregated = metrics_aggregator.aggregate_episodes(episodes)
        latest_metric = episodes[-1] if episodes else None
        benchmark_summary = aggregated.get("benchmark_summary", {})

        b_latest = (latest_metric or {}).get("worker_metrics", {}).get("env_b_adaptive", {})
        ai_report = gemma.analyze_incident_and_defense(
            environment_id="env_b_adaptive",
            metrics={
                "effective_availability_pct": b_latest.get("effective_availability_pct", 0.0),
                "blast_radius_factor": b_latest.get("blast_radius_factor", 0.0),
                "mean_time_to_containment_s": b_latest.get("mean_time_to_containment_s"),
                "resilience_degradation_index": b_latest.get("resilience_degradation_index", 0.0),
            },
            active_incidents=[],
            enforced_policy=(latest_metric or {}).get("enforced_policy", {}),
            ddps_rejected_count=aggregated.get("policy_actions_rejected", 0),
        )

        return {
            "experiment_id": experiment_id,
            "run_id": exp.get("run_id"),
            "status": exp.get("status", trainer_service.state.value),
            "error": exp.get("error"),
            "started_at": exp.get("started_at"),
            "ended_at": exp.get("ended_at"),
            "aggregated_metrics": aggregated,
            "benchmark_summary": benchmark_summary,
            "latest_training_metric": latest_metric,
            "gemma_ai_explanation": ai_report.model_dump(),
        }

    # Fallback: look up SimulationRun in PostgreSQL if experiment_id is a UUID
    try:
        run_uuid = uuid.UUID(experiment_id)
        sim_run = db.query(SimulationRun).filter_by(run_id=run_uuid).first()
        if sim_run:
            sim_metrics = metrics_aggregator.aggregate_simulation_from_db(db, run_uuid)
            avail_pct = (
                sim_metrics["legitimate_success_rate"] * 100.0
                if sim_metrics.get("legitimate_success_rate") is not None
                else 0.0
            )
            ai_report = gemma.analyze_incident_and_defense(
                environment_id=str(sim_run.environment_id),
                metrics={
                    "effective_availability_pct": avail_pct,
                    "blast_radius_factor": sim_metrics.get("blast_radius_fraction") or 0.0,
                    "mean_time_to_containment_s": None,
                    "resilience_degradation_index": 0.0,
                },
                active_incidents=[str(sim_run.ground_truth_technique_id)],
                enforced_policy={},
                ddps_rejected_count=sim_metrics.get("policy_actions_rejected", 0),
            )
            return {
                "experiment_id": experiment_id,
                "status": sim_run.status,
                "started_at": sim_run.started_at.isoformat() if sim_run.started_at else None,
                "ended_at": sim_run.ended_at.isoformat() if sim_run.ended_at else None,
                "aggregated_metrics": sim_metrics,
                "benchmark_summary": {},
                "latest_training_metric": None,
                "gemma_ai_explanation": ai_report.model_dump(),
            }
    except ValueError:
        pass

    if experiment_id == "exp-live":
        return {
            "experiment_id": experiment_id,
            "run_id": None,
            "status": "NOT_STARTED",
            "error": None,
            "started_at": None,
            "ended_at": None,
            "aggregated_metrics": None,
            "benchmark_summary": None,
            "latest_training_metric": None,
            "gemma_ai_explanation": None,
        }

    raise HTTPException(status_code=404, detail=f"Experiment '{experiment_id}' not found")
