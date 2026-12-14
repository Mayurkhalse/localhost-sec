# Sprint 08 — Durable Audit & Governance

Implemented in [audit_service.py](../../backend/app/enterprise/audit_service.py) and `EnterpriseAuditEvent` (`enterprise_audit_events`).

- **Durable Persistence:** Replaces the process-local limitation of `DetectionEngine._rule_audit_log` for API-driven rule toggles (`DETECTION_RULE_TOGGLED`), organization creation, membership updates, hunt creation, investigation creation/collaboration, and retention executions.
- **Security Controls:** Thread-safe transaction commits, secret-key redaction (`[REDACTED]`), tenant-scoped read filtering (`audit:view`), and bounded pagination (`limit <= 200`).
- **Note:** Audit events are append-only in application APIs (`POST` actions write; no delete/update API exists). Cryptographic hash-chaining is not claimed and is deferred as an optional future enhancement.
