# Sprint 07.1 — Release Integrity Verification (`v0.7.0`)

**Date:** 2026-12-14
**Repository:** `https://github.com/Mayurkhalse/localhost-sec`

## 1. Git & GitHub Release Metadata

| Item | Observed Value |
|---|---|
| Release Version | `v0.7.0` |
| Annotated Tag SHA | `a8fb857bc0b515b6dc603ebaac0a2226dfba1e81` |
| Release Commit SHA (`v0.7.0^{commit}`) | `4490bfbe9b972e0a70cd054307d72b53bce39cc5` |
| Remote `origin/main` SHA | `4490bfbe9b972e0a70cd054307d72b53bce39cc5` |
| GitHub Release URL | https://github.com/Mayurkhalse/localhost-sec/releases/tag/v0.7.0 |
| Publication Timestamp | `2026-12-13T19:42:13Z` |

## 2. Integrity Checks & Discrepancies

- **Tag & Branch Alignment:** Local `HEAD`, `origin/main`, and `v0.7.0^{commit}` all pointed identically to `4490bfbe9b972e0a70cd054307d72b53bce39cc5` at release verification.
- **Protected Files:** `.env`, `docker-compose.yml` local Neo4j port overrides, `models/checkpoints/*.pt`, `frontend/test-results/`, and `frontend/dist/` were excluded from the release commit.
- **Discrepancy Discovered & Remediated in Sprint 07.1:** `AttackGraphService` (`backend/app/threat_hunting/attack_graph.py`) previously checked Neo4j driver reachability without executing synchronous Cypher `MERGE` / `MATCH` persistence. Remediated in Sprint 07.1 with idempotent Cypher node/edge persistence and scoped cleanup (`cleanup_scope()`), keeping `v0.7.0` tag untouched.
