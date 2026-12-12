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


MIGRATIONS: List[Tuple[str, str, Callable[[Engine], None]]] = [
    (
        "001_nullable_evaluation_metrics",
        "Allow NULL for unavailable metrics in evaluation_results matching ORM",
        _migration_001_nullable_eval_metrics,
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
                text(
                    "INSERT INTO schema_migrations (version, description, applied_at) "
                    "VALUES (:v, :d, :ts)"
                ),
                {
                    "v": version,
                    "d": description,
                    "ts": datetime.now(timezone.utc).isoformat(),
                },
            )
        applied_now.append(version)
        logger.info("Applied database migration %s: %s", version, description)

    return applied_now
