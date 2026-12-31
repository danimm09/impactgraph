# Local API reference

Start the API for the local web workbench:

```bash
impactgraph serve --model examples/ecommerce/impactgraph.yaml --host 127.0.0.1 --port 8000
```

Interactive OpenAPI documentation is available at `http://127.0.0.1:8000/docs` in loopback mode.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/health` | Process status and API version. Public even when bearer authentication is enabled. |
| `GET` | `/api/v1/architecture` | Current validated architecture. |
| `GET` | `/api/v1/analysis` | Structural findings, isolated component outages, and declared failure-domain outage analysis. |
| `GET` | `/api/v1/components/{component_id}` | Component details, its dependency groups, and modeled consumers. |
| `POST` | `/api/v1/simulate` | Strictly validated deterministic scenario. |
| `POST` | `/api/v1/simulate/temporal` | Bounded deterministic fault/recovery timeline. |
| `POST` | `/api/v1/simulate/monte-carlo` | Bounded seeded availability estimate from explicit component failure/repair profiles. |
| `POST` | `/api/v1/analysis/model` | Analyze a client-supplied architecture draft without changing the server model. |
| `POST` | `/api/v1/simulate/model` | Simulate a scenario against a client-supplied architecture draft, optionally using observed component states. |
| `POST` | `/api/v1/observations/prometheus` | Import a bounded Prometheus text snapshot using explicit metric and label mappings. |
| `POST` | `/api/v1/diff` | Structural and common single-fault comparison of two architecture models. |
| `POST` | `/api/v1/cut-sets?max_order=3&max_scenarios=2000&max_combinations=20000` | Bounded enumeration of minimal component-failure sets for critical capabilities. |

## `POST /api/v1/simulate`

Accepts a strict scenario document:

```json
{
  "version": 1,
  "scenario": { "id": "provider-outage", "name": "Primary provider outage" },
  "faults": [
    {
      "target": "payment-primary",
      "target_type": "component",
      "state": "UNAVAILABLE",
      "reason": "Simulated provider outage"
    }
  ]
}
```

Pydantic validates request structure and unknown fields. Unknown scenario targets and unsupported cyclic simulations return HTTP 400; malformed payloads return HTTP 422. Scenarios are limited to 100 injected faults through the API. An empty `faults` array returns the baseline propagation result.

## `POST /api/v1/diff`

Accepts two full architecture models:

```json
{
  "before": { "version": 1, "components": [{ "id": "api" }], "dependency_groups": [] },
  "after": { "version": 1, "components": [{ "id": "api" }, { "id": "cache" }], "dependency_groups": [] }
}
```

Returns structural changes to components, dependency groups, and failure-domain hierarchy, plus common single-component and inherited failure-domain outage resilience comparisons. Top-level request fields are strict. Both architectures are checked against API component, group, edge, and failure-domain limits.

## `POST /api/v1/cut-sets`

The query parameters are bounded: `max_order` must be 1–4 and `max_scenarios` must be 1–5,000 and `max_combinations` must be 1–50,000. The response includes both budgets and the number of candidates visited. The response includes `supported`, `complete`, scenario count, candidate count, baseline-unavailable capabilities, inclusion-minimal sets, structural failure-importance signals, and assumptions. `complete: false` means either the scenario or candidate-combination budget was exhausted; partial results must not be presented as a complete inventory. Cyclic models return an unsupported report.

## Resource and concurrency limits

The API rejects request bodies larger than 2 MiB, rejects duplicate or malformed `Content-Length` headers and declared/received length mismatches, applies a 10-second per-chunk idle timeout and a 30-second total body-read deadline, and permits at most two concurrent expensive analysis/simulation requests. Loaded models and diff payloads are bounded to 2,500 components, 10,000 dependency groups, 25,000 provider references, and 5,000 failure domains. The cut-set endpoint has additional order, simulation, and candidate-combination budgets. These are defensive defaults for the built-in workbench API, not a promise that every model at the limit will complete quickly.

## Authentication and remote binding

Loopback mode (`127.0.0.1` or `localhost`) is intended for local development and does not require a bearer token. The API does not provide user accounts, sessions, role-based access, or multi-user collaboration.

Remote binding is deliberately opt-in:

```bash
# Generate a high-entropy token; keep it in a secret manager or protected environment.
python -c "import secrets; print(secrets.token_urlsafe(32))"

# Set IMPACTGRAPH_API_TOKEN in the server process environment, then:
impactgraph serve --model architecture.yaml --host 0.0.0.0 --allow-remote
```

When remote binding is enabled, API data routes require `Authorization: Bearer <token>`. Health remains public. Interactive docs and the OpenAPI schema are disabled in this mode. Terminate TLS at a trusted reverse proxy and add network access controls, rate limiting, and operational monitoring. The built-in bearer token is a basic service credential, not a complete internet-facing identity system.

**Do not place the server token in a `VITE_*` variable or any browser bundle.** Vite exposes those variables to every browser user. The included browser workbench intentionally does not embed bearer credentials. Remote browser access should use a same-origin authenticated reverse proxy/session, not a compiled shared secret.

## Dependency provenance

Architecture responses include `provenance` and optional `evidence` on each dependency group. `declared` is the default. Imported, observed, or inferred relationships are surfaced by analysis as review findings. Provenance does not silently change simulation semantics.


## Monte Carlo simulation

`POST /api/v1/simulate/monte-carlo` accepts a client-supplied architecture
and a nested Monte Carlo request. It returns system availability, a normal-
approximation 95% confidence interval across independent trial estimates,
and per-component mean/P05/P50/P95 availability, degraded fraction, and
unavailable fraction.

Example request:

~~~json
{
  "architecture": {
    "version": 1,
    "components": [
      { "id": "api", "criticality": "critical" },
      { "id": "database", "kind": "database" }
    ],
    "dependency_groups": [
      { "id": "api-database", "consumer": "api", "providers": ["database"], "mode": "all" }
    ],
    "failure_domains": []
  },
  "request": {
    "horizon_hours": 24,
    "sample_interval_minutes": 5,
    "trials": 100,
    "seed": 2026,
    "profiles": [
      { "component_id": "database", "failure_rate_per_hour": 0.02, "repair_time_hours": 1.5 }
    ],
    "system_component_ids": ["api"]
  }
}
~~~

Bounds are 2–500 trials, a maximum of 50,000 total trial sample steps,
2,000,000 component-sample work units, 2,000 reliability profiles, a horizon
up to 8,760 hours, and a 1–60 minute sample interval. The endpoint also applies
the normal 2 MiB request-body and architecture limits and shares the global
expensive-request concurrency budget.

This is a user-assumption-driven, discrete-time stochastic estimate. It assumes
independent exponential component failure/repair transitions, does not model
common-cause or failure-domain correlation, and may miss events between sample
boundaries. Unprofiled components receive no stochastic transitions.
DEGRADED counts as available for this availability metric and is reported
separately. The confidence interval is a normal approximation, not an
availability guarantee, measured SLO, or forecast. See
[Monte Carlo assumptions and interpretation](reliability.md).

## Temporal simulation

POST /api/v1/simulate/temporal accepts a temporal scenario with a bounded
duration, sample interval, and inject/recover events. A target may be a component,
a failure domain, or a dependency edge using target_type = "dependency_edge"
and target = "group_id::provider_id".

Example request:

~~~json
{
  "version": 1,
  "scenario": { "id": "payment-recovery", "name": "Payment provider recovery" },
  "duration_ms": 60000,
  "sample_interval_ms": 1000,
  "events": [
    {
      "at_ms": 5000,
      "action": "inject",
      "target_type": "component",
      "target": "payment-primary",
      "state": "UNAVAILABLE"
    },
    {
      "at_ms": 25000,
      "action": "recover",
      "target_type": "component",
      "target": "payment-primary"
    }
  ]
}
~~~

The response contains state snapshots at regular sample points and exact event
timestamps, plus milliseconds spent in each state by component. Recoveries must
match active injected faults. The endpoint uses the same deterministic state
engine as POST /api/v1/simulate; it does not simulate performance, latency,
retries, circuit breakers, or queue dynamics. The schema is published as
schemas/temporal.schema.json.

## Client-supplied architecture drafts

The workbench can analyze and simulate an edited model without changing the
architecture loaded when the API process started:

- `POST /api/v1/analysis/model` accepts an architecture document.
- `POST /api/v1/simulate/model` accepts `{"architecture": ..., "scenario": ...}`.

Both routes enforce the same request-body and model-size limits as the default
API. Draft analysis results and simulation-engine indexes are memoized in
separate eight-entry LRU caches keyed by canonical serialized architecture
content. This is bounded response/index reuse, not an incremental graph
algorithm. Drafts remain client-local unless explicitly sent to this local API;
the server's configured architecture is never overwritten by these endpoints.


## Compatibility policy

See the [API compatibility policy](api-compatibility.md) for versioned contract, schema, and deprecation guarantees intended for the stable 1.x line.


## Prometheus snapshot observations

`POST /api/v1/observations/prometheus` accepts a client-supplied architecture,
Prometheus text exposition, optional capture timestamp in Unix milliseconds,
and an optional explicit metric mapping. It returns fresh unambiguous mapped
component states plus stale, ambiguous, unsupported and unmapped sample details.

`POST /api/v1/simulate/model` accepts optional `observed_states`, a mapping of
component IDs to `HEALTHY`, `DEGRADED`, or `UNAVAILABLE`. These states replace
the declared initial state for those components only. Trace entries identify
an observed baseline separately from scenario-injected failures. A snapshot is
user-supplied evidence, not proof of causation or a live monitoring connection.

See `docs/observability.md` for the text format, default metric mappings,
freshness semantics, size limits, CLI and workbench workflow.


## Monte Carlo reliability estimation

`POST /api/v1/simulate/monte-carlo` accepts a client-supplied architecture and
a bounded `request` object containing `horizon_hours`,
`sample_interval_minutes`, `trials`, `seed`, `profiles`, and optional
`system_component_ids`. Each profile specifies a component ID,
`failure_rate_per_hour`, and `repair_time_hours`. Limits are enforced by the
request model and total sample-step budget.

The result includes the mean system availability, a normal-approximation
95% confidence interval across independent trial-level estimates, and P05/P50/P95
per-component availability. See `docs/reliability.md` for assumptions, formulas
and interpretation limits.
