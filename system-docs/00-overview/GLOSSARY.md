# BastionX Glossary

| Term | Meaning |
|---|---|
| **AEGIS** | Adaptive Elastic Guard & Intelligent Security — the modular detection, correlation, and MITRE-mapped defense framework described in [aegis_modular_defense.md](../aegis_modular_defense.md). |
| **BASTION X** | Codename for the `localhost-sec` adaptive multi-layer network defence simulator. |
| **Black Sky CI/CD** | Canonical 100-step multi-stage synthetic attack campaign (`T1499` → `T1110` → `T1059` → `T1046`) in `ScenarioEngine`. |
| **BRF (Blast Radius Factor)** | Fraction of topology nodes compromised or degraded (`health_index < 0.75`), or reachable in Neo4j from an attacked node. |
| **DDPS** | Dynamic Defensive Policy Stack (`DynamicDefensivePolicyStack`) — 5-stage safety & hysteresis gate between PPO and environment enforcement. |
| **Domain A / B / C** | Execution separation: A = Fast Gymnasium Simulation & PPO; B = Docker Cyber-Range; C = Out-of-band Gemma AI Reasoning. |
| **GAE** | Generalized Advantage Estimation used in `PPOAgent.update()`. |
| **MTTC** | Mean Time to Containment ($t_{\text{containment}} - t_{\text{incident\_init}}$). |
| **$\Omega$ (Omega) Invariants** | Hard security boundaries ($\Omega_1$–$\Omega_5$) that DDPS must enforce (e.g., never disabling auth). |
| **PPO** | Proximal Policy Optimization — shared MultiDiscrete Actor-Critic RL algorithm in `backend/app/rl/ppo_agent.py`. |
| **RDI** | Resiliency Degradation Index — integral of lost legitimate throughput over an episode. |
| **STIX 2.1** | Structured Threat Information Expression format used in `backend/mitre/data/enterprise-attack.json`. |
