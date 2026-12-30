from pathlib import Path

from impactgraph_resilience.loader import load_scenario
from impactgraph_resilience.models import Architecture, Scenario
from impactgraph_resilience.simulation import SimulationEngine

ROOT = Path(__file__).resolve().parents[1]


def scenario(name: str):
    return load_scenario(ROOT / f"examples/ecommerce/scenarios/{name}.yaml")


def test_payment_provider_outage_degrades_not_disables_purchase(ecommerce_architecture):
    result = SimulationEngine(ecommerce_architecture).run(scenario("payment-provider-outage"))
    assert result.states["payment-primary"] == "UNAVAILABLE"
    assert result.states["payment-backup"] == "HEALTHY"
    assert result.states["checkout-service"] == "DEGRADED"
    assert result.states["purchase-capability"] == "DEGRADED"


def test_cache_outage_does_not_affect_sign_in(ecommerce_architecture):
    result = SimulationEngine(ecommerce_architecture).run(scenario("redis-outage"))
    assert result.states["catalog-service"] == "DEGRADED"
    assert result.states["browse-capability"] == "DEGRADED"
    assert result.states["login-capability"] == "HEALTHY"


def test_failure_domain_marks_every_component_in_domain(ecommerce_architecture):
    result = SimulationEngine(ecommerce_architecture).run(scenario("zone-a-outage"))
    assert result.states["orders-db-primary"] == "UNAVAILABLE"
    assert result.states["orders-db-replica"] == "HEALTHY"
    assert result.states["api-gateway"] == "UNAVAILABLE"
    assert result.states["checkout-service"] == "UNAVAILABLE"
    assert result.states["purchase-capability"] == "UNAVAILABLE"


def test_fail_open_keeps_consumer_state_healthy():
    architecture = Architecture.model_validate({
        "version": 1,
        "components": [{"id": "consumer"}, {"id": "provider"}],
        "dependency_groups": [{
            "id": "optional-service", "consumer": "consumer", "providers": ["provider"],
            "mode": "all", "on_below_threshold": "fail_open",
        }],
    })
    scenario_model = Scenario.model_validate({
        "version": 1, "scenario": {"id": "s"},
        "faults": [{"target": "provider", "state": "UNAVAILABLE"}],
    })
    result = SimulationEngine(architecture).run(scenario_model)
    assert result.states["consumer"] == "HEALTHY"


def test_all_dependency_propagates_degraded_as_degraded_not_unavailable():
    architecture = Architecture.model_validate({
        "version": 1,
        "components": [{"id": "consumer"}, {"id": "provider"}],
        "dependency_groups": [{"id": "g", "consumer": "consumer", "providers": ["provider"], "mode": "all"}],
    })
    scenario_model = Scenario.model_validate({
        "version": 1, "scenario": {"id": "s"},
        "faults": [{"target": "provider", "state": "DEGRADED"}],
    })
    result = SimulationEngine(architecture).run(scenario_model)
    assert result.states["consumer"] == "DEGRADED"


def test_multiple_failures_are_applied_deterministically(ecommerce_architecture):
    payload = {
        "version": 1,
        "scenario": {"id": "two-faults"},
        "faults": [
            {"target": "payment-primary", "state": "UNAVAILABLE"},
            {"target": "redis-cache", "state": "UNAVAILABLE"},
        ],
    }
    first = SimulationEngine(ecommerce_architecture).run(Scenario.model_validate(payload)).to_dict()
    second = SimulationEngine(ecommerce_architecture).run(Scenario.model_validate(payload)).to_dict()
    assert first == second


def test_unknown_fault_target_fails_clearly(ecommerce_architecture):
    scenario_model = Scenario.model_validate({
        "version": 1, "scenario": {"id": "bad"},
        "faults": [{"target": "not-real", "state": "UNAVAILABLE"}],
    })
    try:
        SimulationEngine(ecommerce_architecture).run(scenario_model)
    except ValueError as exc:
        assert "unknown target" in str(exc)
    else:
        raise AssertionError("Expected unknown fault target to fail")



def test_dependency_edge_fault_is_reported_as_a_root_cause():
    architecture = Architecture.model_validate({
        "version": 1,
        "components": [{"id": "consumer"}, {"id": "primary"}, {"id": "backup"}],
        "dependency_groups": [{
            "id": "payments", "consumer": "consumer",
            "providers": ["primary", "backup"], "mode": "any",
        }],
    })
    healthy = Scenario.model_validate({"scenario": {"id": "healthy"}})
    result = SimulationEngine(architecture).run(
        healthy, dependency_edge_faults={("payments", "primary"), ("payments", "backup")}
    )
    assert result.states["consumer"] == "UNAVAILABLE"
    assert "dependency_edge:payments::primary" in result.injected_faults
    event = next(item for item in result.trace if item.component == "consumer")
    assert "fault:dependency_edge:payments::primary" in event.root_fault_ids


def test_unknown_dependency_edge_fault_is_rejected():
    architecture = Architecture.model_validate({
        "version": 1,
        "components": [{"id": "consumer"}, {"id": "provider"}],
        "dependency_groups": [{"id": "g", "consumer": "consumer", "providers": ["provider"]}],
    })
    healthy = Scenario.model_validate({"scenario": {"id": "healthy"}})
    try:
        SimulationEngine(architecture).run(healthy, dependency_edge_faults={("g", "missing")})
    except ValueError as exc:
        assert "unknown dependency edge" in str(exc)
    else:
        raise AssertionError("Expected an unknown edge fault to fail")


def test_redundant_direct_fault_does_not_replace_the_initial_root_cause():
    architecture = Architecture.model_validate({
        "version": 1,
        "components": [
            {"id": "consumer"},
            {"id": "provider", "initial_state": "UNAVAILABLE"},
        ],
        "dependency_groups": [{
            "id": "consumer-provider",
            "consumer": "consumer",
            "providers": ["provider"],
            "mode": "all",
        }],
    })
    scenario_model = Scenario.model_validate({
        "scenario": {"id": "redundant-provider-outage"},
        "faults": [{"target": "provider", "state": "UNAVAILABLE"}],
    })

    result = SimulationEngine(architecture).run(scenario_model)

    consumer_event = next(event for event in result.trace if event.component == "consumer")
    assert consumer_event.root_fault_ids == ("initial:provider",)
    assert not any(
        event.component == "provider" and event.policy == "injected"
        for event in result.trace
    )


def test_weaker_dependency_contribution_is_not_propagated_as_a_downstream_cause():
    architecture = Architecture.model_validate({
        "version": 1,
        "components": [
            {"id": "api"},
            {"id": "backend"},
            {"id": "primary", "initial_state": "UNAVAILABLE"},
            {"id": "secondary", "initial_state": "DEGRADED"},
        ],
        "dependency_groups": [
            {
                "id": "a-primary-unavailable",
                "consumer": "backend",
                "providers": ["primary"],
                "mode": "all",
            },
            {
                "id": "b-secondary-degraded",
                "consumer": "backend",
                "providers": ["secondary"],
                "mode": "all",
            },
            {
                "id": "c-api-backend",
                "consumer": "api",
                "providers": ["backend"],
                "mode": "all",
            },
        ],
    })
    scenario_model = Scenario.model_validate({"scenario": {"id": "weaker-secondary-contribution"}})

    result = SimulationEngine(architecture).run(scenario_model)

    primary_event = next(
        event for event in result.trace
        if event.dependency_group == "a-primary-unavailable"
    )
    secondary_event = next(
        event for event in result.trace
        if event.dependency_group == "b-secondary-degraded"
    )
    api_event = next(event for event in result.trace if event.component == "api")
    assert secondary_event.new_state == "UNAVAILABLE"  # Trace keeps the local contribution visible.
    assert secondary_event.contribution_state == "DEGRADED"
    assert api_event.root_fault_ids == ("initial:primary",)
    assert api_event.cause_event_ids == (primary_event.event_id,)
    assert secondary_event.event_id not in api_event.cause_event_ids


def test_initial_component_state_remains_a_root_alongside_dependency_faults():
    architecture = Architecture.model_validate({
        "version": 1,
        "components": [
            {"id": "front"},
            {"id": "api", "initial_state": "UNAVAILABLE"},
            {"id": "database"},
        ],
        "dependency_groups": [
            {
                "id": "api-database",
                "consumer": "api",
                "providers": ["database"],
                "mode": "all",
            },
            {
                "id": "front-api",
                "consumer": "front",
                "providers": ["api"],
                "mode": "all",
            },
        ],
    })
    scenario_model = Scenario.model_validate({
        "scenario": {"id": "database-outage"},
        "faults": [{"target": "database", "state": "UNAVAILABLE"}],
    })

    result = SimulationEngine(architecture).run(scenario_model)

    front_event = next(event for event in result.trace if event.component == "front")
    assert set(front_event.root_fault_ids) == {
        "initial:api",
        "fault:component:database",
    }


def test_overlapping_equal_severity_faults_remain_independent_roots():
    architecture = Architecture.model_validate({
        "version": 1,
        "components": [
            {"id": "consumer"},
            {"id": "provider", "failure_domain": "zone-a"},
        ],
        "dependency_groups": [{
            "id": "consumer-provider",
            "consumer": "consumer",
            "providers": ["provider"],
            "mode": "all",
        }],
    })
    scenario_model = Scenario.model_validate({
        "scenario": {"id": "overlapping-outages"},
        "faults": [
            {"target": "provider", "state": "UNAVAILABLE"},
            {
                "target_type": "failure_domain",
                "target": "zone-a",
                "state": "UNAVAILABLE",
            },
        ],
    })

    result = SimulationEngine(architecture).run(scenario_model)

    provider_events = [
        event for event in result.trace
        if event.component == "provider" and event.policy == "injected"
    ]
    consumer_event = next(event for event in result.trace if event.component == "consumer")
    assert len(provider_events) == 2
    assert set(consumer_event.root_fault_ids) == {
        "fault:component:provider",
        "fault:failure_domain:zone-a",
    }
    assert set(consumer_event.cause_event_ids) == {
        event.event_id for event in provider_events
    }


def test_weaker_overlapping_fault_is_not_propagated_below_final_state():
    architecture = Architecture.model_validate({
        "version": 1,
        "components": [
            {"id": "consumer"},
            {"id": "provider", "failure_domain": "zone-a"},
        ],
        "dependency_groups": [{
            "id": "consumer-provider",
            "consumer": "consumer",
            "providers": ["provider"],
            "mode": "all",
        }],
    })
    scenario_model = Scenario.model_validate({
        "scenario": {"id": "different-severity-outages"},
        "faults": [
            {"target": "provider", "state": "DEGRADED"},
            {
                "target_type": "failure_domain",
                "target": "zone-a",
                "state": "UNAVAILABLE",
            },
        ],
    })

    result = SimulationEngine(architecture).run(scenario_model)

    provider_events = [
        event for event in result.trace
        if event.component == "provider" and event.policy == "injected"
    ]
    consumer_event = next(event for event in result.trace if event.component == "consumer")
    assert len(provider_events) == 2
    assert consumer_event.root_fault_ids == ("fault:failure_domain:zone-a",)
    assert consumer_event.cause_event_ids == (provider_events[1].event_id,)

