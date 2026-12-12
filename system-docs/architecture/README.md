# BastionX Architecture Diagrams (`system-docs/architecture/`)

Canonical editable Mermaid (`.mmd`) diagrams reflecting the **Sprint 02** implemented system.

## Diagram Inventory

| Diagram | File | Purpose |
|---|---|---|
| System Context | [system-context.mmd](system-context.mmd) | Users, React SPA, FastAPI orchestrator, Domains A/B/C, DBs, and planned Gemini API |
| Container Architecture | [container-architecture.mmd](container-architecture.mmd) | Runtime processes, API/Orchestrator/RL/DDPS/DB layers, and planned detection engine |
| Domain A Execution Flow | [domain-a-execution.mmd](domain-a-execution.mmd) | Attack → Obs → PPO → DDPS (Ω1–Ω5) → Enforcement → Rollback → Reward → Persistence → Events |
| DDPS Policy Enforcement | [ddps-enforcement.mmd](ddps-enforcement.mmd) | Proposed action → Ω1–Ω5 checks → Hysteresis → Enforcement → >80% Error Rollback → Audit |
| Database & Event Flow | [data-and-event-flow.mmd](data-and-event-flow.mmd) | PostgreSQL persistence (`RLAction`, `ActionApproval`, `SecurityViolation`, `EvaluationResult`) + Redis/WS |
| Deployment Architecture | [deployment.mmd](deployment.mmd) | Local `.venv`, `docker-compose.yml` services, and GitHub Actions CI |

**Canonical Architecture Document:** [../CURRENT_ARCHITECTURE.md](../CURRENT_ARCHITECTURE.md)

## Rendering & Maintenance Rules
- Render `.mmd` files using VS Code Mermaid extensions, GitHub Markdown preview, or `mmdc` (`@mermaid-js/mermaid-cli`).
- Always distinguish **IMPLEMENTED** (solid arrows `-->`) from **PLANNED** (dashed arrows `-.->`).
- Update the relevant `.mmd` diagram and `CURRENT_ARCHITECTURE.md` in the same commit whenever code changes alter component boundaries, DB persistence, or event flows.
