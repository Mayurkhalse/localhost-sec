"""
Per-Run Cyber-Range Orchestration Service (Feature A — Domain B).
Manages isolated Docker bridge networks, resource-limited non-privileged containers,
health verification, explicit lifecycle state transitions, and compensating cleanup.
"""

import logging
import subprocess
import threading
import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from backend.app.telemetry.redis_broker import broker
from backend.db.models import CyberRange, CyberRangeContainer

logger = logging.getLogger("localhost.cyber_range")


class RangeState(str, Enum):
    CREATING = "CREATING"
    STARTING = "STARTING"
    HEALTHY = "HEALTHY"
    RUNNING = "RUNNING"
    STOPPING = "STOPPING"
    STOPPED = "STOPPED"
    FAILED = "FAILED"
    CLEANUP_PENDING = "CLEANUP_PENDING"
    CLEANED = "CLEANED"


VALID_RANGE_TRANSITIONS: Dict[RangeState, set[RangeState]] = {
    RangeState.CREATING: {RangeState.STARTING, RangeState.FAILED, RangeState.CLEANUP_PENDING},
    RangeState.STARTING: {RangeState.HEALTHY, RangeState.FAILED, RangeState.STOPPING},
    RangeState.HEALTHY: {RangeState.RUNNING, RangeState.STOPPING, RangeState.FAILED},
    RangeState.RUNNING: {RangeState.STOPPING, RangeState.FAILED},
    RangeState.STOPPING: {RangeState.STOPPED, RangeState.FAILED, RangeState.CLEANUP_PENDING},
    RangeState.STOPPED: {RangeState.CLEANUP_PENDING, RangeState.CLEANED, RangeState.STARTING},
    RangeState.FAILED: {RangeState.CLEANUP_PENDING, RangeState.CLEANED},
    RangeState.CLEANUP_PENDING: {RangeState.CLEANED, RangeState.FAILED},
    RangeState.CLEANED: set(),
}

APPROVED_SERVICE_ROLES = [
    ("edge_gateway", "0.5", "256m", 64),
    ("auth_service", "0.5", "256m", 64),
    ("app_api", "0.5", "256m", 64),
]


class CyberRangeOrchestrator:
    """
    Controls per-run Docker cyber-ranges with strict isolation:
    - Internal bridge network (`--internal`)
    - Non-privileged (`--cap-drop ALL --security-opt no-new-privileges:true`)
    - CPU / memory / PID limits
    - Ownership labels (`bastionx.range_id`) for isolated cleanup
    """

    def __init__(self, command_timeout_s: float = 15.0):
        self.command_timeout_s = command_timeout_s
        self._lock = threading.Lock()

    def _run_docker(self, args: List[str], check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["docker", *args],
            capture_output=True,
            text=True,
            timeout=self.command_timeout_s,
            check=check,
        )

    def is_docker_available(self) -> bool:
        try:
            res = self._run_docker(["version", "--format", "{{.Server.Version}}"], check=False)
            return res.returncode == 0
        except Exception:
            return False

    def _select_approved_image(self) -> str:
        for candidate in ("localhost-sec-worker-b:latest", "redis:7-alpine", "alpine:3.19"):
            res = self._run_docker(["image", "inspect", candidate], check=False)
            if res.returncode == 0:
                return candidate
        return "alpine:3.19"

    def _transition_range(
        self, db: Session, range_row: CyberRange, target: RangeState, error: Optional[str] = None
    ) -> None:
        current = RangeState(range_row.state)
        if current == target:
            return
        if target not in VALID_RANGE_TRANSITIONS.get(current, set()):
            raise ValueError(f"Invalid cyber-range transition: {current.value} -> {target.value}")
        range_row.state = target.value
        range_row.updated_at = datetime.now(timezone.utc)
        if error is not None:
            range_row.error_message = error
        db.commit()
        broker.publish_event(
            "cyber_range.lifecycle",
            {
                "event_type": "cyber_range.lifecycle",
                "range_id": str(range_row.range_id),
                "state": target.value,
                "network_name": range_row.network_name,
                "error": error,
            },
        )

    def create_range(
        self,
        db: Session,
        name: str,
        scenario_name: str = "black_sky",
        created_by_user_id: Optional[str] = None,
        auto_start: bool = True,
    ) -> Dict[str, Any]:
        range_uuid = uuid.uuid4()
        short_id = range_uuid.hex[:10]
        network_name = f"bastionx-range-{short_id}"
        creator_uuid = uuid.UUID(created_by_user_id) if created_by_user_id else None

        topology = {
            "network": network_name,
            "isolation": "internal_bridge",
            "nodes": [role for role, _, _, _ in APPROVED_SERVICE_ROLES],
            "edges": [["edge_gateway", "auth_service"], ["edge_gateway", "app_api"], ["auth_service", "app_api"]],
        }

        range_row = CyberRange(
            range_id=range_uuid,
            name=name,
            created_by=creator_uuid,
            scenario_name=scenario_name,
            state=RangeState.CREATING.value,
            network_name=network_name,
            isolation_mode="internal_bridge",
            topology=topology,
        )
        db.add(range_row)
        db.commit()
        db.refresh(range_row)

        if not self.is_docker_available():
            self._transition_range(db, range_row, RangeState.FAILED, error="Docker daemon unavailable")
            return self.get_range(db, str(range_uuid))

        image = self._select_approved_image()
        try:
            # Create isolated internal bridge network (no external routing)
            self._run_docker(
                [
                    "network",
                    "create",
                    "--driver",
                    "bridge",
                    "--internal",
                    "--label",
                    f"bastionx.range_id={range_uuid}",
                    network_name,
                ]
            )

            self._transition_range(db, range_row, RangeState.STARTING)

            for role, cpu_lim, mem_lim, pids_lim in APPROVED_SERVICE_ROLES:
                cname = f"bastionx-{short_id}-{role}"
                run_res = self._run_docker(
                    [
                        "run",
                        "-d",
                        "--name",
                        cname,
                        "--network",
                        network_name,
                        "--cpus",
                        cpu_lim,
                        "--memory",
                        mem_lim,
                        "--pids-limit",
                        str(pids_lim),
                        "--cap-drop",
                        "ALL",
                        "--read-only",
                        "--security-opt",
                        "no-new-privileges:true",
                        "--label",
                        f"bastionx.range_id={range_uuid}",
                        "--label",
                        f"bastionx.service_role={role}",
                        "--entrypoint",
                        "sh",
                        image,
                        "-c",
                        "sleep 600",
                    ]
                )
                cid = run_res.stdout.strip()
                db.add(
                    CyberRangeContainer(
                        range_id=range_uuid,
                        container_name=cname,
                        docker_container_id=cid,
                        service_role=role,
                        image=image,
                        cpu_limit=cpu_lim,
                        memory_limit=mem_lim,
                        pids_limit=pids_lim,
                        health_status="healthy",
                        state=RangeState.HEALTHY.value,
                    )
                )
            db.commit()

            # Verify readiness of all containers in range
            self._verify_containers_health(db, range_uuid)
            self._transition_range(db, range_row, RangeState.HEALTHY)
            if auto_start:
                self._transition_range(db, range_row, RangeState.RUNNING)
        except Exception as exc:
            logger.error("Cyber-range creation failed for %s: %s", range_uuid, exc)
            self._compensating_docker_cleanup(str(range_uuid), network_name)
            try:
                self._transition_range(db, range_row, RangeState.FAILED, error=str(exc))
                self._transition_range(db, range_row, RangeState.CLEANUP_PENDING)
                self._transition_range(db, range_row, RangeState.CLEANED)
            except Exception:
                db.rollback()
        return self.get_range(db, str(range_uuid))

    def _verify_containers_health(self, db: Session, range_uuid: uuid.UUID) -> None:
        containers = db.query(CyberRangeContainer).filter_by(range_id=range_uuid).all()
        for c in containers:
            if not c.docker_container_id:
                raise RuntimeError(f"Missing container ID for {c.container_name}")
            insp = self._run_docker(["inspect", "--format", "{{.State.Running}}", c.docker_container_id])
            if insp.stdout.strip().lower() != "true":
                c.health_status = "unhealthy"
                c.state = RangeState.FAILED.value
                db.commit()
                raise RuntimeError(f"Container {c.container_name} failed readiness check")
            c.health_status = "healthy"
            c.state = RangeState.RUNNING.value
        db.commit()

    def start_range(self, db: Session, range_id: str) -> Dict[str, Any]:
        with self._lock:
            range_row = self._get_row_or_raise(db, range_id)
            if range_row.state == RangeState.RUNNING.value:
                return self.get_range(db, range_id)
            if range_row.state == RangeState.HEALTHY.value:
                self._transition_range(db, range_row, RangeState.RUNNING)
                return self.get_range(db, range_id)
            raise ValueError(f"Cannot start range from state {range_row.state}")

    def stop_range(self, db: Session, range_id: str) -> Dict[str, Any]:
        with self._lock:
            range_row = self._get_row_or_raise(db, range_id)
            if range_row.state in (RangeState.STOPPED.value, RangeState.CLEANED.value):
                return self.get_range(db, range_id)
            if range_row.state in (RangeState.RUNNING.value, RangeState.HEALTHY.value, RangeState.STARTING.value):
                self._transition_range(db, range_row, RangeState.STOPPING)
            self._compensating_docker_cleanup(range_id, range_row.network_name)
            for c in db.query(CyberRangeContainer).filter_by(range_id=range_row.range_id).all():
                c.state = RangeState.STOPPED.value
                c.health_status = "stopped"
            db.commit()
            if range_row.state == RangeState.STOPPING.value:
                self._transition_range(db, range_row, RangeState.STOPPED)
            elif range_row.state == RangeState.FAILED.value:
                self._transition_range(db, range_row, RangeState.CLEANUP_PENDING)
                self._transition_range(db, range_row, RangeState.CLEANED)
            return self.get_range(db, range_id)

    def delete_range(self, db: Session, range_id: str) -> Dict[str, Any]:
        with self._lock:
            range_row = self._get_row_or_raise(db, range_id)
            if range_row.state != RangeState.CLEANED.value:
                if range_row.state in (RangeState.RUNNING.value, RangeState.HEALTHY.value, RangeState.STARTING.value):
                    self._transition_range(db, range_row, RangeState.STOPPING)
                    self._transition_range(db, range_row, RangeState.STOPPED)
                self._compensating_docker_cleanup(range_id, range_row.network_name)
                for c in db.query(CyberRangeContainer).filter_by(range_id=range_row.range_id).all():
                    c.state = RangeState.CLEANED.value
                    c.health_status = "removed"
                db.commit()
                if range_row.state in (RangeState.STOPPED.value, RangeState.FAILED.value, RangeState.CREATING.value):
                    self._transition_range(db, range_row, RangeState.CLEANUP_PENDING)
                if range_row.state == RangeState.CLEANUP_PENDING.value:
                    self._transition_range(db, range_row, RangeState.CLEANED)
            return self.get_range(db, range_id)

    def _compensating_docker_cleanup(self, range_id: str, network_name: str) -> None:
        """Strictly removes only Docker containers and networks labeled with this range_id."""
        try:
            ps = self._run_docker(
                ["ps", "-aq", "--filter", f"label=bastionx.range_id={range_id}"],
                check=False,
            )
            cids = [line.strip() for line in ps.stdout.splitlines() if line.strip()]
            if cids:
                self._run_docker(["rm", "-f", *cids], check=False)
            self._run_docker(["network", "rm", network_name], check=False)
        except Exception as exc:
            logger.warning("Compensating Docker cleanup warning for range %s: %s", range_id, exc)

    def _get_row_or_raise(self, db: Session, range_id: str) -> CyberRange:
        rid = uuid.UUID(range_id)
        row = db.query(CyberRange).filter_by(range_id=rid).first()
        if not row:
            raise KeyError(f"CyberRange {range_id} not found")
        return row

    def get_range(self, db: Session, range_id: str) -> Dict[str, Any]:
        row = self._get_row_or_raise(db, range_id)
        containers = self.get_containers(db, range_id)
        return {
            "range_id": str(row.range_id),
            "name": row.name,
            "scenario_name": row.scenario_name,
            "state": row.state,
            "network_name": row.network_name,
            "isolation_mode": row.isolation_mode,
            "topology": row.topology,
            "error_message": row.error_message,
            "containers": containers,
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        }

    def get_containers(self, db: Session, range_id: str) -> List[Dict[str, Any]]:
        rid = uuid.UUID(range_id)
        rows = db.query(CyberRangeContainer).filter_by(range_id=rid).all()
        return [
            {
                "container_record_id": str(c.container_record_id),
                "container_name": c.container_name,
                "docker_container_id": c.docker_container_id,
                "service_role": c.service_role,
                "image": c.image,
                "cpu_limit": c.cpu_limit,
                "memory_limit": c.memory_limit,
                "pids_limit": c.pids_limit,
                "health_status": c.health_status,
                "state": c.state,
            }
            for c in rows
        ]


cyber_range_orchestrator = CyberRangeOrchestrator()
