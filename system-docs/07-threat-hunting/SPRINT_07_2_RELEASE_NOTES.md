# BastionX v0.7.1 — Patch Release Notes (Draft Pending Authorization)

**Target Commit:** Local `main` ahead of `v0.7.0` (`4490bfb`)
**Immutable Baseline Tag:** `v0.7.0` (unchanged)

## What's Fixed in `v0.7.1`
- **Live Neo4j 5 Attack Graph Persistence:** `AttackGraphService` now persists `AttackNode`s and evidence-backed relationships (`ORIGINATED_FROM`, `TARGETS`, `MAPS_TO`, `ENRICHED_BY`) into Neo4j 5 using idempotent Cypher `MERGE` queries with `evidence_ref` and `confidence` provenance, plus scoped `cleanup_scope()` support.
- **Resilient Degraded Fallback & Recovery:** Preserves explicit `neo4j_backed=False, degraded=True` PostgreSQL evidence-graph fallback when Neo4j is unreachable and automatically recovers to live Neo4j mode upon restoration.
- **Post-Release Assurance Coverage:** Adds `test_sprint_07_1_assurance_e2e.py` (live Neo4j persistence, idempotency, cross-scope isolation, fallback/recovery, and 9-table PostgreSQL restart reload) and `test_sprint_07_1_live_ai_e2e.py` (live `gemma-4-26b-a4b-it` investigation enrichment).

## Known Limitations
- `DetectionEngine._rule_audit_log` remains an in-memory `deque(maxlen=200)` (single-process, non-durable across restarts).
- `bandit` CLI is not installed in the local `.venv`.
