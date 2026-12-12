# Security & Trust Boundaries

**Status:** `PARTIALLY IMPLEMENTED` (Local prototype security posture; not hardened for untrusted network exposure)

## Current Controls & Verified Gaps
- **Authentication & RBAC:** `NOT IMPLEMENTED` — `User`, `Role`, `UserRole` tables exist and `seed.py` inserts `admin` with literal `password_hash="sha256$hashed_admin_password"`, but zero login, JWT/session, or RBAC checks exist on any endpoint.
- **CORS:** `backend/app/main.py` configures `allow_origins=["*"]` with `allow_credentials=True`.
- **Model Serialization:** `PPOAgent.load_checkpoint()` (`backend/app/rl/ppo_agent.py`) calls `torch.load(...)` without `weights_only=True` (pickle deserialization risk on untrusted checkpoints).
- **Secrets:** `.env` is gitignored; `.env.example` provides safe placeholders. CI uses zero secrets.
- **Security Scanning in CI:** `.github/workflows/ci.yml` includes a `security` job running `bandit -r backend/app backend/db -ll`, `pip-audit`, and `npm audit --audit-level=high`.

**Related:** [system-context.mmd](../01-architecture/diagrams/system-context.mmd), [06_SECURITY_AND_RELIABILITY_AUDIT.md](../14-audits-and-reports/audit-reports/06_SECURITY_AND_RELIABILITY_AUDIT.md)
