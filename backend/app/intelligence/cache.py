"""
Bounded Threat Intelligence Cache backed by Redis (when connected) with
in-memory OrderedDict LRU fallback (maxlen=512, TTL-enforced).
"""

import json
import threading
import time
from collections import OrderedDict
from typing import Any, Dict, Optional, Tuple

from backend.app.intelligence.provider import IntelEnrichmentResult
from backend.app.telemetry.redis_broker import broker


class ThreatIntelCache:
    def __init__(self, ttl_seconds: int = 300, max_entries: int = 512) -> None:
        self.ttl_seconds = max(1, int(ttl_seconds))
        self.max_entries = max(8, int(max_entries))
        self._lock = threading.Lock()
        self._local: "OrderedDict[str, Tuple[float, IntelEnrichmentResult]]" = OrderedDict()
        self.hits = 0
        self.misses = 0

    def _cache_key(self, indicator: str, indicator_type: str) -> str:
        return f"bastionx:intel:{indicator_type}:{indicator.strip().lower()}"

    def get(self, indicator: str, indicator_type: str) -> Optional[IntelEnrichmentResult]:
        key = self._cache_key(indicator, indicator_type)
        now = time.monotonic()

        if broker.is_connected and broker.client is not None:
            try:
                raw = broker.client.get(key)
                if raw:
                    data = json.loads(raw)
                    res = IntelEnrichmentResult(**data)
                    res.cached = True
                    with self._lock:
                        self.hits += 1
                    return res
            except Exception:
                pass

        with self._lock:
            entry = self._local.get(key)
            if entry is not None:
                stored_at, val = entry
                age = now - stored_at
                if age <= self.ttl_seconds:
                    self._local.move_to_end(key)
                    self.hits += 1
                    cloned = val.model_copy(update={"cached": True, "freshness_seconds": round(age, 3)})
                    return cloned
                del self._local[key]
            self.misses += 1
            return None

    def set(self, result: IntelEnrichmentResult) -> None:
        key = self._cache_key(result.indicator, result.indicator_type)
        if broker.is_connected and broker.client is not None:
            try:
                broker.client.setex(key, self.ttl_seconds, result.model_dump_json())
            except Exception:
                pass

        with self._lock:
            self._local[key] = (time.monotonic(), result.model_copy())
            self._local.move_to_end(key)
            while len(self._local) > self.max_entries:
                self._local.popitem(last=False)

    def invalidate(self, indicator: str, indicator_type: str) -> bool:
        key = self._cache_key(indicator, indicator_type)
        removed = False
        if broker.is_connected and broker.client is not None:
            try:
                removed = bool(broker.client.delete(key))
            except Exception:
                pass
        with self._lock:
            if key in self._local:
                del self._local[key]
                removed = True
        return removed

    def stats(self) -> Dict[str, Any]:
        with self._lock:
            total = self.hits + self.misses
            return {
                "hits": self.hits,
                "misses": self.misses,
                "hit_rate": round(self.hits / total, 4) if total else 0.0,
                "local_entries": len(self._local),
                "max_entries": self.max_entries,
                "ttl_seconds": self.ttl_seconds,
                "redis_backed": bool(broker.is_connected and broker.client is not None),
            }
