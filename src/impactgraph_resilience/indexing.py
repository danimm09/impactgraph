"""Immutable per-analysis indexes for an architecture model.

Indexes are deliberately scoped to an analysis/simulation instance rather than
cached on Pydantic models: Architecture is validated on construction but its
collections remain mutable, so a model-level cache could become stale.
"""
from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from .models import Architecture, Component, DependencyGroup, FailureDomain


@dataclass(frozen=True, slots=True)
class ArchitectureIndex:
    components: Mapping[str, Component]
    failure_domains: Mapping[str, FailureDomain]
    groups_by_consumer: Mapping[str, tuple[DependencyGroup, ...]]
    consumers_by_provider: Mapping[str, tuple[str, ...]]
    providers_by_consumer: Mapping[str, tuple[str, ...]]
    effective_domains_by_component: Mapping[str, tuple[str, ...]]

    @classmethod
    def build(cls, architecture: Architecture) -> "ArchitectureIndex":
        components = {item.id: item for item in architecture.components}
        failure_domains = {item.id: item for item in architecture.failure_domains}
        groups: dict[str, list[DependencyGroup]] = {}
        consumers: dict[str, set[str]] = {}
        providers: dict[str, set[str]] = {}
        for group in architecture.dependency_groups:
            groups.setdefault(group.consumer, []).append(group)
            providers.setdefault(group.consumer, set()).update(group.providers)
            for provider in group.providers:
                consumers.setdefault(provider, set()).add(group.consumer)

        effective: dict[str, tuple[str, ...]] = {}
        for component_id, component in components.items():
            memberships = set(component.all_failure_domains)
            for domain_id in tuple(memberships):
                current = failure_domains.get(domain_id)
                while current is not None and current.parent_id is not None:
                    if current.parent_id in memberships:
                        break
                    memberships.add(current.parent_id)
                    current = failure_domains.get(current.parent_id)
            effective[component_id] = tuple(sorted(memberships))

        return cls(
            components=MappingProxyType(components),
            failure_domains=MappingProxyType(failure_domains),
            groups_by_consumer=MappingProxyType({key: tuple(sorted(value, key=lambda x: x.id)) for key, value in groups.items()}),
            consumers_by_provider=MappingProxyType({key: tuple(sorted(value)) for key, value in consumers.items()}),
            providers_by_consumer=MappingProxyType({key: tuple(sorted(value)) for key, value in providers.items()}),
            effective_domains_by_component=MappingProxyType(effective),
        )

    def effective_failure_domains(self, component_id: str) -> tuple[str, ...]:
        try:
            return self.effective_domains_by_component[component_id]
        except KeyError as exc:
            raise KeyError(f"Unknown component: {component_id}") from exc
