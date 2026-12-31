import asyncio
from pathlib import Path

from tests_helpers.asgi_client import SyncASGITestClient as TestClient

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






def test_api_can_analyze_and_simulate_a_client_supplied_architecture():
    client = TestClient(create_app(ROOT / "examples/ecommerce/impactgraph.yaml"))
    draft = {
        "version": 1,
        "system": {"id": "editable-draft", "name": "Editable draft"},
        "components": [
            {"id": "checkout", "criticality": "critical"},
            {"id": "database", "kind": "database"},
        ],
        "dependency_groups": [{
            "id": "checkout-database",
            "consumer": "checkout",
            "providers": ["database"],
            "mode": "all",
        }],
        "failure_domains": [],
    }

    analysis = client.post("/api/v1/analysis/model", json=draft)
    assert analysis.status_code == 200, analysis.text
    assert analysis.json()["summary"]["components"] == 2

    simulation = client.post("/api/v1/simulate/model", json={
        "architecture": draft,
        "scenario": {
            "version": 1,
            "scenario": {"id": "draft-db-outage"},
            "faults": [{"target": "database", "state": "UNAVAILABLE"}],
        },
    })
    assert simulation.status_code == 200, simulation.text
    assert simulation.json()["states"]["checkout"] == "UNAVAILABLE"
    assert simulation.json()["summary"]["component_count"] == 2


def test_api_model_simulation_rejects_unknown_architecture_fault_and_extra_fields():
    client = TestClient(create_app(ROOT / "examples/ecommerce/impactgraph.yaml"))
    draft = {
        "version": 1,
        "components": [{"id": "api"}],
        "dependency_groups": [],
        "failure_domains": [],
    }
    invalid_target = client.post("/api/v1/simulate/model", json={
        "architecture": draft,
        "scenario": {
            "scenario": {"id": "unknown-target"},
            "faults": [{"target": "not-in-the-model"}],
        },
    })
    assert invalid_target.status_code == 400

    extra = client.post("/api/v1/analysis/model", json={**draft, "untrusted": True})
    assert extra.status_code == 422


def test_api_model_analysis_enforces_the_same_architecture_limits():
    from impactgraph_resilience.api import MAX_API_COMPONENTS

    client = TestClient(create_app(ROOT / "examples/ecommerce/impactgraph.yaml"))
    oversized = {
        "version": 1,
        "components": [{"id": f"component-{index}"} for index in range(MAX_API_COMPONENTS + 1)],
        "dependency_groups": [],
        "failure_domains": [],
    }
    response = client.post("/api/v1/analysis/model", json=oversized)
    assert response.status_code == 413



def test_api_reuses_bounded_caches_for_identical_draft_architectures():
    from impactgraph_resilience import api as api_module

    api_module._cached_draft_analysis.cache_clear()
    api_module._cached_draft_simulation_engine.cache_clear()
    client = TestClient(create_app(ROOT / "examples/ecommerce/impactgraph.yaml"))
    draft = {
        "version": 1,
        "system": {"id": "cache-test"},
        "components": [{"id": "api", "criticality": "critical"}],
        "dependency_groups": [],
        "failure_domains": [],
    }

    first = client.post("/api/v1/analysis/model", json=draft)
    second = client.post("/api/v1/analysis/model", json=draft)
    assert first.status_code == second.status_code == 200
    assert api_module._cached_draft_analysis.cache_info().hits == 1
    assert api_module._cached_draft_analysis.cache_info().maxsize == 8

    request = {
        "architecture": draft,
        "scenario": {"scenario": {"id": "cache-sim"}, "faults": [{"target": "api"}]},
    }
    first = client.post("/api/v1/simulate/model", json=request)
    second = client.post("/api/v1/simulate/model", json=request)
    assert first.status_code == second.status_code == 200
    assert api_module._cached_draft_simulation_engine.cache_info().hits == 1
    assert api_module._cached_draft_simulation_engine.cache_info().maxsize == 8



def test_api_imports_prometheus_snapshot_and_uses_observed_state_in_draft_simulation():
    client = TestClient(create_app(ROOT / "examples/ecommerce/impactgraph.yaml"))
    architecture = {
        "version": 1,
        "components": [
            {"id": "api", "criticality": "critical"},
            {"id": "database", "kind": "database"},
        ],
        "dependency_groups": [{
            "id": "api-database", "consumer": "api",
            "providers": ["database"], "mode": "all",
        }],
        "failure_domains": [],
    }
    snapshot = client.post("/api/v1/observations/prometheus", json={
        "architecture": architecture,
        "exposition": 'impactgraph_component_state{impactgraph_component_id="database"} 2 1700000000000',
        "observed_at_ms": 1_700_000_000_000,
    })
    assert snapshot.status_code == 200, snapshot.text
    report = snapshot.json()
    assert report["components_observed"] == 1
    assert report["components"]["database"]["state"] == "UNAVAILABLE"

    simulation = client.post("/api/v1/simulate/model", json={
        "architecture": architecture,
        "scenario": {"scenario": {"id": "observed-baseline"}, "faults": []},
        "observed_states": {"database": "UNAVAILABLE"},
    })
    assert simulation.status_code == 200, simulation.text
    result = simulation.json()
    assert result["states"]["api"] == "UNAVAILABLE"
    assert any(
        "observation:component:database" in event["root_fault_ids"]
        for event in result["trace"] if event["component"] == "api"
    )


def test_api_prometheus_observation_rejects_bad_snapshot_and_obeys_architecture_limits():
    client = TestClient(create_app(ROOT / "examples/ecommerce/impactgraph.yaml"))
    architecture = {
        "version": 1,
        "components": [{"id": "api"}],
        "dependency_groups": [],
        "failure_domains": [],
    }
    malformed = client.post("/api/v1/observations/prometheus", json={
        "architecture": architecture,
        "exposition": 'up{impactgraph_component_id="api"} NaN',
        "observed_at_ms": 1000,
    })
    assert malformed.status_code == 400
    extra = client.post("/api/v1/observations/prometheus", json={
        "architecture": architecture,
        "exposition": "up 1",
        "unexpected": True,
    })
    assert extra.status_code == 422

    out_of_range_timestamp = client.post("/api/v1/observations/prometheus", json={
        "architecture": architecture,
        "exposition": "up 1",
        "observed_at_ms": 9_223_372_036_854_775_808,
    })
    assert out_of_range_timestamp.status_code == 422



def test_api_monte_carlo_endpoint_returns_seeded_availability_estimates():
    client = TestClient(create_app(ROOT / "examples/ecommerce/impactgraph.yaml"))
    architecture = {
        "version": 1,
        "components": [{"id": "api", "criticality": "critical"}],
        "dependency_groups": [],
        "failure_domains": [],
    }
    response = client.post("/api/v1/simulate/monte-carlo", json={
        "architecture": architecture,
        "request": {
            "horizon_hours": 1,
            "sample_interval_minutes": 5,
            "trials": 5,
            "seed": 77,
            "profiles": [{
                "component_id": "api",
                "failure_rate_per_hour": 0,
                "repair_time_hours": 1,
            }],
        },
    })
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["seed"] == 77
    assert report["system_availability"] == 1.0
    assert report["components"]["api"]["mean"] == 1.0


def test_api_monte_carlo_endpoint_rejects_unknown_component_profiles():
    client = TestClient(create_app(ROOT / "examples/ecommerce/impactgraph.yaml"))
    architecture = {
        "version": 1,
        "components": [{"id": "api"}],
        "dependency_groups": [],
        "failure_domains": [],
    }
    response = client.post("/api/v1/simulate/monte-carlo", json={
        "architecture": architecture,
        "request": {
            "horizon_hours": 1,
            "sample_interval_minutes": 5,
            "trials": 2,
            "profiles": [{
                "component_id": "unknown",
                "failure_rate_per_hour": 1,
                "repair_time_hours": 1,
            }],
        },
    })
    assert response.status_code == 400
    assert "unknown component" in response.json()["detail"]



def test_api_monte_carlo_endpoint_enforces_sample_step_budget():
    client = TestClient(create_app(ROOT / "examples/ecommerce/impactgraph.yaml"))
    architecture = {
        "version": 1,
        "components": [{"id": "api"}],
        "dependency_groups": [],
        "failure_domains": [],
    }
    response = client.post("/api/v1/simulate/monte-carlo", json={
        "architecture": architecture,
        "request": {
            "horizon_hours": 8760,
            "sample_interval_minutes": 1,
            "trials": 2,
            "profiles": [],
        },
    })
    assert response.status_code == 400
    assert "total sample steps" in response.json()["detail"]


def test_api_request_guard_enforces_total_body_deadline_for_slow_drip(monkeypatch):
    from impactgraph_resilience import api as api_module

    class FakeClock:
        now = 0.0

        def time(self):
            return self.now

    clock = FakeClock()
    monkeypatch.setattr(api_module, "BODY_READ_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(api_module, "BODY_READ_TOTAL_TIMEOUT_SECONDS", 0.02)
    monkeypatch.setattr(api_module.asyncio, "get_running_loop", lambda: clock)

    invoked = False
    sent = []
    attempts = 0

    async def app(scope, receive, send):
        nonlocal invoked
        invoked = True

    async def receive():
        return {"type": "http.request", "body": b"x", "more_body": True}

    async def fake_wait_for(awaitable, timeout):
        nonlocal attempts
        attempts += 1
        simulated_chunk_delay = 0.015
        if simulated_chunk_delay >= timeout:
            awaitable.close()
            clock.now += timeout
            raise asyncio.TimeoutError
        result = await awaitable
        clock.now += simulated_chunk_delay
        return result

    async def send(message):
        sent.append(message)

    monkeypatch.setattr(api_module.asyncio, "wait_for", fake_wait_for)
    middleware = api_module.RequestGuardMiddleware(app)
    asyncio.run(middleware(
        {"type": "http", "method": "POST", "path": "/api/v1/simulate", "headers": []},
        receive,
        send,
    ))

    response_start = next(message for message in sent if message["type"] == "http.response.start")
    assert response_start["status"] == 408
    assert attempts == 2
    assert invoked is False

def test_api_request_guard_rejects_mismatched_and_duplicate_content_length():
    from impactgraph_resilience import api as api_module

    async def exercise(headers, body):
        sent = []

        async def app(scope, receive, send):
            raise AssertionError("The application must not receive an invalid HTTP body.")

        async def receive():
            return {"type": "http.request", "body": body, "more_body": False}

        async def send(message):
            sent.append(message)

        await api_module.RequestGuardMiddleware(app)(
            {"type": "http", "method": "POST", "path": "/api/v1/simulate", "headers": headers},
            receive,
            send,
        )
        return next(message for message in sent if message["type"] == "http.response.start")["status"]

    assert asyncio.run(exercise([(b"content-length", b"2")], b"x")) == 400
    assert asyncio.run(exercise([
        (b"content-length", b"1"),
        (b"content-length", b"1"),
    ], b"x")) == 400
    assert asyncio.run(exercise([(b"content-length", b"-1")], b"")) == 400

