# Architecture Diagrams (`system-docs/01-architecture/diagrams/`)

Canonical editable Mermaid (`.mmd`) diagrams generated from actual source-code inspection. Implemented paths are solid arrows (`-->`), while planned/unimplemented paths are dashed (`-.->`) and explicitly labeled.

| # | Diagram File | Description |
|---:|---|---|
| 1 | [system-context.mmd](system-context.mmd) | External actors, BastionX orchestrator, local Docker infra, and planned external APIs |
| 2 | [container-architecture.mmd](container-architecture.mmd) | Runtime processes and Docker Compose containers (`localhost-net`) |
| 3 | [backend-component-architecture.mmd](backend-component-architecture.mmd) | FastAPI routers, orchestrator services, RL/DDPS, DBs, and broker |
| 4 | [domain-a-execution.mmd](domain-a-execution.mmd) | Domain A 4-way Gymnasium simulation & Shared PPO training loop |
| 5 | [domain-b-cyber-range.mmd](domain-b-cyber-range.mmd) | Domain B current HTTP simulation workers vs. planned real microservices |
| 6 | [domain-c-ai-reasoning.mmd](domain-c-ai-reasoning.mmd) | Domain C `GemmaReasoningService` current rule synthesizer vs. planned Gemini API |
| 7 | [aegis-defense-architecture.mmd](aegis-defense-architecture.mmd) | AEGIS MITRE STIX catalog (implemented) vs. planned detection/correlation/plugins |
| 8 | [ddps-enforcement.mmd](ddps-enforcement.mmd) | 5-stage `DynamicDefensivePolicyStack` validation and cooldown pipeline |
| 9 | [data-flow.mmd](data-flow.mmd) | End-to-end data persistence across PostgreSQL, Neo4j, Redis, and checkpoints |
| 10 | [event-flow.mmd](event-flow.mmd) | Redis Pub/Sub + per-client bounded `asyncio.Queue` WebSocket delivery |
| 11 | [database-architecture.mmd](database-architecture.mmd) | PostgreSQL 20-model schema (7 active vs. 13 unused) + Neo4j ephemeral graph |
| 12 | [frontend-architecture.mmd](frontend-architecture.mmd) | React 18 SPA (`App.tsx`), live WebSocket views vs. static mock views |
| 13 | [deployment-architecture.mmd](deployment-architecture.mmd) | Local `.venv`, `docker-compose.yml`, `server.js`, and GitHub Actions CI |
