from __future__ import annotations

import pytest

from impactgraph_resilience.models import Architecture
from impactgraph_resilience.temporal import TemporalScenario, TemporalSimulationEngine


def small_architecture() -> Architecture:
    return Architecture.model_validate({
        "version": 1,
        "components": [{"id": "consumer"}, {"id": "provider"}],
        "dependency_groups": [{
            "id": "service-edge",
            "consumer": "consumer",
            "providers": ["provider"],
            "mode": "all",
        }],
    })


def test_timeline_injects_and_recovers_component_fault_with_exact_dwell_time():
    timeline = TemporalScenario.model_validate({
        "scenario": {"id": "dwell"},
        "duration_ms": 2000,
        "sample_interval_ms": 1000,
        "events": [
            {"at_ms": 500, "action": "inject", "target": "provider"},
            {"at_ms": 1500, "action": "recover", "target": "provider"},
        ],
    })
    result = TemporalSimulationEngine(small_architecture()).run(timeline).to_dict()
    assert [sample["at_ms"] for sample in result["samples"]] == [0, 500, 1000, 1500, 2000]
    assert result["duration_by_component_ms"]["provider"] == {
        "HEALTHY": 1000, "DEGRADED": 0, "UNAVAILABLE": 1000,
    }
    assert result["duration_by_component_ms"]["consumer"] == {
        "HEALTHY": 1000, "DEGRADED": 0, "UNAVAILABLE": 1000,
    }


def test_timeline_supports_edge_failure_and_restoration():
    timeline = TemporalScenario.model_validate({
        "scenario": {"id": "edge-recovery"},
        "duration_ms": 1000,
        "sample_interval_ms": 1000,
        "events": [
            {"at_ms": 0, "action": "inject", "target_type": "dependency_edge", "target": "service-edge::provider"},
            {"at_ms": 500, "action": "recover", "target_type": "dependency_edge", "target": "service-edge::provider"},
        ],
    })
    result = TemporalSimulationEngine(small_architecture()).run(timeline).to_dict()
    assert result["samples"][0]["states"]["consumer"] == "UNAVAILABLE"
    assert result["samples"][1]["states"]["consumer"] == "HEALTHY"
    assert result["duration_by_component_ms"]["consumer"]["UNAVAILABLE"] == 500


def test_timeline_rejects_recovery_without_active_fault():
    timeline = TemporalScenario.model_validate({
        "scenario": {"id": "bad-recovery"},
        "duration_ms": 1000,
        "events": [{"at_ms": 500, "action": "recover", "target": "provider"}],
    })
    with pytest.raises(ValueError, match="no matching active fault"):
        TemporalSimulationEngine(small_architecture()).run(timeline)


def test_timeline_rejects_double_injection_without_intervening_recovery():
    timeline = TemporalScenario.model_validate({
        "scenario": {"id": "double-inject"},
        "duration_ms": 1000,
        "events": [
            {"at_ms": 100, "action": "inject", "target": "provider"},
            {"at_ms": 200, "action": "inject", "target": "provider", "state": "DEGRADED"},
        ],
    })
    with pytest.raises(ValueError, match="already active"):
        TemporalSimulationEngine(small_architecture()).run(timeline)


def test_timeline_rejects_unknown_dependency_edge():
    timeline = TemporalScenario.model_validate({
        "scenario": {"id": "unknown-edge"},
        "duration_ms": 1000,
        "events": [{
            "at_ms": 100, "action": "inject", "target_type": "dependency_edge",
            "target": "unknown::provider",
        }],
    })
    with pytest.raises(ValueError, match="Unknown dependency edge"):
        TemporalSimulationEngine(small_architecture()).run(timeline)


def test_timeline_bounds_sample_count_and_duplicate_timestamp_targets():
    with pytest.raises(ValueError, match="maximum is"):
        TemporalScenario.model_validate({
            "scenario": {"id": "too-many-points"},
            "duration_ms": 10_000,
            "sample_interval_ms": 1,
        })
    with pytest.raises(ValueError, match="only one event per target"):
        TemporalScenario.model_validate({
            "scenario": {"id": "same-time"},
            "duration_ms": 1000,
            "events": [
                {"at_ms": 100, "action": "inject", "target": "provider"},
                {"at_ms": 100, "action": "recover", "target": "provider"},
            ],
        })


def test_timeline_enforces_state_cell_budget():
    architecture = Architecture.model_validate({
        "version": 1,
        "components": [{"id": f"component-{index}"} for index in range(1000)],
    })
    timeline = TemporalScenario.model_validate({
        "scenario": {"id": "too-many-cells"},
        "duration_ms": 2000,
        "sample_interval_ms": 1,
    })
    with pytest.raises(ValueError, match="component state cells"):
        TemporalSimulationEngine(architecture).run(timeline)
