# Monte Carlo reliability estimates

ImpactGraph provides a bounded, reproducible discrete-time Monte Carlo estimate using explicit per-component failure and repair assumptions. It propagates each sampled component state through the existing architecture dependency policies.

## Model

For each component profile, specify:

- `failure_rate_per_hour`: exponential failure hazard while the component is healthy.
- `repair_time_hours`: mean exponential time to repair.
- `component_id`: exact architecture component identifier.

At each sample interval, a healthy component can fail with probability:

\[
P(\mathrm{failure\ in\ }\Delta t)=1-e^{-\lambda\Delta t}
\]

The state present at the beginning of an interval is propagated and counted for that interval. Failure/repair transitions are applied at its end and determine the state at the next sample boundary. When the horizon is not an exact multiple of the sample interval, the final partial interval is weighted by its actual duration; no transition beyond the requested horizon is counted.

An unavailable component can recover with probability:

\[
P(\mathrm{repair\ in\ }\Delta t)=1-e^{-\Delta t/\mathrm{MTTR}}
\]

A degraded component may recover or become unavailable. Random transitions are independent between components. The simulator then propagates those sampled states through the architecture's `all`, `any`, or `quorum` dependency rules.

The selected system is available when none of the selected components is `UNAVAILABLE`. If no explicit system component IDs are supplied, the simulator uses all critical components, or all components when none are marked critical. `DEGRADED` is counted as available for this availability metric, and separately reported.

## Limits

- Between 2 and 500 trials; fewer than 30 trials produce a warning that the normal-approximation confidence interval may be unstable.
- At most 50,000 total trial sample steps and 2,000,000 component-sample work units.
- Horizon up to 8,760 hours.
- Sample interval from 1 to 60 minutes.
- At most 2,000 component reliability profiles.
- Failure rate up to 10,000 failures/hour; repair time greater than zero and at most 8,760 hours.

The CLI/API reject profiles or system component IDs that are not present in the submitted architecture. Components without a profile receive no stochastic failure or repair transitions and are listed as unmodeled. A fixed seed makes runs reproducible.

The system confidence interval is a normal approximation calculated across independent trial-level availability estimates. The component P05/P50/P95 values are quantiles across per-trial component availability.

## CLI

Create a JSON request such as:

```json
{
  "horizon_hours": 24,
  "sample_interval_minutes": 5,
  "trials": 100,
  "seed": 2026,
  "profiles": [
    {
      "component_id": "database-primary",
      "failure_rate_per_hour": 0.02,
      "repair_time_hours": 1.5
    }
  ],
  "system_component_ids": ["api", "database-primary"]
}
```

Run it with:

```bash
impactgraph monte-carlo --model architecture.yaml reliability.json --format json --output reliability-report.json
```

The command also supports `--format markdown`. Request JSON is limited to 256 KiB and duplicate object keys are rejected. The request contract is published as `schemas/monte-carlo.schema.json`.

## API

`POST /api/v1/simulate/monte-carlo` accepts an object with an `architecture`
and a nested `request` containing the fields above. The workbench exposes the
same parameters in the local failure-domain/reliability editor and reports the
assumptions alongside the result.

The endpoint is subject to the 2 MiB API body limit, architecture model limits,
two-request expensive-operation concurrency guard, 500-trial limit, 50,000
sample-step budget, and 2,000,000 component-sample work budget. Unknown profile
or system component IDs are rejected. The API does not cache random outcomes:
identical payloads with the same seed are reproducible, but each request is
computed within the bounded budget.

## Interpretation and limitations

This model does not claim that component failures are independent in real systems. It does not model common-cause failures, fault-domain correlation, continuous event timing, latency, throughput, queueing, capacity, retries, circuit breakers, recovery orchestration, changing workload, or empirical distributions. The chosen sample interval can miss events between sample boundaries. Results are conditional estimates under the exact supplied assumptions, not an observed SLO or forecast.

Use the output to compare explicit hypothetical profiles, not to make production guarantees.
