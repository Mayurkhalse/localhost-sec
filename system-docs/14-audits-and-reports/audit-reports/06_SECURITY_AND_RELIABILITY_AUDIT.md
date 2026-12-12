# 06 — Security and Reliability Audit

This is a static, non-invasive security and reliability review. Findings distinguish **Confirmed Issues** (directly observed in code) from **Potential Weaknesses** and **Unverified Concerns**.

---

## 1. Security Findings

### 1.1 Confirmed Issues
1. **Complete Absence of Authentication & Authorization (P1 — High)**
   - **Evidence:** All REST endpoints (`/api/v1/*`, `/api/mitre/*`, `/api/simulations/*`) and `WS /ws/v1/experiments/{id}` have zero authentication or role-based access control, despite `User`, `Role`, and `UserRole` tables existing in `backend/db/models.py`.
   - **Impact:** Any network client that can reach port `8000` (or `3000`) can start/stop training, trigger MITRE DB imports, start/stop simulations, and read all data. (Note: `main.py` binds to `0.0.0.0:8000`, and `frontend/server.js` binds to `0.0.0.0:3000`).
2. **Hardcoded Dummy Password Hash in Seeder (P2 — Medium)**
   - **Evidence:** `backend/db/seed.py:51` seeds `admin` with `password_hash="sha256$hashed_admin_password"`.
   - **Impact:** Not a real cryptographic hash (no salt, not bcrypt/argon2); if auth were ever wired to this column naively, it would be insecure.
3. **Permissive Wildcard CORS with `allow_credentials=True` (P2 — Medium)**
   - **Evidence:** `backend/app/main.py:50-56` sets `allow_origins=["*"]` alongside `allow_credentials=True`. `frontend/server.js:80,93` also sets `Access-Control-Allow-Origin: *`.
   - **Impact:** Allows any external origin to make cross-origin requests to the orchestrator if exposed beyond localhost.
4. **Hardcoded Default Infrastructure Credentials (P2 — Medium)**
   - **Evidence:** `docker-compose.yml:9-11,26` and `.env.example` / `postgres.py` / `neo4j_ephemeral.py` default to `postgres/postgrespassword` and `neo4j/neo4jpassword`.
   - **Impact:** Acceptable for local dev templates, risky if deployed without overriding `.env`.
5. **Unsafe `torch.load` Without `weights_only=True` (P2 — Medium)**
   - **Evidence:** `backend/app/rl/ppo_agent.py:244`: `torch.load(filepath, map_location=self.device)`.
   - **Impact:** PyTorch `torch.load` uses `pickle` by default; loading an untrusted `.pt` checkpoint file allows arbitrary code execution.
6. **Direct Subprocess Execution of `docker compose` (P3 — Low)**
   - **Evidence:** `backend/app/environments/docker_manager.py:43-44,54-55` runs `subprocess.run(["docker", "compose", "-f", self.compose_file, ...])` without shell=True (good), but `compose_file` is unvalidated if ever parameterized.

### 1.2 Potential Weaknesses
- **XSS / Injection Risk in Fallback HTML Dashboard:** `backend/app/main.py:209-216` interpolates `g.incident_summary`, `g.defensive_action_explanation`, `g.policy_outcome` via `innerHTML` in the fallback `/dashboard` page. Currently `g` comes from hardcoded strings in `gemma/service.py`, but if live LLM output were ever returned, `innerHTML` would allow HTML/XSS injection.
- **Unbounded In-Memory/Resource Growth:** `routes_training.py` allows `max_episodes` up to `100` and `steps_per_episode` up to `1000`, and `CentralTrainingService.metrics_history` grows unboundedly in memory.
- **No Rate Limiting:** None of the FastAPI endpoints have rate limiting.

### 1.3 Unverified Concerns
- **Dependency Vulnerabilities:** `backend/requirements.txt` uses open `>=` ranges (`fastapi>=0.100.0`, `torch>=2.0.0`, etc.) with no lockfile; exact installed versions and CVEs could not be audited without a `.venv`.

---

## 2. Reliability & Resilience Findings

1. **WebSocket Telemetry Stalls Permanently After 500 Events (P0 — Critical Bug)**
   - **Evidence:** `backend/app/telemetry/redis_broker.py:65-67` caps `in_memory_event_buffer` at 500 via `pop(0)`. `backend/app/api/websocket_handler.py:58,75-80` tracks `last_sent_count = len(buffer)` and only sends when `current_count > last_sent_count`.
   - **Impact:** Once 500 events have been buffered (e.g., 2.5 episodes of 50 steps across 4 workers, or ~10 seconds of training), `len(buffer)` stays at `500`, `current_count > last_sent_count` is always `False`, and **all WebSocket telemetry freezes permanently** until server restart.
2. **Training Thread Crash Locks `trainer_service` Permanently (P1 — High)**
   - **Evidence:** `backend/app/orchestrator/training_service.py:127-253` has no `try...finally` block around `_training_loop`.
   - **Impact:** If `RemoteWorkerEnv.reset()` or `.step()` raises an `httpx.ConnectError` or `HTTPStatusError` (e.g., Docker workers offline or restarted), the background thread dies and `self.is_running` remains `True` forever, blocking all future `POST /api/v1/training/start` calls.
3. **Silent Database Fallback Masks Outages (P1 — High)**
   - **Evidence:** `backend/db/postgres.py:74-81` (`get_db()`) and `backend/db/neo4j_ephemeral.py` silently fall back to ephemeral in-memory SQLite / dict graphs on any exception.
   - **Impact:** Operators have no visibility when PostgreSQL or Neo4j is down; data appears to save and immediately disappears on restart.
4. **No Retry/Timeout Resilience on Remote Docker Workers (P2 — Medium)**
   - **Evidence:** `RemoteWorkerEnv` (`remote_worker_adapter.py:42`) uses a 5s timeout with no retries and no `.close()` lifecycle cleanup.
5. **Observability Gaps:**
   - No structured logging configuration in `main.py`; several modules use bare `print()` (`main.py:38`, `postgres.py:90`).
   - `/health` (`main.py:75`) always returns `"status": "online"` even if Postgres, Neo4j, Redis, and all 4 Docker workers are down.
