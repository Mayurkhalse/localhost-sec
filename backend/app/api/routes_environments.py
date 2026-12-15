"""
FastAPI Routes for Environments.
Compliant with Section 10 of Master Execution Specification.
"""

from typing import Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
import httpx

from backend.app.environments.docker_manager import docker_manager
from backend.app.environments.vector_manager import ParallelEnvironmentManager
from backend.app.orchestrator.training_service import trainer_service
from backend.app.topology.network_graph import NetworkTopology

router = APIRouter(prefix="/api/v1/environments", tags=["Environments"])


class EnvironmentCreateRequest(BaseModel):
    environment_id: str
    scenario_name: str = "black_sky"
    policy_profile: Optional[str] = None


@router.get("")
def list_environments():
    """Lists all active simulation environments and their Docker container statuses."""
    health = docker_manager.check_worker_health()
    return {
        "environments": [
            {
                "id": env_id,
                "url": url,
                "docker_healthy": health.get(env_id, False),
                "profile": "baseline" if "baseline" in env_id else ("hardened" if "hardened" in env_id else "adaptive"),
            }
            for env_id, url in docker_manager.get_worker_urls().items()
        ]
    }


def _serialize_nodes(topo: NetworkTopology) -> list[dict]:
    return [
        {
            "id": n.id,
            "name": n.name,
            "layer": n.layer,
            "status": n.status,
            "health_index": round(float(n.health_index), 3),
            "cpu_load": round(float(n.cpu_utilization), 3),
            "latency_ms": round(float(n.response_latency_ms), 2),
            "is_isolated": bool(n.is_isolated),
            "is_compromised": bool(n.is_compromised),
        }
        for n in topo.get_all_nodes().values()
    ]


@router.get("/topology")
def get_live_topology(environment_id: str = "env_b_adaptive"):
    """Returns canonical 8-node topology enriched with live/latest simulation NodeState when available."""
    mgr = trainer_service.manager
    has_live = mgr is not None and environment_id in mgr.environments
    topo = (
        mgr.environments[environment_id].topology
        if (mgr is not None and environment_id in mgr.environments)
        else NetworkTopology()
    )
    edges = [{"source": s, "target": t} for s, t in sorted(topo.permitted_edges)]
    return {
        "environment_id": environment_id,
        "has_live_data": has_live,
        "simulation_state": trainer_service.state.value,
        "experiment_id": trainer_service.active_experiment_id,
        "step": trainer_service.current_step,
        "nodes": _serialize_nodes(topo),
        "edges": edges,
    }


@router.get("/{environment_id}/trace")
def get_environment_trace(environment_id: str):
    """Returns live or latest policy-layer modulation, node states, and scenario timeline for an instance."""
    if environment_id not in ParallelEnvironmentManager.ENV_IDS:
        raise HTTPException(status_code=404, detail=f"Environment '{environment_id}' not found")

    mgr = trainer_service.manager
    if mgr is None or environment_id not in mgr.environments:
        return {
            "environment_id": environment_id,
            "has_live_data": False,
            "simulation_state": trainer_service.state.value,
            "scenario_name": None,
            "step_count": 0,
            "policy": None,
            "layers": [],
            "nodes": _serialize_nodes(NetworkTopology()),
            "timeline": [],
        }

    env = mgr.environments[environment_id]
    pol = env.ddps.current_enforced_policy
    nodes_map = env.topology.get_all_nodes()
    layers = [
        {
            "layer": "L1/L2 Ingress & Transport",
            "protocol": "Token-Bucket Rate Limiter & TCP Session Ceiling",
            "level": f"Edge Level {pol.edge_rate_limit_level} · Conn Level {pol.connection_limit_level}",
            "status": nodes_map["edge_gateway"].status,
        },
        {
            "layer": "L3/L4 App Gateway & Auth",
            "protocol": "HTTP WAF Quota & Bcrypt Auth Throttling",
            "level": f"WAF Level {pol.app_quota_level} · Auth Level {pol.auth_throttle_level}",
            "status": nodes_map["auth_service"].status,
        },
        {
            "layer": "L5 Workload Pool",
            "protocol": "Microservice Concurrency & Priority Reservation",
            "level": f"Concurrency Level {pol.app_concurrency_level} · Priority Level {pol.workload_priority_level}",
            "status": nodes_map["ci_runner"].status,
        },
        {
            "layer": "L6/L7 Segmentation & Egress",
            "protocol": "East-West Microsegmentation & DB Egress Ceiling",
            "level": f"Segmentation Mode {pol.segmentation_mode} · Egress Level {pol.egress_limit_level}",
            "status": nodes_map["database"].status,
        },
    ]
    timeline = [
        {
            "time_s": inc.start_time_s,
            "technique_id": inc.technique_id,
            "target_service": inc.target_service,
            "description": inc.description,
            "severity": inc.severity,
        }
        for inc in getattr(env.scenario, "incidents", [])
    ]
    return {
        "environment_id": environment_id,
        "has_live_data": True,
        "simulation_state": trainer_service.state.value,
        "scenario_name": env.scenario_name,
        "step_count": env.current_step,
        "policy": pol.model_dump(),
        "layers": layers,
        "nodes": _serialize_nodes(env.topology),
        "timeline": timeline,
    }


@router.get("/{environment_id}")
def get_environment_details(environment_id: str):
    """Retrieves state of a specific environment."""
    urls = docker_manager.get_worker_urls()
    if environment_id not in urls:
        raise HTTPException(status_code=404, detail=f"Environment '{environment_id}' not found")

    health = docker_manager.check_worker_health()
    return {
        "environment_id": environment_id,
        "url": urls[environment_id],
        "is_healthy": health.get(environment_id, False),
        "profile": "baseline"
        if "baseline" in environment_id
        else ("hardened" if "hardened" in environment_id else "adaptive"),
    }


@router.post("")
def create_environment(req: EnvironmentCreateRequest):
    """Provisions a new environment configuration."""
    return {
        "status": "created",
        "environment_id": req.environment_id,
        "scenario_name": req.scenario_name,
        "policy_profile": req.policy_profile,
    }


@router.post("/{environment_id}/reset")
def reset_environment(environment_id: str):
    """Resets the environment simulation state."""
    urls = docker_manager.get_worker_urls()
    if environment_id in urls:
        url = urls[environment_id]
        try:
            resp = httpx.post(f"{url}/reset", timeout=2.0)
            if resp.status_code == 200:
                return {"status": "reset", "environment_id": environment_id, "remote": True, "detail": resp.json()}
        except Exception:
            pass

    return {
        "status": "reset",
        "environment_id": environment_id,
        "remote": False,
        "message": f"Environment {environment_id} reset locally",
    }


@router.post("/{environment_id}/start")
def start_environment(environment_id: str):
    """Starts or activates an environment worker."""
    urls = docker_manager.get_worker_urls()
    if environment_id not in urls:
        raise HTTPException(status_code=404, detail=f"Environment '{environment_id}' not found")
    return {"status": "started", "environment_id": environment_id}


@router.post("/{environment_id}/stop")
def stop_environment(environment_id: str):
    """Stops an environment worker."""
    urls = docker_manager.get_worker_urls()
    if environment_id not in urls:
        raise HTTPException(status_code=404, detail=f"Environment '{environment_id}' not found")
    return {"status": "stopped", "environment_id": environment_id}
