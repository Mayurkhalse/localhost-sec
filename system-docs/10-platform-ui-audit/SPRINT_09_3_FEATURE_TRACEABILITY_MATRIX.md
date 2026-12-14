# Sprint 09.3 — 34-Feature Traceability Matrix

| # | Feature Name | UI Location | Backend API | DB / Infra | Required Role | Actual Result & Evidence | Final Status |
|---|---|---|---|---|---|---|---|
| 1 | Readiness health indicator | Header (`Overview`) | `GET /api/v1/health/ready` | PostgreSQL, Redis | Public | `200`, `DB: ok` rendered | PASS |
| 2 | Platform overview stats | `Overview` | `GET /api/v1/platform/overview` | PostgreSQL | Authenticated | `0` unauth `401`s; `200` with live counts | PASS |
| 3 | Run / Stop simulation | `Overview` header | `POST /api/v1/training/start|stop`, WS | Redis, Workers | Public / Operator | Started & completed live run | PASS |
| 4 | Parallel Instance Cards (Env A–D) | `Overview` | `/api/v1/experiments/exp-live/report` | PostgreSQL, WS | Public | `"—"` pre-run; `45.7%`/`0.38` post-run | PASS |
| 5 | Instance Detail Modal | `Overview` -> Card click | `/api/v1/training/exp-live/status` | Backend / WS | Public | Protocol modal opened & closed cleanly | PASS |
| 6 | Live 8-node Network Topology | `Simulations` | WS / simulation state | Redis | Public | 8 nodes with CPU/latency states | PASS |
| 7 | Persisted Simulation Runs table | `Simulations` | `GET /api/simulations` | PostgreSQL | Public | `200` with persisted run rows | PASS |
| 8 | Sync Simulation to AEGIS | `Simulations` | `POST /api/v1/platform/simulations/{id}/sync-aegis` | PostgreSQL | Public / Operator | `200` sync clicked & verified | PASS |
| 9 | Black Sky Benchmark Table & Charts | `Benchmarks` / `Overview` | `/api/v1/experiments/exp-live/report` | PostgreSQL | Public | `no-benchmark-results` pre-run; `COMPLETED` post-run | PASS |
| 10 | 8-head Defense Action controls | `Policy stack` | `policy_stack.py` | Backend | Public | All 8 heads (`Edge Rate Limit`..`SecOps Workload Priority`) | PASS |
| 11 | Invariants `Ω1–Ω5` panel | `Policy stack` | `policy_stack.py` | Backend | Public | `Ω1 & Ω2`..`Ω5` rendered & enforced | PASS |
| 12 | Detections & Incidents feed | `Policy stack` / `Investigations` | `GET /api/v1/aegis/detections`, `/incidents` | PostgreSQL | `incidents:view` | `200` with live detections/incidents | PASS |
| 13 | Human Approval Queue | `Policy stack` | `GET /api/v1/approvals/pending` | PostgreSQL | `approval:decide` | `200` admin/op; approve hidden for analyst/viewer | PASS |
| 14 | Sign In / Sign Out auth gate | `Cyber-range` | `POST /api/v1/auth/login`, `GET /api/v1/auth/me` | PostgreSQL | Public | `200` login across all 4 RBAC roles | PASS |
| 15 | Create / Stop / Delete Cyber-Range | `Cyber-range` | `POST /create`, `POST /stop`, `DELETE /{id}` | Docker, PostgreSQL | `cyber_range:create` | `s93-range-cgxg` created, stopped, deleted | PASS |
| 16 | Scenario selector (`black_sky`, `held_out_evaluation`) | `Cyber-range` | `POST /api/v1/cyber-range/create` | Docker | `cyber_range:create` | Both templates selectable | PASS |
| 17 | AI Provider Health banner | `AI reasoning` | `GET /api/v1/ai/provider/health` | Gemini API | `telemetry:view` | `200`, `ONLINE (gemini/gemma-4-26b-a4b-it)` | PASS |
| 18 | Incident-based AI Analysis & History | `AI reasoning` | `GET /api/v1/ai/incidents/{id}/analysis` | PostgreSQL | `incidents:view` | `200` persisted history loaded | PASS |
| 19 | Request AI Reasoning button | `AI reasoning` | `POST /api/v1/ai/reason` | PostgreSQL, Gemma 4 | `defense:propose` | `200` `AI_INFERENCE` (`84.6s`), `95s` timeout UX; incident-only | PARTIAL |
| 20 | Create & Execute IOC/MITRE Hunt | `Investigations` | `POST /api/v1/hunting/hunts`, `/{id}/execute` | PostgreSQL | `threat_hunting:run` | `Hunt ... · IOC · matches` verified | PASS |
| 21 | Build Attack Graph (Neo4j + PG fallback) | `Investigations` | `POST /api/v1/attack-graph/build` | Neo4j 5 / PG | `incidents:view` | `NEO4J LIVE` verified in UI | PASS |
| 22 | Behavioral Anomalies feed | `Investigations` | `GET /api/v1/aegis/anomalies` | PostgreSQL | `incidents:view` | `Behavioral Anomalies` feed rendered | PASS |
| 23 | Run Investigation & list | `Investigations` | `GET/POST /api/v1/investigations` | PostgreSQL | `investigations:create` | `Run Investigation` created & persisted | PASS |
| 24 | Adaptive Defense Recommendations | `Investigations` | `GET /api/v1/aegis/adaptive-defense/recommendations` | PostgreSQL | `defense:recommend` | `Adaptive Defense Recommendations` rendered | PASS |
| 25 | MITRE coverage & Intel enrichment | `Investigations` | `GET /api/v1/intelligence/mitre-coverage` | PostgreSQL, Redis | `incidents:view` | `200` coverage & IOC enrichment | PASS |
| 26 | Organizations overview | `Investigations` / Sidebar | `GET /api/v1/enterprise/orgs` | PostgreSQL | `organization:view` | `200` scoped org list | PASS |
| 27 | Audit Explorer & RBAC enforcement | `Investigations` | `GET /api/v1/enterprise/audit` | PostgreSQL | `audit:view` | `200` (`ADMIN`/`ANALYST`), `403` (`VIEWER`) | PASS |
| 28 | Retention Policies & Dry Run | `Investigations` | `GET /api/v1/enterprise/retention/policies` | PostgreSQL | `audit:view` / `retention:manage` | `200` (`ADMIN`), `403` (`VIEWER`), concurrency tested | PASS |
| 29 | Executions & Audit platform feeds | `Investigations` / `Overview` | `GET /api/v1/platform/executions`, `/audit` | PostgreSQL | `incidents:view` | `200` live platform counts | PASS |
| 30 | Interactive Terminal console | `Terminal / CLI` | Local parser + `/api/v1/training/*` | Backend | Public | `status` printed `Orchestrator` state | PASS |
| 31 | Documentation link (`/docs`) | Sidebar footer | `GET /docs` | FastAPI | Public | `200` Swagger UI verified | PASS |
| 32 | Workspace selector | Sidebar top | `GET /orgs`, `POST /orgs/switch` | PostgreSQL | `organization:view` | Org switching + tenant reset (`workspace-management.spec.ts`) | PASS |
| 33 | Workspace settings button | Sidebar footer | `GET /members`, `POST /orgs`, `POST /members` | PostgreSQL | Authenticated / `ADMIN` | `WorkspaceSettingsModal` role-aware & `Esc` close | PASS |
| 34 | Pre-simulation state (`NOT_STARTED`) | `Overview` | `GET /api/v1/experiments/exp-live/report` | PostgreSQL | Public | `200` `NOT_STARTED`, `"—"` placeholders | PASS |
