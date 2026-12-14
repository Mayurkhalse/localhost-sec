# Sprint 07.1 — Post-Release Assurance & Production Readiness Report

**Date:** 2026-12-14
**Published Release Verified:** `v0.7.0` (`4490bfbe9b972e0a70cd054307d72b53bce39cc5`)
**Verdict:** `READY`

## 1. Executive Summary
BastionX `v0.7.0` release integrity, remote GitHub Actions CI (`49154492441`), live PostgreSQL 16 persistence and restart recovery, live Redis Pub/Sub and threat-intel caching, live Neo4j 5 persistence and PostgreSQL degraded fallback/recovery, Domain C live `AI_INFERENCE` investigation enrichment, RBAC/cross-range isolation, and full backend/frontend regression are **verified**.

## 2. Corrective Remediation Applied in Sprint 07.1
- Upgraded `AttackGraphService` ([attack_graph.py](../../backend/app/threat_hunting/attack_graph.py)) to execute idempotent Cypher `MERGE` node/relationship persistence and scoped `cleanup_scope()` against live Neo4j 5 (`bolt://localhost:7688`) while preserving explicit `degraded=True` PostgreSQL fallback when Neo4j is offline.
- The published `v0.7.0` tag remains untouched (`4490bfb`); Sprint 07.1 improvements are committed cleanly on `main` ahead of `v0.7.0` (a `v0.7.1` patch release can be tagged/pushed whenever desired).

## 3. References
- [SPRINT_07_1_RELEASE_INTEGRITY.md](SPRINT_07_1_RELEASE_INTEGRITY.md)
- [SPRINT_07_1_CI_VERIFICATION.md](SPRINT_07_1_CI_VERIFICATION.md)
- [SPRINT_07_1_NEO4J_VERIFICATION.md](SPRINT_07_1_NEO4J_VERIFICATION.md)
- [SPRINT_07_1_DEPLOYMENT_VERIFICATION.md](SPRINT_07_1_DEPLOYMENT_VERIFICATION.md)
- [SPRINT_07_1_SECURITY_AUDIT.md](SPRINT_07_1_SECURITY_AUDIT.md)
- [SPRINT_07_1_TEST_REPORT.md](SPRINT_07_1_TEST_REPORT.md)
