# Sprint 07.1 — Neo4j Production Connectivity & Graph Assurance

**Date:** 2026-12-14
**Neo4j Container:** `localhost-neo4j` (`neo4j:5-community`, `0.0.0.0:7688->7687/tcp`, `7475->7474/tcp`)
**Configured URI:** `bolt://localhost:7688`

## Verification Summary

Verified via live Bolt connectivity test and `backend/tests/e2e/test_sprint_07_1_assurance_e2e.py`:
1. **Live Connectivity:** `GraphDatabase.driver("bolt://localhost:7688").verify_connectivity()` succeeded.
2. **Idempotent Persistence:** `AttackGraphService._persist_to_neo4j()` executes `MERGE (a:AttackNode {node_id, scope_id})` and `MERGE (s)-[r:REL {edge_id, scope_id}]->(t)` with `evidence_ref` and `confidence` provenance. Re-running `build_graph()` preserves exact relationship count without duplicates.
3. **Cross-Range Isolation:** Queries and `AttackNode` records are strictly scoped by `scope_id`; querying an empty range returns 0 nodes.
4. **Degraded Fallback & Recovery:** Pointing `NEO4J_URI` to `bolt://localhost:7699` cleanly activates PostgreSQL fallback (`neo4j_backed=False, degraded=True`); restoring `NEO4J_URI` immediately restores `neo4j_backed=True, degraded=False`.
5. **Scoped Cleanup:** `cleanup_scope(scope_id)` deletes only test-owned `AttackNode` records without affecting unrelated graph data.
