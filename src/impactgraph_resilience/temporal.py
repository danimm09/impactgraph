"""Bounded deterministic discrete-event failure and recovery simulation.

This module models stepwise component/dependency states over a user-supplied
timeline. It does not simulate latency, throughput, retries, queues, or
probability distributions.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import Field, model_validator

from .models import Architecture, Fault, Scenario, State, StrictModel
from .simulation import SimulationEngine, SimulationError

MAX_TEMPORAL_DURATION_MS = 86_400_000
MAX_TEMPORAL_EVENTS = 500
MAX_TEMPORAL_SAMPLES = 2_000
MAX_TEMPORAL_STATE_CELLS = 200_000


class TemporalEvent(StrictModel):
    """Inject or clear one modeled fault at an exact offset from t=0."""

    at_ms: int = Field(ge=0, le=MAX_TEMPORAL_DURATION_MS)
    action: Literal["inject", "recover"]
    target_type: Literal["component", "failure_domain", "dependency_edge"] = "component"
    target: str = Field(min_length=1, max_length=256)
    state: Literal[State.DEGRADED, State.UNAVAILABLE] | None = None
    reason: str = Field(default="Temporal scenario event", min_length=1, max_length=2000)

    @model_validator(mode="after")
    def validate_event(self) -> TemporalEvent:
        target = self.target.strip()
        reason = self.reason.strip()
        if not target:
            raise ValueError("Temporal event target cannot be blank")
        if not reason:
            raise ValueError("Temporal event reason cannot be blank")
        if self.action == "inject" and self.state is None:
            object.__setattr__(self, "state", State.UNAVAILABLE)
        if self.action == "recover" and self.state is not None:
            raise ValueError("Recovery events must not specify a state")
        if self.target_type == "dependency_edge":
            parts = target.split("::")
            if len(parts) != 2 or not all(parts):
                raise ValueError("Dependency-edge targets must use group_id::provider_id")
        elif "::" in target:
            raise ValueError("The :: separator is reserved for dependency-edge targets")
        object.__setattr__(self, "target", target)
        object.__setattr__(self, "reason", reason)
        return self

    @property
    def key(self) -> tuple[str, str]:
        return self.target_type, self.target


class TemporalScenario(StrictModel):
    """A bounded set of exact fault/recovery events and sampling interval."""

    version: Literal[1] = 1
    scenario: dict[str, str]
    duration_ms: int = Field(default=60_000, ge=1, le=MAX_TEMPORAL_DURATION_MS)
    sample_interval_ms: int = Field(default=1_000, ge=1, le=MAX_TEMPORAL_DURATION_MS)
    events: list[TemporalEvent] = Field(default_factory=list, max_length=MAX_TEMPORAL_EVENTS)

    @model_validator(mode="after")
    def validate_timeline(self) -> TemporalScenario:
        scenario_id = self.scenario.get("id")
        if not isinstance(scenario_id, str) or not scenario_id.strip():
            raise ValueError("Temporal scenario requires a non-empty scenario.id")
        if len(scenario_id) > 128:
            raise ValueError("Temporal scenario.id cannot exceed 128 characters")
        if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]*", scenario_id) is None:
            raise ValueError("Temporal scenario.id must use the architecture ID character set")
        unknown = set(self.scenario) - {"id", "name"}
        if unknown:
            raise ValueError(f"Unknown temporal scenario metadata fields: {', '.join(sorted(unknown))}")
        name = self.scenario.get("name")
        if name is not None and len(name) > 256:
            raise ValueError("Temporal scenario.name cannot exceed 256 characters")
        for event in self.events:
            if event.at_ms > self.duration_ms:
                raise ValueError(
                    f"Event at {event.at_ms} ms exceeds timeline duration {self.duration_ms} ms"
                )
        identities = [(event.at_ms, event.key) for event in self.events]
        if len(identities) != len(set(identities)):
            raise ValueError("A temporal scenario may contain only one event per target at each timestamp")
        point_count = self.duration_ms // self.sample_interval_ms + 1
        if self.duration_ms % self.sample_interval_ms:
            point_count += 1
        additional_event_times = {
            event.at_ms for event in self.events
            if event.at_ms != self.duration_ms and event.at_ms % self.sample_interval_ms != 0
        }
        point_count += len(additional_event_times)
        if point_count > MAX_TEMPORAL_SAMPLES:
            raise ValueError(
                f"Timeline creates {point_count} sample points; maximum is {MAX_TEMPORAL_SAMPLES}. "
                "Increase sample_interval_ms or shorten duration_ms."
            )
        return self

    @property
    def id(self) -> str:
        return self.scenario["id"]

    @property
    def name(self) -> str:
        return self.scenario.get("name") or self.id


@dataclass(frozen=True)
class TemporalSimulationResult:
    """Immutable output of a deterministic timeline simulation."""

    scenario_id: str
    scenario_name: str
    duration_ms: int
    sample_interval_ms: int
    samples: tuple[dict[str, Any], ...]
    duration_by_component_ms: dict[str, dict[str, int]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "scenario": {"id": self.scenario_id, "name": self.scenario_name},
            "summary": {
                "duration_ms": self.duration_ms,
                "sample_interval_ms": self.sample_interval_ms,
                "sample_count": len(self.samples),
                "component_count": len(self.duration_by_component_ms),
            },
            "samples": [dict(sample) for sample in self.samples],
            "duration_by_component_ms": {
                key: dict(value) for key, value in sorted(self.duration_by_component_ms.items())
            },
        }


class TemporalSimulationEngine:
    """Evaluate the existing static engine at bounded event/sample boundaries."""

    def __init__(self, architecture: Architecture):
        self.architecture = architecture
        self.engine = SimulationEngine(architecture)
        self.components = set(self.engine.components)
        self.domains = set(self.engine.index.failure_domains) | {
            domain
            for memberships in self.engine.index.effective_domains_by_component.values()
            for domain in memberships
        }
        self.edges = {
            (group.id, provider)
            for group in architecture.dependency_groups
            for provider in group.providers
        }

    def run(self, timeline: TemporalScenario) -> TemporalSimulationResult:
        times = set(range(0, timeline.duration_ms + 1, timeline.sample_interval_ms))
        times.add(timeline.duration_ms)
        times.update(event.at_ms for event in timeline.events)
        ordered_times = sorted(times)
        if len(ordered_times) > MAX_TEMPORAL_SAMPLES:
            raise SimulationError(f"Timeline exceeds the {MAX_TEMPORAL_SAMPLES}-sample safety limit")
        state_cells = len(ordered_times) * len(self.components)
        if state_cells > MAX_TEMPORAL_STATE_CELLS:
            raise SimulationError(
                f"Timeline would produce {state_cells} component state cells; "
                f"maximum is {MAX_TEMPORAL_STATE_CELLS}. Increase sample_interval_ms or shorten duration_ms."
            )

        for event in timeline.events:
            if event.target_type == "component" and event.target not in self.components:
                raise SimulationError(f"Unknown component target in temporal event: {event.target}")
            if event.target_type == "failure_domain" and event.target not in self.domains:
                raise SimulationError(f"Unknown failure-domain target in temporal event: {event.target}")
            if event.target_type == "dependency_edge":
                group_id, _, provider_id = event.target.partition("::")
                if (group_id, provider_id) not in self.edges:
                    raise SimulationError(f"Unknown dependency edge in temporal event: {event.target}")

        events_by_time: dict[int, list[TemporalEvent]] = {}
        for event in timeline.events:
            events_by_time.setdefault(event.at_ms, []).append(event)
        for events in events_by_time.values():
            events.sort(key=lambda item: (item.target_type, item.target))

        active: dict[tuple[str, str], TemporalEvent] = {}
        samples: list[dict[str, Any]] = []
        durations = {
            component_id: {"HEALTHY": 0, "DEGRADED": 0, "UNAVAILABLE": 0}
            for component_id in sorted(self.components)
        }
        previous_time = 0
        previous_states: dict[str, str] | None = None

        for at_ms in ordered_times:
            for event in events_by_time.get(at_ms, []):
                if event.action == "inject":
                    if event.key in active:
                        raise SimulationError(
                            f"Cannot inject {event.target_type}:{event.target} at {at_ms} ms; "
                            "the fault is already active. Recover it first."
                        )
                    active[event.key] = event
                else:
                    if event.key not in active:
                        raise SimulationError(
                            f"Cannot recover {event.target_type}:{event.target} at {at_ms} ms; "
                            "no matching active fault exists."
                        )
                    del active[event.key]

            static_faults: list[Fault] = []
            edge_faults: set[tuple[str, str]] = set()
            for (target_type, target), event in sorted(active.items()):
                if target_type == "dependency_edge":
                    group_id, _, provider_id = target.partition("::")
                    edge_faults.add((group_id, provider_id))
                else:
                    static_faults.append(Fault(
                        target=target,
                        target_type=target_type,
                        state=event.state or State.UNAVAILABLE,
                        reason=event.reason,
                    ))
            static_scenario = Scenario.model_validate({
                "version": 1,
                "scenario": {
                    "id": f"{timeline.id[:105]}-t{at_ms}",
                    "name": f"{timeline.name} at {at_ms} ms",
                },
                "faults": static_faults,
            })
            result = self.engine.run(static_scenario, dependency_edge_faults=edge_faults)
            states = result.states

            if previous_states is not None:
                elapsed = at_ms - previous_time
                for component_id, state in previous_states.items():
                    durations[component_id][state] += elapsed
            samples.append({
                "at_ms": at_ms,
                "states": dict(sorted(states.items())),
                "affected_components": list(result.affected_components),
                "trace_events": len(result.trace),
                "active_faults": [f"{kind}:{target}" for kind, target in sorted(active)],
            })
            previous_time = at_ms
            previous_states = states

        for component_id, state_durations in durations.items():
            total = sum(state_durations.values())
            if total != timeline.duration_ms:
                raise SimulationError(
                    f"Internal timeline duration invariant failed for {component_id}: "
                    f"{total} != {timeline.duration_ms}"
                )
        return TemporalSimulationResult(
            scenario_id=timeline.id,
            scenario_name=timeline.name,
            duration_ms=timeline.duration_ms,
            sample_interval_ms=timeline.sample_interval_ms,
            samples=tuple(samples),
            duration_by_component_ms=durations,
        )
