"""Architecture-level resilience analysis using reproducible simulations."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Any

from .graph import find_cycles
from .indexing import ArchitectureIndex
from .models import STATE_RANK, Architecture, Scenario, State
from .simulation import SimulationEngine

MAX_ANALYSIS_SCENARIOS = 500


@dataclass(frozen=True)
class Finding:
    id: str
    severity: str
    title: str
    description: str
    affected_components: tuple[str, ...]
    recommendation: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "severity": self.severity,
            "title": self.title,
            "description": self.description,
            "affected_components": list(self.affected_components),
            "recommendation": self.recommendation,
        }


def _scenario_id(prefix: str, target: str) -> str:
    """Build a valid, bounded, collision-resistant scenario ID from arbitrary labels."""
    slug = re.sub(r"[^A-Za-z0-9_.:-]+", "-", target).strip("-._:") or "target"
    digest = hashlib.sha256(target.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}-{slug[:80]}-{digest}"[:128]


def _scenario(scenario_id: str, faults: list[dict[str, Any]]) -> Scenario:
    return Scenario.model_validate({
        "version": 1,
        "scenario": {"id": scenario_id, "name": scenario_id.replace("-", " ").title()},
        "faults": faults,
    })


def _critical_dependency_closure(
    architecture: Architecture,
    critical_capabilities: list[str],
    index: ArchitectureIndex | None = None,
) -> set[str]:
    """Return every component that can reach a critical capability via dependencies."""
    graph_index = index or ArchitectureIndex.build(architecture)
    visited = set(critical_capabilities)
    pending = list(critical_capabilities)
    while pending:
        consumer = pending.pop()
        for group in graph_index.groups_by_consumer.get(consumer, ()):
            for provider in group.providers:
                if provider not in visited:
                    visited.add(provider)
                    pending.append(provider)
    return visited


def analyze_architecture(
    architecture: Architecture,
    *,
    include_single_failure_outcomes: bool = False,
    max_scenarios: int = MAX_ANALYSIS_SCENARIOS,
) -> dict[str, Any]:
    """Analyze modeled single faults and failure domains affecting critical capabilities.

    Components outside the reverse dependency closure of critical capabilities are
    excluded from isolated-fault simulation: by definition, they cannot affect any
    critical capability in the declared graph. Detailed per-target state deltas are
    optionally returned for reuse by Architecture Diff, avoiding duplicate runs.
    """
    if max_scenarios < 1:
        raise ValueError("max_scenarios must be at least 1")
    index = ArchitectureIndex.build(architecture)
    components = index.components
    findings: list[Finding] = []
    cycles = find_cycles(architecture)
    for cycle_index, cycle in enumerate(cycles, start=1):
        findings.append(Finding(
            id=f"cycle-{cycle_index}", severity="critical",
            title="Dependency cycle prevents deterministic simulation",
            description=("The current dependency policy language includes non-monotone fail_open behavior. "
                          "A cyclic graph can have no unique fixed point, so ImpactGraph refuses to simulate it. "
                          f"Cycle members: {', '.join(cycle)}."),
            affected_components=tuple(cycle),
            recommendation="Break the dependency cycle or model the shared capability as a separate component before running scenarios.",
        ))

    for group in architecture.dependency_groups:
        if group.provenance != "declared":
            findings.append(Finding(
                id=f"unconfirmed-provenance-{group.id}",
                severity="warning" if group.provenance == "inferred" else "info",
                title="Dependency relationship requires provenance review",
                description=(f"Dependency group '{group.id}' has provenance '{group.provenance}'. "
                             f"Evidence: {group.evidence or 'not supplied'}"),
                affected_components=tuple(sorted([group.consumer, *group.providers])),
                recommendation="Review the evidence and confirm whether this relationship should affect simulation semantics. Imported or observed metadata is not automatically a required runtime dependency.",
            ))
        if group.mode not in ("any", "quorum") or len(group.providers) < 2:
            continue
        providers_domains = {
            provider: set(index.effective_failure_domains(provider))
            for provider in group.providers
        }
        domain_members: dict[str, list[str]] = {}
        for provider, domains in providers_domains.items():
            for domain in domains:
                domain_members.setdefault(domain, []).append(provider)
        for domain, members in sorted(domain_members.items()):
            if len(members) >= 2:
                finding_id = (
                    f"shared-domain-{group.id}"
                    if len(domain_members) == 1 and len(members) == len(group.providers)
                    else f"shared-domain-{group.id}-{domain}"
                )
                findings.append(Finding(
                    id=finding_id, severity="warning",
                    title="Redundant providers share a failure domain",
                    description=(f"Providers {', '.join(sorted(members))} in dependency group '{group.id}' "
                                  f"share failure domain '{domain}'. A common-cause outage removes multiple "
                                  "members of the redundancy group."),
                    affected_components=tuple(sorted(members)),
                    recommendation="Distribute redundant providers across independently operated failure domains, and declare their full failure-domain hierarchy.",
                ))
        missing_placement = sorted(provider for provider, domains in providers_domains.items() if not domains)
        if missing_placement:
            findings.append(Finding(
                id=f"unknown-domain-{group.id}", severity="info",
                title="Redundancy independence is not fully modeled",
                description=(f"Providers {', '.join(missing_placement)} in group '{group.id}' have no declared "
                              "failure-domain membership. ImpactGraph cannot determine whether these providers "
                              "share infrastructure."),
                affected_components=tuple(sorted(group.providers)),
                recommendation="Declare provider memberships such as cloud, region, zone, cluster, and shared-storage domains. Unknown placement is not evidence of independence.",
            ))

    unconnected_capabilities = [
        component.id for component in architecture.components
        if component.kind == "capability" and not index.groups_by_consumer.get(component.id)
    ]
    for capability in sorted(unconnected_capabilities):
        findings.append(Finding(
            id=f"unmodeled-capability-{capability}", severity="info",
            title="Capability has no modeled requirements",
            description=f"Capability '{capability}' has no dependency groups, so its availability cannot be meaningfully evaluated.",
            affected_components=(capability,),
            recommendation="Add dependency groups describing the components required by this capability.",
        ))

    # Model-quality checks are descriptive rather than automatic assumptions:
    # missing placement is unknown, and an isolated component may be intentional.
    referenced_domains = {
        domain for memberships in index.effective_domains_by_component.values()
        for domain in memberships
    }
    for component in architecture.components:
        if component.kind != "capability" and component.criticality in {"high", "critical"} \
                and not index.effective_failure_domains(component.id):
            findings.append(Finding(
                id=f"unplaced-critical-component-{component.id}",
                severity="info",
                title="Critical component has no modeled failure-domain placement",
                description=(f"Component '{component.id}' is marked {component.criticality} but has no declared "
                             "failure-domain membership. ImpactGraph cannot assess its infrastructure isolation."),
                affected_components=(component.id,),
                recommendation="Declare provider, region, zone, cluster, host, storage, and network memberships where they are known; absence of metadata is not evidence of independence.",
            ))
        if (component.kind != "capability" and not index.groups_by_consumer.get(component.id)
                and not index.consumers_by_provider.get(component.id)):
            findings.append(Finding(
                id=f"isolated-component-{component.id}",
                severity="info",
                title="Component is isolated in the declared dependency graph",
                description=f"Component '{component.id}' has no incoming or outgoing modeled dependency relationships.",
                affected_components=(component.id,),
                recommendation="Confirm that the component is intentionally outside the modeled critical paths, or add its dependency relationships.",
            ))
    for domain_id in sorted(set(index.failure_domains) - referenced_domains):
        findings.append(Finding(
            id=f"unused-failure-domain-{domain_id}",
            severity="info",
            title="Failure domain is declared but unused",
            description=f"Failure domain '{domain_id}' is not assigned to any component or inherited by one.",
            affected_components=(),
            recommendation="Assign the domain to modeled components or remove the unused declaration to keep the fault model precise.",
        ))

    critical_capabilities = sorted(
        component.id for component in architecture.components
        if component.kind == "capability" and component.criticality == "critical"
    )
    if not critical_capabilities:
        findings.append(Finding(
            id="no-critical-capabilities", severity="info",
            title="No critical business capabilities are declared",
            description="ImpactGraph has no critical capability targets against which to evaluate component or domain failures.",
            affected_components=(),
            recommendation="Mark user-visible capabilities as critical and model their required dependency groups to enable resilience impact analysis.",
        ))

    dependency_closure = _critical_dependency_closure(architecture, critical_capabilities, index)
    fault_targets = sorted(
        component_id for component_id in dependency_closure
        if components[component_id].kind != "capability"
    )
    domains = sorted({
        domain for component_id in dependency_closure
        for domain in index.effective_failure_domains(component_id)
    })

    single_points: list[dict[str, Any]] = []
    domain_impacts: list[dict[str, Any]] = []
    single_failure_outcomes: dict[str, dict[str, str]] = {}
    failure_domain_outcomes: dict[str, dict[str, str]] = {}
    baseline_states: dict[str, str] = {}
    simulation_supported = not bool(cycles)
    estimated_scenarios = 1 + len(fault_targets) + len(domains)
    analysis_complete = simulation_supported and estimated_scenarios <= max_scenarios
    if simulation_supported and not analysis_complete:
        findings.append(Finding(
            id="analysis-scenario-limit", severity="warning",
            title="Analysis scenario limit exceeded",
            description=(f"A complete analysis requires {estimated_scenarios} scenarios, exceeding the configured "
                         f"limit of {max_scenarios}. ImpactGraph skipped simulation analysis rather than returning "
                         "partial results that could be mistaken for a complete assessment."),
            affected_components=tuple(sorted(set(fault_targets))),
            recommendation="Increase --max-scenarios after reviewing the expected runtime, or split the architecture into smaller critical subsystems.",
        ))

    if analysis_complete:
        engine = SimulationEngine(architecture, index=index)
        baseline = engine.run(_scenario("baseline", []))
        baseline_states = {
            capability: baseline.states[capability]
            for capability in critical_capabilities
        }
        for capability, state in baseline_states.items():
            if state == State.UNAVAILABLE.name:
                findings.append(Finding(
                    id=f"baseline-unavailable-{capability}", severity="critical",
                    title="Critical capability unavailable in baseline",
                    description=f"Critical capability '{capability}' is already UNAVAILABLE before any scenario fault is injected.",
                    affected_components=(capability,),
                    recommendation="Review initial states and dependency requirements before relying on scenario results.",
                ))
            elif state == State.DEGRADED.name:
                findings.append(Finding(
                    id=f"baseline-degraded-{capability}", severity="warning",
                    title="Critical capability degraded in baseline",
                    description=f"Critical capability '{capability}' starts in DEGRADED state under the configured model.",
                    affected_components=(capability,),
                    recommendation="Review initial component states and dependency policies.",
                ))

        for component_id in fault_targets:
            result = engine.run(_scenario(
                _scenario_id("single-failure", component_id),
                [{"target": component_id, "state": "UNAVAILABLE", "reason": "Single-failure analysis"}],
            ))
            changed_states = {
                capability: result.states[capability]
                for capability in critical_capabilities
                if result.states[capability] != baseline_states[capability]
            }
            if include_single_failure_outcomes and changed_states:
                single_failure_outcomes[component_id] = changed_states
            impacted = [
                capability for capability in critical_capabilities
                if baseline_states[capability] != State.UNAVAILABLE.name
                and result.states[capability] == State.UNAVAILABLE.name
            ]
            if impacted:
                single_points.append({"component": component_id, "critical_capabilities_lost": impacted})
                findings.append(Finding(
                    id=f"single-point-{component_id}", severity="critical",
                    title="Single point of failure",
                    description=(f"An isolated failure of '{component_id}' makes critical capability "
                                  f"{', '.join(impacted)} unavailable in this model."),
                    affected_components=tuple([component_id, *impacted]),
                    recommendation="Introduce a genuinely independent alternative, revise the dependency policy, or explicitly document the accepted failure mode.",
                ))

        # Domain testing catches common-cause combinations such as two of
        # three quorum providers sharing a zone even when no domain is shared
        # by every provider in the group.
        for domain in domains:
            result = engine.run(_scenario(
                _scenario_id("domain-failure", domain),
                [{"target": domain, "target_type": "failure_domain", "state": "UNAVAILABLE",
                  "reason": "Failure-domain resilience analysis"}],
            ))
            changed_domain_states = {
                capability: result.states[capability]
                for capability in critical_capabilities
                if result.states[capability] != baseline_states[capability]
            }
            if include_single_failure_outcomes and changed_domain_states:
                failure_domain_outcomes[domain] = changed_domain_states
            lost = [
                capability for capability in critical_capabilities
                if baseline_states[capability] != State.UNAVAILABLE.name
                and result.states[capability] == State.UNAVAILABLE.name
            ]
            degraded = [
                capability for capability in critical_capabilities
                if STATE_RANK[State.parse(result.states[capability])] > STATE_RANK[State.parse(baseline_states[capability])]
                and capability not in lost
            ]
            if lost or degraded:
                domain_impacts.append({
                    "failure_domain": domain,
                    "critical_capabilities_unavailable": lost,
                    "critical_capabilities_degraded": degraded,
                })
                description = f"An outage of failure domain '{domain}'"
                if lost:
                    description += f" makes {', '.join(lost)} unavailable"
                if degraded:
                    description += (" and degrades " if lost else " degrades ") + ", ".join(degraded)
                description += "."
                findings.append(Finding(
                    id=f"domain-impact-{domain}",
                    severity="critical" if lost else "warning",
                    title="Failure-domain outage impacts critical capabilities",
                    description=description,
                    affected_components=tuple(sorted({
                        component.id for component in architecture.components
                        if domain in index.effective_failure_domains(component.id)
                    } | set(lost) | set(degraded))),
                    recommendation="Review placement, quorum requirements, failover behavior, and shared infrastructure within this domain.",
                ))

    severity_order = {"critical": 0, "warning": 1, "info": 2}
    findings.sort(key=lambda item: (severity_order.get(item.severity, 9), item.id))
    component_counts: dict[str, int] = {}
    for component in architecture.components:
        component_counts[component.kind] = component_counts.get(component.kind, 0) + 1
    baseline_unavailable = [
        capability for capability in critical_capabilities
        if baseline_states.get(capability) == State.UNAVAILABLE.name
    ]
    baseline_degraded = [
        capability for capability in critical_capabilities
        if baseline_states.get(capability) == State.DEGRADED.name
    ]
    result: dict[str, Any] = {
        "system": architecture.system.model_dump(mode="json"),
        "summary": {
            "components": len(architecture.components),
            "dependency_groups": len(architecture.dependency_groups),
            "capabilities": sum(1 for item in architecture.components if item.kind == "capability"),
            "critical_capabilities": len(critical_capabilities),
            "baseline_unavailable_critical_capabilities": len(baseline_unavailable),
            "baseline_degraded_critical_capabilities": len(baseline_degraded),
            "single_component_faults_analyzed": len(fault_targets) if analysis_complete else 0,
            "failure_domains_analyzed": len(domains) if analysis_complete else 0,
            "single_points_of_failure": len(single_points),
            "failure_domain_impacts": len(domain_impacts),
            "findings": len(findings),
            "unplaced_high_criticality_components": sum(
                1 for finding in findings if finding.id.startswith("unplaced-critical-component-")
            ),
            "isolated_non_capability_components": sum(
                1 for finding in findings if finding.id.startswith("isolated-component-")
            ),
            "unused_failure_domains": sum(
                1 for finding in findings if finding.id.startswith("unused-failure-domain-")
            ),
        },
        "simulation_supported": simulation_supported,
        "analysis_complete": analysis_complete,
        "analysis_limit": {
            "max_scenarios": max_scenarios,
            "estimated_scenarios": estimated_scenarios,
            "exceeded": simulation_supported and not analysis_complete,
        },
        "component_counts_by_kind": dict(sorted(component_counts.items())),
        "cycles": cycles,
        "single_points_of_failure": single_points,
        "failure_domain_impacts": domain_impacts,
        "findings": [finding.to_dict() for finding in findings],
        "assumptions": [
            "Analysis is only as complete as the supplied architecture model.",
            "A single-point finding means one modeled component failure makes a critical capability UNAVAILABLE under configured policies.",
            "Only the reverse dependency closure of declared critical capabilities is isolated-fault tested; components outside it cannot affect those capabilities in the supplied graph.",
            "Failure-domain analysis injects an outage into each explicitly declared domain membership in that dependency closure.",
            "Components without domain membership are treated as unknown, not as independent.",
            "Cyclic dependency graphs are detected but not simulated because current policies do not guarantee a unique fixed point.",
            "No empirical failure probabilities are inferred or invented.",
        ],
    }
    if include_single_failure_outcomes:
        result["baseline_critical_capability_states"] = baseline_states
        result["single_failure_outcomes"] = single_failure_outcomes
        result["failure_domain_targets"] = domains if analysis_complete else []
        result["failure_domain_outcomes"] = failure_domain_outcomes
    return result
