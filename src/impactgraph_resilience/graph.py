"""Deterministic graph helpers without a runtime graph-database dependency."""
from __future__ import annotations

from collections import defaultdict, deque

from .models import Architecture


def provider_to_consumers(architecture: Architecture) -> dict[str, list[str]]:
    """Return reverse dependency adjacency: provider -> dependent consumers."""
    adjacency: dict[str, set[str]] = defaultdict(set)
    for group in architecture.dependency_groups:
        for provider in group.providers:
            adjacency[provider].add(group.consumer)
    return {key: sorted(value) for key, value in adjacency.items()}


def consumer_to_providers(architecture: Architecture) -> dict[str, list[str]]:
    adjacency: dict[str, set[str]] = defaultdict(set)
    for group in architecture.dependency_groups:
        adjacency[group.consumer].update(group.providers)
    return {key: sorted(value) for key, value in adjacency.items()}


def find_cycles(architecture: Architecture) -> list[list[str]]:
    """Iterative Kosaraju SCC; return cyclic components deterministically.

    This avoids Python recursion limits on deep dependency chains.
    """
    adjacency = consumer_to_providers(architecture)
    nodes = sorted(component.id for component in architecture.components)
    for node in nodes:
        adjacency.setdefault(node, [])
    reverse: dict[str, list[str]] = {node: [] for node in nodes}
    for source, targets in adjacency.items():
        for target in targets:
            reverse[target].append(source)
    for targets in reverse.values():
        targets.sort()

    visited: set[str] = set()
    finish_order: list[str] = []
    for root in nodes:
        if root in visited:
            continue
        stack: list[tuple[str, bool]] = [(root, False)]
        while stack:
            node, expanded = stack.pop()
            if expanded:
                finish_order.append(node)
                continue
            if node in visited:
                continue
            visited.add(node)
            stack.append((node, True))
            for neighbor in reversed(adjacency.get(node, [])):
                if neighbor not in visited:
                    stack.append((neighbor, False))

    assigned: set[str] = set()
    cycles: list[list[str]] = []
    for root in reversed(finish_order):
        if root in assigned:
            continue
        group: list[str] = []
        stack_nodes = [root]
        assigned.add(root)
        while stack_nodes:
            node = stack_nodes.pop()
            group.append(node)
            for neighbor in reverse.get(node, []):
                if neighbor not in assigned:
                    assigned.add(neighbor)
                    stack_nodes.append(neighbor)
        if len(group) > 1:
            cycles.append(sorted(group))
    return sorted(cycles)


def find_path(architecture: Architecture, source: str, target: str) -> list[str] | None:
    """Find one shortest dependency path from a consumer to a provider."""
    adjacency = consumer_to_providers(architecture)
    queue = deque([(source, [source])])
    visited = {source}
    while queue:
        current, path = queue.popleft()
        if current == target:
            return path
        for neighbor in adjacency.get(current, []):
            if neighbor not in visited:
                visited.add(neighbor)
                queue.append((neighbor, path + [neighbor]))
    return None


def topological_providers_first(architecture: Architecture) -> list[str]:
    """Return a deterministic evaluation order with providers before consumers.

    Cyclic architectures raise ``ValueError``. The static dependency policy
    language contains non-monotone ``fail_open`` behavior, so cyclic models do
    not in general have a unique, well-defined fixed point.
    """
    from .simulation import SimulationError

    nodes = sorted(component.id for component in architecture.components)
    consumers_by_provider = provider_to_consumers(architecture)
    indegree = {node: 0 for node in nodes}
    for provider, consumers in consumers_by_provider.items():
        for consumer in consumers:
            indegree[consumer] += 1
    ready = deque(node for node in nodes if indegree[node] == 0)
    order: list[str] = []
    while ready:
        provider = ready.popleft()
        order.append(provider)
        for consumer in consumers_by_provider.get(provider, []):
            indegree[consumer] -= 1
            if indegree[consumer] == 0:
                ready.append(consumer)
    if len(order) != len(nodes):
        cycles = find_cycles(architecture)
        details = "; ".join(", ".join(cycle) for cycle in cycles)
        raise SimulationError(
            "Cannot simulate a cyclic dependency graph: the current dependency "
            f"policies do not guarantee a unique fixed point. Cycles: {details}. "
            "Break the cycle or model the shared capability explicitly."
        )
    return order
