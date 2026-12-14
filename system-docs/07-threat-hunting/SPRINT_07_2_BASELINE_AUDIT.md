# Sprint 07.2 — Baseline Audit (`v0.7.1` Patch Preparation)

**Date:** 2026-12-14
**Branch:** `main` (`cea7de00985aad147c5f8263253452fa53966eab`)
**Remote `origin/main`:** `4490bfbe9b972e0a70cd054307d72b53bce39cc5` (`tag: v0.7.0`)

## 1. Commits Reviewed Ahead of `origin/main`

1. `fefe8d5` — `fix(graph): persist attack graph nodes and edges to live Neo4j 5 via idempotent Cypher MERGE` (`backend/app/threat_hunting/attack_graph.py`)
2. `ebf5696` — `test(assurance): add Sprint 07.1 Neo4j, PostgreSQL restart recovery, and live AI investigation E2E tests` (`test_sprint_07_1_assurance_e2e.py`, `test_sprint_07_1_live_ai_e2e.py`)
3. `cea7de0` — `docs(sprint-07.1): add post-release integrity, CI, Neo4j, deployment, security, and test reports`

## 2. Protected Local Files Preserved

- `docker-compose.yml` (local Neo4j port mapping `7475->7474`, `7688->7687`)
- `.env` (local credentials, excluded from Git)
- `models/checkpoints/{m1_ppo_policy.pt,s2_ppo_policy.pt,s2_1_ppo_policy.pt}`
- `frontend/test-results/` and `frontend/dist/`
