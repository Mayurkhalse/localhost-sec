# API Security Assessment

## OWASP API Security Controls Verified

1. **Broken Object / Function Level Authorization:** All `/api/v1/*` routes (except public `/health/live`, `/health/ready`, `/auth/login`, `/auth/register`) enforce `require_permission(...)` and tenant ownership checks.
2. **Request Size & Abuse Protection (Remediated):**
   - *Gap Identified:* No `Content-Length` upper bound existed in middleware.
   - *Remediation:* Added `BASTIONX_MAX_BODY_BYTES` (`2097152` bytes = 2 MB) guard in `backend/app/main.py` returning HTTP `413 Payload Too Large`, plus `400` on invalid `Content-Length` headers.
3. **Input Validation & Error Handling:**
   - Malformed JSON returns `422` (`test_oversized_body_login_rate_limit_and_validation_hardening`).
   - Invalid UUIDs return `400`/`422` without unhandled `500` tracebacks.
   - Malformed `X-Organization-ID` (`bad/tenant/../password`) fails closed with `403`/`404`, never `500`.
4. **Pagination Bounds:** List endpoints enforce `Query(..., ge=1, le=100)` or `le=200`.
