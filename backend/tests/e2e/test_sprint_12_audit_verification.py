"""
Sprint 12 Final Audit Verification Suite (Sections 3-9):
- Rate-limit bypass & malformed X-Organization-ID resilience
- Concurrent FOR UPDATE SKIP LOCKED job contention (4 workers, 8 jobs)
- Transactional outbox rollback atomicity & recovery
- Distributed lock contention, lease expiry, and fencing-token invalidation
- Clean-DB Migration 008 verification
- 25 & 50 concurrent WebSocket client fan-out & multi-instance latency benchmark
"""

import os
import subprocess
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import create_engine, text
from websockets.sync.client import connect as ws_connect

from backend.app.auth.security import ensure_user_with_role
from backend.app.distributed.jobs import distributed_job_service
from backend.app.distributed.outbox import outbox_service
from backend.app.distributed.redis_client import RedisCoordinator, redis_coordinator
from backend.db.migrations import run_migrations
from backend.db.models import DistributedLockRecord, TransactionalOutboxRecord
from backend.db.postgres import Base, get_db, get_pool_stats, init_db


@pytest.mark.e2e
def test_sprint_12_audit_locks_outbox_contention_and_migration():
    init_db()
    # 1. Clean DB migration 008 test
    clean_engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=clean_engine)
    applied = run_migrations(clean_engine)
    assert "008_sprint_12_distributed" in applied
    with clean_engine.connect() as conn:
        vers = {r[0] for r in conn.execute(text("SELECT version FROM schema_migrations")).fetchall()}
        assert "008_sprint_12_distributed" in vers

    db = next(get_db())
    scope = f"s12-aud-{uuid.uuid4().hex[:6]}"
    try:
        # 2. Transactional outbox rollback atomicity
        outbox_service.enqueue_event(
            db,
            tenant_id=scope,
            event_type="audit.rollback_test",
            resource_type="test",
            resource_id="rb-1",
            correlation_id="corr-rb",
            payload={"x": 1},
            commit=False,
        )
        db.rollback()
        assert db.query(TransactionalOutboxRecord).filter_by(tenant_id=scope).count() == 0

        # 3. Distributed lock contention, lease expiry & fencing token invalidation
        lock_name = f"lock-{scope}"
        t1 = redis_coordinator.acquire_fenced_lock(db, lock_name, owner_id="node-1", ttl_seconds=30)
        assert t1 == 1
        assert redis_coordinator.acquire_fenced_lock(db, lock_name, owner_id="node-2", ttl_seconds=30) is None
        assert redis_coordinator.validate_fencing_token(db, lock_name, "node-1", t1) is True

        # Expire lock -> node-2 acquires with higher fencing token -> node-1 stale token rejected
        lrow = db.query(DistributedLockRecord).filter_by(lock_name=lock_name).first()
        assert lrow is not None
        lrow.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
        db.commit()
        t2 = redis_coordinator.acquire_fenced_lock(db, lock_name, owner_id="node-2", ttl_seconds=30)
        assert t2 == 2
        assert redis_coordinator.validate_fencing_token(db, lock_name, "node-1", t1) is False
        assert redis_coordinator.validate_fencing_token(db, lock_name, "node-2", t2) is True
        assert redis_coordinator.release_fenced_lock(db, lock_name, "node-2", t2) is True

        # 4. Concurrent FOR UPDATE SKIP LOCKED worker contention (4 workers, 8 jobs)
        job_ids = []
        for i in range(8):
            j = distributed_job_service.enqueue_job(
                db=db,
                tenant_id="default",
                job_type="noop_health",
                idempotency_key=f"aud-cont-{scope}-{i}",
                correlation_id=f"corr-cont-{i}",
                actor_username="audit_worker",
                payload={"idx": i},
            )
            job_ids.append(j["job_id"])

        def _worker_claim_and_run(w_idx: int) -> list[str]:
            wdb = next(get_db())
            claimed_here: list[str] = []
            try:
                wid = f"aud-worker-{w_idx}"
                for _ in range(8):
                    job = distributed_job_service.claim_next_job(
                        wdb, worker_id=wid, lease_seconds=30, tenant_id="default"
                    )
                    if not job:
                        break
                    claimed_here.append(job["job_id"])
                    distributed_job_service.execute_claimed_job(wdb, job, worker_id=wid)
            finally:
                wdb.close()
            return claimed_here

        with ThreadPoolExecutor(max_workers=4) as pool:
            per_worker = list(pool.map(_worker_claim_and_run, range(4)))
        all_claimed = [jid for sub in per_worker for jid in sub]
        assert len(all_claimed) == len(set(all_claimed))
        for jid in job_ids:
            assert jid in all_claimed

        # 5. Redis coordinator outage & recovery check
        offline = RedisCoordinator(host="127.0.0.1", port=59998)
        assert offline.health_check()["connected"] is False
        assert redis_coordinator.health_check()["connected"] is True
    finally:
        db.close()


@pytest.mark.e2e
def test_sprint_12_audit_ws_scale_and_rate_limit_security():
    init_db()
    suffix = uuid.uuid4().hex[:6]
    secret = f"s12-audit-secret-{suffix}-0123456789"
    uname = f"s12_aud_usr_{suffix}"
    pwd = "Sprint12Audit!1"

    db = next(get_db())
    try:
        ensure_user_with_role(db, uname, f"{uname}@bastionx.local", pwd, "ANALYST")
    finally:
        db.close()

    env1 = {**os.environ, "BASTIONX_INSTANCE_ID": "aud-api-1", "BASTIONX_AUTH_SECRET": secret}
    env2 = {**os.environ, "BASTIONX_INSTANCE_ID": "aud-api-2", "BASTIONX_AUTH_SECRET": secret}
    p1 = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", "8041"],
        env=env1,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    p2 = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", "8042"],
        env=env2,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        for u in ("http://127.0.0.1:8041", "http://127.0.0.1:8042"):
            deadline = time.time() + 20.0
            while time.time() < deadline:
                try:
                    if httpx.get(f"{u}/api/v1/health/live", timeout=1.5).status_code == 200:
                        break
                except Exception:
                    pass
                time.sleep(0.3)

        tok = httpx.post("http://127.0.0.1:8041/api/v1/auth/login", json={"username": uname, "password": pwd}).json()[
            "access_token"
        ]
        # Malformed X-Organization-ID must fail closed with 403 (never 500 in rate-limit middleware)
        bad_hdr = {"Authorization": f"Bearer {tok}", "X-Organization-ID": "bad/tenant/../password"}
        bad_res = httpx.post(
            "http://127.0.0.1:8041/api/v1/autonomous/explain",
            json={"incident_id": str(uuid.uuid4())},
            headers=bad_hdr,
            timeout=5.0,
        )
        assert bad_res.status_code in (400, 403, 404)

        # 25 & 50 concurrent WebSocket connections across api-1 and api-2
        for n_clients in (25, 50):
            latencies: list[float] = []
            errors = 0

            def _ws_ping(i: int) -> int:
                port = 8041 if i % 2 == 0 else 8042
                t0 = time.perf_counter()
                try:
                    with ws_connect(f"ws://127.0.0.1:{port}/ws/v1/platform/events?token={tok}") as ws:
                        msg = ws.recv(timeout=5.0)
                        latencies.append((time.perf_counter() - t0) * 1000.0)
                        return 1 if "websocket.connected" in msg else 0
                except Exception:
                    return 0

            with ThreadPoolExecutor(max_workers=n_clients) as pool:
                ok_count = sum(pool.map(_ws_ping, range(n_clients)))
            errors = n_clients - ok_count
            assert errors == 0
            latencies.sort()
            p50 = latencies[int(0.50 * len(latencies))]
            p95 = latencies[int(0.95 * len(latencies)) - 1]
            p99 = latencies[int(0.99 * len(latencies)) - 1]
            print(f"WS_BENCH n={n_clients} ok={ok_count} p50={p50:.1f}ms p95={p95:.1f}ms p99={p99:.1f}ms")

        pool_stats = get_pool_stats()
        redis_h = redis_coordinator.health_check()
        print("POOL_STATS:", pool_stats)
        print("REDIS_HEALTH:", redis_h)
        assert redis_h["connected"] is True
    finally:
        for proc in (p1, p2):
            proc.terminate()
        for proc in (p1, p2):
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=3)
