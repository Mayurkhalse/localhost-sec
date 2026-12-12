# ADR-002: Hybrid PostgreSQL + Ephemeral Neo4j Storage

- **ADR Number:** ADR-002
- **Title:** Hybrid PostgreSQL Persistent Store and Run-Scoped Ephemeral Neo4j Graph
- **Date:** 2026-10-31
- **Status:** Accepted (Partially Realized in Code)

## Context
BastionX/AEGIS requires persistent relational storage for MITRE ATT&CK catalogs, simulation runs, and evaluation results, alongside graph reachability queries for blast radius calculation during active runs.

## Decision
Store persistent records in PostgreSQL 16 (`backend/db/models.py`) and hydrate run-scoped container topologies in Neo4j 5 (`backend/db/neo4j_ephemeral.py`), tearing down Neo4j nodes via `DETACH DELETE` when a run stops.

## Alternatives Considered
- **PostgreSQL-only:** Requires recursive CTEs for graph reachability.
- **Neo4j-only:** Poor fit for relational tabular audit/evaluation queries.

## Consequences
- **Positive:** Clean separation between persistent relational history and ephemeral graph state.
- **Negative / Trade-offs:** High operational footprint (2 DB engines); 13 of 20 Postgres ORM models are currently unused at runtime, and `seed.py` node IDs (`auth_svc`) mismatch `NetworkTopology` (`auth_service`).

## Security Implications
Silent fallback to in-memory SQLite / dict graphs masks DB outages; credentials default to template values in `.env.example`.

## Related Components
- `backend/db/models.py`, `backend/db/postgres.py`, `backend/db/neo4j_ephemeral.py`, `backend/db/seed.py`

## References
- [DATABASE_ARCHITECTURE.md](../../DATABASE_ARCHITECTURE.md)
