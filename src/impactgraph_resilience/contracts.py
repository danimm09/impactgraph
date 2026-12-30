"""Resilience contract evaluation with component and aggregate assertions."""

from __future__ import annotations

from typing import Any

from .models import STATE_RANK, Architecture, PolicyFile, Scenario, State
from .simulation import SimulationEngine


class ContractError(ValueError):
    pass


def evaluate_contracts(
    architecture: Architecture,
    policy_file: PolicyFile,
    scenarios: dict[str, Scenario],
) -> dict[str, Any]:
    engine = SimulationEngine(architecture)
    known_components = set(architecture.component_map)
    results: list[dict[str, Any]] = []
    for policy in policy_file.policies:
        asserted_components = {
            *([policy.target] if policy.target else []),
            *policy.must_remain_healthy,
            *policy.must_remain_available,
            *policy.must_not_be_unavailable,
        }
        unknown = sorted(asserted_components - known_components)
        if unknown:
            raise ContractError(f"Policy {policy.id!r} references unknown component(s): {', '.join(unknown)}")
        for scenario_id in policy.scenarios:
            if scenario_id not in scenarios:
                raise ContractError(f"Policy {policy.id!r} references missing scenario {scenario_id!r}")
            simulation = engine.run(scenarios[scenario_id])
            assertions: list[dict[str, Any]] = []

            def add_assertion(
                name: str, expected: Any, actual: Any, passed: bool,
                subject: str | None = None, _assertions: list[dict[str, Any]] = assertions,
            ) -> None:
                _assertions.append({
                    "assertion": name,
                    "subject": subject,
                    "expected": expected,
                    "actual": actual,
                    "status": "PASS" if passed else "FAIL",
                })

            if policy.target and policy.maximum_state is not None:
                actual = State.parse(simulation.states[policy.target])
                expected = State(policy.maximum_state)
                add_assertion("maximum_state", expected.name, actual.name,
                              STATE_RANK[actual] <= STATE_RANK[expected], policy.target)
            for component_id in policy.must_remain_healthy:
                actual = simulation.states[component_id]
                add_assertion("must_remain_healthy", "HEALTHY", actual,
                              actual == State.HEALTHY.name, component_id)
            for component_id in policy.must_remain_available:
                actual = simulation.states[component_id]
                add_assertion("must_remain_available", "not UNAVAILABLE", actual,
                              actual != State.UNAVAILABLE.name, component_id)
            for component_id in policy.must_not_be_unavailable:
                actual = simulation.states[component_id]
                add_assertion("must_not_be_unavailable", "not UNAVAILABLE", actual,
                              actual != State.UNAVAILABLE.name, component_id)
            if policy.maximum_affected_components is not None:
                actual_count = len(simulation.affected_components)
                add_assertion("maximum_affected_components", policy.maximum_affected_components,
                              actual_count, actual_count <= policy.maximum_affected_components)
            if policy.maximum_unavailable_components is not None:
                actual_count = len(simulation.unavailable)
                add_assertion("maximum_unavailable_components", policy.maximum_unavailable_components,
                              actual_count, actual_count <= policy.maximum_unavailable_components)

            passed = all(item["status"] == "PASS" for item in assertions)
            result_item = {
                "policy_id": policy.id,
                "policy_description": policy.description,
                "scenario_id": scenario_id,
                "status": "PASS" if passed else "FAIL",
                "assertions": assertions,
                "explanation": (
                    f"{sum(item['status'] == 'PASS' for item in assertions)}/{len(assertions)} "
                    "resilience assertions passed."
                ),
                "simulation": simulation.to_dict(),
            }
            # Preserve the v0.1 result fields for consumers that used the
            # original single-target contract response format.
            if policy.target and policy.maximum_state is not None:
                result_item["target"] = policy.target
                result_item["expected_maximum_state"] = State(policy.maximum_state).name
                result_item["actual_state"] = simulation.states[policy.target]
            results.append(result_item)
    failures = sum(item["status"] == "FAIL" for item in results)
    return {
        "summary": {
            "total": len(results),
            "passed": len(results) - failures,
            "failed": failures,
            "status": "FAIL" if failures else "PASS",
        },
        "results": results,
    }
