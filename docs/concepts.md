# Core concepts

## Architecture model

An architecture is a typed collection of components and dependency groups. Components can represent services, gateways, databases, caches, queues, external providers, infrastructure domains, or business capabilities. A `capability` component is a business-facing outcome such as `sign-in` or `complete-purchase`. Give critical capabilities `criticality: critical` so the analyzer evaluates their upstream dependencies.

## State model

ImpactGraph uses three ordered states:

1. `HEALTHY` — the component is modeled as fully available.
2. `DEGRADED` — it remains usable, but has lost a provider, redundancy, or some modeled capability.
3. `UNAVAILABLE` — it cannot provide the modeled capability.

For a static simulation, the final state is computed from the component's initial state, injected faults, and the independent contribution of each dependency group. ImpactGraph does not model recovery or time-dependent transitions.

## Impact versus risk

ImpactGraph reports which modeled components and capabilities are affected. It does not convert affected-node counts into a probability or universal risk score. Criticality is user-supplied metadata; it is not inferred from graph centrality.

## Evidence and assumptions

The engine can explain the dependency group and provider states that contributed to a result. It cannot prove that the declared graph is a complete representation of a deployed system. Importers and future telemetry adapters must retain provenance and distinguish observed, declared, and inferred edges.

## Dependency semantics

A dependency group describes a consumer's requirement over one or more providers. `all`, `any`, `quorum`, and `optional` groups use distinct availability rules. `fail_open`, `degrade`, and `fail_closed` apply only to the group that declares them. A `fail_open` group contributes no dependency-induced impact; it never cancels a failure caused by another group or a direct fault.

## Deterministic propagation

The YAML model describes consumer-to-provider relationships. The engine builds provider-to-consumer adjacency and uses deterministic topological ordering to evaluate providers before their consumers. Each component is evaluated after all its providers have final states. This makes supported acyclic models independent of component IDs and YAML declaration order.

Cyclic dependency graphs are detected but not simulated in this release. Because `fail_open` is non-monotone, cyclic models can have ambiguous or multiple fixed points. ImpactGraph rejects these models rather than choosing an arbitrary result.

## Resilience contracts

Contracts assert expected outcomes for selected scenarios. Assertions can constrain a component's maximum state, require it to remain healthy or available, and set budgets for affected or unavailable component counts. A contract failure means the supplied model violates the declared assertion; it is not a prediction of a real incident.

## Failure domains

Components can declare several failure-domain memberships to represent shared infrastructure at multiple levels, for example `cloud:provider-x`, `region:region-a`, and `zone:zone-a`. These are explicit labels, not automatically inferred hierarchy. If a component's placement is unknown, ImpactGraph reports it as unknown rather than assuming independence.
