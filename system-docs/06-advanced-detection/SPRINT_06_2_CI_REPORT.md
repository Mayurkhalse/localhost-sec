# Sprint 06.2 — CI & Rule Governance Decision Report

**Date:** 2026-12-14

## 1. Remote CI Verification Status

- `.github/workflows/ci.yml` includes Sprint 06 modules (`backend/app/aegis/risk_scoring.py`, `backend/app/intelligence/{provider,cache,service}.py`, `backend/app/api/routes_intelligence.py`) in Ruff lint, Ruff format check, and Mypy.
- Non-live backend tests run without external credentials (`-m "not live_provider"`).
- Live-provider tests are secret-gated (`pytest.skip("BLOCKED: live provider credentials not configured")` when API credentials are absent) and never print credentials.
- **Remote Execution Status:** `gh` CLI is not installed/authenticated locally, and repository commits were not pushed automatically per safety rules. Therefore, **remote GitHub Actions CI remains unverified** until pushed to `main`; all local CI-equivalent checks passed.

## 2. Rule Audit Persistence Decision

- **Decision:** Keep `DetectionEngine._rule_audit_log` as an in-memory `deque(maxlen=200)` for Sprint 06.x.
- **Rationale:** Existing architecture (`SPRINT_06_ARCHITECTURE.md`) and `DATABASE_ARCHITECTURE.md` do not specify a PostgreSQL table for runtime rule-toggle state, and introducing a new schema table/migration is unnecessary for the current single-API-process deployment.
- **Operational Impact & Condition:** Toggle state and audit history reset on process restart and retain at most 200 entries in memory. Durable PostgreSQL persistence is recommended before multi-replica production deployment if compliance requires cross-restart rule audit retention.
