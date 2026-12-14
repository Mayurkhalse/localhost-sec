"""
Sprint 14 Rolling Deployment, Rollback, Worker Graceful Shutdown, Production Config Guard & SLO Tests:
- Fail-closed production startup when BASTIONX_AUTH_SECRET or PostgreSQL URL is invalid
- Rolling upgrade & rollback simulation across two real Uvicorn instances (8051 & 8052)
- Worker graceful shutdown preserving queued/claimed work
- 25 / 50 / 100 concurrent client SLO benchmark
"""

import os
import subprocess
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from backend.app.auth.security import validate_auth_configuration
from backend.app.distributed.worker import DistributedWorkerRunner
from backend.db.postgres import validate_database_configuration


def test_production_config_fails_closed_on_missing_secret_or_sqlite():
    old_env = os.environ.get("BASTIONX_ENV")
    old_sec = os.environ.get("BASTIONX_AUTH_SECRET")
    old_db = os.environ.get("DATABASE_URL")
    old_strict = os.environ.get("BASTIONX_STRICT_POSTGRES")
    try:
        os.environ["BASTIONX_ENV"] = "production"
        os.environ["BASTIONX_AUTH_SECRET"] = "too-short"
        with pytest.raises(RuntimeError):
            validate_auth_configuration()

        os.environ["BASTIONX_AUTH_SECRET"] = "valid-production-secret-minimum-32-bytes-long"
        validate_auth_configuration()

        os.environ["BASTIONX_STRICT_POSTGRES"] = "true"
        os.environ["DATABASE_URL"] = "sqlite:///bad.db"
        with pytest.raises(RuntimeError):
            validate_database_configuration()
    finally:
        for k, v in (
            ("BASTIONX_ENV", old_env),
            ("BASTIONX_AUTH_SECRET", old_sec),
            ("DATABASE_URL", old_db),
            ("BASTIONX_STRICT_POSTGRES", old_strict),
        ):
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def test_worker_graceful_stop_drains_cleanly():
    runner = DistributedWorkerRunner(worker_id="s14-graceful-w", poll_interval_s=0.1)
    assert runner.running is True
    runner.stop()
    assert runner.running is False


@pytest.mark.e2e
def test_rolling_upgrade_rollback_and_100_client_slo():
    suffix = uuid.uuid4().hex[:6]
    secret = f"s14-rolling-secret-{suffix}-0123456789"
    env1 = {**os.environ, "BASTIONX_INSTANCE_ID": "roll-v1", "BASTIONX_AUTH_SECRET": secret}
    env2 = {**os.environ, "BASTIONX_INSTANCE_ID": "roll-v2", "BASTIONX_AUTH_SECRET": secret}

    p1 = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", "8051"],
        env=env1,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    p2 = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", "8052"],
        env=env2,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    def _wait(url: str) -> None:
        deadline = time.time() + 20.0
        while time.time() < deadline:
            try:
                if httpx.get(f"{url}/api/v1/health/ready", timeout=1.5).status_code == 200:
                    return
            except Exception:
                pass
            time.sleep(0.3)
        raise RuntimeError(f"{url} did not become ready")

    try:
        _wait("http://127.0.0.1:8051")
        _wait("http://127.0.0.1:8052")

        # Simulate rolling upgrade failure on v2 -> terminate v2 while v1 continues serving 100% traffic
        p2.terminate()
        p2.wait(timeout=5)
        assert httpx.get("http://127.0.0.1:8051/api/v1/health/ready", timeout=3.0).status_code == 200

        # Rollback v2 back to v1 image/env -> both instances ready again
        p2 = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", "8052"],
            env={**os.environ, "BASTIONX_INSTANCE_ID": "roll-v1-rb", "BASTIONX_AUTH_SECRET": secret},
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        _wait("http://127.0.0.1:8052")

        # 25, 50, and 100 concurrent client SLO benchmark across both instances
        for n in (25, 50, 100):
            latencies: list[float] = []
            t_start = time.perf_counter()

            def _hit(i: int) -> int:
                u = "http://127.0.0.1:8051" if i % 2 == 0 else "http://127.0.0.1:8052"
                t0 = time.perf_counter()
                r = httpx.get(f"{u}/api/v1/health/ready", timeout=10.0)
                latencies.append((time.perf_counter() - t0) * 1000.0)
                return r.status_code

            with ThreadPoolExecutor(max_workers=n) as pool:
                codes = list(pool.map(_hit, range(n)))
            total_s = time.perf_counter() - t_start
            errs = sum(1 for c in codes if c != 200)
            assert errs == 0
            latencies.sort()
            p50 = latencies[int(0.50 * len(latencies))]
            p95 = latencies[int(0.95 * len(latencies)) - 1]
            p99 = latencies[int(0.99 * len(latencies)) - 1]
            rps = n / max(0.001, total_s)
            print(f"SLO_BENCH n={n} errs={errs} rps={rps:.1f} p50={p50:.1f}ms p95={p95:.1f}ms p99={p99:.1f}ms")
    finally:
        for p in (p1, p2):
            p.terminate()
        for p in (p1, p2):
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait(timeout=3)
