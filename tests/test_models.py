from pathlib import Path

import pytest
from pydantic import ValidationError

from impactgraph_resilience.loader import load_scenario
from impactgraph_resilience.models import Architecture

ROOT = Path(__file__).resolve().parents[1]


def test_example_architecture_loads(ecommerce_architecture):
    assert len(ecommerce_architecture.components) == 12
    assert len(ecommerce_architecture.dependency_groups) == 7


def test_unknown_provider_is_rejected():
    payload = {
        "version": 1,
        "components": [{"id": "api"}],
        "dependency_groups": [{"id": "g", "consumer": "api", "providers": ["missing"]}],
    }
    with pytest.raises(ValidationError, match="unknown providers"):
        Architecture.model_validate(payload)


def test_duplicate_component_id_is_rejected():
    payload = {"version": 1, "components": [{"id": "api"}, {"id": "api"}]}
    with pytest.raises(ValidationError, match="unique"):
        Architecture.model_validate(payload)


def test_quorum_requires_threshold():
    payload = {
        "version": 1,
        "components": [{"id": "api"}, {"id": "db"}],
        "dependency_groups": [{"id": "g", "consumer": "api", "providers": ["db"], "mode": "quorum"}],
    }
    with pytest.raises(ValidationError, match="quorum requires min_available"):
        Architecture.model_validate(payload)


def test_scenario_loader_reads_failure_domain_fault():
    scenario = load_scenario(ROOT / "examples/ecommerce/scenarios/zone-a-outage.yaml")
    assert scenario.faults[0].target_type == "failure_domain"
    assert scenario.faults[0].target == "zone:zone-a"


def test_dependency_cycles_are_detected_without_rejecting_model():
    from impactgraph_resilience.graph import find_cycles

    architecture = Architecture.model_validate({
        "version": 1,
        "components": [{"id": "service-a"}, {"id": "service-b"}, {"id": "service-c"}],
        "dependency_groups": [
            {"id": "a-b", "consumer": "service-a", "providers": ["service-b"]},
            {"id": "b-a", "consumer": "service-b", "providers": ["service-a"]},
        ],
    })
    assert find_cycles(architecture) == [["service-a", "service-b"]]
