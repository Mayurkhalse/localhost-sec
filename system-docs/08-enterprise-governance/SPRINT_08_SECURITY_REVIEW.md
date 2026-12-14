# Sprint 08 — Security Review

- **Cross-Tenant Boundary:** Verified in `test_sprint_08_enterprise_workflows_a_through_f` across organizations, hunts, investigations, collaboration updates, org member listings, audit logs, and retention jobs.
- **Fail-Closed Org Switching:** Invalid or non-member `X-Organization-ID` headers return HTTP `403`.
- **RBAC Enforcement:** `VIEWER` denied (`403`) on audit view, rule toggling, and hunt creation; `ANALYST` denied (`403`) on org creation, retention management, and defense approval; `SECURITY_OPERATOR` approval transitions execution cleanly through DDPS Ω1–Ω5.
- **Static Tooling Note:** Ruff (`format`, `check`), Mypy, and Playwright E2E passed; `bandit` CLI is not installed in `.venv`.
