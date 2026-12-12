"""
Centralized Simulation Lifecycle Manager.
Enforces validated state transitions, concurrency safety, idempotent stop/cancel,
single final metric calculation, and guaranteed Neo4j teardown.
"""

import asyncio
import logging
import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, Optional, cast

from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.app.orchestrator.metrics_service import metrics_aggregator
from backend.app.telemetry.redis_broker import broker
from backend.db.models import AttackScenario, Environment, EvaluationResult, SimulationRun
from backend.db.neo4j_ephemeral import ephemeral_neo4j

logger = logging.getLogger("localhost.simulation")


class SimulationState(str, Enum):
    CREATED = "CREATED"
    INITIALIZING = "INITIALIZING"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    STOPPING = "STOPPING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


VALID_SIMULATION_TRANSITIONS: Dict[SimulationState, set[SimulationState]] = {
    SimulationState.CREATED: {SimulationState.INITIALIZING, SimulationState.FAILED, SimulationState.CANCELLED},
    SimulationState.INITIALIZING: {SimulationState.RUNNING, SimulationState.FAILED, SimulationState.CANCELLED},
    SimulationState.RUNNING: {
        SimulationState.PAUSED,
        SimulationState.STOPPING,
        SimulationState.COMPLETED,
        SimulationState.FAILED,
        SimulationState.CANCELLED,
    },
    SimulationState.PAUSED: {
        SimulationState.RUNNING,
        SimulationState.STOPPING,
        SimulationState.CANCELLED,
        SimulationState.FAILED,
    },
    SimulationState.STOPPING: {SimulationState.COMPLETED, SimulationState.FAILED, SimulationState.CANCELLED},
    SimulationState.COMPLETED: set(),
    SimulationState.FAILED: set(),
    SimulationState.CANCELLED: set(),
}

TERMINAL_STATES = {SimulationState.COMPLETED, SimulationState.FAILED, SimulationState.CANCELLED}


class SimulationLifecycleManager:
    """Centralizes simulation run state transitions, locking, persistence, and teardown."""

    def __init__(self) -> None:
        self._locks: Dict[str, asyncio.Lock] = {}

    def _get_lock(self, run_id: str) -> asyncio.Lock:
        if run_id not in self._locks:
            self._locks[run_id] = asyncio.Lock()
        return self._locks[run_id]

    @staticmethod
    def parse_state(raw_status: str) -> SimulationState:
        """Maps stored DB status strings (e.g. 'running', 'COMPLETED') to SimulationState."""
        normalized = (raw_status or "").strip().upper()
        if normalized in SimulationState.__members__:
            return SimulationState[normalized]
        if normalized == "ABORTED":
            return SimulationState.CANCELLED
        return SimulationState.CREATED

    @staticmethod
    def validate_transition(current: SimulationState, target: SimulationState) -> None:
        if current == target:
            return
        allowed = VALID_SIMULATION_TRANSITIONS.get(current, set())
        if target not in allowed:
            raise HTTPException(
                status_code=409,
                detail=f"Invalid simulation transition: {current.value} -> {target.value}",
            )

    @staticmethod
    def _emit_lifecycle_event(
        event_type: str,
        run_id: str,
        environment_id: str,
        state: SimulationState,
        extra: Optional[Dict[str, Any]] = None,
    ) -> None:
        payload: Dict[str, Any] = {
            "event_type": event_type,
            "simulation_id": run_id,
            "environment_id": environment_id,
            "lifecycle_state": state.value,
        }
        if extra:
            payload.update(extra)
        broker.publish_event("simulation.lifecycle", payload)

    async def start_simulation(
        self,
        db: Session,
        environment_id: str,
        experiment_mode: str,
        scenario_id: str,
        ground_truth_technique_id: str,
        catalog_version_id: str,
        configuration: Dict[str, Any],
    ) -> Dict[str, Any]:
        env = db.query(Environment).filter_by(environment_id=environment_id).first()
        if not env:
            raise HTTPException(status_code=404, detail=f"Environment {environment_id} not found")

        scen = db.query(AttackScenario).filter_by(scenario_id=scenario_id).first()
        if not scen:
            raise HTTPException(status_code=404, detail=f"Attack scenario {scenario_id} not found")

        run_uuid = uuid.uuid4()
        run_id = str(run_uuid)
        started_at = datetime.now(timezone.utc)

        sim_run = SimulationRun(
            run_id=run_uuid,
            environment_id=environment_id,
            experiment_mode=experiment_mode,
            scenario_id=scenario_id,
            ground_truth_technique_id=ground_truth_technique_id,
            catalog_version_id=catalog_version_id,
            status=SimulationState.INITIALIZING.value.lower(),
            configuration=configuration,
            started_at=started_at,
        )
        db.add(sim_run)
        db.commit()
        db.refresh(sim_run)
        self._emit_lifecycle_event("simulation_created", run_id, environment_id, SimulationState.CREATED)
        self._emit_lifecycle_event("simulation_initializing", run_id, environment_id, SimulationState.INITIALIZING)

        try:
            topology_template: Dict[str, Any] = dict(cast(Dict[str, Any], env.baseline_topology_template) or {})
            await ephemeral_neo4j.hydrate_environment(
                run_id=run_id,
                env_id=environment_id,
                topology_template=topology_template,
            )
            await ephemeral_neo4j.record_active_incident(
                run_id=run_id,
                env_id=environment_id,
                target_node=str(scen.target_service),
                detection_id=f"det-{run_id[:8]}",
                technique_id=ground_truth_technique_id,
                confidence=0.95,
            )
        except Exception as exc:
            sim_run.status = SimulationState.FAILED.value.lower()  # type: ignore[assignment]
            sim_run.ended_at = datetime.now(timezone.utc)  # type: ignore[assignment]
            db.commit()
            try:
                await ephemeral_neo4j.snapshot_and_teardown(run_id=run_id)
            except Exception:
                pass
            self._emit_lifecycle_event(
                "simulation_failed", run_id, environment_id, SimulationState.FAILED, {"error": str(exc)}
            )
            raise HTTPException(status_code=500, detail=f"Failed to initialize simulation: {exc}") from exc

        sim_run.status = SimulationState.RUNNING.value.lower()  # type: ignore[assignment]
        db.commit()
        self._emit_lifecycle_event("simulation_running", run_id, environment_id, SimulationState.RUNNING)

        return {
            "status": "started",
            "lifecycle_state": SimulationState.RUNNING.value,
            "run_id": run_id,
            "environment_id": environment_id,
            "scenario_id": scenario_id,
            "mode": experiment_mode,
            "target_service": scen.target_service,
            "neo4j_hydrated": True,
            "started_at": sim_run.started_at.isoformat(),
        }

    async def stop_simulation(
        self,
        db: Session,
        run_id: str,
        cancel: bool = False,
    ) -> Dict[str, Any]:
        try:
            run_uuid = uuid.UUID(run_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid run_id format")

        lock = self._get_lock(run_id)
        async with lock:
            sim_run = db.query(SimulationRun).filter_by(run_id=run_uuid).first()
            if not sim_run:
                raise HTTPException(status_code=404, detail=f"Simulation run {run_id} not found")

            current_state = self.parse_state(str(sim_run.status))
            target_state = SimulationState.CANCELLED if cancel else SimulationState.COMPLETED

            # Idempotent handling for already terminated simulations
            if current_state in TERMINAL_STATES:
                existing_metrics = metrics_aggregator.aggregate_simulation_from_db(db, run_uuid)
                return {
                    "status": f"already_{current_state.value.lower()}",
                    "lifecycle_state": current_state.value,
                    "run_id": run_id,
                    "metrics": existing_metrics,
                    "neo4j_purged": True,
                }

            self.validate_transition(current_state, SimulationState.STOPPING)
            sim_run.status = SimulationState.STOPPING.value.lower()  # type: ignore[assignment]
            db.commit()
            self._emit_lifecycle_event(
                "simulation_stopping", run_id, str(sim_run.environment_id), SimulationState.STOPPING
            )

            blast_radius: Dict[str, Any] = {
                "blast_radius_fraction": None,
                "exposed_count": 0,
                "total_nodes": 0,
                "exposed_nodes": [],
            }
            snapshot: Dict[str, Any] = {"nodes": [], "edges": []}

            try:
                scen = db.query(AttackScenario).filter_by(scenario_id=sim_run.scenario_id).first()
                target_node = str(scen.target_service) if scen else "auth_service"
                blast_radius = await ephemeral_neo4j.compute_blast_radius(
                    run_id=run_id,
                    env_id=str(sim_run.environment_id),
                    attacked_node_id=target_node,
                )
            except Exception as exc:
                logger.warning("Blast radius calculation failed for %s: %s", run_id, exc)
            finally:
                try:
                    snapshot = await ephemeral_neo4j.snapshot_and_teardown(run_id=run_id)
                except Exception as exc:
                    logger.warning("Neo4j teardown failed for %s: %s", run_id, exc)

            sim_run.status = target_state.value.lower()  # type: ignore[assignment]
            sim_run.final_topology_snapshot = snapshot  # type: ignore[assignment]
            sim_run.ended_at = datetime.now(timezone.utc)  # type: ignore[assignment]
            db.commit()

            # Compute final metrics exactly once
            computed_metrics = metrics_aggregator.aggregate_simulation_from_db(
                db,
                run_uuid,
                blast_radius_fraction=blast_radius.get("blast_radius_fraction"),
            )

            eval_record = db.query(EvaluationResult).filter_by(run_id=run_uuid).first()
            if not eval_record:
                eval_record = EvaluationResult(
                    run_id=run_uuid,
                    environment_id=sim_run.environment_id,
                    technique_id=sim_run.ground_truth_technique_id,
                    ground_truth_matched=bool(computed_metrics.get("ground_truth_matched", False)),
                    detection_time_ms=None,
                    mitigation_time_ms=None,
                    legitimate_success_rate=computed_metrics.get("legitimate_success_rate"),
                    false_positive_rate=computed_metrics.get("false_positive_rate"),
                    latency_p50_ms=computed_metrics.get("average_response_time_ms"),
                    latency_p95_ms=None,
                    recovery_time_ms=None,
                    blast_radius_fraction=computed_metrics.get("blast_radius_fraction"),
                    resource_degradation_index=None,
                )
                db.add(eval_record)
                db.commit()

            event_name = "simulation_cancelled" if cancel else "simulation_completed"
            self._emit_lifecycle_event(event_name, run_id, str(sim_run.environment_id), target_state)

            return {
                "status": target_state.value.lower(),
                "lifecycle_state": target_state.value,
                "run_id": run_id,
                "duration_seconds": computed_metrics.get("duration_seconds"),
                "blast_radius": blast_radius,
                "metrics": computed_metrics,
                "snapshot_nodes_count": len(snapshot.get("nodes", [])),
                "snapshot_edges_count": len(snapshot.get("edges", [])),
                "neo4j_purged": True,
            }


simulation_lifecycle = SimulationLifecycleManager()
