# UI Feature Status (`frontend/src/`)

| Component | Status | Notes |
|---|---|---|
| `App.tsx` + `services/api.ts` | `IMPLEMENTED` | Connects to `/ws/v1/experiments/exp-live`, handles start/stop, reconnects on drop. Hardcodes `use_docker: false`; `fetchEnvironments()`/`fetchScenarios()` unused. |
| `Header.tsx` | `PARTIALLY IMPLEMENTED` | Run/Stop & scenario selector work; "Policy Focus" dropdown & "Black Sky" pill are static. |
| `MetricsCards.tsx`, `InstanceCards.tsx`, `AvailabilitySection.tsx` | `PARTIALLY IMPLEMENTED` | Live-updated via WebSocket; `env_c`/`env_d` MTTC & `invariantViolations` use static fallbacks. |
| `BenchmarkTable.tsx`, `BenchmarkVisualizations.tsx` | `PARTIALLY IMPLEMENTED` | Env A/B live via WS; Env C/D MTTC & RDI hardcoded (`0.0s`, `3.5`, `6.0s`, `25.2`). |
| `PolicyStackView.tsx` | `IMPLEMENTED` | Renders live `enforcedPolicy` from WebSocket frames. |
| `AiReasoningView.tsx` | `PARTIALLY IMPLEMENTED` | Renders `gemma_ai_explanation` from `/report` (currently rule-synthesized). |
| `TerminalCLI.tsx` | `PARTIALLY IMPLEMENTED` | `start`, `stop`, `instances`, `inspect`, `gemma` live; `protocols`, `topology`, `scenarios` static. |
| `SimulationsView.tsx` | `NOT IMPLEMENTED` (Static Mock) | Hardcoded 8-node array; does not query `/api/simulations/*`. |
| `CyberRangeView.tsx` | `NOT IMPLEMENTED` (Static Mock) | Hardcoded 5 containers marked `Running`; does not call `fetchEnvironments()`. |
| `InstanceDetailModal.tsx` | `NOT IMPLEMENTED` (Static Mock) | Hardcoded protocol/topology/timeline text; `enforcedPolicy` prop unused. |
