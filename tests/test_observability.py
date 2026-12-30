from __future__ import annotations

import pytest

from impactgraph_resilience.models import Architecture, Scenario, State
from impactgraph_resilience.observability import (
    PrometheusObservationMapping,
    observe_prometheus_snapshot,
    parse_prometheus_text,
)
from impactgraph_resilience.simulation import SimulationEngine, SimulationError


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


def test_prometheus_parser_reads_samples_labels_timestamps_and_comments():
    samples = parse_prometheus_text(
        '# HELP impactgraph_component_state State mapping\n'
        '# TYPE impactgraph_component_state gauge\n'
        'impactgraph_component_state{impactgraph_component_id="api",zone="eu-west-1"} 2 1700000000000\n'
    )
    assert samples == [{
        "metric": "impactgraph_component_state",
        "labels": {"impactgraph_component_id": "api", "zone": "eu-west-1"},
        "value": 2.0,
        "timestamp_ms": 1_700_000_000_000,
        "line": 3,
    }]


def test_prometheus_parser_decodes_escaped_label_values():
    samples = parse_prometheus_text(
        r'up{impactgraph_component_id="api",note="first line\nsecond line with \"quote\""} 1'
    )
    assert samples[0]["labels"]["note"] == 'first line\nsecond line with "quote"'


@pytest.mark.parametrize(
    "sample",
    [
        'up{impactgraph_component_id="api"} 1 1e999',
        'up{impactgraph_component_id="api"} 1 9223372036854775808',
        'up{impactgraph_component_id="api"} 1 1.7e308',
    ],
)
def test_prometheus_parser_rejects_non_finite_or_out_of_range_timestamps(sample: str):
    with pytest.raises(ValueError, match="Invalid numeric sample"):
        parse_prometheus_text(sample)


def test_prometheus_parser_rejects_invalid_utf8_surrogates():
    malformed_line = 'up{impactgraph_component_id="api"} 1' + chr(0xD800)
    with pytest.raises(ValueError, match="valid UTF-8"):
        parse_prometheus_text(malformed_line)

    escaped_surrogate_label = r'up{note="\uD800"} 1'
    with pytest.raises(ValueError, match="valid UTF-8"):
        parse_prometheus_text(escaped_surrogate_label)


def test_observation_mapping_rejects_unbounded_labels_and_state_value_maps():
    with pytest.raises(ValueError):
        PrometheusObservationMapping(component_label="x" * 129)
    with pytest.raises(ValueError):
        PrometheusObservationMapping(state_metric_name="m" * 257)
    with pytest.raises(ValueError, match="state_values keys"):
        PrometheusObservationMapping(state_values={"x" * 33: State.HEALTHY})
    with pytest.raises(ValueError):
        PrometheusObservationMapping(state_values={str(index): State.HEALTHY for index in range(101)})


def test_observation_maps_explicit_component_states_and_up_fallback():
    report = observe_prometheus_snapshot(
        architecture(),
        '\n'.join([
            'impactgraph_component_state{impactgraph_component_id="api"} 1 1700000000000',
            'up{impactgraph_component_id="database"} 0 1700000000000',
            'process_cpu_seconds_total{impactgraph_component_id="cache"} 900',
        ]),
        observed_at_ms=1_700_000_000_000,
    )
    assert report.components_observed == 2
    assert report.components["api"].state == State.DEGRADED
    assert report.components["database"].state == State.UNAVAILABLE
    assert "cache" not in report.components


def test_observation_prefers_newest_state_metric_sample():
    report = observe_prometheus_snapshot(
        architecture(),
        '\n'.join([
            'impactgraph_component_state{impactgraph_component_id="api"} 2 1700000000000',
            'impactgraph_component_state{impactgraph_component_id="api"} 0 1700000000100',
        ]),
        observed_at_ms=1_700_000_000_100,
    )
    assert report.components["api"].state == State.HEALTHY
    assert report.components["api"].timestamp_ms == 1_700_000_000_100


def test_observation_does_not_apply_stale_future_or_conflicting_samples():
    report = observe_prometheus_snapshot(
        architecture(),
        '\n'.join([
            'impactgraph_component_state{impactgraph_component_id="api"} 2 1699999999000',
            'impactgraph_component_state{impactgraph_component_id="database"} 2 1700000000100',
            'impactgraph_component_state{impactgraph_component_id="cache"} 0 1700000000000',
            'impactgraph_component_state{impactgraph_component_id="cache"} 2 1700000000000',
        ]),
        observed_at_ms=1_700_000_000_000,
        mapping=PrometheusObservationMapping(stale_after_ms=500),
    )
    assert report.components == {}
    assert report.stale_components == ["api"]
    assert report.ambiguous_components == ["cache", "database"]


def test_observation_counts_relevant_samples_without_the_component_label():
    report = observe_prometheus_snapshot(
        architecture(),
        'up{job="api"} 1',
        observed_at_ms=1_700_000_000_000,
    )
    assert report.sample_count == 1
    assert report.samples_missing_component_label == 1
    assert report.components == {}
    assert any("did not include the configured component label" in warning for warning in report.warnings)


def test_observation_reports_unsupported_values_and_unknown_component_ids():
    report = observe_prometheus_snapshot(
        architecture(),
        '\n'.join([
            'impactgraph_component_state{impactgraph_component_id="api"} 9',
            'up{impactgraph_component_id="not-in-model"} 1',
        ]),
        observed_at_ms=1000,
    )
    assert report.unsupported_values == {"api": 9.0}
    assert report.unmapped_components == ["not-in-model"]


def test_observation_accepts_custom_metric_label_and_state_mapping():
    mapping = PrometheusObservationMapping(
        component_label="service_id",
        state_metric_name="service_health",
        availability_metric_name="target_up",
        state_values={"10": State.HEALTHY, "20": State.UNAVAILABLE},
    )
    report = observe_prometheus_snapshot(
        architecture(),
        'service_health{service_id="api"} 20',
        observed_at_ms=1234,
        mapping=mapping,
    )
    assert report.components["api"].state == State.UNAVAILABLE


@pytest.mark.parametrize(
    "exposition",
    [
        'up{impactgraph_component_id="api",impactgraph_component_id="db"} 1',
        'up{impactgraph_component_id=api} 1',
        'up{impactgraph_component_id="api",} 1',
        'up{impactgraph_component_id="api"} NaN',
        'up{impactgraph_component_id="api"} +Inf',
        'not a prometheus sample',
    ],
)
def test_prometheus_parser_rejects_malformed_or_non_finite_samples(exposition: str):
    with pytest.raises(ValueError):
        parse_prometheus_text(exposition)


def test_prometheus_parser_enforces_input_and_sample_limits():
    from impactgraph_resilience.observability import MAX_PROMETHEUS_BYTES, MAX_PROMETHEUS_SAMPLES

    with pytest.raises(ValueError, match="byte limit"):
        parse_prometheus_text("#" + ("x" * MAX_PROMETHEUS_BYTES))
    with pytest.raises(ValueError, match="sample limit"):
        parse_prometheus_text("up 1\n" * (MAX_PROMETHEUS_SAMPLES + 1))


def test_observed_component_state_is_used_as_simulation_baseline_and_root_cause():
    model = architecture()
    report = observe_prometheus_snapshot(
        model,
        'impactgraph_component_state{impactgraph_component_id="database"} 2 1700000000000',
        observed_at_ms=1_700_000_000_000,
    )
    observed_states = {key: value.state for key, value in report.components.items()}
    result = SimulationEngine(model).run(
        Scenario.model_validate({"scenario": {"id": "observed-baseline"}}),
        initial_states=observed_states,
    )
    assert result.states["database"] == "UNAVAILABLE"
    assert result.states["api"] == "UNAVAILABLE"
    assert any(event.policy == "observed_baseline" for event in result.trace)
    assert any(
        "observation:component:database" in event.root_fault_ids
        for event in result.trace if event.component == "api"
    )


def test_simulation_rejects_observed_states_for_unknown_components():
    model = architecture()
    scenario = Scenario.model_validate({"scenario": {"id": "unknown-observation"}})
    with pytest.raises(SimulationError, match="unknown component"):
        SimulationEngine(model).run(scenario, initial_states={"missing": State.UNAVAILABLE})
