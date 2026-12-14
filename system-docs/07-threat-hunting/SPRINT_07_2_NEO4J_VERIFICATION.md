# Sprint 07.2 — Neo4j Production Verification

**Date:** 2026-12-14
**Target Service:** `localhost-neo4j` (`neo4j:5-community`, `bolt://localhost:7688`)

## Verification Evidence

Verified in `test_sprint_07_1_live_neo4j_persistence_degradation_recovery_and_postgres_reload`:
1. Live Bolt connectivity (`verify_connectivity()`) succeeds against `bolt://localhost:7688`.
2. `AttackGraphService._persist_to_neo4j()` persists `AttackNode`s and parameterized `ORIGINATED_FROM`, `TARGETS`, `MAPS_TO`, and `ENRICHED_BY` relationships via idempotent Cypher `MERGE`.
3. Repeated `build_graph()` calls do not duplicate nodes or relationships (`g1.detail == g2.detail`).
4. Cross-scope isolation verified (`scope_b` query returns 0 nodes).
5. Unreachable Neo4j (`bolt://localhost:7699`) triggers explicit `neo4j_backed=False, degraded=True` PostgreSQL fallback; restoring `NEO4J_URI` restores `neo4j_backed=True, degraded=False`.
6. `cleanup_scope()` deletes only scoped test nodes without affecting unrelated data.
