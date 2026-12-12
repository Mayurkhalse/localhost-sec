"""
FastAPI Routes for Cyber-Range Simulations & Neo4j Ephemeral Graph Lifecycle.
Delegates lifecycle transitions to SimulationLifecycleManager and metrics to MetricsAggregationService.
"""

import uuid
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.orchestrator.metrics_service import metrics_aggregator
from backend.app.orchestrator.simulation_lifecycle import simulation_lifecycle
from backend.db.models import (
    EvaluationResult,
    GemmaReport,
    SecurityObservation,
    SimulationRun,
    TechniqueDetection,
)
from backend.db.postgres import get_db

router = APIRouter(prefix="/api/simulations", tags=["Simulations & Cyber-Range"])


class StartSimulationRequest(BaseModel):
    environment_id: str = Field(..., description="Target environment ID (ENV-A, ENV-B, ENV-C, ENV-D)")
    experiment_mode: str = Field("adaptive", description="Experiment mode: static or adaptive")
    scenario_id: str = Field("brute_force", description="Scenario ID (e.g. brute_force, bounded_http_load)")
    ground_truth_technique_id: str = Field("T1110", description="Ground truth MITRE technique ID")
    catalog_version_id: str = Field("attack-stix-v16.1", description="MITRE catalog version")
    configuration: Dict[str, Any] = Field(default_factory=dict, description="Scenario execution parameters")


@router.post("/start")
async def start_simulation(req: StartSimulationRequest, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Hydrates ephemeral Neo4j topology and launches a safe cyber-range simulation."""
    return await simulation_lifecycle.start_simulation(
        db=db,
        environment_id=req.environment_id,
        experiment_mode=req.experiment_mode,
        scenario_id=req.scenario_id,
        ground_truth_technique_id=req.ground_truth_technique_id,
        catalog_version_id=req.catalog_version_id,
        configuration=req.configuration,
    )


@router.post("/{run_id}/stop")
async def stop_simulation(run_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Idempotently stops the simulation, calculates real final metrics once, and purges Neo4j."""
    return await simulation_lifecycle.stop_simulation(db=db, run_id=run_id, cancel=False)


@router.post("/{run_id}/cancel")
async def cancel_simulation(run_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Idempotently cancels the simulation and purges Neo4j."""
    return await simulation_lifecycle.stop_simulation(db=db, run_id=run_id, cancel=True)


@router.get("/{run_id}/results")
def get_simulation_results(run_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Fetches full results, observations, detections, and real evaluation metrics."""
    try:
        run_uuid = uuid.UUID(run_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid run_id format")

    sim_run = db.query(SimulationRun).filter_by(run_id=run_uuid).first()
    if not sim_run:
        raise HTTPException(status_code=404, detail=f"Simulation run {run_id} not found")

    eval_result = db.query(EvaluationResult).filter_by(run_id=run_uuid).first()
    gemma_reports = db.query(GemmaReport).filter_by(run_id=run_uuid).all()
    observations = db.query(SecurityObservation).filter_by(run_id=run_uuid).limit(50).all()
    detections = db.query(TechniqueDetection).filter_by(run_id=run_uuid).all()
    aggregated = metrics_aggregator.aggregate_simulation_from_db(db, run_uuid)

    return {
        "run_id": str(sim_run.run_id),
        "environment_id": sim_run.environment_id,
        "scenario_id": sim_run.scenario_id,
        "experiment_mode": sim_run.experiment_mode,
        "status": sim_run.status,
        "lifecycle_state": simulation_lifecycle.parse_state(str(sim_run.status)).value,
        "started_at": sim_run.started_at.isoformat() if sim_run.started_at else None,
        "ended_at": sim_run.ended_at.isoformat() if sim_run.ended_at else None,
        "evaluation": {
            "legitimate_success_rate": float(eval_result.legitimate_success_rate)
            if (eval_result and eval_result.legitimate_success_rate is not None)
            else None,
            "blast_radius_fraction": float(eval_result.blast_radius_fraction)
            if (eval_result and eval_result.blast_radius_fraction is not None)
            else None,
            "mitigation_time_ms": float(eval_result.mitigation_time_ms)
            if (eval_result and eval_result.mitigation_time_ms is not None)
            else None,
            "resource_degradation_index": float(eval_result.resource_degradation_index)
            if (eval_result and eval_result.resource_degradation_index is not None)
            else None,
        }
        if eval_result
        else None,
        "aggregated_metrics": aggregated,
        "observations_count": len(observations),
        "detections_count": len(detections),
        "gemma_reports_count": len(gemma_reports),
    }


@router.get("")
def list_simulations(limit: int = Query(20, le=100), db: Session = Depends(get_db)) -> Dict[str, Any]:
    """List recent simulation runs."""
    runs = db.query(SimulationRun).order_by(SimulationRun.started_at.desc()).limit(limit).all()
    return {
        "count": len(runs),
        "simulations": [
            {
                "run_id": str(r.run_id),
                "environment_id": r.environment_id,
                "scenario_id": r.scenario_id,
                "mode": r.experiment_mode,
                "status": r.status,
                "lifecycle_state": simulation_lifecycle.parse_state(r.status).value,
                "started_at": r.started_at.isoformat() if r.started_at else None,
                "ended_at": r.ended_at.isoformat() if r.ended_at else None,
            }
            for r in runs
        ],
    }
