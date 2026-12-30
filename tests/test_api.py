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

def test_api_analysis_cut_sets_and_component_inspection():
    client = TestClient(create_app(ROOT / "examples/ecommerce/impactgraph.yaml"))

    analysis = client.get("/api/v1/analysis")
    assert analysis.status_code == 200
    assert analysis.json()["summary"]["components"] == 12

    cut_sets = client.post(
        "/api/v1/cut-sets?max_order=1&max_scenarios=20&max_combinations=100"
    )
    assert cut_sets.status_code == 200
    assert "complete" in cut_sets.json()

    component = client.get("/api/v1/components/payment-primary")
    assert component.status_code == 200
    assert component.json()["component"]["id"] == "payment-primary"
    assert component.json()["consumers"]
    assert isinstance(component.json()["dependency_groups"], list)

    missing = client.get("/api/v1/components/does-not-exist")
    assert missing.status_code == 404


def test_api_rejects_out_of_range_cut_set_parameters():
    client = TestClient(create_app(ROOT / "examples/ecommerce/impactgraph.yaml"))

    assert client.post("/api/v1/cut-sets?max_order=5").status_code == 422
    assert client.post("/api/v1/cut-sets?max_scenarios=5001").status_code == 422
    assert client.post("/api/v1/cut-sets?max_combinations=50001").status_code == 422


def test_remote_api_requires_bearer_token_and_disables_interactive_docs():
    token = "impactgraph-test-token-" + ("x" * 24)
    client = TestClient(create_app(
        ROOT / "examples/ecommerce/impactgraph.yaml",
        api_token=token,
    ))

    assert client.get("/api/v1/health").status_code == 200
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404
    assert client.get("/api/v1/architecture").status_code == 401
    assert client.get(
        "/api/v1/architecture",
        headers={"Authorization": "Bearer incorrect-token"},
    ).status_code == 401
    assert client.get(
        "/api/v1/architecture",
        headers={"Authorization": f"Bearer {token}"},
    ).status_code == 200


def test_api_rejects_short_remote_token_and_too_many_scenario_faults():
    import pytest

    with pytest.raises(ValueError, match="at least 32 characters"):
        create_app(ROOT / "examples/ecommerce/impactgraph.yaml", api_token="short")

    client = TestClient(create_app(ROOT / "examples/ecommerce/impactgraph.yaml"))
    response = client.post("/api/v1/simulate", json={
        "version": 1,
        "scenario": {"id": "too-many-faults"},
        "faults": [
            {"target": f"unmodeled-{index}", "state": "UNAVAILABLE"}
            for index in range(101)
        ],
    })
    assert response.status_code == 413


def test_api_rejects_request_body_larger_than_two_megabytes():
    client = TestClient(create_app(ROOT / "examples/ecommerce/impactgraph.yaml"))
    response = client.post(
        "/api/v1/simulate",
        content=b"x" * (2 * 1024 * 1024 + 1),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413



def test_api_runs_a_temporal_fault_and_recovery_timeline():
    client = TestClient(create_app(ROOT / "examples/ecommerce/impactgraph.yaml"))
    response = client.post("/api/v1/simulate/temporal", json={
        "version": 1,
        "scenario": {"id": "temporal-api"},
        "duration_ms": 2000,
        "sample_interval_ms": 1000,
        "events": [
            {"at_ms": 500, "action": "inject", "target": "payment-primary"},
            {"at_ms": 1500, "action": "recover", "target": "payment-primary"},
        ],
    })
    assert response.status_code == 200, response.text
    result = response.json()
    assert [sample["at_ms"] for sample in result["samples"]] == [0, 500, 1000, 1500, 2000]
    assert result["samples"][2]["states"]["purchase-capability"] == "DEGRADED"
    assert result["samples"][-1]["states"]["purchase-capability"] == "HEALTHY"
    assert result["duration_by_component_ms"]["purchase-capability"]["DEGRADED"] == 1000


def test_api_rejects_temporal_recovery_without_an_active_fault():
    client = TestClient(create_app(ROOT / "examples/ecommerce/impactgraph.yaml"))
    response = client.post("/api/v1/simulate/temporal", json={
        "scenario": {"id": "invalid-recovery"},
        "duration_ms": 1000,
        "events": [{"at_ms": 500, "action": "recover", "target": "payment-primary"}],
    })
    assert response.status_code == 400



def test_api_runs_a_temporal_fault_and_recovery_timeline():
    client = TestClient(create_app(ROOT / "examples/ecommerce/impactgraph.yaml"))
    response = client.post("/api/v1/simulate/temporal", json={
        "version": 1,
        "scenario": {"id": "temporal-api"},
        "duration_ms": 2000,
        "sample_interval_ms": 1000,
        "events": [
            {"at_ms": 500, "action": "inject", "target": "payment-primary"},
            {"at_ms": 1500, "action": "recover", "target": "payment-primary"},
        ],
    })
    assert response.status_code == 200, response.text
    result = response.json()
    assert [sample["at_ms"] for sample in result["samples"]] == [0, 500, 1000, 1500, 2000]
    assert result["samples"][2]["states"]["purchase-capability"] == "DEGRADED"
    assert result["samples"][-1]["states"]["purchase-capability"] == "HEALTHY"
    assert result["duration_by_component_ms"]["purchase-capability"]["DEGRADED"] == 1000


def test_api_rejects_temporal_recovery_without_an_active_fault():
    client = TestClient(create_app(ROOT / "examples/ecommerce/impactgraph.yaml"))
    response = client.post("/api/v1/simulate/temporal", json={
        "scenario": {"id": "invalid-recovery"},
        "duration_ms": 1000,
        "events": [{"at_ms": 500, "action": "recover", "target": "payment-primary"}],
    })
    assert response.status_code == 400
