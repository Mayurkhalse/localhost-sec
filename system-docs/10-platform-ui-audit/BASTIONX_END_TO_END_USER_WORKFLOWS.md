# BastionX — End-to-End User Workflows

## 1. Simulation -> AEGIS -> AI -> DDPS -> Approval -> Execution
1. Operator opens `Overview` and clicks **Run simulation** (`POST /api/v1/training/start`).
2. Operator opens `Simulations`, reviews persisted runs, and clicks **Sync to AEGIS** (`POST /api/v1/platform/simulations/{id}/sync-aegis`).
3. Operator opens `AI reasoning`, selects the synced AEGIS incident, and clicks **Request AI Reasoning** (`POST /api/v1/ai/incidents/{id}/reason`) to generate evidence-grounded analysis and recommended actions.
4. Recommended actions pass through **DDPS `Ω1–Ω5`** and enter `Policy stack` -> **Human Approval Queue**.
5. A `SECURITY_OPERATOR` or `ADMIN` clicks **Approve Action**, triggering trusted execution and audit persistence.

## 2. Cyber-Range -> Telemetry -> AEGIS -> Investigation
1. Operator signs in on `Cyber-range`, enters a range name, selects `black_sky` or `held_out_evaluation`, and clicks **Create Cyber-Range**.
2. Isolated Docker containers emit telemetry into Redis/backend pipelines, generating AEGIS detections and incidents.
3. Analyst opens `Investigations`, clicks **Run Investigation**, and correlates range incidents with detections and anomalies.
4. Operator stops and deletes the disposable cyber-range when finished.

## 3. Threat Intelligence -> Correlation -> Attack Graph
1. Analyst opens `Investigations` and runs an **IOC Hunt** (`198.51.100.42`).
2. Threat Intelligence enriches the IOC via local dataset / external provider / tenant-scoped Redis cache.
3. Clicking **Build Attack Graph** persists scoped `AttackNode` paths in Neo4j 5 (or PostgreSQL fallback if Neo4j is offline).

## 4. Behavioral Anomaly -> Investigation -> Adaptive Defense
1. AEGIS records statistical `z-score` deviations in **Behavioral Anomalies** (`app_api.rps`).
2. Analyst creates an investigation linking anomalies and incidents, then proposes a DDPS-gated **Adaptive Defense Recommendation**.

## 5. Enterprise Organization -> RBAC -> Audit -> Retention
1. `ADMIN` manages organizations and memberships (`ACTIVE`, `SUSPENDED`, `REMOVED`) and enforces role permissions (`ADMIN`, `SECURITY_OPERATOR`, `ANALYST`, `VIEWER`).
2. `ANALYST+` inspects redacted audit trails in **Enterprise Audit Explorer** (`VIEWER` receives `403`).
3. `ADMIN` configures retention policies with **Legal Hold** and tests **Dry Run** safely before bounded execution.
