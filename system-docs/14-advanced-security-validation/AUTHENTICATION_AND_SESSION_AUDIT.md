# Authentication & Session Security Audit

## Findings & Verification (`backend/app/auth/security.py`, `backend/app/api/routes_auth.py`)

- **Password Hashing:** `pbkdf2_sha256` with 16-byte random salt and `200,000` iterations, verified via `hmac.compare_digest`.
- **JWT Verification & Algorithm Pinning (Remediated):**
  - *Gap Identified:* `decode_access_token` verified HMAC-SHA256 signature and `exp`, but did not explicitly check the decoded JWT header `alg` and `typ` fields.
  - *Remediation:* Added explicit `header.get("alg") == "HS256" and header.get("typ") == "JWT"` validation in `decode_access_token`.
  - *Regression Test:* `test_jwt_algorithm_pinning_and_tampering_rejected` crafts an `alg: none` token signed with the active key and verifies HTTP `401`.
- **Login Abuse Protection (Remediated):**
  - *Gap Identified:* `POST /api/v1/auth/login` lacked distributed rate limiting.
  - *Remediation:* Added distributed Redis rate limiting on `POST /api/v1/auth/login` (`BASTIONX_LOGIN_RATE_LIMIT`, default `120`/60s per client IP).
- **Session & Membership Revocation:** `get_current_user` and `_authorize_ws` query `User.is_active` and `OrganizationMembership.status == "ACTIVE"` on every request/connection; suspended memberships immediately receive `403`.
