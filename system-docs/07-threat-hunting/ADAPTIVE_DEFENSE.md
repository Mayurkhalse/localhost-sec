# Adaptive Defense Intelligence

Implemented in [adaptive_defense.py](../../backend/app/aegis/adaptive_defense.py).
- Synthesizes bounded 8-head `DefensiveActionProposal` recommendations using incident severity, MITRE technique, threat-intel confidence, and behavioral anomalies.
- **Defense Boundary:** Never executes actions directly. Submits proposals through `DefenseStateMachine.propose_defense()` -> DDPS Ω1–Ω5 -> `ActionApproval` (`require_human_approval=True`) -> `SECURITY_OPERATOR`/`ADMIN` approval -> Trusted Execution.
