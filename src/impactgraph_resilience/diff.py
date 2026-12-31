"""Architecture model diffing and resilience-regression assessment."""

from __future__ import annotations

from typing import Any

from .analysis import analyze_architecture
from .models import STATE_RANK, Architecture, State


def _index(items: list[Any], key: str = "id") -> dict[str, dict[str, Any]]:
    return {getattr(item, key): item.model_dump(mode="json") for item in items}


def diff_architectures(
    before: Architecture,
    after: Architecture,
    *,
    max_scenarios: int = 500,
) -> dict[str, Any]:
    """Compare structure and resilience under bounded component/domain outage scenarios."""
    before_components = _index(before.components)
    after_components = _index(after.components)
    before_groups = _index(before.dependency_groups)
    after_groups = _index(after.dependency_groups)
    before_domains = _index(before.failure_domains)
    after_domains = _index(after.failure_domains)

    added_components = sorted(set(after_components) - set(before_components))
    removed_components = sorted(set(before_components) - set(after_components))
    changed_components = [
        {"id": item_id, "before": before_components[item_id], "after": after_components[item_id]}
        for item_id in sorted(set(before_components) & set(after_components))
        if before_components[item_id] != after_components[item_id]
    ]
    added_groups = sorted(set(after_groups) - set(before_groups))
    removed_groups = sorted(set(before_groups) - set(after_groups))
    changed_groups = [
        {"id": item_id, "before": before_groups[item_id], "after": after_groups[item_id]}
        for item_id in sorted(set(before_groups) & set(after_groups))
        if before_groups[item_id] != after_groups[item_id]
    ]
    added_domains = sorted(set(after_domains) - set(before_domains))
    removed_domains = sorted(set(before_domains) - set(after_domains))
    changed_domains = [
        {"id": item_id, "before": before_domains[item_id], "after": after_domains[item_id]}
        for item_id in sorted(set(before_domains) & set(after_domains))
        if before_domains[item_id] != after_domains[item_id]
    ]

    # Ask analysis for the per-fault state deltas. Reusing these outcomes avoids
    # executing a second full set of single-fault scenarios for each side.
    before_analysis = analyze_architecture(
        before, include_single_failure_outcomes=True, max_scenarios=max_scenarios,
    )
    after_analysis = analyze_architecture(
        after, include_single_failure_outcomes=True, max_scenarios=max_scenarios,
    )
    simulation_comparison_supported = (
        before_analysis["analysis_complete"] and after_analysis["analysis_complete"]
    )
    single_point_comparison_supported = simulation_comparison_supported
    before_caps = {
        component.id for component in before.components
        if component.kind == "capability" and component.criticality == "critical"
    }
    after_caps = {
        component.id for component in after.components
        if component.kind == "capability" and component.criticality == "critical"
    }
    common_caps = sorted(before_caps & after_caps)
    common_capability_ids = set(common_caps)
    baseline_regressions: list[dict[str, str]] = []
    baseline_improvements: list[dict[str, str]] = []
    if simulation_comparison_supported:
        before_baseline_states = before_analysis["baseline_critical_capability_states"]
        after_baseline_states = after_analysis["baseline_critical_capability_states"]
        for capability in common_caps:
            before_state = before_baseline_states[capability]
            after_state = after_baseline_states[capability]
            if STATE_RANK[State.parse(after_state)] > STATE_RANK[State.parse(before_state)]:
                baseline_regressions.append({
                    "capability": capability,
                    "before_state": before_state,
                    "after_state": after_state,
                })
            elif STATE_RANK[State.parse(after_state)] < STATE_RANK[State.parse(before_state)]:
                baseline_improvements.append({
                    "capability": capability,
                    "before_state": before_state,
                    "after_state": after_state,
                })
    # Component-level SPOF summaries must be projected onto capabilities that
    # exist on both sides. Otherwise deleting a critical capability would make
    # its former provider appear to have become resilient.
    before_spofs = {
        item["component"]
        for item in before_analysis["single_points_of_failure"]
        if set(item["critical_capabilities_lost"]) & common_capability_ids
    }
    after_spofs = {
        item["component"]
        for item in after_analysis["single_points_of_failure"]
        if set(item["critical_capabilities_lost"]) & common_capability_ids
    }
    if not single_point_comparison_supported:
        before_spofs = set()
        after_spofs = set()
    before_outcomes = before_analysis.get("single_failure_outcomes", {})
    after_outcomes = after_analysis.get("single_failure_outcomes", {})
    before_domain_outcomes = before_analysis.get("failure_domain_outcomes", {})
    after_domain_outcomes = after_analysis.get("failure_domain_outcomes", {})
    before_domains = set(before_analysis.get("failure_domain_targets", []))
    after_domains = set(after_analysis.get("failure_domain_targets", []))
    all_domains = sorted(before_domains & after_domains)
    uncompared_failure_domains = {
        "added_in_after": sorted(after_domains - before_domains),
        "removed_from_after": sorted(before_domains - after_domains),
    }
    common_components = set(before_components) & set(after_components)
    compared_targets = sorted((set(before_outcomes) | set(after_outcomes)) & common_components)

    regression_results: list[dict[str, Any]] = []
    if simulation_comparison_supported:
        before_baseline = before_analysis["baseline_critical_capability_states"]
        after_baseline = after_analysis["baseline_critical_capability_states"]
        for target in compared_targets:
            before_target = before_outcomes.get(target, {})
            after_target = after_outcomes.get(target, {})
            for capability in common_caps:
                before_state = before_target.get(capability, before_baseline[capability])
                after_state = after_target.get(capability, after_baseline[capability])
                if STATE_RANK[State.parse(after_state)] > STATE_RANK[State.parse(before_state)]:
                    regression_results.append({
                        "fault_target": target,
                        "capability": capability,
                        "before_state": before_state,
                        "after_state": after_state,
                        "change": "regression",
                    })
                elif STATE_RANK[State.parse(after_state)] < STATE_RANK[State.parse(before_state)]:
                    regression_results.append({
                        "fault_target": target,
                        "capability": capability,
                        "before_state": before_state,
                        "after_state": after_state,
                        "change": "improvement",
                    })

    regressions = [item for item in regression_results if item["change"] == "regression"]
    improvements = [item for item in regression_results if item["change"] == "improvement"]

    domain_regression_results: list[dict[str, Any]] = []
    if simulation_comparison_supported:
        before_baseline = before_analysis["baseline_critical_capability_states"]
        after_baseline = after_analysis["baseline_critical_capability_states"]
        for domain in all_domains:
            before_domain = before_domain_outcomes.get(domain, {})
            after_domain = after_domain_outcomes.get(domain, {})
            for capability in common_caps:
                before_state = before_domain.get(capability, before_baseline[capability])
                after_state = after_domain.get(capability, after_baseline[capability])
                if STATE_RANK[State.parse(after_state)] > STATE_RANK[State.parse(before_state)]:
                    domain_regression_results.append({
                        "failure_domain": domain,
                        "capability": capability,
                        "before_state": before_state,
                        "after_state": after_state,
                        "change": "regression",
                    })
                elif STATE_RANK[State.parse(after_state)] < STATE_RANK[State.parse(before_state)]:
                    domain_regression_results.append({
                        "failure_domain": domain,
                        "capability": capability,
                        "before_state": before_state,
                        "after_state": after_state,
                        "change": "improvement",
                    })
    domain_regressions = [item for item in domain_regression_results if item["change"] == "regression"]
    domain_improvements = [item for item in domain_regression_results if item["change"] == "improvement"]
    new_spofs = sorted(after_spofs - before_spofs)
    common_fault_targets = {
        component_id
        for component_id in common_components
        if before_components[component_id]["kind"] != "capability"
        and after_components[component_id]["kind"] != "capability"
    }
    # Removing a component is a structural change, not evidence that its
    # former single-point dependency was made resilient.
    resolved_spofs = sorted((before_spofs - after_spofs) & common_fault_targets)
    simulation_error = None
    if not simulation_comparison_supported:
        if not before_analysis["simulation_supported"] or not after_analysis["simulation_supported"]:
            simulation_error = "At least one architecture contains dependency cycles; cyclic models are not simulated."
        else:
            limits = [before_analysis["analysis_limit"], after_analysis["analysis_limit"]]
            exceeded = [item for item in limits if item["exceeded"]]
            simulation_error = (
                "At least one architecture exceeds the scenario limit: "
                + ", ".join(
                    f"{item['estimated_scenarios']} required / {item['max_scenarios']} allowed"
                    for item in exceeded
                )
                + ". Increase --max-scenarios after considering the analysis cost."
            )
    return {
        "before_system": before.system.model_dump(mode="json"),
        "after_system": after.system.model_dump(mode="json"),
        "structural_changes": {
            "components": {
                "added": added_components,
                "removed": removed_components,
                "changed": changed_components,
            },
            "dependency_groups": {
                "added": added_groups,
                "removed": removed_groups,
                "changed": changed_groups,
            },
            "failure_domains": {
                "added": added_domains,
                "removed": removed_domains,
                "changed": changed_domains,
            },
        },
        "resilience": {
            "simulation_comparison_supported": simulation_comparison_supported,
            "single_point_comparison_supported": single_point_comparison_supported,
            "simulation_error": simulation_error,
            "baseline_regressions": baseline_regressions,
            "baseline_improvements": baseline_improvements,
            "new_single_points_of_failure": new_spofs,
            "resolved_single_points_of_failure": resolved_spofs,
            "regressions": regressions,
            "improvements": improvements,
            "failure_domain_regressions": domain_regressions,
            "failure_domain_improvements": domain_improvements,
            "compared_failure_targets": len(compared_targets),
            "compared_failure_domains": len(all_domains) if simulation_comparison_supported else 0,
            "uncompared_failure_domains": uncompared_failure_domains,
            "compared_critical_capabilities": len(common_caps),
            "analysis_limits": {
                "before": before_analysis["analysis_limit"],
                "after": after_analysis["analysis_limit"],
            },
        },
        "summary": {
            "added_components": len(added_components),
            "removed_components": len(removed_components),
            "changed_components": len(changed_components),
            "added_dependency_groups": len(added_groups),
            "removed_dependency_groups": len(removed_groups),
            "changed_dependency_groups": len(changed_groups),
            "added_failure_domains": len(added_domains),
            "removed_failure_domains": len(removed_domains),
            "changed_failure_domains": len(changed_domains),
            "baseline_resilience_regressions": len(baseline_regressions),
            "baseline_resilience_improvements": len(baseline_improvements),
            "resilience_regressions": len(regressions),
            "resilience_improvements": len(improvements),
            "failure_domain_regressions": len(domain_regressions),
            "failure_domain_improvements": len(domain_improvements),
            "new_single_points_of_failure": len(new_spofs),
            "resolved_single_points_of_failure": len(resolved_spofs),
        },
        "assumptions": [
            "Resilience comparison injects one UNAVAILABLE component fault at a time into common modeled components that can reach a critical capability in either architecture.",
            "Only critical capabilities present in both models are compared for state regressions.",
            "Baseline critical-capability states are compared separately from injected component and failure-domain outage outcomes.",
            "Single-point-of-failure comparison is derived from each model's declared critical capabilities.",
            "Failure-domain outage outcomes are compared by shared effective label; parent-domain outages affect all descendant memberships.",
            "Failure-domain hierarchy additions, removals, and parent changes are reported as structural changes.",
            "Components outside the reverse dependency closure cannot affect a critical capability in that model and are not simulated as isolated fault targets.",
            "This is a deterministic model comparison, not a prediction of production failure rates or a complete multi-fault equivalence proof.",
        ],
    }
