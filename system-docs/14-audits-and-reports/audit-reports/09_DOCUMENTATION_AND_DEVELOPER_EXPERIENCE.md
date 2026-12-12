# 09 — Documentation and Developer Experience Audit

---

## 1. Documentation Inventory & Accuracy Assessment

| Document | Location | Accuracy vs. Codebase | Key Discrepancies |
|---|---|---|---|
| **Root README** | `README.md` | **Misleading / Outdated** | 1. Claims `Tests-25/25 Passing` static badge (no CI exists).<br>2. Claims Domain B hosts "real containerized microservices" (`worker-a..d` only run `NetworkDefenseEnv` math).<br>3. Claims Domain C uses "Gemma 4 ... via dedicated 4-key Gemini API rotation" (`gemma/service.py` makes zero API calls).<br>4. Repository tree lists `environments/base_env.py` (actual: `network_defense_env.py`) and `scenarios/generator.py` (actual: `incident_engine.py`).<br>5. Observation space table in Section 4 (`Edge Ingress Load`, `Edge Drop Rate`, ..., `Effective Availability`) and Action space (`Edge IP Blacklisting`, `MFA Challenge Level`, `DB Query Timeout`, ...) **do not match** `schemas/models.py` (`TelemetryRecord` & `DefensiveActionProposal`).<br>6. API table lists `POST /api/v1/policy/actions` (actual: `GET /api/v1/policy/actions`) and `POST /api/simulations/run` (actual: `POST /api/simulations/start`). |
| **System Docs** | `system-docs/context.md`, `DATABASE_ARCHITECTURE.md`, `MITRE.md`, `aegis_modular_defense.md`, `FRONTEND_INTEGRATION.md`, `README.md` | **Aspirational Spec** | Describes the full intended AEGIS/BASTION X architecture (Auth/RBAC, 18-table logging, live Gemma 4, eBPF/Docker traffic). Much of this spec is unimplemented in code. |
| **Duplicate Doc** | `documentation/FRONTEND_INTEGRATION.md` | **Redundant** | Exact byte-for-byte duplicate of `system-docs/FRONTEND_INTEGRATION.md`. |
| **Env Template** | `.env.example` | **Accurate** | Matches env vars read by `postgres.py`, `neo4j_ephemeral.py`, `redis_broker.py`, and `gemma/service.py`. |

---

## 2. Developer Experience & Onboarding Assessment

### Strengths
- **Single-Port Zero-Node Serving:** `python -m backend.app.main` serves both the FastAPI API and the pre-built React SPA (`frontend/dist/`) on port `8000`, making local startup simple when dependencies are installed.
- **Graceful Local Fallbacks:** When Postgres, Neo4j, or Redis are not running, the backend starts up anyway using in-memory SQLite, in-memory graph dicts, and an in-memory event buffer (though silent fallbacks can confuse debugging).

### Friction Points for a New Developer
1. **Conflicting Naming & Schemas:** A developer reading `README.md`, `routes_policy.py`, `schemas/models.py`, and `seed.py` encounters **three different sets of 8 action names**, **two different 14-dim observation definitions**, **two different environment ID schemes** (`ENV-A` vs `env_a_baseline`), and **two different node ID schemes** (`auth_svc` vs `auth_service`).
2. **No Lockfile / Pinning:** `backend/requirements.txt` uses `>=` for all 14 packages, risking breaking changes on fresh installs.
3. **No `.env` Auto-Creation or Validation:** Missing `.env` silently falls back to hardcoded defaults (`postgrespassword`, `neo4jpassword`) and `None` Gemma keys without clear startup diagnostics.
4. **Hardcoded UI Masks Backend Behavior:** Because `App.tsx`, `routes_metrics.py`, `SimulationsView.tsx`, and `CyberRangeView.tsx` display hardcoded/static numbers, a developer testing changes may see the same numbers (`39.8%`, `98.2%`, `Running`) regardless of what the backend actually did.
5. **Dual Frontend Serving Paths:** `main.py` (`:8000`), `frontend/server.js` (`:3000`), and `vite dev` (`:3000`) all exist, with `frontend/dist/` committed to Git (meaning source edits in `frontend/src/` won't appear on `:8000` unless `npm run build` is re-run).
