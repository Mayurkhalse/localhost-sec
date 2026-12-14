"""
Sprint 12 Unit Tests:
- RedisCoordinator key safety, tenant-isolated cache, rate limiting, and outage behavior
- DistributedJobService state machine, fencing tokens, retry/DEAD_LETTER, lease recovery, membership revocation
- TransactionalOutboxService atomic enqueue, dispatch, and tenant-scoped replay
- RedisTelemetryBroker tenant isolation, deduplication, and sensitive field stripping
"""

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from backend.app.auth.security import ensure_user_with_role
from backend.app.distributed.jobs import distributed_job_service
from backend.app.distributed.outbox import outbox_service
from backend.app.distributed.redis_client import RedisCoordinator
from backend.app.enterprise.org_service import org_service
from backend.app.telemetry.redis_broker import RedisTelemetryBroker
from backend.db.models import BackgroundJobRecord, OrganizationMembership, TransactionalOutboxRecord, User
from backend.db.postgres import get_db, init_db


@pytest.fixture(autouse=True, scope="module")
def _ensure_tables():
    init_db()


def test_redis_coordinator_key_safety_and_degraded_fallback():
    with pytest.raises(ValueError):
        RedisCoordinator.build_key("tenant-a", "cache", "user_password_hash")
    with pytest.raises(ValueError):
        RedisCoordinator.build_key("bad tenant/..", "cache", "k1")

    key_a = RedisCoordinator.build_key("org-a", "intel", "ioc-1")
    key_b = RedisCoordinator.build_key("org-b", "intel", "ioc-1")
    assert key_a != key_b

    # Offline Redis degrades cleanly without crashing
    offline = RedisCoordinator(host="127.0.0.1", port=59998)
    assert offline.degraded_mode is True
    assert offline.cache_get("org-a", "intel", "ioc-1") is None
    allowed, _, _ = offline.check_rate_limit("org-a", "127.0.0.1", limit=10, window_seconds=60)
    assert allowed is True


def test_distributed_job_fencing_retry_dead_letter_and_lease_recovery():
    db = next(get_db())
    scope = f"s12-job-{uuid.uuid4().hex[:6]}"
    try:
        j1 = distributed_job_service.enqueue_job(
            db=db,
            tenant_id=scope,
            job_type="unsupported_op",
            idempotency_key=f"idem-{scope}-1",
            correlation_id="corr-s12-1",
            actor_username="s12_unit",
            payload={"k": "v"},
            max_attempts=2,
        )
        # Idempotent duplicate returns same job_id
        j1_dup = distributed_job_service.enqueue_job(
            db=db,
            tenant_id=scope,
            job_type="unsupported_op",
            idempotency_key=f"idem-{scope}-1",
            correlation_id="corr-s12-1",
            actor_username="s12_unit",
        )
        assert j1_dup["job_id"] == j1["job_id"]

        # Worker 1 claims -> attempt 1 fails -> RETRY_WAIT
        c1 = distributed_job_service.claim_next_job(db, worker_id="w1", lease_seconds=30, tenant_id=scope)
        assert c1 is not None and c1["job_id"] == j1["job_id"]
        res1 = distributed_job_service.execute_claimed_job(db, c1, worker_id="w1")
        assert res1["status"] == "RETRY_WAIT"

        # Stale worker 1 with old fencing token cannot complete job
        assert distributed_job_service.complete_job(db, j1["job_id"], "w1", fencing_token=999, result={}) is False

        # Fast-forward next_run_at so worker 2 can claim attempt 2 -> DEAD_LETTER
        row = db.query(BackgroundJobRecord).filter_by(job_id=uuid.UUID(j1["job_id"])).first()
        assert row is not None
        row.next_run_at = datetime.now(timezone.utc) - timedelta(seconds=5)
        db.commit()

        c2 = distributed_job_service.claim_next_job(db, worker_id="w2", lease_seconds=30, tenant_id=scope)
        assert c2 is not None and c2["fencing_token"] > c1["fencing_token"]
        res2 = distributed_job_service.execute_claimed_job(db, c2, worker_id="w2")
        assert res2["status"] == "DEAD_LETTER"

        # Lease recovery test: simulate crashed worker on a noop_health job
        j2_scope = f"{scope}-lease"
        j2 = distributed_job_service.enqueue_job(
            db=db,
            tenant_id="default",
            job_type="noop_health",
            idempotency_key=f"idem-{j2_scope}-2",
            correlation_id="corr-s12-2",
            actor_username="s12_unit",
            payload={"ping": "pong"},
        )
        c3 = distributed_job_service.claim_next_job(db, worker_id="crashed-w", lease_seconds=30, tenant_id="default")
        assert c3 is not None and c3["job_id"] == j2["job_id"]
        row2 = db.query(BackgroundJobRecord).filter_by(job_id=uuid.UUID(j2["job_id"])).first()
        assert row2 is not None
        row2.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
        db.commit()

        c4 = distributed_job_service.claim_next_job(db, worker_id="recovery-w", lease_seconds=30, tenant_id="default")
        assert c4 is not None and c4["job_id"] == j2["job_id"]
        res4 = distributed_job_service.execute_claimed_job(db, c4, worker_id="recovery-w")
        assert res4["status"] == "COMPLETED"
    finally:
        db.close()


def test_worker_revalidates_membership_and_blocks_revoked_actor():
    db = next(get_db())
    suffix = uuid.uuid4().hex[:6]
    slug = f"s12-rev-{suffix}"
    uname = f"s12_rev_usr_{suffix}"
    try:
        ensure_user_with_role(db, uname, f"{uname}@bastionx.local", "Sprint12Pass!1", "ANALYST")
        org_service.create_organization(db, slug=slug, name=f"Revoke Org {suffix}", actor_username=uname)
        org_service.add_or_update_member(
            db, org_identifier=slug, username=uname, role_name="ANALYST", actor_username=uname
        )

        job = distributed_job_service.enqueue_job(
            db=db,
            tenant_id=slug,
            job_type="noop_health",
            idempotency_key=f"idem-rev-{suffix}",
            correlation_id="corr-rev",
            actor_username=uname,
            max_attempts=1,
        )
        # Suspend membership before worker processes job
        u = db.query(User).filter_by(username=uname).first()
        assert u is not None
        mem = db.query(OrganizationMembership).filter_by(user_id=u.user_id).first()
        assert mem is not None
        mem.status = "SUSPENDED"
        db.commit()

        claimed = distributed_job_service.claim_next_job(db, worker_id="w-auth", lease_seconds=30, tenant_id=slug)
        assert claimed is not None and claimed["job_id"] == job["job_id"]
        res = distributed_job_service.execute_claimed_job(db, claimed, worker_id="w-auth")
        assert res["status"] == "DEAD_LETTER"
        assert "revoked" in res["error"].lower()
    finally:
        db.close()


def test_outbox_replay_and_broker_tenant_isolation_and_dedup():
    db = next(get_db())
    suffix = uuid.uuid4().hex[:6]
    t_a = f"s12-ta-{suffix}"
    t_b = f"s12-tb-{suffix}"
    try:
        outbox_service.enqueue_event(
            db,
            tenant_id=t_a,
            event_type="incident.created",
            resource_type="incident",
            resource_id="inc-1",
            correlation_id="corr-1",
            payload={"secret_field": "ok"},
            commit=True,
        )
        ev_a = outbox_service.list_events_since(db, tenant_id=t_a)
        ev_b = outbox_service.list_events_since(db, tenant_id=t_b)
        assert len(ev_a) >= 1 and all(e["tenant_id"] == t_a for e in ev_a)
        assert ev_b == []

        # Broker tenant isolation + deduplication + secret stripping
        b = RedisTelemetryBroker(host="127.0.0.1", port=59998)
        loop = asyncio.new_event_loop()
        try:
            asyncio.set_event_loop(loop)
            sub_a = b.register_client(tenant_id=t_a, user_id="u1")
            sub_b = b.register_client(tenant_id=t_b, user_id="u2")
            ev_id = str(uuid.uuid4())
            env = b.build_event_envelope(
                f"tenant.{t_a}.events",
                {"event_id": ev_id, "tenant_id": t_a, "password": "leak", "payload": {"msg": "hello"}},
            )
            assert "password" not in env
            b._fanout_local(env)
            b._fanout_local(env)  # duplicate
            assert sub_a.queue.qsize() == 1
            assert sub_b.queue.qsize() == 0
            assert b.duplicate_events_count >= 1
        finally:
            loop.close()
    finally:
        db.query(TransactionalOutboxRecord).filter(TransactionalOutboxRecord.tenant_id.in_((t_a, t_b))).delete()
        db.commit()
        db.close()
