"""
Versioned Schema Migration Runner for BastionX PostgreSQL.
Tracks applied migrations in `schema_migrations` and executes idempotent,
non-destructive DDL upgrades so existing data and constraints are preserved.
"""

import logging
from datetime import datetime, timezone
from typing import Callable, List, Tuple

from sqlalchemy import Engine, text

logger = logging.getLogger("localhost.migrations")


def _migration_001_nullable_eval_metrics(engine: Engine) -> None:
    """
    Align PostgreSQL `evaluation_results` nullability with ORM (`backend/db/models.py`):
    unavailable telemetry metrics must be stored as NULL rather than fabricated values.
    """
    if engine.dialect.name != "postgresql":
        return

    with engine.begin() as conn:
        conn.execute(
            text(
                """
                ALTER TABLE evaluation_results
                    ALTER COLUMN legitimate_success_rate DROP NOT NULL,
                    ALTER COLUMN false_positive_rate DROP NOT NULL,
                    ALTER COLUMN latency_p50_ms DROP NOT NULL,
                    ALTER COLUMN latency_p95_ms DROP NOT NULL;
                """
            )
        )


def _migration_002_sprint_03_1_tables_and_approvals(engine: Engine) -> None:
    """
    Safely extends `action_approvals` on PostgreSQL for human approval lifecycle,
    expiration, and Cyber-Range/AEGIS foreign keys without dropping existing records.
    """
    if engine.dialect.name != "postgresql":
        return

    with engine.begin() as conn:
        conn.execute(
            text(
                """
                ALTER TABLE security_observations ALTER COLUMN run_id DROP NOT NULL;
                ALTER TABLE technique_detections ALTER COLUMN run_id DROP NOT NULL;
                ALTER TABLE action_approvals
                    ALTER COLUMN run_id DROP NOT NULL,
                    ADD COLUMN IF NOT EXISTS range_id UUID REFERENCES cyber_ranges(range_id) ON DELETE CASCADE,
                    ADD COLUMN IF NOT EXISTS incident_id UUID REFERENCES security_incidents(incident_id) ON DELETE SET NULL,
                    ADD COLUMN IF NOT EXISTS status VARCHAR(32) NOT NULL DEFAULT 'PENDING',
                    ADD COLUMN IF NOT EXISTS proposed_action JSON NOT NULL DEFAULT '{}'::json,
                    ADD COLUMN IF NOT EXISTS decision_reason TEXT,
                    ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ,
                    ADD COLUMN IF NOT EXISTS decided_at TIMESTAMPTZ;
                """
            )
        )


def _migration_003_nullable_security_violations_run_id(engine: Engine) -> None:
    """Allow standalone cyber-range/AEGIS SecurityViolation records without a SimulationRun."""
    if engine.dialect.name != "postgresql":
        return

    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE security_violations ALTER COLUMN run_id DROP NOT NULL;"))


def _migration_004_sprint_04_ai_reasoning_tables(engine: Engine) -> None:
    """
    Ensures Sprint 04 AI Reasoning tables exist (created via Base.metadata.create_all)
    and adds an index on ai_reasoning_sessions(incident_id).
    """
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS idx_ai_reasoning_incident "
                "ON ai_reasoning_sessions (incident_id, created_at)"
            )
        )


def _migration_005_sprint_07_threat_hunting_tables(engine: Engine) -> None:
    """Creates Sprint 07 threat hunting, behavioral anomaly, attack graph, and investigation indexes."""
    with engine.begin() as conn:
        conn.execute(text("CREATE INDEX IF NOT EXISTS idx_hunt_scope_time ON hunt_records (scope_id, created_at)"))
        conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS idx_anomaly_scope_entity ON anomaly_records (scope_id, entity, detected_at)"
            )
        )
        conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS idx_investigation_scope_status ON investigation_records (scope_id, status)"
            )
        )


def _migration_006_sprint_08_enterprise_governance(engine: Engine) -> None:
    """Creates Sprint 08 multi-tenant, durable audit, and retention indexes."""
    with engine.begin() as conn:
        conn.execute(
            text("CREATE INDEX IF NOT EXISTS idx_org_member_lookup ON organization_memberships (org_id, user_id)")
        )
        conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS idx_enterprise_audit_tenant_time "
                "ON enterprise_audit_events (tenant_id, recorded_at)"
            )
        )
        conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS idx_retention_tenant_type ON retention_policies (tenant_id, resource_type)"
            )
        )


def _migration_007_sprint_11_autonomous_defense(engine: Engine) -> None:
    """Adds Sprint 11 autonomous defense intelligence indexes safely."""
    with engine.begin() as conn:
        for ddl in (
            "CREATE INDEX IF NOT EXISTS idx_forecast_tenant_time ON attack_forecasts (tenant_id, created_at)",
            "CREATE INDEX IF NOT EXISTS idx_strategy_eval_tenant_time ON strategy_evaluations (tenant_id, created_at)",
            "CREATE INDEX IF NOT EXISTS idx_policy_eval_tenant_status ON policy_evaluations (tenant_id, status)",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_workflow_tenant_idem ON autonomous_workflows (tenant_id, idempotency_key)",
            "CREATE INDEX IF NOT EXISTS idx_workflow_tenant_status ON autonomous_workflows (tenant_id, status)",
        ):
            conn.execute(text(ddl))


def _migration_008_sprint_12_distributed(target_engine: Engine) -> None:
    from backend.db.postgres import Base

    Base.metadata.create_all(bind=target_engine)


MIGRATIONS: List[Tuple[str, str, Callable[[Engine], None]]] = [
    (
        "001_nullable_evaluation_metrics",
        "Allow NULL for unavailable metrics in evaluation_results matching ORM",
        _migration_001_nullable_eval_metrics,
    ),
    (
        "002_sprint_03_1_cyber_range_aegis_approvals",
        "Extend action_approvals for human approval lifecycle, expiration, and Domain B/AEGIS links",
        _migration_002_sprint_03_1_tables_and_approvals,
    ),
    (
        "003_nullable_security_violations_run_id",
        "Allow NULL run_id in security_violations for standalone AEGIS/cyber-range proposals",
        _migration_003_nullable_security_violations_run_id,
    ),
    (
        "004_sprint_04_ai_reasoning_tables",
        "Add Sprint 04 AI reasoning audit indexes",
        _migration_004_sprint_04_ai_reasoning_tables,
    ),
    (
        "005_sprint_07_threat_hunting_tables",
        "Add Sprint 07 threat hunting, anomaly, and investigation indexes",
        _migration_005_sprint_07_threat_hunting_tables,
    ),
    (
        "006_sprint_08_enterprise_governance",
        "Add Sprint 08 multi-tenant organization, durable audit, and retention indexes",
        _migration_006_sprint_08_enterprise_governance,
    ),
    (
        "007_sprint_11_autonomous_defense",
        "Add Sprint 11 autonomous forecasting, strategy, policy, and workflow indexes",
        _migration_007_sprint_11_autonomous_defense,
    ),
    (
        "008_sprint_12_distributed",
        "Add Sprint 12 distributed jobs, transactional outbox, idempotency, and lock indexes",
        _migration_008_sprint_12_distributed,
    ),
]


def run_migrations(target_engine: Engine) -> List[str]:
    """
    Applies any unrecorded migrations in order. Returns list of newly applied version IDs.
    Safe to run repeatedly on both PostgreSQL and SQLite.
    """
    applied_now: List[str] = []
    with target_engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version VARCHAR(128) PRIMARY KEY,
                    description TEXT NOT NULL,
                    applied_at VARCHAR(64) NOT NULL
                )
                """
            )
        )
        rows = conn.execute(text("SELECT version FROM schema_migrations")).fetchall()
        already_applied = {r[0] for r in rows}

    for version, description, fn in MIGRATIONS:
        if version in already_applied:
            continue
        fn(target_engine)
        with target_engine.begin() as conn:
            conn.execute(
                text("INSERT INTO schema_migrations (version, description, applied_at) VALUES (:v, :d, :ts)"),
                {
                    "v": version,
                    "d": description,
                    "ts": datetime.now(timezone.utc).isoformat(),
                },
            )
        applied_now.append(version)
        logger.info("Applied database migration %s: %s", version, description)

    return applied_now
