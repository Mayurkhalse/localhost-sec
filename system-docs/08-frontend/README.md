# Frontend Architecture (`frontend/`)

**Status:** `PARTIALLY IMPLEMENTED`

- **Stack:** React 18.3, TypeScript 5.4, Vite 5.4, Tailwind CSS 3.4, Lucide Icons, Vitest 2.1, ESLint 9.
- **Serving Modes:**
  1. Unified FastAPI static mount (`frontend/dist/` served on `:8000` by `backend/app/main.py`).
  2. Standalone Node ES module proxy (`frontend/server.js` on `:3000` proxying `/api` & `/ws` to `:8000`).
  3. Vite dev server (`npm run dev` on `:3000`).
- **See:** [UI_FEATURE_STATUS.md](UI_FEATURE_STATUS.md), [frontend-architecture.mmd](../01-architecture/diagrams/frontend-architecture.mmd), [FRONTEND_INTEGRATION.md](../FRONTEND_INTEGRATION.md)
