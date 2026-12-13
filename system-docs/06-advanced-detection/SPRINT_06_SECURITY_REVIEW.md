# Sprint 06 — Security Review

**Date:** 2026-12-14
**Scope:** AEGIS Extended Detection & Risk Scoring, Threat Intelligence Service, Domain C AI Context Enrichment, RBAC Routes (`/api/v1/intelligence/*`, `/api/v1/aegis/incidents/*`), and Frontend Integration.

---

## 1. Security Boundaries Verified

| Boundary | Requirement | Verification |
|---|---|---|
| **Authentication & RBAC** | All `/api/v1/intelligence/*` and `/api/v1/aegis/incidents/*` routes must require authenticated JWT and appropriate RBAC roles (`viewer`, `operator`, `admin`). | `routes_intelligence.py` uses `require_viewer` for read endpoints (`/lookup`, `/health`, `/rules`, `/metrics`, `/mitre-coverage`, `/incidents/chain/{source_id}`) and `require_operator` for state-mutating endpoints (`/rules/{rule_id}/toggle`, `/cache/invalidate`, `/incidents/{id}/status`). |
| **Threat Intel SSRF & Input Validation** | IOC lookups must sanitize indicator types, reject malformed inputs, and enforce timeouts/disabled-by-default external providers. | `ThreatIntelligenceService.lookup()` restricts `indicator_type` to `{"ip", "domain", "hash", "url", "unknown"}` (400 HTTP error on invalid types), strips whitespace, and uses `ConfiguredExternalIntelProvider` only when `BASTIONX_INTEL_EXTERNAL_ENABLED=true` with explicit `timeout_seconds=3.0` and `http`/`https` URL validation. |
| **Prompt Injection Defense** | Threat-intelligence descriptions, IOC tags, and risk explanations injected into Domain C prompts must remain fenced inside untrusted telemetry data. | `context_builder.py` attaches `risk_score` and `intel_enrichment` inside `ScopedSecurityContext`, and `prompt_builder.py` serializes all telemetry, detection events, and enrichment strictly inside `<UNTRUSTED_TELEMETRY_DATA>` XML fences. |
| **DDPS & Human Approval Invariants** | Higher risk scores (`P1_CRITICAL`) or malicious threat intel must never auto-bypass DDPS Ω1–Ω5 or Human Approval gates. | `DefenseStateMachine` continues to route all non-exempt proposed actions through DDPS validation and `ActionApproval` pending/approved checks; risk scoring only prioritizes incident review order. |
| **Secret Hygiene** | External threat-intel keys (if configured) and Gemini API keys must never appear in API responses, cache keys, audit logs, or UI state. | `ThreatIntelHealth` reports only provider name, availability status, and cache statistics; no credentials are serialized or logged. |

---

## 2. Residual Risks & Mitigations

1. **In-memory + Redis Cache Poisoning:** Mitigated by keying cache strictly on normalized `bastionx:intel:<type>:<indicator>` with bounded TTL (`300s` default) and operator-only `/api/v1/intelligence/cache/invalidate`.
2. **Rule Toggle Abuse:** Disabling critical detection rules (`AEGIS-RULE-T1611` container escape) is restricted to `operator` / `admin` roles and recorded in an immutable rule-toggle audit log (`get_rule_audit_log()`).
