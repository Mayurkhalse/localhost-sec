# BastionX — Sprint 07 Release Report (`v0.7.0`)

**Date:** 2026-12-14
**Version:** `v0.7.0`
**Verdict:** `READY` (GitHub Release publication pending user push/CLI authorization; annotated tag `v0.7.0` and release notes prepared)

## 1. Release Summary
Sprint 07 transforms BastionX into an integrated threat hunting, attack graph, behavioral anomaly detection, cross-domain investigation, and adaptive defense platform while preserving all Domain A, B, C, AEGIS, DDPS, and Human Approval boundaries.

## 2. Database Migration & Upgrade Instructions
1. Pull `main` and install dependencies (`pip install -r backend/requirements.txt`, `cd frontend && npm ci && npm run build`).
2. Run `init_db()` (or start the FastAPI app): `Base.metadata.create_all()` creates Domain 6 tables (`hunt_records`, `hunt_results`, `behavioral_baselines`, `anomaly_records`, `attack_graph_metadata`, `investigation_records`, `investigation_evidence`, `investigation_audit_records`, `adaptive_defense_recommendations`) and `run_migrations()` applies `005_sprint_07_threat_hunting_tables` idempotently.
3. **Rollback:** Downgrade application code to previous commit `15a913f`; Domain 6 tables are additive and do not alter existing Sprint 01–06 tables.

## 3. Known Limitations & GitHub Release Status
- Live Neo4j graph persistence falls back explicitly to PostgreSQL-backed evidence graphs (`degraded=True`) when Neo4j is offline.
- `gh` CLI is not installed locally and automatic pushes are prohibited; therefore, `git push` and GitHub Release publication (`v0.7.0`) remain pending user authorization.
