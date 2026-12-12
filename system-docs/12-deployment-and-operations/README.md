# Deployment & Operations

**Status:** `IMPLEMENTED`

- **Local Python `.venv`:** Create `.venv`, `pip install -r backend/requirements.txt -r backend/requirements-dev.txt`, and run `python -m backend.app.main` (serves API + `frontend/dist/` on `:8000`).
- **Docker Compose (`docker-compose.yml`):** Starts `postgres:16-alpine` (`5433`), `neo4j:5-community` (`7474`/`7687`), `redis:7-alpine` (`6380`), and `worker-a..d` (`8001..8004`) built via `Dockerfile` (CPU-only PyTorch).
- **Environment Variables (`.env.example`):** `POSTGRES_*`, `NEO4J_*`, `REDIS_*`, `WS_CLIENT_QUEUE_SIZE` (`100`), `LOCALHOST_KEY1..4`, `GEMMA_API_KEY`.
- **CI/CD (`.github/workflows/ci.yml`):** Automated `backend`, `frontend`, `integration` (Postgres + Redis service containers), and `security` jobs on `push`/`pull_request` to `main` and `develop`.

**Related:** [deployment-architecture.mmd](../01-architecture/diagrams/deployment-architecture.mmd), [README.md](../../README.md)
