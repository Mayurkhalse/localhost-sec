# BastionX — Platform High-Level Overview

## 1. What BastionX Is
BastionX is an integrated, multi-tenant cybersecurity defense platform that combines reinforcement-learning network defense simulation (**Domain A**), real isolated Docker cyber-ranges (**Domain B**), evidence-grounded AI security reasoning (**Domain C**), and deterministic detection/correlation/governance (**AEGIS + DDPS + Enterprise Governance**).

## 2. Core Components

| Component | What It Is & Why It Exists | Inputs | Processing | Outputs | UI Location |
|---|---|---|---|---|---|
| **Domain A (Simulation & PPO)** | Evaluates adaptive 8-head defense policies against synthetic attacks (`black_sky`, `held_out_evaluation`) | Scenario config, environment seed | PPO agent selects 8-head actions filtered by DDPS | Availability, blast radius, RDI, persisted `SimulationRun` | `Overview`, `Simulations`, `Benchmarks` |
| **Domain B (Cyber-Range)** | Real isolated Docker networks and containers per run | Range name, scenario template | `CyberRangeOrchestrator` provisions Docker network + containers with CPU/RAM/PID limits | Live container health, topology, telemetry | `Cyber-range` |
| **Domain C (AI Reasoning)** | Evidence-grounded MITRE & defense reasoning using Gemma 4 or deterministic fallback | Persisted AEGIS incident evidence | Structured prompt builder + evidence validator + prompt-injection isolation | `AI_INFERENCE` / `DETERMINISTIC_FALLBACK` analysis & recommendations | `AI reasoning` |
| **AEGIS** | Deterministic detection, correlation, risk scoring (0–100), and defense state machine | Telemetry events & synced simulations | Rule predicates (`T1190`, `T1110`, `T1078`, `T1021`, `T1611`, etc.) + correlation | `TechniqueDetection`, `SecurityIncident` | `Policy stack`, `Investigations` |
| **Threat Intelligence** | Indicator enrichment (`ip`, `domain`, `hash`, `url`) | IOC string + tenant scope | Local dataset + optional external provider + Redis/LRU tenant-scoped cache | Reputation, confidence, MITRE mapping | `Investigations` |
| **Threat Hunting & Attack Graph** | Proactive IOC/MITRE/behavioral sweeps and multi-hop graph visualization | Hunt query or `incident_id` | Queries PostgreSQL incidents/intel; persists Neo4j 5 `AttackNode`s (or PG fallback) | Ranked hunt matches, graph paths | `Investigations` |
| **Behavioral & Predictive** | Statistical baseline deviation (z-score) and attack-path forecasting | Service metrics (`app_api.rps`, etc.) | Compares observed values against baseline mean/stddev | `AnomalyRecord` (`z >= 3.0`), `AttackPrediction` | `Investigations` |
| **Investigation Workbench** | Case management linking detections, intel, graphs, AI hypotheses, and collaborators | Incident or target entity | Aggregates cross-domain evidence and computes risk score | `InvestigationRecord`, `AdaptiveDefense` proposal | `Investigations` |
| **DDPS & Human Approval** | Hard security invariants `Ω1–Ω5` and human-in-the-loop gate | Proposed 8-head defensive action | Validates invariants, creates `ActionApproval`, executes only after `APPROVED` | `ActionApproval`, `DefenseExecution` | `Policy stack` |
| **Enterprise Governance** | Multi-tenant org isolation, RBAC (`ADMIN`, `SECURITY_OPERATOR`, `ANALYST`, `VIEWER`), audit, retention | JWT + `X-Organization-ID` | Enforces active membership, secret redaction, legal hold, `FOR UPDATE SKIP LOCKED` | Scoped queries, `EnterpriseAuditEvent`, retention runs | `Investigations` (Enterprise panel) |

## 3. Infrastructure Stack
- **FastAPI (`backend/app/main.py`):** Serves REST APIs, WebSockets, and the built React SPA (`frontend/dist`).
- **React + TypeScript (`frontend/src/`):** Single-page operations console.
- **PostgreSQL 16 (port `5433`):** Authoritative store for users, orgs, memberships, simulations, incidents, approvals, hunts, investigations, audit events, and retention policies.
- **Redis 7 (port `6380`):** Real-time WebSocket Pub/Sub event broker and tenant-scoped threat-intelligence cache.
- **Neo4j 5 (bolt `7688`):** Scoped `AttackNode` graph persistence with automatic PostgreSQL fallback when unavailable.
- **Docker:** Per-run isolated cyber-range networks and resource-bounded service containers.
