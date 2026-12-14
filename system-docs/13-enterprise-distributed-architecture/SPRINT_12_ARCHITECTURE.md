# Sprint 12 Architecture — Enterprise Scale & Distributed Architecture

## Overview

Sprint 12 transforms BastionX into a horizontally scalable, multi-instance distributed platform without duplicating existing domain engines. Multiple FastAPI instances (`api-1`, `api-2`) and multiple independent background workers (`worker-1`, `worker-2`) coordinate through shared PostgreSQL and Redis infrastructure.

## Multi-Instance Topology

```mermaid
flowchart LR
    Client["Browser / API Client"] --> Nginx["Nginx Edge Proxy (:8000, WS Upgrade)"]
    Nginx --> API1["FastAPI Instance api-1"]
    Nginx --> API2["FastAPI Instance api-2"]
    API1 --> PG["PostgreSQL 16 (Authoritative State, Outbox, Jobs, Locks)"]
    API2 --> PG
    API1 --> Redis["Redis 7 (Pub/Sub, Rate Limit, Cache, Leases)"]
    API2 --> Redis
    W1["Distributed Worker worker-1"] --> PG
    W1 --> Redis
    W2["Distributed Worker worker-2"] --> PG
    W2 --> Redis
```

## State Ownership Boundaries

- **PostgreSQL (Authoritative):** Users, organizations, memberships, RBAC, AEGIS incidents, Human Approvals, Defense Executions, Audit Events, `distributed_jobs`, `transactional_outbox`, `idempotency_records`, `distributed_locks`, and all Sprint 11 autonomous tables.
- **Redis (Transient Coordination):** Cross-instance WebSocket Pub/Sub fan-out, tenant-scoped response/intel caching, fixed-window rate limiting across API instances, and fast-path lock leases.
- **Process-Local (Safe Only):** Bounded per-connection WebSocket `asyncio.Queue`s and short-lived in-memory latency histograms.
