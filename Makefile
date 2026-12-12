PYTHON ?= .venv/Scripts/python.exe
ifeq ($(OS),)
  PYTHON := .venv/bin/python
endif

.PHONY: install test test-unit test-integration test-e2e test-security test-all test-backend test-frontend test-domain-a test-rl test-ddps test-architecture lint typecheck coverage ci

install:
	$(PYTHON) -m pip install -r backend/requirements.txt -r backend/requirements-dev.txt
	cd frontend && npm ci

test-backend:
	$(PYTHON) -m pytest backend/tests/ -v

test-unit:
	$(PYTHON) -m pytest backend/tests/ -m "not integration and not e2e" -v
	cd frontend && npm run test:unit

test-integration:
	$(PYTHON) -m pytest backend/tests/test_postgres_persistence.py backend/tests/test_api_endpoints.py backend/tests/test_database_neo4j.py backend/tests/test_simulation_lifecycle.py -v

test-e2e:
	$(PYTHON) -m pytest backend/tests/e2e/ -v
	cd frontend && npm run test:e2e

test-security:
	$(PYTHON) -m pytest backend/tests/test_ddps_invariants_rollback.py backend/tests/e2e/test_defense_enforcement.py backend/tests/e2e/test_container_orchestration.py backend/tests/e2e/test_auth_rbac_security.py -v
	$(PYTHON) -m bandit -r backend/app backend/db -ll

test-all: test-unit test-integration test-e2e test-security test-architecture

test-frontend:
	cd frontend && npm test

test-domain-a:
	$(PYTHON) -m pytest backend/tests/test_domain_a_env.py backend/tests/test_scenarios_t1190_t1048.py backend/tests/test_persistence_e2e.py -v

test-rl:
	$(PYTHON) -m pytest backend/tests/test_ppo_agent.py backend/tests/test_m1_parallel_simulation.py -v

test-ddps:
	$(PYTHON) -m pytest backend/tests/test_ddps_invariants_rollback.py -v

test-architecture:
	$(PYTHON) -c "import pathlib, re; root=pathlib.Path('system-docs'); broken=[]; [broken.append((str(md), m.group(1))) for md in root.rglob('*.md') for m in re.finditer(r'\[[^\]]+\]\(([^)#]+)(?:#[^)]*)?\)', (lambda b: b.decode('utf-16') if b.startswith((b'\xff\xfe', b'\xfe\xff')) else b.decode('utf-8', errors='replace'))(md.read_bytes())) if not m.group(1).startswith(('http://','https://','mailto:','file://')) and not (md.parent / m.group(1).strip()).resolve().exists()]; mmds=list(root.rglob('*.mmd')); bad=[str(f) for f in mmds if not f.read_text(encoding='utf-8').lstrip().startswith(('flowchart ','graph ','sequenceDiagram','stateDiagram'))]; assert not broken and not bad, f'broken={broken} bad_mmd={bad}'; print(f'OK: {len(mmds)} diagrams, 0 broken links')"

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

ci: lint typecheck coverage test-frontend test-architecture
	cd frontend && npm run build
