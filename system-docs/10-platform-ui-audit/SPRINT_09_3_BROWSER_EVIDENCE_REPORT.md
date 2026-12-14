# Sprint 09.3 — Browser Evidence Report

## 1. Live Chromium Acceptance Audit (`http://127.0.0.1:8017/`)
- **Unauthenticated Initial Load:**
  - `consoleErrors`: `[]` (`0` errors)
  - `has401`: `false`, `has404`: `false`
  - `emptyState`: `true` (`data-testid="simulation-empty-state"`)
  - `noBenchmark`: `true` (`data-testid="no-benchmark-results"`)
  - `apiDocsStatus`: `200` (`GET /docs`)
- **Domain B Cyber Range:** Created `s93-range-cgxg`, verified visible, stopped, and deleted cleanly.
- **Domain C Live Gemma 4 Inference (`POST /api/v1/ai/reason`):**
  - `status`: `200`
  - `durationMs`: `84,619 ms` (`84.62s`)
  - `origin`: `AI_INFERENCE`
  - `operatingState`: `ONLINE`
  - `model`: `gemma-4-26b-a4b-it`
- **Accessibility & Mobile Viewport (`390x844`):**
  - `WorkspaceSettingsModal` `role="dialog"` visible (`true`), closes on `Escape` (`true`).
  - `mobileOverflow`: `false`.

## 2. Playwright E2E Regression (`10 passed` in `8.4s`)
All 10 specs passed against live server (`http://127.0.0.1:8018/`):
`ai-reasoning`, `cyber-range`, `dashboard` (x2), `defense-response`, `enterprise-governance`, `investigations`, `platform-integration`, `simulation-lifecycle`, and `workspace-management`.
