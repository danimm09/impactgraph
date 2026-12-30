# Prometheus snapshot observations

ImpactGraph can import a **local Prometheus text exposition snapshot** and map explicitly configured status samples to known architecture components. This is snapshot ingestion, not a live monitoring integration.

## Supported input

The reader accepts Prometheus text sample lines and comments. The default mapping is:

| Metric | Component label | Meaning |
|---|---|---|
| `impactgraph_component_state` | `impactgraph_component_id` | `0=HEALTHY`, `1=DEGRADED`, `2=UNAVAILABLE` |
| `up` | `impactgraph_component_id` | `0=UNAVAILABLE`, `1=HEALTHY` |

The explicit component-state metric takes precedence over `up` for a component. Other metrics, including CPU, memory, latency, request rate and error rate, are ignored. They do not have a universal health interpretation.

The mapping can be customized in the API or with a JSON mapping file for the CLI:

```json
{
  "component_label": "service",
  "state_metric_name": "service_health_state",
  "availability_metric_name": "service_up",
  "stale_after_ms": 300000,
  "state_values": {
    "0": "HEALTHY",
    "1": "DEGRADED",
    "2": "UNAVAILABLE"
  }
}
```

## Freshness and ambiguity rules

A snapshot capture timestamp is supplied explicitly or defaulted to the current time when imported. A sample timestamp is read as Unix milliseconds, matching Prometheus text exposition. The default freshness window is five minutes.

- The newest sample for each mapped component/metric is selected.
- Conflicting values at the same newest timestamp are marked ambiguous.
- Future-dated samples are marked ambiguous.
- Stale samples do not set an observed state.
- Unsupported state values are reported, not guessed.
- Component IDs absent from the architecture are reported as unmapped.
- Relevant samples without the configured component label are counted separately and ignored.
- Missing samples leave the architecture's declared initial state unchanged.

Input is bounded to 4 MiB, 50,000 samples, 65,536 bytes per line, 32 labels per sample and 512 characters per label value.

## Use from the CLI

```bash
impactgraph observe-prometheus --model architecture.yaml snapshot.prom \\
  --observed-at-ms 1700000000000 --output observations.json

impactgraph observe-prometheus --model architecture.yaml snapshot.prom \\
  --mapping prometheus-mapping.json --output observations.json
```


Replay a saved observation report with a versioned scenario:

```bash
impactgraph simulate-observed --model architecture.yaml scenario.yaml \\
  --observations observations.json --output observed-simulation.json
```

This applies only component states included in the report. Unknown component IDs are rejected; stale, ambiguous, unsupported and unmapped samples are absent from the valid `components` map and therefore leave the declared baseline unchanged.

## Use from the API

`POST /api/v1/observations/prometheus` accepts:

```json
{
  "architecture": { "version": 1, "components": [], "dependency_groups": [], "failure_domains": [] },
  "exposition": "impactgraph_component_state{impactgraph_component_id=\"database\"} 2",
  "observed_at_ms": 1700000000000,
  "mapping": {
    "component_label": "impactgraph_component_id",
    "state_metric_name": "impactgraph_component_state",
    "availability_metric_name": "up",
    "stale_after_ms": 300000,
    "state_values": {
      "0": "HEALTHY",
      "1": "DEGRADED",
      "2": "UNAVAILABLE"
    }
  }
}
```

The resulting report lists valid component observations and stale, ambiguous, unsupported and unmapped samples.

## Feed observations into simulation

`POST /api/v1/simulate/model` accepts an optional `observed_states` object keyed by component ID:

```json
{
  "architecture": { "version": 1, "components": [], "dependency_groups": [], "failure_domains": [] },
  "scenario": { "scenario": { "id": "observed-baseline" }, "faults": [] },
  "observed_states": {
    "database": "UNAVAILABLE"
  }
}
```

Observed states replace the declared initial state only for components present in this explicit map. A propagated trace records an `observed_baseline` event and root identifier such as `observation:component:database`. Observations are input evidence for a what-if simulation; they do not prove causation and do not mutate a running system.

The workbench can paste or load a Prometheus text file, review the mapped states, and use them as the baseline for a local draft-model outage simulation.

## Security and scope

The implementation reads a text string supplied by the user. It does not open outbound connections, scrape or poll Prometheus, handle Prometheus credentials, execute commands, or change infrastructure. It is not a production alerting pipeline and it does not calculate SLOs, SLIs, saturation, latency distributions or availability percentages.
