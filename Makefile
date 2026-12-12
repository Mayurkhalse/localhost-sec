PYTHON ?= .venv/Scripts/python.exe
ifeq ($(OS),)
  PYTHON := .venv/bin/python
endif

.PHONY: install test test-backend test-frontend lint typecheck coverage ci

install:
	$(PYTHON) -m pip install -r backend/requirements.txt -r backend/requirements-dev.txt
	cd frontend && npm ci

test-backend:
	$(PYTHON) -m pytest backend/tests/ -v

test-frontend:
	cd frontend && npm test

test: test-backend test-frontend

lint:
	$(PYTHON) -m ruff check --select F821 backend/
	$(PYTHON) -m ruff check backend/app/telemetry/redis_broker.py backend/app/api/websocket_handler.py backend/app/orchestrator/training_service.py backend/app/orchestrator/metrics_service.py backend/app/orchestrator/simulation_lifecycle.py backend/app/api/routes_metrics.py backend/app/api/routes_simulations.py backend/tests/test_redis_websocket.py backend/tests/test_training_service.py backend/tests/test_metrics_service.py backend/tests/test_simulation_lifecycle.py
	cd frontend && npm run lint

typecheck:
	$(PYTHON) -m mypy backend/app/telemetry/redis_broker.py backend/app/api/websocket_handler.py backend/app/orchestrator/training_service.py backend/app/orchestrator/metrics_service.py backend/app/orchestrator/simulation_lifecycle.py backend/app/api/routes_metrics.py backend/app/api/routes_simulations.py
	cd frontend && npm run typecheck

coverage:
	$(PYTHON) -m pytest backend/tests/ -v --cov --cov-report=term-missing

ci: lint typecheck coverage test-frontend
	cd frontend && npm run build
