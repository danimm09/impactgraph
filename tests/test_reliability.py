from __future__ import annotations

import pytest
from pydantic import ValidationError

from impactgraph_resilience.models import Architecture
from impactgraph_resilience.reliability import (
    ComponentReliabilityProfile,
    MonteCarloRequest,
    run_monte_carlo,
)
from impactgraph_resilience.simulation import SimulationError


def architecture() -> Architecture:
    return Architecture.model_validate({
        "version": 1,
        "components": [
            {"id": "api", "criticality": "critical"},
            {"id": "database", "kind": "database"},
            {"id": "cache", "kind": "cache"},
        ],
        "dependency_groups": [{
            "id": "api-database",
            "consumer": "api",
            "providers": ["database"],
            "mode": "all",
        }],
        "failure_domains": [],
    })


def request(**overrides) -> MonteCarloRequest:
    payload = {
        "horizon_hours": 4,
        "sample_interval_minutes": 5,
        "trials": 40,
        "seed": 1234,
        "profiles": [
            {"component_id": "api", "failure_rate_per_hour": 0.1, "repair_time_hours": 1.0},
            {"component_id": "database", "failure_rate_per_hour": 0.2, "repair_time_hours": 2.0},
        ],
    }
    payload.update(overrides)
    return MonteCarloRequest.model_validate(payload)


def test_monte_carlo_is_reproducible_for_a_fixed_seed():
    model = architecture()
    first = run_monte_carlo(model, request())
    second = run_monte_carlo(model, request())
    assert first == second
    assert first.seed == 1234
    assert first.summary.total_sample_steps == 40 * 48


def test_monte_carlo_zero_failure_rates_produce_full_availability():
    model = architecture()
    profiles = [
        {"component_id": component.id, "failure_rate_per_hour": 0, "repair_time_hours": 1}
        for component in model.components
    ]
    report = run_monte_carlo(model, request(profiles=profiles))
    assert report.system_availability == 1.0
    assert report.system_availability_ci95 == {"lower": 1.0, "upper": 1.0}
    assert all(result.mean == 1.0 for result in report.components.values())
    assert report.summary.unmodeled_components == []


def test_monte_carlo_propagates_provider_outages_to_critical_consumers():
    model = architecture()
    report = run_monte_carlo(model, request(
        horizon_hours=6,
        sample_interval_minutes=1,
        trials=50,
        profiles=[
            {"component_id": "database", "failure_rate_per_hour": 20, "repair_time_hours": 24},
        ],
    ))
    assert report.components["database"].unavailable_fraction > 0
    assert report.components["api"].unavailable_fraction > 0
    assert "cache" in report.summary.unmodeled_components


def test_monte_carlo_uses_explicit_system_component_ids():
    model = architecture()
    report = run_monte_carlo(model, request(
        system_component_ids=["cache"],
        profiles=[],
    ))
    assert report.summary.system_component_ids == ["cache"]
    assert report.system_availability == 1.0


def test_monte_carlo_rejects_unknown_profile_and_system_component_ids():
    model = architecture()
    with pytest.raises(SimulationError, match="unknown component"):
        run_monte_carlo(model, request(profiles=[
            {"component_id": "missing", "failure_rate_per_hour": 1, "repair_time_hours": 1},
        ]))
    with pytest.raises(SimulationError, match="unknown component"):
        run_monte_carlo(model, request(system_component_ids=["missing"]))


def test_monte_carlo_enforces_total_sample_step_budget():
    model = architecture()
    huge = request(horizon_hours=8760, sample_interval_minutes=1, trials=2)
    with pytest.raises(SimulationError, match="total sample steps"):
        run_monte_carlo(model, huge)


def test_monte_carlo_rejects_duplicate_profiles_and_invalid_parameters():
    with pytest.raises(ValidationError, match="unique component IDs"):
        request(profiles=[
            {"component_id": "api", "failure_rate_per_hour": 1, "repair_time_hours": 1},
            {"component_id": "api", "failure_rate_per_hour": 2, "repair_time_hours": 1},
        ])
    with pytest.raises(ValidationError):
        request(horizon_hours=0)
    with pytest.raises(ValidationError):
        request(trials=501)



def test_monte_carlo_enforces_component_sample_work_budget():
    model = Architecture.model_validate({
        "version": 1,
        "components": [{"id": f"component-{index}"} for index in range(1000)],
        "dependency_groups": [],
        "failure_domains": [],
    })
    request_data = {
        "horizon_hours": 24,
        "sample_interval_minutes": 1,
        "trials": 2,
        "seed": 1,
        "profiles": [],
    }
    with pytest.raises(SimulationError, match="component-sample work units"):
        run_monte_carlo(model, MonteCarloRequest.model_validate(request_data))


def test_monte_carlo_rejects_non_finite_horizons_and_invalid_component_ids():
    with pytest.raises(ValidationError):
        request(horizon_hours=float("nan"))
    with pytest.raises(ValidationError):
        ComponentReliabilityProfile(
            component_id="bad id",
            failure_rate_per_hour=1,
            repair_time_hours=1,
        )
    with pytest.raises(ValidationError, match="unique after whitespace normalization"):
        request(system_component_ids=["api", " api "])


def test_monte_carlo_requires_two_or_more_trials_for_interval_estimation():
    with pytest.raises(ValidationError):
        request(trials=1)


def test_monte_carlo_transitions_at_sample_boundaries_and_weights_partial_intervals(monkeypatch):
    class AlwaysZeroRandom:
        def __init__(self, seed):
            pass

        def random(self):
            return 0.0

    monkeypatch.setattr("impactgraph_resilience.reliability.random.Random", AlwaysZeroRandom)
    model = architecture()
    report = run_monte_carlo(model, request(
        horizon_hours=1.5,
        sample_interval_minutes=60,
        trials=2,
        profiles=[{
            "component_id": "api",
            "failure_rate_per_hour": 10_000,
            "repair_time_hours": 0.01,
        }],
        system_component_ids=["api"],
    ))

    # The initial healthy state applies for the first 60 minutes. The
    # failure occurs at that interval boundary, so the component is unavailable
    # only during the final 30 minutes: availability is 60/90, not 2/2 samples.
    assert report.system_availability == pytest.approx(2 / 3)
    assert report.components["api"].mean == pytest.approx(2 / 3)
    assert report.components["api"].unavailable_fraction == pytest.approx(1 / 3)
    assert report.components["api"].degraded_fraction == pytest.approx(0.0)
