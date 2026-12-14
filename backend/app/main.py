"""

Main FastAPI Orchestrator Core — localhost (BASTION X).

Compliant with Section 10 of Master Execution Specification & Hybrid Database Architecture.

"""

import os
import sys
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session


# Ensure root in sys.path

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))


from backend.app.api.routes_environments import router as router_environments

from backend.app.api.routes_scenarios import router as router_scenarios

from backend.app.api.routes_training import router as router_training

from backend.app.api.routes_metrics import router as router_metrics

from backend.app.api.websocket_handler import router as router_websocket

from backend.app.api.routes_mitre import router as router_mitre

from backend.app.api.routes_simulations import router as router_simulations

from backend.app.api.routes_policy import router as router_policy

from backend.app.api.routes_auth import router as router_auth

from backend.app.api.routes_cyber_range import router as router_cyber_range

from backend.app.api.routes_aegis import router as router_aegis

from backend.app.api.routes_approvals import router as router_approvals

from backend.app.api.routes_ai import router as router_ai
from backend.app.api.routes_enterprise import router as router_enterprise
from backend.app.api.routes_hunting import router_attack_graph, router_hunting, router_investigations
from backend.app.api.routes_intelligence import router as router_intelligence
from backend.app.api.routes_platform import router as router_platform
from backend.app.api.routes_autonomous import router as router_autonomous
from backend.app.api.routes_distributed import get_instance_id, router as router_distributed
from backend.app.api.routes_ops import router as router_ops
from backend.app.api.websocket_handler import ws_manager
from backend.app.auth.security import AuthenticatedUser, require_permission
from backend.db.postgres import get_db

from backend.app.environments.docker_manager import docker_manager

from backend.app.orchestrator.training_service import trainer_service
from backend.app.telemetry.redis_broker import broker

from backend.db.postgres import init_db

from backend.db.seed import seed_database


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialises persistent schema, validates auth config, and seeds environments & MITRE techniques."""

    from backend.app.auth.security import validate_auth_configuration
    from backend.db.postgres import get_db, is_strict_postgres, validate_database_configuration

    validate_auth_configuration()
    validate_database_configuration()

    try:
        init_db()

        db_gen = get_db()
        seed_session = next(db_gen)
        try:
            seed_database(seed_session)
        finally:
            db_gen.close()

    except Exception as e:
        if is_strict_postgres():
            raise
        print(f"[Warning] Database initialization or seeding deferred: {e}")

    await broker.initialize_async()
    try:
        yield
    finally:
        await broker.shutdown_async()
        try:
            from backend.db.postgres import engine

            engine.dispose()
        except Exception:
            pass


app = FastAPI(
    title="localhost (BASTION X) — Orchestrator API",
    description="Adaptive Multi-Layer Network Defence Simulator Orchestration Core",
    version="1.0.0",
    lifespan=lifespan,
)


# CORS configuration for frontend

_raw_cors = os.getenv("BASTIONX_CORS_ORIGINS", "*").strip()
_cors_origins = [o.strip() for o in _raw_cors.split(",") if o.strip()] if _raw_cors != "*" else ["*"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


import collections
import json as _json
import logging as _logging
import time as _time

_obs_logger = _logging.getLogger("bastionx.observability")
_latencies_ms: collections.deque = collections.deque(maxlen=2000)
_obs_counts = {"requests_total": 0, "errors_4xx": 0, "errors_5xx": 0}


@app.middleware("http")
async def correlation_id_middleware(request: Request, call_next):
    from backend.app.distributed.redis_client import redis_coordinator

    corr_id = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
    request.state.correlation_id = corr_id
    inst_id = get_instance_id()

    max_body = int(os.getenv("BASTIONX_MAX_BODY_BYTES", "2097152"))
    content_len = request.headers.get("content-length")
    if content_len:
        try:
            if int(content_len) > max_body:
                return JSONResponse(
                    status_code=413,
                    content={"detail": "Request payload too large"},
                    headers={"X-Correlation-ID": corr_id, "X-Instance-ID": inst_id},
                )
        except ValueError:
            return JSONResponse(
                status_code=400,
                content={"detail": "Invalid Content-Length header"},
                headers={"X-Correlation-ID": corr_id, "X-Instance-ID": inst_id},
            )

    if request.method == "POST" and request.url.path == "/api/v1/auth/login":
        rl_subj = (request.client.host if request.client else "unknown").replace(":", "_")
        login_limit = int(os.getenv("BASTIONX_LOGIN_RATE_LIMIT", "120"))
        allowed, remaining, reset_s = redis_coordinator.check_rate_limit(
            tenant_id="global", subject=f"login_ip:{rl_subj}", limit=login_limit, window_seconds=60
        )
        if not allowed:
            return JSONResponse(
                status_code=429,
                content={"detail": "Too many login attempts; rate limit exceeded"},
                headers={
                    "X-Correlation-ID": corr_id,
                    "X-Instance-ID": inst_id,
                    "X-RateLimit-Limit": str(login_limit),
                    "X-RateLimit-Remaining": str(remaining),
                    "Retry-After": str(reset_s),
                },
            )

    if request.method == "POST" and (
        request.url.path.startswith("/api/v1/ai/") or request.url.path == "/api/v1/autonomous/explain"
    ):
        rl_subj = (request.client.host if request.client else "unknown").replace(":", "_")
        rl_limit = int(os.getenv("BASTIONX_AI_RATE_LIMIT", "60"))
        allowed, remaining, reset_s = redis_coordinator.check_rate_limit(
            tenant_id="global", subject=f"ai_ip:{rl_subj}", limit=rl_limit, window_seconds=60
        )
        if not allowed:
            return JSONResponse(
                status_code=429,
                content={"detail": "Distributed rate limit exceeded for AI endpoint"},
                headers={
                    "X-Correlation-ID": corr_id,
                    "X-Instance-ID": inst_id,
                    "X-RateLimit-Limit": str(rl_limit),
                    "X-RateLimit-Remaining": str(remaining),
                    "Retry-After": str(reset_s),
                },
            )

    t0 = _time.perf_counter()
    response = await call_next(request)
    dt_ms = round((_time.perf_counter() - t0) * 1000.0, 2)
    _obs_counts["requests_total"] += 1
    if 400 <= response.status_code < 500:
        _obs_counts["errors_4xx"] += 1
    elif response.status_code >= 500:
        _obs_counts["errors_5xx"] += 1
    _latencies_ms.append(dt_ms)
    _obs_logger.info(
        _json.dumps(
            {
                "event": "http_request",
                "instance_id": inst_id,
                "correlation_id": corr_id,
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "latency_ms": dt_ms,
            }
        )
    )
    response.headers["X-Correlation-ID"] = corr_id
    response.headers["X-Instance-ID"] = inst_id
    return response


# Include API Routers

app.include_router(router_environments)

app.include_router(router_scenarios)

app.include_router(router_training)

app.include_router(router_metrics)

app.include_router(router_websocket)

app.include_router(router_mitre)

app.include_router(router_simulations)

app.include_router(router_policy)

app.include_router(router_auth)

app.include_router(router_cyber_range)

app.include_router(router_aegis)

app.include_router(router_approvals)

app.include_router(router_ai)
app.include_router(router_intelligence)
app.include_router(router_platform)
app.include_router(router_hunting)
app.include_router(router_attack_graph)
app.include_router(router_investigations)
app.include_router(router_enterprise)
app.include_router(router_autonomous)
app.include_router(router_distributed)
app.include_router(router_ops)


frontend_dist_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "dist"))

frontend_assets_dir = os.path.join(frontend_dist_dir, "assets")

if os.path.exists(frontend_assets_dir):
    app.mount("/assets", StaticFiles(directory=frontend_assets_dir), name="assets")


@app.get("/")
@app.get("/health")
@app.get("/api/v1/health")
def root(request: Request):

    accept = request.headers.get("accept", "")

    if "text/html" in accept and "application/json" not in accept and request.url.path == "/":
        dist_index = os.path.join(frontend_dist_dir, "index.html")

        if os.path.exists(dist_index):
            with open(dist_index, "r", encoding="utf-8") as f:
                return HTMLResponse(content=f.read())

    return {
        "project": "localhost (BASTION X)",
        "subtitle": "Adaptive Multi-Layer Network Defence Simulator",
        "status": "online",
        "trainer_status": trainer_service.get_status(),
        "telemetry_broker": broker.get_status(),
        "docker_workers": docker_manager.get_worker_urls(),
        "documentation": "/docs",
        "live_dashboard": "/dashboard",
        "mitre_catalog": "/api/mitre/techniques",
        "simulations": "/api/simulations",
        "policy_metadata": "/api/v1/policy/metadata",
    }


@app.get("/api/v1/health/live")
def health_live():
    return {
        "status": "alive",
        "instance_id": get_instance_id(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/api/v1/health/ready")
def health_ready(db: Session = Depends(get_db)):
    db_ok = False
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    broker_st = broker.get_status()
    payload = {
        "status": "ready" if db_ok else "unavailable",
        "instance_id": get_instance_id(),
        "database": "ok" if db_ok else "error",
        "redis": "ok" if broker_st.get("redis_connected") else "degraded",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    return JSONResponse(status_code=200 if db_ok else 503, content=payload)


@app.get("/api/v1/health/detailed")
def health_detailed(
    db: Session = Depends(get_db),
    _: AuthenticatedUser = Depends(require_permission("incidents:view")),
):
    from backend.app.ai_security.service import ai_security_service
    from backend.app.cyber_range.orchestrator import cyber_range_orchestrator
    from backend.app.threat_hunting.attack_graph import attack_graph_service
    from backend.db.postgres import get_pool_stats

    db_ok = False
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    neo4j_ok = False
    try:
        drv = attack_graph_service._get_sync_neo4j_driver()
        if drv is not None:
            neo4j_ok = True
            if hasattr(drv, "close"):
                drv.close()
    except Exception:
        neo4j_ok = False

    ai_h = ai_security_service.provider.health_check()
    return {
        "status": "ok" if db_ok else "degraded",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "database": {"connected": db_ok, "pool": get_pool_stats()},
        "redis": broker.get_status(),
        "neo4j": {"connected": neo4j_ok, "fallback_ready": True},
        "docker": {"available": cyber_range_orchestrator.is_docker_available()},
        "workers": {
            "trainer": trainer_service.get_status(),
            "docker_workers": docker_manager.check_worker_health(),
        },
        "ai_provider": {
            "provider": ai_h.provider,
            "model": ai_h.model,
            "operating_state": ai_h.operating_state.value,
            "healthy": ai_h.healthy,
            "credentials_configured": ai_h.credentials_configured,
        },
        "websocket": {"active_connections": len(ws_manager.active_connections)},
    }


@app.get("/api/v1/observability/metrics")
def get_observability_metrics(
    _: AuthenticatedUser = Depends(require_permission("incidents:view")),
):
    from backend.db.postgres import get_pool_stats

    lats = sorted(_latencies_ms)
    n = len(lats)
    p50 = lats[int(n * 0.50)] if n else 0.0
    p95 = lats[min(n - 1, int(n * 0.95))] if n else 0.0
    p99 = lats[min(n - 1, int(n * 0.99))] if n else 0.0
    return {
        "requests_total": _obs_counts["requests_total"],
        "errors_4xx": _obs_counts["errors_4xx"],
        "errors_5xx": _obs_counts["errors_5xx"],
        "latency_ms": {"p50": p50, "p95": p95, "p99": p99, "sample_size": n},
        "database_pool": get_pool_stats(),
        "websocket_connections": len(ws_manager.active_connections),
        "trainer": trainer_service.get_status(),
    }


@app.get("/dashboard", response_class=HTMLResponse)
def embedded_dashboard():
    """Renders the presentation-ready BASTION X Command Deck."""

    dist_index = os.path.join(frontend_dist_dir, "index.html")

    if os.path.exists(dist_index):
        with open(dist_index, "r", encoding="utf-8") as f:
            return f.read()

    frontend_index = os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "index.html")

    if os.path.exists(frontend_index):
        with open(frontend_index, "r", encoding="utf-8") as f:
            return f.read()

    return """

    <!DOCTYPE html>

    <html lang="en">

    <head>

        <meta charset="UTF-8">

        <title>localhost (BASTION X) — Live Command Deck</title>

        <script src="https://cdn.tailwindcss.com"></script>

        <style>

            body { background-color: #0b1120; color: #e2e8f0; font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; }

        </style>

    </head>

    <body class="p-6">

        <header class="border-b border-slate-700 pb-4 mb-6 flex justify-between items-center">

            <div>

                <h1 class="text-2xl font-bold text-cyan-400">localhost (BASTION X) Command Centre</h1>

                <p class="text-xs text-slate-400">Adaptive Multi-Layer Network Defence Simulator — Live Telemetry Deck</p>

            </div>

            <div class="flex gap-2">

                <button onclick="startTraining()" class="bg-cyan-600 hover:bg-cyan-500 text-white px-3 py-1.5 rounded text-xs font-semibold">▶ Start RL Training</button>

                <button onclick="stopTraining()" class="bg-rose-700 hover:bg-rose-600 text-white px-3 py-1.5 rounded text-xs font-semibold">⏹ Stop</button>

            </div>

        </header>



        <div class="grid grid-cols-1 md:grid-cols-4 gap-4 mb-6">

            <div class="bg-slate-900 border border-slate-800 p-4 rounded-lg">

                <span class="text-xs text-slate-400">Env A (Baseline)</span>

                <div id="env-a-avail" class="text-2xl font-bold text-rose-400 mt-1">--%</div>

                <div class="text-xs text-slate-500 mt-1">Fixed Permissive</div>

            </div>

            <div class="bg-slate-900 border border-slate-800 p-4 rounded-lg">

                <span class="text-xs text-cyan-400">Env B (Adaptive DDPS)</span>

                <div id="env-b-avail" class="text-2xl font-bold text-emerald-400 mt-1">--%</div>

                <div class="text-xs text-slate-500 mt-1">Shared PPO Active</div>

            </div>

            <div class="bg-slate-900 border border-slate-800 p-4 rounded-lg">

                <span class="text-xs text-slate-400">Env C (Hardened)</span>

                <div id="env-c-avail" class="text-2xl font-bold text-blue-400 mt-1">--%</div>

                <div class="text-xs text-slate-500 mt-1">Strict Zero-Trust</div>

            </div>

            <div class="bg-slate-900 border border-slate-800 p-4 rounded-lg">

                <span class="text-xs text-slate-400">Env D (Experimental)</span>

                <div id="env-d-avail" class="text-2xl font-bold text-amber-400 mt-1">--%</div>

                <div class="text-xs text-slate-500 mt-1">Heuristic Policy</div>

            </div>

        </div>



        <div class="grid grid-cols-1 lg:grid-cols-3 gap-6">

            <div class="bg-slate-900 border border-slate-800 p-4 rounded-lg lg:col-span-2">

                <h3 class="text-sm font-semibold text-slate-300 mb-3">Live Telemetry Feed (WebSocket)</h3>

                <div id="telemetry-log" class="bg-slate-950 p-3 rounded text-xs text-slate-300 h-64 overflow-y-auto space-y-1">

                    Connecting to WebSocket...

                </div>

            </div>

            <div class="bg-slate-900 border border-slate-800 p-4 rounded-lg">

                <h3 class="text-sm font-semibold text-slate-300 mb-3">Gemma 4 Reasoning Explanation</h3>

                <div id="gemma-box" class="bg-slate-950 p-3 rounded text-xs text-slate-300 h-64 overflow-y-auto">

                    Waiting for episode evaluation report...

                </div>

            </div>

        </div>



        <script>

            const logBox = document.getElementById("telemetry-log");

            const gemmaBox = document.getElementById("gemma-box");



            function connectWS() {

                const ws = new WebSocket(`ws://${location.host}/ws/v1/experiments/exp-live`);

                ws.onopen = () => { logBox.innerHTML = "<div>[WebSocket Connected] Listening for telemetry...</div>"; };

                ws.onmessage = (e) => {

                    const data = JSON.parse(e.data);

                    if (data.event_type === "environment.telemetry") {

                        const w = data.workers;

                        document.getElementById("env-a-avail").innerText = w.env_a_baseline.metrics.effective_availability_pct.toFixed(1) + "%";

                        document.getElementById("env-b-avail").innerText = w.env_b_adaptive.metrics.effective_availability_pct.toFixed(1) + "%";

                        document.getElementById("env-c-avail").innerText = w.env_c_hardened.metrics.effective_availability_pct.toFixed(1) + "%";

                        document.getElementById("env-d-avail").innerText = w.env_d_experimental.metrics.effective_availability_pct.toFixed(1) + "%";



                        const item = document.createElement("div");

                        item.innerText = `[T+${data.step}s] Ep ${data.episode} | Env-B Avail: ${w.env_b_adaptive.metrics.effective_availability_pct.toFixed(1)}% | Blast: ${w.env_b_adaptive.metrics.blast_radius_factor.toFixed(2)}`;

                        logBox.prepend(item);

                    }

                };

            }

            connectWS();



            async function startTraining() {

                await fetch('/api/v1/training/start', {

                    method: 'POST',

                    headers: {'Content-Type': 'application/json'},

                    body: JSON.stringify({experiment_id: 'exp-live', scenario_name: 'black_sky', max_episodes: 3, steps_per_episode: 50})

                });

            }



            async function stopTraining() {

                await fetch('/api/v1/training/exp-live/stop', {method: 'POST'});

            }



            // Fetch initial report

            fetch('/api/v1/experiments/exp-live/report').then(r => r.json()).then(data => {

                const g = data.gemma_ai_explanation;

                gemmaBox.innerHTML = `

                    <p class="font-bold text-cyan-400 mb-1">Diagnosis:</p>

                    <p class="mb-2">${g.incident_summary}</p>

                    <p class="font-bold text-emerald-400 mb-1">Defensive Action:</p>

                    <p class="mb-2">${g.defensive_action_explanation}</p>

                    <p class="font-bold text-amber-400 mb-1">Outcome:</p>

                    <p>${g.policy_outcome}</p>

                `;

            }).catch(() => {});

        </script>

    </body>

    </html>

    """


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.app.main:app", host="0.0.0.0", port=8000, reload=True)
