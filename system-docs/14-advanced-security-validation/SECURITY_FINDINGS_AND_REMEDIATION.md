# Security Findings & Remediation Log

| ID | Severity | Component | Finding | Remediation & Verification | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **S13-01** | **High** | `backend/app/auth/security.py` | `decode_access_token` verified HMAC-SHA256 signature & `exp`, but did not explicitly enforce `header.get("alg") == "HS256"` and `header.get("typ") == "JWT"` | Added explicit header `alg` and `typ` check; verified `alg: none` token rejected (`401`) in `test_jwt_algorithm_pinning_and_tampering_rejected` | **FIXED** |
| **S13-02** | **Medium** | `backend/app/main.py` | `POST /api/v1/auth/login` lacked distributed brute-force rate limiting | Added Redis distributed rate limit (`BASTIONX_LOGIN_RATE_LIMIT`, default `120`/60s per IP, `429` + `Retry-After`) | **FIXED** |
| **S13-03** | **Medium** | `backend/app/main.py` | Middleware lacked an upper bound on `Content-Length`, permitting oversized request bodies | Added `BASTIONX_MAX_BODY_BYTES` (`2097152` = 2 MB) returning `413 Payload Too Large` and `400` on invalid `Content-Length` | **FIXED** |
| **S13-04** | **Low (Dev-Only)** | `frontend/package-lock.json` | `npm audit` reports 6 devDependency vulnerabilities (including `@vitest/mocker`); `npm audit --omit=dev` reports `0` | Documented as dev/test-only; not shipped in production bundle | **ACCEPTED (Dev-only)** |
| **S13-05** | **Informational** | Local `.venv` | `bandit` and `pip-audit` CLIs are not installed in local `.venv` | Covered remotely by CI `Lightweight Security Audits` | **DOCUMENTED** |
