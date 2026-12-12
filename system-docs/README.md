# BastionX (`localhost-sec`) — System Documentation Index

This directory is the canonical documentation hub for **BastionX** (`localhost-sec`), organized by architectural domain, subsystem, and lifecycle stage.

> **Reality-First Principle:** Every technical document in this tree uses standardized status labels (`IMPLEMENTED`, `PARTIALLY IMPLEMENTED`, `PLANNED`, `NOT IMPLEMENTED`, `DEPRECATED`, `NEEDS VERIFICATION`) verified against actual source code. Original design specifications are preserved separately from current implementation docs.

---

## Quick Navigation for Developers

- **New to the project?** Start at [00-overview/PROJECT_OVERVIEW.md](00-overview/PROJECT_OVERVIEW.md) and [01-architecture/CURRENT_ARCHITECTURE.md](01-architecture/CURRENT_ARCHITECTURE.md).
- **Looking for Architecture Diagrams?** See [01-architecture/diagrams/README.md](01-architecture/diagrams/README.md).
- **Looking for API Contracts?** See [07-backend/API_REFERENCE.md](07-backend/API_REFERENCE.md).
- **Looking for Database & Storage?** See [09-data-and-storage/README.md](09-data-and-storage/README.md).
- **Looking for Security & Threat Boundaries?** See [10-security/README.md](10-security/README.md).
- **Looking for Testing, CI & Local Setup?** See [11-testing-and-quality/README.md](11-testing-and-quality/README.md) and [12-deployment-and-operations/README.md](12-deployment-and-operations/README.md).
- **Looking for Audit & Sprint Reports?** See [14-audits-and-reports/README.md](14-audits-and-reports/README.md).

---

## Documentation Directory Map

| Directory | Contents |
|---|---|
| [00-overview/](00-overview/PROJECT_OVERVIEW.md) | Project overview, current vs. target scope, and glossary |
| [01-architecture/](01-architecture/README.md) | Canonical `CURRENT_ARCHITECTURE.md`, ADRs, and 13 Mermaid `.mmd` diagrams |
| [02-requirements/](02-requirements/REQUIREMENTS_TRACEABILITY.md) | Requirements traceability matrix mapping specs to code & tests |
| [03-domain-a-network-defense/](03-domain-a-network-defense/README.md) | Gymnasium simulation, 4-way parallel runner, PPO RL, and DDPS |
| [04-domain-b-cyber-range/](04-domain-b-cyber-range/README.md) | Docker Compose cyber-range, worker HTTP servers, and isolation |
| [05-domain-c-ai/](05-domain-c-ai/README.md) | Gemma 4 AI reasoning service (current rule synthesizer vs. planned LLM) |
| [06-aegis-defense/](06-aegis-defense/README.md) | AEGIS MITRE STIX importer & planned detection/correlation plugins |
| [07-backend/](07-backend/README.md) | FastAPI orchestrator, REST API reference, WebSockets, background workers |
| [08-frontend/](08-frontend/README.md) | React 18 + Vite dashboard, state/WS integration, UI feature status |
| [09-data-and-storage/](09-data-and-storage/README.md) | PostgreSQL 20-model schema, Neo4j ephemeral graph, Redis Pub/Sub |
| [10-security/](10-security/README.md) | Trust boundaries, auth/RBAC status, CORS, secrets, and known risks |
| [11-testing-and-quality/](11-testing-and-quality/README.md) | Pytest, Vitest, Ruff, Mypy, ESLint, and coverage gates |
| [12-deployment-and-operations/](12-deployment-and-operations/README.md) | Local `.venv`, Docker Compose, env vars, and GitHub Actions CI |
| [13-project-management/](13-project-management/README.md) | Feature status, known limitations, and Sprint 02+ roadmap |
| [14-audits-and-reports/](14-audits-and-reports/README.md) | Repository audit reports and Sprint 01 completion report |

---

## Preserved Original Specifications

These foundational design documents are preserved unmodified as **architectural specifications** (not proof of current implementation):

1. [Formal Architecture & Technical Specification v1.0 (`context.md`)](context.md)
2. [MITRE ATT&CK Integration Guide (`MITRE.md`)](MITRE.md)
3. [Master Database Architecture (`DATABASE_ARCHITECTURE.md`)](DATABASE_ARCHITECTURE.md)
4. [AEGIS Modular Defense Specification (`aegis_modular_defense.md`)](aegis_modular_defense.md)
5. [Frontend Integration Contract (`FRONTEND_INTEGRATION.md`)](FRONTEND_INTEGRATION.md)
