"""
Provider-Independent Threat Intelligence Abstraction (Sprint 06 Phase 4).
External providers require explicit opt-in (BASTIONX_INTEL_EXTERNAL_ENABLED=true),
never transmit private telemetry by default, and treat all external data as untrusted.
"""

import os
import time
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx
from pydantic import BaseModel, Field


class IntelEnrichmentResult(BaseModel):
    indicator: str
    indicator_type: str  # ip | domain | hash | technique | unknown
    reputation: str  # malicious | suspicious | benign | unknown
    confidence: float = Field(0.0, ge=0.0, le=1.0)
    mitre_techniques: List[str] = Field(default_factory=list)
    threat_actors: List[str] = Field(default_factory=list)
    malware_families: List[str] = Field(default_factory=list)
    source: str
    first_seen: Optional[str] = None
    last_seen: Optional[str] = None
    cached: bool = False
    freshness_seconds: float = 0.0
    detail: str = ""


class ThreatIntelProvider(ABC):
    @abstractmethod
    def lookup(self, indicator: str, indicator_type: str = "ip") -> IntelEnrichmentResult:
        """Look up an indicator without transmitting private telemetry."""

    @abstractmethod
    def health_check(self) -> Dict[str, Any]:
        """Return sanitized provider health metadata."""


class LocalDatasetIntelProvider(ThreatIntelProvider):
    """Curated local synthetic threat-intelligence dataset (zero external network calls)."""

    _INDICATORS: Dict[str, Dict[str, Any]] = {
        "198.51.100.42": {
            "indicator_type": "ip",
            "reputation": "malicious",
            "confidence": 0.91,
            "mitre_techniques": ["T1110", "T1078"],
            "threat_actors": ["SYNTH-BRUTE-GROUP"],
            "malware_families": ["CredentialStuffer"],
            "detail": "Synthetic brute-force & credential stuffing source",
        },
        "203.0.113.99": {
            "indicator_type": "ip",
            "reputation": "malicious",
            "confidence": 0.94,
            "mitre_techniques": ["T1190", "T1048"],
            "threat_actors": ["SYNTH-EXPLOIT-CLUSTER"],
            "malware_families": ["WebShellDropper"],
            "detail": "Synthetic public-facing exploit & exfiltration C2",
        },
        "exfil.synth-c2.invalid": {
            "indicator_type": "domain",
            "reputation": "malicious",
            "confidence": 0.89,
            "mitre_techniques": ["T1048"],
            "threat_actors": ["SYNTH-EXFIL-OP"],
            "malware_families": ["AltProtoExfil"],
            "detail": "Synthetic alternative-protocol exfiltration destination",
        },
        "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855": {
            "indicator_type": "hash",
            "reputation": "suspicious",
            "confidence": 0.70,
            "mitre_techniques": ["T1611"],
            "threat_actors": [],
            "malware_families": ["ContainerProbe"],
            "detail": "Synthetic empty/probe artifact hash",
        },
    }

    def lookup(self, indicator: str, indicator_type: str = "ip") -> IntelEnrichmentResult:
        key = indicator.strip().lower()
        now_iso = datetime.now(timezone.utc).isoformat()
        hit = self._INDICATORS.get(key)
        if not hit:
            return IntelEnrichmentResult(
                indicator=indicator.strip(),
                indicator_type=indicator_type,
                reputation="unknown",
                confidence=0.0,
                source="local_dataset",
                first_seen=now_iso,
                last_seen=now_iso,
                detail="No local threat-intelligence match (unknown != safe)",
            )
        return IntelEnrichmentResult(
            indicator=indicator.strip(),
            indicator_type=str(hit["indicator_type"]),
            reputation=str(hit["reputation"]),
            confidence=float(hit["confidence"]),
            mitre_techniques=list(hit["mitre_techniques"]),
            threat_actors=list(hit["threat_actors"]),
            malware_families=list(hit["malware_families"]),
            source="local_dataset",
            first_seen="2026-01-01T00:00:00+00:00",
            last_seen=now_iso,
            detail=str(hit["detail"]),
        )

    def health_check(self) -> Dict[str, Any]:
        return {
            "provider": "local_dataset",
            "healthy": True,
            "mode": "LOCAL_OFFLINE",
            "indicator_count": len(self._INDICATORS),
        }


class ConfiguredExternalIntelProvider(ThreatIntelProvider):
    """
    Opt-in external STIX/TAXII or HTTP threat-intel adapter.
    Disabled by default unless BASTIONX_INTEL_EXTERNAL_ENABLED=true and URL configured.
    """

    def __init__(
        self,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        timeout_s: float = 5.0,
        client: Optional[httpx.Client] = None,
    ) -> None:
        self.enabled = (os.getenv("BASTIONX_INTEL_EXTERNAL_ENABLED", "false").strip().lower() == "true") or bool(
            base_url
        )
        raw_url = base_url if base_url is not None else (os.getenv("BASTIONX_INTEL_BASE_URL") or "")
        raw_key = api_key if api_key is not None else (os.getenv("BASTIONX_INTEL_API_KEY") or "")
        self.base_url = raw_url.strip().rstrip("/")
        self._api_key = raw_key.strip()
        self.timeout_s = max(1.0, float(timeout_s))
        self._client = client or httpx.Client(timeout=self.timeout_s)

    def lookup(self, indicator: str, indicator_type: str = "ip") -> IntelEnrichmentResult:
        if not self.enabled or not self.base_url:
            return IntelEnrichmentResult(
                indicator=indicator.strip(),
                indicator_type=indicator_type,
                reputation="unknown",
                confidence=0.0,
                source="external_unconfigured",
                detail="External threat intelligence provider not configured",
            )
        headers = {"Accept": "application/json"}
        if self._api_key:
            headers["X-Api-Key"] = self._api_key
        t0 = time.monotonic()
        try:
            resp = self._client.get(
                f"{self.base_url}/indicators",
                params={"value": indicator.strip(), "type": indicator_type},
                headers=headers,
            )
            resp.raise_for_status()
            data = resp.json()
            return IntelEnrichmentResult(
                indicator=indicator.strip(),
                indicator_type=indicator_type,
                reputation=str(data.get("reputation", "unknown")),
                confidence=max(0.0, min(1.0, float(data.get("confidence", 0.0)))),
                mitre_techniques=[str(t) for t in data.get("mitre_techniques", [])],
                threat_actors=[str(a) for a in data.get("threat_actors", [])],
                malware_families=[str(m) for m in data.get("malware_families", [])],
                source="external_api",
                first_seen=data.get("first_seen"),
                last_seen=data.get("last_seen"),
                freshness_seconds=round((time.monotonic() - t0), 3),
                detail=str(data.get("detail", "External lookup succeeded")),
            )
        except Exception as exc:
            return IntelEnrichmentResult(
                indicator=indicator.strip(),
                indicator_type=indicator_type,
                reputation="unknown",
                confidence=0.0,
                source="external_error",
                detail=f"External lookup failed safely: {type(exc).__name__}",
            )

    def health_check(self) -> Dict[str, Any]:
        return {
            "provider": "external_api",
            "enabled": self.enabled,
            "configured": bool(self.base_url),
            "healthy": self.enabled and bool(self.base_url),
        }
