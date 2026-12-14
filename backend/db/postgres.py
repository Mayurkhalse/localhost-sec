"""
PostgreSQL Persistence Layer for localhost (BASTION X).
Handles connection pooling, engine management, session factory, and table initialisation.
"""

import os
import time as _time
from dotenv import load_dotenv
from sqlalchemy import create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import StaticPool

load_dotenv()

POSTGRES_USER = os.getenv("POSTGRES_USER", "postgres")
POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD", "postgrespassword")
POSTGRES_HOST = os.getenv("POSTGRES_HOST", "localhost")
POSTGRES_PORT = os.getenv("POSTGRES_PORT", "5433")
POSTGRES_DB = os.getenv("POSTGRES_DB", "localhost_db")
POSTGRES_POOL_SIZE = max(2, int(os.getenv("POSTGRES_POOL_SIZE", "10")))
POSTGRES_MAX_OVERFLOW = max(0, int(os.getenv("POSTGRES_MAX_OVERFLOW", "10")))
POSTGRES_POOL_TIMEOUT = max(1, int(os.getenv("POSTGRES_POOL_TIMEOUT", "15")))
POSTGRES_POOL_RECYCLE = max(60, int(os.getenv("POSTGRES_POOL_RECYCLE", "1800")))
POSTGRES_STATEMENT_TIMEOUT_MS = max(500, int(os.getenv("POSTGRES_STATEMENT_TIMEOUT_MS", "10000")))
SLOW_QUERY_THRESHOLD_MS = float(os.getenv("SLOW_QUERY_THRESHOLD_MS", "250.0"))

DEFAULT_DATABASE_URL = (
    f"postgresql+psycopg2://{POSTGRES_USER}:{POSTGRES_PASSWORD}@{POSTGRES_HOST}:{POSTGRES_PORT}/{POSTGRES_DB}"
)

DATABASE_URL = os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL)

try:
    if "sqlite" in DATABASE_URL:
        engine = create_engine(
            DATABASE_URL, connect_args={"check_same_thread": False}, poolclass=StaticPool, echo=False
        )
    else:
        engine = create_engine(
            DATABASE_URL,
            pool_size=POSTGRES_POOL_SIZE,
            max_overflow=POSTGRES_MAX_OVERFLOW,
            pool_timeout=POSTGRES_POOL_TIMEOUT,
            pool_pre_ping=True,
            pool_recycle=POSTGRES_POOL_RECYCLE,
            connect_args={
                "connect_timeout": 2,
                "options": f"-c statement_timeout={POSTGRES_STATEMENT_TIMEOUT_MS}",
            },
        )
except Exception:
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool, echo=False
    )

_query_stats = {"total_queries": 0, "slow_queries": 0, "max_query_ms": 0.0}


@event.listens_for(engine, "before_cursor_execute")
def _before_cursor_execute(conn, cursor, statement, parameters, context, executemany):
    conn.info.setdefault("_query_start", []).append(_time.perf_counter())


@event.listens_for(engine, "after_cursor_execute")
def _after_cursor_execute(conn, cursor, statement, parameters, context, executemany):
    starts = conn.info.get("_query_start")
    if starts:
        elapsed_ms = (_time.perf_counter() - starts.pop(-1)) * 1000.0
        _query_stats["total_queries"] += 1
        if elapsed_ms >= SLOW_QUERY_THRESHOLD_MS:
            _query_stats["slow_queries"] += 1
        if elapsed_ms > _query_stats["max_query_ms"]:
            _query_stats["max_query_ms"] = round(elapsed_ms, 2)


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# Local memory fallback engine when postgres is offline during tests/boot
_fallback_engine = create_engine(
    "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool, echo=False
)
_FallbackSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=_fallback_engine)


def get_pool_stats() -> dict:
    """Returns current SQLAlchemy connection pool & query latency diagnostics."""
    pool = engine.pool
    stats: dict = {
        "dialect": engine.dialect.name,
        "configured_pool_size": POSTGRES_POOL_SIZE,
        "configured_max_overflow": POSTGRES_MAX_OVERFLOW,
        "statement_timeout_ms": POSTGRES_STATEMENT_TIMEOUT_MS,
        "query_stats": dict(_query_stats),
    }
    for attr in ("size", "checkedout", "overflow", "checkedin"):
        fn = getattr(pool, attr, None)
        if callable(fn):
            try:
                stats[attr] = fn()
            except Exception:
                pass
    return stats


def get_db():
    """FastAPI dependency yielding database session with resilient fallback unless strict mode is enabled."""
    strict_pg = os.getenv("BASTIONX_STRICT_POSTGRES", "false").strip().lower() in ("1", "true", "yes")
    db = None
    try:
        db = SessionLocal()
        db.connection()
    except (OperationalError, Exception) as exc:
        if db is not None:
            db.close()
        if strict_pg:
            raise exc
        Base.metadata.create_all(bind=_fallback_engine)
        db = _FallbackSessionLocal()

    try:
        yield db
    finally:
        db.close()


def is_strict_postgres() -> bool:
    env = (os.getenv("BASTIONX_ENV") or os.getenv("ENVIRONMENT") or "development").strip().lower()
    strict_flag = os.getenv("BASTIONX_STRICT_POSTGRES", "false").strip().lower() in ("1", "true", "yes")
    return strict_flag or env in ("production", "prod")


def validate_database_configuration() -> None:
    """Fails closed in production/strict mode if DATABASE_URL is not PostgreSQL."""
    if is_strict_postgres() and "sqlite" in (os.getenv("DATABASE_URL", DATABASE_URL) or "").lower():
        raise RuntimeError("SQLite fallback is forbidden in production/strict PostgreSQL mode")


def init_db(target_engine=None):
    """Initialises all declared tables and runs versioned migrations on target engine."""
    from backend.db.migrations import run_migrations

    validate_database_configuration()
    e = target_engine or engine
    try:
        Base.metadata.create_all(bind=e)
        run_migrations(e)
    except Exception as exc:
        if is_strict_postgres() and target_engine is None:
            raise RuntimeError(f"Strict PostgreSQL initialization failed: {exc}") from exc
        print(f"[Warning] Failed to initialize tables on {e.url}: {exc}")
        Base.metadata.create_all(bind=_fallback_engine)
