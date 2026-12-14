# Dependency & Supply-Chain Audit

## Scanner Execution & Honest Limitations

1. **Frontend (`npm audit`):**
   - `npm audit --omit=dev` (9 production dependencies): **0 vulnerabilities** (`info: 0, low: 0, moderate: 0, high: 0, critical: 0`).
   - `npm audit` (including 384 `devDependencies`): **6 vulnerabilities** (3 moderate, 1 high, 2 critical, including `@vitest/mocker`). These are test/dev-only packages not shipped in the Vite production bundle (`frontend/dist/`).
2. **Backend (`pip` / `bandit` / `pip-audit`):**
   - `bandit` and `pip-audit` are **not installed** in the local `.venv` (explicitly reported; remote CI executes `Lightweight Security Audits`).
3. **Secret Scan:**
   - Regex scan across `backend/app/**/*.py` for hardcoded API keys/tokens/default passwords (`sk-...`, `AIza...`, `postgrespassword`) returned **0 matches**.
4. **Static Analysis:**
   - `ruff check` and `mypy --ignore-missing-imports` passed with 0 errors.
