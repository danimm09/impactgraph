# Algorithms and semantics

## Scope and state model

ImpactGraph v0.3 is a deterministic, static, model-based simulator. It does not execute target services, infer real-world failure probabilities, or model time-dependent recovery.

Component states are ordered:

`HEALTHY < DEGRADED < UNAVAILABLE`

A component's final state is the worst of its declared initial state, injected fault state, and the independent contributions of its dependency groups. A `fail_open` group contributes `HEALTHY` when its dependency threshold is not met; it does not erase impacts from other dependency groups or from a direct fault.

## Dependency group evaluation

For a group with `n` providers, let `a` be the count that are not `UNAVAILABLE` and `h` the count that are `HEALTHY`.

- `all`: all providers must remain available. If all are healthy, the contribution is `HEALTHY`; if all remain available but one or more are degraded, it contributes `DEGRADED`; if any is unavailable, the configured `on_below_threshold` policy applies.
- `any`: threshold is one. If the threshold is met, the contribution is `HEALTHY` only when all providers are healthy; otherwise it is `DEGRADED` because provider health or redundancy is reduced. If the threshold is not met, the configured policy applies.
- `quorum`: threshold is `min_available`. A `DEGRADED` provider counts as available but still makes the group contribution `DEGRADED`. If the threshold is not met, the configured policy applies.
- `optional`: any non-healthy provider invokes the configured policy; the default is `degrade`. Select `fail_open` when this dependency must not affect consumer state.

Policies apply only to the dependency group that declares them:

- `fail_closed` contributes `UNAVAILABLE`.
- `degrade` contributes `DEGRADED`.
- `fail_open` contributes `HEALTHY` (no dependency-induced impact).

The worst contribution across groups determines the dependency-derived portion of a consumer's state. One group's `fail_open` behavior never cancels another group's `degrade` or `fail_closed` behavior.

## Propagation algorithm

The dependency relation is expressed consumer-to-provider in YAML. The engine builds provider-to-consumer adjacency and uses deterministic Kahn topological sorting to evaluate providers before their consumers.

1. Initialize each component from `initial_state`.
2. Apply injected component and failure-domain faults in sorted order.
3. Evaluate each component after all providers have their final states.
4. Evaluate that component's groups in stable group-ID order and combine their contributions with its baseline/fault state.
5. Record causal events, contributing providers, root fault IDs, and event references.

For an acyclic model, propagation is `O(V + E)` after adjacency construction, where `V` is the number of components and `E` is the number of distinct provider-consumer edges (group evaluation also reads provider references). There is no repeated full-graph fixed-point scan.

## Why cycles are rejected

The supported policy set is not globally monotonic. A consumer can be `DEGRADED` while a provider is degraded, then become `HEALTHY` under `fail_open` if that provider becomes unavailable and the group's threshold is no longer met. In cyclic graphs this can produce multiple fixed points or order-dependent iteration results. ImpactGraph therefore detects strongly connected components and refuses to simulate cyclic models rather than silently selecting an arbitrary result. `impactgraph analyze` still reports the cycle and leaves the structural model inspectable.

## Explainability and provenance

Each trace item has a stable event identifier, component, previous/final state, contributing dependency group, providers, applied policy, cause-event references, and root-fault identifiers. Root causes from initial component states are labeled `initial:<component>`; injected faults use `fault:<target_type>:<target>`.

Trace entries represent group contributions, not only state transitions. A group can therefore be recorded even when another group already caused an equally severe state. Weaker group contributions remain visible locally but are not propagated as causes of a component state they did not worsen; a stronger contribution replaces weaker root causes, while equally severe groups remain independent explanations. Declared non-healthy initial states are retained as root causes, and an observed state replaces the declared baseline for that component. A directly injected fault becomes a root when it raises the component above its declared/observed baseline; a second fault at that same raised severity is retained as an independent cause, but a fault no stronger than the baseline is not. This preserves overlapping failure-domain and component causes without attributing weaker conditions to a more severe final state.

## Failure-domain analysis

A component can declare both the legacy singular `failure_domain` field and multiple `failure_domains` memberships. Models may also declare a `failure_domains` hierarchy with `id`, `kind`, and optional `parent_id` (for example provider → region → zone → cluster). When a component belongs to a child domain, outages of every declared ancestor affect it automatically. Parent references must exist and cycles are rejected.

A scenario outage for a domain affects all components directly assigned to it and all descendants. The analyzer runs a deterministic outage simulation for each effective domain in the critical dependency closure. This catches correlated failures such as two of three quorum providers sharing one zone or an entire region failing. Providers with no declared domain are reported as unknown; ImpactGraph never treats missing placement data as proof of independence. Legacy flat labels continue to work when no domain hierarchy is declared.

## Single-component failure analysis

For every non-capability component, the analyzer runs one `UNAVAILABLE` fault scenario. It reports a modeled single point of failure when a critical capability changes from available in the baseline to `UNAVAILABLE` under that isolated fault.

This is exhaustive for modeled single-component failures only. It is not a proof of resilience against combinations of independent failures. Domain outages are evaluated separately using declared domain labels.

## Architecture diff

`impactgraph diff` compares component and dependency-group structure, then compares common critical capabilities under:

- Isolated `UNAVAILABLE` faults for common modeled components that can affect critical capabilities.
- Outages for failure-domain IDs present in both architectures. Failure-domain IDs added or removed on only one side are listed under `uncompared_failure_domains`; the engine does not invent an outage result for a domain that does not exist in one of the models. Review these structural changes separately before interpreting the resilience comparison.
- The modeled single-point-of-failure sets.

Before comparing injected faults, the diff also compares baseline states for every critical capability present in both models. A newly added unavailable dependency can therefore be reported as a baseline regression even when its component ID did not exist in the previous model. Baseline improvements and regressions are reported separately from hypothetical component- and failure-domain-outage outcomes. Added or removed critical capabilities are disclosed as structural changes but are not treated as directly comparable targets.

The comparison reports component-fault regressions/improvements separately from failure-domain regressions/improvements. Provider and tag list order is normalized, so order-only changes do not create false structural diffs. The comparison is not a complete equivalence proof: added/removed critical capabilities, arbitrary multi-fault combinations, temporal behavior, and changes whose domain labels have been renamed are not proven equivalent. Component-level single-point-of-failure summary changes are also projected onto critical capabilities present in both versions, so adding or removing a target capability alone cannot be presented as a resolved or newly introduced component SPOF.

## Complexity and limits

One simulation is linear in the graph and dependency references for an acyclic architecture. Single-component analysis repeats one simulation per relevant non-capability component; domain analysis repeats one per declared domain; architecture diff compares the corresponding scenarios across both models. These aggregate analyses are more expensive than one simulation. To avoid accidentally launching an unbounded analysis, `analyze` and `diff` default to a 500-scenario budget per architecture and accept `--max-scenarios` to raise it. When the budget is exceeded, ImpactGraph marks the analysis incomplete and does not present partial results as a complete assessment. `--fail-on-regression` returns exit code 2 when comparison is incomplete. Use `benchmarks/propagation.py` to measure the current build on your environment. There are no published universal performance claims.

## Minimal component cut sets

`impactgraph cut-sets` searches for inclusion-minimal sets of modeled component outages that make each evaluable critical capability `UNAVAILABLE`.

1. The engine first evaluates the baseline. Critical capabilities already unavailable in that baseline are listed separately and excluded from additional-failure cut-set evaluation.
2. It builds the critical dependency closure and considers non-capability components in that closure as candidate outage targets.
3. Candidate combinations are enumerated deterministically in increasing order (1, 2, …, `max_order`). Every candidate component is injected as `UNAVAILABLE` in one deterministic simulation. Both the number of simulations (`max_scenarios`) and the number of candidate combinations visited (`max_combinations`, including combinations pruned without simulation) have independent hard limits.
4. Once a minimal set is known for a capability, all supersets containing that set are pruned for that capability.
5. The hard `max_scenarios` budget includes the baseline. When the budget is exhausted, the report is marked `complete: false`; consumers must not treat the returned subset as a complete inventory.

The result is exact only within the declared model, the selected maximum order, the component-level fault scope, the simulation budget, and the candidate-combination budget. It does not evaluate arbitrary failure-domain combinations, edge failures, probabilities, rates, or temporal recovery. `failure_importance` is a structural participation signal (how often a component appears in returned minimal sets), not a probability, risk score, or likelihood estimate.

```bash
impactgraph cut-sets \
  --model examples/ecommerce/impactgraph.yaml \
  --max-order 3 \
  --max-scenarios 2000 \
  --max-combinations 20000 \
  --format markdown \
  --output cut-sets.md
```

Exit code `0` means the requested search scope was completed; exit code `3` means a report was written but the scenario or candidate-combination budget was exhausted; exit code `2` indicates invalid input or an execution error. Cyclic graphs are reported as unsupported because the propagation semantics do not define a unique result for them.
