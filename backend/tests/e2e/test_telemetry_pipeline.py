"""
E2E Telemetry Pipeline Tests.
Verifies event publication through RedisTelemetryBroker into per-client bounded WebSocket queues
and live WebSocket delivery on /ws/v1/experiments/{id}.
"""

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.telemetry.redis_broker import broker


@pytest.mark.e2e
def test_websocket_telemetry_end_to_end_delivery():
    with TestClient(app) as client:
        with client.websocket_connect("/ws/v1/experiments/e2e-telemetry") as ws:
            handshake = ws.receive_json()
            assert handshake["event_type"] == "websocket.connected"
            broker.publish_event(
                "environment.telemetry",
                {
                    "event_type": "environment.telemetry",
                    "experiment_id": "e2e-telemetry",
                    "simulation_id": "sim-e2e-1",
                    "step": 1,
                    "metrics": {"effective_availability_pct": 95.0},
                },
            )
            msg = ws.receive_json()
            assert msg["event_type"] == "environment.telemetry"
            assert msg["experiment_id"] == "e2e-telemetry"
