"""Bounded, deterministic minimum component cut-set analysis.

A component cut set is a set of modeled component outages that makes a critical
capability UNAVAILABLE. Returned sets are inclusion-minimal under the declared
simulation semantics; no probabilities or empirical availability are inferred.
"""
from __future__ import annotations

from itertools import combinations
from typing import Any

from .analysis import _critical_dependency_closure, _scenario, _scenario_id
from .graph import find_cycles
from .indexing import ArchitectureIndex
from .models import Architecture, State
from .simulation import SimulationEngine, SimulationError


def find_minimal_cut_sets(
    architecture: Architecture,
    *,
    max_order: int = 3,
    max_scenarios: int = 2_000,
    max_combinations: int = 20_000,
) -> dict[str, Any]:
    """Find inclusion-minimal sets of component failures for critical capabilities.

    Enumeration is exact within the configured order, simulation budget, and
    candidate-combination budget. If either budget is exhausted the result is
    explicitly marked incomplete; callers must not treat it as a complete
    cut-set inventory.
    """
    if not 1 <= max_order <= 5:
        raise ValueError("max_order must be between 1 and 5")
    if max_scenarios < 1:
        raise ValueError("max_scenarios must be at least 1")
    if max_combinations < 1:
        raise ValueError("max_combinations must be at least 1")

    index = ArchitectureIndex.build(architecture)
    critical = sorted(
        item.id for item in architecture.components
        if item.kind == "capability" and item.criticality == "critical"
    )
    cycles = find_cycles(architecture)
    empty_assumptions = [
        "Only component-level UNAVAILABLE faults are enumerated; failure-domain outages remain in the separate domain analysis.",
        "A cut set is inclusion-minimal under the declared deterministic dependency policies.",
        "The model does not assign failure probabilities, availability percentages, or operational likelihoods.",
        "Results are limited to the configured maximum order, scenario budget, and candidate-combination budget.",
    ]
    if cycles:
        return {
            "supported": False,
            "complete": False,
            "reason": "Cyclic dependency graphs are not simulated by the current policy semantics.",
            "scope": "component-level deterministic outages in the declared architecture model",
            "max_order": max_order,
            "max_scenarios": max_scenarios,
            "max_combinations": max_combinations,
            "scenarios_evaluated": 0,
            "combinations_considered": 0,
            "candidate_components": 0,
            "critical_capabilities": critical,
            "baseline_unavailable_capabilities": [],
            "baseline_evaluable_capabilities": [],
            "cut_sets": [],
            "failure_importance": [],
            "assumptions": empty_assumptions,
        }

    if not critical:
        return {
            "supported": True,
            "complete": True,
            "reason": "No critical capabilities are declared; there are no cut-set targets to evaluate.",
            "scope": "component-level deterministic outages in the declared architecture model",
            "max_order": max_order,
            "max_scenarios": max_scenarios,
            "max_combinations": max_combinations,
            "scenarios_evaluated": 0,
            "combinations_considered": 0,
            "candidate_components": 0,
            "critical_capabilities": [],
            "baseline_unavailable_capabilities": [],
            "baseline_evaluable_capabilities": [],
            "cut_sets": [],
            "failure_importance": [],
            "assumptions": empty_assumptions,
        }

    closure = _critical_dependency_closure(architecture, critical, index)
    candidates = sorted(
        component_id for component_id in closure
        if index.components[component_id].kind != "capability"
    )
    engine = SimulationEngine(architecture, index=index)
    baseline = engine.run(_scenario("cut-set-baseline", []))
    evaluable = [cap for cap in critical if baseline.states[cap] != State.UNAVAILABLE.name]
    baseline_unavailable = sorted(set(critical) - set(evaluable))
    minimal_by_capability: dict[str, list[frozenset[str]]] = {cap: [] for cap in evaluable}
    cut_records: list[dict[str, Any]] = []
    evaluated = 1  # baseline consumes one simulation from the budget
    complete = True
    exhausted = False
    combination_exhausted = False
    combinations_considered = 0

    for order in range(1, min(max_order, len(candidates)) + 1) if evaluable else ():
        for candidate_tuple in combinations(candidates, order):
            if combinations_considered >= max_combinations:
                complete = False
                combination_exhausted = True
                break
            combinations_considered += 1
            candidate_set = frozenset(candidate_tuple)
            # A superset of an already known minimal cut cannot be minimal for
            # that capability. Skip simulation only when every evaluable
            # capability is already covered by one of its known subsets.
            relevant = [
                capability for capability in evaluable
                if not any(existing.issubset(candidate_set)
                           for existing in minimal_by_capability[capability])
            ]
            if not relevant:
                continue
            if evaluated >= max_scenarios:
                complete = False
                exhausted = True
                break

            scenario = _scenario(
                _scenario_id("component-cut", "|".join(candidate_tuple)),
                [{"target": item, "state": "UNAVAILABLE", "reason": "Minimal cut-set enumeration"}
                 for item in candidate_tuple],
            )
            result = engine.run(scenario)
            evaluated += 1
            for capability in relevant:
                if result.states[capability] != State.UNAVAILABLE.name:
                    continue
                minimal_by_capability[capability].append(candidate_set)
                cut_records.append({
                    "capability": capability,
                    "components": list(candidate_tuple),
                    "order": order,
                })
        if exhausted or combination_exhausted:
            break

    cut_records.sort(key=lambda item: (item["capability"], item["order"], item["components"]))
    importance: dict[str, dict[str, Any]] = {}
    for record in cut_records:
        for component_id in record["components"]:
            entry = importance.setdefault(component_id, {
                "component": component_id,
                "minimal_cut_sets": 0,
                "critical_capabilities": set(),
                "highest_observed_order": 0,
            })
            entry["minimal_cut_sets"] += 1
            entry["critical_capabilities"].add(record["capability"])
            entry["highest_observed_order"] = max(entry["highest_observed_order"], record["order"])

    ranked_importance = [
        {
            **item,
            "critical_capabilities": sorted(item["critical_capabilities"]),
            "capability_count": len(item["critical_capabilities"]),
        }
        for item in importance.values()
    ]
    ranked_importance.sort(key=lambda item: (
        -item["capability_count"], -item["minimal_cut_sets"], item["component"]
    ))

    return {
        "supported": True,
        "complete": complete,
        "reason": (
            None if complete else
            "Candidate-combination budget exhausted; returned cut sets are incomplete."
            if combination_exhausted else
            "Scenario budget exhausted; returned cut sets are incomplete."
        ),
        "scope": "component-level deterministic outages in the declared architecture model",
        "max_order": max_order,
        "max_scenarios": max_scenarios,
        "max_combinations": max_combinations,
        "scenarios_evaluated": evaluated,
        "combinations_considered": combinations_considered,
        "candidate_components": len(candidates),
        "critical_capabilities": critical,
        "baseline_unavailable_capabilities": baseline_unavailable,
        "baseline_evaluable_capabilities": evaluable,
        "cut_sets": cut_records,
        "failure_importance": ranked_importance,
        "assumptions": [
            *empty_assumptions,
            "A partial result caused by the scenario or candidate-combination budget is not a complete cut-set inventory.",
            "Capabilities already UNAVAILABLE in the baseline are excluded from additional-failure cut-set evaluation.",
        ],
    }

