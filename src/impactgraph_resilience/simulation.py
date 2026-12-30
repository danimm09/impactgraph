"""Deterministic, order-independent static failure propagation engine.

The v1 model is deliberately acyclic. Dependency groups may be non-monotone
(``fail_open`` can remove a dependency contribution), so a generic fixed-point
iteration over cyclic graphs can select an order-dependent or arbitrary fixed
point. We reject cycles and evaluate a DAG once, providers before consumers.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .graph import topological_providers_first
from .indexing import ArchitectureIndex
from .models import STATE_RANK, Architecture, DependencyGroup, Scenario, State, worse_state


@dataclass(frozen=True)
class PropagationEvent:
    event_id: str
    iteration: int
    component: str
    previous_state: str
    new_state: str
    dependency_group: str | None
    providers: tuple[str, ...]
    policy: str
    explanation: str
    cause_event_ids: tuple[str, ...] = ()
    root_fault_ids: tuple[str, ...] = ()
    contribution_state: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "iteration": self.iteration,
            "component": self.component,
            "previous_state": self.previous_state,
            "new_state": self.new_state,
            "dependency_group": self.dependency_group,
            "providers": list(self.providers),
            "policy": self.policy,
            "explanation": self.explanation,
            "cause_event_ids": list(self.cause_event_ids),
            "root_fault_ids": list(self.root_fault_ids),
            "contribution_state": self.contribution_state,
        }


@dataclass(frozen=True)
class SimulationResult:
    scenario_id: str
    scenario_name: str
    states: dict[str, str]
    affected_components: tuple[str, ...]
    trace: tuple[PropagationEvent, ...]
    injected_faults: tuple[str, ...]
    iteration_count: int

    @property
    def unavailable(self) -> tuple[str, ...]:
        return tuple(sorted(k for k, v in self.states.items() if v == State.UNAVAILABLE.name))

    @property
    def degraded(self) -> tuple[str, ...]:
        return tuple(sorted(k for k, v in self.states.items() if v == State.DEGRADED.name))

    def to_dict(self) -> dict[str, Any]:
        return {
            "scenario": {"id": self.scenario_id, "name": self.scenario_name},
            "summary": {
                "component_count": len(self.states),
                "affected_count": len(self.affected_components),
                "degraded_count": len(self.degraded),
                "unavailable_count": len(self.unavailable),
                "iterations": self.iteration_count,
                "trace_events": len(self.trace),
            },
            "states": dict(sorted(self.states.items())),
            "affected_components": list(self.affected_components),
            "degraded_components": list(self.degraded),
            "unavailable_components": list(self.unavailable),
            "injected_faults": list(self.injected_faults),
            "trace": [event.to_dict() for event in self.trace],
        }


class SimulationError(ValueError):
    """Raised when a scenario cannot be simulated unambiguously."""


class SimulationEngine:
    """Simulate failures against a validated architecture model.

    Component state is the worst of its declared initial/fault state and the
    contributions from its dependency groups. Each dependency group is
    evaluated once after all its providers, so ``fail_open`` cannot retain a
    stale intermediate degradation. Multiple groups combine by worst-state
    semantics. The model is immutable during a run.
    """

    def __init__(self, architecture: Architecture, *, index: ArchitectureIndex | None = None):
        self.architecture = architecture
        self.index = index or ArchitectureIndex.build(architecture)
        self.components = self.index.components
        self.groups_by_consumer = self.index.groups_by_consumer
        self.order = topological_providers_first(architecture, self.index)
        self.depth = self._calculate_depth()

    def _calculate_depth(self) -> dict[str, int]:
        depth = {component_id: 0 for component_id in self.order}
        for component_id in self.order:
            for group in self.groups_by_consumer.get(component_id, []):
                depth[component_id] = max(
                    depth[component_id],
                    1 + max((depth[provider] for provider in group.providers), default=-1),
                )
        return depth

    @staticmethod
    def _evaluate_group(
        group: DependencyGroup, states: dict[str, State],
        failed_edges: set[tuple[str, str]] | frozenset[tuple[str, str]] = frozenset(),
    ) -> tuple[State, str, str, tuple[str, ...]]:
        provider_states = {
            provider: State.UNAVAILABLE if (group.id, provider) in failed_edges else states[provider]
            for provider in group.providers
        }
        healthy_count = sum(state == State.HEALTHY for state in provider_states.values())
        available_count = sum(state != State.UNAVAILABLE for state in provider_states.values())
        non_healthy = tuple(sorted(
            provider for provider, state in provider_states.items() if state != State.HEALTHY
        ))
        all_healthy = healthy_count == len(provider_states)

        if group.mode == "all":
            if all_healthy:
                return State.HEALTHY, "All required providers are healthy.", "none", ()
            if available_count == len(provider_states):
                return State.DEGRADED, "All required providers remain available, but at least one is degraded.", "provider_degraded", non_healthy
            policy = group.on_below_threshold or "fail_closed"
            return SimulationEngine._apply_policy(policy), (
                f"Required dependency threshold not met: {available_count}/{len(provider_states)} available."
            ), policy, non_healthy

        if group.mode in ("any", "quorum"):
            threshold = 1 if group.mode == "any" else int(group.min_available or 1)
            if available_count < threshold:
                policy = group.on_below_threshold or "fail_closed"
                return SimulationEngine._apply_policy(policy), (
                    f"Dependency threshold not met: {available_count} available, {threshold} required."
                ), policy, non_healthy
            if all_healthy:
                return State.HEALTHY, f"All providers in {group.mode} group are healthy.", "none", ()
            return State.DEGRADED, (
                f"Requirement is met ({available_count}/{len(provider_states)} available; "
                f"{healthy_count} healthy), but health or redundancy is reduced."
            ), "redundancy_degraded", non_healthy

        if group.mode == "optional":
            if all_healthy:
                return State.HEALTHY, "Optional providers are healthy.", "none", ()
            policy = group.on_below_threshold or "degrade"
            return SimulationEngine._apply_policy(policy), "An optional provider is not healthy.", policy, non_healthy

        raise SimulationError(f"Unsupported dependency mode: {group.mode}")

    @staticmethod
    def _apply_policy(policy: str) -> State:
        if policy == "fail_closed":
            return State.UNAVAILABLE
        if policy == "degrade":
            return State.DEGRADED
        if policy == "fail_open":
            return State.HEALTHY
        raise SimulationError(f"Unsupported dependency policy: {policy}")

    def run(
        self,
        scenario: Scenario,
        *,
        dependency_edge_faults: set[tuple[str, str]] | frozenset[tuple[str, str]] | None = None,
        initial_states: Mapping[str, State | str] | None = None,
    ) -> SimulationResult:
        active_edge_faults = frozenset(dependency_edge_faults or ())
        known_edges = {
            (group.id, provider)
            for group in self.architecture.dependency_groups
            for provider in group.providers
        }
        unknown_edges = sorted(active_edge_faults - known_edges)
        if unknown_edges:
            labels = [f"{group_id}::{provider_id}" for group_id, provider_id in unknown_edges]
            raise SimulationError(f"Scenario references unknown dependency edge(s): {', '.join(labels)}")
        effective_domains = self.index.effective_domains_by_component
        known_domains = set(self.index.failure_domains) | {
            domain for domains in effective_domains.values() for domain in domains
        }
        unknown_components = sorted({
            fault.target for fault in scenario.faults if fault.target_type == "component"
        } - set(self.components))
        unknown_domains = sorted({
            fault.target for fault in scenario.faults if fault.target_type == "failure_domain"
        } - known_domains)
        if unknown_components or unknown_domains:
            unknown = [*(f"component:{item}" for item in unknown_components),
                       *(f"failure_domain:{item}" for item in unknown_domains)]
            raise SimulationError(f"Scenario references unknown target(s): {', '.join(unknown)}")

        declared_states = {
            component.id: State(component.initial_state) for component in self.architecture.components
        }
        observed_states: dict[str, State] = {}
        if initial_states is not None:
            unknown_observations = sorted(set(initial_states) - set(self.components))
            if unknown_observations:
                raise SimulationError(
                    "Observed states reference unknown component(s): "
                    + ", ".join(unknown_observations)
                )
            try:
                observed_states = {
                    component_id: State(state)
                    for component_id, state in initial_states.items()
                }
            except ValueError as exc:
                raise SimulationError(str(exc)) from exc
        states: dict[str, State] = {**declared_states, **observed_states}
        trace: list[PropagationEvent] = []
        injected: list[str] = []
        event_ids_by_component: dict[str, list[str]] = {key: [] for key in self.components}
        roots_by_component: dict[str, set[str]] = {key: set() for key in self.components}
        for component_id, state in states.items():
            if state != State.HEALTHY:
                root_id = (
                    f"observation:component:{component_id}"
                    if component_id in observed_states
                    else f"initial:{component_id}"
                )
                roots_by_component[component_id].add(root_id)
        sequence = 0

        def next_event_id() -> str:
            nonlocal sequence
            sequence += 1
            return f"event-{sequence:05d}"

        for component_id, observed_state in sorted(observed_states.items()):
            declared_state = declared_states[component_id]
            root_id = f"observation:component:{component_id}"
            event_id = f"observation-event:component:{component_id}"
            trace.append(PropagationEvent(
                event_id=event_id,
                iteration=0,
                component=component_id,
                previous_state=declared_state.name,
                new_state=observed_state.name,
                dependency_group=None,
                providers=(),
                policy="observed_baseline",
                explanation="Component baseline state supplied by an explicit external observation snapshot.",
                root_fault_ids=(root_id,) if observed_state != State.HEALTHY else (),
                contribution_state=observed_state.name,
            ))
            event_ids_by_component[component_id].append(event_id)
            if observed_state != State.HEALTHY:
                roots_by_component[component_id].add(root_id)

        for group_id, provider_id in sorted(active_edge_faults):
            injected.append(f"dependency_edge:{group_id}::{provider_id}")

        pre_fault_states = dict(states)
        for fault in sorted(scenario.faults, key=lambda item: (item.target_type, item.target)):
            if fault.target_type == "component":
                targets = [fault.target]
            else:
                targets = sorted(
                    component.id for component in self.architecture.components
                    if fault.target in effective_domains[component.id]
                )
            injected.append(f"{fault.target_type}:{fault.target}")
            root_id = f"fault:{fault.target_type}:{fault.target}"
            fault_state = State(fault.state)
            for target in targets:
                old = states[target]
                new = worse_state(old, fault_state)
                # A stronger direct cause replaces weaker baseline/fault causes.
                if new != old:
                    event_id = next_event_id()
                    trace.append(PropagationEvent(
                        event_id=event_id,
                        iteration=0,
                        component=target,
                        previous_state=old.name,
                        new_state=new.name,
                        dependency_group=None,
                        providers=(),
                        policy="injected",
                        explanation=f"{fault.reason} (target: {fault.target_type}:{fault.target})",
                        root_fault_ids=(root_id,),
                        contribution_state=fault_state.name,
                    ))
                    roots_by_component[target] = {root_id}
                    event_ids_by_component[target] = [event_id]
                # A same-severity fault is an independent root only when an
                # earlier scenario fault has already raised the state above
                # its declared/observed baseline. Repeating the baseline state
                # does not manufacture a new cause.
                elif (
                    fault_state == old
                    and STATE_RANK[old] > STATE_RANK[pre_fault_states[target]]
                ):
                    event_id = next_event_id()
                    trace.append(PropagationEvent(
                        event_id=event_id,
                        iteration=0,
                        component=target,
                        previous_state=old.name,
                        new_state=new.name,
                        dependency_group=None,
                        providers=(),
                        policy="injected",
                        explanation=f"{fault.reason} (target: {fault.target_type}:{fault.target})",
                        root_fault_ids=(root_id,),
                        contribution_state=fault_state.name,
                    ))
                    roots_by_component[target].add(root_id)
                    event_ids_by_component[target].append(event_id)
                states[target] = new

        # All providers are evaluated before their consumers. Components that
        # have multiple groups combine those group contributions against the
        # declared/faulted base state; fail_open never erases another group's
        # impact and never leaves a stale intermediate state.
        base_states = dict(states)
        max_depth = 0
        for component_id in self.order:
            max_depth = max(max_depth, self.depth[component_id])
            groups = sorted(self.groups_by_consumer.get(component_id, []), key=lambda item: item.id)
            current = base_states[component_id]
            for group in groups:
                contribution, explanation, policy, providers = self._evaluate_group(
                    group, states, active_edge_faults
                )
                candidate = worse_state(current, contribution)
                if contribution != State.HEALTHY:
                    cause_events = sorted({
                        event_id for provider in providers
                        for event_id in event_ids_by_component[provider]
                    })
                    root_fault_set = {
                        root for provider in providers for root in roots_by_component[provider]
                    }
                    root_fault_set.update(
                        f"fault:dependency_edge:{group.id}::{provider}"
                        for provider in providers
                        if (group.id, provider) in active_edge_faults
                    )
                    root_faults = sorted(root_fault_set)
                    if not root_faults:
                        root_faults = sorted({f"initial:{provider}" for provider in providers})
                    event_id = next_event_id()
                    trace.append(PropagationEvent(
                        event_id=event_id,
                        iteration=self.depth[component_id],
                        component=component_id,
                        previous_state=current.name,
                        new_state=candidate.name,
                        dependency_group=group.id,
                        providers=providers,
                        policy=policy,
                        explanation=explanation,
                        cause_event_ids=tuple(cause_events),
                        root_fault_ids=tuple(root_faults),
                        contribution_state=contribution.name,
                    ))
                    # Stronger contributions replace weaker causes; equally
                    # severe groups remain independent explanations. Weaker
                    # contributions stay visible locally but are not propagated.
                    if STATE_RANK[contribution] > STATE_RANK[current]:
                        event_ids_by_component[component_id] = [event_id]
                        roots_by_component[component_id] = set(root_faults)
                    elif STATE_RANK[contribution] == STATE_RANK[current]:
                        event_ids_by_component[component_id].append(event_id)
                        roots_by_component[component_id].update(root_faults)
                current = candidate
            states[component_id] = current

        final_states = {key: value.name for key, value in states.items()}
        affected = tuple(sorted(key for key, value in states.items() if value != State.HEALTHY))
        return SimulationResult(
            scenario_id=scenario.id,
            scenario_name=scenario.name,
            states=final_states,
            affected_components=affected,
            trace=tuple(trace),
            injected_faults=tuple(injected),
            iteration_count=max_depth,
        )
