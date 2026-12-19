# Configuration reference

All model files use YAML version `1`. Unknown fields and duplicate YAML mapping keys are rejected. The loader also applies file-size, structure-size, and nesting-depth limits.

## Architecture file

```yaml
version: 1
system:
  id: payments-platform
  name: Payments Platform
failure_domains:
  - id: cloud-a
    kind: provider
  - id: region-eu-west
    kind: region
    parent_id: cloud-a
  - id: zone-a
    kind: zone
    parent_id: region-eu-west
  - id: zone-b
    kind: zone
    parent_id: region-eu-west
components:
  - id: payment-primary
    kind: external
    criticality: critical
    failure_domains: [zone-a]
  - id: payment-replica
    kind: external
    criticality: high
    failure_domains: [zone-b]
  - id: checkout
    kind: service
    criticality: critical
  - id: purchase-capability
    kind: capability
    criticality: critical
dependency_groups:
  - id: checkout-payment-providers
    consumer: checkout
    providers: [payment-primary, payment-replica]
    mode: any
    on_below_threshold: fail_closed
  - id: purchase-requirements
    consumer: purchase-capability
    providers: [checkout]
    mode: all
    on_below_threshold: fail_closed
```

### Failure-domain fields

Top-level `failure_domains` entries represent infrastructure boundaries:

| Field | Required | Meaning |
|---|---:|---|
| `id` | Yes | Unique domain identifier. |
| `kind` | No | `provider`, `region`, `zone`, `cluster`, `host`, `storage`, `network`, or `custom`. |
| `parent_id` | No | Parent domain; child outages propagate to all members and descendant domains. |
| `description` | No | Human-readable infrastructure context. |

### Component fields

| Field | Required | Meaning |
|---|---:|---|
| `id` | Yes | Stable ID using letters, digits, `_`, `.`, `:`, or `-`. |
| `name` | No | Human-readable label. |
| `kind` | No | `service`, `gateway`, `database`, `cache`, `queue`, `external`, `load_balancer`, `region`, `availability_zone`, `capability`, `other`. |
| `criticality` | No | `low`, `medium`, `high`, `critical`. |
| `failure_domain` | No | Legacy single membership label retained for compatibility. |
| `failure_domains` | No | Explicit list of direct domain memberships. Parent domains are inherited automatically when a top-level hierarchy is declared. |
| `initial_state` | No | `HEALTHY`, `DEGRADED`, `UNAVAILABLE`. |
| `description` | No | Free-form description. |
| `tags` | No | List of labels. |

When both component domain fields are supplied, their values must be distinct. Missing domain labels mean unknown placement, not guaranteed independence. For new models, prefer the top-level `failure_domains` hierarchy with `id`, `kind`, and optional `parent_id`; a child membership automatically inherits outages from every ancestor. Parent references must exist and cycles are rejected. Legacy flat labels remain supported when no hierarchy is declared.

### Dependency group fields

| Field | Required | Meaning |
|---|---:|---|
| `id` | Yes | Unique group ID. |
| `consumer` | Yes | Component that needs the providers. |
| `providers` | Yes | One or more provider IDs. |
| `mode` | No | `all`, `any`, `quorum`, `optional`. |
| `min_available` | Quorum only | Minimum providers that must not be `UNAVAILABLE`. |
| `on_below_threshold` | No | `fail_closed`, `degrade`, or `fail_open`; default `fail_closed`, except `optional` defaults to `degrade`. |
| `description` | No | Relationship details. |
| `provenance` | No | `declared` (default), `imported`, `observed`, or `inferred`. Non-declared values require `evidence`. |
| `evidence` | Required for non-declared provenance | Human-readable source or observation evidence; it is not a probability. |

A `DEGRADED` provider counts as available for `any` and `quorum`, but reduces the group contribution to `DEGRADED`. Groups combine independently by taking the worst contribution. A `fail_open` group cannot cancel an impact from another group. Provenance is metadata: it does not change propagation rules, and non-declared edges are surfaced as findings for review.

## Docker Compose import

```bash
impactgraph import-compose compose.yaml --output impactgraph.imported.yaml
```

The importer creates service components, preserves network/profile names as tags, and converts `depends_on` declarations into `optional` + `fail_open` groups with `provenance: imported` and explanatory evidence. This is intentionally conservative: Compose `depends_on` models startup/readiness ordering and does not prove a runtime functional dependency. Review imported relationships and change their mode/policy only when the application semantics are known. Unknown service references and unsupported dependency formats fail with an actionable error.

## Scenario file

```yaml
version: 1
scenario:
  id: region-eu-outage
  name: EU region outage
faults:
  - target: region-eu-west
    target_type: failure_domain
    state: UNAVAILABLE
    reason: Simulated loss of the region.
  - target: payment-secondary
    target_type: component
    state: DEGRADED
    reason: Provider is partially degraded.
```

A fault target type is `component` (default) or `failure_domain`. A domain outage affects components directly assigned to that domain and all descendants in the declared hierarchy. Legacy flat labels match component memberships exactly. Fault states are `DEGRADED` or `UNAVAILABLE`. Multiple independent faults can be defined in one scenario.

## Resilience policies

A policy can combine a component-state assertion with aggregate assertions:

```yaml
version: 1
policies:
  - id: checkout-survives-provider-outage
    description: Checkout can degrade but must not stop completely.
    scenarios: [payment-provider-outage]
    target: purchase-capability
    maximum_state: DEGRADED
    must_remain_available: [checkout-service]
    maximum_unavailable_components: 1
    maximum_affected_components: 3

  - id: login-ignores-cache-outage
    scenarios: [redis-outage]
    must_remain_healthy: [login-capability]
    maximum_unavailable_components: 0
```

Supported assertions:

- `target` + `maximum_state`: target may not be worse than `HEALTHY`, `DEGRADED`, or `UNAVAILABLE`.
- `must_remain_healthy`: every listed component must finish `HEALTHY`.
- `must_remain_available`: every listed component must not finish `UNAVAILABLE`.
- `must_not_be_unavailable`: explicit synonym for the availability assertion, useful for readability.
- `maximum_affected_components`: upper bound on all non-healthy components, including directly faulted components.
- `maximum_unavailable_components`: upper bound on all unavailable components, including directly faulted components.

Each policy references scenario IDs, not filenames. The CLI loads `.yaml` and `.yml` files in the supplied scenarios directory.

## Cycles

Dependency cycles are structurally loadable so the model can be inspected and analyzed. The current static simulator rejects them with a clear error because `fail_open` semantics can make cyclic fixed-point results non-unique. Break the cycle or model shared functionality as a separate capability before simulation.

## Architecture diff

`impactgraph diff --before base.yaml --after proposed.yaml` compares structural changes, common single-component failures, and explicit failure-domain outages. It reports those resilience regressions separately and `--fail-on-regression` returns exit code 1 for either class. Exit code 2 means the resilience comparison was incomplete (for example, because of dependency cycles or the scenario safety limit), so CI must not treat it as a pass. Both architecture files must be valid. See `docs/algorithms.md` for the precise comparison boundary.
