"""Typed domain models for ImpactGraph Resilience."""
from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class State(str, Enum):
    """Named component state. Ordering is defined by STATE_RANK."""

    HEALTHY = "HEALTHY"
    DEGRADED = "DEGRADED"
    UNAVAILABLE = "UNAVAILABLE"

    @classmethod
    def parse(cls, value: str | State) -> State:
        if isinstance(value, cls):
            return value
        try:
            return cls[str(value).upper()]
        except KeyError as exc:
            raise ValueError(f"Unknown state: {value!r}") from exc

    def label(self) -> str:
        return self.value


STATE_RANK = {State.HEALTHY: 0, State.DEGRADED: 1, State.UNAVAILABLE: 2}


def worse_state(left: State, right: State) -> State:
    return left if STATE_RANK[left] >= STATE_RANK[right] else right


ComponentKind = Literal[
    "service", "gateway", "database", "cache", "queue", "external",
    "load_balancer", "region", "availability_zone", "capability", "other",
]
Criticality = Literal["low", "medium", "high", "critical"]
DependencyMode = Literal["all", "any", "quorum", "optional"]
FailurePolicy = Literal["fail_closed", "degrade", "fail_open"]
DependencyProvenance = Literal["declared", "imported", "observed", "inferred"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class SystemMetadata(StrictModel):
    id: str | None = Field(default=None, max_length=128)
    name: str | None = Field(default=None, max_length=256)
    description: str | None = Field(default=None, max_length=2000)




class FailureDomain(StrictModel):
    """A hierarchical infrastructure fault boundary."""

    id: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
    kind: Literal["provider", "region", "zone", "cluster", "host", "storage", "network", "custom"] = "custom"
    parent_id: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=1000)


class ScenarioMetadata(StrictModel):
    id: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
    name: str | None = Field(default=None, max_length=256)
    description: str | None = Field(default=None, max_length=2000)


class Component(StrictModel):
    id: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
    name: str | None = Field(default=None, max_length=256)
    kind: ComponentKind = "service"
    criticality: Criticality = "medium"
    failure_domain: str | None = Field(default=None, min_length=1, max_length=128)
    failure_domains: list[str] = Field(default_factory=list, max_length=50)
    initial_state: State = State.HEALTHY
    description: str | None = Field(default=None, max_length=2000)
    tags: list[str] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def validate_failure_domains(self) -> Component:
        normalized_singular = self.failure_domain.strip() if self.failure_domain is not None else None
        if normalized_singular == "":
            raise ValueError("failure_domain cannot be blank")
        normalized = [item.strip() for item in self.failure_domains]
        if any(not item for item in normalized):
            raise ValueError("failure_domains cannot contain blank values")
        if any(len(item) > 128 for item in normalized):
            raise ValueError("failure-domain labels cannot exceed 128 characters")
        if len(set(normalized)) != len(normalized):
            raise ValueError("failure_domains cannot contain duplicates after whitespace normalization")
        normalized_tags = [item.strip() for item in self.tags]
        if any(not item for item in normalized_tags):
            raise ValueError("tags cannot contain blank values")
        if any(len(item) > 128 for item in normalized_tags):
            raise ValueError("component tags cannot exceed 128 characters")
        object.__setattr__(self, "failure_domain", normalized_singular)
        object.__setattr__(self, "failure_domains", sorted(normalized))
        object.__setattr__(self, "tags", sorted(set(normalized_tags)))
        if normalized_singular and normalized_singular in normalized:
            raise ValueError("failure_domain is already included in failure_domains")
        return self

    @property
    def all_failure_domains(self) -> tuple[str, ...]:
        """Return explicit domain memberships, retaining the v1 singular field."""
        return tuple(sorted(([self.failure_domain] if self.failure_domain else []) + self.failure_domains))


class DependencyGroup(StrictModel):
    """A consumer's logical requirement over one or more providers."""

    id: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
    consumer: str = Field(min_length=1, max_length=128)
    providers: list[str] = Field(min_length=1, max_length=1000)
    mode: DependencyMode = "all"
    min_available: int | None = Field(default=None, ge=1)
    on_below_threshold: FailurePolicy | None = None
    description: str | None = Field(default=None, max_length=2000)
    provenance: DependencyProvenance = "declared"
    evidence: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def normalize_policy(self) -> DependencyGroup:
        normalized_providers = [provider.strip() for provider in self.providers]
        if any(not provider for provider in normalized_providers):
            raise ValueError(f"Dependency group {self.id!r} contains a blank provider ID")
        if len(set(normalized_providers)) != len(normalized_providers):
            raise ValueError(f"Dependency group {self.id!r} contains duplicate providers")
        object.__setattr__(self, "providers", sorted(normalized_providers))
        normalized_consumer = self.consumer.strip()
        if not normalized_consumer:
            raise ValueError(f"Dependency group {self.id!r} has a blank consumer ID")
        object.__setattr__(self, "consumer", normalized_consumer)
        if self.consumer in self.providers:
            raise ValueError(f"Dependency group {self.id!r} cannot depend on itself")
        if self.mode == "quorum":
            if self.min_available is None:
                raise ValueError(f"Dependency group {self.id!r}: quorum requires min_available")
            if self.min_available > len(self.providers):
                raise ValueError(f"Dependency group {self.id!r}: min_available exceeds provider count")
        elif self.min_available is not None:
            raise ValueError(f"Dependency group {self.id!r}: min_available is only valid for quorum")
        if self.on_below_threshold is None:
            object.__setattr__(self, "on_below_threshold", "degrade" if self.mode == "optional" else "fail_closed")
        if self.provenance != "declared" and not (self.evidence and self.evidence.strip()):
            raise ValueError(f"Dependency group {self.id!r}: non-declared provenance requires evidence")
        if self.evidence is not None:
            object.__setattr__(self, "evidence", self.evidence.strip())
        return self


class Architecture(StrictModel):
    version: Literal[1] = 1
    system: SystemMetadata = Field(default_factory=SystemMetadata)
    components: list[Component] = Field(min_length=1, max_length=10000)
    dependency_groups: list[DependencyGroup] = Field(default_factory=list, max_length=50000)
    failure_domains: list[FailureDomain] = Field(default_factory=list, max_length=5000)

    @model_validator(mode="after")
    def unique_ids(self) -> Architecture:
        component_ids = [component.id for component in self.components]
        if len(component_ids) != len(set(component_ids)):
            raise ValueError("Component IDs must be unique")
        group_ids = [group.id for group in self.dependency_groups]
        if len(group_ids) != len(set(group_ids)):
            raise ValueError("Dependency group IDs must be unique")
        domain_ids = [domain.id for domain in self.failure_domains]
        if len(domain_ids) != len(set(domain_ids)):
            raise ValueError("Failure-domain IDs must be unique")
        domain_map = {domain.id: domain for domain in self.failure_domains}
        for domain in self.failure_domains:
            if domain.parent_id and domain.parent_id not in domain_map:
                raise ValueError(f"Failure domain {domain.id!r} has unknown parent {domain.parent_id!r}")
        completed: set[str] = set()
        for domain_id in domain_map:
            path: set[str] = set()
            current: str | None = domain_id
            while current is not None and current not in completed:
                if current in path:
                    raise ValueError(f"Failure-domain hierarchy contains a cycle involving {current!r}")
                path.add(current)
                current = domain_map[current].parent_id
            completed.update(path)
        if domain_map:
            declared_domains = set(domain_map)
            for component in self.components:
                unknown_domains = set(component.all_failure_domains) - declared_domains
                if unknown_domains:
                    raise ValueError(
                        f"Component {component.id!r} references undeclared failure domains: "
                        f"{', '.join(sorted(unknown_domains))}"
                    )
        known = set(component_ids)
        for group in self.dependency_groups:
            if group.consumer not in known:
                raise ValueError(f"Dependency group {group.id!r} has unknown consumer {group.consumer!r}")
            missing = sorted(set(group.providers) - known)
            if missing:
                raise ValueError(f"Dependency group {group.id!r} has unknown providers: {', '.join(missing)}")
        return self

    @property
    def component_map(self) -> dict[str, Component]:
        return {component.id: component for component in self.components}

    @property
    def failure_domain_map(self) -> dict[str, FailureDomain]:
        return {domain.id: domain for domain in self.failure_domains}

    def effective_failure_domains(self, component_id: str) -> tuple[str, ...]:
        """Return direct memberships and all declared ancestors for a component."""
        component = self.component_map[component_id]
        domain_map = self.failure_domain_map
        memberships = set(component.all_failure_domains)
        for domain_id in tuple(memberships):
            current = domain_map.get(domain_id)
            while current is not None and current.parent_id is not None:
                memberships.add(current.parent_id)
                current = domain_map.get(current.parent_id)
        return tuple(sorted(memberships))

    @property
    def groups_by_consumer(self) -> dict[str, list[DependencyGroup]]:
        result: dict[str, list[DependencyGroup]] = {}
        for group in self.dependency_groups:
            result.setdefault(group.consumer, []).append(group)
        return result


class Fault(StrictModel):
    target: str = Field(min_length=1, max_length=256)
    target_type: Literal["component", "failure_domain"] = "component"
    state: Literal[State.DEGRADED, State.UNAVAILABLE] = State.UNAVAILABLE
    reason: str = Field(default="Injected by scenario", min_length=1, max_length=2000)

    @model_validator(mode="after")
    def normalize_text(self) -> Fault:
        target = self.target.strip()
        reason = self.reason.strip()
        if not target:
            raise ValueError("Fault target cannot be blank")
        if not reason:
            raise ValueError("Fault reason cannot be blank")
        object.__setattr__(self, "target", target)
        object.__setattr__(self, "reason", reason)
        return self


class Scenario(StrictModel):
    version: Literal[1] = 1
    scenario: ScenarioMetadata
    faults: list[Fault] = Field(default_factory=list, max_length=500)

    @model_validator(mode="after")
    def unique_targets(self) -> Scenario:
        targets = [(fault.target_type, fault.target) for fault in self.faults]
        if len(targets) != len(set(targets)):
            raise ValueError("A scenario may define only one fault per target")
        return self

    @property
    def id(self) -> str:
        return self.scenario.id

    @property
    def name(self) -> str:
        return self.scenario.name or self.id


class ResiliencePolicy(StrictModel):
    id: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
    description: str | None = Field(default=None, max_length=2000)
    target: str | None = Field(default=None, min_length=1, max_length=128)
    scenarios: list[str] = Field(min_length=1, max_length=500)
    maximum_state: State | None = None
    must_remain_healthy: list[str] = Field(default_factory=list, max_length=10000)
    must_remain_available: list[str] = Field(default_factory=list, max_length=10000)
    must_not_be_unavailable: list[str] = Field(default_factory=list, max_length=10000)
    maximum_affected_components: int | None = Field(default=None, ge=0)
    maximum_unavailable_components: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def require_assertion(self) -> ResiliencePolicy:
        if self.target and self.maximum_state is None:
            raise ValueError(f"Policy {self.id!r}: target requires maximum_state")
        if not self.target and self.maximum_state is not None:
            raise ValueError(f"Policy {self.id!r}: maximum_state requires target")
        if not (
            self.target
            or self.must_remain_healthy
            or self.must_remain_available
            or self.must_not_be_unavailable
            or self.maximum_affected_components is not None
            or self.maximum_unavailable_components is not None
        ):
            raise ValueError(f"Policy {self.id!r} must define at least one assertion")
        targets = [*self.must_remain_healthy, *self.must_remain_available, *self.must_not_be_unavailable]
        if len(targets) != len(set(targets)):
            raise ValueError(f"Policy {self.id!r} contains duplicate component assertions")
        if len(self.scenarios) != len(set(self.scenarios)):
            raise ValueError(f"Policy {self.id!r} contains duplicate scenario references")
        return self


class PolicyFile(StrictModel):
    version: Literal[1] = 1
    policies: list[ResiliencePolicy] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_policy_ids(self) -> PolicyFile:
        ids = [policy.id for policy in self.policies]
        if len(ids) != len(set(ids)):
            raise ValueError("Policy IDs must be unique")
        return self
