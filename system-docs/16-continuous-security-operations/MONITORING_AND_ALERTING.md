# Monitoring & Alerting Architecture

---

## 1. Prometheus Exposition (`GET /metrics`)

Implemented in [routes_ops.py](../../backend/app/api/routes_ops.py) and registered in [main.py](../../backend/app/main.py):
- `bastionx_up 1`
- `bastionx_db_up` (`1` when PostgreSQL responds, `0` otherwise)
- `bastionx_outbox_backlog`
- `bastionx_backup_last_success_timestamp_seconds` / `bastionx_backup_age_seconds` / failure counters
- `bastionx_ops_open_incidents`
- HTTP request counters and latency gauges

---

## 2. Prometheus & Alertmanager Configuration

- [prometheus.yml](../../deploy/monitoring/prometheus.yml): Scrapes `api-1:8000` and `api-2:8000` on `/metrics` and loads `alert_rules.yml`.
- [alert_rules.yml](../../deploy/monitoring/alert_rules.yml): Defines **13 production alert rules** covering API availability, database connectivity, outbox backlog, backup freshness/failures, high 5xx rate, and worker health.
- [alertmanager.yml](../../deploy/monitoring/alertmanager.yml): Routes firing and resolved alerts via webhook to `POST /api/v1/ops/alerts/webhook`.

---

## 3. Operational Incident Webhook & RBAC

- `POST /api/v1/ops/alerts/webhook`: Receives Alertmanager payloads (`firing` / `resolved`), opens or resolves tracked operational incidents, and updates `open_incidents` count.
- `POST /api/v1/ops/incidents`, `GET /api/v1/ops/incidents`, `POST /api/v1/ops/incidents/{id}/resolve`: Enforce RBAC (VIEWER denied `403`, ADMIN/OPERATOR permitted).
- **Verified by:** `test_prometheus_metrics_alert_webhook_and_ops_incidents` (**PASSED**).
