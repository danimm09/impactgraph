# Local API reference

Start the API with:

```bash
impactgraph serve --model examples/ecommerce/impactgraph.yaml --host 127.0.0.1 --port 8000
```

Interactive OpenAPI documentation is available at `http://127.0.0.1:8000/docs`.

## `GET /api/v1/health`

Returns process status and API version.

## `GET /api/v1/architecture`

Returns the validated architecture using JSON-compatible enum values.

## `GET /api/v1/analysis`

Returns structural findings, isolated component outage analysis, declared failure-domain outage analysis, and explicit assumptions. This endpoint can be comparatively expensive because it executes multiple deterministic scenarios.

## `GET /api/v1/components/{component_id}`

Returns a component, its dependency groups (groups where it is the consumer), and components that depend on it.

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

Pydantic validates request structure and unknown fields. Unknown scenario targets and unsupported cyclic simulations return HTTP 400; malformed payloads return HTTP 422. An empty `faults` array returns the baseline propagation result.

## `POST /api/v1/diff`

Accepts two full architecture models:

```json
{
  "before": { "version": 1, "components": [{ "id": "api" }], "dependency_groups": [] },
  "after": { "version": 1, "components": [{ "id": "api" }, { "id": "cache" }], "dependency_groups": [] }
}
```

Returns structural changes to components, dependency groups, and failure-domain hierarchy, plus common single-component and inherited failure-domain outage resilience comparisons. The request uses explicit Pydantic models and rejects additional top-level fields.

## Local-only warning

The API has no built-in authentication. It binds to loopback by default. Remote binding requires the explicit `--allow-remote` CLI option, but that option does not add authentication, TLS, or rate limiting. Do not expose the API to untrusted networks.

## Dependency provenance

Architecture responses include `provenance` and optional `evidence` on each dependency group. `declared` is the default. Imported, observed, or inferred relationships must supply evidence and are surfaced by analysis as review findings. Provenance does not silently change simulation semantics.
