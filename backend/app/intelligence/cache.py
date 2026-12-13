"""
Bounded Threat Intelligence Cache backed by Redis (when connected) with
in-memory OrderedDict LRU fallback (TTL-enforced, provider-scope isolated).
"""

import json
import threading
import time
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple

from backend.app.intelligence.provider import IntelEnrichmentResult
from backend.app.telemetry.redis_broker import broker


class ThreatIntelCache:
    def __init__(self, ttl_seconds: int = 300, max_entries: int = 512, scope: str = "default") -> None:
        self.ttl_seconds = max(1, int(ttl_seconds))
        self.max_entries = max(1, int(max_entries))
        self.scope = scope.strip() or "default"
        self._lock = threading.Lock()
        self._local: "OrderedDict[str, Tuple[float, IntelEnrichmentResult]]" = OrderedDict()
        self.hits = 0
        self.misses = 0
        self.evictions = 0
        self.redis_errors = 0

    def _cache_key(self, indicator: str, indicator_type: str, scope: Optional[str] = None) -> str:
        eff_scope = (scope or self.scope).strip().lower()
        return f"bastionx:intel:{eff_scope}:{indicator_type.strip().lower()}:{indicator.strip().lower()}"

    def _is_expired(self, res: IntelEnrichmentResult) -> bool:
        if res.expires_at:
            try:
                exp = datetime.fromisoformat(res.expires_at.replace("Z", "+00:00"))
                if exp.tzinfo is None:
                    exp = exp.replace(tzinfo=timezone.utc)
                if exp <= datetime.now(timezone.utc):
                    return True
            except ValueError:
                return True
        return False

    def get(self, indicator: str, indicator_type: str, scope: Optional[str] = None) -> Optional[IntelEnrichmentResult]:
        key = self._cache_key(indicator, indicator_type, scope=scope)
        now = time.monotonic()

        if broker.is_connected and broker.client is not None:
            try:
                raw = broker.client.get(key)
                if raw:
                    data = json.loads(raw)
                    res = IntelEnrichmentResult(**data)
                    if self._is_expired(res):
                        broker.client.delete(key)
                    else:
                        res.cached = True
                        if res.retrieved_at:
                            try:
                                rdt = datetime.fromisoformat(res.retrieved_at.replace("Z", "+00:00"))
                                if rdt.tzinfo is None:
                                    rdt = rdt.replace(tzinfo=timezone.utc)
                                res.freshness_seconds = round(
                                    max(0.0, (datetime.now(timezone.utc) - rdt).total_seconds()), 3
                                )
                            except ValueError:
                                pass
                        with self._lock:
                            self.hits += 1
                        return res
            except Exception:
                with self._lock:
                    self.redis_errors += 1

        with self._lock:
            entry = self._local.get(key)
            if entry is not None:
                stored_at, val = entry
                age = now - stored_at
                if age <= self.ttl_seconds and not self._is_expired(val):
                    self._local.move_to_end(key)
                    self.hits += 1
                    cloned = val.model_copy(update={"cached": True, "freshness_seconds": round(age, 3)})
                    return cloned
                del self._local[key]
            self.misses += 1
            return None

    def set(self, result: IntelEnrichmentResult, scope: Optional[str] = None) -> None:
        key = self._cache_key(result.indicator, result.indicator_type, scope=scope)
        if broker.is_connected and broker.client is not None:
            try:
                broker.client.setex(key, self.ttl_seconds, result.model_dump_json())
            except Exception:
                with self._lock:
                    self.redis_errors += 1

        with self._lock:
            self._local[key] = (time.monotonic(), result.model_copy())
            self._local.move_to_end(key)
            while len(self._local) > self.max_entries:
                self._local.popitem(last=False)
                self.evictions += 1

    def invalidate(self, indicator: str, indicator_type: str, scope: Optional[str] = None) -> bool:
        key = self._cache_key(indicator, indicator_type, scope=scope)
        removed = False
        if broker.is_connected and broker.client is not None:
            try:
                removed = bool(broker.client.delete(key))
            except Exception:
                with self._lock:
                    self.redis_errors += 1
        with self._lock:
            if key in self._local:
                del self._local[key]
                removed = True
        return removed

    def stats(self) -> Dict[str, Any]:
        with self._lock:
            total = self.hits + self.misses
            redis_up = bool(broker.is_connected and broker.client is not None)
            return {
                "hits": self.hits,
                "misses": self.misses,
                "evictions": self.evictions,
                "hit_rate": round(self.hits / total, 4) if total else 0.0,
                "local_entries": len(self._local),
                "max_entries": self.max_entries,
                "ttl_seconds": self.ttl_seconds,
                "redis_backed": redis_up,
                "redis_errors": self.redis_errors,
                "degraded": not redis_up or self.redis_errors > 0,
            }
