"""
Threat Intelligence Service coordinating cache -> local/configured provider lookup
with input validation, conflict transparency, and safe fallback.
"""

import time
from typing import Any, Dict, Optional

from backend.app.intelligence.cache import ThreatIntelCache
from backend.app.intelligence.provider import (
    VALID_INDICATOR_TYPES,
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

    def lookup(
        self,
        indicator: str,
        indicator_type: str = "ip",
        bypass_cache: bool = False,
        scope: Optional[str] = None,
    ) -> IntelEnrichmentResult:
        norm_ind = (indicator or "").strip()
        if not norm_ind or len(norm_ind) > 512:
            raise ValueError("Indicator must be 1..512 non-whitespace characters")
        norm_type = (indicator_type or "").strip().lower()
        if norm_type not in VALID_INDICATOR_TYPES:
            raise ValueError(
                f"Unsupported indicator_type '{indicator_type}'. Must be one of {sorted(VALID_INDICATOR_TYPES)}"
            )

        t0 = time.monotonic()
        if not bypass_cache:
            cached = self.cache.get(norm_ind, norm_type, scope=scope)
            if cached is not None:
                self._last_latency_ms = round((time.monotonic() - t0) * 1000.0, 3)
                return cached

        res = self.local_provider.lookup(norm_ind, norm_type)
        if self.external_provider.enabled:
            ext = self.external_provider.lookup(norm_ind, norm_type)
            if res.reputation == "unknown":
                if ext.reputation != "unknown" or ext.status in ("error", "degraded", "expired"):
                    res = ext
            elif ext.reputation != "unknown" and ext.reputation != res.reputation and ext.status == "ok":
                # Conflicting authoritative sources: preserve transparency instead of silent override
                merged_techniques = list(dict.fromkeys(res.mitre_techniques + ext.mitre_techniques))
                res = res.model_copy(
                    update={
                        "status": "degraded",
                        "source": f"{res.source}+{ext.source}",
                        "mitre_techniques": merged_techniques,
                        "detail": (
                            f"Conflicting intelligence: {res.source}={res.reputation}({res.confidence}) "
                            f"vs {ext.source}={ext.reputation}({ext.confidence}); {res.detail}"
                        )[:512],
                    }
                )

        # Do not cache transient error/degraded/expired responses as valid intelligence
        if res.status == "ok":
            self.cache.set(res, scope=scope)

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
