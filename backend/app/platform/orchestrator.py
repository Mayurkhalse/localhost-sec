"""
Unified Platform Orchestrator bridging Domain A (Simulation), Domain B (Cyber Range),
AEGIS (Detection, Correlation, Defense State Machine), and Domain C (AI Security Reasoning)
without violating domain boundaries or weakening DDPS / Human Approval / RBAC.
"""

import uuid
from typing import Any, Dict, List, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.aegis.correlation_engine import correlation_engine
from backend.app.aegis.detection_engine import detection_engine
from backend.app.ai_security.service import ai_security_service
from backend.app.telemetry.redis_broker import broker
from backend.db.models import (
    ActionApproval,
    AIReasoningSession,
    ApprovalAuditLog,
    CyberRange,
    CyberRangeContainer,
    DefenseExecutionRecord,
    EvaluationResult,
    SecurityIncident,
    SimulationRun,
    TechniqueDetection,
)


_TECHNIQUE_EVENT_MAP: Dict[str, Dict[str, Any]] = {
    "T1110": {
        "source_service": "edge_gateway",
        "target_service": "auth_service",
        "event_type": "auth_failure_burst",
        "metrics": {"failed_logins": 35},
    },
    "T1190": {
        "source_service": "edge_gateway",
        "target_service": "app_api",
        "event_type": "exploit_attempt",
        "metrics": {"app_exploit_score": 0.92},
    },
    "T1048": {
        "source_service": "app_api",
        "target_service": "external_ip",
        "event_type": "egress_anomaly",
        "metrics": {"egress_mb": 160.0},
    },
    "T1499": {
        "source_service": "edge_gateway",
        "target_service": "app_api",
        "event_type": "edge_flood",
        "metrics": {"rps": 850.0},
    },
    "T1046": {
        "source_service": "ci_runner",
        "target_service": "internal_service",
        "event_type": "port_scan",
        "metrics": {"port_scan": True},
    },
}


class PlatformOrchestrator:
    """Application-level cross-domain facade preserving authoritative gates."""

    def get_overview(self, db: Session) -> Dict[str, Any]:
        total_sims = db.query(func.count(SimulationRun.run_id)).scalar() or 0
        running_sims = (
            db.query(func.count(SimulationRun.run_id)).filter(SimulationRun.status == "running").scalar() or 0
        )

        total_ranges = db.query(func.count(CyberRange.range_id)).scalar() or 0
        active_ranges = (
            db.query(func.count(CyberRange.range_id))
            .filter(CyberRange.state.in_(["CREATING", "STARTING", "HEALTHY", "RUNNING"]))
            .scalar()
            or 0
        )
        healthy_containers = (
            db.query(func.count(CyberRangeContainer.container_record_id))
            .filter(CyberRangeContainer.health_status == "healthy")
            .scalar()
            or 0
        )
        total_containers = db.query(func.count(CyberRangeContainer.container_record_id)).scalar() or 0

        total_detections = db.query(func.count(TechniqueDetection.detection_id)).scalar() or 0
        open_incidents = (
            db.query(func.count(SecurityIncident.incident_id))
            .filter(SecurityIncident.status.in_(["OPEN", "INVESTIGATING", "REOPENED"]))
            .scalar()
            or 0
        )

        sev_rows = (
            db.query(SecurityIncident.severity, func.count(SecurityIncident.incident_id))
            .group_by(SecurityIncident.severity)
            .all()
        )
        severity_dist = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0}
        for sev, cnt in sev_rows:
            severity_dist[str(sev)] = int(cnt)

        pending_approvals = (
            db.query(func.count(ActionApproval.approval_id)).filter(ActionApproval.status == "PENDING").scalar() or 0
        )
        total_executions = db.query(func.count(DefenseExecutionRecord.execution_id)).scalar() or 0
        executed_count = (
            db.query(func.count(DefenseExecutionRecord.execution_id))
            .filter(DefenseExecutionRecord.state.in_(["EXECUTED", "VERIFIED"]))
            .scalar()
            or 0
        )
        ai_sessions = db.query(func.count(AIReasoningSession.reasoning_id)).scalar() or 0
        ai_h = ai_security_service.provider.health_check()

        return {
            "simulations": {"total": int(total_sims), "running": int(running_sims)},
            "cyber_ranges": {
                "total": int(total_ranges),
                "active": int(active_ranges),
                "containers_healthy": int(healthy_containers),
                "containers_total": int(total_containers),
            },
            "aegis": {
                "detections": int(total_detections),
                "open_incidents": int(open_incidents),
                "severity_distribution": severity_dist,
            },
            "approvals": {"pending": int(pending_approvals)},
            "executions": {"total": int(total_executions), "executed": int(executed_count)},
            "ai_reasoning": {
                "sessions": int(ai_sessions),
                "provider": ai_h.provider,
                "model": ai_h.model,
                "operating_state": ai_h.operating_state.value,
                "healthy": ai_h.healthy,
            },
            "telemetry": broker.get_status(),
        }

    def sync_simulation_to_aegis(self, db: Session, run_id: str) -> Dict[str, Any]:
        """
        Workflow A: Bridges persisted Domain A SimulationRun telemetry into AEGIS
        (explicitly tagged source_type='domain_a_simulation', never cyber-range).
        """
        run_uuid = uuid.UUID(run_id)
        sim = db.query(SimulationRun).filter_by(run_id=run_uuid).first()
        if not sim:
            raise KeyError(f"SimulationRun {run_id} not found")

        eval_row = db.query(EvaluationResult).filter_by(run_id=run_uuid).first()
        tech = str(sim.ground_truth_technique_id or "T1190")
        tpl = _TECHNIQUE_EVENT_MAP.get(tech, _TECHNIQUE_EVENT_MAP["T1190"])
        metrics = dict(tpl["metrics"])
        metrics["source_type"] = "domain_a_simulation"
        metrics["environment_id"] = str(sim.environment_id)
        if eval_row is not None:
            if eval_row.legitimate_success_rate is not None:
                metrics["legitimate_success_rate"] = float(eval_row.legitimate_success_rate)
            if eval_row.blast_radius_fraction is not None:
                metrics["blast_radius_fraction"] = float(eval_row.blast_radius_fraction)

        payload = {
            "source_id": f"sim-{run_id}",
            "source_service": tpl["source_service"],
            "target_service": tpl["target_service"],
            "event_type": tpl["event_type"],
            "run_id": str(sim.run_id),
            "metrics": metrics,
        }
        detections = detection_engine.ingest_and_detect(db, payload)
        incidents = correlation_engine.correlate(db, detections)

        broker.publish_event(
            "aegis.platform",
            {
                "event_type": "platform.simulation.synced",
                "source_domain": "domain_a",
                "run_id": str(sim.run_id),
                "detections_count": len(detections),
                "incidents_count": len(incidents),
            },
        )
        return {
            "run_id": str(sim.run_id),
            "source_type": "domain_a_simulation",
            "detections": [d.model_dump() for d in detections],
            "incidents": [i.model_dump() for i in incidents],
        }

    def ingest_cyber_range_telemetry(
        self,
        db: Session,
        range_id: str,
        source_service: str,
        target_service: str,
        event_type: str,
        metrics: Dict[str, Any],
        run_ai: bool = False,
        requested_by_user_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Workflow B: Ingests real Domain B cyber-range telemetry through AEGIS Detection
        & Correlation, and optionally triggers Domain C advisory AI reasoning.
        """
        rng_uuid = uuid.UUID(range_id)
        rng = db.query(CyberRange).filter_by(range_id=rng_uuid).first()
        if not rng:
            raise KeyError(f"CyberRange {range_id} not found")

        enriched_metrics = dict(metrics)
        enriched_metrics["source_type"] = "domain_b_cyber_range"
        enriched_metrics["range_state"] = rng.state

        payload = {
            "source_id": f"range-{range_id}",
            "source_service": source_service,
            "target_service": target_service,
            "event_type": event_type,
            "metrics": enriched_metrics,
        }
        detections = detection_engine.ingest_and_detect(db, payload)
        incidents = correlation_engine.correlate(db, detections)

        ai_analyses: List[Dict[str, Any]] = []
        if run_ai and incidents:
            for inc in incidents[:2]:
                res = ai_security_service.analyze_incident(
                    db=db,
                    incident_id=inc.incident_id,
                    requested_by_user_id=requested_by_user_id,
                )
                ai_analyses.append(res.model_dump())

        broker.publish_event(
            "aegis.platform",
            {
                "event_type": "platform.cyber_range.telemetry",
                "source_domain": "domain_b",
                "range_id": str(rng.range_id),
                "detections_count": len(detections),
                "incidents_count": len(incidents),
                "ai_analyses_count": len(ai_analyses),
            },
        )
        return {
            "range_id": str(rng.range_id),
            "source_type": "domain_b_cyber_range",
            "detections": [d.model_dump() for d in detections],
            "incidents": [i.model_dump() for i in incidents],
            "ai_analyses": ai_analyses,
        }

    def list_ranges(self, db: Session, limit: int = 25, offset: int = 0) -> List[Dict[str, Any]]:
        rows = db.query(CyberRange).order_by(CyberRange.created_at.desc()).offset(offset).limit(limit).all()
        return [
            {
                "range_id": str(r.range_id),
                "name": r.name,
                "scenario_name": r.scenario_name,
                "state": r.state,
                "network_name": r.network_name,
                "isolation_mode": r.isolation_mode,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]

    def list_executions(
        self, db: Session, limit: int = 25, offset: int = 0, state: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        q = db.query(DefenseExecutionRecord)
        if state:
            q = q.filter(DefenseExecutionRecord.state == state)
        rows = q.order_by(DefenseExecutionRecord.created_at.desc()).offset(offset).limit(limit).all()
        return [
            {
                "execution_id": str(r.execution_id),
                "correlation_id": str(r.correlation_id),
                "incident_id": str(r.incident_id) if r.incident_id else None,
                "approval_id": str(r.approval_id) if r.approval_id else None,
                "range_id": str(r.range_id) if r.range_id else None,
                "state": r.state,
                "ddps_approved": r.ddps_approved,
                "proposed_action": r.proposed_action,
                "error_message": r.error_message,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]

    def list_audit_logs(self, db: Session, limit: int = 50, offset: int = 0) -> List[Dict[str, Any]]:
        rows = (
            db.query(ApprovalAuditLog).order_by(ApprovalAuditLog.recorded_at.desc()).offset(offset).limit(limit).all()
        )
        return [
            {
                "audit_id": str(r.audit_id),
                "approval_id": str(r.approval_id),
                "actor_username": r.actor_username,
                "from_status": r.from_status,
                "to_status": r.to_status,
                "reason": r.reason,
                "recorded_at": r.recorded_at.isoformat() if r.recorded_at else None,
            }
            for r in rows
        ]


platform_orchestrator = PlatformOrchestrator()
