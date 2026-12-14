# Operational Incident Response Runbook

## Triage Steps

1. **Check Readiness & Detailed Health:** `GET /api/v1/health/ready`, `GET /api/v1/health/detailed`, `GET /api/v1/distributed/metrics`.
2. **Correlate Logs:** Filter structured JSON logs by `correlation_id` and `instance_id` (`X-Correlation-ID`, `X-Instance-ID`).
3. **Security Incident / Compromised Actor:** Suspend membership via `OrganizationMembership` (`status = "SUSPENDED"`); all active API requests, WebSockets, and queued worker jobs fail closed immediately.
4. **Malicious Policy / AI Anomaly:** Roll back any promoted adaptive policy via `POST /api/v1/autonomous/policies/{id}/rollback` (`organization:manage`); DDPS Ω1–Ω5 and Human Approval remain enforced at all times.
