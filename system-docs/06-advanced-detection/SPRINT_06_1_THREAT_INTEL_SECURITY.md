# Sprint 06.1 — Threat Intelligence Security Assurance

**Date:** 2026-12-14

## 1. Provider Validation Matrix (14 Cases Verified)

Executed in `backend/tests/unit/test_sprint_06_1_assurance.py::test_provider_validation_all_14_cases`:

1. **Valid positive indicator (`198.51.100.42`):** `reputation="malicious"`, `status="ok"`, `confidence=0.91`.
2. **Valid negative indicator (`192.0.2.250`):** `reputation="unknown"`, `status="ok"`, `confidence=0.0` (`unknown != safe`).
3. **Malformed JSON:** Returns `status="error"`, `reputation="unknown"`, `confidence=0.0`.
4. **Missing required fields:** Returns `status="error"`, never fabricates positive match.
5. **Invalid indicator type (`cidr_invalid`):** Raises `ValueError` in service; HTTP `400` in `/api/v1/intelligence/lookup`.
6. **Invalid indicator value (empty / >512 chars):** Raises `ValueError` in service; HTTP `400`/`422` in API.
7. **Expired intelligence (`expires_at` in past):** Returns `status="expired"`, `reputation="unknown"`, `confidence=0.0`.
8. **Future-dated intelligence (`first_seen` > 5m ahead):** Clamped to `now`, `status="degraded"`.
9. **Provider timeout (`httpx.ReadTimeout`):** Returns `status="error"`, `source="external_error"`, never cached.
10. **HTTP 429 rate limit:** Single bounded request (no retry storm), `status="degraded"`, `reputation="unknown"`.
11. **HTTP 500 server error:** Returns `status="error"`, `reputation="unknown"`, never cached.
12. **Invalid provider response (`[]`, unknown reputation enum, `NaN` confidence):** Rejected with `status="error"`.
13. **Empty JSON `{}`:** Rejected with `status="error"`.
14. **Conflicting sources (`local_dataset=malicious` vs `external_api=benign`):** Returns `status="degraded"` with combined attribution (`local_dataset+external_api`) and conflict note.

## 2. Trust, Fencing & Cache Isolation

- Prompt-injection payloads inside `intel_enrichment` are strictly fenced inside `<UNTRUSTED_TELEMETRY_DATA>` and scanned by `scan_prompt_injections()`.
- Transient provider errors (`status != "ok"`) are never written into `ThreatIntelCache`.
- `ThreatIntelCache` isolates keys by `scope` (`bastionx:intel:<scope>:<type>:<indicator>`), enforces `expires_at` on both Redis and LRU hits, tracks `redis_errors` and `evictions`, and preserves thread safety under concurrent lookups.
