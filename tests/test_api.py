from pathlib import Path

from fastapi.testclient import TestClient

from impactgraph_resilience.api import create_app

ROOT = Path(__file__).resolve().parents[1]


def test_local_api_exposes_model_and_simulation():
    app = create_app(ROOT / "examples/ecommerce/impactgraph.yaml")
    client = TestClient(app)

    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    architecture = client.get("/api/v1/architecture")
    assert architecture.status_code == 200
    assert len(architecture.json()["components"]) == 12

    simulation = client.post("/api/v1/simulate", json={
        "version": 1,
        "scenario": {"id": "api-test", "name": "API test"},
        "faults": [{"target": "payment-primary", "state": "UNAVAILABLE"}],
    })
    assert simulation.status_code == 200
    assert simulation.json()["states"]["purchase-capability"] == "DEGRADED"


def test_api_rejects_unknown_scenario_target():
    client = TestClient(create_app(ROOT / "examples/ecommerce/impactgraph.yaml"))
    response = client.post("/api/v1/simulate", json={
        "version": 1,
        "scenario": {"id": "bad"},
        "faults": [{"target": "missing", "state": "UNAVAILABLE"}],
    })
    assert response.status_code == 400


def test_api_validates_simulation_schema_and_exposes_architecture_diff():
    from impactgraph_resilience.loader import load_architecture

    model_path = ROOT / "examples/ecommerce/impactgraph.yaml"
    architecture = load_architecture(model_path)
    client = TestClient(create_app(model_path))

    malformed = client.post("/api/v1/simulate", json={"version": 1, "unexpected": True})
    assert malformed.status_code == 422

    compared = client.post("/api/v1/diff", json={
        "before": architecture.model_dump(mode="json"),
        "after": architecture.model_dump(mode="json"),
    })
    assert compared.status_code == 200
    assert compared.json()["summary"]["resilience_regressions"] == 0


def test_api_diff_rejects_extra_request_fields():
    model_path = ROOT / "examples/ecommerce/impactgraph.yaml"
    client = TestClient(create_app(model_path))
    response = client.post("/api/v1/diff", json={"before": {}, "after": {}, "unexpected": True})
    assert response.status_code == 422
