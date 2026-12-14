# BastionX — UI Bugs & Recommended Improvements

## P0 / P1 Issues
- **None found on current `main` (`26bbc8f`)**: All core security boundaries, RBAC checks, tenant isolation, Docker cyber-range lifecycle, Neo4j graph persistence, and PostgreSQL persistence operated cleanly in live testing.
- *(Operational Observation)*: An older stale `uvicorn` process already bound to port `8000` returned `404` on `/api/v1/enterprise/*` until tested against a freshly launched server from `main` (`8010`). Ensure stale background servers are restarted after backend upgrades.

## P2 — Important Usability or Integration Issues
1. **Unauthenticated Initial Load Produces `401` and `404` Console Noise (`App.tsx`):**
   - **Observed:** Opening `/` while signed out triggers `GET /api/v1/platform/overview` (`401 Unauthorized`) and `GET /api/v1/experiments/exp-live/report` (`404 Not Found` before any run).
   - **Recommendation:** Gate `fetchPlatformOverview()` on an existing auth token (`localStorage`), and return an empty/unstarted state from `exp-live/report` or check `/status` before fetching `/report`.
2. **Pre-Simulation Hardcoded Defaults in `App.tsx`:**
   - **Observed:** `baselineAvail` (`39.8`), `adaptiveAvail` (`98.2`), `hardenedAvail` (`96.5`), and `experimentalAvail` (`74.8`) initialize with static numbers prior to running a live simulation.
   - **Recommendation:** Initialize to `null` (`"—"`) with a clear "Run simulation to compute live metrics" state so pre-run numbers are never mistaken for live results.
3. **Disconnected Sidebar Controls (`Sidebar.tsx`):**
   - **Observed:** `WORKSPACE` (`localhost`) selector and `Workspace settings` footer item have `cursor-pointer` styling but no `onClick` handlers or modal/route targets.
   - **Recommendation:** Wire `WORKSPACE` to the Enterprise Organization switcher and `Workspace settings` to a workspace/account settings modal (or remove non-functional controls).

## P3 — Minor UX Improvements
1. **AI Reasoning Entry Point (`AiReasoningView.tsx` vs `TerminalCLI.tsx`):** Clarify in the `AI reasoning` UI that analysis operates on persisted AEGIS incidents (rather than freeform prompt text) for prompt-injection safety.
2. **Global Auth Status in Header:** Surface the currently signed-in username, active role, and active organization in the top `Header` across all tabs (currently shown inside `CyberRangeView` and `InvestigationWorkbench`).
