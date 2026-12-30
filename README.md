<div align="center">

<img src="assets/impactgraph-mark.svg" alt="ImpactGraph mark" width="104" />

# ImpactGraph Resilience

[![Stars](https://img.shields.io/github/stars/danimm09/impactgraph?style=social)](https://github.com/danimm09/impactgraph/stargazers)
[![Forks](https://img.shields.io/github/forks/danimm09/impactgraph?style=social)](https://github.com/danimm09/impactgraph/network/members)
[![CI](https://img.shields.io/github/actions/workflow/status/danimm09/impactgraph/ci.yml?label=CI)](https://github.com/danimm09/impactgraph/actions/workflows/ci.yml)

**Model your architecture. Simulate failures. Understand what survives.**

A local-first architecture resilience engine with deterministic static failure simulation, causal traces, resilience contracts, and architecture diff analysis.

[Quick start](#quick-start) · [Importers](docs/importers.md) · [Observability](docs/observability.md) · [API compatibility](docs/api-compatibility.md) · [Reliability estimates](docs/reliability.md) · [Configuration](docs/configuration.md) · [Algorithms](docs/algorithms.md) · [Architecture](docs/architecture.md) · [GitHub Actions](docs/github-actions.md) · [Roadmap](ROADMAP.md)

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green.svg)
![Status](https://img.shields.io/badge/Status-Development-blue)

</div>

ImpactGraph Resilience lets engineers describe software components and dependency policies, inject hypothetical failures, trace how component states propagate, compare architecture revisions, and verify resilience expectations as executable contracts.

```mermaid
flowchart LR
  A[Payment provider outage] --> B[Payments dependency] --> C[Checkout service]
  C --> D[Purchase capability]
  E[Backup provider] -. failover .-> B
```

It helps answer questions such as:

- What happens to checkout if one payment provider fails?
- Does an optional cache outage affect authentication?
- Do two of three quorum providers share a failure domain?
- Which isolated component failures make critical capabilities unavailable?
- Did a proposed architecture change introduce a new resilience regression?
- Can a CI job reject an architecture change that breaks a resilience contract?

> **Scope:** ImpactGraph is a model-based analysis tool. It does not observe production, discover every runtime dependency, execute chaos experiments, or predict real-world failure probabilities. Results are only as trustworthy as the architecture, policies, and assumptions supplied by the user.

## Current development-branch functionality

- Strict Pydantic architecture, scenario, and resilience-policy models.
- Duplicate-key rejecting safe YAML loader with bounded input size and structure complexity.
- Directed dependency groups: `all`, `any`, `quorum`, and `optional`.
- `HEALTHY`, `DEGRADED`, and `UNAVAILABLE` component states.
- Deterministic provider-first DAG simulation; cyclic models are explicitly rejected for simulation because current `fail_open` semantics do not guarantee a unique fixed point.
- Hierarchical failure-domain topology (provider → region → zone → cluster/host), inherited parent outages, and correlated quorum analysis.
- Causal propagation traces with event IDs, root fault IDs, and upstream event references.
- Single-component and declared failure-domain outage analysis.
- Resilience contracts with target-state, availability, and aggregate impact assertions.
- Architecture Diff Engine that compares components, dependency groups, failure-domain hierarchy, common single-component faults, and domain outages, with a CI exit-code gate.
- Dependency provenance (`declared`, `imported`, `observed`, `inferred`) with evidence requirements for non-declared relationships.
- Conservative Docker Compose, Kubernetes manifest, and Terraform JSON importers with separate human-review reports; uncertain infrastructure references are not silently promoted to guaranteed dependencies.
- An extensible importer plugin contract through the `impactgraph.importers.v1` Python entry-point group.
- CLI reports in terminal, JSON, Markdown, HTML, and Mermaid formats.
- Local FastAPI endpoints with bounded request/model sizes, concurrency guards, and optional bearer authentication for remote service use.
- Read-only Prometheus text-snapshot ingestion with explicit component/metric mapping, freshness/conflict detection, and observed-state simulation baselines; no live scraping or polling.
- Reproducible, seeded Monte Carlo availability estimates from explicit per-component exponential failure/repair profiles, with sample/work budgets, system confidence intervals, component distributions, and assumption warnings; no universal or empirically inferred probabilities.
- React/Cytoscape workbench with overview, architecture explorer, failure-domain hierarchy editor, static simulation lab, deterministic Timeline Lab, findings, architecture diff, and bounded Minimal Cut Sets analysis.
- Graph explorer supports shortest declared dependency-path highlighting, optional compound-node grouping by component kind, fit/zoom/center controls, and a clickable minimap while preserving pan/zoom during ordinary filter changes.
- Timeline Lab supports multiple fault/recovery windows, local scenario save/load, JSON import/export, bounded browser-local run history, replay, and state-duration comparisons.
- Architecture draft editor supports component create/edit/delete, dependency-group create/edit/delete with all/any/quorum policies, failure-domain hierarchies, cycle-safe parent edits, component membership, local persistence, JSON import/export, and direct draft analysis/simulation without mutating the server's startup model.
- Draft analysis and simulation endpoints accept a client-supplied architecture under the same API limits; bounded eight-entry LRU caches reuse analyses and simulation indexes by canonical model content.
- Packaged e-commerce example and JSON schemas.
- Per-analysis immutable graph indexes, optimized path reconstruction, and large-graph benchmark tooling.
- Minimal component cut-set enumeration with inclusion-minimal pruning, explicit scenario budgets, and structural failure-importance signals.
- Model-quality findings for unplaced critical components, isolated components, and unused failure domains.
- Docker Compose import review report for metadata and constructs that require manual modeling.
- API request/body/model/concurrency limits and optional bearer token on remote binds.
- Persistent Cytoscape graph, explicit dependency-group nodes, filters without re-layout, and keyboard-accessible graph navigation.
- Frontend API timeout, cancellation, and structured response validation.
- Unit, integration, audit-regression, and property-based tests.

## Quick start

### Requirements

- Python 3.11 or newer.
- `uv` recommended, or `pip`.
- Node.js 22.x and npm 10+ only if you want to run the web interface from source (see `web/.nvmrc`).

### Install from source

```bash
git clone https://github.com/danimm09/impactgraph.git
cd impactgraph

# Recommended development install
uv sync --locked --extra web --extra dev

# Or install the Python CLI and optional local API
python -m venv .venv
# Windows PowerShell: .venv\\Scripts\\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -e ".[web]"
```

### Get the bundled example

The example is included in the Python package, including when installed from a wheel:

```bash
impactgraph example --output impactgraph-example
impactgraph validate impactgraph-example/impactgraph.yaml
```

### Analyze and simulate an edited architecture

The workbench can analyze and simulate a client-supplied architecture without
changing the architecture loaded when the API process started:

\`\`\`bash
curl -X POST http://127.0.0.1:8000/api/v1/analysis/model \\
  -H 'Content-Type: application/json' --data-binary @architecture.json

curl -X POST http://127.0.0.1:8000/api/v1/simulate/model \\
  -H 'Content-Type: application/json' \\
  --data-binary @draft-simulation-request.json
\`\`\`

The simulation request has two top-level fields: \`architecture\` and
\`scenario\`. Both endpoints enforce the regular architecture, component,
dependency-edge, request-size, and scenario-fault limits. Submitted drafts are
not persisted by the API and never replace the server's configured model.
The browser workspace stores drafts locally and sends them only to the API
instance configured by the user.

The analysis and simulation-engine caches are separate, bounded to eight
architectures each, and keyed by canonical serialized model content. They avoid
rebuilding indexes for identical models; they are not incremental graph-analysis
caches.

### Simulate failures and recovery over time

Create a temporal scenario file:

~~~yaml
version: 1
scenario:
  id: payment-recovery
duration_ms: 60000
sample_interval_ms: 1000
events:
  - at_ms: 5000
    action: inject
    target: payment-primary
    state: UNAVAILABLE
  - at_ms: 25000
    action: recover
    target: payment-primary
~~~

Run it with:

~~~bash
impactgraph simulate-timeline --model architecture.yaml timeline.yaml --format json --output timeline.json
~~~

The API exposes the same engine at POST /api/v1/simulate/temporal. It evaluates the deterministic static engine at each sampling point and exact event boundary, reporting time spent in HEALTHY, DEGRADED, and UNAVAILABLE states. Targets may be components, failure domains, or a dependency edge written as group_id::provider_id. Recoveries must match an active injected fault.

This is a bounded discrete-event state timeline, not a continuous performance simulator. It does not model latency, throughput, queueing, retries, circuit breakers, recovery policies, or probability distributions.

### Run a simulation

```bash
impactgraph simulate \
  --model impactgraph-example/impactgraph.yaml \
  --scenario impactgraph-example/scenarios/payment-provider-outage.yaml \
  --format json
```

The command writes raw JSON to stdout without terminal wrapping, so it can be piped into other tools:

```bash
impactgraph simulate --model MODEL.yaml --scenario SCENARIO.yaml --format json | jq '.states'
```

### Analyze resilience

```bash
impactgraph analyze --model impactgraph-example/impactgraph.yaml
# Raise the default 500-scenario analysis budget after reviewing expected runtime:
impactgraph analyze --model impactgraph-example/impactgraph.yaml --max-scenarios 1500
```

Analysis checks isolated component outages and every explicitly declared failure-domain outage. Providers with missing domain placement are reported as unknown rather than presumed independent.

### Import infrastructure

Docker Compose remains supported through its original command:

```bash
impactgraph import-compose compose.yaml --output architecture.yaml --review-output review.json
```

Kubernetes manifests (Deployment, StatefulSet, DaemonSet, Job, CronJob, Pod, Service, and Ingress) and Terraform JSON snapshots use the extensible importer interface:

```bash
impactgraph import kubernetes manifests.yaml --output architecture.yaml --review-output review.json
terraform show -json plan.tfplan > plan.json
impactgraph import terraform plan.json --output architecture.yaml --review-output review.json
impactgraph importers
```

Kubernetes Service selectors, Ingress backends, and literal service URLs in container environment values may be emitted as inferred relationships. Terraform resource dependencies are kept as provisioning-order review metadata, not runtime edges. No importer assumes that namespaces, regions, zones, or replica counts prove independent failure domains. Review every generated report before using the model for resilience decisions. See [importer formats and plugin contract](docs/importers.md).

### Find minimal component cut sets

```bash
impactgraph cut-sets \
  --model impactgraph-example/impactgraph.yaml \
  --max-order 3 \
  --max-scenarios 2000 \
  --max-combinations 20000 \
  --format markdown \
  --output cut-sets.md
```

The engine enumerates inclusion-minimal combinations of component outages that make critical capabilities unavailable. The baseline consumes one scenario from the configured budget. A report that exhausts either the simulation or candidate-combination budget is explicitly marked incomplete (CLI exit code `3`); do not treat it as a complete cut-set inventory. The ranking is structural only: no failure probabilities or availability percentages are inferred. See [cut-set algorithm semantics](docs/algorithms.md#minimal-component-cut-sets).

### Compare architecture revisions

```bash
impactgraph diff \
  --before architecture-main.yaml \
  --after architecture-proposed.yaml \
  --format markdown \
  --output architecture-diff.md
```

For CI, add `--fail-on-regression`: exit code `1` means a modeled resilience regression was found; exit code `2` means the comparison could not be completed (for example, because of dependency cycles or the scenario safety limit).


The comparison reports added/removed/changed components, dependency groups, and failure-domain hierarchy nodes, new/resolved modeled single points of failure, and common critical capability outcomes under isolated component and failure-domain outages. Failure-domain regressions are reported separately from component-fault regressions.

### Run resilience contracts

```bash
impactgraph check \
  --model impactgraph-example/impactgraph.yaml \
  --policies impactgraph-example/policies/resilience.yaml \
  --scenarios impactgraph-example/scenarios
```

The command returns exit code `1` when a contract fails, making it suitable for CI. Configuration or execution errors return a different non-zero error code. Add `--sarif-output impactgraph.sarif` to export failed policy/scenario pairs in SARIF 2.1.0 for GitHub code scanning. See the [GitHub Actions integration guide](docs/github-actions.md) for a reusable composite action, job summaries, annotations, and optional SARIF upload.

### Run the web workbench

Terminal 1 — start the local API:

```bash
impactgraph serve --model impactgraph-example/impactgraph.yaml
```

Terminal 2 — start the frontend:

```bash
cd web
npm ci
npm run dev
```

Open <http://localhost:5173>. The API listens on loopback by default. Binding beyond loopback requires `--allow-remote` and a high-entropy `IMPACTGRAPH_API_TOKEN`; use TLS at a trusted reverse proxy and network controls. Never put this server token in a `VITE_*` variable: Vite embeds those values in public browser JavaScript. For remote browser access, use an authenticated same-origin reverse proxy/session.

## CLI reference

| Command | Purpose |
|---|---|
| `impactgraph init` | Generate a starter architecture YAML. |
| `impactgraph example` | Copy the bundled e-commerce model, scenarios, policies, and schemas. |
| `impactgraph import-compose FILE` | Create a conservative model from Docker Compose. |
| `impactgraph validate MODEL` | Validate a model and report structural warnings. |
| `impactgraph analyze --model MODEL [--max-scenarios N]` | Analyze single failures and declared failure domains, with a default 500-scenario safety limit. |
| `impactgraph simulate --model MODEL --scenario SCENARIO` | Inject faults and show propagation. |
| `impactgraph diff --before A --after B [--max-scenarios N]` | Compare models under component and failure-domain outages. Add `--fail-on-regression` for a CI gate. |
| `impactgraph check --model MODEL --policies FILE --scenarios DIR [--sarif-output FILE]` | Run resilience contracts and optionally export SARIF 2.1.0. |
| `impactgraph graph --model MODEL` | Export a Mermaid architecture graph. |
| `impactgraph cut-sets --model MODEL [--max-order N] [--max-scenarios N]` | Find bounded minimal component-failure sets for critical capabilities. |
| `impactgraph observe-prometheus --model MODEL SNAPSHOT` | Import a bounded Prometheus text snapshot into a JSON observation report. |
| `impactgraph simulate-observed --model MODEL SCENARIO --observations REPORT` | Replay mapped observation states as a simulation baseline. |
| `impactgraph monte-carlo --model MODEL REQUEST.json [--format json|markdown]` | Estimate availability under explicit, seeded failure/repair assumptions. |
| `impactgraph serve --model MODEL` | Start the local API; remote bind requires a bearer token. |

Use `--format json`, `--format markdown`, or `--format html` on compatible commands. Add `--output FILE` to write a report.

## Core semantics

A dependency group uses `consumer` and `providers`. If checkout depends on payments, the model declares `consumer: checkout` and `providers: [payments]`.

- `all`: all providers must remain available.
- `any`: at least one provider must remain available.
- `quorum`: at least `min_available` providers must remain available.
- `optional`: provider issues are non-blocking by default but degrade the consumer unless the group uses `fail_open`.

A degraded provider still counts as available for `any` and `quorum`, but reduces the consumer's state to `DEGRADED`. Each group's policy applies independently; a `fail_open` group cannot cancel an impact from another group.

The simulator evaluates acyclic graphs in deterministic provider-first topological order. Cycles are structurally detectable but rejected for simulation: non-monotone `fail_open` rules can make a cyclic model's fixed point ambiguous. See [algorithm semantics](docs/algorithms.md).

## API

The local API exposes:

- `GET /api/v1/health`
- `GET /api/v1/architecture`
- `GET /api/v1/analysis`
- `GET /api/v1/components/{id}`
- `POST /api/v1/simulate`
- `POST /api/v1/diff`
- `POST /api/v1/cut-sets`

See [API reference](docs/api.md).

## Development

```bash
uv sync --locked --extra web --extra dev
uv run pytest
uv run ruff check src tests
uv run mypy src/impactgraph_resilience

cd web
npm ci
npm run typecheck
npm run build
```

The frontend is distributed as source and built separately; it is not embedded as a prebuilt site in the Python wheel.

## Security and privacy

- The core runs locally and is read-only with respect to the modeled system.
- The simulator does not connect to, alter, or inject faults into real infrastructure.
- The YAML loader uses PyYAML's safe constructor, rejects duplicate keys, and limits input size and structure complexity.
- The local API binds to loopback by default. Remote binding is an explicit opt-in and requires bearer authentication on API data routes; TLS and network protections must be provided by a reverse proxy.
- Do not put credentials, tokens, private keys, or sensitive production configuration in model files.

See [SECURITY.md](SECURITY.md) for vulnerability reporting guidance and [THREAT_MODEL.md](THREAT_MODEL.md) for the trust boundaries and mitigations.

## Limitations

- No live production discovery, scraping, or polling. Prometheus telemetry is accepted only as a user-supplied bounded text snapshot.
- No real chaos experiments or infrastructure mutation.
- Temporal simulation is currently discrete, deterministic fault/recovery scheduling; it does not model retries, circuit-breaker timing, latency, throughput, capacity, or queue dynamics.
- Monte Carlo results are conditional estimates under the explicit exponential failure/repair profiles and sampling interval supplied by the user. They are not empirical forecasts, SLOs, or universal probability claims; common-cause/failure-domain correlation is not modeled.
- Infrastructure import is static and review-oriented: no cluster/cloud API discovery, raw Terraform HCL parsing, apply operations, runtime dependency proof, or automatic failure-domain inference.
- Minimal cut sets are bounded to component-level outages, critical capabilities, a configured maximum order, a hard simulation budget, and a hard candidate-combination budget; failure-domain combinations are analyzed separately.
- Architecture diff compares common single-component faults and common critical capabilities; it is not a full equivalence or multi-fault proof.
- No user accounts, role-based access, or multi-user collaboration. The built-in bearer token is a service credential for remote API clients, not an internet-facing identity system.

The [roadmap](ROADMAP.md) distinguishes planned work from implemented functionality.

## Contributing

Issues and pull requests are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) before contributing. A reusable composite action and workflow example are in [examples/ci](examples/ci). Please include a test for every behavioral change and never present inferred topology as confirmed runtime behavior.

## License

MIT. See [LICENSE](LICENSE).
