"""
Centralized Redis Coordination Layer (Sprint 12).
Provides pooled Redis connections, bounded retries/timeouts, health checks,
tenant-scoped keys, schema-validated JSON serialization, distributed rate limiting,
shared cache with invalidation, and lease locks with monotonic fencing tokens.
"""

import json
import logging
import os
import re
import socket
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Tuple

from dotenv import load_dotenv
from sqlalchemy.orm import Session

from backend.db.models import DistributedLockRecord

load_dotenv()
logger = logging.getLogger("bastionx.redis")

REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6380"))
REDIS_DB = int(os.getenv("REDIS_DB", "0"))
REDIS_PASSWORD = os.getenv("REDIS_PASSWORD", None)
REDIS_MAX_CONNECTIONS = max(4, int(os.getenv("REDIS_MAX_CONNECTIONS", "32")))
REDIS_SOCKET_TIMEOUT = float(os.getenv("REDIS_SOCKET_TIMEOUT", "1.0"))
REDIS_CONNECT_TIMEOUT = float(os.getenv("REDIS_CONNECT_TIMEOUT", "0.5"))

_SAFE_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")
_SENSITIVE_KEY_WORDS = ("password", "secret", "token", "api_key", "authorization")


class RedisCoordinator:
    """Centralized, tenant-aware Redis coordination client with explicit degraded fallback."""

    def __init__(
        self,
        host: str = REDIS_HOST,
        port: int = REDIS_PORT,
        db: int = REDIS_DB,
        password: Optional[str] = REDIS_PASSWORD,
        max_connections: int = REDIS_MAX_CONNECTIONS,
    ) -> None:
        self.host = host
        self.port = port
        self.db = db
        self.password = password
        self.max_connections = max_connections
        self._pool: Any = None
        self._client: Any = None
        self.degraded_mode: bool = True
        self.last_latency_ms: Optional[float] = None
        self.last_error: Optional[str] = None
        self.cache_hits: int = 0
        self.cache_misses: int = 0
        self.rate_limit_blocked: int = 0
        self.lock_failures: int = 0
        self._connect()

    def _connect(self) -> bool:
        try:
            with socket.create_connection((self.host, self.port), timeout=min(0.25, REDIS_CONNECT_TIMEOUT)):
                pass
            import redis

            self._pool = redis.ConnectionPool(
                host=self.host,
                port=self.port,
                db=self.db,
                password=self.password,
                decode_responses=True,
                max_connections=self.max_connections,
                socket_timeout=REDIS_SOCKET_TIMEOUT,
                socket_connect_timeout=REDIS_CONNECT_TIMEOUT,
                retry_on_timeout=True,
            )
            client = redis.Redis(connection_pool=self._pool)
            t0 = time.perf_counter()
            client.ping()
            self.last_latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            self._client = client
            self.degraded_mode = False
            self.last_error = None
            return True
        except Exception as exc:
            self._client = None
            self.degraded_mode = True
            self.last_error = str(exc)
            return False

    def get_client(self) -> Any:
        if self._client is not None:
            return self._client
        self._connect()
        return self._client

    def health_check(self) -> Dict[str, Any]:
        client = self.get_client()
        if client is None:
            return {
                "connected": False,
                "degraded_mode": True,
                "latency_ms": None,
                "last_error": self.last_error,
                "cache_hits": self.cache_hits,
                "cache_misses": self.cache_misses,
                "rate_limit_blocked": self.rate_limit_blocked,
                "lock_failures": self.lock_failures,
            }
        try:
            t0 = time.perf_counter()
            client.ping()
            self.last_latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            self.degraded_mode = False
            self.last_error = None
            return {
                "connected": True,
                "degraded_mode": False,
                "latency_ms": self.last_latency_ms,
                "pool_max_connections": self.max_connections,
                "cache_hits": self.cache_hits,
                "cache_misses": self.cache_misses,
                "rate_limit_blocked": self.rate_limit_blocked,
                "lock_failures": self.lock_failures,
            }
        except Exception as exc:
            self._client = None
            self.degraded_mode = True
            self.last_error = str(exc)
            return {
                "connected": False,
                "degraded_mode": True,
                "latency_ms": None,
                "last_error": self.last_error,
                "cache_hits": self.cache_hits,
                "cache_misses": self.cache_misses,
                "rate_limit_blocked": self.rate_limit_blocked,
                "lock_failures": self.lock_failures,
            }

    @staticmethod
    def build_key(tenant_id: str, namespace: str, key: str) -> str:
        t = (tenant_id or "default").strip()
        ns = namespace.strip()
        k = key.strip()
        for seg_name, seg in (("tenant_id", t), ("namespace", ns), ("key", k)):
            if not _SAFE_SEGMENT_RE.match(seg):
                raise ValueError(f"Unsafe Redis {seg_name} segment")
            low = seg.lower()
            if any(w in low for w in _SENSITIVE_KEY_WORDS):
                raise ValueError(f"Sensitive word rejected in Redis {seg_name}")
        return f"bastionx:t:{t}:{ns}:{k}"

    def cache_set(
        self, tenant_id: str, namespace: str, key: str, value: Dict[str, Any], ttl_seconds: int = 120
    ) -> bool:
        if not isinstance(value, dict):
            raise ValueError("Cache value must be a JSON object")
        rkey = self.build_key(tenant_id, namespace, key)
        payload = json.dumps({"tenant_id": tenant_id, "data": value})
        client = self.get_client()
        if client is None:
            return False
        try:
            client.setex(rkey, max(1, min(3600, ttl_seconds)), payload)
            return True
        except Exception as exc:
            self.degraded_mode = True
            self.last_error = str(exc)
            return False

    def cache_get(self, tenant_id: str, namespace: str, key: str) -> Optional[Dict[str, Any]]:
        rkey = self.build_key(tenant_id, namespace, key)
        client = self.get_client()
        if client is None:
            self.cache_misses += 1
            return None
        try:
            raw = client.get(rkey)
            if not raw:
                self.cache_misses += 1
                return None
            parsed = json.loads(raw)
            if (
                not isinstance(parsed, dict)
                or parsed.get("tenant_id") != tenant_id
                or not isinstance(parsed.get("data"), dict)
            ):
                self.cache_misses += 1
                return None
            self.cache_hits += 1
            return parsed["data"]
        except Exception:
            self.cache_misses += 1
            return None

    def cache_invalidate(self, tenant_id: str, namespace: str, key: str) -> bool:
        rkey = self.build_key(tenant_id, namespace, key)
        client = self.get_client()
        if client is None:
            return False
        try:
            client.delete(rkey)
            return True
        except Exception:
            return False

    def check_rate_limit(
        self, tenant_id: str, subject: str, limit: int = 60, window_seconds: int = 60
    ) -> Tuple[bool, int, int]:
        """
        Shared fixed-window rate limiter across API instances.
        Returns (allowed, remaining, reset_seconds). Fails open cleanly in degraded Redis mode.
        """
        bucket = int(time.time() // max(1, window_seconds))
        rkey = self.build_key(tenant_id, "ratelimit", f"{subject}:{bucket}")
        client = self.get_client()
        if client is None:
            return True, limit, window_seconds
        try:
            pipe = client.pipeline()
            pipe.incr(rkey, 1)
            pipe.expire(rkey, max(1, window_seconds) + 2)
            count, _ = pipe.execute()
            remaining = max(0, limit - int(count))
            allowed = int(count) <= limit
            if not allowed:
                self.rate_limit_blocked += 1
            return allowed, remaining, window_seconds
        except Exception:
            return True, limit, window_seconds

    def acquire_fenced_lock(
        self,
        db: Session,
        lock_name: str,
        owner_id: str,
        ttl_seconds: int = 30,
    ) -> Optional[int]:
        """
        Acquires a distributed lock with a monotonic PostgreSQL fencing token and optional Redis lease.
        Returns the integer fencing_token on success, or None if already held by another active owner.
        """
        now = datetime.now(timezone.utc)
        expires = now + timedelta(seconds=max(5, min(300, ttl_seconds)))
        norm_name = lock_name.strip()[:128]
        client = self.get_client()

        # Optional fast-path Redis lease check (never authoritative on its own)
        if client is not None:
            try:
                rkey = self.build_key("global", "lock", norm_name)
                acquired = client.set(rkey, owner_id, nx=True, ex=max(5, min(300, ttl_seconds)))
                if not acquired:
                    current = client.get(rkey)
                    if current and current != owner_id:
                        self.lock_failures += 1
                        return None
            except Exception:
                pass

        # Authoritative PostgreSQL row-locked fencing token
        q = db.query(DistributedLockRecord).filter_by(lock_name=norm_name)
        if db.bind and db.bind.dialect.name == "postgresql":
            q = q.with_for_update()
        row = q.first()
        if row is None:
            row = DistributedLockRecord(
                lock_name=norm_name,
                owner_id=owner_id,
                fencing_token=1,
                lease_expires_at=expires,
                updated_at=now,
            )
            db.add(row)
            db.commit()
            return 1

        exp = row.lease_expires_at if row.lease_expires_at.tzinfo else row.lease_expires_at.replace(tzinfo=timezone.utc)
        if row.owner_id != owner_id and exp > now:
            self.lock_failures += 1
            return None

        row.owner_id = owner_id
        row.fencing_token = int(row.fencing_token) + 1
        row.lease_expires_at = expires
        row.updated_at = now
        db.commit()
        return row.fencing_token

    def validate_fencing_token(self, db: Session, lock_name: str, owner_id: str, fencing_token: int) -> bool:
        row = db.query(DistributedLockRecord).filter_by(lock_name=lock_name.strip()[:128]).first()
        if not row:
            return False
        now = datetime.now(timezone.utc)
        exp = row.lease_expires_at if row.lease_expires_at.tzinfo else row.lease_expires_at.replace(tzinfo=timezone.utc)
        return row.owner_id == owner_id and int(row.fencing_token) == int(fencing_token) and exp > now

    def release_fenced_lock(self, db: Session, lock_name: str, owner_id: str, fencing_token: int) -> bool:
        norm_name = lock_name.strip()[:128]
        row = db.query(DistributedLockRecord).filter_by(lock_name=norm_name).first()
        if not row or row.owner_id != owner_id or int(row.fencing_token) != int(fencing_token):
            return False
        row.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        row.updated_at = datetime.now(timezone.utc)
        db.commit()
        client = self.get_client()
        if client is not None:
            try:
                rkey = self.build_key("global", "lock", norm_name)
                if client.get(rkey) == owner_id:
                    client.delete(rkey)
            except Exception:
                pass
        return True


redis_coordinator = RedisCoordinator()
