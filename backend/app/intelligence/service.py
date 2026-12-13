"""
Threat Intelligence Service coordinating cache -> local/configured provider lookup
with latency instrumentation and safe fallback.
"""

import time
from typing import Any, Dict, Optional

from backend.app.intelligence.cache import ThreatIntelCache
from backend.app.intelligence.provider import (
    ConfiguredExternalIntelProvider,
    IntelEnrichmentResult,
    LocalDatasetIntelProvider,
    ThreatIntelProvider,
)


class ThreatIntelligenceService:
    def __init__(
        self,
        local_provider: Optional[ThreatIntelProvider] = None,
        external_provider: Optional[ConfiguredExternalIntelProvider] = None,
        cache: Optional[ThreatIntelCache] = None,
    ) -> None:
        self.local_provider = local_provider or LocalDatasetIntelProvider()
        self.external_provider = external_provider or ConfiguredExternalIntelProvider()
        self.cache = cache or ThreatIntelCache()
        self._last_latency_ms = 0.0

    def lookup(self, indicator: str, indicator_type: str = "ip", bypass_cache: bool = False) -> IntelEnrichmentResult:
        t0 = time.monotonic()
        if not bypass_cache:
            cached = self.cache.get(indicator, indicator_type)
            if cached is not None:
                self._last_latency_ms = round((time.monotonic() - t0) * 1000.0, 3)
                return cached

        res = self.local_provider.lookup(indicator, indicator_type)
        if res.reputation == "unknown" and self.external_provider.enabled:
            ext = self.external_provider.lookup(indicator, indicator_type)
            if ext.reputation != "unknown" or ext.source == "external_error":
                res = ext

        self.cache.set(res)
        self._last_latency_ms = round((time.monotonic() - t0) * 1000.0, 3)
        return res

    def health(self) -> Dict[str, Any]:
        return {
            "local_provider": self.local_provider.health_check(),
            "external_provider": self.external_provider.health_check(),
            "cache": self.cache.stats(),
            "last_lookup_latency_ms": self._last_latency_ms,
        }


intel_service = ThreatIntelligenceService()
