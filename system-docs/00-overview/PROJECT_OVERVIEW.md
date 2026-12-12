# Project Overview — BastionX (`localhost-sec`)

**Status:** `PARTIALLY IMPLEMENTED` (Core simulation, PPO inference/training, Redis Pub/Sub WS streaming, and CI foundation are implemented; Domain B real target services, Domain C live LLM calls, and AEGIS detection plugins remain planned.)

---

## 1. Purpose & Scope

**BastionX** (`localhost-sec`) is an AI-assisted cyber-defence experimentation platform designed to train, evaluate, and benchmark adaptive defensive policies against static baselines across 4 parallel isolated environments:

- **`env_a_baseline`** — Fixed permissive static policy (`[0]*8`).
- **`env_b_adaptive`** — Shared PPO policy + Dynamic Defensive Policy Stack (DDPS).
- **`env_c_hardened`** — Fixed strict zero-trust static policy (`[2]*8`).
- **`env_d_experimental`** — Experimental RL / alternative policy track.

---

## 2. Three-Domain Model: Intended vs. Current State

| Domain | Intended Role (per `context.md`) | Actual Current Implementation |
|---|---|---|
| **Domain A: Fast Simulation & RL** | Deterministic 14-dim / 8-action Gymnasium env, 4-way parallel runner, Shared PPO, 5-stage DDPS invariants. | **PARTIALLY IMPLEMENTED** — In-process 4-way sim & PPO training work; 4/8 action heads and `T1190`/`T1048` handlers are no-ops; $\Omega_1$–$\Omega_5$ invariants are not triggered in `step()`. |
| **Domain B: Container Cyber-Range** | Isolated Docker network running real microservices (Nginx, FastAPI auth, app, DB) for human-approved policy validation. | **PARTIALLY IMPLEMENTED** — `worker-a..d` run `worker_server.py` (FastAPI wrapping `NetworkDefenseEnv` Python math), not real target microservices. |
| **Domain C: AI Reasoning (Gemma 4)** | Out-of-band Gemini/Gemma API incident diagnosis with 4-key rotation (`LOCALHOST_KEY1..4`). | **NOT IMPLEMENTED** (Mock/Rule Synthesizer) — `GemmaReasoningService` reads env keys but always returns hardcoded template strings from `_synthesize_analysis()`. |

---

## 3. Related Documentation

- [CURRENT_ARCHITECTURE.md](../01-architecture/CURRENT_ARCHITECTURE.md)
- [REQUIREMENTS_TRACEABILITY.md](../02-requirements/REQUIREMENTS_TRACEABILITY.md)
- [FEATURE_STATUS.md](../13-project-management/FEATURE_STATUS.md)
