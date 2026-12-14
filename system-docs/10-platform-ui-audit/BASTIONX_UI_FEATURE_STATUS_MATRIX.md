# BastionX — UI Feature Status Matrix

| Domain | Feature | UI Route / Tab | Backend Integration | Status | Evidence |
|---|---|---|---|---|---|
| Platform | Readiness health indicator | Header (`Overview`) | `GET /api/v1/health/ready` | PASS | HTTP `200` observed |
| Platform | Platform overview stats | `Overview` | `GET /api/v1/platform/overview` | PASS | Gated on auth; `0` unauth `401`s, `200` when signed in |
| Domain A | Run / Stop simulation | `Overview` header | `POST /api/v1/training/start`, WS | PASS | `200` observed, simulation started & stopped |
| Domain A | Parallel Instance Cards (Env A–D) | `Overview` | `/api/v1/experiments/exp-live/report` | PASS | Shows `"—"` / `NOT_STARTED` pre-run; live `45.7%` / `0.38` post-run |
| Domain A | Instance Detail Modal | `Overview` -> Card click | `/api/v1/training/exp-live/status` | PASS | Modal opened & closed cleanly |
| Domain A | Live 8-node Network Topology | `Simulations` | Telemetry state / WS | PASS | 8 nodes rendered with CPU/latency states |
| Domain A | Persisted Simulation Runs table | `Simulations` | `GET /api/simulations` | PASS | HTTP `200` observed |
| Domain A | Sync Simulation to AEGIS | `Simulations` -> `Sync to AEGIS` | `POST /api/v1/platform/simulations/{id}/sync-aegis` | PASS | HTTP `200` observed |
| Domain A | Black Sky Benchmark Table & Charts | `Benchmarks` | `/api/v1/experiments/exp-live/report` | PASS | Explicit `no-benchmark-results` pre-run; live `COMPLETED` data post-run |
| DDPS | 8-head Defense Action controls | `Policy stack` | DDPS policy stack | PASS | All 8 heads & Levels `0–2` rendered |
| DDPS | Invariants `Ω1–Ω5` panel | `Policy stack` | `policy_stack.py` | PASS | Invariants displayed & enforced |
| AEGIS | Detections & Incidents feed | `Policy stack` / `Investigations` | `GET /api/v1/aegis/detections`, `/incidents` | PASS | HTTP `200` observed |
| Defense | Human Approval Queue | `Policy stack` | `GET /api/v1/approvals/pending` | PASS | `200` for admin/operator; approve hidden for analyst/viewer |
| Domain B | Sign In / Sign Out auth gate | `Cyber-range` | `POST /api/v1/auth/login`, `GET /api/v1/auth/me` | PASS | Verified across `ADMIN`, `ANALYST`, `VIEWER` |
| Domain B | Create / Stop / Delete Cyber-Range | `Cyber-range` | `POST /create`, `POST /stop`, `DELETE /{id}` | PASS | `ui-audit-range` created (`200`), stopped (`200`), deleted (`200`) |
| Domain B | Scenario selector (`black_sky`, `held_out_evaluation`) | `Cyber-range` | `POST /api/v1/cyber-range/create` | PASS | Both scenarios selectable & accepted |
| Domain C | AI Provider Health banner | `AI reasoning` | `GET /api/v1/ai/provider/health` | PASS | HTTP `200` observed |
| Domain C | Incident-based AI Analysis & History | `AI reasoning` | `GET /api/v1/ai/incidents/{id}/analysis` | PASS | HTTP `200` observed |
| Domain C | Request AI Reasoning button | `AI reasoning` | `POST /api/v1/ai/reason` | PARTIAL | `200` `AI_INFERENCE` (`56.83s`) + `95s` timeout/loading UX; no freeform prompt input (incident-only by design) |
| Hunting | Create & Execute IOC/MITRE Hunt | `Investigations` | `POST /api/v1/hunting/hunts`, `/{id}/execute` | PASS | `6 matches (15 ms)` returned (`200`) |
| Attack Graph | Build Attack Graph (Neo4j + PG fallback) | `Investigations` | `POST /api/v1/attack-graph/build` | PASS | `NEO4J LIVE`: `46 nodes · 75 edges · 25 paths` (`200`) |
| Behavioral | Behavioral Anomalies feed | `Investigations` | `GET /api/v1/aegis/anomalies` | PASS | `21` anomalies rendered (`z=172.6923` etc., `200`) |
| Investigations | Run Investigation & list | `Investigations` | `GET/POST /api/v1/investigations` | PASS | `34` investigations rendered (`200`) |
| Adaptive | Adaptive Defense Recommendations | `Investigations` | `GET /api/v1/aegis/adaptive-defense/recommendations` | PASS | `31` recommendations rendered (`200`) |
| Intelligence | MITRE coverage & Intel enrichment | `Investigations` | `GET /api/v1/intelligence/mitre-coverage` | PASS | HTTP `200` observed |
| Enterprise | Organizations overview | `Investigations` | `GET /api/v1/enterprise/orgs` | PASS | HTTP `200` (`audit_admin`) |
| Enterprise | Audit Explorer & RBAC enforcement | `Investigations` | `GET /api/v1/enterprise/audit` | PASS | `200` (`audit_admin`), `403` (`audit_viewer`) |
| Enterprise | Retention Policies & Dry Run | `Investigations` | `GET /api/v1/enterprise/retention/policies` | PASS | `200` (`audit_admin`), `403` (`audit_viewer`) |
| Platform | Executions & Audit platform feeds | `Investigations` / `Overview` | `GET /api/v1/platform/executions`, `/audit` | PASS | HTTP `200` observed |
| CLI | Interactive Terminal console | `Terminal / CLI` | Local parser + `/api/v1/training/*` | PASS | `help`, `status`, `instances`, etc. functional |
| Navigation | Documentation link (`/docs`) | Sidebar footer | FastAPI Swagger `/docs` | PASS | Valid `/docs` href verified |
| Navigation | Workspace selector (`localhost`) | Sidebar top | `GET /orgs`, `POST /orgs/switch` | PASS | Sprint 09.1 functional org switcher + RBAC/tenant reset |
| Navigation | Workspace settings button | Sidebar footer | `GET /members`, `POST /orgs`, `POST /members` | PASS | Sprint 09.1 `WorkspaceSettingsModal` |
| Overview | Pre-simulation state (`NOT_STARTED`) | `Overview` | `GET /api/v1/experiments/exp-live/report` | PASS | Sprint 09.2 `NOT_STARTED` (`200`), `"—"` placeholders, `0` fabricated numbers |
