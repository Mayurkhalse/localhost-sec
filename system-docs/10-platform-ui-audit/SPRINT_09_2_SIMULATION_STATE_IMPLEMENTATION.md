# Sprint 09.2 — Simulation State Integrity & Honest Metrics Implementation

## 1. Backend (`backend/app/api/routes_metrics.py`)
- Updated `GET /api/v1/experiments/{experiment_id}/report`:
  - Returns HTTP `200` with explicit `status: "NOT_STARTED"`, `run_id: null`, `benchmark_summary: null`, `aggregated_metrics: null`, and `gemma_ai_explanation: null` when `experiment_id == "exp-live"` has not started yet (preventing `404` console errors on initial dashboard load while preserving `404` for unknown experiment IDs).
  - Includes `run_id` and `error` fields on active/completed/failed experiment reports.

## 2. Frontend (`App.tsx`, `types.ts`, `MetricsCards.tsx`, `InstanceCards.tsx`, `AvailabilitySection.tsx`, `BenchmarkTable.tsx`, `BenchmarkVisualizations.tsx`, `DefenceProcessComparison.tsx`, `TerminalCLI.tsx`)
- Removed all pre-simulation seeded defaults (`39.8%`, `98.2%`, `96.5%`, `74.8%`, `0.12`, `0.00`, `0.0s`, `1.8`, `48.2`).
- Added explicit `SimulationState` (`NOT_STARTED | QUEUED | RUNNING | COMPLETED | FAILED`), `simulationError`, and `activeRunId`.
- On `NOT_STARTED` or `null` metrics: displays `"—"` (distinguishing unavailable from `0.0%` / `0.00`) and explicit empty-state banners (`data-testid="simulation-empty-state"`, `data-testid="no-benchmark-results"`).
- On `FAILED`: displays error details and a `"Retry simulation"` action.
- On starting a new run (`handleRunSimulation`): clears all previous run metrics and `report` before entering `QUEUED` -> `RUNNING`, preventing cross-run result contamination.
