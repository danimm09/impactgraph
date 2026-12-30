"""Property-based invariants, with deterministic coverage when Hypothesis is unavailable."""
from __future__ import annotations

from itertools import permutations

import pytest

from impactgraph_resilience.models import Architecture, Scenario
from impactgraph_resilience.simulation import SimulationEngine

try:
    from hypothesis import given
    from hypothesis import strategies as st
except ImportError:  # Keep the invariant suite useful in minimal runtime environments.
    given = None
    st = None


def _fault_architecture(states: list[str]) -> tuple[Architecture, Scenario]:
    components = [{"id": f"node-{index}"} for index in range(len(states))]
    architecture = Architecture.model_validate({"version": 1, "components": components})
    faults = [
        {"target": f"node-{index}", "state": state}
        for index, state in enumerate(states)
    ]
    scenario = Scenario.model_validate({
        "version": 1,
        "scenario": {"id": "property"},
        "faults": faults,
    })
    return architecture, scenario


def _fail_open_graph(ids: tuple[str, str, str, str, str], reverse: bool = False):
    consumer, x_mid, p_provider, z_mid, r_provider = ids
    components = [
        {"id": consumer},
        {"id": x_mid},
        {"id": p_provider, "initial_state": "DEGRADED"},
        {"id": z_mid},
        {"id": r_provider},
    ]
    if reverse:
        components.reverse()
    architecture = Architecture.model_validate({
        "version": 1,
        "components": components,
        "dependency_groups": [
            {"id": "x-p", "consumer": x_mid, "providers": [p_provider], "mode": "all"},
            {"id": "z-r", "consumer": z_mid, "providers": [r_provider], "mode": "all"},
            {"id": "x-z", "consumer": x_mid, "providers": [z_mid], "mode": "all"},
            {"id": "consumer-fail-open", "consumer": consumer, "providers": [x_mid],
             "mode": "all", "on_below_threshold": "fail_open"},
        ],
    })
    scenario = Scenario.model_validate({
        "version": 1,
        "scenario": {"id": "fail-open-order-invariance"},
        "faults": [{"target": r_provider, "state": "UNAVAILABLE"}],
    })
    return architecture, scenario


def _group_order_architecture(group_order: tuple[str, ...]) -> tuple[Architecture, Scenario]:
    groups_by_id = {
        "g-a": {"id": "g-a", "consumer": "consumer", "providers": ["provider-a"], "mode": "all"},
        "g-b": {"id": "g-b", "consumer": "consumer", "providers": ["provider-b"], "mode": "all", "on_below_threshold": "degrade"},
        "g-c": {"id": "g-c", "consumer": "consumer", "providers": ["provider-b"], "mode": "optional", "on_below_threshold": "fail_open"},
    }
    architecture = Architecture.model_validate({
        "version": 1,
        "components": [{"id": item} for item in ["provider-a", "provider-b", "consumer"]],
        "dependency_groups": [groups_by_id[item] for item in group_order],
    })
    scenario = Scenario.model_validate({
        "version": 1,
        "scenario": {"id": "group-order"},
        "faults": [
            {"target": "provider-a", "state": "DEGRADED"},
            {"target": "provider-b", "state": "UNAVAILABLE"},
        ],
    })
    return architecture, scenario


if given is not None and st is not None:
    @given(st.lists(st.sampled_from(["DEGRADED", "UNAVAILABLE"]), min_size=1, max_size=8))
    def test_injected_faults_never_produce_a_healthier_target(states):
        architecture, scenario = _fault_architecture(states)
        result = SimulationEngine(architecture).run(scenario)
        for index, state in enumerate(states):
            assert result.states[f"node-{index}"] == state

    @given(st.permutations(["alpha", "bravo", "charlie", "delta", "echo"]))
    def test_fail_open_semantics_are_invariant_to_component_identifiers_and_order(ids):
        architecture, scenario = _fail_open_graph(tuple(ids))
        result = SimulationEngine(architecture).run(scenario)
        consumer, x_mid, _, _, _ = ids
        assert result.states[x_mid] == "UNAVAILABLE"
        assert result.states[consumer] == "HEALTHY"

    @given(st.permutations(["g-a", "g-b", "g-c"]))
    def test_dependency_group_declaration_order_does_not_change_final_states(group_order):
        architecture, scenario = _group_order_architecture(tuple(group_order))
        result = SimulationEngine(architecture).run(scenario)
        assert result.states["consumer"] == "DEGRADED"
else:
    @pytest.mark.parametrize("states", [
        ["DEGRADED"], ["UNAVAILABLE"], ["DEGRADED", "UNAVAILABLE"],
        ["UNAVAILABLE", "DEGRADED", "UNAVAILABLE"],
    ])
    def test_injected_faults_never_produce_a_healthier_target(states):
        architecture, scenario = _fault_architecture(states)
        result = SimulationEngine(architecture).run(scenario)
        for index, state in enumerate(states):
            assert result.states[f"node-{index}"] == state

    def test_fail_open_semantics_are_invariant_to_component_identifiers_and_order():
        for ids in permutations(("alpha", "bravo", "charlie", "delta", "echo")):
            for reverse in (False, True):
                architecture, scenario = _fail_open_graph(tuple(ids), reverse=reverse)
                result = SimulationEngine(architecture).run(scenario)
                consumer, x_mid, _, _, _ = ids
                assert result.states[x_mid] == "UNAVAILABLE"
                assert result.states[consumer] == "HEALTHY"

    def test_dependency_group_declaration_order_does_not_change_final_states():
        expected = None
        for order in permutations(("g-a", "g-b", "g-c")):
            architecture, scenario = _group_order_architecture(order)
            result = SimulationEngine(architecture).run(scenario)
            states = result.states
            assert states["consumer"] == "DEGRADED"
            if expected is None:
                expected = states
            assert states == expected
