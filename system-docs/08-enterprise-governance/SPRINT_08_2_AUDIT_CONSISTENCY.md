# Sprint 08.2 — Durable Audit Transaction Consistency

## 1. Atomic Transaction Support (`audit_service.py`)
- `EnterpriseAuditService.record_event()` supports `commit: bool = True`.
- When `commit=False`, `record_event()` performs `db.flush()` within the caller's active SQLAlchemy transaction, guaranteeing that rolled-back domain mutations do not leave orphaned audit rows.
- Secret redaction continues to sanitize sensitive keys (`api_key`, tokens, passwords) before persistence.

## 2. Verification Evidence
- `test_sprint_08_2_audit_transaction_atomicity_and_rollback` (`PASSED`): Recorded an audit event with `commit=False`, called `db.rollback()`, and verified zero orphaned rows in `enterprise_audit_events`.
- `test_sprint_08_2_audit_restart_persistence_and_integrity` (`PASSED`): Committed an audit event containing a secret `api_key`, queried from a fresh `SessionLocal()` session simulating process restart, and verified durable persistence plus `[REDACTED]` sanitization.
