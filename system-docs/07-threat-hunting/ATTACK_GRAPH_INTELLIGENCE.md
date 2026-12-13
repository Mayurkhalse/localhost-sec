# Attack Graph Intelligence

Implemented in [attack_graph.py](../../backend/app/threat_hunting/attack_graph.py).
- **Models:** `AttackGraphNode`, `AttackGraphEdge`, `AttackPath`, `AttackGraphQuery`, `AttackGraphExplanation`.
- **Provenance & Bounds:** Every edge carries `evidence_ref` (`incident:<id>` or `intel:<indicator>`); `max_depth <= 5`, `MAX_GRAPH_NODES = 100`, scoped by `scope_id`.
- **Degraded Mode:** When Neo4j 5 is unavailable, `build_graph()` returns `neo4j_backed=False, degraded=True` with persisted PostgreSQL evidence paths and never fabricates relationships.
