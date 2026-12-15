from fastapi.testclient import TestClient

from backend.app.main import app


def test_live_topology_trace_and_current_policy_endpoints():
    with TestClient(app) as client:
        topo = client.get("/api/v1/environments/topology")
        assert topo.status_code == 200
        topo_data = topo.json()
        assert len(topo_data["nodes"]) == 8
        assert len(topo_data["edges"]) >= 8
        assert "simulation_state" in topo_data

        trace = client.get("/api/v1/environments/env_b_adaptive/trace")
        assert trace.status_code == 200
        trace_data = trace.json()
        assert trace_data["environment_id"] == "env_b_adaptive"
        assert len(trace_data["nodes"]) == 8

        missing = client.get("/api/v1/environments/env_unknown/trace")
        assert missing.status_code == 404

        pol = client.get("/api/v1/policy/current")
        assert pol.status_code == 200
        pol_data = pol.json()
        assert "policy" in pol_data
        assert "edge_rate_limit_level" in pol_data["policy"]
