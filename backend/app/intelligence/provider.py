"""
Provider-Independent Threat Intelligence Abstraction (Sprint 06 / 06.1).
External providers require explicit opt-in (BASTIONX_INTEL_EXTERNAL_ENABLED=true),
never transmit private telemetry by default, and treat all external data as untrusted.
"""

import math
import os
import re
import time
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, Field

VALID_INDICATOR_TYPES = {"ip", "domain", "hash", "technique", "unknown"}
VALID_REPUTATIONS = {"malicious", "suspicious", "benign", "unknown"}
VALID_STATUSES = {"ok", "degraded", "error", "expired"}

_CTRL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")


def _sanitize_text(value: Any, max_len: int = 512) -> str:
    if value is None:
        return ""
    cleaned = _CTRL_CHARS_RE.sub(" ", str(value)).strip()
    return cleaned[:max_len]


def _sanitize_str_list(value: Any, max_items: int = 16, max_len: int = 64) -> List[str]:
    if not isinstance(value, list):
        return []
    out: List[str] = []
    for item in value[:max_items]:
        s = _sanitize_text(item, max_len=max_len)
        if s:
            out.append(s)
    return out


def _parse_iso_dt(value: Any) -> Optional[datetime]:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def _safe_confidence(value: Any) -> Optional[float]:
    if isinstance(value, bool) or value is None:
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return max(0.0, min(1.0, f))


class IntelEnrichmentResult(BaseModel):
    indicator: str
    indicator_type: str  # ip | domain | hash | technique | unknown
    reputation: str  # malicious | suspicious | benign | unknown
    confidence: float = Field(0.0, ge=0.0, le=1.0)
    mitre_techniques: List[str] = Field(default_factory=list)
    threat_actors: List[str] = Field(default_factory=list)
    malware_families: List[str] = Field(default_factory=list)
    source: str
    status: str = "ok"  # ok | degraded | error | expired
    first_seen: Optional[str] = None
    last_seen: Optional[str] = None
    retrieved_at: Optional[str] = None
    expires_at: Optional[str] = None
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
        norm_ind = indicator.strip()
        norm_type = indicator_type.strip().lower()
        key = norm_ind.lower()
        now_iso = datetime.now(timezone.utc).isoformat()
        hit = self._INDICATORS.get(key)
        if not hit:
            return IntelEnrichmentResult(
                indicator=norm_ind,
                indicator_type=norm_type if norm_type in VALID_INDICATOR_TYPES else "unknown",
                reputation="unknown",
                confidence=0.0,
                source="local_dataset",
                status="ok",
                first_seen=now_iso,
                last_seen=now_iso,
                retrieved_at=now_iso,
                detail="No local threat-intelligence match (unknown != safe)",
            )
        return IntelEnrichmentResult(
            indicator=norm_ind,
            indicator_type=str(hit["indicator_type"]),
            reputation=str(hit["reputation"]),
            confidence=float(hit["confidence"]),
            mitre_techniques=list(hit["mitre_techniques"]),
            threat_actors=list(hit["threat_actors"]),
            malware_families=list(hit["malware_families"]),
            source="local_dataset",
            status="ok",
            first_seen="2026-01-01T00:00:00+00:00",
            last_seen=now_iso,
            retrieved_at=now_iso,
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
        cleaned_url = raw_url.strip().rstrip("/")
        parsed = urlparse(cleaned_url) if cleaned_url else None
        if cleaned_url and (not parsed or parsed.scheme not in ("http", "https") or not parsed.netloc):
            self.base_url = ""
            self.enabled = False
        else:
            self.base_url = cleaned_url
        self._api_key = raw_key.strip()
        self.timeout_s = max(0.5, min(30.0, float(timeout_s)))
        self._client = client or httpx.Client(timeout=self.timeout_s)

    def _error_result(
        self, indicator: str, indicator_type: str, reason: str, status: str = "error"
    ) -> IntelEnrichmentResult:
        return IntelEnrichmentResult(
            indicator=indicator,
            indicator_type=indicator_type,
            reputation="unknown",
            confidence=0.0,
            source="external_error",
            status=status,
            retrieved_at=datetime.now(timezone.utc).isoformat(),
            detail=_sanitize_text(reason, 256),
        )

    def lookup(self, indicator: str, indicator_type: str = "ip") -> IntelEnrichmentResult:
        norm_ind = indicator.strip()
        norm_type = indicator_type.strip().lower()
        if not self.enabled or not self.base_url:
            return IntelEnrichmentResult(
                indicator=norm_ind,
                indicator_type=norm_type,
                reputation="unknown",
                confidence=0.0,
                source="external_unconfigured",
                status="degraded",
                retrieved_at=datetime.now(timezone.utc).isoformat(),
                detail="External threat intelligence provider not configured",
            )
        headers = {"Accept": "application/json"}
        if self._api_key:
            headers["X-Api-Key"] = self._api_key
        t0 = time.monotonic()
        try:
            resp = self._client.get(
                f"{self.base_url}/indicators",
                params={"value": norm_ind, "type": norm_type},
                headers=headers,
            )
            if resp.status_code == 429:
                return self._error_result(
                    norm_ind, norm_type, "External provider rate-limited (HTTP 429)", status="degraded"
                )
            resp.raise_for_status()
            data = resp.json()
        except httpx.TimeoutException:
            return self._error_result(norm_ind, norm_type, "External provider request timed out", status="error")
        except httpx.HTTPStatusError as exc:
            return self._error_result(
                norm_ind, norm_type, f"External provider HTTP error ({exc.response.status_code})", status="error"
            )
        except Exception as exc:
            return self._error_result(
                norm_ind, norm_type, f"External lookup failed safely: {type(exc).__name__}", status="error"
            )

        if not isinstance(data, dict) or not data:
            return self._error_result(
                norm_ind, norm_type, "External provider returned empty or non-object JSON", status="error"
            )

        rep = str(data.get("reputation", "")).strip().lower()
        conf = _safe_confidence(data.get("confidence"))
        if rep not in VALID_REPUTATIONS or conf is None:
            return self._error_result(
                norm_ind,
                norm_type,
                "External provider response missing/invalid reputation or confidence",
                status="error",
            )

        now = datetime.now(timezone.utc)
        now_iso = now.isoformat()
        exp_raw = data.get("expires_at")
        if exp_raw is not None:
            exp_dt = _parse_iso_dt(exp_raw)
            if exp_dt is None:
                return self._error_result(
                    norm_ind, norm_type, "External provider returned malformed expires_at", status="error"
                )
            if exp_dt <= now:
                return IntelEnrichmentResult(
                    indicator=norm_ind,
                    indicator_type=norm_type,
                    reputation="unknown",
                    confidence=0.0,
                    source="external_api",
                    status="expired",
                    retrieved_at=now_iso,
                    expires_at=exp_dt.isoformat(),
                    freshness_seconds=round((time.monotonic() - t0), 3),
                    detail="External threat intelligence record expired",
                )

        status = "ok"
        detail_prefix = ""
        for ts_field in ("first_seen", "last_seen"):
            ts_val = data.get(ts_field)
            if ts_val is not None:
                ts_dt = _parse_iso_dt(ts_val)
                if ts_dt is None:
                    return self._error_result(norm_ind, norm_type, f"Malformed timestamp in {ts_field}", status="error")
                if ts_dt > now + timedelta(minutes=5):
                    status = "degraded"
                    detail_prefix = f"Future-dated {ts_field} clamped; "

        return IntelEnrichmentResult(
            indicator=norm_ind,
            indicator_type=norm_type,
            reputation=rep,
            confidence=conf,
            mitre_techniques=_sanitize_str_list(data.get("mitre_techniques")),
            threat_actors=_sanitize_str_list(data.get("threat_actors")),
            malware_families=_sanitize_str_list(data.get("malware_families")),
            source="external_api",
            status=status,
            first_seen=data.get("first_seen") if status == "ok" else now_iso,
            last_seen=data.get("last_seen") if status == "ok" else now_iso,
            retrieved_at=now_iso,
            expires_at=exp_raw if isinstance(exp_raw, str) else None,
            freshness_seconds=round((time.monotonic() - t0), 3),
            detail=_sanitize_text(f"{detail_prefix}{data.get('detail', 'External lookup succeeded')}", 512),
        )

    def health_check(self) -> Dict[str, Any]:
        return {
            "provider": "external_api",
            "enabled": self.enabled,
            "configured": bool(self.base_url),
            "healthy": self.enabled and bool(self.base_url),
        }
